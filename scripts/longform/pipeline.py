"""End-to-End 14–17 Minute 16:9 Documentary Pipeline Orchestrator.

Runs:
  1. Multi-chapter Dhruv Rathee-style easy-English script generation (7 chapters, ~2,200 words)
  2. Free Edge-TTS narration + word timestamps + studio SFX + ducked documentary BGM
  3. Free Wikipedia Article & Wikimedia Commons landscape photo fetching (with image credits!)
  4. High-CTR 1280x720 YouTube `thumbnail.jpg` generation
  5. Parallel native FFmpeg 1920x1080 @ 24fps documentary rendering + ASS subtitles
  6. 16:9 Automated QA + auto-generated YouTube Timestamp Chapters & Wikipedia Credits
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.audio_engine import build_audio_track
from scripts.core.config import get_day_dir
from scripts.core.state_store import write_json
from scripts.longform.renderer_16x9 import (
    build_youtube_thumbnail_16x9,
    render_longform_video,
)
from scripts.longform.script_writer import generate_longform_script
from scripts.media_fetcher import fetch_longform_beat_media
from scripts.qa_check import run_qa


def _fmt_yt_timestamp(sec: float) -> str:
    s = max(0, int(sec))
    m, rem = divmod(s, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h}:{m:02d}:{rem:02d}"
    return f"{m:02d}:{rem:02d}"


def produce_longform_documentary(
    topic: str,
    niche: str = "geopolitics_world",
    date_str: str | None = None,
    slot_tag: str = "long1",
    mock: bool = False,
    short_demo: bool = False,
) -> dict[str, Any]:
    """Produce a complete 16:9 documentary MP4, 1280x720 thumbnail.jpg, chapters & QA report."""
    day_dir = get_day_dir(date_str)
    work_dir = day_dir / f"longform_{slot_tag}"
    work_dir.mkdir(parents=True, exist_ok=True)

    # 1. Generate 7-chapter script
    script = generate_longform_script(topic=topic, niche=niche, mock=mock, short_demo=short_demo)
    write_json(work_dir / "longform_script.json", script)

    # 2. Flatten chapters -> beats (compatible with build_audio_track)
    flat_beats: list[dict[str, Any]] = []
    chapter_first_beat_idx: list[tuple[int, str]] = []
    for ch in script.get("chapters", []):
        ch_label = str(ch.get("chapter_label") or f"Chapter {ch.get('chapter_index', 0)}")
        chapter_first_beat_idx.append((len(flat_beats), ch_label))
        for b in ch.get("beats", []):
            item = dict(b)
            item["scene_id"] = len(flat_beats) + 1
            item["_chapter_label"] = ch_label
            flat_beats.append(item)

    if not flat_beats:
        raise RuntimeError("Long-form script generated zero beats.")

    # 3. Generate per-beat Edge-TTS voiceover + word timestamps + SFX + ducked documentary score
    audio_dir = work_dir / "audio"
    audio_info = build_audio_track({"scenes": flat_beats}, audio_dir, mock=mock)
    beat_timings = audio_info["scene_timings"]

    # Compute exact YouTube Timestamp Chapters (always starts at 00:00!)
    yt_chapter_lines: list[str] = []
    for idx_in_list, (b_idx, ch_label) in enumerate(chapter_first_beat_idx):
        if b_idx < len(beat_timings):
            ts = "00:00" if idx_in_list == 0 else _fmt_yt_timestamp(float(beat_timings[b_idx]["start"]))
            yt_chapter_lines.append(f"{ts} {ch_label}")

    # 4. Fetch unique real Wikipedia & Wikimedia Commons landscape photos per beat
    media_dir = work_dir / "media"
    used_urls: set[str] = set()
    beat_media: dict[int, dict[str, Any]] = {}
    credits_seen: list[str] = []

    print(f"[longform] Fetching real Wikipedia & Wikimedia Commons visuals for {len(flat_beats)} beats...")
    for idx, beat in enumerate(flat_beats):
        q = str(beat.get("visual_query") or topic)
        m = fetch_longform_beat_media(q, idx, media_dir, used_urls=used_urls, mock=mock)
        beat_media[idx] = m
        cred = str(m.get("credit") or "").strip()
        if cred and cred not in credits_seen:
            credits_seen.append(cred)

    wiki_count = sum(1 for m in beat_media.values() if m.get("source") in ("wikipedia", "wikimedia_commons"))
    vid_count = sum(1 for m in beat_media.values() if m.get("type") == "video")
    print(f"[longform] Fetched {vid_count} moving video clip(s) + {wiki_count} real Wikipedia/Wikimedia photos across {len(flat_beats)} beats.")

    # 5. Fetch Hero Wikipedia photo & build high-CTR 1280x720 YouTube thumbnail.jpg
    thumb_query = str(script.get("thumbnail_query") or topic)
    hero_media = fetch_longform_beat_media(
        thumb_query, 999, media_dir, used_urls=set(), mock=mock, allow_video=False
    )
    hero_path = Path(hero_media["path"])
    if hero_media.get("source") == "editorial_studio":
        # Prefer first real Wikipedia beat photo if thumbnail query missed
        for idx in range(len(flat_beats)):
            if beat_media[idx].get("type") == "image" and beat_media[idx].get("source") in ("wikipedia", "wikimedia_commons"):
                hero_path = Path(beat_media[idx]["path"])
                break

    renders_dir = day_dir / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    output_mp4 = renders_dir / f"documentary_{day_dir.name}_{slot_tag}.mp4"
    thumbnail_jpg = renders_dir / f"documentary_{day_dir.name}_{slot_tag}_thumbnail.jpg"
    build_youtube_thumbnail_16x9(script, hero_path, thumbnail_jpg)

    # 6. Render 1920x1080 @ 24fps documentary via parallel FFmpeg workers + ASS subtitles
    render_longform_video(
        beats=flat_beats,
        beat_timings=beat_timings,
        beat_media=beat_media,
        words=audio_info.get("words", []),
        master_wav=Path(audio_info["master_wav"]),
        work_dir=work_dir,
        output_mp4=output_mp4,
        max_workers=3,
    )

    # 7. Run 16:9 Automated QA
    qa_report = run_qa(
        output_mp4,
        work_dir / "qa_report.json",
        expected_w=1920,
        expected_h=1080,
        min_dur=15.0 if (mock or short_demo) else 360.0,
        max_dur=1500.0,
    )

    # 8. Assemble SEO-optimized YouTube description with Chapters + Wikipedia Credits
    desc_parts = [str(script.get("youtube_description_intro") or "").strip()]
    if yt_chapter_lines:
        desc_parts.append("Chapters:\n" + "\n".join(yt_chapter_lines))
    if credits_seen:
        desc_parts.append(
            "Visual Credits (Creative Commons / Public Domain via Wikipedia & Wikimedia Commons):\n"
            + "\n".join(f"- {c}" for c in credits_seen[:15])
        )
    desc_parts.append("#Documentary #Explained #Education #Facts")
    full_description = "\n\n".join(p for p in desc_parts if p).strip()

    return {
        "video_path": str(output_mp4),
        "thumbnail_path": str(thumbnail_jpg),
        "title": script["youtube_title"],
        "alt_titles": script.get("alt_titles", []),
        "engagement_comment": script.get("engagement_comment", ""),
        "description": full_description,
        "tags": script.get("youtube_tags", []),
        "topic_category": script.get("topic_category", niche),
        "chapters": yt_chapter_lines,
        "duration_sec": audio_info["total_duration"],
        "wikipedia_photo_count": wiki_count,
        "total_beats": len(flat_beats),
        "qa_report": qa_report,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Produce a 16:9 14-17 minute documentary with Wikipedia visuals.")
    parser.add_argument("--topic", required=True, help="Documentary topic title")
    parser.add_argument("--niche", default="geopolitics_world")
    parser.add_argument("--date", default=None)
    parser.add_argument("--slot", default="long1")
    parser.add_argument("--mock", action="store_true")
    parser.add_argument("--short-demo", action="store_true")
    args = parser.parse_args()
    res = produce_longform_documentary(
        topic=args.topic,
        niche=args.niche,
        date_str=args.date,
        slot_tag=args.slot,
        mock=args.mock,
        short_demo=args.short_demo,
    )
    print(f"[longform] DONE! MP4={res['video_path']} | Thumb={res['thumbnail_path']} | QA={res['qa_report']['passed']}")


if __name__ == "__main__":
    main()
