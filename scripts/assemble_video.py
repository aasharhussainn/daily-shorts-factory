"""Stage 5 — 9:16 Video Assembly & Automated QA Orchestrator."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from scripts.audio_engine import build_audio_track, mix_cut_sfx_into_master
from scripts.core.config import get_day_dir
from scripts.core.state_store import read_json, write_json
from scripts.media_fetcher import (
    extract_hero_frame_from_video,
    fetch_scene_video_cuts,
    generate_editorial_backdrop,
)
from scripts.qa_check import run_qa
from scripts.remotion_bridge import render_short_via_remotion
from scripts.video_renderer import build_topic_cover_frame


def _build_scene_queries(scene: dict[str, Any], fallback_topic: str) -> list[str]:
    raw_cuts = scene.get("visual_cuts") or []
    queries: list[str] = []
    if isinstance(raw_cuts, list):
        for item in raw_cuts:
            if isinstance(item, dict) and item.get("query"):
                queries.append(str(item["query"]).strip())
            elif isinstance(item, str) and item.strip():
                queries.append(item.strip())
    vq = str(scene.get("visual_query") or "").strip()
    if vq and vq not in queries:
        queries.insert(0, vq)
    if not queries:
        queries.append(fallback_topic or "world map city timelapse")
    return queries


def _prepare_cover_hero_image(
    sid: int,
    cuts: list[dict[str, Any]],
    fallback_query: str,
    media_dir: Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build (scene_media_entry, prepared_bg_entry) from best cut for build_topic_cover_frame."""
    chosen_src = "editorial_studio"
    pil_img: Image.Image | None = None

    for c in cuts:
        ctype = str(c.get("type") or "")
        cpath = Path(str(c.get("path") or "")) if c.get("path") else None
        if ctype == "video" and cpath and cpath.exists():
            hero_jpg = media_dir / f"hero_s{sid:02d}.jpg"
            extracted = extract_hero_frame_from_video(cpath, hero_jpg, at_sec=0.7)
            if extracted and extracted.exists():
                with Image.open(extracted) as im:
                    pil_img = im.convert("RGB")
                chosen_src = str(c.get("source") or "pixabay_video")
                break
        elif ctype == "image" and cpath and cpath.exists():
            try:
                with Image.open(cpath) as im:
                    pil_img = im.convert("RGB")
                chosen_src = str(c.get("source") or "wikipedia")
                break
            except Exception:
                continue

    if pil_img is None:
        bg_path = media_dir / f"editorial_cover_{sid:02d}.jpg"
        generate_editorial_backdrop(fallback_query, sid, bg_path, width=1080, height=1920)
        with Image.open(bg_path) as im:
            pil_img = im.convert("RGB")

    # Ensure crisp 1080x1920 portrait cover canvas before spotlight loupe cropping
    pil_img = ImageOps.fit(pil_img, (1080, 1920), method=Image.Resampling.LANCZOS)
    return (
        {"type": "image", "source": chosen_src},
        {"type": "image", "image": pil_img},
    )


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

    # 1. Build voiceover + word timestamps + hook riser + SFX + ducked documentary BGM
    audio_dir = (day_dir / "audio" / work_sub) if work_sub else (day_dir / "audio")
    audio_info = build_audio_track(plan, audio_dir, mock=mock)
    write_json(day_dir / f"audio_timings{opt_tag}.json", audio_info)

    # 2. Fetch fast 2-4s moving HD Pixabay B-roll cuts per scene (24h cached)
    media_dir = (day_dir / "media" / work_sub) if work_sub else (day_dir / "media")
    timings_by_id = {int(t["scene_id"]): t for t in audio_info.get("scene_timings", [])}
    fallback_topic = str(plan.get("youtube_title") or plan.get("title") or "explained")
    used_urls: set[str] = set()
    scene_cuts: dict[int, list[dict[str, Any]]] = {}
    mid_cut_timestamps: list[float] = []
    scene_media_for_cover: dict[int, dict[str, Any]] = {}
    prepared_bg_for_cover: dict[int, dict[str, Any]] = {}

    for idx, sc in enumerate(plan.get("scenes", [])):
        sid = int(sc["scene_id"])
        tm = timings_by_id.get(sid) or {}
        s_start = float(tm.get("start") or 0.0)
        s_dur = max(2.2, float(tm.get("duration") or 4.5))
        queries = _build_scene_queries(sc, fallback_topic)
        cuts = fetch_scene_video_cuts(
            queries=queries,
            duration_sec=s_dur,
            media_dir=media_dir,
            used_urls=used_urls,
            target_w=1080,
            target_h=1920,
            cut_len_range=(2.2, 3.8),
            transition_hint=sc.get("transition"),
            tag_prefix=f"s{sid:02d}",
            mock=mock,
        )
        scene_cuts[sid] = cuts

        # Collect mid-scene cut times for subtle whoosh SFX
        t_cur = s_start
        for ci, cut in enumerate(cuts):
            if ci > 0:
                mid_cut_timestamps.append(round(t_cur, 3))
            t_cur += float(cut.get("dur_sec") or 0.0)

        sm_entry, bg_entry = _prepare_cover_hero_image(sid, cuts, queries[0], media_dir)
        scene_media_for_cover[sid] = sm_entry
        prepared_bg_for_cover[sid] = bg_entry

    # Mix subtle whooshes on mid-scene 2-4s cuts cleanly into mastered audio
    if mid_cut_timestamps:
        mix_cut_sfx_into_master(Path(audio_info["master_wav"]), mid_cut_timestamps, gain=0.40)

    # 3. Export viral high-CTR 1080x1920 Topic Cover Frame (cover.jpg) for YouTube thumbnails.set + Frame 0
    renders_dir = day_dir / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    output_mp4 = renders_dir / f"daily_short_{day_dir.name}{opt_tag}.mp4"
    cover_jpg = renders_dir / f"daily_short_{day_dir.name}{opt_tag}_cover.jpg"
    cover_img = build_topic_cover_frame(plan, scene_media_for_cover, prepared_bg_for_cover)
    cover_img.save(cover_jpg, format="JPEG", quality=92, optimize=True)
    canonical_cover = renders_dir / "cover.jpg"
    if canonical_cover != cover_jpg:
        cover_img.save(canonical_cover, format="JPEG", quality=92, optimize=True)

    # 4. Render 1080x1920 @ 30fps modern motion-graphics Short via Remotion
    render_short_via_remotion(
        plan=plan,
        audio_info=audio_info,
        scene_cuts=scene_cuts,
        cover_jpg=cover_jpg,
        output_mp4=output_mp4,
        fps=30,
        crf=20,
    )

    # 5. Run Automated QA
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
