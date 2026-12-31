"""Animated 16:9 (1920x1080 @ 24fps) Documentary Motion-Graphics Renderer & High-CTR 1280x720 Thumbnail Engine.

Upgrades static zooming slides into true Johnny Harris / Vox / Dhruv Rathee animated documentaries:
  1. Mixes real moving video clips (Wikimedia Commons / NASA / Pexels / Pixabay) with dynamic multi-cut
     visual beats (wide push -> focal zoom punch + red spotlight bracket -> animated diagram/callout).
  2. Live frame-by-frame animated visualizers synced to narration:
       - `chapter_title`:      animated kinetic title slash, expanding gold rule, floating light particles
       - `cinematic_photo`:    multi-cut camera + animated red-marker focus circle/arrow + kinetic spoken keywords
       - `stat_callout`:       live ticking number counter + animated rising 4-bar data chart + peak callout arrow
       - `news_clipping`:      sliding archival dossier + sweeping yellow highlighter + drawing red ink circle + stamp
       - `timeline_card`:      animated shooting progress beam + sequentially pulsing radar milestone nodes
       - `comparison_card`:    left/right slam-in VS showdown + glowing diagonal slash + impact badges
       - `quote_card`:         animated 3-step cause->effect flow diagram with traveling signal dots & glowing arrows
  3. High-CTR Viral 1280x720 YouTube Thumbnail (`build_youtube_thumbnail_16x9`):
       - Dramatic split lighting, zoomed circular mystery spotlight inset with glowing red/gold neon ring,
         curved glossy red YouTube arrow, tilted urgency stamp, and massive 3D extruded yellow/white headline.
"""

from __future__ import annotations

import hashlib
import math
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from scripts.media_fetcher import extract_video_frames
from scripts.video_renderer import (
    COVER_GOLD_RGB,
    COVER_YELLOW_RGB,
    _NICHE_BADGE_LABELS,
    _wrap_text,
    ease_out_back,
    ease_out_cubic,
    get_font,
)

W_16X9, H_16X9 = 1920, 1080
FPS_16X9 = 24
ANIM_FPS = 12  # Snappy Vox/Johnny Harris editorial animation cadence, encoded cleanly to 24fps H.264
THUMB_W, THUMB_H = 1280, 720

RED_ALERT_RGB = (255, 42, 42)
ELECTRIC_YELLOW_RGB = (255, 230, 0)
CYAN_ACCENT_RGB = (56, 189, 248)
EMERALD_RGB = (34, 197, 94)

_STOPWORDS_KW = {
    "the", "and", "that", "this", "with", "from", "into", "they", "them", "their", "there",
    "where", "when", "what", "which", "about", "would", "could", "should", "have", "been",
    "were", "will", "just", "than", "then", "very", "more", "most", "some", "many", "only",
    "over", "such", "also", "like", "even", "here", "make", "made", "still", "never", "every",
    "because", "through", "between", "before", "after", "around", "really", "actually",
    "imagine", "think", "story", "world", "people", "something", "nothing", "everything",
}


def _cover_crop(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    scale = max(target_w / img.width, target_h / img.height)
    nw, nh = max(target_w, int(round(img.width * scale))), max(target_h, int(round(img.height * scale)))
    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = (nw - target_w) // 2
    y0 = (nh - target_h) // 2
    return resized.crop((x0, y0, x0 + target_w, y0 + target_h))


def _prepare_16x9_image(img_path: Path) -> Image.Image:
    """Load and color-grade oversized 2240x1260 canvas for smooth multi-shot camera motion."""
    im = Image.open(img_path).convert("RGB")
    im = _cover_crop(im, 2240, 1260)
    im = ImageEnhance.Contrast(im).enhance(1.12)
    im = ImageEnhance.Color(im).enhance(1.04)
    return im


def _sample_dynamic_camera_16x9(
    src: Image.Image,
    t: float,
    dur: float,
    beat_idx: int,
) -> tuple[Image.Image, int]:
    """Dynamic multi-cut documentary camera (cuts/punches every ~4.5s so visuals never feel static!).

    Returns (1920x1080 RGB frame, shot_index 0|1|2).
    """
    prog = max(0.0, min(1.0, t / max(dur, 0.5)))
    # Multi-shot rhythm for beats > 6.5s: Shot 0 (wide push), Shot 1 (zoomed focal punch), Shot 2 (wide drift)
    if dur >= 6.5:
        if prog < 0.36:
            shot = 0
            sp = prog / 0.36
            zoom = 1.00 + 0.08 * sp
            fx = 0.50 + (0.08 if beat_idx % 2 == 0 else -0.08) * sp
            fy = 0.48
        elif prog < 0.72:
            shot = 1
            sp = (prog - 0.36) / 0.36
            # Snappy zoom punch-in onto focal subject!
            punch = ease_out_cubic(min(1.0, sp / 0.12))
            zoom = 1.12 + 0.04 * punch + 0.04 * sp
            fx = 0.58 if beat_idx % 2 == 0 else 0.42
            fy = 0.44 + 0.05 * sp
        else:
            shot = 2
            sp = (prog - 0.72) / 0.28
            zoom = 1.08 - 0.08 * sp
            fx = 0.50 - (0.10 if beat_idx % 2 == 0 else -0.10) * sp
            fy = 0.50
    else:
        shot = 0
        zoom = 1.02 + 0.10 * prog if beat_idx % 2 == 0 else 1.12 - 0.09 * prog
        fx = 0.50 + (0.12 if beat_idx % 2 == 0 else -0.12) * (prog - 0.5)
        fy = 0.48

    crop_w = max(640, min(src.width, int(src.width / zoom)))
    crop_h = max(360, min(src.height, int(src.height / zoom)))
    max_dx = max(0, src.width - crop_w)
    max_dy = max(0, src.height - crop_h)
    x0 = int(max_dx * max(0.0, min(1.0, fx)))
    y0 = int(max_dy * max(0.0, min(1.0, fy)))
    cropped = src.crop((x0, y0, x0 + crop_w, y0 + crop_h))
    return cropped.resize((W_16X9, H_16X9), Image.Resampling.BILINEAR), shot


_SCRIM_CACHE: dict[str, Image.Image] = {}


def _get_16x9_scrim(mode: str = "standard") -> Image.Image:
    """Cached editorial dark gradient scrim for 1920x1080 documentary legibility."""
    if mode in _SCRIM_CACHE:
        return _SCRIM_CACHE[mode]
    yy, xx = np.mgrid[0:H_16X9, 0:W_16X9].astype(np.float32)
    bot_grad = np.clip((yy - 680.0) / 400.0, 0.0, 1.0) * 0.78
    top_grad = np.clip((190.0 - yy) / 190.0, 0.0, 1.0) * 0.40

    if mode == "chapter_title":
        alpha = np.full((H_16X9, W_16X9), 0.72, dtype=np.float32)
    elif mode == "left_panel":
        left_grad = np.clip((1060.0 - xx) / 1060.0, 0.0, 1.0) * 0.76
        alpha = np.clip(0.20 + left_grad + bot_grad * 0.55, 0.0, 0.88)
    elif mode == "right_panel":
        right_grad = np.clip((xx - 800.0) / 1120.0, 0.0, 1.0) * 0.76
        alpha = np.clip(0.20 + right_grad + bot_grad * 0.55, 0.0, 0.88)
    else:
        alpha = np.clip(0.16 + top_grad + bot_grad, 0.0, 0.80)

    rgba = np.zeros((H_16X9, W_16X9, 4), dtype=np.uint8)
    rgba[:, :, 0] = 8
    rgba[:, :, 1] = 11
    rgba[:, :, 2] = 18
    rgba[:, :, 3] = (alpha * 255).astype(np.uint8)
    im = Image.fromarray(rgba, mode="RGBA")
    _SCRIM_CACHE[mode] = im
    return im


def _paste_shadow_card_16x9(
    canvas: Image.Image, card: Image.Image, x: int, y: int, angle: float = 0.0
) -> None:
    if abs(angle) > 0.05:
        card = card.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    # Fast lightweight drop shadow (no heavy full-screen blur per frame!)
    shadow = Image.new("RGBA", card.size, (0, 0, 0, 0))
    alpha = card.split()[-1].point(lambda p: int(p * 0.45))
    shadow.paste((0, 0, 0, 255), (0, 0), alpha)
    canvas.alpha_composite(shadow, (x + 12, y + 16))
    canvas.alpha_composite(card, (x, y))


def _draw_ambient_particles(draw: ImageDraw.ImageDraw, t: float, seed: int, accent: tuple[int, int, int]) -> None:
    """Subtle drifting documentary dust/light bokeh particles so every frame feels alive."""
    for i in range(14):
        h = (seed * 31 + i * 97) % 1000
        bx = ((h * 1.93 + t * (18 + (i % 5) * 7)) % (W_16X9 + 80)) - 40
        by = ((h * 1.17 + math.sin(t * 0.9 + i) * 35 - t * (10 + (i % 3) * 5)) % (H_16X9 + 60)) - 30
        r = 2 + (i % 4)
        a = int(38 + 26 * (0.5 + 0.5 * math.sin(t * 2.4 + i)))
        col = accent if i % 3 == 0 else (255, 255, 255)
        draw.ellipse([bx - r, by - r, bx + r, by + r], fill=(col[0], col[1], col[2], a))


def _draw_animated_curved_arrow(
    draw: ImageDraw.ImageDraw,
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    prog: float,
    color: tuple[int, int, int] = RED_ALERT_RGB,
    width: int = 12,
    head_size: int = 34,
) -> None:
    """Draw a smooth quadratic Bezier YouTube-style curved arrow animated from 0.0 -> 1.0."""
    prog = max(0.0, min(1.0, prog))
    if prog <= 0.02:
        return
    steps = max(8, int(36 * prog))
    pts: list[tuple[float, float]] = []
    for s in range(steps + 1):
        u = (s / steps) * prog
        x = (1 - u) ** 2 * p0[0] + 2 * (1 - u) * u * p1[0] + (u ** 2) * p2[0]
        y = (1 - u) ** 2 * p0[1] + 2 * (1 - u) * u * p1[1] + (u ** 2) * p2[1]
        pts.append((x, y))

    # Dark outline for contrast, then vivid red/gold body
    for i in range(len(pts) - 1):
        draw.line([pts[i], pts[i + 1]], fill=(10, 12, 16, 230), width=width + 6)
    for i in range(len(pts) - 1):
        draw.line([pts[i], pts[i + 1]], fill=(color[0], color[1], color[2], 255), width=width)

    if prog > 0.35 and len(pts) >= 2:
        ex, ey = pts[-1]
        px, py = pts[-2]
        ang = math.atan2(ey - py, ex - px)
        h_scale = ease_out_back(min(1.0, (prog - 0.35) / 0.35)) * head_size
        a1 = ang + math.pi * 0.78
        a2 = ang - math.pi * 0.78
        tip = (ex + math.cos(ang) * (h_scale * 0.25), ey + math.sin(ang) * (h_scale * 0.25))
        wing1 = (ex + math.cos(a1) * h_scale, ey + math.sin(a1) * h_scale)
        wing2 = (ex + math.cos(a2) * h_scale, ey + math.sin(a2) * h_scale)
        draw.polygon([tip, wing1, wing2], fill=(color[0], color[1], color[2], 255), outline=(10, 12, 16, 240))


def _draw_animated_red_circle(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    prog: float,
    color: tuple[int, int, int] = RED_ALERT_RGB,
    width: int = 8,
) -> None:
    """Animate a hand-drawn documentary red marker circle sweeping 360 degrees."""
    prog = max(0.0, min(1.0, prog))
    if prog <= 0.02:
        return
    steps = max(10, int(48 * prog))
    pts: list[tuple[float, float]] = []
    for s in range(steps + 1):
        ang = -math.pi / 2 + (s / steps) * (2.08 * math.pi * prog)
        wobble = 1.0 + 0.03 * math.sin(ang * 3.0)
        pts.append((cx + math.cos(ang) * rx * wobble, cy + math.sin(ang) * ry * wobble))
    for i in range(len(pts) - 1):
        draw.line([pts[i], pts[i + 1]], fill=(10, 12, 18, 200), width=width + 5)
    for i in range(len(pts) - 1):
        draw.line([pts[i], pts[i + 1]], fill=(color[0], color[1], color[2], 245), width=width)


def _extract_kinetic_keywords(beat: dict[str, Any]) -> list[str]:
    """Extract 3 punchy spoken visual callouts (numbers, years, key phrases) directly from the beat narration."""
    narration = str(beat.get("narration") or "")
    od = beat.get("overlay_data") or {}
    out: list[str] = []

    loc = str(od.get("location_or_year") or "").strip()
    if loc:
        out.append(loc.upper()[:28])

    # Pull dramatic numbers/years/percentages/dollar stats directly from spoken text
    for m in re.findall(r"(?:\$\d[\d,\.]*\s*(?:billion|million|thousand|B|M|K)?|\b\d[\d,\.]*\s*(?:%|percent|years|miles|km|feet|meters|tons|days|hours|people|ships|crew)\b|\b(?:1[5-9]\d\d|20[0-2]\d)\b)", narration, flags=re.IGNORECASE):
        tok = m.strip().upper()
        if tok and tok not in out:
            out.append(tok[:24])

    # Pull capitalized multi-word names/places or high-impact words
    for m in re.findall(r"\b[A-Z][a-z]{3,}(?:\s+[A-Z][a-z]{3,})?\b", narration[1:]):
        tok = m.strip().upper()
        if tok.lower() not in _STOPWORDS_KW and tok not in out:
            out.append(tok[:26])

    cap = str(od.get("caption") or "").strip()
    if cap and len(out) < 3:
        out.append(cap.upper()[:30])

    if not out:
        words = [w.strip(".,!?;:\"'").upper() for w in narration.split() if len(w) >= 5 and w.lower() not in _STOPWORDS_KW]
        out = words[:3] or ["TRUE STORY", "KEY DETAIL", "THE REVEAL"]
    return out[:3]


def _extract_flow_steps(beat: dict[str, Any]) -> list[tuple[str, str]]:
    """Split a quote/mechanism beat into 3 crisp animated cause->effect story steps."""
    narration = str(beat.get("narration") or "").strip()
    od = beat.get("overlay_data") or {}
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", narration) if len(s.strip()) > 10]
    labels = ["01 CAUSE", "02 MECHANISM", "03 RESULT"]
    steps: list[tuple[str, str]] = []
    for i in range(3):
        if i < len(sents):
            txt = sents[i][:68]
        elif i == 0 and od.get("quote"):
            txt = str(od["quote"])[:68]
        else:
            txt = str(od.get("tag") or "THE HIDDEN EFFECT")
        steps.append((labels[i], txt))
    return steps


def _find_saliency_center(im: Image.Image) -> tuple[float, float]:
    """Locate the highest-detail focal subject (fx, fy in [0.22..0.78]) via fast gradient energy map."""
    small = im.convert("L").resize((120, 68), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.float32)
    gx = np.abs(np.diff(arr, axis=1, prepend=arr[:, :1]))
    gy = np.abs(np.diff(arr, axis=0, prepend=arr[:1, :]))
    energy = gx + gy
    # Focus away from extreme edges (margins 15%) and downweight plain top sky slightly
    yy, xx = np.mgrid[0:68, 0:120].astype(np.float32)
    center_w = np.exp(-(((xx / 120.0 - 0.5) / 0.36) ** 2 + ((yy / 68.0 - 0.52) / 0.34) ** 2))
    weighted = energy * center_w
    total = float(np.sum(weighted))
    if total <= 1e-3:
        return 0.5, 0.48
    fx = float(np.sum(weighted * (xx / 120.0)) / total)
    fy = float(np.sum(weighted * (yy / 68.0)) / total)
    return max(0.24, min(0.76, fx)), max(0.26, min(0.74, fy))


def _draw_animated_beat_frame(
    bg_rgb: Image.Image,
    beat: dict[str, Any],
    chapter_label: str,
    beat_idx: int,
    total_beats: int,
    t: float,
    dur: float,
    shot: int,
    keywords: list[str],
    flow_steps: list[tuple[str, str]],
    focal_xy: tuple[float, float] = (0.62, 0.44),
) -> Image.Image:
    """Compose ONE live animated 1920x1080 documentary frame with real moving graphics & story callouts."""
    otype = str(beat.get("overlay_type") or "cinematic_photo")
    od = beat.get("overlay_data") or {}
    prog = max(0.0, min(1.0, t / max(dur, 0.5)))

    if otype == "chapter_title":
        scrim_mode = "chapter_title"
    elif otype in ("stat_callout", "quote_card"):
        scrim_mode = "left_panel"
    elif otype == "news_clipping":
        scrim_mode = "right_panel"
    else:
        scrim_mode = "standard"

    canvas = bg_rgb.convert("RGBA")
    canvas.alpha_composite(_get_16x9_scrim(scrim_mode))
    draw = ImageDraw.Draw(canvas)
    accent = COVER_GOLD_RGB

    # Subtle living dust/light particles across every frame
    _draw_ambient_particles(draw, t, seed=beat_idx + 17, accent=accent)

    # Top sleek global progress bar (smoothly advances within the beat too!)
    global_prog = max(0.015, min(1.0, (beat_idx + prog) / max(total_beats, 1)))
    draw.rectangle([0, 0, W_16X9, 7], fill=(255, 255, 255, 38))
    draw.rectangle([0, 0, int(W_16X9 * global_prog), 7], fill=(accent[0], accent[1], accent[2], 248))

    # Top-left animated chapter badge + live pulsing indicator dot
    if otype != "chapter_title" and chapter_label:
        lbl = chapter_label.upper()[:42]
        f_ch = get_font("sans_bold", 22)
        tw = draw.textbbox((0, 0), lbl, font=f_ch)[2]
        draw.rounded_rectangle([54, 38, 54 + tw + 62, 82], radius=22, fill=(10, 14, 22, 198))
        draw.rounded_rectangle([54, 38, 54 + tw + 62, 82], radius=22, outline=(255, 255, 255, 55), width=2)
        pulse_a = int(175 + 80 * math.sin(t * 5.0))
        draw.ellipse([72, 52, 86, 66], fill=(accent[0], accent[1], accent[2], pulse_a))
        draw.text((98, 46), lbl, font=f_ch, fill=(244, 247, 252, 245))

    # =========================================================================
    # 1. ANIMATED CHAPTER TITLE CARD
    # =========================================================================
    if otype == "chapter_title":
        enter = ease_out_cubic(t / 0.55)
        sub_enter = ease_out_cubic((t - 0.35) / 0.55)
        bar_enter = ease_out_cubic((t - 0.20) / 0.65)
        ch_num = str(od.get("chapter_num") or "CHAPTER").upper()
        heading = str(od.get("heading") or chapter_label).upper()
        sub = str(od.get("subtitle") or "")

        # Animated subtle radar rings behind title
        for r_idx, base_r in enumerate((220, 340, 470)):
            rr = base_r + int(18 * math.sin(t * 1.4 + r_idx))
            draw.ellipse(
                [W_16X9 // 2 - rr, H_16X9 // 2 - rr, W_16X9 // 2 + rr, H_16X9 // 2 + rr],
                outline=(accent[0], accent[1], accent[2], 32),
                width=2,
            )

        y_off = int((1.0 - enter) * 44)
        f_num = get_font("sans_bold", 30)
        nw = draw.textbbox((0, 0), ch_num, font=f_num)[2] + 56
        draw.rounded_rectangle(
            [W_16X9 // 2 - nw // 2, 295 + y_off, W_16X9 // 2 + nw // 2, 355 + y_off],
            radius=14,
            fill=(accent[0], accent[1], accent[2], int(255 * enter)),
        )
        draw.text((W_16X9 // 2 - nw // 2 + 28, 307 + y_off), ch_num, font=f_num, fill=(14, 16, 22, int(255 * enter)))

        f_head = get_font("display", 88)
        lines = _wrap_text(heading, f_head, max_width=1560)[:2]
        y = 395 + y_off
        for ln in lines:
            lw = draw.textbbox((0, 0), ln, font=f_head)[2]
            draw.text((W_16X9 // 2 - lw // 2 + 5, y + 7), ln, font=f_head, fill=(0, 0, 0, int(220 * enter)))
            draw.text((W_16X9 // 2 - lw // 2, y), ln, font=f_head, fill=(255, 255, 255, int(255 * enter)))
            y += 108

        bar_half = int(210 * bar_enter)
        if bar_half > 4:
            draw.rounded_rectangle(
                [W_16X9 // 2 - bar_half, y + 14, W_16X9 // 2 + bar_half, y + 23],
                radius=5,
                fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255),
            )
        if sub and sub_enter > 0.02:
            f_sub = get_font("sans_bold", 34)
            sw = draw.textbbox((0, 0), sub, font=f_sub)[2]
            sy = y + 50 + int((1.0 - sub_enter) * 20)
            draw.text((W_16X9 // 2 - sw // 2, sy), sub, font=f_sub, fill=(224, 234, 248, int(245 * sub_enter)))

    # =========================================================================
    # 2. ANIMATED DATA CHART + LIVE TICKING STAT COUNTER (`stat_callout`)
    # =========================================================================
    elif otype == "stat_callout":
        enter = ease_out_back(min(1.0, t / 0.55))
        count_p = ease_out_cubic(min(1.0, (t - 0.25) / 1.5))
        bar_p = ease_out_cubic(min(1.0, (t - 0.45) / 1.4))

        raw_val = str(od.get("stat_value") or "100%")
        lbl = str(od.get("stat_label") or "KEY FACT").upper()
        note = str(od.get("sub_note") or "")

        # Animate numeric value counting up smoothly!
        m_num = re.search(r"(\d[\d,\.]*)", raw_val)
        if m_num:
            num_str = m_num.group(1)
            target_f = float(num_str.replace(",", ""))
            cur_f = target_f * count_p
            if "." in num_str:
                fmt_num = f"{cur_f:,.1f}"
            else:
                fmt_num = f"{int(round(cur_f)):,}"
            display_val = raw_val[: m_num.start()] + fmt_num + raw_val[m_num.end() :]
        else:
            display_val = raw_val

        cw, ch = 840, 520
        card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(card)
        d.rounded_rectangle([0, 0, cw, ch], radius=26, fill=(12, 16, 26, 232))
        d.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=26, outline=(accent[0], accent[1], accent[2], 225), width=3)
        d.rounded_rectangle([40, 32, 40 + int(150 * min(1.0, t / 0.6)), 42], radius=5, fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255))
        d.text((40, 58), "LIVE DATA BREAKDOWN", font=get_font("sans_bold", 22), fill=(170, 186, 212, 255))

        f_big = get_font("display", 112 if len(display_val) <= 7 else 78)
        d.text((40, 96), display_val, font=f_big, fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255))

        ly = 232
        for ln in _wrap_text(lbl, get_font("sans_bold", 30), max_width=cw - 80)[:2]:
            d.text((40, ly), ln, font=get_font("sans_bold", 30), fill=(250, 252, 255, 255))
            ly += 40

        # Animated 4-bar rising comparison graph right inside the card!
        chart_base_y = ch - 76
        bar_heights = [0.28, 0.48, 0.66, 1.0]
        bar_w = 138
        bar_gap = 36
        bx0 = 56
        for bi, frac in enumerate(bar_heights):
            stagger = ease_out_cubic(min(1.0, max(0.0, (bar_p - bi * 0.12) / 0.65)))
            bh = max(10, int(130 * frac * stagger))
            x1 = bx0 + bi * (bar_w + bar_gap)
            col = ELECTRIC_YELLOW_RGB if bi == 3 else (CYAN_ACCENT_RGB if bi == 2 else (78, 96, 128))
            d.rounded_rectangle([x1, chart_base_y - bh, x1 + bar_w, chart_base_y], radius=10, fill=(col[0], col[1], col[2], 240))
        d.line([(44, chart_base_y), (cw - 44, chart_base_y)], fill=(255, 255, 255, 90), width=3)

        if note:
            d.text((40, ch - 52), note[:62], font=get_font("sans_med", 21), fill=(165, 180, 205, 255))

        cx = int(76 - (1.0 - min(1.0, enter)) * 120)
        _paste_shadow_card_16x9(canvas, card, cx, 190)

        # Animated red curved arrow pointing to the peak bar!
        if t > 1.2:
            _draw_animated_curved_arrow(
                draw,
                (cx + 890, 250),
                (cx + 810, 390),
                (cx + 680, 495),
                prog=(t - 1.2) / 0.75,
                color=RED_ALERT_RGB,
                width=10,
                head_size=28,
            )

    # =========================================================================
    # 3. ANIMATED EVIDENCE DOSSIER + SWEEPING HIGHLIGHTER + RED CIRCLE (`news_clipping`)
    # =========================================================================
    elif otype == "news_clipping":
        enter = ease_out_back(min(1.0, t / 0.55))
        hi_sweep = ease_out_cubic(min(1.0, (t - 0.65) / 1.1))
        stamp_p = ease_out_back(min(1.0, max(0.0, (t - 1.8) / 0.35)))

        src = str(od.get("source") or "ARCHIVE REPORT").upper()
        hl = str(od.get("headline") or "Documented Record")
        qt = str(od.get("quote") or "")
        hi = str(od.get("highlight") or "").lower()

        cw, ch = 840, 540
        card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(card)
        d.rounded_rectangle([0, 0, cw, ch], radius=16, fill=(248, 244, 233, 252))
        d.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=16, outline=(206, 198, 180, 255), width=3)
        d.rounded_rectangle([cw // 2 - 90, -4, cw // 2 + 90, 32], radius=6, fill=(235, 224, 190, 230))
        d.text((44, 44), src, font=get_font("sans_bold", 22), fill=(158, 28, 28, 255))
        d.line([(44, 78), (cw - 44, 78)], fill=(28, 30, 34, 225), width=4)

        y = 98
        f_hl = get_font("serif_bold", 42)
        for ln in _wrap_text(hl, f_hl, max_width=cw - 88)[:2]:
            d.text((44, y), ln, font=f_hl, fill=(18, 20, 26, 255))
            y += 52
        d.line([(44, y + 10), (cw - 44, y + 10)], fill=(182, 175, 160, 255), width=2)
        y += 28

        f_body = get_font("serif_reg", 30)
        hl_box = None
        for ln in _wrap_text(f'"{qt}"', f_body, max_width=cw - 88)[:4]:
            bb = d.textbbox((0, 0), ln, font=f_body)
            lw, lh = bb[2] - bb[0], bb[3] - bb[1]
            is_hi = (hi and any(tok in ln.lower() for tok in hi.split() if len(tok) > 3)) or (not hi and hl_box is None)
            if is_hi and hi_sweep > 0.02:
                sw = int((lw + 16) * hi_sweep)
                d.rounded_rectangle([38, y - 2, 38 + sw, y + lh + 10], radius=6, fill=(255, 230, 40, 225))
                if hl_box is None:
                    hl_box = (44 + lw / 2, y + lh / 2, lw / 2 + 24, lh / 2 + 16)
            d.text((44, y), ln, font=f_body, fill=(28, 30, 38, 255))
            y += lh + 18

        # Animated red ink circle around the smoking-gun evidence!
        if hl_box and t > 1.35:
            _draw_animated_red_circle(d, hl_box[0], hl_box[1], hl_box[2], hl_box[3], prog=(t - 1.35) / 0.85, width=6)

        # Impact "VERIFIED FILE" stamp slamming down!
        if stamp_p > 0.05:
            st_x, st_y = cw - 275, ch - 102
            d.rounded_rectangle([st_x, st_y, st_x + 230, st_y + 60], radius=10, outline=(210, 30, 30, int(235 * min(1.0, stamp_p))), width=5)
            d.text((st_x + 22, st_y + 14), "VERIFIED FILE", font=get_font("sans_bold", 26), fill=(210, 30, 30, int(235 * min(1.0, stamp_p))))

        cx = int(990 + (1.0 - min(1.0, enter)) * 180)
        _paste_shadow_card_16x9(canvas, card, cx, 175, angle=-1.6)

    # =========================================================================
    # 4. ANIMATED TIMELINE JOURNEY (`timeline_card`)
    # =========================================================================
    elif otype == "timeline_card":
        enter = ease_out_cubic(min(1.0, t / 0.45))
        beam_p = ease_out_cubic(min(1.0, max(0.0, (t - 0.3) / max(2.2, dur * 0.55))))

        title = str(od.get("title") or "TIMELINE").upper()
        steps = od.get("steps") or []
        cw, ch = 1620, 360
        card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(card)
        d.rounded_rectangle([0, 0, cw, ch], radius=26, fill=(12, 16, 26, 236))
        d.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=26, outline=(accent[0], accent[1], accent[2], 140), width=2)
        d.text((48, 32), title, font=get_font("sans_bold", 26), fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255))

        x_start, x_end = 90, cw - 90
        d.line([(x_start, 112), (x_end, 112)], fill=(255, 255, 255, 55), width=6)
        beam_x = int(x_start + (x_end - x_start) * beam_p)
        d.line([(x_start, 112), (beam_x, 112)], fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255), width=7)

        n_steps = max(len(steps[:3]), 1)
        col_w = (cw - 180) // n_steps
        for i, st in enumerate(steps[:3]):
            cx = x_start + i * col_w
            node_thresh = i / max(n_steps, 1)
            lit = beam_p >= node_thresh
            if lit:
                ring_r = 22 + int(12 * ((t * 1.8 + i * 0.4) % 1.0))
                ring_a = int(190 * (1.0 - ((t * 1.8 + i * 0.4) % 1.0)))
                d.ellipse([cx - ring_r, 112 - ring_r, cx + ring_r, 112 + ring_r], outline=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], ring_a), width=3)
                d.ellipse([cx - 16, 96, cx + 16, 128], fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255))
                d.text((cx, 142), str(st.get("year") or ""), font=get_font("display", 34), fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255))
                ly = 192
                for ln in _wrap_text(str(st.get("text") or ""), get_font("sans_bold", 26), max_width=col_w - 36)[:3]:
                    d.text((cx, ly), ln, font=get_font("sans_bold", 26), fill=(246, 249, 255, 255))
                    ly += 34
            else:
                d.ellipse([cx - 12, 100, cx + 12, 124], fill=(95, 108, 130, 200))

        _paste_shadow_card_16x9(canvas, card, 150, int(340 + (1.0 - enter) * 60))

    # =========================================================================
    # 5. ANIMATED VS SHOWDOWN (`comparison_card`)
    # =========================================================================
    elif otype == "comparison_card":
        left_in = ease_out_back(min(1.0, t / 0.50))
        vs_in = ease_out_back(min(1.0, max(0.0, (t - 0.55) / 0.40)))
        right_in = ease_out_back(min(1.0, max(0.0, (t - 0.90) / 0.55)))

        l_lbl = str(od.get("left_label") or "MYTH").upper()
        l_txt = str(od.get("left_text") or "")
        r_lbl = str(od.get("right_label") or "REALITY").upper()
        r_txt = str(od.get("right_text") or "")
        cw, ch = 750, 390

        c1 = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d1 = ImageDraw.Draw(c1)
        d1.rounded_rectangle([0, 0, cw, ch], radius=24, fill=(38, 16, 22, 238))
        d1.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=24, outline=(RED_ALERT_RGB[0], RED_ALERT_RGB[1], RED_ALERT_RGB[2], 235), width=4)
        bw1 = d1.textbbox((0, 0), l_lbl, font=get_font("sans_bold", 26))[2] + 54
        d1.rounded_rectangle([38, 34, 38 + bw1, 86], radius=12, fill=(RED_ALERT_RGB[0], RED_ALERT_RGB[1], RED_ALERT_RGB[2], 250))
        d1.text((64, 46), l_lbl, font=get_font("sans_bold", 26), fill=(255, 255, 255, 255))
        y1 = 124
        for ln in _wrap_text(l_txt, get_font("display", 40), max_width=cw - 76)[:3]:
            d1.text((38, y1), ln, font=get_font("display", 40), fill=(248, 240, 242, 255))
            y1 += 54
        _paste_shadow_card_16x9(canvas, c1, int(130 - (1.0 - min(1.0, left_in)) * 220), 265)

        if right_in > 0.02:
            c2 = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            d2 = ImageDraw.Draw(c2)
            d2.rounded_rectangle([0, 0, cw, ch], radius=24, fill=(12, 36, 28, 242))
            d2.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=24, outline=(EMERALD_RGB[0], EMERALD_RGB[1], EMERALD_RGB[2], 245), width=4)
            bw2 = d2.textbbox((0, 0), r_lbl, font=get_font("sans_bold", 26))[2] + 54
            d2.rounded_rectangle([38, 34, 38 + bw2, 86], radius=12, fill=(EMERALD_RGB[0], EMERALD_RGB[1], EMERALD_RGB[2], 250))
            d2.text((64, 46), r_lbl, font=get_font("sans_bold", 26), fill=(10, 22, 16, 255))
            y2 = 124
            for ln in _wrap_text(r_txt, get_font("display", 40), max_width=cw - 76)[:3]:
                d2.text((38, y2), ln, font=get_font("display", 40), fill=(255, 255, 255, 255))
                y2 += 54
            _paste_shadow_card_16x9(canvas, c2, int(1040 + (1.0 - min(1.0, right_in)) * 220), 265)

        if vs_in > 0.05:
            vr = int(58 * min(1.08, vs_in))
            draw.ellipse([W_16X9 // 2 - vr, 460 - vr, W_16X9 // 2 + vr, 460 + vr], fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255), outline=(10, 12, 18, 255), width=6)
            f_vs = get_font("display", 44)
            vbb = draw.textbbox((0, 0), "VS", font=f_vs)
            draw.text((W_16X9 // 2 - (vbb[2] - vbb[0]) // 2, 460 - (vbb[3] - vbb[1]) // 2 - 4), "VS", font=f_vs, fill=(14, 16, 22, 255))

    # =========================================================================
    # 6. ANIMATED 3-STEP CAUSE -> EFFECT FLOW DIAGRAM (`quote_card`)
    # =========================================================================
    elif otype == "quote_card":
        tag = str(od.get("tag") or "HOW IT ACTUALLY WORKS").upper()
        f_tag = get_font("sans_bold", 26)
        tw = draw.textbbox((0, 0), tag, font=f_tag)[2] + 48
        draw.rounded_rectangle([90, 165, 90 + tw, 218], radius=14, fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 245))
        draw.text((114, 177), tag, font=f_tag, fill=(14, 16, 22, 255))

        box_w, box_h = 500, 340
        gap = 120
        start_x = 90
        box_y = 265
        f_step_lbl = get_font("sans_bold", 22)
        for idx_s, (st_lbl, st_txt) in enumerate(flow_steps):
            delay = idx_s * max(1.1, dur * 0.22)
            p_box = ease_out_back(min(1.0, max(0.0, (t - delay) / 0.50)))
            if p_box <= 0.02:
                continue
            bx = start_x + idx_s * (box_w + gap)
            by = int(box_y + (1.0 - min(1.0, p_box)) * 55)
            is_final = idx_s == 2
            border_col = ELECTRIC_YELLOW_RGB if is_final else CYAN_ACCENT_RGB

            card = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
            d = ImageDraw.Draw(card)
            d.rounded_rectangle([0, 0, box_w, box_h], radius=24, fill=(12, 18, 30, 236))
            d.rounded_rectangle([0, 0, box_w - 1, box_h - 1], radius=24, outline=(border_col[0], border_col[1], border_col[2], 230), width=4 if is_final else 3)
            # Dynamic pill width so labels like '02 MECHANISM' never clip!
            lbl_w = d.textbbox((0, 0), st_lbl, font=f_step_lbl)[2] + 38
            d.rounded_rectangle([28, 28, 28 + lbl_w, 72], radius=10, fill=(border_col[0], border_col[1], border_col[2], 245))
            d.text((47, 38), st_lbl, font=f_step_lbl, fill=(12, 16, 24, 255))
            ty = 98
            for ln in _wrap_text(st_txt, get_font("sans_bold", 30), max_width=box_w - 56)[:5]:
                d.text((28, ty), ln, font=get_font("sans_bold", 30), fill=(250, 252, 255, 255))
                ty += 42
            _paste_shadow_card_16x9(canvas, card, bx, by)

            if idx_s < 2:
                arr_p = ease_out_cubic(min(1.0, max(0.0, (t - (delay + 0.45)) / 0.55)))
                if arr_p > 0.02:
                    ax0 = bx + box_w + 14
                    ax1 = bx + box_w + gap - 18
                    ay = box_y + box_h // 2
                    cur_ax = ax0 + (ax1 - ax0) * arr_p
                    draw.line([(ax0, ay), (cur_ax, ay)], fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255), width=8)
                    if arr_p > 0.7:
                        draw.polygon([(ax1 + 6, ay), (ax1 - 22, ay - 16), (ax1 - 22, ay + 16)], fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255))
                    dot_x = ax0 + (ax1 - ax0) * ((t * 1.4 + idx_s * 0.3) % 1.0)
                    draw.ellipse([dot_x - 10, ay - 10, dot_x + 10, ay + 10], fill=(255, 255, 255, 240))

    # =========================================================================
    # 7. UPGRADED ANIMATED STORY SCENE (`cinematic_photo` default)
    # =========================================================================
    else:
        loc = str(od.get("location_or_year") or "").upper()
        cap = str(od.get("caption") or "")

        # Shot 1: Saliency-targeted red focus circle + curved arrow locking directly onto the photo's real subject!
        if shot == 1 or (dur < 6.5 and prog > 0.35):
            focus_t = max(0.0, t - dur * 0.36) if dur >= 6.5 else max(0.0, t - dur * 0.35)
            fcx = int(max(420, min(W_16X9 - 320, focal_xy[0] * W_16X9)))
            fcy = int(max(260, min(H_16X9 - 380, focal_xy[1] * H_16X9)))
            _draw_animated_red_circle(draw, fcx, fcy, 150, 128, prog=focus_t / 0.85, color=RED_ALERT_RGB, width=8)
            if focus_t > 0.45:
                from_left = fcx >= W_16X9 // 2
                arrow_start = (fcx - 360, fcy - 150) if from_left else (fcx + 360, fcy - 150)
                arrow_ctrl = (fcx - 210, fcy - 190) if from_left else (fcx + 210, fcy - 190)
                arrow_end = (fcx - 145, fcy - 85) if from_left else (fcx + 145, fcy - 85)
                _draw_animated_curved_arrow(draw, arrow_start, arrow_ctrl, arrow_end, prog=(focus_t - 0.45) / 0.65, color=RED_ALERT_RGB, width=10, head_size=30)

        # Kinetic spoken keyword callout pills popping in across the beat
        if keywords:
            kw_idx = min(len(keywords) - 1, int(prog * len(keywords)))
            kw_text = keywords[kw_idx]
            kw_local = (prog * len(keywords)) - kw_idx
            kw_enter = ease_out_back(min(1.0, kw_local / 0.25))
            if kw_enter > 0.05:
                f_kw = get_font("display", 46)
                kbb = draw.textbbox((0, 0), kw_text, font=f_kw)
                kw_w = (kbb[2] - kbb[0]) + 56
                kw_h = (kbb[3] - kbb[1]) + 34
                kx = 72 if focal_xy[0] >= 0.5 else (W_16X9 - kw_w - 72)
                ky = int(170 + (1.0 - min(1.0, kw_enter)) * 36)
                draw.rounded_rectangle([kx + 6, ky + 8, kx + kw_w + 6, ky + kw_h + 8], radius=16, fill=(0, 0, 0, 175))
                draw.rounded_rectangle([kx, ky, kx + kw_w, ky + kw_h], radius=16, fill=(14, 18, 28, 232))
                draw.rounded_rectangle([kx, ky, kx + kw_w, ky + kw_h], radius=16, outline=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 240), width=3)
                draw.text((kx + 28, ky + 14), kw_text, font=f_kw, fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255))

        if loc or cap:
            bar_enter = ease_out_cubic(min(1.0, t / 0.45))
            bx = int(64 - (1.0 - bar_enter) * 80)
            by = 730
            draw.rounded_rectangle([bx, by, bx + 9, by + 98], radius=4, fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255))
            if loc:
                draw.text((bx + 26, by + 2), loc, font=get_font("sans_bold", 26), fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255))
            if cap:
                draw.text((bx + 26, by + 40), cap[:70], font=get_font("sans_bold", 34), fill=(250, 252, 255, 248))

    # Non-intrusive Subscribe + Like growth nudge at mid-video (~55%) and final takeaway beat
    mid_beat = total_beats // 2
    if total_beats >= 4 and beat_idx in (mid_beat, total_beats - 1) and otype != "chapter_title":
        pill_w, pill_h = 460, 56
        px0, py0 = W_16X9 - pill_w - 54, 38
        draw.rounded_rectangle([px0, py0, px0 + pill_w, py0 + pill_h], radius=28, fill=(14, 16, 24, 228))
        draw.rounded_rectangle([px0, py0, px0 + pill_w, py0 + pill_h], radius=28, outline=(RED_ALERT_RGB[0], RED_ALERT_RGB[1], RED_ALERT_RGB[2], 240), width=2)
        pulse_r = int(220 + 35 * math.sin(t * 7.0))
        draw.rounded_rectangle([px0 + 12, py0 + 10, px0 + 58, py0 + 46], radius=10, fill=(pulse_r, 32, 32, 255))
        draw.polygon([(px0 + 30, py0 + 19), (px0 + 30, py0 + 37), (px0 + 45, py0 + 28)], fill=(255, 255, 255, 255))
        draw.text(
            (px0 + 72, py0 + 15),
            "LIKE & SUBSCRIBE · DAILY STORIES",
            font=get_font("sans_bold", 20),
            fill=(255, 255, 255, 248),
        )

    return canvas.convert("RGB")


def _render_animated_beat_clip(
    media_info: dict[str, Any],
    beat: dict[str, Any],
    chapter_label: str,
    beat_idx: int,
    total_beats: int,
    duration_sec: float,
    out_mp4: Path,
) -> Path:
    """Render one animated 1920x1080 beat clip (real video OR dynamic multi-cut camera + live motion graphics)."""
    dur = max(1.2, float(duration_sec))
    n_frames = max(12, int(math.ceil(dur * ANIM_FPS)))
    mpath = Path(media_info["path"])

    video_frames: list[Image.Image] = []
    photo_src: Image.Image | None = None
    if media_info.get("type") == "video":
        video_frames = extract_video_frames(mpath, ANIM_FPS, n_frames, target_w=W_16X9, target_h=H_16X9)
    if not video_frames:
        photo_src = _prepare_16x9_image(mpath)

    focal_xy = _find_saliency_center(video_frames[0] if video_frames else photo_src)  # type: ignore[arg-type]
    keywords = _extract_kinetic_keywords(beat)
    flow_steps = _extract_flow_steps(beat)

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W_16X9}x{H_16X9}",
        "-r",
        str(ANIM_FPS),
        "-i",
        "pipe:0",
        "-t",
        f"{dur:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-r",
        str(FPS_16X9),
        "-pix_fmt",
        "yuv420p",
        "-an",
        str(out_mp4),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for f_idx in range(n_frames):
            t = f_idx / ANIM_FPS
            if video_frames:
                bg_rgb = video_frames[min(f_idx, len(video_frames) - 1)]
                shot = 1 if (dur >= 6.5 and 0.36 <= (t / dur) < 0.72) else 0
            else:
                assert photo_src is not None
                bg_rgb, shot = _sample_dynamic_camera_16x9(photo_src, t, dur, beat_idx)

            frame = _draw_animated_beat_frame(
                bg_rgb=bg_rgb,
                beat=beat,
                chapter_label=chapter_label,
                beat_idx=beat_idx,
                total_beats=total_beats,
                t=t,
                dur=dur,
                shot=shot,
                keywords=keywords,
                flow_steps=flow_steps,
                focal_xy=focal_xy,
            )
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg animated beat {beat_idx} exited with code {ret}")
    return out_mp4


def _sec_to_ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def build_documentary_ass_subtitles(words: list[dict[str, Any]], out_ass: Path) -> Path:
    """Create crisp bottom-center documentary ASS subtitles (7-9 word phrases, clean dark box)."""
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: DocSub,Inter,44,&H00FFFFFF,&H000AF5F5,&H00101218,&H96080A10,1,0,0,0,100,100,0,0,3,14,0,2,140,140,56,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    chunks: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for w in words:
        cur.append(w)
        chars = sum(len(x["word"]) + 1 for x in cur)
        ends_sent = str(w["word"])[-1:] in ".!?"
        if len(cur) >= 8 or chars >= 54 or ends_sent:
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)

    events: list[str] = []
    for ch in chunks:
        st = float(ch[0]["start"])
        en = max(st + 0.35, float(ch[-1]["end"]) + 0.08)
        txt = " ".join(str(x["word"]) for x in ch).replace("{", "(").replace("}", ")")
        events.append(f"Dialogue: 0,{_sec_to_ass_time(st)},{_sec_to_ass_time(en)},DocSub,,0,0,0,,{txt}")

    out_ass.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out_ass


_URGENCY_STAMPS = {
    "geopolitics_world": "HIDDEN TRUTH",
    "weird_history": "100% REAL",
    "hidden_history": "UNTOLD STORY",
    "everyday_science": "MIND BLOWING",
    "psychology_mind": "PSYCHOLOGY",
    "tech_space": "SHOCKING",
    "human_body": "BODY SECRET",
    "mysteries_explained": "MYSTERY SOLVED",
}


def build_youtube_thumbnail_16x9(
    script: dict[str, Any],
    hero_image_path: Path,
    out_thumb_jpg: Path,
) -> Path:
    """Generate a viral high-CTR 1280x720 YouTube thumbnail (Dhruv Rathee / Johnny Harris / Fern style).

    Features:
      - High-contrast dramatic split lighting (deep cinematic shadow left + vibrant glowing spotlight right)
      - Zoomed circular Mystery Spotlight Loupe with glowing double crimson/yellow neon ring
      - Bold curved glossy RED YouTube arrow pointing directly at the mystery focal point
      - Tilted high-urgency crimson stamp badge top-left
      - Massive 3D extruded Montserrat Black 2–4 word mega-headline with glowing Electric Yellow power word
      - Keeps bottom-right corner clear of YouTube's duration timestamp badge!
    """
    im = Image.open(hero_image_path).convert("RGB")
    bg = _cover_crop(im, THUMB_W, THUMB_H)
    # Punchy viral YouTube thumbnail color grade (vivid saturation + crisp micro-contrast!)
    bg = ImageEnhance.Contrast(bg).enhance(1.28)
    bg = ImageEnhance.Color(bg).enhance(1.24)
    bg = ImageEnhance.Sharpness(bg).enhance(1.35)
    canvas = bg.convert("RGBA")

    # 1. Dramatic split lighting scrim: deep midnight-teal shadow behind left text + blazing amber/red rim glow right!
    yy, xx = np.mgrid[0:THUMB_H, 0:THUMB_W].astype(np.float32)
    left_dark = np.clip((790.0 - xx) / 790.0, 0.0, 1.0) ** 1.1 * 0.88
    outer_vig = np.clip(((xx / THUMB_W - 0.62) ** 2 + (yy / THUMB_H - 0.45) ** 2) * 1.1, 0.0, 0.55)
    scrim_a = np.clip(0.08 + left_dark + outer_vig * 0.45, 0.0, 0.92)
    scrim = np.zeros((THUMB_H, THUMB_W, 4), dtype=np.uint8)
    scrim[:, :, 0] = 7
    scrim[:, :, 1] = 11
    scrim[:, :, 2] = 22
    scrim[:, :, 3] = (scrim_a * 255).astype(np.uint8)
    canvas.alpha_composite(Image.fromarray(scrim, mode="RGBA"))

    # Warm spotlight glow behind right focal mystery circle (cx=975, cy=310)
    cx_spot, cy_spot, r_spot = 975, 315, 212
    dist_spot = np.sqrt(((xx - cx_spot) / 340.0) ** 2 + ((yy - cy_spot) / 340.0) ** 2)
    glow_strength = np.clip(1.0 - dist_spot, 0.0, 1.0) ** 2.0
    glow_layer = np.zeros((THUMB_H, THUMB_W, 4), dtype=np.uint8)
    glow_layer[:, :, 0] = 255
    glow_layer[:, :, 1] = 140
    glow_layer[:, :, 2] = 20
    glow_layer[:, :, 3] = (glow_strength * 155).astype(np.uint8)
    canvas.alpha_composite(Image.fromarray(glow_layer, mode="RGBA"))

    # 2. Saliency-guided Zoomed Circular Mystery Spotlight Loupe (locks onto real subject, never empty sky!)
    fx_s, fy_s = _find_saliency_center(im)
    zoom_crop_w = int(im.width * 0.48)
    zoom_crop_h = int(im.height * 0.48)
    zx0 = max(0, min(im.width - zoom_crop_w, int(fx_s * im.width - zoom_crop_w / 2)))
    zy0 = max(0, min(im.height - zoom_crop_h, int(fy_s * im.height - zoom_crop_h / 2)))
    loupe_img = im.crop((zx0, zy0, zx0 + zoom_crop_w, zy0 + zoom_crop_h))
    loupe_img = _cover_crop(loupe_img, r_spot * 2, r_spot * 2)
    loupe_img = ImageEnhance.Contrast(loupe_img).enhance(1.26)
    loupe_img = ImageEnhance.Color(loupe_img).enhance(1.24)
    loupe_img = ImageEnhance.Sharpness(loupe_img).enhance(1.50)

    mask = Image.new("L", (r_spot * 2, r_spot * 2), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, r_spot * 2, r_spot * 2], fill=255)
    loupe_rgba = loupe_img.convert("RGBA")
    loupe_rgba.putalpha(mask)

    # Outer glowing neon halo behind loupe
    halo = Image.new("RGBA", (THUMB_W, THUMB_H), (0, 0, 0, 0))
    hdraw = ImageDraw.Draw(halo)
    hdraw.ellipse(
        [cx_spot - r_spot - 16, cy_spot - r_spot - 16, cx_spot + r_spot + 16, cy_spot + r_spot + 16],
        fill=(RED_ALERT_RGB[0], RED_ALERT_RGB[1], RED_ALERT_RGB[2], 190),
    )
    halo = halo.filter(ImageFilter.GaussianBlur(radius=22))
    canvas.alpha_composite(halo)
    canvas.alpha_composite(loupe_rgba, (cx_spot - r_spot, cy_spot - r_spot))

    draw = ImageDraw.Draw(canvas)
    # Crisp double neon border (Electric Yellow inner + Crimson Red outer)
    draw.ellipse(
        [cx_spot - r_spot - 8, cy_spot - r_spot - 8, cx_spot + r_spot + 8, cy_spot + r_spot + 8],
        outline=(RED_ALERT_RGB[0], RED_ALERT_RGB[1], RED_ALERT_RGB[2], 255),
        width=11,
    )
    draw.ellipse(
        [cx_spot - r_spot + 2, cy_spot - r_spot + 2, cx_spot + r_spot - 2, cy_spot + r_spot - 2],
        outline=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255),
        width=5,
    )

    # 3. Tilted high-urgency crimson stamp top-left (-3.5 deg)
    cat = str(script.get("topic_category") or "geopolitics_world")
    stamp_txt = _URGENCY_STAMPS.get(cat, "EXPOSED")
    f_stamp = get_font("display", 28)
    s_bb = draw.textbbox((0, 0), stamp_txt, font=f_stamp)
    sw, sh = (s_bb[2] - s_bb[0]) + 46, 56
    stamp_img = Image.new("RGBA", (sw + 16, sh + 16), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stamp_img)
    sd.rounded_rectangle([8, 8, sw + 8, sh + 8], radius=12, fill=(RED_ALERT_RGB[0], RED_ALERT_RGB[1], RED_ALERT_RGB[2], 255), outline=(255, 255, 255, 240), width=3)
    sd.text((31, 18), stamp_txt, font=f_stamp, fill=(255, 255, 255, 255))
    stamp_rot = stamp_img.rotate(3.5, resample=Image.Resampling.BICUBIC, expand=True)
    canvas.alpha_composite(stamp_rot, (46, 36))

    # 4. Extract ultra-punchy 2–4 word viral hook (fewer, BIGGER words = way higher mobile CTR!)
    raw_hook = re.sub(r"[^A-Za-z0-9$%'’\- ]+", " ", str(script.get("thumbnail_hook") or script.get("youtube_title") or ""))
    words = [w.upper() for w in raw_hook.split() if w.strip()][:4]
    if not words:
        words = ["THE", "HIDDEN", "TRUTH"]
    hi_word = re.sub(r"[^A-Za-z0-9$%'’\-]+", "", str(script.get("thumbnail_highlight_word") or "")).upper()
    if not hi_word or hi_word not in words:
        non_stop = [w for w in words if w.lower() not in _STOPWORDS_KW and len(w) >= 3]
        hi_word = max(non_stop, key=len) if non_stop else max(words, key=len)

    # Auto-fit MASSIVE 3D stacked typography in left 680px
    max_w = 680
    chosen_font = get_font("display", 116)
    lines: list[str] = []
    for sz in (124, 114, 104, 94, 86, 76):
        f_try = get_font("display", sz)
        wrapped = _wrap_text(" ".join(words), f_try, max_width=max_w)
        too_wide = any((draw.textbbox((0, 0), ln, font=f_try)[2] - draw.textbbox((0, 0), ln, font=f_try)[0]) > max_w for ln in wrapped)
        if not too_wide and len(wrapped) <= 3:
            chosen_font = f_try
            lines = wrapped
            break
    if not lines:
        chosen_font = get_font("display", 76)
        lines = _wrap_text(" ".join(words), chosen_font, max_width=max_w)[:3]

    glow_text = Image.new("RGBA", (THUMB_W, THUMB_H), (0, 0, 0, 0))
    gtd = ImageDraw.Draw(glow_text)

    cur_y = 128
    space_w = draw.textbbox((0, 0), " ", font=chosen_font)[2]
    accent_done = False

    for ln in lines:
        toks = ln.split()
        bb_ln = draw.textbbox((0, 0), ln, font=chosen_font)
        lh = bb_ln[3] - bb_ln[1]
        cur_x = 52
        for tk in toks:
            tw = draw.textbbox((0, 0), tk, font=chosen_font)[2] - draw.textbbox((0, 0), tk, font=chosen_font)[0]
            is_hi = (not accent_done) and tk.upper() == hi_word
            if is_hi:
                accent_done = True
                gtd.text((cur_x, cur_y), tk, font=chosen_font, fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], 0, 210), stroke_width=14, stroke_fill=(255, 165, 0, 180))
            cur_x += tw + space_w
        cur_y += lh + 32

    canvas.alpha_composite(glow_text.filter(ImageFilter.GaussianBlur(radius=16)))
    draw = ImageDraw.Draw(canvas)

    cur_y = 128
    accent_done = False
    for ln in lines:
        toks = ln.split()
        bb_ln = draw.textbbox((0, 0), ln, font=chosen_font)
        lh = bb_ln[3] - bb_ln[1]
        cur_x = 52
        for tk in toks:
            tw = draw.textbbox((0, 0), tk, font=chosen_font)[2] - draw.textbbox((0, 0), tk, font=chosen_font)[0]
            is_hi = (not accent_done) and tk.upper() == hi_word
            if is_hi:
                accent_done = True
                fill_col = (ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255)
            else:
                fill_col = (255, 255, 255, 255)

            for depth in (12, 9, 6):
                draw.text(
                    (cur_x + depth, cur_y + depth + 2),
                    tk,
                    font=chosen_font,
                    fill=(0, 0, 0, 240),
                    stroke_width=10,
                    stroke_fill=(0, 0, 0, 240),
                )
            draw.text(
                (cur_x, cur_y),
                tk,
                font=chosen_font,
                fill=fill_col,
                stroke_width=9,
                stroke_fill=(8, 10, 16, 255),
            )
            cur_x += tw + space_w
        cur_y += lh + 32

    # 5. Bold glossy curved RED YouTube arrow sweeping cleanly below the headline -> Mystery Spotlight!
    arrow_y0 = min(610, max(540, cur_y + 22))
    _draw_animated_curved_arrow(
        draw,
        p0=(470, arrow_y0),
        p1=(665, min(650, arrow_y0 + 36)),
        p2=(cx_spot - r_spot - 22, cy_spot + 98),
        prog=1.0,
        color=RED_ALERT_RGB,
        width=16,
        head_size=46,
    )

    # Bottom-left sleek accent strip (bottom-right stays 100% clear of YouTube duration timestamp!)
    bar_y = 642
    draw.rounded_rectangle([52, bar_y, 240, bar_y + 10], radius=5, fill=(ELECTRIC_YELLOW_RGB[0], ELECTRIC_YELLOW_RGB[1], ELECTRIC_YELLOW_RGB[2], 255))
    draw.text((258, bar_y - 8), "FULL DOCUMENTARY", font=get_font("sans_bold", 24), fill=(235, 242, 255, 240))

    out_thumb_jpg.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_thumb_jpg, format="JPEG", quality=93, optimize=True)
    print(f"[longform-render] Exported Viral High-CTR 1280x720 thumbnail -> {out_thumb_jpg}")
    return out_thumb_jpg


def render_longform_video(
    beats: list[dict[str, Any]],
    beat_timings: list[dict[str, Any]],
    beat_media: dict[int, dict[str, Any]],
    words: list[dict[str, Any]],
    master_wav: Path,
    work_dir: Path,
    output_mp4: Path,
    max_workers: int = 3,
) -> Path:
    """Render full animated 1920x1080 @ 24fps documentary video using parallel workers + ASS subtitles."""
    clips_dir = work_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    total_beats = len(beats)

    jobs_to_render: list[tuple[int, dict[str, Any], dict[str, Any], str, float, Path]] = []
    for idx, (beat, timing) in enumerate(zip(beats, beat_timings)):
        m = beat_media[idx]
        clip_mp4 = clips_dir / f"beat_{idx:03d}.mp4"
        jobs_to_render.append(
            (idx, m, beat, str(beat.get("_chapter_label") or ""), float(timing["duration"]), clip_mp4)
        )

    print(f"[longform-render] Rendering {total_beats} ANIMATED documentary beats ({max_workers} parallel workers)...")
    clip_paths: dict[int, Path] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {
            pool.submit(_render_animated_beat_clip, m, beat, ch_lbl, idx, total_beats, dur, out): idx
            for idx, m, beat, ch_lbl, dur, out in jobs_to_render
        }
        done_cnt = 0
        for fut in as_completed(futs):
            idx = futs[fut]
            clip_paths[idx] = fut.result()
            done_cnt += 1
            if done_cnt % 8 == 0 or done_cnt == total_beats:
                print(f"[longform-render] Animated {done_cnt}/{total_beats} beats...")

    concat_file = clips_dir / "concat.txt"
    concat_lines = [f"file '{clip_paths[i].resolve()}'" for i in range(total_beats)]
    concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    ass_path = clips_dir / "subtitles.ass"
    build_documentary_ass_subtitles(words, ass_path)

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_file),
        "-i",
        str(master_wav),
        "-vf",
        f"ass='{ass_escaped}'",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "22",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        "-shortest",
        str(output_mp4),
    ]
    print(f"[longform-render] Concatenating & burning subtitles into {output_mp4.name}...")
    subprocess.run(cmd, check=True)
    size_mb = output_mp4.stat().st_size / (1024 * 1024)
    print(f"[longform-render] Final animated 16:9 documentary ready -> {output_mp4} ({size_mb:.2f} MB)")
    return output_mp4
