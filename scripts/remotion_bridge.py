"""Bridge between Python pipelines and the Remotion 4 React/TypeScript motion-graphics engine.

Stages trimmed Pixabay HD MP4 cuts, fallback archival images, cover.jpg, and mastered audio
under `remotion/public/run_<uuid>/` using relative POSIX paths for `staticFile()`, invokes
`node remotion/render.mjs`, and always cleans up staged assets in a `finally:` block.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

from scripts.core.config import REPO_ROOT

REMOTION_DIR = REPO_ROOT / "remotion"
REMOTION_PUBLIC_DIR = REMOTION_DIR / "public"
RENDER_SCRIPT = REMOTION_DIR / "render.mjs"

VALID_TRANSITIONS = {"whip_pan", "zoom_cut", "slide_left", "flash_cut", "scale_pop"}

TEMPLATE_MAP: dict[str, str] = {
    "broll_headline": "broll_kinetic",
    "broll_kinetic": "broll_kinetic",
    "cinematic_photo": "broll_kinetic",
    "stat_counter": "stat_counter",
    "stat_callout": "stat_counter",
    "stat_bars": "stat_bars",
    "comparison_split": "comparison_card",
    "comparison_card": "comparison_card",
    "timeline_map": "timeline_steps",
    "timeline_card": "timeline_steps",
    "timeline_steps": "timeline_steps",
    "fact_callout": "svg_callout",
    "svg_callout": "svg_callout",
    "quote_card": "floating_3d_card",
    "floating_3d_card": "floating_3d_card",
    "news_clipping": "news_clipping",
    "chapter_title": "chapter_opener",
    "chapter_opener": "chapter_opener",
}

ACCENT_PALETTE = ["#FFD60A", "#38BDF8", "#F59E0B", "#22C55E", "#F97316"]

_ICON_KEYWORD_RULES: list[tuple[tuple[str, ...], str]] = [
    (("world", "earth", "map", "country", "border", "ocean", "tibet", "china", "india", "pakistan", "global"), "globe"),
    (("brain", "mind", "psych", "memory", "sleep", "dream", "think", "feel"), "brain"),
    (("money", "dollar", "cost", "billion", "million", "price", "bank", "tax", "rich", "economy"), "money"),
    (("percent", "%", "rate", "stat", "number", "data", "growth", "drop", "rise"), "chart"),
    (("space", "rocket", "orbit", "nasa", "moon", "mars", "plane", "flight", "jet", "speed", "altitude"), "rocket"),
    (("time", "year", "hour", "minute", "century", "history", "ancient", "19", "20"), "clock"),
    (("danger", "warn", "ban", "never", "illegal", "crash", "risk", "fear", "emergency"), "warning"),
    (("law", "shield", "safe", "protect", "secret", "army", "military", "defense"), "shield"),
    (("eye", "look", "see", "hidden", "watch", "camera", "light"), "eye"),
    (("find", "discover", "study", "research", "proof", "evidence", "clue", "report"), "search"),
    (("energy", "power", "electric", "fast", "shock", "bolt"), "bolt"),
]

_STAT_RE = re.compile(
    r"(?P<prefix>\$|€|£)?\s*(?P<num>\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*"
    r"(?P<suffix>%|percent|billion|million|trillion|thousand|ft|feet|km|m|mph|hours?|minutes?|years?|days?|x|times)?\b",
    re.IGNORECASE,
)


def _infer_icon(text: str, explicit: str | None = None) -> str:
    allowed = {
        "globe", "brain", "bolt", "chart", "warning", "clock",
        "rocket", "shield", "money", "search", "arrow_up", "eye",
    }
    if explicit and explicit.strip().lower() in allowed:
        return explicit.strip().lower()
    low = (text or "").lower()
    for words, icon in _ICON_KEYWORD_RULES:
        if any(w in low for w in words):
            return icon
    return "bolt"


def _map_motion_graphic(raw_template: str | None, fallback: str = "broll_kinetic") -> str:
    key = str(raw_template or "").strip().lower()
    return TEMPLATE_MAP.get(key, fallback)


def _extract_stat_from_text(text: str) -> dict[str, Any] | None:
    """Detect prominent numbers/percentages/amounts in narration for auto-upgraded stat counters."""
    for m in _STAT_RE.finditer(text or ""):
        raw_num = m.group("num")
        prefix = (m.group("prefix") or "").strip()
        suffix_raw = (m.group("suffix") or "").strip().lower()
        try:
            val = float(raw_num.replace(",", ""))
        except ValueError:
            continue
        # Ignore tiny generic counting words like "1", "2", "3" unless %, currency, or unit present
        if not prefix and not suffix_raw and val < 15:
            continue
        # Ignore lone years in the range 1900-2035 unless paired with a unit/prefix
        if not prefix and not suffix_raw and 1900 <= val <= 2035:
            continue
        suffix_map = {
            "percent": "%",
            "thousand": "K",
            "million": "M",
            "billion": "B",
            "trillion": "T",
            "feet": " FT",
            "ft": " FT",
            "km": " KM",
            "mph": " MPH",
            "hours": " HRS",
            "hour": " HR",
            "minutes": " MIN",
            "minute": " MIN",
            "years": " YRS",
            "year": " YR",
            "days": " DAYS",
            "day": " DAY",
            "times": "×",
            "x": "×",
        }
        suffix = suffix_map.get(suffix_raw, suffix_raw.upper() if suffix_raw == "%" else (f" {suffix_raw.upper()}" if suffix_raw else ""))
        return {
            "stat_value": raw_num,
            "stat_prefix": prefix,
            "stat_suffix": suffix,
            "bar_pct": int(max(35, min(96, val if suffix == "%" else 82))),
        }
    return None


def _short_words(text: str, max_words: int = 8) -> str:
    words = [w for w in str(text or "").strip().split() if w]
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words]) + "..."


def _pick_highlight_word(headline: str, explicit: str | None = None) -> str:
    if explicit and explicit.strip():
        return explicit.strip().upper()
    stop = {"THE", "AND", "FOR", "WITH", "THAT", "THIS", "FROM", "INTO", "YOUR", "WHY", "HOW", "WHAT", "WHEN"}
    tokens = [re.sub(r"[^A-Za-z0-9%$]", "", w).upper() for w in str(headline or "").split()]
    candidates = [t for t in tokens if len(t) >= 4 and t not in stop]
    return candidates[0] if candidates else (tokens[0] if tokens else "")


def _stage_file(
    src: Path | str,
    stage_dir: Path,
    stage_prefix: str,
    cache: dict[str, str],
    label: str,
    max_img_dim: int = 1440,
) -> str:
    """Copy (and downscale oversized images) into `remotion/public/run_<uuid>/` as relative POSIX path."""
    if not src:
        return ""
    p = Path(src)
    if not p.exists() or not p.is_file():
        return ""
    key = str(p.resolve())
    if key in cache:
        return cache[key]
    ext = p.suffix.lower() or ".bin"
    if ext in (".jpg", ".jpeg", ".png") and label != "cover":
        safe_name = f"{label}_{len(cache):03d}.jpg"
        dest = stage_dir / safe_name
        try:
            from PIL import Image

            with Image.open(p) as im:
                if max(im.size) > max_img_dim:
                    rgb = im.convert("RGB")
                    rgb.thumbnail((max_img_dim, max_img_dim), Image.Resampling.LANCZOS)
                    rgb.save(dest, format="JPEG", quality=86, optimize=True)
                elif ext != ".jpg":
                    im.convert("RGB").save(dest, format="JPEG", quality=88, optimize=True)
                else:
                    shutil.copy2(p, dest)
        except Exception:
            safe_name = f"{label}_{len(cache):03d}{ext}"
            dest = stage_dir / safe_name
            shutil.copy2(p, dest)
    else:
        safe_name = f"{label}_{len(cache):03d}{ext}"
        dest = stage_dir / safe_name
        shutil.copy2(p, dest)
    rel = f"{stage_prefix}/{safe_name}"
    cache[key] = rel
    return rel


def _build_cuts_payload(
    raw_cuts: list[dict[str, Any]],
    scene_start: float,
    scene_end: float,
    stage_dir: Path | None,
    stage_prefix: str,
    stage_cache: dict[str, str],
    tag: str,
) -> list[dict[str, Any]]:
    dur = max(0.5, scene_end - scene_start)
    if not raw_cuts:
        return [
            {
                "src": "",
                "mediaType": "gradient",
                "startSec": round(scene_start, 3),
                "endSec": round(scene_end, 3),
                "trimStartSec": 0.0,
                "transition": "zoom_cut",
            }
        ]

    # Scale cut durations to fill scene_start..scene_end cleanly with zero gaps
    raw_durs = [max(0.4, float(c.get("dur_sec") or (dur / len(raw_cuts)))) for c in raw_cuts]
    total_raw = sum(raw_durs) or dur
    cur = scene_start
    out: list[dict[str, Any]] = []

    for ci, (cut, rd) in enumerate(zip(raw_cuts, raw_durs)):
        seg_dur = dur * (rd / total_raw) if ci < len(raw_cuts) - 1 else (scene_end - cur)
        c_end = max(cur + 0.35, min(scene_end, cur + seg_dur)) if ci < len(raw_cuts) - 1 else scene_end

        ctype = str(cut.get("type") or "gradient").lower()
        cpath = str(cut.get("path") or "")
        staged = ""
        if ctype in ("video", "image") and cpath and stage_dir is not None:
            staged = _stage_file(cpath, stage_dir, stage_prefix, stage_cache, f"{tag}_c{ci + 1}")
        elif ctype in ("video", "image") and cpath and stage_dir is None:
            # Preview/unit-test mode without staging
            staged = cpath

        if not staged:
            ctype = "gradient"

        trans = str(cut.get("transition") or "zoom_cut").lower()
        if trans not in VALID_TRANSITIONS:
            trans = "zoom_cut"

        out.append(
            {
                "src": staged,
                "mediaType": ctype,
                "startSec": round(cur, 3),
                "endSec": round(c_end, 3),
                "trimStartSec": round(float(cut.get("trim_start_sec") or 0.0), 3),
                "transition": trans,
            }
        )
        cur = c_end
    return out


def _enrich_scene_data(
    scene: dict[str, Any],
    motion_graphic: str,
    chapter_label: str,
) -> tuple[str, dict[str, Any]]:
    """Ensure every Remotion motion-graphics card has rich, clean data (and auto-upgrade number beats)."""
    narration = str(scene.get("narration") or "").strip()
    raw_data = dict(scene.get("overlay_data") or scene.get("data") or {})

    # Carry top-level convenience keys if Gemini wrote them flat
    for k in (
        "badge", "location_or_year", "headline", "highlight_word", "caption",
        "stat_value", "stat_prefix", "stat_suffix", "stat_label", "sub_note", "bar_pct",
        "top_label", "top_text", "bottom_label", "bottom_text",
        "left_label", "left_text", "right_label", "right_text",
        "source", "quote", "tag", "statement", "title", "location_tag",
        "milestones", "steps", "flow_steps", "chapter_num", "heading", "subtitle",
    ):
        if k in scene and k not in raw_data and scene[k] is not None:
            raw_data[k] = scene[k]

    # Auto-upgrade plain broll_kinetic beats containing clear stats into animated stat_counter
    if motion_graphic == "broll_kinetic" and not raw_data.get("stat_value"):
        detected = _extract_stat_from_text(narration)
        if detected:
            motion_graphic = "stat_counter"
            raw_data.update(detected)
            raw_data.setdefault("stat_label", _short_words(raw_data.get("headline") or narration, 6))
            raw_data.setdefault("sub_note", _short_words(chapter_label or "Key Fact", 5))

    if motion_graphic in ("stat_counter", "stat_bars"):
        if not raw_data.get("stat_value"):
            detected = _extract_stat_from_text(narration)
            if detected:
                raw_data.update(detected)
            else:
                raw_data["stat_value"] = "100"
                raw_data.setdefault("stat_suffix", "%")
        raw_data.setdefault("stat_label", _short_words(raw_data.get("headline") or narration, 7))
        raw_data.setdefault("bar_pct", 84)

    elif motion_graphic == "comparison_card":
        if not raw_data.get("top_text") and not raw_data.get("left_text"):
            parts = re.split(r"\b(?:but|instead|however|yet)\b", narration, maxsplit=1, flags=re.IGNORECASE)
            if len(parts) == 2 and len(parts[0].split()) >= 3 and len(parts[1].split()) >= 3:
                raw_data["top_text"] = _short_words(parts[0], 8)
                raw_data["bottom_text"] = _short_words(parts[1], 8)
                raw_data.setdefault("top_label", raw_data.get("left_label") or "MYTH")
                raw_data.setdefault("bottom_label", raw_data.get("right_label") or "REALITY")
            else:
                motion_graphic = "svg_callout"
                raw_data["tag"] = chapter_label or "KEY FACT"
                raw_data["statement"] = _short_words(narration, 11)
        else:
            raw_data.setdefault("top_label", raw_data.get("left_label") or "MYTH")
            raw_data.setdefault("bottom_label", raw_data.get("right_label") or "REALITY")

    elif motion_graphic == "news_clipping":
        raw_data.setdefault("source", "DOCUMENTED ARCHIVE")
        raw_data.setdefault("headline", _short_words(chapter_label or narration, 7))
        raw_data.setdefault("quote", _short_words(narration, 16))

    elif motion_graphic == "timeline_steps":
        raw_data.setdefault("title", chapter_label or "TIMELINE")
        if not raw_data.get("milestones") and not raw_data.get("steps"):
            sentences = [s.strip() for s in re.split(r"[.!?]+", narration) if s.strip()]
            raw_data["milestones"] = [
                {"year": f"0{i + 1}", "text": _short_words(s, 7)}
                for i, s in enumerate((sentences or [narration])[:3])
            ]

    elif motion_graphic == "floating_3d_card":
        raw_data.setdefault("tag", chapter_label or "HOW IT WORKS")
        if not raw_data.get("flow_steps"):
            sentences = [s.strip() for s in re.split(r"[.!?,]+", narration) if len(s.strip()) > 6]
            labels = ["01 CAUSE", "02 SHIFT", "03 RESULT"]
            steps = []
            for i in range(3):
                txt = sentences[i] if i < len(sentences) else narration
                steps.append({"label": labels[i], "text": _short_words(txt, 7)})
            raw_data["flow_steps"] = steps

    elif motion_graphic == "svg_callout":
        raw_data.setdefault("tag", chapter_label or "KEY TAKEAWAY")
        raw_data.setdefault("statement", _short_words(raw_data.get("caption") or narration, 11))

    elif motion_graphic == "chapter_opener":
        raw_data.setdefault("chapter_num", chapter_label.split(":")[0] if ":" in chapter_label else "CHAPTER")
        raw_data.setdefault("heading", chapter_label)

    else:
        raw_data.setdefault("badge", raw_data.get("location_or_year") or chapter_label or "EXPLAINED")
        hl = raw_data.get("headline") or raw_data.get("caption") or _short_words(narration, 7)
        raw_data["headline"] = hl
        raw_data["highlight_word"] = _pick_highlight_word(hl, raw_data.get("highlight_word"))

    return motion_graphic, raw_data


def build_short_remotion_props(
    plan: dict[str, Any],
    audio_info: dict[str, Any],
    scene_cuts: dict[int, list[dict[str, Any]]],
    cover_jpg_src: str = "",
    audio_src: str = "",
    stage_dir: Path | None = None,
    stage_prefix: str = "",
    fps: int = 30,
) -> dict[str, Any]:
    """Assemble full TimelineProps JSON payload for the 9:16 `ShortVideo` Remotion composition."""
    stage_cache: dict[str, str] = {}
    scenes_in = plan.get("scenes", [])
    timings = {int(t["scene_id"]): t for t in audio_info.get("scene_timings", [])}
    total_dur = max(4.0, float(audio_info.get("total_duration") or 30.0))

    scene_blocks: list[dict[str, Any]] = []
    for idx, sc in enumerate(scenes_in):
        sid = int(sc.get("scene_id", idx + 1))
        tm = timings.get(sid) or {}
        s_start = 0.0 if idx == 0 else float(tm.get("start") or 0.0)
        s_end = total_dur if idx == len(scenes_in) - 1 else float(tm.get("end") or min(total_dur, s_start + 4.0))
        if s_end <= s_start:
            s_end = min(total_dur, s_start + 2.5)

        ch_label = str(sc.get("section") or sc.get("chapter_label") or plan.get("topic_category") or "EXPLAINED").replace("_", " ")
        mg = _map_motion_graphic(sc.get("template") or sc.get("overlay_type"), fallback="broll_kinetic")
        mg, data = _enrich_scene_data(sc, mg, ch_label)
        icon_hint = _infer_icon(f"{sc.get('narration', '')} {ch_label} {data.get('headline', '')}", sc.get("icon_hint"))
        accent = ACCENT_PALETTE[idx % len(ACCENT_PALETTE)]

        cuts = _build_cuts_payload(
            scene_cuts.get(sid, []),
            scene_start=s_start,
            scene_end=s_end,
            stage_dir=stage_dir,
            stage_prefix=stage_prefix,
            stage_cache=stage_cache,
            tag=f"s{sid}",
        )
        scene_blocks.append(
            {
                "sceneId": sid,
                "startSec": round(s_start, 3),
                "endSec": round(s_end, 3),
                "chapterLabel": ch_label,
                "accentColor": accent,
                "motionGraphic": mg,
                "iconHint": icon_hint,
                "data": data,
                "cuts": cuts,
            }
        )

    words_out = [
        {
            "word": str(w.get("word") or ""),
            "start": round(float(w.get("start") or 0.0), 3),
            "end": round(float(w.get("end") or 0.0), 3),
            "sceneId": int(w["scene_id"]) if "scene_id" in w else undefined_none(),
        }
        for w in audio_info.get("words", [])
        if str(w.get("word") or "").strip()
    ]
    for w in words_out:
        if w["sceneId"] is None:
            del w["sceneId"]

    cover_hook = str(plan.get("cover_hook") or plan.get("youtube_title") or plan.get("title") or "").strip()
    cover_hi = str(plan.get("cover_highlight_word") or _pick_highlight_word(cover_hook)).strip()

    return {
        "format": "short",
        "fps": fps,
        "width": 1080,
        "height": 1920,
        "totalDurationSec": round(total_dur, 3),
        "audioSrc": audio_src,
        "coverImageSrc": cover_jpg_src,
        "coverHook": cover_hook,
        "coverHighlightWord": cover_hi,
        "topicCategory": str(plan.get("topic_category") or ""),
        "scenes": scene_blocks,
        "words": words_out,
        "showSubscribePill": True,
        "showCoverIntro": bool(cover_jpg_src or cover_hook),
    }


def undefined_none() -> None:
    return None


def _run_node_render(args: list[str], timeout_sec: int = 1800) -> None:
    cmd = ["node", str(RENDER_SCRIPT), *args]
    print(f"[remotion-bridge] Running: {' '.join(cmd)}")
    res = subprocess.run(cmd, cwd=str(REPO_ROOT), timeout=timeout_sec)
    if res.returncode != 0:
        raise RuntimeError(f"Remotion render failed with exit code {res.returncode}")


def render_short_via_remotion(
    plan: dict[str, Any],
    audio_info: dict[str, Any],
    scene_cuts: dict[int, list[dict[str, Any]]],
    cover_jpg: Path | None,
    output_mp4: Path,
    fps: int = 30,
    crf: int = 20,
) -> Path:
    """Render a crisp 1080x1920 @ 30fps Short via Remotion with staged local media."""
    run_id = f"run_{uuid.uuid4().hex[:10]}"
    stage_dir = REMOTION_PUBLIC_DIR / run_id
    stage_dir.mkdir(parents=True, exist_ok=True)
    props_path = stage_dir / "short_props.json"

    try:
        stage_cache: dict[str, str] = {}
        audio_src = _stage_file(audio_info["master_wav"], stage_dir, run_id, stage_cache, "master")
        cover_src = _stage_file(cover_jpg, stage_dir, run_id, stage_cache, "cover") if cover_jpg else ""

        props = build_short_remotion_props(
            plan=plan,
            audio_info=audio_info,
            scene_cuts=scene_cuts,
            cover_jpg_src=cover_src,
            audio_src=audio_src,
            stage_dir=stage_dir,
            stage_prefix=run_id,
            fps=fps,
        )
        props_path.write_text(json.dumps(props, indent=2), encoding="utf-8")
        output_mp4.parent.mkdir(parents=True, exist_ok=True)

        _run_node_render(
            [
                "--composition", "ShortVideo",
                "--props", str(props_path),
                "--out", str(output_mp4.resolve()),
                "--crf", str(crf),
            ],
            timeout_sec=900,
        )
        return output_mp4
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)


def render_longform_via_remotion(
    beats: list[dict[str, Any]],
    beat_timings: list[dict[str, Any]],
    beat_cuts: dict[int, list[dict[str, Any]]],
    words: list[dict[str, Any]],
    master_wav: Path,
    work_dir: Path,
    output_mp4: Path,
    fps: int = 30,
    crf: int = 22,
) -> Path:
    """Group beats by chapter, render in ONE Remotion bundle/browser session, concat & mux audio."""
    run_id = f"run_{uuid.uuid4().hex[:10]}"
    stage_dir = REMOTION_PUBLIC_DIR / run_id
    stage_dir.mkdir(parents=True, exist_ok=True)
    chapters_out_dir = work_dir / "remotion_chapters"
    chapters_out_dir.mkdir(parents=True, exist_ok=True)

    try:
        stage_cache: dict[str, str] = {}
        total_dur = max(1.0, float(beat_timings[-1]["end"]) if beat_timings else 60.0)

        # Group contiguous beats by chapter key (_chapter_index preferred, else _chapter_label)
        chapter_groups: list[tuple[str, list[int]]] = []
        for idx, b in enumerate(beats):
            ch_key = str(b.get("_chapter_index") if b.get("_chapter_index") is not None else b.get("_chapter_label") or "0")
            if not chapter_groups or chapter_groups[-1][0] != ch_key:
                chapter_groups.append((ch_key, [idx]))
            else:
                chapter_groups[-1][1].append(idx)

        manifest_items: list[dict[str, str]] = []
        chapter_mp4s: list[Path] = []

        for g_idx, (_, indices) in enumerate(chapter_groups):
            first_i = indices[0]
            last_i = indices[-1]
            ch_start = 0.0 if g_idx == 0 else float(beat_timings[first_i]["start"])
            ch_end = total_dur if g_idx == len(chapter_groups) - 1 else float(beat_timings[last_i + 1]["start"])
            ch_dur = max(1.0, ch_end - ch_start)

            ch_scenes: list[dict[str, Any]] = []
            for local_pos, b_idx in enumerate(indices):
                beat = beats[b_idx]
                bt = beat_timings[b_idx]
                abs_s = ch_start if local_pos == 0 else float(bt["start"])
                abs_e = ch_end if local_pos == len(indices) - 1 else float(beat_timings[b_idx + 1]["start"])
                rel_s = max(0.0, abs_s - ch_start)
                rel_e = max(rel_s + 0.5, abs_e - ch_start)

                ch_label = str(beat.get("_chapter_label") or f"Chapter {g_idx + 1}")
                fallback_mg = "chapter_opener" if (beat.get("overlay_type") == "chapter_title") else "broll_kinetic"
                mg = _map_motion_graphic(beat.get("overlay_type") or beat.get("template"), fallback=fallback_mg)
                mg, data = _enrich_scene_data(beat, mg, ch_label)
                icon_hint = _infer_icon(
                    f"{beat.get('narration', '')} {ch_label} {data.get('headline', '')}",
                    beat.get("icon_hint"),
                )
                accent = ACCENT_PALETTE[(g_idx + local_pos) % len(ACCENT_PALETTE)]

                cuts = _build_cuts_payload(
                    beat_cuts.get(b_idx, []),
                    scene_start=rel_s,
                    scene_end=rel_e,
                    stage_dir=stage_dir,
                    stage_prefix=run_id,
                    stage_cache=stage_cache,
                    tag=f"ch{g_idx}_b{b_idx}",
                )
                ch_scenes.append(
                    {
                        "sceneId": b_idx + 1,
                        "startSec": round(rel_s, 3),
                        "endSec": round(rel_e, 3),
                        "chapterLabel": ch_label,
                        "accentColor": accent,
                        "motionGraphic": mg,
                        "iconHint": icon_hint,
                        "data": data,
                        "cuts": cuts,
                    }
                )

            ch_words = []
            for w in words:
                ws = float(w.get("start") or 0.0)
                we = float(w.get("end") or ws)
                if we < ch_start or ws > ch_end:
                    continue
                word_txt = str(w.get("word") or "").strip()
                if not word_txt:
                    continue
                ch_words.append(
                    {
                        "word": word_txt,
                        "start": round(max(0.0, ws - ch_start), 3),
                        "end": round(max(0.05, min(ch_dur, we - ch_start)), 3),
                    }
                )

            show_sub = g_idx == len(chapter_groups) - 1 or g_idx == len(chapter_groups) // 2
            ch_props = {
                "format": "longform",
                "fps": fps,
                "width": 1920,
                "height": 1080,
                "totalDurationSec": round(ch_dur, 3),
                "scenes": ch_scenes,
                "words": ch_words,
                "globalProgressStart": round(ch_start / total_dur, 4),
                "globalProgressEnd": round(ch_end / total_dur, 4),
                "showSubscribePill": show_sub,
                "showCoverIntro": False,
            }

            props_path = stage_dir / f"chapter_{g_idx:02d}_props.json"
            props_path.write_text(json.dumps(ch_props), encoding="utf-8")
            out_ch_mp4 = chapters_out_dir / f"chapter_{g_idx:02d}.mp4"
            chapter_mp4s.append(out_ch_mp4)
            manifest_items.append(
                {
                    "propsPath": str(props_path),
                    "outMp4": str(out_ch_mp4.resolve()),
                }
            )

        manifest_path = stage_dir / "batch_manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "composition": "LongFormVideo",
                    "crf": crf,
                    "chapters": manifest_items,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        # Render all chapters in one bundle + single headless Chrome session
        _run_node_render(["--batch-manifest", str(manifest_path)], timeout_sec=3600)

        # Concat silent chapter MP4s cleanly via FFmpeg copy and mux master_wav
        concat_txt = chapters_out_dir / "concat.txt"
        concat_txt.write_text(
            "\n".join(f"file '{p.resolve().as_posix()}'" for p in chapter_mp4s) + "\n",
            encoding="utf-8",
        )
        silent_mp4 = chapters_out_dir / "concat_silent.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "concat", "-safe", "0", "-i", str(concat_txt),
                "-c", "copy", str(silent_mp4),
            ],
            check=True,
        )

        output_mp4.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(silent_mp4),
                "-i", str(master_wav),
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                "-movflags", "+faststart",
                "-shortest",
                str(output_mp4),
            ],
            check=True,
        )
        return output_mp4
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)
