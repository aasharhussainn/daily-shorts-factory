"""Workflow 2 — Gmail Approval Listener, Smart YouTube Scheduler & 1h/24h Velocity Tracker.

Supports `--fast-check` (pure stdlib, <0.1s) so GitHub Actions exits in <10 seconds
whenever there are NO pending approvals and NO recently published videos needing a
1-hour or 24-hour view velocity snapshot!
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
JOBS_PATH = REPO_ROOT / "state" / "jobs.json"
ANALYTICS_PATH = REPO_ROOT / "state" / "analytics_history.json"


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except Exception:
        return None


def _needs_work() -> tuple[bool, str]:
    """Ultra-fast stdlib-only check to save GitHub Actions minutes."""
    if not JOBS_PATH.exists():
        return False, "No jobs.json found."
    jobs_data = json.loads(JOBS_PATH.read_text(encoding="utf-8"))
    jobs = jobs_data.get("jobs", [])

    pending = [j for j in jobs if j.get("status") == "PENDING_APPROVAL"]
    if pending:
        return True, f"{len(pending)} job(s) awaiting Gmail approval."

    history_videos = {}
    if ANALYTICS_PATH.exists():
        h_data = json.loads(ANALYTICS_PATH.read_text(encoding="utf-8"))
        history_videos = {
            v["youtube_video_id"]: v
            for v in h_data.get("videos", [])
            if v.get("youtube_video_id")
        }

    now = datetime.now(timezone.utc)
    for j in jobs:
        if j.get("status") != "PUBLISHED" or not j.get("youtube_video_id"):
            continue
        pub_dt = _parse_iso(j.get("effective_live_at_utc") or j.get("published_at_utc"))
        if not pub_dt:
            continue
        age_hours = (now - pub_dt).total_seconds() / 3600.0
        rec = history_videos.get(j["youtube_video_id"], {})
        if 0.85 <= age_hours <= 4.0 and rec.get("views_1h") is None:
            return True, f"Video {j['youtube_video_id']} needs 1-hour view velocity snapshot."
        if 23.0 <= age_hours <= 36.0 and rec.get("views_24h") is None:
            return True, f"Video {j['youtube_video_id']} needs 24-hour view velocity snapshot."

    return False, "No pending approvals and no due 1h/24h velocity snapshots."


def _run_velocity_snapshots(mock: bool = False) -> bool:
    from scripts.core.config import now_utc
    from scripts.core.google_auth import build_youtube_service, has_google_oauth_config
    from scripts.core.state_store import (
        load_analytics_history,
        load_jobs,
        save_analytics_history,
    )

    jobs = load_jobs().get("jobs", [])
    history = load_analytics_history()
    by_vid = {v["youtube_video_id"]: v for v in history.get("videos", []) if v.get("youtube_video_id")}
    now = now_utc()

    due_1h: list[dict[str, Any]] = []
    due_24h: list[dict[str, Any]] = []

    for j in jobs:
        if j.get("status") != "PUBLISHED" or not j.get("youtube_video_id"):
            continue
        pub_dt = _parse_iso(j.get("effective_live_at_utc") or j.get("published_at_utc"))
        if not pub_dt:
            continue
        age_hours = (now - pub_dt).total_seconds() / 3600.0
        rec = by_vid.get(j["youtube_video_id"], {})
        if 0.85 <= age_hours <= 4.0 and rec.get("views_1h") is None:
            due_1h.append(j)
        if 23.0 <= age_hours <= 36.0 and rec.get("views_24h") is None:
            due_24h.append(j)

    target_ids = list({j["youtube_video_id"] for j in due_1h + due_24h})
    if not target_ids:
        return False

    views_map: dict[str, tuple[int, int, int]] = {}
    if mock:
        for vid in target_ids:
            views_map[vid] = (1250, 92, 11)
    else:
        if not has_google_oauth_config():
            print("[velocity] Google OAuth missing; skipping velocity check.")
            return False
        yt = build_youtube_service()
        resp = yt.videos().list(part="statistics", id=",".join(target_ids)).execute()
        for item in resp.get("items", []):
            st = item.get("statistics", {})
            views_map[item["id"]] = (
                int(st.get("viewCount", 0)),
                int(st.get("likeCount", 0)),
                int(st.get("commentCount", 0)),
            )

    updated = False
    for j in due_1h + due_24h:
        vid = j["youtube_video_id"]
        if vid not in views_map:
            continue
        v_cnt, l_cnt, c_cnt = views_map[vid]
        rec = by_vid.get(
            vid,
            {
                "youtube_video_id": vid,
                "title": j.get("title", ""),
                "topic_category": j.get("topic_category", "everyday_science"),
                "hook_style": j.get("hook_style", "shocking_question"),
                "duration_sec": j.get("target_duration_sec", 38),
                "publish_slot_pkt": j.get("publish_slot_pkt", "20:00"),
                "published_at_utc": j.get("effective_live_at_utc") or j.get("published_at_utc"),
            },
        )
        rec["views"] = v_cnt
        rec["likes"] = l_cnt
        rec["comments"] = c_cnt
        if j in due_1h:
            rec["views_1h"] = v_cnt
            print(f"[velocity] Logged 1h snapshot for {vid}: {v_cnt} views")
        if j in due_24h:
            rec["views_24h"] = v_cnt
            print(f"[velocity] Logged 24h snapshot for {vid}: {v_cnt} views")
        by_vid[vid] = rec
        updated = True

    if updated:
        history["last_updated_utc"] = now.isoformat()
        history["videos"] = list(by_vid.values())
        save_analytics_history(history)
    return updated


def _process_pending_approvals(mock: bool = False) -> bool:
    from scripts.assemble_video import assemble_video
    from scripts.core.config import compute_next_publish_at_utc, now_utc
    from scripts.core.state_store import load_jobs, save_jobs
    from scripts.drive_client import (
        backup_state_files,
        download_video,
        move_file_to_published,
    )
    from scripts.generate_script import generate_script
    from scripts.gmail_client import find_reply_for_job, send_email
    from scripts.notify_and_backup import notify_and_backup
    from scripts.youtube_uploader import upload_short_to_youtube

    jobs_state = load_jobs()
    jobs = jobs_state.get("jobs", [])
    pending = [j for j in jobs if j.get("status") == "PENDING_APPROVAL"]
    if not pending:
        print("[approval] No PENDING_APPROVAL jobs.")
        return False

    any_change = False
    for job in pending:
        print(f"[approval] Checking Gmail replies for {job['job_id']} ({job['date']})...")
        reply = (
            {"command": "APPROVE", "feedback": "", "reply_message_id": "<mock-reply>"}
            if mock
            else find_reply_for_job(job)
        )
        if not reply:
            print(f"[approval] No reply yet for {job['job_id']}.")
            continue

        cmd = reply["command"]
        reply_mid = reply.get("reply_message_id", "")
        if reply_mid:
            job.setdefault("processed_reply_message_ids", []).append(reply_mid)

        if cmd in ("APPROVE", "APPROVE_NOW"):
            slot_pkt = job.get("publish_slot_pkt", "20:00")
            if cmd == "APPROVE":
                # Re-ensure publishAt is in the future (at least 15m ahead)
                publish_at_utc, human_pkt = compute_next_publish_at_utc(slot_pkt, min_lead_minutes=15)
            else:
                publish_at_utc, human_pkt = None, "Immediately"

            if mock:
                yt_res = {
                    "youtube_video_id": f"MOCK_YT_{job['date']}",
                    "youtube_url": f"https://www.youtube.com/shorts/MOCK_YT_{job['date']}",
                }
            else:
                with tempfile.TemporaryDirectory() as tmpdir:
                    local_mp4 = Path(tmpdir) / f"publish_{job['date']}.mp4"
                    download_video(job["drive_file_id"], local_mp4)
                    yt_res = upload_short_to_youtube(
                        video_path=local_mp4,
                        title=job.get("title", "Daily Short #Shorts"),
                        description=job.get("description", "#Shorts"),
                        tags=job.get("tags", []),
                        publish_at_utc=publish_at_utc,
                    )
                move_file_to_published(job["drive_file_id"])

            now_iso = now_utc().isoformat()
            job["status"] = "PUBLISHED"
            job["youtube_video_id"] = yt_res["youtube_video_id"]
            job["youtube_url"] = yt_res["youtube_url"]
            job["published_at_utc"] = now_iso
            job["effective_live_at_utc"] = publish_at_utc or now_iso
            job["updated_at_utc"] = now_iso
            save_jobs(jobs_state)

            confirm_body = (
                f"Confirmed! Your YouTube Short has been uploaded.\n\n"
                f"Title: {job.get('title')}\n"
                f"Mode: {'Scheduled for ' + human_pkt if publish_at_utc else 'Published IMMEDIATELY'}\n"
                f"YouTube URL: {yt_res['youtube_url']}\n"
                f"Google Drive: Moved to Daily-AI-Reels/Published/\n\n"
                f"I will automatically track 1-hour and 24-hour view velocity to optimize future upload hours!"
            )
            if not mock:
                default_subj = f"[Daily Reel {job['date']}]"
                send_email(
                    subject=f"Re: {job.get('email_subject', default_subj)}",
                    body_text=confirm_body,
                    in_reply_to=reply_mid or job.get("email_message_id"),
                    references=job.get("email_message_id"),
                )
                try:
                    backup_state_files()
                except Exception as exc:
                    print(f"[approval] Non-fatal Drive backup warning: {exc}")
            print(f"[approval] Published {job['job_id']} -> {yt_res['youtube_url']}")
            any_change = True

        elif cmd == "EDIT":
            feedback = reply.get("feedback", "").strip()
            print(f"[approval] EDIT requested for {job['job_id']}: '{feedback}'")
            # Persist processed_reply_message_ids first so we never loop on the same reply
            save_jobs(jobs_state)
            date_val = job["date"]
            generate_script(date_str=date_val, mock=mock, edit_feedback=feedback)
            assemble_video(date_str=date_val, mock=mock)
            notify_and_backup(date_str=date_val, mock=mock, existing_job=job)
            any_change = True

    return any_change


def main() -> None:
    parser = argparse.ArgumentParser(description="Workflow 2: Gmail approval listener & velocity tracker.")
    parser.add_argument(
        "--fast-check",
        action="store_true",
        help="Exit 0 if work is needed, exit 10 if idle (pure stdlib for fast GitHub Actions exit).",
    )
    parser.add_argument("--mock", action="store_true")
    args = parser.parse_args()

    if args.fast_check:
        needed, reason = _needs_work()
        print(f"[fast-check] needed={needed} — {reason}")
        sys.exit(0 if needed else 10)

    needed, reason = _needs_work()
    if not needed and not args.mock:
        print(f"[approval-workflow] Fast exit: {reason}")
        return

    print(f"[approval-workflow] Active work detected: {reason}")
    _run_velocity_snapshots(mock=args.mock)
    _process_pending_approvals(mock=args.mock)


if __name__ == "__main__":
    main()
