"""Stage 5c — Broadcast-Grade 1080×1920 @ 30fps Documentary Motion-Graphics Renderer.

Renders genuine human-editor-style Dhruv Rathee / Vox / Johnny Harris explainer Shorts:
  - Real B-roll stock video or real Wikimedia Commons photos with smooth Ken Burns pan/zoom
  - 6 interactive animated templates:
      1. broll_headline     (breaking documentary headline + animated yellow highlight)
      2. news_clipping      (tilted textured paper newspaper clipping + sweeping yellow highlighter)
      3. stat_counter       (animated counting number + growing comparison bar + source citation)
      4. comparison_split   (MYTH vs REALITY split card with animated reveal & stamps)
      5. timeline_map       (documentary dossier timeline with sequentially lighting pins)
      6. fact_callout       (bold reveal card with animated hand-drawn red marker circle)
  - Word-by-word karaoke captions strictly inside YouTube Shorts / Reels safe zones
  - Top sleek progress bar + animated chapter indicator pill
  - Streams raw RGB frames directly into FFmpeg (H.264 + AAC, fast, zero temp frame bloat)
"""

from __future__ import annotations

import math
import subprocess
import textwrap
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from scripts.media_fetcher import extract_video_frames

WIDTH, HEIGHT = 1080, 1920
FPS = 30


# ---------------------------------------------------------------------------
# Font discovery (Montserrat Black, Inter Bold/Medium, Roboto Slab / DejaVu Serif)
# ---------------------------------------------------------------------------
FONT_CANDIDATES = {
    "display": [
        "/usr/share/fonts/opentype/montserrat/Montserrat-Black.otf",
        "/usr/share/fonts/opentype/montserrat/Montserrat-ExtraBold.otf",
        "/usr/share/fonts/truetype/montserrat/Montserrat-ExtraBold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
    "sans_bold": [
        "/usr/share/fonts/opentype/inter/Inter-Bold.otf",
        "/usr/share/fonts/opentype/montserrat/Montserrat-Bold.otf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
    "sans_med": [
        "/usr/share/fonts/opentype/inter/Inter-Medium.otf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ],
    "serif_bold": [
        "/usr/share/fonts/truetype/roboto-slab/RobotoSlab-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
    ],
    "serif_reg": [
        "/usr/share/fonts/truetype/roboto-slab/RobotoSlab-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    ],
}

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def get_font(role: str, size: int) -> ImageFont.FreeTypeFont:
    key = (role, size)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    for p in FONT_CANDIDATES.get(role, []):
        if Path(p).exists():
            f = ImageFont.truetype(p, size)
            _FONT_CACHE[key] = f
            return f
    f = ImageFont.load_default()
    _FONT_CACHE[key] = f
    return f


# ---------------------------------------------------------------------------
# Easing & Color Helpers
# ---------------------------------------------------------------------------
def ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def ease_out_back(x: float) -> float:
    x = max(0.0, min(1.0, x))
    c1 = 1.45
    c3 = c1 + 1.0
    return 1.0 + c3 * ((x - 1.0) ** 3) + c1 * ((x - 1.0) ** 2)


def hex_to_rgb(hex_str: str, fallback: tuple[int, int, int] = (255, 214, 10)) -> tuple[int, int, int]:
    s = (hex_str or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return fallback


def _build_vignette_mask() -> Image.Image:
    """Precompute a cinematic editorial dark scrim so text & cards pop effortlessly."""
    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
    # Darken top header and bottom caption safe zone + subtle outer vignette
    nx = (xx / WIDTH - 0.5) * 2.0
    ny = (yy / HEIGHT - 0.5) * 2.0
    radial = np.clip((nx ** 2 * 0.55 + ny ** 2 * 0.65) * 0.55, 0.0, 0.72)
    top_grad = np.clip((380.0 - yy) / 380.0, 0.0, 1.0) * 0.58
    bot_grad = np.clip((yy - 1080.0) / 560.0, 0.0, 1.0) * 0.76
    alpha = np.clip(0.28 + radial * 0.55 + top_grad + bot_grad, 0.0, 0.88)
    rgba = np.zeros((HEIGHT, WIDTH, 4), dtype=np.uint8)
    rgba[:, :, 0] = 8
    rgba[:, :, 1] = 10
    rgba[:, :, 2] = 16
    rgba[:, :, 3] = (alpha * 255).astype(np.uint8)
    return Image.fromarray(rgba, mode="RGBA")


def _prepare_ken_burns_image(img_path: Path) -> Image.Image:
    """Load real photo, cover-crop to 1240x2200 for smooth 1080x1920 Ken Burns pan/zoom."""
    im = Image.open(img_path).convert("RGB")
    target_w, target_h = 1240, 2200
    scale = max(target_w / im.width, target_h / im.height)
    nw, nh = int(im.width * scale), int(im.height * scale)
    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    left = (nw - target_w) // 2
    top = (nh - target_h) // 2
    im = im.crop((left, top, left + target_w, top + target_h))
    # Documentary film color-grade: slight contrast punch & controlled saturation
    im = ImageEnhance.Contrast(im).enhance(1.08)
    im = ImageEnhance.Color(im).enhance(0.92)
    return im


def _sample_ken_burns(src: Image.Image, progress: float, scene_id: int) -> Image.Image:
    """Smooth continuous sub-pixel zoom & subtle pan across the scene."""
    zoom = 1.0 + 0.11 * progress if scene_id % 2 == 1 else 1.11 - 0.10 * progress
    crop_w = int(WIDTH / zoom * (src.width / WIDTH))
    crop_h = int(HEIGHT / zoom * (src.height / HEIGHT))
    crop_w = min(crop_w, src.width)
    crop_h = min(crop_h, src.height)

    max_dx = max(0, src.width - crop_w)
    max_dy = max(0, src.height - crop_h)
    pan_dir = 1 if scene_id % 2 == 1 else -1
    frac_x = 0.5 + pan_dir * (progress - 0.5) * 0.75
    frac_y = 0.5 + (0.5 - progress) * 0.45
    x0 = int(max_dx * max(0.0, min(1.0, frac_x)))
    y0 = int(max_dy * max(0.0, min(1.0, frac_y)))
    cropped = src.crop((x0, y0, x0 + crop_w, y0 + crop_h))
    return cropped.resize((WIDTH, HEIGHT), Image.Resampling.BILINEAR)


def _draw_shadow_card(
    canvas: Image.Image,
    card: Image.Image,
    x: int,
    y: int,
    angle: float = 0.0,
    shadow_offset: tuple[int, int] = (0, 22),
) -> None:
    if abs(angle) > 0.05:
        card = card.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    # 4x downsampled Gaussian blur drop shadow: identical velvety look, ~16x faster!
    pad = 40
    sw, sh = card.width + pad * 2, card.height + pad * 2
    alpha = card.split()[-1]
    small_w, small_h = max(8, sw // 4), max(8, sh // 4)
    small_alpha = alpha.resize((max(4, card.width // 4), max(4, card.height // 4)), Image.Resampling.BILINEAR)
    shadow_small = Image.new("RGBA", (small_w, small_h), (0, 0, 0, 0))
    s_fill = Image.new("RGBA", small_alpha.size, (0, 0, 0, 145))
    shadow_small.paste(s_fill, (pad // 4, pad // 4), small_alpha)
    shadow_small = shadow_small.filter(ImageFilter.GaussianBlur(radius=4.5))
    shadow = shadow_small.resize((sw, sh), Image.Resampling.BILINEAR)
    canvas.alpha_composite(shadow, (x - pad + shadow_offset[0], y - pad + shadow_offset[1]))
    canvas.alpha_composite(card, (x, y))


def _wrap_text(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur: list[str] = []
    dummy = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    for w in words:
        test = " ".join(cur + [w])
        bbox = dummy.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] <= max_width or not cur:
            cur.append(w)
        else:
            lines.append(" ".join(cur))
            cur = [w]
    if cur:
        lines.append(" ".join(cur))
    return lines


# ---------------------------------------------------------------------------
# 6 Interactive Editorial Scene Templates
# ---------------------------------------------------------------------------
def _draw_broll_headline(
    canvas: Image.Image,
    td: dict[str, Any],
    accent: tuple[int, int, int],
    local_t: float,
) -> None:
    enter = ease_out_cubic(local_t / 0.42)
    hi_prog = ease_out_cubic((local_t - 0.35) / 0.55)
    badge = str(td.get("badge") or "EXPLAINED").upper()
    headline = str(td.get("headline") or "THE REAL TRUTH").upper()
    hi_word = str(td.get("highlight_word") or "").upper()

    draw = ImageDraw.Draw(canvas)
    y_shift = int((1.0 - enter) * 48)
    alpha_scale = int(255 * enter)

    # Top editorial category badge
    f_badge = get_font("sans_bold", 28)
    bw = draw.textbbox((0, 0), badge, font=f_badge)[2] + 44
    bx, by = 76, 360 + y_shift
    draw.rounded_rectangle(
        [bx, by, bx + bw, by + 56],
        radius=12,
        fill=(accent[0], accent[1], accent[2], alpha_scale),
    )
    draw.text((bx + 22, by + 11), badge, font=f_badge, fill=(14, 16, 22, alpha_scale))

    # Big punchy documentary headline with animated yellow highlighter sweep behind key word
    f_head = get_font("display", 78)
    lines = _wrap_text(headline, f_head, max_width=860)[:4]
    cy = by + 84
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=f_head)
        lw, lh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        if hi_word and hi_word in line and hi_prog > 0.01:
            idx = line.find(hi_word)
            prefix = line[:idx]
            pre_w = draw.textbbox((0, 0), prefix, font=f_head)[2] if prefix else 0
            word_w = draw.textbbox((0, 0), hi_word, font=f_head)[2]
            sweep_w = int((word_w + 22) * hi_prog)
            draw.rounded_rectangle(
                [72 + pre_w - 8, cy + 4, 72 + pre_w - 8 + sweep_w, cy + lh + 22],
                radius=10,
                fill=(accent[0], accent[1], accent[2], int(235 * enter)),
            )
        # Drop shadow + crisp white text
        draw.text((76 + 3, cy + 5), line, font=f_head, fill=(0, 0, 0, int(190 * enter)))
        draw.text((76, cy), line, font=f_head, fill=(255, 255, 255, alpha_scale))
        if hi_word and hi_word in line and hi_prog > 0.45:
            idx = line.find(hi_word)
            prefix = line[:idx]
            pre_w = draw.textbbox((0, 0), prefix, font=f_head)[2] if prefix else 0
            draw.text((76 + pre_w, cy), hi_word, font=f_head, fill=(15, 18, 24, alpha_scale))
        cy += lh + 28

    # Subtle editorial accent rule line
    rule_w = int(260 * ease_out_cubic((local_t - 0.25) / 0.5))
    if rule_w > 4:
        draw.rounded_rectangle(
            [76, cy + 16, 76 + rule_w, cy + 25],
            radius=4,
            fill=(accent[0], accent[1], accent[2], alpha_scale),
        )


def _draw_news_clipping(
    canvas: Image.Image,
    td: dict[str, Any],
    accent: tuple[int, int, int],
    local_t: float,
) -> None:
    """Authentic textured paper newspaper/report clipping with animated yellow highlighter sweep."""
    enter = ease_out_back(local_t / 0.45)
    hi_prog = ease_out_cubic((local_t - 0.55) / 0.85)

    card_w, card_h = 870, 610
    card = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)

    # Warm archival newsprint paper base
    d.rounded_rectangle([0, 0, card_w, card_h], radius=16, fill=(247, 243, 232, 252))
    # Subtle paper edge border
    d.rounded_rectangle([0, 0, card_w - 1, card_h - 1], radius=16, outline=(214, 206, 190, 255), width=3)

    # Top translucent masking tape strip (editorial documentary look!)
    d.rounded_rectangle([card_w // 2 - 95, -4, card_w // 2 + 95, 36], radius=6, fill=(235, 226, 196, 215))

    # Source masthead & horizontal rules
    source = str(td.get("source") or "ARCHIVE REPORT").upper()
    f_src = get_font("sans_bold", 24)
    d.text((48, 48), source, font=f_src, fill=(140, 32, 32, 255))
    d.line([(48, 86), (card_w - 48, 86)], fill=(30, 30, 34, 220), width=4)
    d.line([(48, 94), (card_w - 48, 94)], fill=(30, 30, 34, 140), width=1)

    # Newspaper Serif Headline
    headline = str(td.get("headline") or "Documented Finding")
    f_hl = get_font("serif_bold", 46)
    hl_lines = _wrap_text(headline, f_hl, max_width=card_w - 96)[:2]
    y = 114
    for ln in hl_lines:
        d.text((48, y), ln, font=f_hl, fill=(20, 22, 28, 255))
        y += 58

    d.line([(48, y + 10), (card_w - 48, y + 10)], fill=(185, 178, 162, 255), width=2)
    y += 32

    # Body quote with animated yellow highlighter sweeping across highlighted phrase
    quote = str(td.get("quote") or "")
    hi_phrase = str(td.get("highlight_phrase") or "").lower().strip()
    f_body = get_font("serif_reg", 34)
    q_lines = _wrap_text(f'"{quote}"', f_body, max_width=card_w - 96)[:5]
    for ln in q_lines:
        ln_low = ln.lower()
        # Highlight line if it overlaps highlight_phrase
        should_hi = bool(hi_phrase) and any(
            tok in ln_low for tok in hi_phrase.split() if len(tok) > 3
        )
        bbox = d.textbbox((0, 0), ln, font=f_body)
        lw, lh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        if should_hi and hi_prog > 0.01:
            sw = int((lw + 16) * hi_prog)
            d.rounded_rectangle(
                [42, y - 2, 42 + sw, y + lh + 12],
                radius=6,
                fill=(255, 228, 56, 210),
            )
        d.text((48, y), ln, font=f_body, fill=(32, 34, 40, 255))
        y += lh + 22

    # Subtle footer stamp
    d.text((48, card_h - 52), "VERIFIED SOURCE · ARCHIVE CLIPPING", font=get_font("sans_bold", 20), fill=(115, 110, 100, 255))

    y_pos = int(380 + (1.0 - enter) * 90)
    _draw_shadow_card(canvas, card, 96, y_pos, angle=-1.8)


def _draw_stat_counter(
    canvas: Image.Image,
    td: dict[str, Any],
    accent: tuple[int, int, int],
    local_t: float,
) -> None:
    """High-impact animated number counter + horizontal evidence bar."""
    enter = ease_out_cubic(local_t / 0.38)
    count_prog = ease_out_cubic((local_t - 0.15) / 1.15)

    target_val = td.get("stat_value", 75)
    try:
        num_val = float(target_val)
        cur_num = num_val * count_prog
        val_text = f"{int(round(cur_num)):,}" if float(num_val).is_integer() else f"{cur_num:.1f}"
    except Exception:
        val_text = str(target_val)

    prefix = str(td.get("stat_prefix") or "")
    suffix = str(td.get("stat_suffix") or "")
    label = str(td.get("stat_label") or "KEY METRIC").upper()
    sub_note = str(td.get("sub_note") or "")
    bar_pct = max(5, min(100, int(td.get("bar_pct") or 75)))

    card_w, card_h = 880, 560
    card = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)

    # Glassmorphic dark editorial panel
    d.rounded_rectangle([0, 0, card_w, card_h], radius=28, fill=(14, 18, 28, 228))
    d.rounded_rectangle([0, 0, card_w - 1, card_h - 1], radius=28, outline=(accent[0], accent[1], accent[2], 190), width=3)

    # Top accent stripe
    d.rounded_rectangle([42, 36, 160, 46], radius=5, fill=(accent[0], accent[1], accent[2], 255))
    d.text((42, 62), "DATA POINT", font=get_font("sans_bold", 24), fill=(175, 188, 210, 255))

    # Huge animated counter
    big_str = f"{prefix}{val_text}{suffix}"
    f_big = get_font("display", 148)
    d.text((42, 108), big_str, font=f_big, fill=(accent[0], accent[1], accent[2], 255))

    # Label
    f_lbl = get_font("sans_bold", 34)
    lbl_lines = _wrap_text(label, f_lbl, max_width=card_w - 84)[:2]
    ly = 290
    for ln in lbl_lines:
        d.text((42, ly), ln, font=f_lbl, fill=(248, 250, 252, 255))
        ly += 44

    # Animated horizontal data bar
    bar_y = 408
    bar_max_w = card_w - 84
    d.rounded_rectangle([42, bar_y, 42 + bar_max_w, bar_y + 38], radius=19, fill=(38, 46, 66, 255))
    fill_w = max(24, int(bar_max_w * (bar_pct / 100.0) * count_prog))
    d.rounded_rectangle([42, bar_y, 42 + fill_w, bar_y + 38], radius=19, fill=(accent[0], accent[1], accent[2], 255))

    if sub_note:
        d.text((42, 474), sub_note, font=get_font("sans_med", 24), fill=(160, 174, 198, 255))

    y_pos = int(390 + (1.0 - enter) * 70)
    _draw_shadow_card(canvas, card, 96, y_pos, angle=0.0)


def _draw_comparison_split(
    canvas: Image.Image,
    td: dict[str, Any],
    accent: tuple[int, int, int],
    local_t: float,
) -> None:
    """Interactive MYTH vs REALITY stacked comparison cards."""
    enter_top = ease_out_cubic(local_t / 0.35)
    enter_bot = ease_out_cubic((local_t - 0.50) / 0.42)

    top_label = str(td.get("top_label") or "MYTH").upper()
    top_text = str(td.get("top_text") or "")
    bot_label = str(td.get("bottom_label") or "REALITY").upper()
    bot_text = str(td.get("bottom_text") or "")

    card_w, card_h = 880, 275

    # Top card (Myth — muted crimson border)
    c1 = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    d1 = ImageDraw.Draw(c1)
    f_badge = get_font("sans_bold", 26)
    d1.rounded_rectangle([0, 0, card_w, card_h], radius=24, fill=(34, 18, 24, 232))
    d1.rounded_rectangle([0, 0, card_w - 1, card_h - 1], radius=24, outline=(239, 68, 68, 220), width=3)
    top_bw = d1.textbbox((0, 0), top_label, font=f_badge)[2] + 92
    d1.rounded_rectangle([36, 30, 36 + top_bw, 82], radius=12, fill=(239, 68, 68, 245))
    # Crisp vector X icon
    d1.line([(56, 47), (74, 65)], fill=(255, 255, 255, 255), width=5)
    d1.line([(74, 47), (56, 65)], fill=(255, 255, 255, 255), width=5)
    d1.text((90, 41), top_label, font=f_badge, fill=(255, 255, 255, 255))
    f_txt = get_font("display", 42)
    ty = 112
    for ln in _wrap_text(top_text, f_txt, max_width=card_w - 72)[:2]:
        d1.text((36, ty), ln, font=f_txt, fill=(242, 235, 238, 255))
        ty += 56
    _draw_shadow_card(canvas, c1, int(96 - (1.0 - enter_top) * 90), 360)

    # Bottom card (Reality — emerald highlight)
    if enter_bot > 0.01:
        c2 = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
        d2 = ImageDraw.Draw(c2)
        d2.rounded_rectangle([0, 0, card_w, card_h], radius=24, fill=(14, 34, 28, 238))
        d2.rounded_rectangle([0, 0, card_w - 1, card_h - 1], radius=24, outline=(34, 197, 94, 235), width=4)
        bot_bw = d2.textbbox((0, 0), bot_label, font=f_badge)[2] + 92
        d2.rounded_rectangle([36, 30, 36 + bot_bw, 82], radius=12, fill=(34, 197, 94, 245))
        # Crisp vector checkmark icon
        d2.line([(54, 57), (63, 66), (78, 46)], fill=(10, 22, 16, 255), width=5)
        d2.text((90, 41), bot_label, font=f_badge, fill=(10, 22, 16, 255))
        by = 112
        for ln in _wrap_text(bot_text, f_txt, max_width=card_w - 72)[:2]:
            d2.text((36, by), ln, font=f_txt, fill=(255, 255, 255, 255))
            by += 56
        _draw_shadow_card(canvas, c2, int(96 + (1.0 - enter_bot) * 90), 675)


def _draw_timeline_map(
    canvas: Image.Image,
    td: dict[str, Any],
    accent: tuple[int, int, int],
    local_t: float,
) -> None:
    """Documentary dossier timeline card with sequentially illuminating pins."""
    enter = ease_out_cubic(local_t / 0.36)
    loc_tag = str(td.get("location_tag") or "TIMELINE · ARCHIVE").upper()
    milestones = td.get("milestones") or [
        {"year": "STEP 1", "text": "The hidden origin"},
        {"year": "STEP 2", "text": "The turning point"},
        {"year": "TODAY", "text": "How it affects you now"},
    ]

    card_w, card_h = 880, 620
    card = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle([0, 0, card_w, card_h], radius=26, fill=(14, 19, 29, 232))
    d.rounded_rectangle([0, 0, card_w - 1, card_h - 1], radius=26, outline=(255, 255, 255, 55), width=2)

    # Location/dossier header pill
    d.rounded_rectangle([40, 36, 520, 88], radius=12, fill=(accent[0], accent[1], accent[2], 45))
    d.ellipse([60, 52, 80, 72], fill=(accent[0], accent[1], accent[2], 255))
    d.text((98, 47), loc_tag, font=get_font("sans_bold", 25), fill=(accent[0], accent[1], accent[2], 255))

    # Vertical timeline rail
    rail_x = 84
    d.line([(rail_x, 148), (rail_x, 530)], fill=(255, 255, 255, 65), width=4)

    f_yr = get_font("display", 34)
    f_tx = get_font("sans_bold", 30)
    for idx, ms in enumerate(milestones[:3]):
        my = 148 + idx * 155
        step_p = ease_out_cubic((local_t - (0.25 + idx * 0.55)) / 0.42)
        if step_p <= 0.01:
            continue
        # Animated milestone pin
        r = int(16 * step_p)
        d.ellipse([rail_x - r - 6, my - r - 6, rail_x + r + 6, my + r + 6], fill=(accent[0], accent[1], accent[2], 70))
        d.ellipse([rail_x - r, my - r, rail_x + r, my + r], fill=(accent[0], accent[1], accent[2], 255))

        yr = str(ms.get("year") or "")
        tx = str(ms.get("text") or "")
        x_off = int((1.0 - step_p) * 35)
        a_val = int(255 * step_p)
        d.text((132 + x_off, my - 22), yr, font=f_yr, fill=(accent[0], accent[1], accent[2], a_val))
        ly = my + 24
        for ln in _wrap_text(tx, f_tx, max_width=card_w - 175)[:2]:
            d.text((132 + x_off, ly), ln, font=f_tx, fill=(244, 247, 252, a_val))
            ly += 38

    _draw_shadow_card(canvas, card, 96, int(350 + (1.0 - enter) * 70))


def _draw_fact_callout(
    canvas: Image.Image,
    td: dict[str, Any],
    accent: tuple[int, int, int],
    local_t: float,
) -> None:
    """Documentary reveal card with animated hand-drawn red marker circle around key word."""
    enter = ease_out_back(local_t / 0.42)
    circle_prog = ease_out_cubic((local_t - 0.55) / 0.65)

    tag = str(td.get("tag") or "THE TAKEAWAY").upper()
    statement = str(td.get("statement") or "Think about that next time.")
    circled = str(td.get("circled_word") or "").strip()

    card_w, card_h = 880, 480
    card = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle([0, 0, card_w, card_h], radius=28, fill=(16, 20, 30, 236))
    d.rounded_rectangle([0, 0, card_w - 1, card_h - 1], radius=28, outline=(accent[0], accent[1], accent[2], 220), width=4)

    # Tag pill
    f_tag = get_font("sans_bold", 26)
    tw = d.textbbox((0, 0), tag, font=f_tag)[2] + 44
    d.rounded_rectangle([46, 40, 46 + tw, 92], radius=14, fill=(accent[0], accent[1], accent[2], 255))
    d.text((68, 51), tag, font=f_tag, fill=(14, 18, 24, 255))

    f_st = get_font("display", 54)
    lines = _wrap_text(statement, f_st, max_width=card_w - 92)[:4]
    y = 135
    for ln in lines:
        d.text((46, y), ln, font=f_st, fill=(255, 255, 255, 255))
        if circled and circled.lower() in ln.lower() and circle_prog > 0.02:
            idx = ln.lower().find(circled.lower())
            matched = ln[idx : idx + len(circled)]
            pre_w = d.textbbox((0, 0), ln[:idx], font=f_st)[2] if idx > 0 else 0
            wb = d.textbbox((0, 0), matched, font=f_st)
            ww, wh = wb[2] - wb[0], wb[3] - wb[1]
            cx0, cy0 = 46 + pre_w - 16, y - 8
            cx1, cy1 = 46 + pre_w + ww + 18, y + wh + 22
            end_deg = int(355 * circle_prog)
            d.arc([cx0, cy0, cx1, cy1], start=200, end=200 + end_deg, fill=(244, 63, 94, 255), width=8)
        y += 74

    _draw_shadow_card(canvas, card, 96, int(410 + (1.0 - enter) * 75))


# ---------------------------------------------------------------------------
# Safe-Zone Word-by-Word Karaoke Captions & Global HUD (Progress Bar + Chapter Pill)
# ---------------------------------------------------------------------------
def _group_words_into_chunks(words: list[dict[str, Any]], max_words: int = 3) -> list[list[dict[str, Any]]]:
    chunks: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for w in words:
        cur.append(w)
        char_len = sum(len(x["word"]) for x in cur)
        ends_sentence = w["word"][-1:] in ".!?"
        if len(cur) >= max_words or char_len >= 18 or ends_sentence:
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def _draw_karaoke_captions(
    canvas: Image.Image,
    chunks: list[list[dict[str, Any]]],
    t: float,
    accent: tuple[int, int, int],
) -> None:
    """Draw word-by-word highlighted captions strictly inside Shorts/Reels safe zone (Y=1260..1440)."""
    active_chunk = None
    for ch in chunks:
        if ch[0]["start"] - 0.05 <= t <= ch[-1]["end"] + 0.16:
            active_chunk = ch
            break
    if not active_chunk:
        return

    draw = ImageDraw.Draw(canvas)
    f_cap = get_font("display", 58)
    space_w = 18
    word_boxes = []
    total_w = 0
    for idx, w in enumerate(active_chunk):
        txt = w["word"].upper()
        bb = draw.textbbox((0, 0), txt, font=f_cap)
        ww, wh = bb[2] - bb[0], bb[3] - bb[1]
        word_boxes.append((w, txt, ww, wh))
        total_w += ww + (space_w if idx < len(active_chunk) - 1 else 0)

    # Center horizontally inside safe zone (x in [70..960], centered around 515 so right YT icons never overlap)
    center_x = 515
    cur_x = max(72, center_x - total_w // 2)
    base_y = 1320

    # Subtle dark backing pill behind whole phrase for 100% phone readability
    draw.rounded_rectangle(
        [cur_x - 28, base_y - 22, cur_x + total_w + 28, base_y + 84],
        radius=20,
        fill=(8, 10, 16, 175),
    )

    # Strictly highlight ONE active word at a time for crisp karaoke readability
    active_idx = -1
    for i, (w, _, _, _) in enumerate(word_boxes):
        if w["start"] <= t < w["end"]:
            active_idx = i
            break
    if active_idx == -1:
        # Fallback to closest started word inside the active chunk
        for i, (w, _, _, _) in enumerate(word_boxes):
            if t >= w["start"] - 0.04:
                active_idx = i

    for i, (w, txt, ww, wh) in enumerate(word_boxes):
        is_active = i == active_idx
        if is_active:
            # Vibrant highlight pill behind the spoken word
            draw.rounded_rectangle(
                [cur_x - 14, base_y - 12, cur_x + ww + 14, base_y + wh + 22],
                radius=14,
                fill=(accent[0], accent[1], accent[2], 255),
            )
            draw.text((cur_x, base_y), txt, font=f_cap, fill=(14, 16, 22, 255))
        else:
            # Crisp white with strong dark outline shadow
            draw.text((cur_x + 3, base_y + 4), txt, font=f_cap, fill=(0, 0, 0, 235))
            draw.text((cur_x, base_y), txt, font=f_cap, fill=(255, 255, 255, 245))
        cur_x += ww + space_w


def _draw_global_hud(
    canvas: Image.Image,
    t: float,
    total_duration: float,
    chapter_label: str,
    accent: tuple[int, int, int],
) -> None:
    draw = ImageDraw.Draw(canvas)
    # Sleek top retention progress bar (safe below notch/status bar at y=74)
    bar_x0, bar_x1, bar_y = 64, WIDTH - 64, 76
    draw.rounded_rectangle([bar_x0, bar_y, bar_x1, bar_y + 10], radius=5, fill=(255, 255, 255, 55))
    prog = max(0.0, min(1.0, t / max(total_duration, 0.1)))
    fill_x = bar_x0 + int((bar_x1 - bar_x0) * prog)
    if fill_x > bar_x0 + 6:
        draw.rounded_rectangle([bar_x0, bar_y, fill_x, bar_y + 10], radius=5, fill=(accent[0], accent[1], accent[2], 255))

    # Top-left editorial chapter badge
    lbl = (chapter_label or "EXPLAINED").upper()
    f_ch = get_font("sans_bold", 24)
    tw = draw.textbbox((0, 0), lbl, font=f_ch)[2]
    px, py = 64, 114
    draw.rounded_rectangle([px, py, px + tw + 68, py + 48], radius=24, fill=(12, 16, 24, 195))
    draw.rounded_rectangle([px, py, px + tw + 68, py + 48], radius=24, outline=(255, 255, 255, 55), width=2)
    pulse = int(175 + 80 * math.sin(t * 6.0))
    draw.ellipse([px + 18, py + 15, px + 34, py + 31], fill=(accent[0], accent[1], accent[2], pulse))
    draw.text((px + 46, py + 9), lbl, font=f_ch, fill=(244, 247, 252, 245))


def _draw_subscribe_cta_pill(
    canvas: Image.Image,
    t: float,
    total_duration: float,
) -> None:
    """Sleek animated Subscribe + Like nudge in the final 4.2s (strictly inside Shorts safe zone)."""
    remaining = total_duration - t
    if remaining > 4.2 or remaining < 0.0:
        return
    enter = ease_out_back((4.2 - remaining) / 0.38)
    draw = ImageDraw.Draw(canvas)

    pill_w, pill_h = 560, 66
    # Centered inside safe zone X=[76..904], above karaoke captions (Y=1320)
    cx = 490
    x0 = cx - pill_w // 2
    y0 = int(1176 + (1.0 - enter) * 42)
    alpha = int(238 * min(1.0, enter))

    draw.rounded_rectangle(
        [x0, y0, x0 + pill_w, y0 + pill_h],
        radius=33,
        fill=(14, 16, 24, alpha),
    )
    draw.rounded_rectangle(
        [x0, y0, x0 + pill_w, y0 + pill_h],
        radius=33,
        outline=(239, 68, 68, alpha),
        width=3,
    )
    # Crisp red YouTube-style play badge with subtle pulse
    pulse_r = int(225 + 30 * math.sin(t * 7.5))
    draw.rounded_rectangle(
        [x0 + 14, y0 + 13, x0 + 68, y0 + 53],
        radius=12,
        fill=(pulse_r, 38, 38, alpha),
    )
    # White play triangle inside badge
    draw.polygon([(x0 + 35, y0 + 23), (x0 + 35, y0 + 43), (x0 + 52, y0 + 33)], fill=(255, 255, 255, alpha))
    draw.text(
        (x0 + 84, y0 + 18),
        "LIKE & SUBSCRIBE FOR DAILY STORIES",
        font=get_font("sans_bold", 23),
        fill=(255, 255, 255, alpha),
    )


# ---------------------------------------------------------------------------
# Auto-Generated Topic Cover Frame (0.0-0.45s solid + 0.45-1.85s baked-in title overlay + cover.jpg)
# ---------------------------------------------------------------------------
COVER_DURATION_SEC = 0.45
COVER_OVERLAY_HOLD_SEC = 1.85     # Keeps baked-in topic title visible for first 1.5-2.0s as thumbnail fallback
COVER_OVERLAY_FADE_START = 1.55   # Smooth fade-out between 1.55s and 1.85s
COVER_GOLD_RGB = (245, 158, 11)   # Warm gold/amber (#F59E0B)
COVER_YELLOW_RGB = (255, 214, 10) # Bright yellow (#FFD60A)

_COVER_STOPWORDS = {
    "THE", "A", "AN", "IN", "ON", "OF", "TO", "FOR", "AND", "OR", "IS", "ARE",
    "DO", "DOES", "YOUR", "YOU", "THIS", "THAT", "IT", "SO", "WITH", "FROM",
}

_NICHE_BADGE_LABELS = {
    "everyday_science": "EVERYDAY SCIENCE",
    "psychology_mind": "PSYCHOLOGY",
    "weird_history": "WEIRD HISTORY",
    "hidden_history": "HIDDEN HISTORY",
    "tech_space": "TECH & SPACE",
    "geopolitics_world": "WORLD EXPLAINED",
    "human_body": "HUMAN BODY",
    "mysteries_explained": "MYSTERY SOLVED",
    "money_economics": "MONEY & MIND",
}


def _clean_ascii_hook_words(raw: str) -> list[str]:
    """Strip hashtags, emojis, and punctuation clutter while keeping clean uppercase words."""
    import re

    no_tags = re.sub(r"#\w+", "", raw or "")
    # Keep letters, digits, dollar/percent/apostrophe/hyphen
    cleaned = re.sub(r"[^A-Za-z0-9$%'’\- ]+", " ", no_tags)
    return [w.upper() for w in cleaned.split() if w.strip()]


def _extract_cover_hook(plan: dict[str, Any]) -> tuple[list[str], str]:
    """Return (3-5 bold hook words, single accent highlight word)."""
    explicit_hook = str(plan.get("cover_hook") or "").strip()
    words = _clean_ascii_hook_words(explicit_hook)
    if not (2 <= len(words) <= 6):
        title_words = _clean_ascii_hook_words(str(plan.get("youtube_title") or ""))
        if not title_words:
            # Fallback to scene 1 headline
            s1 = (plan.get("scenes") or [{}])[0]
            title_words = _clean_ascii_hook_words(
                str((s1.get("template_data") or {}).get("headline") or "THE HIDDEN TRUTH")
            )
        words = title_words[:5]

    if len(words) > 5:
        words = words[:5]
    if not words:
        words = ["THE", "HIDDEN", "TRUTH"]

    explicit_hi = "".join(_clean_ascii_hook_words(str(plan.get("cover_highlight_word") or ""))[:1])
    if explicit_hi and explicit_hi in words:
        hi_word = explicit_hi
    else:
        # Prefer a numeric/impactful word or longest non-stopword
        candidates = [w for w in words if w not in _COVER_STOPWORDS and len(w) >= 3]
        num_cands = [w for w in candidates if any(ch.isdigit() for ch in w)]
        if num_cands:
            hi_word = num_cands[0]
        elif candidates:
            hi_word = max(candidates, key=len)
        else:
            hi_word = words[-1]

    return words, hi_word


def _build_cover_vignette() -> Image.Image:
    """Subtle dark editorial gradient vignette keeping background vivid & text razor-sharp."""
    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
    nx = (xx / WIDTH - 0.5) * 2.0
    ny = (yy / HEIGHT - 0.5) * 2.0
    # Gentle center band scrim around y=780 so cover typography pops cleanly
    center_band = np.exp(-(((yy - 780.0) / 420.0) ** 2)) * 0.44
    radial = np.clip((nx ** 2 * 0.55 + ny ** 2 * 0.50) * 0.42, 0.0, 0.58)
    alpha = np.clip(0.18 + center_band + radial, 0.0, 0.78)
    rgba = np.zeros((HEIGHT, WIDTH, 4), dtype=np.uint8)
    rgba[:, :, 0] = 8
    rgba[:, :, 1] = 10
    rgba[:, :, 2] = 18
    rgba[:, :, 3] = (alpha * 255).astype(np.uint8)
    return Image.fromarray(rgba, mode="RGBA")


def _select_strongest_cover_bg(
    scene_media: dict[int, dict[str, Any]],
    prepared_bg: dict[int, dict[str, Any]],
) -> Image.Image:
    """Pick the strongest real-world topic visual (stock video > real Wikimedia photo > scene 1)."""
    source_priority = {
        "pexels_video": 4,
        "pixabay_video": 3,
        "wikipedia": 3,
        "pixabay_image": 2,
        "wikimedia_commons": 2,
        "editorial_studio": 1,
    }
    best_sid = None
    best_score = -1
    for sid in sorted(prepared_bg.keys()):
        src = str((scene_media.get(sid) or {}).get("source") or "editorial_studio")
        sc = source_priority.get(src, 1)
        if sc > best_score:
            best_score = sc
            best_sid = sid

    assert best_sid is not None
    entry = prepared_bg[best_sid]
    if entry["type"] == "video" and entry.get("frames"):
        frames = entry["frames"]
        base = frames[min(len(frames) // 4, len(frames) - 1)].copy()
    else:
        base = _sample_ken_burns(entry["image"], 0.15, best_sid)

    # Crisp thumbnail punch: slightly brighter & higher contrast so frame 0 pops in feeds
    base = ImageEnhance.Contrast(base).enhance(1.14)
    base = ImageEnhance.Color(base).enhance(1.08)
    base = ImageEnhance.Brightness(base).enhance(1.04)
    return base


def _build_cover_typography_overlay(plan: dict[str, Any]) -> Image.Image:
    """Render transparent RGBA Topic Cover Typography strictly inside Shorts & Reels safe zone.

    Safe zone boundaries enforced:
      - Top 15% avoided:    y >= 288  (uses y >= 340)
      - Bottom 30% avoided: y <= 1344 (uses y <= 1260)
      - Right 15% avoided:  x <= 918  (uses x in [76 .. 904], width = 828px)
    """
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    safe_left = 76
    safe_right = 904  # Strictly clears right 15% (x=918) for YT Shorts & IG Reels buttons!
    safe_width = safe_right - safe_left  # 828px
    safe_center_x = (safe_left + safe_right) // 2

    words, hi_word = _extract_cover_hook(plan)
    hook_text = " ".join(words)

    # Auto-fit large, thick sans-serif typography inside safe_width (2-3 balanced lines)
    chosen_font = get_font("display", 96)
    lines: list[str] = []
    for sz in (104, 96, 88, 80, 72):
        f_try = get_font("display", sz)
        wrapped = _wrap_text(hook_text, f_try, max_width=safe_width - 20)
        too_wide = any(
            (draw.textbbox((0, 0), ln, font=f_try)[2] - draw.textbbox((0, 0), ln, font=f_try)[0]) > safe_width
            for ln in wrapped
        )
        if not too_wide and len(wrapped) <= 4:
            chosen_font = f_try
            lines = wrapped
            break
    if not lines:
        chosen_font = get_font("display", 72)
        lines = _wrap_text(hook_text, chosen_font, max_width=safe_width)[:4]

    # Measure total vertical block (badge + headline + accent rule) to center inside [340..1260]
    line_heights: list[int] = []
    line_widths: list[int] = []
    for ln in lines:
        bb = draw.textbbox((0, 0), ln, font=chosen_font)
        line_widths.append(bb[2] - bb[0])
        line_heights.append(bb[3] - bb[1])

    line_gap = 40
    badge_h = 56
    badge_gap = 42
    rule_gap = 52
    rule_h = 10
    text_block_h = sum(line_heights) + line_gap * max(0, len(lines) - 1)
    total_block_h = badge_h + badge_gap + text_block_h + rule_gap + rule_h

    # Center vertically inside the Shorts/Reels safe zone (center around y=790)
    block_top = max(340, min(1240 - total_block_h, 790 - total_block_h // 2))

    # 1. Category pill badge above hook
    topic_cat = str(plan.get("topic_category") or "everyday_science")
    badge_txt = _NICHE_BADGE_LABELS.get(topic_cat, topic_cat.replace("_", " ").upper())
    f_badge = get_font("sans_bold", 28)
    b_bb = draw.textbbox((0, 0), badge_txt, font=f_badge)
    bw = (b_bb[2] - b_bb[0]) + 48
    bx0 = safe_center_x - bw // 2
    by0 = block_top
    draw.rounded_rectangle(
        [bx0, by0, bx0 + bw, by0 + badge_h],
        radius=14,
        fill=(COVER_GOLD_RGB[0], COVER_GOLD_RGB[1], COVER_GOLD_RGB[2], 245),
    )
    draw.text((bx0 + 24, by0 + 11), badge_txt, font=f_badge, fill=(14, 16, 22, 255))

    # 2. Large thick headline with heavy drop shadow + outline + 1 highlighted gold/amber accent word
    cur_y = by0 + badge_h + badge_gap
    space_w = draw.textbbox((0, 0), " ", font=chosen_font)[2]
    accent_applied = False

    for ln, lh in zip(lines, line_heights):
        toks = ln.split()
        tok_widths = [
            draw.textbbox((0, 0), tk, font=chosen_font)[2] - draw.textbbox((0, 0), tk, font=chosen_font)[0]
            for tk in toks
        ]
        total_lw = sum(tok_widths) + space_w * max(0, len(toks) - 1)
        cur_x = max(safe_left, safe_center_x - total_lw // 2)

        for tk, tw in zip(toks, tok_widths):
            is_accent = (not accent_applied) and (tk.upper() == hi_word.upper())
            if is_accent:
                accent_applied = True
                # Crisp amber/gold highlight pill behind the accent word for instant thumbnail pop
                draw.rounded_rectangle(
                    [cur_x - 16, cur_y + 4, cur_x + tw + 16, cur_y + lh + 26],
                    radius=16,
                    fill=(COVER_GOLD_RGB[0], COVER_GOLD_RGB[1], COVER_GOLD_RGB[2], 255),
                )
                draw.text((cur_x, cur_y), tk, font=chosen_font, fill=(14, 16, 22, 255))
            else:
                # Subtle deep drop shadow + crisp dark outline + bright white fill
                draw.text(
                    (cur_x + 5, cur_y + 8),
                    tk,
                    font=chosen_font,
                    fill=(0, 0, 0, 215),
                    stroke_width=8,
                    stroke_fill=(0, 0, 0, 215),
                )
                draw.text(
                    (cur_x, cur_y),
                    tk,
                    font=chosen_font,
                    fill=(255, 255, 255, 255),
                    stroke_width=6,
                    stroke_fill=(10, 12, 18, 255),
                )
            cur_x += tw + space_w
        cur_y += lh + line_gap

    # 3. Clean warm gold accent underline bar beneath hook
    bar_w = 240
    bar_y = cur_y - line_gap + rule_gap
    draw.rounded_rectangle(
        [safe_center_x - bar_w // 2, bar_y, safe_center_x + bar_w // 2, bar_y + rule_h],
        radius=5,
        fill=(COVER_YELLOW_RGB[0], COVER_YELLOW_RGB[1], COVER_YELLOW_RGB[2], 255),
    )

    return overlay


def _fade_rgba_overlay(overlay: Image.Image, opacity: float) -> Image.Image:
    """Scale alpha channel of an RGBA overlay cleanly for smooth fade-out transitions."""
    if opacity >= 0.995:
        return overlay
    out = overlay.copy()
    a = out.getchannel("A")
    a = a.point(lambda px: int(px * max(0.0, min(1.0, opacity))))
    out.putalpha(a)
    return out


def build_topic_cover_frame(
    plan: dict[str, Any],
    scene_media: dict[int, dict[str, Any]],
    prepared_bg: dict[int, dict[str, Any]],
    typography_overlay: Image.Image | None = None,
) -> Image.Image:
    """Build a sharp 1080x1920 Topic Cover Frame strictly inside Shorts & Reels center safe zone."""
    bg = _select_strongest_cover_bg(scene_media, prepared_bg)
    canvas = bg.convert("RGBA")
    canvas.alpha_composite(_build_cover_vignette())
    typo = typography_overlay if typography_overlay is not None else _build_cover_typography_overlay(plan)
    canvas.alpha_composite(typo)
    return canvas.convert("RGB")


# ---------------------------------------------------------------------------
# Main Video Render Streamer
# ---------------------------------------------------------------------------
def render_video(
    plan: dict[str, Any],
    audio_info: dict[str, Any],
    scene_media: dict[int, dict[str, Any]],
    output_mp4: Path,
    cover_jpg_path: Path | None = None,
) -> tuple[Path, Path]:
    """Render full 1080×1920 @ 30fps editorial video + export cover.jpg.

    Frame 0 through 0.45s is the immediately bright, zero-fade-from-black Topic Cover Frame,
    and the baked-in topic title overlay remains visible through 1.85s over live moving visuals
    as a rock-solid YouTube Shorts / Reels thumbnail fallback.
    Returns (output_mp4, cover_jpg).
    """
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    cover_jpg = cover_jpg_path or output_mp4.with_name(f"{output_mp4.stem}_cover.jpg")
    total_duration = float(audio_info["total_duration"])
    total_frames = int(math.ceil(total_duration * FPS))
    scene_timings = audio_info["scene_timings"]
    scenes_by_id = {int(s["scene_id"]): s for s in plan.get("scenes", [])}
    caption_chunks = _group_words_into_chunks(audio_info.get("words", []), max_words=3)
    vignette = _build_vignette_mask()

    # Preload media per scene (either video frame list or Ken Burns oversized photo)
    prepared_bg: dict[int, dict[str, Any]] = {}
    for st in scene_timings:
        sid = int(st["scene_id"])
        m = scene_media.get(sid, {})
        mpath = Path(m["path"])
        n_scene_frames = max(1, int(math.ceil(float(st["duration"]) * FPS)) + 4)
        if m.get("type") == "video":
            vframes = extract_video_frames(mpath, FPS, n_scene_frames)
            if vframes:
                prepared_bg[sid] = {"type": "video", "frames": vframes}
                continue
        prepared_bg[sid] = {"type": "image", "image": _prepare_ken_burns_image(mpath)}

    # Build & export exact Topic Cover Frame (frame 0 -> 0.45s) + persistent title overlay (0.45s -> 1.85s) + cover.jpg
    cover_typo_overlay = _build_cover_typography_overlay(plan)
    cover_img = build_topic_cover_frame(plan, scene_media, prepared_bg, typography_overlay=cover_typo_overlay)
    cover_img.save(cover_jpg, format="JPEG", quality=92, optimize=True)
    # Also save a standard `cover.jpg` copy in the same render folder for convenience
    canonical_cover = output_mp4.parent / "cover.jpg"
    if canonical_cover != cover_jpg:
        cover_img.save(canonical_cover, format="JPEG", quality=92, optimize=True)
    cover_bytes = cover_img.tobytes()
    print(f"[render] Exported Topic Cover Frame -> {cover_jpg}")

    ffmpeg_cmd = [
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
        f"{WIDTH}x{HEIGHT}",
        "-r",
        str(FPS),
        "-i",
        "pipe:0",
        "-i",
        str(audio_info["master_wav"]),
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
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

    print(f"[render] Rendering {total_frames} frames ({total_duration:.2f}s @ {FPS}fps, 1080x1920)...")
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    cover_frames = int(round(COVER_DURATION_SEC * FPS))  # 14 frames = 0.45s

    try:
        for frame_idx in range(total_frames):
            # First 0.45s (frames 0..13): Immediately bright Topic Cover Frame (ZERO fade-from-black!)
            if frame_idx < cover_frames:
                proc.stdin.write(cover_bytes)
                continue

            t = frame_idx / FPS
            # Find active scene
            active_st = scene_timings[0] if t < float(scene_timings[0]["start"]) else scene_timings[-1]
            for st in scene_timings:
                if st["start"] <= t <= st["end"]:
                    active_st = st
                    break
            sid = int(active_st["scene_id"])
            scene = scenes_by_id[sid]
            local_t = max(0.0, t - float(active_st["start"]))
            scene_dur = max(0.2, float(active_st["duration"]))
            progress = max(0.0, min(1.0, local_t / scene_dur))
            accent = hex_to_rgb(str(scene.get("accent_color") or "#FFD60A"))

            # 1. Background real video or Ken Burns photo
            bg_entry = prepared_bg[sid]
            if bg_entry["type"] == "video":
                vf = bg_entry["frames"]
                bg_img = vf[min(int(local_t * FPS), len(vf) - 1)].copy()
            else:
                bg_img = _sample_ken_burns(bg_entry["image"], progress, sid)

            canvas = bg_img.convert("RGBA")

            # 2. Editorial dark scrim / vignette
            canvas.alpha_composite(vignette)

            # 3. Baked-in Topic Cover Title Overlay (0.45s -> 1.85s) OR Interactive Scene Template
            # Keeping the topic title cleanly visible for the first 1.85s guarantees an attractive
            # Shorts cover even if YouTube auto-samples a frame between 0.5s and 1.8s.
            if t < COVER_OVERLAY_HOLD_SEC:
                if t <= COVER_OVERLAY_FADE_START:
                    canvas.alpha_composite(cover_typo_overlay)
                else:
                    fade_alpha = max(
                        0.0,
                        1.0 - (t - COVER_OVERLAY_FADE_START) / (COVER_OVERLAY_HOLD_SEC - COVER_OVERLAY_FADE_START),
                    )
                    canvas.alpha_composite(_fade_rgba_overlay(cover_typo_overlay, fade_alpha))
            else:
                tmpl_local_t = max(0.0, t - COVER_OVERLAY_HOLD_SEC) if sid == 1 else local_t
                tmpl = str(scene.get("template") or "broll_headline")
                td = scene.get("template_data") or {}
                if tmpl == "news_clipping":
                    _draw_news_clipping(canvas, td, accent, tmpl_local_t)
                elif tmpl == "stat_counter":
                    _draw_stat_counter(canvas, td, accent, tmpl_local_t)
                elif tmpl == "comparison_split":
                    _draw_comparison_split(canvas, td, accent, tmpl_local_t)
                elif tmpl == "timeline_map":
                    _draw_timeline_map(canvas, td, accent, tmpl_local_t)
                elif tmpl == "fact_callout":
                    _draw_fact_callout(canvas, td, accent, tmpl_local_t)
                else:
                    _draw_broll_headline(canvas, td, accent, tmpl_local_t)

            # 4. Safe-zone Word-by-Word Karaoke Captions
            _draw_karaoke_captions(canvas, caption_chunks, t, accent)

            # 5. Global Top Progress Bar, Chapter Pill & Final Subscribe/Like Micro-Prompt
            _draw_global_hud(
                canvas,
                t,
                total_duration,
                str(scene.get("chapter_label") or "EXPLAINED"),
                accent,
            )
            _draw_subscribe_cta_pill(canvas, t, total_duration)

            # Crisp cut between scenes (no dark fade at 0.0s!)
            rgb = canvas.convert("RGB")
            if local_t < 0.12 and sid > 1:
                bright = 0.72 + 0.28 * (local_t / 0.12)
                rgb = ImageEnhance.Brightness(rgb).enhance(bright)

            proc.stdin.write(rgb.tobytes())
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg exited with status {ret}")

    size_mb = output_mp4.stat().st_size / (1024 * 1024)
    print(f"[render] Render complete -> {output_mp4} ({size_mb:.2f} MB) + cover -> {cover_jpg}")
    return output_mp4, cover_jpg
