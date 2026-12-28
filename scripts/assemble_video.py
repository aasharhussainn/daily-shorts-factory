"""Stage 5 — 9:16 Video Assembly & Automated QA Orchestrator."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.audio_engine import build_audio_track
from scripts.core.config import get_day_dir
from scripts.core.state_store import read_json, write_json
from scripts.media_fetcher import fetch_scene_media
from scripts.qa_check import run_qa
from scripts.video_renderer import render_video


def assemble_video(
    date_str: str | None = None,
    mock: bool = False,
    plan_override: dict[str, Any] | None = None,
    option_num: int | None = None,
) -> dict[str, Any]:
    day_dir = get_day_dir(date_str)
    if plan_override is not None:
        plan = plan_override
    else:
        plan_path = day_dir / "script_plan.json"
        plan = read_json(plan_path, None)
    if not plan or not plan.get("scenes"):
        raise RuntimeError(f"Missing or empty script plan for {day_dir.name}.")

    opt_tag = f"_opt{option_num}" if option_num is not None else ""
    work_sub = f"opt{option_num}" if option_num is not None else ""

    # 1. Build voiceover + word timestamps + SFX + ducked documentary BGM
    audio_dir = (day_dir / "audio" / work_sub) if work_sub else (day_dir / "audio")
    audio_info = build_audio_track(plan, audio_dir, mock=mock)
    write_json(day_dir / f"audio_timings{opt_tag}.json", audio_info)

    # 2. Fetch real-world stock videos / Wikimedia Commons documentary photos per scene
    media_dir = (day_dir / "media" / work_sub) if work_sub else (day_dir / "media")
    scene_media: dict[int, dict[str, Any]] = {}
    for sc in plan.get("scenes", []):
        sid = int(sc["scene_id"])
        scene_media[sid] = fetch_scene_media(sc, media_dir, mock=mock)

    # 3. Render 1080x1920 @ 30fps editorial Short + Topic Cover Frame (cover.jpg)
    renders_dir = day_dir / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    output_mp4 = renders_dir / f"daily_short_{day_dir.name}{opt_tag}.mp4"
    cover_jpg = renders_dir / f"daily_short_{day_dir.name}{opt_tag}_cover.jpg"
    output_mp4, cover_jpg = render_video(
        plan, audio_info, scene_media, output_mp4, cover_jpg_path=cover_jpg
    )

    # 4. Run Automated QA
    qa_report_path = day_dir / f"qa_report{opt_tag}.json"
    qa_report = run_qa(output_mp4, qa_report_path)

    return {
        "video_path": str(output_mp4),
        "cover_path": str(cover_jpg),
        "qa_report": qa_report,
        "audio_info": audio_info,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 5: Assemble 1080x1920 video + cover.jpg and run QA.")
    parser.add_argument("--date", default=None)
    parser.add_argument("--mock", action="store_true")
    args = parser.parse_args()
    assemble_video(date_str=args.date, mock=args.mock)


if __name__ == "__main__":
    main()
