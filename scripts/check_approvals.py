"""Workflow 2 — Gmail Approval Listener, Daily Pitch Picker, Smart Scheduler & Velocity Tracker.

Supports BOTH:
  - Stage 2 Daily Pitch replies (`[Daily Pitch YYYY-MM-DD]`):
      * `PICK 1, 3, 5`     -> Render selected options (+ Topic Cover Frame + cover.jpg),
                              back up to Google Drive, auto-schedule spaced across PKT slots,
                              and reply with YouTube links, Drive links, and attached cover.jpg files.
      * `PICK NOW 2, 4`    -> Render & publish immediately, back up to Drive, reply with links + covers.
      * `PREVIEW 1, 2`     -> Render & email MP4s, cover.jpg thumbnails, and Drive links as
                              PENDING_APPROVAL jobs for final approval before uploading.
  - Existing Single-Video Preview replies (`[Daily Reel ...]`):
      * `APPROVE`          -> Download from Drive, schedule on YouTube at optimal PKT slot.
      * `APPROVE NOW`      -> Download from Drive, publish immediately on YouTube.
      * `EDIT: <feedback>` -> Regenerate script + MP4 + cover.jpg and reply on same thread.

Supports `--fast-check` (pure stdlib, <0.1s) so GitHub Actions exits in <10 seconds
whenever there are NO active batches, NO pending approvals, and NO due 1h/24h velocity snapshots!
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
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


def _is_active_batch(batch: dict[str, Any], now: datetime) -> bool:
    if batch.get("status") != "AWAITING_PICK":
        return False
    created = _parse_iso(batch.get("created_at_utc"))
    if created and (now - created) > timedelta(days=7):
        return False
    return True


def _needs_work() -> tuple[bool, str]:
    """Ultra-fast stdlib-only check to save GitHub Actions minutes."""
    if not JOBS_PATH.exists():
        return False, "No jobs.json found."
    jobs_data = json.loads(JOBS_PATH.read_text(encoding="utf-8"))
    jobs = jobs_data.get("jobs", [])
    batches = jobs_data.get("batches", [])
    now = datetime.now(timezone.utc)

    active_batches = [b for b in batches if _is_active_batch(b, now)]
    pending = [j for j in jobs if j.get("status") == "PENDING_APPROVAL"]
    if active_batches or pending:
        parts = []
        if active_batches:
            parts.append(f"{len(active_batches)} daily pitch batch(es) awaiting PICK/PREVIEW")
        if pending:
            parts.append(f"{len(pending)} preview job(s) awaiting APPROVE/EDIT")
        return True, "; ".join(parts) + "."

    history_videos = {}
    if ANALYTICS_PATH.exists():
        h_data = json.loads(ANALYTICS_PATH.read_text(encoding="utf-8"))
        history_videos = {
            v["youtube_video_id"]: v
            for v in h_data.get("videos", [])
            if v.get("youtube_video_id")
        }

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

    return False, "No active pitch batches, no pending approvals, and no due 1h/24h velocity snapshots."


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


def _process_pending_batches(mock: bool = False) -> bool:
    """Process PICK, PICK NOW, and PREVIEW replies on `[Daily Pitch YYYY-MM-DD]` threads."""
    from scripts.assemble_video import assemble_video
    from scripts.core.config import compute_spaced_publish_slots_utc, now_utc
    from scripts.core.state_store import (
        load_jobs,
        load_performance_memory,
        read_json,
        save_jobs,
    )
    from scripts.drive_client import (
        backup_state_files,
        upload_cover_to_published,
        upload_video_to_published,
    )
    from scripts.gmail_client import find_reply_for_batch, send_email
    from scripts.notify_and_backup import notify_and_backup
    from scripts.youtube_uploader import upload_short_to_youtube

    jobs_state = load_jobs()
    batches = jobs_state.get("batches", [])
    now = now_utc()
    active_batches = [b for b in batches if _is_active_batch(b, now)]
    if not active_batches:
        print("[batch-listener] No active AWAITING_PICK batches.")
        return False

    memory = load_performance_memory()
    any_change = False

    for batch in active_batches:
        batch_id = batch["batch_id"]
        date_val = batch["date"]
        print(f"[batch-listener] Checking Gmail replies for {batch_id} ({date_val})...")
        reply = (
            {"command": "PICK", "picks": [1], "feedback": "", "reply_message_id": "<mock-pick-reply>"}
            if mock
            else find_reply_for_batch(batch)
        )
        if not reply:
            print(f"[batch-listener] No reply yet for {batch_id}.")
            continue

        cmd = reply["command"]
        picks: list[int] = reply.get("picks") or []
        reply_mid = reply.get("reply_message_id", "")
        if reply_mid:
            batch.setdefault("processed_reply_message_ids", []).append(reply_mid)
        # Save processed reply ID immediately so a crash never re-triggers duplicates
        save_jobs(jobs_state)

        batch_file = REPO_ROOT / batch.get("batch_file", f"batches/{date_val}.json")
        batch_data = read_json(batch_file, None)
        if not batch_data or not batch_data.get("options"):
            print(f"[batch-listener] ERROR: Batch file missing or empty: {batch_file}")
            continue

        options_by_num = {int(o["option_number"]): o for o in batch_data["options"]}
        valid_picks = [n for n in picks if n in options_by_num]
        if not valid_picks:
            print(f"[batch-listener] No valid option numbers in reply: {picks}")
            continue

        print(f"[batch-listener] Received {cmd} {valid_picks} for {batch_id}!")
        primary_slot = str(batch_data.get("optimal_publish_hour_pkt") or memory.get("optimal_publish_hour_pkt") or "18:00")
        spaced_slots = compute_spaced_publish_slots_utc(len(valid_picks), primary_slot_pkt=primary_slot)

        summary_lines: list[str] = []
        cover_attachments: list[Path] = []
        handled = batch.setdefault("handled_options", {})

        if cmd in ("PICK", "PICK_NOW"):
            for idx, opt_num in enumerate(valid_picks):
                opt = options_by_num[opt_num]
                print(f"[batch-listener] Rendering Option #{opt_num}: {opt.get('youtube_title')}...")
                assemble_res = assemble_video(
                    date_str=date_val,
                    mock=mock,
                    plan_override=opt,
                    option_num=opt_num,
                )
                video_path = Path(assemble_res["video_path"])
                cover_path = Path(assemble_res["cover_path"])
                qa = assemble_res["qa_report"]
                if cover_path.exists():
                    cover_attachments.append(cover_path)

                if cmd == "PICK":
                    slot_pkt, publish_at_utc, human_pkt = spaced_slots[idx]
                else:
                    slot_pkt, publish_at_utc, human_pkt = primary_slot, None, "Immediately (LIVE)"

                if mock:
                    drive_vid = {
                        "drive_file_id": f"MOCK_PUB_VID_{date_val}_opt{opt_num}",
                        "drive_web_link": f"https://drive.google.com/file/d/MOCK_PUB_VID_{date_val}_opt{opt_num}/view",
                    }
                    drive_cov = {
                        "drive_file_id": f"MOCK_PUB_COV_{date_val}_opt{opt_num}",
                        "drive_web_link": f"https://drive.google.com/file/d/MOCK_PUB_COV_{date_val}_opt{opt_num}/view",
                    }
                    yt_res = {
                        "youtube_video_id": f"MOCK_YT_{date_val}_opt{opt_num}",
                        "youtube_url": f"https://www.youtube.com/shorts/MOCK_YT_{date_val}_opt{opt_num}",
                    }
                else:
                    drive_vid = upload_video_to_published(
                        video_path, filename=f"daily_short_{date_val}_opt{opt_num}.mp4"
                    )
                    drive_cov = (
                        upload_cover_to_published(
                            cover_path, filename=f"daily_short_{date_val}_opt{opt_num}_cover.jpg"
                        )
                        if cover_path.exists()
                        else {"drive_file_id": None, "drive_web_link": "(not available)"}
                    )
                    yt_res = upload_short_to_youtube(
                        video_path=video_path,
                        title=opt.get("youtube_title", f"Daily Short #{opt_num} #Shorts"),
                        description=opt.get("youtube_description", "#Shorts"),
                        tags=opt.get("youtube_tags", []),
                        publish_at_utc=publish_at_utc,
                    )

                now_iso = now_utc().isoformat()
                pub_job = {
                    "job_id": f"job-{date_val}-opt{opt_num}-{uuid.uuid4().hex[:6]}",
                    "date": date_val,
                    "batch_id": batch_id,
                    "option_number": opt_num,
                    "created_at_utc": now_iso,
                    "updated_at_utc": now_iso,
                    "status": "PUBLISHED",
                    "drive_file_id": drive_vid["drive_file_id"],
                    "drive_web_link": drive_vid["drive_web_link"],
                    "cover_drive_file_id": drive_cov["drive_file_id"],
                    "cover_drive_web_link": drive_cov["drive_web_link"],
                    "title": opt.get("youtube_title", ""),
                    "description": opt.get("youtube_description", ""),
                    "tags": opt.get("youtube_tags", []),
                    "topic_category": opt.get("topic_category", "everyday_science"),
                    "hook_style": opt.get("hook_style", "shocking_question"),
                    "target_duration_sec": int(
                        qa.get("checks", {}).get("duration_sec", {}).get("value")
                        or opt.get("target_duration_sec", 34)
                    ),
                    "recommended_publish_at": publish_at_utc or now_iso,
                    "publish_slot_pkt": slot_pkt,
                    "email_subject": batch.get("email_subject", ""),
                    "email_message_id": batch.get("email_message_id", ""),
                    "latest_bot_message_id": batch.get("latest_bot_message_id", ""),
                    "processed_reply_message_ids": [reply_mid] if reply_mid else [],
                    "revision_count": 0,
                    "youtube_video_id": yt_res["youtube_video_id"],
                    "youtube_url": yt_res["youtube_url"],
                    "published_at_utc": now_iso,
                    "effective_live_at_utc": publish_at_utc or now_iso,
                }
                jobs_state["jobs"].append(pub_job)
                handled[str(opt_num)] = {
                    "action": cmd,
                    "youtube_url": yt_res["youtube_url"],
                    "publish_time": human_pkt,
                    "job_id": pub_job["job_id"],
                }

                summary_lines.append(
                    f"OPTION #{opt_num} — {opt.get('youtube_title', '')}\n"
                    f"  Status:       {'Scheduled for ' + human_pkt if publish_at_utc else 'Published IMMEDIATELY (LIVE)'}\n"
                    f"  YouTube URL:  {yt_res['youtube_url']}\n"
                    f"  Drive MP4:    {drive_vid['drive_web_link']}\n"
                    f"  Cover JPG:    {drive_cov['drive_web_link']}\n"
                    f"  QA Check:     {'PASS' if qa.get('passed') else 'WARN'}\n"
                )

            confirm_body = (
                f"Done! Rendered, backed up to Google Drive, and uploaded {len(valid_picks)} Short(s) to YouTube.\n"
                f"All cover.jpg thumbnails are attached below so you can use them directly as your Instagram Reels covers!\n\n"
                + "\n".join(summary_lines)
                + "\nI will automatically track 1-hour and 24-hour view velocity for every video!"
            )

        elif cmd == "PREVIEW":
            for opt_num in valid_picks:
                opt = options_by_num[opt_num]
                print(f"[batch-listener] Rendering PREVIEW Option #{opt_num}: {opt.get('youtube_title')}...")
                assemble_res = assemble_video(
                    date_str=date_val,
                    mock=mock,
                    plan_override=opt,
                    option_num=opt_num,
                )
                cover_path = Path(assemble_res["cover_path"])
                if cover_path.exists():
                    cover_attachments.append(cover_path)

                job_rec = notify_and_backup(
                    date_str=date_val,
                    mock=mock,
                    memory_override=memory,
                    plan_override=opt,
                    option_num=opt_num,
                    batch_id=batch_id,
                )
                # Reload jobs_state since notify_and_backup saved the new PENDING_APPROVAL job
                jobs_state = load_jobs()
                # Re-point batch reference inside reloaded jobs_state
                for b_ref in jobs_state.get("batches", []):
                    if b_ref.get("batch_id") == batch_id:
                        batch = b_ref
                        handled = batch.setdefault("handled_options", {})
                        break

                handled[str(opt_num)] = {
                    "action": "PREVIEW",
                    "job_id": job_rec.get("job_id"),
                }
                summary_lines.append(
                    f"OPTION #{opt_num} — {opt.get('youtube_title', '')}\n"
                    f"  Status:     Preview email sent! Reply APPROVE, APPROVE NOW, or EDIT: <notes> on that thread.\n"
                    f"  Drive MP4:  {job_rec.get('drive_web_link', '')}\n"
                    f"  Cover JPG:  {job_rec.get('cover_drive_web_link', '')}\n"
                )

            confirm_body = (
                f"Rendered {len(valid_picks)} preview Short(s) and emailed each one with its MP4 + cover.jpg attached!\n\n"
                + "\n".join(summary_lines)
                + "\nReply APPROVE, APPROVE NOW, or EDIT: <notes> on each individual preview email whenever ready."
            )

        batch["updated_at_utc"] = now_utc().isoformat()
        # Keep batch AWAITING_PICK if more options remain unpicked; mark COMPLETED once all 6 handled
        if len(handled) >= len(options_by_num):
            batch["status"] = "COMPLETED"

        if not mock:
            default_subj = f"[Daily Pitch {date_val}] Pick Your Shorts (6 Options)"
            bot_mid = send_email(
                subject=f"Re: {batch.get('email_subject', default_subj)}",
                body_text=confirm_body,
                attachments=cover_attachments,
                in_reply_to=reply_mid or batch.get("email_message_id"),
                references=batch.get("email_message_id"),
            )
            batch["latest_bot_message_id"] = bot_mid

        save_jobs(jobs_state)
        if not mock:
            try:
                backup_state_files()
            except Exception as exc:
                print(f"[batch-listener] Non-fatal Drive state backup warning: {exc}")
        any_change = True

    return any_change


def _process_pending_approvals(mock: bool = False) -> bool:
    """Process APPROVE, APPROVE NOW, and EDIT: replies on individual `[Daily Reel ...]` jobs."""
    from scripts.assemble_video import assemble_video
    from scripts.core.config import compute_next_publish_at_utc, now_utc
    from scripts.core.state_store import load_jobs, read_json, save_jobs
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
                if job.get("cover_drive_file_id"):
                    try:
                        move_file_to_published(job["cover_drive_file_id"])
                    except Exception as exc:
                        print(f"[approval] Non-fatal cover move warning: {exc}")

            now_iso = now_utc().isoformat()
            job["status"] = "PUBLISHED"
            job["youtube_video_id"] = yt_res["youtube_video_id"]
            job["youtube_url"] = yt_res["youtube_url"]
            job["published_at_utc"] = now_iso
            job["effective_live_at_utc"] = publish_at_utc or now_iso
            job["updated_at_utc"] = now_iso
            save_jobs(jobs_state)

            cover_line = (
                f"Cover Thumbnail (cover.jpg): {job['cover_drive_web_link']}\n"
                if job.get("cover_drive_web_link")
                else ""
            )
            confirm_body = (
                f"Confirmed! Your YouTube Short has been uploaded.\n\n"
                f"Title: {job.get('title')}\n"
                f"Mode: {'Scheduled for ' + human_pkt if publish_at_utc else 'Published IMMEDIATELY'}\n"
                f"YouTube URL: {yt_res['youtube_url']}\n"
                f"{cover_line}"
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
            save_jobs(jobs_state)
            date_val = job["date"]
            opt_num = job.get("option_number")
            # Seed day script_plan from batch option if this job came from PREVIEW
            if opt_num is not None:
                batch_data = read_json(REPO_ROOT / f"batches/{date_val}.json", {})
                opt_plan = next(
                    (o for o in batch_data.get("options", []) if int(o.get("option_number", -1)) == int(opt_num)),
                    None,
                )
                if opt_plan:
                    from scripts.core.config import get_day_dir
                    from scripts.core.state_store import write_json

                    write_json(get_day_dir(date_val) / "script_plan.json", opt_plan)

            generate_script(date_str=date_val, mock=mock, edit_feedback=feedback)
            assemble_video(date_str=date_val, mock=mock, option_num=opt_num)
            notify_and_backup(
                date_str=date_val,
                mock=mock,
                existing_job=job,
                option_num=opt_num,
            )
            any_change = True

    return any_change


def main() -> None:
    parser = argparse.ArgumentParser(description="Workflow 2: Gmail pitch picker, approval listener & velocity tracker.")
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
    _process_pending_batches(mock=args.mock)
    _process_pending_approvals(mock=args.mock)


if __name__ == "__main__":
    main()
