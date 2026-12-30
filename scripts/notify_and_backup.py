"""Stage 6 — Google Drive Backup (MP4 + cover.jpg), State Persistence & Gmail Review Email."""

from __future__ import annotations

import argparse
import uuid
from pathlib import Path
from typing import Any

from scripts.core.config import (
    compute_next_publish_at_utc,
    get_day_dir,
    now_utc,
    today_pkt_str,
)
from scripts.core.state_store import (
    load_jobs,
    load_performance_memory,
    read_json,
    save_jobs,
)
from scripts.drive_client import (
    backup_state_files,
    upload_cover_to_pending,
    upload_video_to_pending,
)
from scripts.gmail_client import send_email


def _format_review_email(
    date_str: str,
    plan: dict[str, Any],
    qa_report: dict[str, Any],
    memory: dict[str, Any],
    drive_web_link: str,
    cover_drive_web_link: str,
    recommended_human_pkt: str,
    slot_pkt: str,
    is_revision: bool = False,
    option_num: int | None = None,
) -> str:
    parts = plan.get("parts", {})
    qa_passed = qa_report.get("passed", False)
    qa_badge = "PASS" if qa_passed else f"FAIL ({', '.join(qa_report.get('errors', []))})"
    checks = qa_report.get("checks", {})
    revision_banner = (
        f"REVISED VERSION (applied your feedback: \"{plan.get('edit_feedback_applied', '')}\")\n\n"
        if is_revision
        else ""
    )
    opt_label = f" (Option #{option_num})" if option_num is not None else ""

    return f"""{revision_banner}Hello! Your YouTube Short preview for {date_str}{opt_label} is rendered with its Topic Cover Frame, QA-checked, and backed up to Google Drive.

============================================================
HOW TO REPLY TO THIS EMAIL
============================================================
1. Reply "APPROVE"       -> Auto-schedule on YouTube for {recommended_human_pkt}
2. Reply "APPROVE NOW"   -> Upload & publish immediately
3. Reply "EDIT: <notes>" -> Regenerate script & video with your feedback and re-send here

============================================================
VIDEO & COVER THUMBNAIL (GOOGLE DRIVE)
============================================================
Full-Quality MP4 (Google Drive):  {drive_web_link}
Cover Thumbnail (cover.jpg):      {cover_drive_web_link}
(Both the MP4 preview and cover.jpg for Instagram Reels are attached directly to this email!)

============================================================
AUTOMATED QA STATUS: {qa_badge}
============================================================
- Resolution:   {checks.get('resolution', {}).get('value', '1080x1920')}
- Codecs:       {checks.get('video_codec', {}).get('value', 'h264')} / {checks.get('audio_codec', {}).get('value', 'aac')}
- Duration:     {checks.get('duration_sec', {}).get('value', '?')}s (A/V sync delta: {checks.get('audio_video_sync_delta_sec', {}).get('value', '?')}s)
- File Size:    {qa_report.get('file_size_mb', '?')} MB
- Cover Hook:   {plan.get('cover_hook', '')}

============================================================
SELF-LEARNING ANALYTICS INSIGHT
============================================================
- Mode:            {memory.get('mode', 'exploration')} ({memory.get('published_video_count', 0)} published videos analyzed)
- Chosen Slot:     {slot_pkt} PKT -> Next scheduled window: {recommended_human_pkt}
- Top Topics:      {', '.join(memory.get('top_topics', []))}
- Why This Script: {plan.get('why_chosen_summary', '')}

============================================================
YOUTUBE METADATA PREVIEW
============================================================
Title:
{plan.get('youtube_title', '')}

Description:
{plan.get('youtube_description', '')}

Tags:
{', '.join(plan.get('youtube_tags', []))}

============================================================
FULL 4-PART SCRIPT
============================================================
[01 HOOK | 0-3s]
{parts.get('01_hook', '')}

[02 SETUP / MYSTERY | 3-9s]
{parts.get('02_setup_mystery', '')}

[03 TWIST / EXPLANATION | 9-32s]
{parts.get('03_twist_explanation', '')}

[04 CTA | 32-40s]
{parts.get('04_cta', '')}
"""


def notify_and_backup(
    date_str: str | None = None,
    mock: bool = False,
    existing_job: dict[str, Any] | None = None,
    memory_override: dict[str, Any] | None = None,
    plan_override: dict[str, Any] | None = None,
    option_num: int | None = None,
    batch_id: str | None = None,
    reply_thread_subject: str | None = None,
    reply_in_reply_to: str | None = None,
    reply_references: str | None = None,
    idea_id: str | None = None,
) -> dict[str, Any]:
    date_val = date_str or today_pkt_str()
    day_dir = get_day_dir(date_val)
    opt_tag = f"_opt{option_num}" if option_num is not None else ""

    plan = plan_override if plan_override is not None else read_json(day_dir / "script_plan.json", {})
    qa_report = read_json(day_dir / f"qa_report{opt_tag}.json", {})
    memory = memory_override or load_performance_memory()
    video_path = day_dir / "renders" / f"daily_short_{date_val}{opt_tag}.mp4"
    cover_path = day_dir / "renders" / f"daily_short_{date_val}{opt_tag}_cover.jpg"
    if not video_path.exists():
        raise FileNotFoundError(f"Rendered video missing: {video_path}")

    slot_pkt = str(memory.get("optimal_publish_hour_pkt") or "20:00")
    iso_utc, human_pkt = compute_next_publish_at_utc(slot_pkt)

    is_revision = existing_job is not None
    clean_title = str(plan.get("youtube_title") or "Daily Educational Short").replace("#Shorts", "").strip()
    opt_subject_tag = f" #{option_num}" if option_num is not None else ""
    if is_revision and existing_job.get("email_subject"):
        raw_subj = existing_job["email_subject"]
        subject = raw_subj if raw_subj.lower().startswith("re:") else f"Re: {raw_subj}"
        stored_email_subject = existing_job["email_subject"]
    elif reply_thread_subject:
        subject = reply_thread_subject if reply_thread_subject.lower().startswith("re:") else f"Re: {reply_thread_subject}"
        stored_email_subject = reply_thread_subject
    else:
        subject = f"[Daily Reel {date_val}{opt_subject_tag}] Ready to Publish — {clean_title}"
        stored_email_subject = subject

    if mock:
        drive_info = {
            "drive_file_id": f"MOCK_DRIVE_{date_val}{opt_tag}",
            "drive_web_link": f"https://drive.google.com/file/d/MOCK_DRIVE_{date_val}{opt_tag}/view",
        }
        cover_info = {
            "drive_file_id": f"MOCK_COVER_{date_val}{opt_tag}",
            "drive_web_link": f"https://drive.google.com/file/d/MOCK_COVER_{date_val}{opt_tag}/view",
        }
        email_body = _format_review_email(
            date_val,
            plan,
            qa_report,
            memory,
            drive_info["drive_web_link"],
            cover_info["drive_web_link"],
            human_pkt,
            slot_pkt,
            is_revision,
            option_num=option_num,
        )
        preview_email_path = day_dir / f"mock_review_email{opt_tag}.txt"
        preview_email_path.write_text(f"Subject: {subject}\n\n{email_body}", encoding="utf-8")
        msg_id = f"<mock-{date_val}{opt_tag}@daily-shorts-factory.local>"
        print(f"[stage-6] Mock Drive backup + Gmail preview written -> {preview_email_path}")
        return {
            "job_id": f"mock-job-{date_val}{opt_tag}",
            "date": date_val,
            "status": "PENDING_APPROVAL",
            "title": plan.get("youtube_title", ""),
            "recommended_publish_at": iso_utc,
            "publish_slot_pkt": slot_pkt,
            "drive_file_id": drive_info["drive_file_id"],
            "drive_web_link": drive_info["drive_web_link"],
            "cover_drive_file_id": cover_info["drive_file_id"],
            "cover_drive_web_link": cover_info["drive_web_link"],
            "email_subject": stored_email_subject,
            "email_message_id": msg_id,
            "mock": True,
        }

    # Live Stage 6: Upload MP4 + cover.jpg to Drive -> Send Gmail -> Save jobs.json -> Backup state
    rev_suffix = f"_rev{int(existing_job.get('revision_count', 0)) + 1}" if is_revision else ""
    drive_filename = f"daily_short_{date_val}{opt_tag}{rev_suffix}.mp4"
    drive_info = upload_video_to_pending(video_path, filename=drive_filename)

    cover_info = {"drive_file_id": None, "drive_web_link": "(not available)"}
    attachments: list[Path] = [video_path]
    if cover_path.exists():
        cover_filename = f"daily_short_{date_val}{opt_tag}{rev_suffix}_cover.jpg"
        cover_info = upload_cover_to_pending(cover_path, filename=cover_filename)
        attachments.append(cover_path)

    email_body = _format_review_email(
        date_val,
        plan,
        qa_report,
        memory,
        drive_info["drive_web_link"],
        str(cover_info["drive_web_link"]),
        human_pkt,
        slot_pkt,
        is_revision,
        option_num=option_num,
    )
    in_reply_to = (
        existing_job.get("latest_bot_message_id") or existing_job.get("email_message_id")
        if is_revision
        else reply_in_reply_to
    )
    references = existing_job.get("email_message_id") if is_revision else (reply_references or reply_in_reply_to)
    msg_id = send_email(
        subject=subject,
        body_text=email_body,
        attachments=attachments,
        in_reply_to=in_reply_to,
        references=references,
    )

    jobs_state = load_jobs()
    jobs_list: list[dict[str, Any]] = jobs_state.get("jobs", [])

    if is_revision and existing_job:
        for j in jobs_list:
            if j.get("job_id") == existing_job["job_id"]:
                j.update(
                    {
                        "drive_file_id": drive_info["drive_file_id"],
                        "drive_web_link": drive_info["drive_web_link"],
                        "cover_drive_file_id": cover_info["drive_file_id"],
                        "cover_drive_web_link": cover_info["drive_web_link"],
                        "title": plan.get("youtube_title", ""),
                        "description": plan.get("youtube_description", ""),
                        "tags": plan.get("youtube_tags", []),
                        "topic_category": plan.get("topic_category", "everyday_science"),
                        "hook_style": plan.get("hook_style", "shocking_question"),
                        "engagement_comment": plan.get("engagement_comment", ""),
                        "alt_titles": plan.get("alt_titles", []),
                        "target_duration_sec": int(
                            qa_report.get("checks", {}).get("duration_sec", {}).get("value")
                            or plan.get("target_duration_sec", 34)
                        ),
                        "recommended_publish_at": iso_utc,
                        "publish_slot_pkt": slot_pkt,
                        "status": "PENDING_APPROVAL",
                        "latest_bot_message_id": msg_id,
                        "revision_count": int(j.get("revision_count", 0)) + 1,
                        "updated_at_utc": now_utc().isoformat(),
                    }
                )
                job_record = j
                break
        else:
            job_record = existing_job
    else:
        job_record = {
            "job_id": f"job-{date_val}{opt_tag}-{uuid.uuid4().hex[:6]}",
            "format": "short",
            "date": date_val,
            "batch_id": batch_id,
            "idea_id": idea_id,
            "option_number": option_num,
            "created_at_utc": now_utc().isoformat(),
            "updated_at_utc": now_utc().isoformat(),
            "status": "PENDING_APPROVAL",
            "drive_file_id": drive_info["drive_file_id"],
            "drive_web_link": drive_info["drive_web_link"],
            "cover_drive_file_id": cover_info["drive_file_id"],
            "cover_drive_web_link": cover_info["drive_web_link"],
            "title": plan.get("youtube_title", ""),
            "description": plan.get("youtube_description", ""),
            "tags": plan.get("youtube_tags", []),
            "topic_category": plan.get("topic_category", "everyday_science"),
            "hook_style": plan.get("hook_style", "shocking_question"),
            "engagement_comment": plan.get("engagement_comment", ""),
            "alt_titles": plan.get("alt_titles", []),
            "target_duration_sec": int(
                qa_report.get("checks", {}).get("duration_sec", {}).get("value")
                or plan.get("target_duration_sec", 34)
            ),
            "recommended_publish_at": iso_utc,
            "publish_slot_pkt": slot_pkt,
            "email_subject": stored_email_subject,
            "email_message_id": reply_references or msg_id,
            "latest_bot_message_id": msg_id,
            "processed_reply_message_ids": [reply_in_reply_to] if reply_in_reply_to else [],
            "revision_count": 0,
            "youtube_video_id": None,
            "youtube_url": None,
            "published_at_utc": None,
        }
        jobs_list.append(job_record)

    jobs_state["jobs"] = jobs_list
    save_jobs(jobs_state)

    try:
        backup_state_files()
    except Exception as exc:
        print(f"[stage-6] Non-fatal state backup warning: {exc}")

    print(f"[stage-6] Job {job_record['job_id']} saved as PENDING_APPROVAL (with cover.jpg).")
    return job_record


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 6: Upload MP4 + cover.jpg to Drive, save state, and email preview.")
    parser.add_argument("--date", default=None)
    parser.add_argument("--mock", action="store_true")
    args = parser.parse_args()
    notify_and_backup(date_str=args.date, mock=args.mock)


if __name__ == "__main__":
    main()
