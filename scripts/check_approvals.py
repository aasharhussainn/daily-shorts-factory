"""Workflow 2 — Gmail Idea Thread & Pitch Listener, Long-First Quota Manager, Approval Listener & Velocity Tracker.

Supports:
  1. Per-Idea Standalone Gmail Threads (`[Long #1 · YYYY-MM-DD] ...` and `[Short #1 · YYYY-MM-DD] ...`):
       - `YES` / `APPROVE` / `PUBLISH` -> Produce & auto-schedule at peak active-viewer PKT hour
       - `NOW` / `APPROVE NOW`         -> Produce & publish IMMEDIATELY on YouTube
       - `PREVIEW`                     -> Produce & reply inside THIS SAME Gmail chat with preview + thumbnail
       - `EDIT: <feedback>`            -> Rewrite Short with feedback & send preview in THIS SAME chat
       - `CUSTOM: <topic>`             -> Produce a custom 14-17 min documentary topic right in a Long chat
       - `SKIP` / `NO`                 -> Dismiss idea cleanly
  2. Backward-Compatible Combined Daily Pitch Threads (`[Daily Pitch YYYY-MM-DD]`, e.g. Dec 29 thread):
       - `LONG 1, 2` / `LONG NOW 1` / `LONG PREVIEW 1` / `LONG CUSTOM: <topic>`
       - `PICK 1, 3, 5` / `PICK NOW 2, 4` / `PREVIEW 1, 2`
  3. Individual Preview Approval Threads (`PENDING_APPROVAL` jobs):
       - `YES` / `APPROVE` / `NOW` / `APPROVE NOW` / `EDIT: <feedback>`
  4. Strict Daily Upload Rules & Priority:
       - Pass 1 ALWAYS processes ALL Long Videos BEFORE Pass 2 processes Shorts.
       - Daily cap per UTC day: max 2 Long Videos + 3 Shorts OR 1 Long Video + 4 Shorts (total <= 5).
       - Strict deduplication by normalized title & (date, format, option_number).
       - Custom thumbnails (`thumbnails.set` with 3x processing retries) on BOTH Shorts (cover.jpg) & Long Videos (thumbnail.jpg).
       - Peak active-viewer scheduling without slot collisions + auto engagement comments + 1h/24h velocity snapshots.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
JOBS_PATH = REPO_ROOT / "state" / "jobs.json"
ANALYTICS_PATH = REPO_ROOT / "state" / "analytics_history.json"

# Daily YouTube upload policy (fits free 10,000-unit API quota AND user's exact 3+2 / 4+1 rule)
MAX_FREE_YT_UPLOADS_PER_UTC_DAY = 5
MAX_DAILY_LONG_UPLOADS = 2
MAX_DAILY_SHORT_UPLOADS = 4  # If 2 Longs uploaded -> Shorts automatically cap at 3 (5 - 2 = 3)
DEFAULT_LONGFORM_SLOTS = ["21:00", "19:00", "22:30", "17:00"]
DEFAULT_SHORT_SLOTS = ["20:00", "22:00", "18:00", "23:30"]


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


def _is_active_idea_thread(th: dict[str, Any], now: datetime) -> bool:
    if th.get("status") != "AWAITING_ACTION":
        return False
    created = _parse_iso(th.get("created_at_utc"))
    if created and (now - created) > timedelta(days=7):
        return False
    return True


def _normalize_title(title: str | None) -> str:
    s = re.sub(r"#\w+", "", str(title or "").lower())
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _youtube_quota_date_str(dt: datetime | None = None) -> str:
    """Return YYYY-MM-DD in YouTube Data API v3's real quota timezone (Pacific Time, resets ~1:00 PM PKT)."""
    from zoneinfo import ZoneInfo

    try:
        pt_tz = ZoneInfo("America/Los_Angeles")
    except Exception:
        pt_tz = timezone(timedelta(hours=-8))
    ref = dt or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    return ref.astimezone(pt_tz).strftime("%Y-%m-%d")


def _count_uploads_today_by_format(jobs: list[dict[str, Any]]) -> dict[str, int]:
    """Count today's YouTube API quota-day (Pacific Time) published uploads split by longform vs short."""
    today_pt = _youtube_quota_date_str()
    long_cnt = 0
    short_cnt = 0
    for j in jobs:
        if j.get("status") != "PUBLISHED":
            continue
        pub_dt = _parse_iso(j.get("published_at_utc"))
        if pub_dt and _youtube_quota_date_str(pub_dt) == today_pt:
            if j.get("format") == "longform":
                long_cnt += 1
            else:
                short_cnt += 1
    return {"total": long_cnt + short_cnt, "long": long_cnt, "short": short_cnt}


def _check_daily_upload_quota(jobs: list[dict[str, Any]], fmt: str) -> tuple[bool, str]:
    """Enforce exact daily policy: max (3 Reels + 2 Long Videos) OR (4 Reels + 1 Long Video) per YT quota day."""
    counts = _count_uploads_today_by_format(jobs)
    total = counts["total"]
    long_cnt = counts["long"]
    short_cnt = counts["short"]

    if total >= MAX_FREE_YT_UPLOADS_PER_UTC_DAY:
        return (
            False,
            f"Daily YouTube upload cap reached ({total}/{MAX_FREE_YT_UPLOADS_PER_UTC_DAY}: "
            f"{long_cnt} Long + {short_cnt} Reels in today's YouTube quota window). Allowed max is 3 Reels + 2 Long OR 4 Reels + 1 Long. "
            "Quota resets daily at 1:00 PM PKT (midnight Pacific Time) — reply again then, or reply PREVIEW to save to Google Drive!",
        )

    if fmt == "longform":
        if long_cnt >= MAX_DAILY_LONG_UPLOADS:
            return (
                False,
                f"Daily Long Video limit reached ({long_cnt}/{MAX_DAILY_LONG_UPLOADS} Long Videos uploaded today). "
                "Quota resets daily at 1:00 PM PKT — reply again then, or reply PREVIEW to render to Google Drive now.",
            )
        return True, ""

    # Short / Reel limit: max 3 if 2 Long Videos already uploaded, else max 4 (reserving >=1 slot for Long!)
    short_cap_today = 3 if long_cnt >= 2 else MAX_DAILY_SHORT_UPLOADS
    if short_cnt >= short_cap_today:
        return (
            False,
            f"Daily Reels limit reached ({short_cnt}/{short_cap_today} Reels, {long_cnt}/2 Long Videos today). "
            "Your daily rule is max 3 Reels + 2 Long OR 4 Reels + 1 Long (at least 1 Long slot is always reserved). "
            "Quota resets daily at 1:00 PM PKT!",
        )
    return True, ""


def _find_duplicate_published_job(
    jobs: list[dict[str, Any]],
    fmt: str,
    title: str,
    date_val: str | None = None,
    option_number: int | None = None,
    lookback_days: int = 14,
) -> dict[str, Any] | None:
    """Detect if the same Short or Long Video was already uploaded recently to prevent duplicates."""
    norm_target = _normalize_title(title)
    cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)

    for j in reversed(jobs):
        if j.get("status") != "PUBLISHED":
            continue
        j_fmt = "longform" if j.get("format") == "longform" else "short"
        if j_fmt != fmt:
            continue
        pub_dt = _parse_iso(j.get("published_at_utc") or j.get("created_at_utc"))
        if pub_dt and pub_dt < cutoff:
            continue

        # 1. Match on normalized title
        if norm_target and _normalize_title(j.get("title")) == norm_target:
            return j

        # 2. Match on exact (date, format, option_number)
        if (
            date_val
            and option_number is not None
            and j.get("date") == date_val
            and j.get("option_number") is not None
            and int(j["option_number"]) == int(option_number)
        ):
            return j

    return None


def _booked_future_isos(jobs: list[dict[str, Any]]) -> list[str]:
    """Collect already-scheduled future publish timestamps so new videos never collide on the same slot."""
    now = datetime.now(timezone.utc)
    booked: list[str] = []
    for j in jobs:
        if j.get("status") != "PUBLISHED":
            continue
        ts = j.get("effective_live_at_utc") or j.get("recommended_publish_at")
        dt = _parse_iso(ts)
        if dt and dt > now - timedelta(minutes=30):
            booked.append(str(ts))
    return booked


def _choose_active_viewer_slot(
    memory: dict[str, Any],
    jobs: list[dict[str, Any]],
    is_longform: bool,
    min_lead_minutes: int = 20,
) -> tuple[str, str, str, str]:
    """Pick the next collision-free peak active-viewer PKT slot and return (slot_pkt, iso_utc, human_pkt, reason)."""
    from scripts.core.config import pick_next_peak_slot_utc

    if is_longform:
        ranked = list(memory.get("ranked_longform_slots_pkt") or DEFAULT_LONGFORM_SLOTS)
    else:
        primary = str(memory.get("optimal_publish_hour_pkt") or "20:00")
        ranked = [primary] + [
            s for s in (memory.get("ranked_peak_slots_pkt") or DEFAULT_SHORT_SLOTS) if s != primary
        ]

    booked = _booked_future_isos(jobs)
    slot_pkt, iso_utc, human_pkt = pick_next_peak_slot_utc(
        ranked_slots_pkt=ranked,
        already_scheduled_isos=booked,
        min_lead_minutes=min_lead_minutes,
        min_gap_minutes=75,
    )
    reason = str(
        memory.get("active_viewer_window_summary")
        or f"Peak active-viewer window ({slot_pkt} PKT)"
    )
    return slot_pkt, iso_utc, human_pkt, reason


def _needs_work() -> tuple[bool, str]:
    """Ultra-fast stdlib-only check to save GitHub Actions minutes."""
    if not JOBS_PATH.exists():
        return False, "No jobs.json found."
    jobs_data = json.loads(JOBS_PATH.read_text(encoding="utf-8"))
    jobs = jobs_data.get("jobs", [])
    batches = jobs_data.get("batches", [])
    idea_threads = jobs_data.get("idea_threads", [])
    now = datetime.now(timezone.utc)

    active_ideas = [t for t in idea_threads if _is_active_idea_thread(t, now)]
    active_batches = [b for b in batches if _is_active_batch(b, now)]
    pending = [j for j in jobs if j.get("status") == "PENDING_APPROVAL"]
    if active_ideas or active_batches or pending:
        parts = []
        if active_ideas:
            parts.append(f"{len(active_ideas)} idea chat thread(s) awaiting YES/NOW/PREVIEW/SKIP")
        if active_batches:
            parts.append(f"{len(active_batches)} legacy pitch batch(es) awaiting PICK/LONG/PREVIEW")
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
        if 0.05 <= age_hours <= 4.0 and j.get("engagement_comment") and j.get("engagement_comment_posted") is False:
            return True, f"Video {j['youtube_video_id']} is now live and needs its starter engagement comment."
        rec = history_videos.get(j["youtube_video_id"], {})
        if 0.85 <= age_hours <= 4.0 and rec.get("views_1h") is None:
            return True, f"Video {j['youtube_video_id']} needs 1-hour view velocity snapshot."
        if 23.0 <= age_hours <= 36.0 and rec.get("views_24h") is None:
            return True, f"Video {j['youtube_video_id']} needs 24-hour view velocity snapshot."

    return False, "No active idea threads, no active batches, no pending approvals, and no due 1h/24h snapshots."


def _run_velocity_snapshots(mock: bool = False) -> bool:
    from scripts.core.config import now_utc
    from scripts.core.google_auth import build_youtube_service, has_google_oauth_config
    from scripts.core.state_store import (
        load_analytics_history,
        load_jobs,
        save_analytics_history,
        save_jobs,
    )
    from scripts.youtube_uploader import post_engagement_comment

    jobs_state = load_jobs()
    jobs = jobs_state.get("jobs", [])
    history = load_analytics_history()
    by_vid = {v["youtube_video_id"]: v for v in history.get("videos", []) if v.get("youtube_video_id")}
    now = now_utc()

    due_1h: list[dict[str, Any]] = []
    due_24h: list[dict[str, Any]] = []
    due_comments: list[dict[str, Any]] = []

    for j in jobs:
        if j.get("status") != "PUBLISHED" or not j.get("youtube_video_id"):
            continue
        pub_dt = _parse_iso(j.get("effective_live_at_utc") or j.get("published_at_utc"))
        if not pub_dt:
            continue
        age_hours = (now - pub_dt).total_seconds() / 3600.0
        if 0.05 <= age_hours <= 4.0 and j.get("engagement_comment") and j.get("engagement_comment_posted") is False:
            due_comments.append(j)
        rec = by_vid.get(j["youtube_video_id"], {})
        if 0.85 <= age_hours <= 4.0 and rec.get("views_1h") is None:
            due_1h.append(j)
        if 23.0 <= age_hours <= 36.0 and rec.get("views_24h") is None:
            due_24h.append(j)

    # Auto-post starter engagement comments for scheduled videos that just flipped live!
    if due_comments and not mock and has_google_oauth_config():
        yt_c = build_youtube_service()
        comment_updated = False
        for j in due_comments:
            ok = post_engagement_comment(j["youtube_video_id"], j["engagement_comment"], youtube_service=yt_c)
            if ok:
                j["engagement_comment_posted"] = True
                j["updated_at_utc"] = now.isoformat()
                comment_updated = True
        if comment_updated:
            save_jobs(jobs_state)

    target_ids = list({j["youtube_video_id"] for j in due_1h + due_24h})
    if not target_ids:
        return bool(due_comments)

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
                "duration_sec": j.get("target_duration_sec", 34),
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


def _process_idea_threads(
    mock: bool = False,
    target_format: str | None = None,
    cached_replies: dict[str, dict[str, Any]] | None = None,
) -> bool:
    """Process replies inside standalone per-idea Gmail threads (`[Long #...]` / `[Short #...]`).

    Called in 2 passes: Pass 1 (`target_format="longform"`) FIRST, Pass 2 (`target_format="short"`) SECOND.
    """
    from scripts.assemble_video import assemble_video
    from scripts.core.config import get_day_dir, now_utc
    from scripts.core.state_store import (
        load_jobs,
        load_performance_memory,
        read_json,
        save_jobs,
        write_json,
    )
    from scripts.drive_client import (
        backup_state_files,
        cleanup_old_published_longform_videos,
        upload_cover_to_published,
        upload_longform_thumb_to_pending,
        upload_longform_thumb_to_published,
        upload_longform_video_to_pending,
        upload_longform_video_to_published,
        upload_video_to_published,
    )
    from scripts.generate_script import generate_script
    from scripts.gmail_client import find_replies_for_idea_threads, send_email
    from scripts.longform.pipeline import produce_longform_documentary
    from scripts.notify_and_backup import notify_and_backup
    from scripts.youtube_uploader import upload_longform_to_youtube, upload_short_to_youtube

    jobs_state = load_jobs()
    idea_threads = jobs_state.get("idea_threads", [])
    now = now_utc()
    active_all = [t for t in idea_threads if _is_active_idea_thread(t, now)]
    if not active_all:
        return False

    if cached_replies is not None:
        replies_map = cached_replies
    elif mock:
        replies_map = {}
    else:
        replies_map = find_replies_for_idea_threads(active_all)

    if not replies_map:
        return False

    memory = load_performance_memory()
    any_change = False
    longform_published_any = False

    # Filter to requested pass format (Longs strictly before Shorts!)
    pass_threads = [
        t for t in active_all
        if t["idea_id"] in replies_map
        and (target_format is None or t.get("format") == target_format)
    ]

    for th in pass_threads:
        iid = th["idea_id"]
        reply = replies_map[iid]
        cmd = reply["command"]
        reply_mid = reply.get("reply_message_id", "")
        date_val = th["date"]
        fmt = "longform" if th.get("format") == "longform" else "short"
        opt_num = int(th.get("option_number", 1))
        batch_id = th.get("batch_id", "")
        orig_subj = th.get("email_subject", f"[{'Long' if fmt == 'longform' else 'Short'} #{opt_num} · {date_val}]")
        re_subj = orig_subj if orig_subj.lower().startswith("re:") else f"Re: {orig_subj}"

        if reply_mid and reply_mid not in th.setdefault("processed_reply_message_ids", []):
            th["processed_reply_message_ids"].append(reply_mid)

        # 1. SKIP / DISMISS
        if cmd == "SKIP":
            th["status"] = "SKIPPED"
            th["updated_at_utc"] = now_utc().isoformat()
            save_jobs(jobs_state)
            print(f"[idea-listener] Dismissed {iid} ({th.get('title')}) per user SKIP.")
            any_change = True
            continue

        batch_file = REPO_ROOT / th.get("batch_file", f"batches/{date_val}.json")
        batch_data = read_json(batch_file, {}) or {}

        # ======================================================================
        # A. LONG-FORM 14-17 MIN DOCUMENTARY IDEA THREAD
        # ======================================================================
        if fmt == "longform":
            is_preview = cmd in ("PREVIEW", "CUSTOM_PREVIEW")
            is_now = cmd in ("NOW", "CUSTOM_NOW")
            custom_topic = str(reply.get("topic") or "").strip()

            long_by_num = {int(o["option_number"]): o for o in batch_data.get("longform_options", [])}
            lopt = long_by_num.get(opt_num, {})
            topic_str = custom_topic or str(lopt.get("topic") or lopt.get("title") or th.get("topic") or th.get("title"))
            niche_str = str(lopt.get("topic_category") or th.get("topic_category") or "geopolitics_world")
            slot_tag = f"custom_{uuid.uuid4().hex[:5]}" if custom_topic else f"L{opt_num}"

            # Duplicate guard (skip only when publishing, not custom topics)
            if not is_preview and not custom_topic:
                dup = _find_duplicate_published_job(
                    jobs_state["jobs"], fmt="longform", title=topic_str, date_val=date_val, option_number=opt_num
                )
                if dup:
                    msg = (
                        f"Already published earlier — skipped duplicate Long Video upload!\n\n"
                        f"Title:       {dup.get('title')}\n"
                        f"YouTube URL: {dup.get('youtube_url')}\n"
                    )
                    if not mock:
                        bot_mid = send_email(
                            subject=re_subj,
                            body_text=msg,
                            in_reply_to=reply_mid or th.get("email_message_id"),
                            references=th.get("email_message_id"),
                        )
                        th["latest_bot_message_id"] = bot_mid
                    th["status"] = "PUBLISHED"
                    th["updated_at_utc"] = now_utc().isoformat()
                    save_jobs(jobs_state)
                    any_change = True
                    continue

            # Quota guard before rendering/uploading
            if not is_preview and not mock:
                allowed, quota_msg = _check_daily_upload_quota(jobs_state["jobs"], fmt="longform")
                if not allowed:
                    bot_mid = send_email(
                        subject=re_subj,
                        body_text=f"Paused for today's quota:\n\n{quota_msg}\n",
                        in_reply_to=reply_mid or th.get("email_message_id"),
                        references=th.get("email_message_id"),
                    )
                    th["latest_bot_message_id"] = bot_mid
                    th["updated_at_utc"] = now_utc().isoformat()
                    save_jobs(jobs_state)
                    any_change = True
                    continue

            print(f"[idea-listener] Producing 14-17 min Documentary ({iid}): '{topic_str}'...")
            doc_res = produce_longform_documentary(
                topic=topic_str,
                niche=niche_str,
                date_str=date_val,
                slot_tag=slot_tag,
                mock=mock,
                short_demo=mock,
            )
            video_path = Path(doc_res["video_path"])
            thumb_path = Path(doc_res["thumbnail_path"])
            qa = doc_res["qa_report"]
            dur_min = float(doc_res["duration_sec"]) / 60.0

            slot_pkt, iso_utc, human_pkt, viewer_reason = _choose_active_viewer_slot(
                memory, jobs_state["jobs"], is_longform=True, min_lead_minutes=20
            )

            if is_preview:
                if mock:
                    drive_vid = {"drive_file_id": f"MOCK_LP_{slot_tag}", "drive_web_link": "https://drive.google.com/mock"}
                    drive_th = {"drive_file_id": f"MOCK_LT_{slot_tag}", "drive_web_link": "https://drive.google.com/mock"}
                    bot_mid = f"<mock-long-prev-{slot_tag}@local>"
                else:
                    drive_vid = upload_longform_video_to_pending(video_path)
                    drive_th = (
                        upload_longform_thumb_to_pending(thumb_path)
                        if thumb_path.exists()
                        else {"drive_file_id": None, "drive_web_link": "(n/a)"}
                    )
                    prev_body = (
                        f"Your 16:9 Documentary Preview ({dur_min:.1f} min) is ready on Google Drive!\n\n"
                        f"REPLY RIGHT HERE IN THIS CHAT:\n"
                        f"  • YES (or APPROVE) -> Schedule on YouTube for {human_pkt} ({viewer_reason})\n"
                        f"  • NOW              -> Publish IMMEDIATELY on YouTube\n\n"
                        f"Watch Full Video (Drive): {drive_vid['drive_web_link']}\n"
                        f"Thumbnail (attached):     {drive_th['drive_web_link']}\n"
                        f"Wikipedia Photos Used:    {doc_res['wikipedia_photo_count']}/{doc_res['total_beats']} beats\n"
                        f"Automated QA:             {'PASS' if qa.get('passed') else 'WARN'}\n\n"
                        f"Title:\n{doc_res['title']}\n\n"
                        f"Chapters:\n" + "\n".join(doc_res["chapters"]) + "\n"
                    )
                    bot_mid = send_email(
                        subject=re_subj,
                        body_text=prev_body,
                        attachments=[thumb_path] if thumb_path.exists() else None,
                        in_reply_to=reply_mid or th.get("email_message_id"),
                        references=th.get("email_message_id"),
                    )

                now_iso = now_utc().isoformat()
                pending_job = {
                    "job_id": f"long-{date_val}-{slot_tag}-{uuid.uuid4().hex[:6]}",
                    "format": "longform",
                    "date": date_val,
                    "batch_id": batch_id,
                    "idea_id": iid,
                    "option_number": None if custom_topic else opt_num,
                    "created_at_utc": now_iso,
                    "updated_at_utc": now_iso,
                    "status": "PENDING_APPROVAL",
                    "drive_file_id": drive_vid["drive_file_id"],
                    "drive_web_link": drive_vid["drive_web_link"],
                    "cover_drive_file_id": drive_th["drive_file_id"],
                    "cover_drive_web_link": drive_th["drive_web_link"],
                    "title": doc_res["title"],
                    "description": doc_res["description"],
                    "tags": doc_res["tags"],
                    "topic_category": doc_res["topic_category"],
                    "hook_style": "documentary_hook",
                    "engagement_comment": doc_res.get("engagement_comment", ""),
                    "alt_titles": doc_res.get("alt_titles", []),
                    "target_duration_sec": int(round(float(doc_res["duration_sec"]))),
                    "recommended_publish_at": iso_utc,
                    "publish_slot_pkt": slot_pkt,
                    "email_subject": orig_subj,
                    "email_message_id": th.get("email_message_id", bot_mid),
                    "latest_bot_message_id": bot_mid,
                    "processed_reply_message_ids": [reply_mid] if reply_mid else [],
                    "revision_count": 0,
                    "youtube_video_id": None,
                    "youtube_url": None,
                    "published_at_utc": None,
                }
                jobs_state["jobs"].append(pending_job)
                th["status"] = "IN_PREVIEW"
                th["latest_bot_message_id"] = bot_mid
                th["updated_at_utc"] = now_iso
                save_jobs(jobs_state)
                any_change = True
            else:
                publish_at_utc = None if is_now else iso_utc
                if mock:
                    drive_vid = {"drive_file_id": f"MOCK_LPUB_{slot_tag}", "drive_web_link": "https://drive.google.com/mock"}
                    drive_th = {"drive_file_id": f"MOCK_LTH_{slot_tag}", "drive_web_link": "https://drive.google.com/mock"}
                    yt_res = {
                        "youtube_video_id": f"MOCK_LONG_{slot_tag}",
                        "youtube_url": f"https://www.youtube.com/watch?v=MOCK_{slot_tag}",
                        "thumbnail_uploaded": True,
                        "engagement_comment": doc_res.get("engagement_comment", ""),
                        "engagement_comment_posted": False,
                    }
                else:
                    drive_vid = upload_longform_video_to_published(video_path)
                    drive_th = (
                        upload_longform_thumb_to_published(thumb_path)
                        if thumb_path.exists()
                        else {"drive_file_id": None, "drive_web_link": "(n/a)"}
                    )
                    yt_res = upload_longform_to_youtube(
                        video_path=video_path,
                        title=doc_res["title"],
                        description=doc_res["description"],
                        tags=doc_res["tags"],
                        thumbnail_path=thumb_path if thumb_path.exists() else None,
                        publish_at_utc=publish_at_utc,
                        engagement_comment=doc_res.get("engagement_comment"),
                    )

                longform_published_any = True
                now_iso = now_utc().isoformat()
                pub_long_job = {
                    "job_id": f"long-{date_val}-{slot_tag}-{uuid.uuid4().hex[:6]}",
                    "format": "longform",
                    "date": date_val,
                    "batch_id": batch_id,
                    "idea_id": iid,
                    "option_number": None if custom_topic else opt_num,
                    "created_at_utc": now_iso,
                    "updated_at_utc": now_iso,
                    "status": "PUBLISHED",
                    "drive_file_id": drive_vid["drive_file_id"],
                    "drive_web_link": drive_vid["drive_web_link"],
                    "cover_drive_file_id": drive_th["drive_file_id"],
                    "cover_drive_web_link": drive_th["drive_web_link"],
                    "title": doc_res["title"],
                    "description": doc_res["description"],
                    "tags": doc_res["tags"],
                    "topic_category": doc_res["topic_category"],
                    "hook_style": "documentary_hook",
                    "target_duration_sec": int(round(float(doc_res["duration_sec"]))),
                    "recommended_publish_at": publish_at_utc or now_iso,
                    "publish_slot_pkt": slot_pkt,
                    "email_subject": orig_subj,
                    "email_message_id": th.get("email_message_id", ""),
                    "latest_bot_message_id": th.get("latest_bot_message_id", ""),
                    "processed_reply_message_ids": [reply_mid] if reply_mid else [],
                    "revision_count": 0,
                    "youtube_video_id": yt_res["youtube_video_id"],
                    "youtube_url": yt_res["youtube_url"],
                    "thumbnail_uploaded": bool(yt_res.get("thumbnail_uploaded", False)),
                    "engagement_comment": yt_res.get("engagement_comment") or doc_res.get("engagement_comment", ""),
                    "engagement_comment_posted": bool(yt_res.get("engagement_comment_posted", False)),
                    "published_at_utc": now_iso,
                    "effective_live_at_utc": publish_at_utc or now_iso,
                }
                jobs_state["jobs"].append(pub_long_job)
                th["status"] = "PUBLISHED"
                th["youtube_url"] = yt_res["youtube_url"]
                th["updated_at_utc"] = now_iso

                alt_line = (
                    f"A/B Alt Titles:  {' | '.join(doc_res.get('alt_titles') or [])}\n"
                    if doc_res.get("alt_titles")
                    else ""
                )
                confirm_body = (
                    f"Done! Your 14–17 min Documentary ({dur_min:.1f} min) is uploaded to YouTube!\n\n"
                    f"Title:           {doc_res['title']}\n"
                    f"Release Time:    {'Scheduled for ' + human_pkt + ' (' + viewer_reason + ')' if publish_at_utc else 'Published IMMEDIATELY (LIVE)'}\n"
                    f"YouTube URL:     {yt_res['youtube_url']}\n"
                    f"{alt_line}"
                    f"Custom Thumb:    {'Applied via YouTube API' if yt_res.get('thumbnail_uploaded') else 'Attached below (verify phone in YT Studio if needed)'}\n"
                    f"Drive MP4:       {drive_vid['drive_web_link']}\n"
                    f"Thumbnail JPG:   {drive_th['drive_web_link']}\n"
                    f"Wikipedia Media: {doc_res['wikipedia_photo_count']}/{doc_res['total_beats']} real photos\n"
                    f"Automated QA:    {'PASS' if qa.get('passed') else 'WARN'}\n"
                )
                if not mock:
                    bot_mid = send_email(
                        subject=re_subj,
                        body_text=confirm_body,
                        attachments=[thumb_path] if thumb_path.exists() else None,
                        in_reply_to=reply_mid or th.get("email_message_id"),
                        references=th.get("email_message_id"),
                    )
                    th["latest_bot_message_id"] = bot_mid
                save_jobs(jobs_state)
                any_change = True

        # ======================================================================
        # B. SHORT / REEL IDEA THREAD
        # ======================================================================
        else:
            options_by_num = {int(o["option_number"]): o for o in batch_data.get("options", [])}
            opt = options_by_num.get(opt_num)
            if not opt:
                print(f"[idea-listener] Missing Short option #{opt_num} in {batch_file}; skipping {iid}.")
                continue

            if cmd == "EDIT":
                feedback = str(reply.get("feedback") or "").strip()
                print(f"[idea-listener] Rewriting Short {iid} with feedback: '{feedback}'...")
                write_json(get_day_dir(date_val) / "script_plan.json", opt)
                revised_plan = generate_script(date_str=date_val, mock=mock, edit_feedback=feedback)
                assemble_video(date_str=date_val, mock=mock, plan_override=revised_plan, option_num=opt_num)
                job_rec = notify_and_backup(
                    date_str=date_val,
                    mock=mock,
                    memory_override=memory,
                    plan_override=revised_plan,
                    option_num=opt_num,
                    batch_id=batch_id,
                    reply_thread_subject=orig_subj,
                    reply_in_reply_to=reply_mid or th.get("email_message_id"),
                    reply_references=th.get("email_message_id"),
                    idea_id=iid,
                )
                jobs_state = load_jobs()
                for t_ref in jobs_state.get("idea_threads", []):
                    if t_ref.get("idea_id") == iid:
                        t_ref["status"] = "IN_PREVIEW"
                        t_ref["latest_bot_message_id"] = job_rec.get("latest_bot_message_id", "")
                        t_ref["updated_at_utc"] = now_utc().isoformat()
                        if reply_mid and reply_mid not in t_ref.setdefault("processed_reply_message_ids", []):
                            t_ref["processed_reply_message_ids"].append(reply_mid)
                        break
                save_jobs(jobs_state)
                any_change = True
                continue

            if cmd == "PREVIEW":
                print(f"[idea-listener] Rendering Short PREVIEW {iid}: {opt.get('youtube_title')}...")
                assemble_video(date_str=date_val, mock=mock, plan_override=opt, option_num=opt_num)
                job_rec = notify_and_backup(
                    date_str=date_val,
                    mock=mock,
                    memory_override=memory,
                    plan_override=opt,
                    option_num=opt_num,
                    batch_id=batch_id,
                    reply_thread_subject=orig_subj,
                    reply_in_reply_to=reply_mid or th.get("email_message_id"),
                    reply_references=th.get("email_message_id"),
                    idea_id=iid,
                )
                jobs_state = load_jobs()
                for t_ref in jobs_state.get("idea_threads", []):
                    if t_ref.get("idea_id") == iid:
                        t_ref["status"] = "IN_PREVIEW"
                        t_ref["latest_bot_message_id"] = job_rec.get("latest_bot_message_id", "")
                        t_ref["updated_at_utc"] = now_utc().isoformat()
                        if reply_mid and reply_mid not in t_ref.setdefault("processed_reply_message_ids", []):
                            t_ref["processed_reply_message_ids"].append(reply_mid)
                        break
                save_jobs(jobs_state)
                any_change = True
                continue

            # APPROVE or NOW -> Deduplicate & Check Daily Quota first!
            dup = _find_duplicate_published_job(
                jobs_state["jobs"],
                fmt="short",
                title=str(opt.get("youtube_title") or th.get("title")),
                date_val=date_val,
                option_number=opt_num,
            )
            if dup:
                msg = (
                    f"Already published earlier — skipped duplicate Short upload!\n\n"
                    f"Title:       {dup.get('title')}\n"
                    f"YouTube URL: {dup.get('youtube_url')}\n"
                )
                if not mock:
                    bot_mid = send_email(
                        subject=re_subj,
                        body_text=msg,
                        in_reply_to=reply_mid or th.get("email_message_id"),
                        references=th.get("email_message_id"),
                    )
                    th["latest_bot_message_id"] = bot_mid
                th["status"] = "PUBLISHED"
                th["updated_at_utc"] = now_utc().isoformat()
                save_jobs(jobs_state)
                any_change = True
                continue

            if not mock:
                allowed, quota_msg = _check_daily_upload_quota(jobs_state["jobs"], fmt="short")
                if not allowed:
                    bot_mid = send_email(
                        subject=re_subj,
                        body_text=f"Paused for today's quota:\n\n{quota_msg}\n",
                        in_reply_to=reply_mid or th.get("email_message_id"),
                        references=th.get("email_message_id"),
                    )
                    th["latest_bot_message_id"] = bot_mid
                    th["updated_at_utc"] = now_utc().isoformat()
                    save_jobs(jobs_state)
                    any_change = True
                    continue

            print(f"[idea-listener] Rendering SHORT {iid}: {opt.get('youtube_title')}...")
            assemble_res = assemble_video(date_str=date_val, mock=mock, plan_override=opt, option_num=opt_num)
            video_path = Path(assemble_res["video_path"])
            cover_path = Path(assemble_res["cover_path"])
            qa = assemble_res["qa_report"]

            slot_pkt, iso_utc, human_pkt, viewer_reason = _choose_active_viewer_slot(
                memory, jobs_state["jobs"], is_longform=False, min_lead_minutes=15
            )
            publish_at_utc = None if cmd == "NOW" else iso_utc

            if mock:
                drive_vid = {"drive_file_id": f"MOCK_VID_{opt_num}", "drive_web_link": "https://drive.google.com/mock"}
                drive_cov = {"drive_file_id": f"MOCK_COV_{opt_num}", "drive_web_link": "https://drive.google.com/mock"}
                yt_res = {
                    "youtube_video_id": f"MOCK_YT_{opt_num}",
                    "youtube_url": f"https://www.youtube.com/shorts/MOCK_{opt_num}",
                    "thumbnail_uploaded": True,
                    "engagement_comment": opt.get("engagement_comment", ""),
                    "engagement_comment_posted": False,
                }
            else:
                drive_vid = upload_video_to_published(video_path, filename=f"daily_short_{date_val}_opt{opt_num}.mp4")
                drive_cov = (
                    upload_cover_to_published(cover_path, filename=f"daily_short_{date_val}_opt{opt_num}_cover.jpg")
                    if cover_path.exists()
                    else {"drive_file_id": None, "drive_web_link": "(n/a)"}
                )
                yt_res = upload_short_to_youtube(
                    video_path=video_path,
                    title=opt.get("youtube_title", f"Daily Short #{opt_num} #Shorts"),
                    description=opt.get("youtube_description", "#Shorts"),
                    tags=opt.get("youtube_tags", []),
                    publish_at_utc=publish_at_utc,
                    engagement_comment=opt.get("engagement_comment"),
                    cover_path=cover_path if cover_path.exists() else None,
                )

            now_iso = now_utc().isoformat()
            pub_job = {
                "job_id": f"job-{date_val}-opt{opt_num}-{uuid.uuid4().hex[:6]}",
                "format": "short",
                "date": date_val,
                "batch_id": batch_id,
                "idea_id": iid,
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
                "target_duration_sec": int(qa.get("checks", {}).get("duration_sec", {}).get("value") or 34),
                "recommended_publish_at": publish_at_utc or now_iso,
                "publish_slot_pkt": slot_pkt,
                "email_subject": orig_subj,
                "email_message_id": th.get("email_message_id", ""),
                "latest_bot_message_id": th.get("latest_bot_message_id", ""),
                "processed_reply_message_ids": [reply_mid] if reply_mid else [],
                "revision_count": 0,
                "youtube_video_id": yt_res["youtube_video_id"],
                "youtube_url": yt_res["youtube_url"],
                "thumbnail_uploaded": bool(yt_res.get("thumbnail_uploaded", False)),
                "engagement_comment": yt_res.get("engagement_comment") or opt.get("engagement_comment", ""),
                "engagement_comment_posted": bool(yt_res.get("engagement_comment_posted", False)),
                "published_at_utc": now_iso,
                "effective_live_at_utc": publish_at_utc or now_iso,
            }
            jobs_state["jobs"].append(pub_job)
            th["status"] = "PUBLISHED"
            th["youtube_url"] = yt_res["youtube_url"]
            th["updated_at_utc"] = now_iso

            alt_line = (
                f"A/B Alt Titles:  {' | '.join(opt.get('alt_titles') or [])}\n"
                if opt.get("alt_titles")
                else ""
            )
            confirm_body = (
                f"Done! Your YouTube Short is uploaded!\n\n"
                f"Title:           {opt.get('youtube_title', '')}\n"
                f"Release Time:    {'Scheduled for ' + human_pkt + ' (' + viewer_reason + ')' if publish_at_utc else 'Published IMMEDIATELY (LIVE)'}\n"
                f"YouTube URL:     {yt_res['youtube_url']}\n"
                f"{alt_line}"
                f"Custom Cover:    {'Applied via YouTube API + 1.85s baked-in fallback' if yt_res.get('thumbnail_uploaded') else '1.85s baked-in cover overlay + cover.jpg attached below'}\n"
                f"Drive MP4:       {drive_vid['drive_web_link']}\n"
                f"Cover JPG:       {drive_cov['drive_web_link']}\n"
                f"Automated QA:    {'PASS' if qa.get('passed') else 'WARN'}\n"
            )
            if not mock:
                bot_mid = send_email(
                    subject=re_subj,
                    body_text=confirm_body,
                    attachments=[cover_path] if cover_path.exists() else None,
                    in_reply_to=reply_mid or th.get("email_message_id"),
                    references=th.get("email_message_id"),
                )
                th["latest_bot_message_id"] = bot_mid
            save_jobs(jobs_state)
            any_change = True

    if any_change and not mock:
        if longform_published_any:
            try:
                cleanup_old_published_longform_videos(retention_days=7)
            except Exception as exc:
                print(f"[drive] Non-fatal 7-day cleanup warning: {exc}")
        try:
            backup_state_files()
        except Exception as exc:
            print(f"[idea-listener] Non-fatal Drive state backup warning: {exc}")

    return any_change


def _process_pending_batches(
    mock: bool = False,
    target_format: str | None = None,
    cached_replies: dict[str, dict[str, Any]] | None = None,
    batch_summaries: dict[str, dict[str, Any]] | None = None,
) -> bool:
    """Backward-compatible processor for legacy combined `[Daily Pitch YYYY-MM-DD]` threads (e.g. Dec 29).

    Supports 2-pass execution: Pass 1 (`target_format="longform"`) runs LONG commands FIRST;
    Pass 2 (`target_format="short"`) runs PICK/PREVIEW commands SECOND, then sends the consolidated reply.
    """
    from scripts.assemble_video import assemble_video
    from scripts.core.config import now_utc
    from scripts.core.state_store import (
        load_jobs,
        load_performance_memory,
        read_json,
        save_jobs,
    )
    from scripts.drive_client import (
        backup_state_files,
        cleanup_old_published_longform_videos,
        upload_cover_to_published,
        upload_longform_thumb_to_pending,
        upload_longform_thumb_to_published,
        upload_longform_video_to_pending,
        upload_longform_video_to_published,
        upload_video_to_published,
    )
    from scripts.gmail_client import find_reply_for_batch, send_email
    from scripts.longform.pipeline import produce_longform_documentary
    from scripts.notify_and_backup import notify_and_backup
    from scripts.youtube_uploader import upload_longform_to_youtube, upload_short_to_youtube

    jobs_state = load_jobs()
    batches = jobs_state.get("batches", [])
    now = now_utc()
    active_batches = [b for b in batches if _is_active_batch(b, now)]
    if not active_batches:
        return False

    memory = load_performance_memory()
    any_change = False

    for batch in active_batches:
        batch_id = batch["batch_id"]
        date_val = batch["date"]

        if cached_replies is not None:
            reply = cached_replies.get(batch_id)
        else:
            print(f"[batch-listener] Checking Gmail replies for legacy batch {batch_id} ({date_val})...")
            reply = (
                {
                    "command": "PICK",
                    "picks": [1],
                    "commands": [{"command": "PICK", "picks": [1], "topic": "", "feedback": ""}],
                    "reply_message_id": "<mock-pick-reply>",
                }
                if mock
                else find_reply_for_batch(batch)
            )
        if not reply:
            continue

        commands: list[dict[str, Any]] = list(reply.get("commands") or [reply])
        # Always sort LONG commands before SHORT commands
        commands.sort(key=lambda c: 0 if str(c.get("command", "")).startswith("LONG") else 1)

        reply_mid = reply.get("reply_message_id", "")
        batch_file = REPO_ROOT / batch.get("batch_file", f"batches/{date_val}.json")
        batch_data = read_json(batch_file, {}) or {}
        options_by_num = {int(o["option_number"]): o for o in batch_data.get("options", [])}
        long_by_num = {int(o["option_number"]): o for o in batch_data.get("longform_options", [])}

        if batch_summaries is not None:
            acc = batch_summaries.setdefault(
                batch_id,
                {"lines": [], "attachments": [], "reply_mid": reply_mid, "long_pub": False},
            )
            summary_lines: list[str] = acc["lines"]
            image_attachments: list[Path] = acc["attachments"]
        else:
            summary_lines = []
            image_attachments = []

        handled_shorts = batch.setdefault("handled_options", {})
        handled_long = batch.setdefault("handled_longform_options", {})
        longform_published_any = False

        for cmd_obj in commands:
            cmd = cmd_obj["command"]
            is_long_cmd = cmd.startswith("LONG")
            if target_format == "longform" and not is_long_cmd:
                continue
            if target_format == "short" and is_long_cmd:
                continue

            picks: list[int] = cmd_obj.get("picks") or []
            custom_topic = str(cmd_obj.get("topic") or "").strip()

            # ------------------------------------------------------------------
            # A. LONG-FORM 14–17 MIN DOCUMENTARY COMMANDS (PASS 1)
            # ------------------------------------------------------------------
            if is_long_cmd:
                long_targets: list[tuple[str, str, str, str, int | None]] = []
                if cmd.startswith("LONG_CUSTOM"):
                    if custom_topic:
                        slug_id = uuid.uuid4().hex[:5]
                        long_targets.append(
                            (f"custom_{slug_id}", custom_topic, "geopolitics_world", f"custom:{custom_topic[:35]}", None)
                        )
                else:
                    for opt_num in picks[:MAX_DAILY_LONG_UPLOADS]:
                        if opt_num in long_by_num:
                            lo = long_by_num[opt_num]
                            long_targets.append(
                                (
                                    f"L{opt_num}",
                                    str(lo.get("topic") or lo.get("title")),
                                    str(lo.get("topic_category") or "geopolitics_world"),
                                    f"L{opt_num}",
                                    opt_num,
                                )
                            )

                for slot_tag, topic_str, niche_str, opt_key, l_opt_num in long_targets:
                    is_preview = cmd in ("LONG_PREVIEW", "LONG_CUSTOM_PREVIEW")
                    is_now = cmd in ("LONG_NOW", "LONG_CUSTOM_NOW")

                    if not is_preview and l_opt_num is not None:
                        dup = _find_duplicate_published_job(
                            jobs_state["jobs"], fmt="longform", title=topic_str, date_val=date_val, option_number=l_opt_num
                        )
                        if dup:
                            summary_lines.append(
                                f"[LONG {slot_tag}] SKIPPED DUPLICATE — already uploaded: {dup.get('youtube_url')}\n"
                            )
                            continue

                    if not is_preview and not mock:
                        allowed, quota_msg = _check_daily_upload_quota(jobs_state["jobs"], fmt="longform")
                        if not allowed:
                            summary_lines.append(f"[LONG {slot_tag}] SKIPPED UPLOAD — {quota_msg}\n")
                            continue

                    print(f"[batch-listener] Producing 14-17 min Documentary ({slot_tag}): '{topic_str}'...")
                    doc_res = produce_longform_documentary(
                        topic=topic_str,
                        niche=niche_str,
                        date_str=date_val,
                        slot_tag=slot_tag,
                        mock=mock,
                        short_demo=mock,
                    )
                    video_path = Path(doc_res["video_path"])
                    thumb_path = Path(doc_res["thumbnail_path"])
                    qa = doc_res["qa_report"]
                    if thumb_path.exists():
                        image_attachments.append(thumb_path)

                    slot_pkt, iso_utc, human_pkt, viewer_reason = _choose_active_viewer_slot(
                        memory, jobs_state["jobs"], is_longform=True, min_lead_minutes=20
                    )
                    dur_min = float(doc_res["duration_sec"]) / 60.0

                    if is_preview:
                        if mock:
                            drive_vid = {"drive_file_id": f"MOCK_LP_{slot_tag}", "drive_web_link": "https://drive.google.com/mock"}
                            drive_th = {"drive_file_id": f"MOCK_LT_{slot_tag}", "drive_web_link": "https://drive.google.com/mock"}
                            prev_mid = f"<mock-long-prev-{slot_tag}@local>"
                        else:
                            drive_vid = upload_longform_video_to_pending(video_path)
                            drive_th = (
                                upload_longform_thumb_to_pending(thumb_path)
                                if thumb_path.exists()
                                else {"drive_file_id": None, "drive_web_link": "(n/a)"}
                            )
                            prev_subj = f"[Daily Long {date_val} {slot_tag}] Ready to Publish — {doc_res['title']}"
                            prev_body = (
                                f"Your 16:9 Documentary Preview ({dur_min:.1f} min) is ready on Google Drive!\n\n"
                                f"HOW TO REPLY TO THIS EMAIL:\n"
                                f"  - Reply 'YES' (or 'APPROVE') -> Schedule on YouTube for {human_pkt} ({viewer_reason})\n"
                                f"  - Reply 'NOW'                -> Publish IMMEDIATELY on YouTube\n\n"
                                f"Watch Full Video (Google Drive): {drive_vid['drive_web_link']}\n"
                                f"Thumbnail (1280x720 attached):   {drive_th['drive_web_link']}\n"
                                f"Wikipedia/Wikimedia Photos Used: {doc_res['wikipedia_photo_count']}/{doc_res['total_beats']} beats\n"
                                f"Automated QA:                    {'PASS' if qa.get('passed') else 'WARN'}\n\n"
                                f"Title:\n{doc_res['title']}\n\n"
                                f"Chapters:\n" + "\n".join(doc_res["chapters"]) + "\n"
                            )
                            prev_mid = send_email(
                                subject=prev_subj,
                                body_text=prev_body,
                                attachments=[thumb_path] if thumb_path.exists() else None,
                            )

                        now_iso = now_utc().isoformat()
                        pending_job = {
                            "job_id": f"long-{date_val}-{slot_tag}-{uuid.uuid4().hex[:6]}",
                            "format": "longform",
                            "date": date_val,
                            "batch_id": batch_id,
                            "option_number": l_opt_num,
                            "created_at_utc": now_iso,
                            "updated_at_utc": now_iso,
                            "status": "PENDING_APPROVAL",
                            "drive_file_id": drive_vid["drive_file_id"],
                            "drive_web_link": drive_vid["drive_web_link"],
                            "cover_drive_file_id": drive_th["drive_file_id"],
                            "cover_drive_web_link": drive_th["drive_web_link"],
                            "title": doc_res["title"],
                            "description": doc_res["description"],
                            "tags": doc_res["tags"],
                            "topic_category": doc_res["topic_category"],
                            "hook_style": "documentary_hook",
                            "engagement_comment": doc_res.get("engagement_comment", ""),
                            "alt_titles": doc_res.get("alt_titles", []),
                            "target_duration_sec": int(round(float(doc_res["duration_sec"]))),
                            "recommended_publish_at": iso_utc,
                            "publish_slot_pkt": slot_pkt,
                            "email_subject": f"[Daily Long {date_val} {slot_tag}] Ready to Publish — {doc_res['title']}",
                            "email_message_id": prev_mid,
                            "latest_bot_message_id": prev_mid,
                            "processed_reply_message_ids": [],
                            "revision_count": 0,
                            "youtube_video_id": None,
                            "youtube_url": None,
                            "published_at_utc": None,
                        }
                        jobs_state["jobs"].append(pending_job)
                        handled_long[opt_key] = {"action": cmd, "job_id": pending_job["job_id"]}
                        save_jobs(jobs_state)
                        summary_lines.append(
                            f"[LONG PREVIEW {slot_tag}] {doc_res['title']} ({dur_min:.1f} min)\n"
                            f"  Status:     Preview email sent! Watch on Drive and reply YES or NOW.\n"
                            f"  Drive MP4:  {drive_vid['drive_web_link']}\n"
                            f"  Thumbnail:  {drive_th['drive_web_link']}\n"
                            f"  Wikipedia:  {doc_res['wikipedia_photo_count']}/{doc_res['total_beats']} real photos\n"
                        )
                    else:
                        publish_at_utc = None if is_now else iso_utc
                        if mock:
                            drive_vid = {"drive_file_id": f"MOCK_LPUB_{slot_tag}", "drive_web_link": "https://drive.google.com/mock"}
                            drive_th = {"drive_file_id": f"MOCK_LTH_{slot_tag}", "drive_web_link": "https://drive.google.com/mock"}
                            yt_res = {
                                "youtube_video_id": f"MOCK_LONG_{slot_tag}",
                                "youtube_url": f"https://www.youtube.com/watch?v=MOCK_{slot_tag}",
                                "thumbnail_uploaded": True,
                            }
                        else:
                            drive_vid = upload_longform_video_to_published(video_path)
                            drive_th = (
                                upload_longform_thumb_to_published(thumb_path)
                                if thumb_path.exists()
                                else {"drive_file_id": None, "drive_web_link": "(n/a)"}
                            )
                            yt_res = upload_longform_to_youtube(
                                video_path=video_path,
                                title=doc_res["title"],
                                description=doc_res["description"],
                                tags=doc_res["tags"],
                                thumbnail_path=thumb_path if thumb_path.exists() else None,
                                publish_at_utc=publish_at_utc,
                                engagement_comment=doc_res.get("engagement_comment"),
                            )
                        longform_published_any = True
                        if batch_summaries is not None:
                            batch_summaries[batch_id]["long_pub"] = True
                        now_iso = now_utc().isoformat()
                        pub_long_job = {
                            "job_id": f"long-{date_val}-{slot_tag}-{uuid.uuid4().hex[:6]}",
                            "format": "longform",
                            "date": date_val,
                            "batch_id": batch_id,
                            "option_number": l_opt_num,
                            "created_at_utc": now_iso,
                            "updated_at_utc": now_iso,
                            "status": "PUBLISHED",
                            "drive_file_id": drive_vid["drive_file_id"],
                            "drive_web_link": drive_vid["drive_web_link"],
                            "cover_drive_file_id": drive_th["drive_file_id"],
                            "cover_drive_web_link": drive_th["drive_web_link"],
                            "title": doc_res["title"],
                            "description": doc_res["description"],
                            "tags": doc_res["tags"],
                            "topic_category": doc_res["topic_category"],
                            "hook_style": "documentary_hook",
                            "target_duration_sec": int(round(float(doc_res["duration_sec"]))),
                            "recommended_publish_at": publish_at_utc or now_iso,
                            "publish_slot_pkt": slot_pkt,
                            "email_subject": batch.get("email_subject", ""),
                            "email_message_id": batch.get("email_message_id", ""),
                            "latest_bot_message_id": batch.get("latest_bot_message_id", ""),
                            "processed_reply_message_ids": [reply_mid] if reply_mid else [],
                            "revision_count": 0,
                            "youtube_video_id": yt_res["youtube_video_id"],
                            "youtube_url": yt_res["youtube_url"],
                            "thumbnail_uploaded": bool(yt_res.get("thumbnail_uploaded", False)),
                            "engagement_comment": yt_res.get("engagement_comment") or doc_res.get("engagement_comment", ""),
                            "engagement_comment_posted": bool(yt_res.get("engagement_comment_posted", False)),
                            "published_at_utc": now_iso,
                            "effective_live_at_utc": publish_at_utc or now_iso,
                        }
                        jobs_state["jobs"].append(pub_long_job)
                        handled_long[opt_key] = {"action": cmd, "youtube_url": yt_res["youtube_url"], "job_id": pub_long_job["job_id"]}
                        save_jobs(jobs_state)
                        alt_line = (
                            f"  A/B Alt Titles: {' | '.join(doc_res.get('alt_titles') or [])}\n"
                            if doc_res.get("alt_titles")
                            else ""
                        )
                        summary_lines.append(
                            f"[LONG VIDEO {slot_tag}] {doc_res['title']} ({dur_min:.1f} min)\n"
                            f"  Status:       {'Scheduled for ' + human_pkt + ' (' + viewer_reason + ')' if publish_at_utc else 'Published IMMEDIATELY (LIVE)'}\n"
                            f"  YouTube URL:  {yt_res['youtube_url']}\n"
                            f"{alt_line}"
                            f"  Drive MP4:    {drive_vid['drive_web_link']}\n"
                            f"  Thumbnail:    {drive_th['drive_web_link']} (API set: {yt_res.get('thumbnail_uploaded')})\n"
                            f"  Wikipedia:    {doc_res['wikipedia_photo_count']}/{doc_res['total_beats']} real photos\n"
                            f"  QA Check:     {'PASS' if qa.get('passed') else 'WARN'}\n"
                        )
                    any_change = True

            # ------------------------------------------------------------------
            # B. SHORTS COMMANDS (PASS 2 — ALWAYS AFTER LONG VIDEOS!)
            # ------------------------------------------------------------------
            elif cmd in ("PICK", "PICK_NOW"):
                valid_picks = [n for n in picks if n in options_by_num]
                for opt_num in valid_picks:
                    opt = options_by_num[opt_num]
                    dup = _find_duplicate_published_job(
                        jobs_state["jobs"],
                        fmt="short",
                        title=str(opt.get("youtube_title") or ""),
                        date_val=date_val,
                        option_number=opt_num,
                    )
                    if dup:
                        summary_lines.append(
                            f"[SHORT #{opt_num}] SKIPPED DUPLICATE — already uploaded: {dup.get('youtube_url')}\n"
                        )
                        continue

                    if not mock:
                        allowed, quota_msg = _check_daily_upload_quota(jobs_state["jobs"], fmt="short")
                        if not allowed:
                            summary_lines.append(f"[SHORT #{opt_num}] SKIPPED UPLOAD — {quota_msg}\n")
                            continue

                    print(f"[batch-listener] Rendering SHORT #{opt_num}: {opt.get('youtube_title')}...")
                    assemble_res = assemble_video(date_str=date_val, mock=mock, plan_override=opt, option_num=opt_num)
                    video_path = Path(assemble_res["video_path"])
                    cover_path = Path(assemble_res["cover_path"])
                    qa = assemble_res["qa_report"]
                    if cover_path.exists():
                        image_attachments.append(cover_path)

                    slot_pkt, iso_utc, human_pkt, viewer_reason = _choose_active_viewer_slot(
                        memory, jobs_state["jobs"], is_longform=False, min_lead_minutes=15
                    )
                    publish_at_utc = None if cmd == "PICK_NOW" else iso_utc

                    if mock:
                        drive_vid = {"drive_file_id": f"MOCK_VID_{opt_num}", "drive_web_link": "https://drive.google.com/mock"}
                        drive_cov = {"drive_file_id": f"MOCK_COV_{opt_num}", "drive_web_link": "https://drive.google.com/mock"}
                        yt_res = {
                            "youtube_video_id": f"MOCK_YT_{opt_num}",
                            "youtube_url": f"https://www.youtube.com/shorts/MOCK_{opt_num}",
                            "thumbnail_uploaded": True,
                        }
                    else:
                        drive_vid = upload_video_to_published(video_path, filename=f"daily_short_{date_val}_opt{opt_num}.mp4")
                        drive_cov = (
                            upload_cover_to_published(cover_path, filename=f"daily_short_{date_val}_opt{opt_num}_cover.jpg")
                            if cover_path.exists()
                            else {"drive_file_id": None, "drive_web_link": "(n/a)"}
                        )
                        yt_res = upload_short_to_youtube(
                            video_path=video_path,
                            title=opt.get("youtube_title", f"Daily Short #{opt_num} #Shorts"),
                            description=opt.get("youtube_description", "#Shorts"),
                            tags=opt.get("youtube_tags", []),
                            publish_at_utc=publish_at_utc,
                            engagement_comment=opt.get("engagement_comment"),
                            cover_path=cover_path if cover_path.exists() else None,
                        )

                    now_iso = now_utc().isoformat()
                    pub_job = {
                        "job_id": f"job-{date_val}-opt{opt_num}-{uuid.uuid4().hex[:6]}",
                        "format": "short",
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
                        "target_duration_sec": int(qa.get("checks", {}).get("duration_sec", {}).get("value") or 34),
                        "recommended_publish_at": publish_at_utc or now_iso,
                        "publish_slot_pkt": slot_pkt,
                        "email_subject": batch.get("email_subject", ""),
                        "email_message_id": batch.get("email_message_id", ""),
                        "latest_bot_message_id": batch.get("latest_bot_message_id", ""),
                        "processed_reply_message_ids": [reply_mid] if reply_mid else [],
                        "revision_count": 0,
                        "youtube_video_id": yt_res["youtube_video_id"],
                        "youtube_url": yt_res["youtube_url"],
                        "thumbnail_uploaded": bool(yt_res.get("thumbnail_uploaded", False)),
                        "engagement_comment": yt_res.get("engagement_comment") or opt.get("engagement_comment", ""),
                        "engagement_comment_posted": bool(yt_res.get("engagement_comment_posted", False)),
                        "published_at_utc": now_iso,
                        "effective_live_at_utc": publish_at_utc or now_iso,
                    }
                    jobs_state["jobs"].append(pub_job)
                    handled_shorts[str(opt_num)] = {"action": cmd, "youtube_url": yt_res["youtube_url"], "job_id": pub_job["job_id"]}
                    save_jobs(jobs_state)

                    alt_line = (
                        f"  A/B Alt Titles: {' | '.join(opt.get('alt_titles') or [])}\n"
                        if opt.get("alt_titles")
                        else ""
                    )
                    summary_lines.append(
                        f"[SHORT #{opt_num}] {opt.get('youtube_title', '')}\n"
                        f"  Status:       {'Scheduled for ' + human_pkt + ' (' + viewer_reason + ')' if publish_at_utc else 'Published IMMEDIATELY (LIVE)'}\n"
                        f"  YouTube URL:  {yt_res['youtube_url']}\n"
                        f"{alt_line}"
                        f"  Custom Cover: {'Applied via API + 1.85s fallback' if yt_res.get('thumbnail_uploaded') else '1.85s baked-in fallback + attached'}\n"
                        f"  Drive MP4:    {drive_vid['drive_web_link']}\n"
                        f"  Cover JPG:    {drive_cov['drive_web_link']}\n"
                        f"  QA Check:     {'PASS' if qa.get('passed') else 'WARN'}\n"
                    )
                    any_change = True

            elif cmd == "PREVIEW":
                valid_picks = [n for n in picks if n in options_by_num]
                for opt_num in valid_picks:
                    opt = options_by_num[opt_num]
                    print(f"[batch-listener] Rendering PREVIEW SHORT #{opt_num}: {opt.get('youtube_title')}...")
                    assemble_res = assemble_video(date_str=date_val, mock=mock, plan_override=opt, option_num=opt_num)
                    cover_path = Path(assemble_res["cover_path"])
                    if cover_path.exists():
                        image_attachments.append(cover_path)
                    job_rec = notify_and_backup(
                        date_str=date_val,
                        mock=mock,
                        memory_override=memory,
                        plan_override=opt,
                        option_num=opt_num,
                        batch_id=batch_id,
                    )
                    jobs_state = load_jobs()
                    for b_ref in jobs_state.get("batches", []):
                        if b_ref.get("batch_id") == batch_id:
                            batch = b_ref
                            handled_shorts = batch.setdefault("handled_options", {})
                            handled_long = batch.setdefault("handled_longform_options", {})
                            break
                    handled_shorts[str(opt_num)] = {"action": "PREVIEW", "job_id": job_rec.get("job_id")}
                    save_jobs(jobs_state)
                    summary_lines.append(
                        f"[SHORT PREVIEW #{opt_num}] {opt.get('youtube_title', '')}\n"
                        f"  Status:     Preview email sent! Reply YES / NOW / EDIT: on that thread.\n"
                        f"  Drive MP4:  {job_rec.get('drive_web_link', '')}\n"
                        f"  Cover JPG:  {job_rec.get('cover_drive_web_link', '')}\n"
                    )
                    any_change = True

        # If not running in shared 2-pass accumulator mode, finalize & email immediately
        if batch_summaries is None and summary_lines:
            if reply_mid and reply_mid not in batch.setdefault("processed_reply_message_ids", []):
                batch["processed_reply_message_ids"].append(reply_mid)
            batch["updated_at_utc"] = now_utc().isoformat()
            if not mock:
                confirm_body = (
                    "All requested items from your Daily Pitch reply have been processed!\n"
                    "All generated cover.jpg & 1280x720 thumbnail.jpg files are attached below.\n\n"
                    + "\n".join(summary_lines)
                    + "\n(Note: Published long-form MP4s in Google Drive are auto-cleaned after 7 days to keep your free 15 GB storage spacious.)"
                )
                default_subj = f"[Daily Pitch {date_val}] 6 Shorts + 6 Long Videos — Pick Yours"
                bot_mid = send_email(
                    subject=f"Re: {batch.get('email_subject', default_subj)}",
                    body_text=confirm_body,
                    attachments=image_attachments,
                    in_reply_to=reply_mid or batch.get("email_message_id"),
                    references=batch.get("email_message_id"),
                )
                batch["latest_bot_message_id"] = bot_mid
                if longform_published_any:
                    try:
                        cleanup_old_published_longform_videos(retention_days=7)
                    except Exception as exc:
                        print(f"[drive] Non-fatal 7-day cleanup warning: {exc}")
                try:
                    backup_state_files()
                except Exception as exc:
                    print(f"[batch-listener] Non-fatal Drive state backup warning: {exc}")
            save_jobs(jobs_state)

    return any_change


def _finalize_legacy_batch_summaries(
    batch_summaries: dict[str, dict[str, Any]],
    mock: bool = False,
) -> None:
    """Send one consolidated confirmation email per legacy batch after both Long & Short passes finish."""
    if not batch_summaries:
        return
    from scripts.core.config import now_utc
    from scripts.core.state_store import load_jobs, save_jobs
    from scripts.drive_client import backup_state_files, cleanup_old_published_longform_videos
    from scripts.gmail_client import send_email

    jobs_state = load_jobs()
    long_any = False
    changed = False

    for batch in jobs_state.get("batches", []):
        bid = batch.get("batch_id")
        if bid not in batch_summaries:
            continue
        acc = batch_summaries[bid]
        lines = acc.get("lines") or []
        reply_mid = acc.get("reply_mid") or ""
        if reply_mid and reply_mid not in batch.setdefault("processed_reply_message_ids", []):
            batch["processed_reply_message_ids"].append(reply_mid)
        if not lines:
            continue
        changed = True
        long_any = long_any or bool(acc.get("long_pub"))
        batch["updated_at_utc"] = now_utc().isoformat()
        if not mock:
            confirm_body = (
                "All requested items from your Daily Pitch reply have been processed (Long Videos prioritized first)!\n"
                "All generated cover.jpg & 1280x720 thumbnail.jpg files are attached below.\n\n"
                + "\n".join(lines)
                + "\n(Note: Published long-form MP4s in Google Drive are auto-cleaned after 7 days to keep your free 15 GB storage spacious.)"
            )
            default_subj = f"[Daily Pitch {batch.get('date', '')}] 6 Shorts + 6 Long Videos — Pick Yours"
            bot_mid = send_email(
                subject=f"Re: {batch.get('email_subject', default_subj)}",
                body_text=confirm_body,
                attachments=acc.get("attachments") or [],
                in_reply_to=reply_mid or batch.get("email_message_id"),
                references=batch.get("email_message_id"),
            )
            batch["latest_bot_message_id"] = bot_mid

    if changed:
        save_jobs(jobs_state)
        if not mock:
            if long_any:
                try:
                    cleanup_old_published_longform_videos(retention_days=7)
                except Exception as exc:
                    print(f"[drive] Non-fatal 7-day cleanup warning: {exc}")
            try:
                backup_state_files()
            except Exception as exc:
                print(f"[batch-listener] Non-fatal Drive state backup warning: {exc}")


def _process_pending_approvals(
    mock: bool = False,
    target_format: str | None = None,
) -> bool:
    """Process YES/APPROVE, NOW/APPROVE NOW, and EDIT: replies on individual preview jobs (Long-first)."""
    from scripts.assemble_video import assemble_video
    from scripts.core.config import get_day_dir, now_utc
    from scripts.core.state_store import load_jobs, load_performance_memory, read_json, save_jobs, write_json
    from scripts.drive_client import (
        backup_state_files,
        cleanup_old_published_longform_videos,
        download_video,
        move_file_to_published,
    )
    from scripts.generate_script import generate_script
    from scripts.gmail_client import find_reply_for_job, send_email
    from scripts.notify_and_backup import notify_and_backup
    from scripts.youtube_uploader import upload_longform_to_youtube, upload_short_to_youtube

    jobs_state = load_jobs()
    jobs = jobs_state.get("jobs", [])
    pending = [
        j for j in jobs
        if j.get("status") == "PENDING_APPROVAL"
        and (
            target_format is None
            or ("longform" if j.get("format") == "longform" else "short") == target_format
        )
    ]
    if not pending:
        return False

    memory = load_performance_memory()
    any_change = False
    for job in pending:
        is_longform = job.get("format") == "longform"
        fmt = "longform" if is_longform else "short"
        print(f"[approval] Checking Gmail replies for {job['job_id']} ({job['date']}, {fmt})...")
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

        orig_subj = job.get("email_subject") or f"[Daily Reel {job['date']}]"
        re_subj = orig_subj if orig_subj.lower().startswith("re:") else f"Re: {orig_subj}"

        if cmd in ("APPROVE", "APPROVE_NOW"):
            # Duplicate & Quota guards before uploading
            dup = _find_duplicate_published_job(
                jobs_state["jobs"],
                fmt=fmt,
                title=str(job.get("title") or ""),
                date_val=job.get("date"),
                option_number=job.get("option_number"),
            )
            if dup:
                job["status"] = "PUBLISHED"
                job["youtube_url"] = dup.get("youtube_url")
                job["youtube_video_id"] = dup.get("youtube_video_id")
                job["updated_at_utc"] = now_utc().isoformat()
                save_jobs(jobs_state)
                if not mock:
                    send_email(
                        subject=re_subj,
                        body_text=f"Already uploaded earlier — skipped duplicate!\n\nYouTube URL: {dup.get('youtube_url')}\n",
                        in_reply_to=reply_mid or job.get("email_message_id"),
                        references=job.get("email_message_id"),
                    )
                any_change = True
                continue

            if not mock:
                allowed, quota_msg = _check_daily_upload_quota(jobs_state["jobs"], fmt=fmt)
                if not allowed:
                    send_email(
                        subject=re_subj,
                        body_text=f"Paused for today's quota:\n\n{quota_msg}\n",
                        in_reply_to=reply_mid or job.get("email_message_id"),
                        references=job.get("email_message_id"),
                    )
                    save_jobs(jobs_state)
                    any_change = True
                    continue

            slot_pkt, iso_utc, human_pkt, viewer_reason = _choose_active_viewer_slot(
                memory, jobs_state["jobs"], is_longform=is_longform, min_lead_minutes=15
            )
            publish_at_utc = iso_utc if cmd == "APPROVE" else None

            if mock:
                yt_res = {
                    "youtube_video_id": f"MOCK_YT_{job['date']}",
                    "youtube_url": f"https://www.youtube.com/watch?v=MOCK_YT_{job['date']}",
                    "thumbnail_uploaded": True,
                    "engagement_comment": job.get("engagement_comment", ""),
                    "engagement_comment_posted": False,
                }
            else:
                with tempfile.TemporaryDirectory() as tmpdir:
                    local_mp4 = Path(tmpdir) / f"publish_{job['date']}.mp4"
                    download_video(job["drive_file_id"], local_mp4)
                    local_thumb = None
                    if job.get("cover_drive_file_id"):
                        local_thumb = Path(tmpdir) / ("thumbnail.jpg" if is_longform else "cover.jpg")
                        try:
                            download_video(job["cover_drive_file_id"], local_thumb)
                        except Exception:
                            local_thumb = None

                    if is_longform:
                        yt_res = upload_longform_to_youtube(
                            video_path=local_mp4,
                            title=job.get("title", "Documentary"),
                            description=job.get("description", ""),
                            tags=job.get("tags", []),
                            thumbnail_path=local_thumb,
                            publish_at_utc=publish_at_utc,
                            engagement_comment=job.get("engagement_comment"),
                        )
                    else:
                        yt_res = upload_short_to_youtube(
                            video_path=local_mp4,
                            title=job.get("title", "Daily Short #Shorts"),
                            description=job.get("description", "#Shorts"),
                            tags=job.get("tags", []),
                            publish_at_utc=publish_at_utc,
                            engagement_comment=job.get("engagement_comment"),
                            cover_path=local_thumb,
                        )
                move_file_to_published(job["drive_file_id"], longform=is_longform)
                if job.get("cover_drive_file_id"):
                    try:
                        move_file_to_published(job["cover_drive_file_id"], longform=is_longform)
                    except Exception as exc:
                        print(f"[approval] Non-fatal cover move warning: {exc}")
                if is_longform:
                    try:
                        cleanup_old_published_longform_videos(retention_days=7)
                    except Exception:
                        pass

            now_iso = now_utc().isoformat()
            job["status"] = "PUBLISHED"
            job["youtube_video_id"] = yt_res["youtube_video_id"]
            job["youtube_url"] = yt_res["youtube_url"]
            job["thumbnail_uploaded"] = bool(yt_res.get("thumbnail_uploaded", False))
            job["engagement_comment"] = yt_res.get("engagement_comment") or job.get("engagement_comment", "")
            job["engagement_comment_posted"] = bool(yt_res.get("engagement_comment_posted", False))
            job["publish_slot_pkt"] = slot_pkt
            job["published_at_utc"] = now_iso
            job["effective_live_at_utc"] = publish_at_utc or now_iso
            job["updated_at_utc"] = now_iso

            # Sync parent idea_thread status if linked
            if job.get("idea_id"):
                for t_ref in jobs_state.get("idea_threads", []):
                    if t_ref.get("idea_id") == job["idea_id"]:
                        t_ref["status"] = "PUBLISHED"
                        t_ref["youtube_url"] = yt_res["youtube_url"]
                        t_ref["updated_at_utc"] = now_iso
                        break

            save_jobs(jobs_state)

            cover_line = (
                f"Cover / Thumbnail: {job['cover_drive_web_link']}\n"
                if job.get("cover_drive_web_link")
                else ""
            )
            alt_line = (
                f"A/B Alt Titles:    {' | '.join(job.get('alt_titles') or [])}\n"
                if job.get("alt_titles")
                else ""
            )
            kind_label = "YouTube Documentary" if is_longform else "YouTube Short"
            confirm_body = (
                f"Confirmed! Your {kind_label} has been uploaded.\n\n"
                f"Title:        {job.get('title')}\n"
                f"Release Time: {'Scheduled for ' + human_pkt + ' (' + viewer_reason + ')' if publish_at_utc else 'Published IMMEDIATELY (LIVE)'}\n"
                f"YouTube URL:  {yt_res['youtube_url']}\n"
                f"{alt_line}"
                f"Custom Thumb: {'Applied via YouTube API' if yt_res.get('thumbnail_uploaded') else 'Baked-in fallback / attached'}\n"
                f"{cover_line}\n"
                f"I will automatically track 1-hour and 24-hour view velocity to optimize future uploads!"
            )
            if not mock:
                send_email(
                    subject=re_subj,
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

        elif cmd == "EDIT" and not is_longform:
            feedback = reply.get("feedback", "").strip()
            print(f"[approval] EDIT requested for {job['job_id']}: '{feedback}'")
            save_jobs(jobs_state)
            date_val = job["date"]
            opt_num = job.get("option_number")
            if opt_num is not None:
                batch_data = read_json(REPO_ROOT / f"batches/{date_val}.json", {})
                opt_plan = next(
                    (o for o in batch_data.get("options", []) if int(o.get("option_number", -1)) == int(opt_num)),
                    None,
                )
                if opt_plan:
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
    parser = argparse.ArgumentParser(
        description="Workflow 2: Long-first per-idea Gmail listener, legacy pitch picker, approval listener & velocity tracker."
    )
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

    # Pre-scan inbox ONCE for all active per-idea threads & legacy batches so Pass 1 (LONG) strictly runs before Pass 2 (SHORT)
    from scripts.core.config import now_utc
    from scripts.core.state_store import load_jobs
    from scripts.gmail_client import find_replies_for_idea_threads, find_reply_for_batch

    jobs_state = load_jobs()
    now = now_utc()
    active_ideas = [t for t in jobs_state.get("idea_threads", []) if _is_active_idea_thread(t, now)]
    active_batches = [b for b in jobs_state.get("batches", []) if _is_active_batch(b, now)]

    idea_replies: dict[str, dict[str, Any]] = {}
    if active_ideas and not args.mock:
        print(f"[idea-listener] Scanning Gmail inbox once for {len(active_ideas)} active per-idea thread(s)...")
        idea_replies = find_replies_for_idea_threads(active_ideas)
        if idea_replies:
            print(f"[idea-listener] Matched {len(idea_replies)} user reply/replies across idea threads.")

    batch_replies: dict[str, dict[str, Any]] = {}
    if active_batches:
        for b in active_batches:
            bid = b["batch_id"]
            if args.mock:
                batch_replies[bid] = {
                    "command": "PICK",
                    "picks": [1],
                    "commands": [{"command": "PICK", "picks": [1], "topic": "", "feedback": ""}],
                    "reply_message_id": "<mock-pick-reply>",
                }
            else:
                print(f"[batch-listener] Checking Gmail replies for legacy batch {bid} ({b.get('date')})...")
                rep = find_reply_for_batch(b)
                if rep:
                    batch_replies[bid] = rep

    batch_summaries: dict[str, dict[str, Any]] = {}

    # PASS 1 — LONG VIDEOS ALWAYS RUN FIRST (so Shorts can NEVER starve Long Videos!)
    print("[approval-workflow] === PASS 1: Processing Long Videos FIRST ===")
    _process_idea_threads(mock=args.mock, target_format="longform", cached_replies=idea_replies)
    _process_pending_batches(
        mock=args.mock,
        target_format="longform",
        cached_replies=batch_replies,
        batch_summaries=batch_summaries,
    )
    _process_pending_approvals(mock=args.mock, target_format="longform")

    # PASS 2 — SHORTS / REELS RUN SECOND (within remaining 3+2 / 4+1 daily quota!)
    print("[approval-workflow] === PASS 2: Processing Shorts / Reels SECOND ===")
    _process_idea_threads(mock=args.mock, target_format="short", cached_replies=idea_replies)
    _process_pending_batches(
        mock=args.mock,
        target_format="short",
        cached_replies=batch_replies,
        batch_summaries=batch_summaries,
    )
    _process_pending_approvals(mock=args.mock, target_format="short")

    # Finalize any legacy batch confirmation emails cleanly after both passes complete
    _finalize_legacy_batch_summaries(batch_summaries, mock=args.mock)


if __name__ == "__main__":
    main()
