"""Workflow 1 Orchestrator — Daily Self-Learning & Production Pipeline (Stages 0 -> 6)."""

from __future__ import annotations

import argparse
import sys

from scripts.assemble_video import assemble_video
from scripts.breakdown_scripts import breakdown_scripts
from scripts.core.config import today_pkt_str
from scripts.discover_viral import discover_viral
from scripts.generate_script import generate_script
from scripts.notify_and_backup import notify_and_backup
from scripts.select_and_transcribe import select_and_transcribe
from scripts.sync_analytics import sync_analytics


def run_daily_pipeline(date_str: str | None = None, mock: bool = False) -> None:
    date_val = date_str or today_pkt_str()
    print(f"============================================================")
    print(f" DAILY SHORTS FACTORY — PRODUCTION RUN ({date_val}, mock={mock})")
    print(f"============================================================")

    # Stage 0 — Self-Learning Analytics Sync
    sync_res = sync_analytics(mock=mock)
    memory = sync_res["memory"]

    # Stage 1 — Viral Discovery (20–24 Shorts)
    discover_viral(date_str=date_val, mock=mock, memory_override=memory)

    # Stage 2 — Select Top 3 & Word-Timestamped Transcripts
    select_and_transcribe(date_str=date_val, mock=mock)

    # Stage 3 — 4-Part Structural Breakdown via Gemini
    breakdown_scripts(date_str=date_val, mock=mock)

    # Stage 4 — Style-Matched & Data-Informed Fresh Script
    generate_script(date_str=date_val, mock=mock, memory_override=memory)

    # Stage 5 — 9:16 Video Assembly & Automated QA
    assemble_res = assemble_video(date_str=date_val, mock=mock)
    qa = assemble_res["qa_report"]
    if not qa.get("passed"):
        print(f"[pipeline] WARNING: QA flagged issues: {qa.get('errors')}")

    # Stage 6 — Google Drive Backup & Gmail Review Email
    job = notify_and_backup(date_str=date_val, mock=mock, memory_override=memory)
    print(f"\n[pipeline] Completed successfully! Job={job.get('job_id')} | Video={assemble_res['video_path']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run full daily production pipeline (Stages 0-6).")
    parser.add_argument("--date", default=None, help="Target date YYYY-MM-DD (defaults to today PKT)")
    parser.add_argument("--mock", action="store_true", help="Test entire pipeline with mock APIs and real MP4 render.")
    args = parser.parse_args()
    try:
        run_daily_pipeline(date_str=args.date, mock=args.mock)
    except Exception as exc:
        print(f"[pipeline] FATAL ERROR: {exc}", file=sys.stderr)
        raise


if __name__ == "__main__":
    main()
