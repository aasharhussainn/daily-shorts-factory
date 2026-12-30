"""Workflow 1 Orchestrator — Stage 1 Daily Self-Learning & 6-Option Pitch Pipeline.

Default mode (2-Stage Daily Batch System):
  Stage 0 -> Self-Learning YouTube Analytics Sync
  Stage 1 -> Viral Discovery (20-24 trending Shorts)
  Stage 2 -> Select Top 3 & Word-Timestamped Transcripts
  Stage 3 -> 4-Part Structural Breakdown via Gemini
  Stage 4 -> Generate 6 Distinct Short Concepts across 6 sub-niches -> batches/YYYY-MM-DD.json
  Stage 5 -> Send ONE clean `[Daily Pitch YYYY-MM-DD] Pick Your Shorts (6 Options)` email

In `--mock` mode, ALSO renders Option #1 with the new Topic Cover Frame + `cover.jpg`
and runs Automated QA so you can verify the entire end-to-end pipeline offline!
Pass `--legacy-single` if you ever want the original 1-video immediate render mode.
"""

from __future__ import annotations

import argparse
import sys

from scripts.assemble_video import assemble_video
from scripts.breakdown_scripts import breakdown_scripts
from scripts.core.config import today_pkt_str
from scripts.discover_viral import discover_viral
from scripts.generate_batch import generate_daily_batch
from scripts.generate_script import generate_script
from scripts.notify_and_backup import notify_and_backup
from scripts.select_and_transcribe import select_and_transcribe
from scripts.sync_analytics import sync_analytics


def run_daily_pipeline(
    date_str: str | None = None,
    mock: bool = False,
    legacy_single: bool = False,
) -> None:
    date_val = date_str or today_pkt_str()
    mode_label = "LEGACY-SINGLE" if legacy_single else "6-OPTION DAILY PITCH"
    print("============================================================")
    print(f" DAILY SHORTS FACTORY — {mode_label} ({date_val}, mock={mock})")
    print("============================================================")

    # Stage 0 — Self-Learning Analytics Sync
    sync_res = sync_analytics(mock=mock)
    memory = sync_res["memory"]

    # Stage 1 — Viral Discovery (20–24 Shorts)
    discover_viral(date_str=date_val, mock=mock, memory_override=memory)

    # Stage 2 — Select Top 3 & Word-Timestamped Transcripts
    select_and_transcribe(date_str=date_val, mock=mock)

    # Stage 3 — 4-Part Structural Breakdown via Gemini
    breakdown_scripts(date_str=date_val, mock=mock)

    if legacy_single:
        generate_script(date_str=date_val, mock=mock, memory_override=memory)
        assemble_res = assemble_video(date_str=date_val, mock=mock)
        qa = assemble_res["qa_report"]
        if not qa.get("passed"):
            print(f"[pipeline] WARNING: QA flagged issues: {qa.get('errors')}")
        job = notify_and_backup(date_str=date_val, mock=mock, memory_override=memory)
        print(
            f"\n[pipeline] Completed legacy single run! Job={job.get('job_id')} | "
            f"Video={assemble_res['video_path']} | Cover={assemble_res['cover_path']}"
        )
        return

    # Stage 4 & 5 — Generate 6 Distinct Concepts -> batches/YYYY-MM-DD.json + Send Pitch Email
    batch_res = generate_daily_batch(date_str=date_val, mock=mock, memory_override=memory)

    if mock:
        # In --mock mode, also render Option #1 to verify Topic Cover Frame + cover.jpg + QA!
        opt1 = batch_res["options"][0]
        print("\n[pipeline] --mock mode: rendering Option #1 to verify Topic Cover Frame + cover.jpg + QA...")
        assemble_res = assemble_video(
            date_str=date_val, mock=True, plan_override=opt1, option_num=1
        )
        qa = assemble_res["qa_report"]
        print(
            f"[pipeline] Mock Option #1 verified! QA={'PASS' if qa.get('passed') else 'FAIL'} | "
            f"MP4={assemble_res['video_path']} | Cover={assemble_res['cover_path']}"
        )
    else:
        print(
            f"\n[pipeline] Stage 1 Pitch completed! Batch={batch_res.get('batch_id')} | "
            f"File={batch_res.get('batch_file')} | Sent {batch_res.get('idea_thread_count', 12)} separate Gmail chats "
            "(reply YES / NOW / PREVIEW / SKIP in any idea chat)."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Stage 1 Daily 6-Option Pitch pipeline.")
    parser.add_argument("--date", default=None, help="Target date YYYY-MM-DD (defaults to today PKT)")
    parser.add_argument("--mock", action="store_true", help="Test 6-option pitch + render Option #1 cover & MP4.")
    parser.add_argument("--legacy-single", action="store_true", help="Run original single-video immediate render mode.")
    args = parser.parse_args()
    try:
        run_daily_pipeline(date_str=args.date, mock=args.mock, legacy_single=args.legacy_single)
    except Exception as exc:
        print(f"[pipeline] FATAL ERROR: {exc}", file=sys.stderr)
        raise


if __name__ == "__main__":
    main()
