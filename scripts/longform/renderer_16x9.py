"""Fast 16:9 (1920x1080 @ 24fps) Documentary Renderer & High-CTR 1280x720 YouTube Thumbnail Engine.

Architecture optimized for 14–17 minute documentaries on free GitHub Actions runners:
  1. Renders each visual beat's 16:9 real Wikipedia/Wikimedia photo + crisp transparent RGBA
     documentary overlay card in Pillow (takes ~0.15s per beat!).
  2. Uses parallel native FFmpeg workers (ThreadPoolExecutor) to animate smooth Ken Burns
     motion on the photo + fade in the editorial overlay cleanly at 24fps.
  3. Concatenates all beats, burns clean documentary ASS subtitles synced to Edge-TTS
     timestamps, and muxes the mastered Voiceover + SFX + Ducked BGM track.
  4. Exports a high-CTR 1280x720 YouTube `thumbnail.jpg` (strictly keeping the bottom-right
     corner clear of YouTube's duration timestamp badge!).
"""

from __future__ import annotations

import math
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from scripts.video_renderer import (
    COVER_GOLD_RGB,
    COVER_YELLOW_RGB,
    _NICHE_BADGE_LABELS,
    _wrap_text,
    get_font,
)

W_16X9, H_16X9 = 1920, 1080
FPS_16X9 = 24
THUMB_W, THUMB_H = 1280, 720


def _cover_crop(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    scale = max(target_w / img.width, target_h / img.height)
    nw, nh = max(target_w, int(round(img.width * scale))), max(target_h, int(round(img.height * scale)))
    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = (nw - target_w) // 2
    y0 = (nh - target_h) // 2
    return resized.crop((x0, y0, x0 + target_w, y0 + target_h))


def _prepare_16x9_bg(img_path: Path, out_jpg: Path) -> Path:
    """Prepare a slightly oversized 2112x1188 landscape photo for silky Ken Burns motion."""
    im = Image.open(img_path).convert("RGB")
    im = _cover_crop(im, 2112, 1188)
    im = ImageEnhance.Contrast(im).enhance(1.08)
    im = ImageEnhance.Color(im).enhance(0.95)
    im.save(out_jpg, format="JPEG", quality=92)
    return out_jpg


def _build_16x9_scrim(mode: str = "standard") -> Image.Image:
    """Editorial dark gradient scrim for 1920x1080 documentary legibility."""
    yy, xx = np.mgrid[0:H_16X9, 0:W_16X9].astype(np.float32)
    bot_grad = np.clip((yy - 680.0) / 400.0, 0.0, 1.0) * 0.78
    top_grad = np.clip((200.0 - yy) / 200.0, 0.0, 1.0) * 0.42

    if mode == "chapter_title":
        alpha = np.full((H_16X9, W_16X9), 0.72, dtype=np.float32)
    elif mode == "left_panel":
        left_grad = np.clip((1050.0 - xx) / 1050.0, 0.0, 1.0) * 0.75
        alpha = np.clip(0.22 + left_grad + bot_grad * 0.6, 0.0, 0.88)
    elif mode == "right_panel":
        right_grad = np.clip((xx - 820.0) / 1100.0, 0.0, 1.0) * 0.75
        alpha = np.clip(0.22 + right_grad + bot_grad * 0.6, 0.0, 0.88)
    else:
        alpha = np.clip(0.18 + top_grad + bot_grad, 0.0, 0.82)

    rgba = np.zeros((H_16X9, W_16X9, 4), dtype=np.uint8)
    rgba[:, :, 0] = 8
    rgba[:, :, 1] = 11
    rgba[:, :, 2] = 18
    rgba[:, :, 3] = (alpha * 255).astype(np.uint8)
    return Image.fromarray(rgba, mode="RGBA")


def _paste_shadow_card_16x9(
    canvas: Image.Image, card: Image.Image, x: int, y: int, angle: float = 0.0
) -> None:
    if abs(angle) > 0.05:
        card = card.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    pad = 32
    sw, sh = card.width + pad * 2, card.height + pad * 2
    alpha = card.split()[-1]
    small = alpha.resize((max(4, card.width // 4), max(4, card.height // 4)), Image.Resampling.BILINEAR)
    sh_img = Image.new("RGBA", (max(8, sw // 4), max(8, sh // 4)), (0, 0, 0, 0))
    sh_img.paste(Image.new("RGBA", small.size, (0, 0, 0, 150)), (pad // 4, pad // 4), small)
    sh_img = sh_img.filter(ImageFilter.GaussianBlur(radius=4.5)).resize((sw, sh), Image.Resampling.BILINEAR)
    canvas.alpha_composite(sh_img, (x - pad, y - pad + 18))
    canvas.alpha_composite(card, (x, y))


def render_beat_overlay_png(
    beat: dict[str, Any],
    chapter_label: str,
    beat_idx: int,
    total_beats: int,
    out_png: Path,
) -> Path:
    """Render a crisp 1920x1080 transparent editorial overlay PNG for a single documentary beat."""
    otype = str(beat.get("overlay_type") or "cinematic_photo")
    od = beat.get("overlay_data") or {}

    if otype == "chapter_title":
        canvas = _build_16x9_scrim("chapter_title")
    elif otype in ("stat_callout", "quote_card"):
        canvas = _build_16x9_scrim("left_panel")
    elif otype == "news_clipping":
        canvas = _build_16x9_scrim("right_panel")
    else:
        canvas = _build_16x9_scrim("standard")

    draw = ImageDraw.Draw(canvas)
    accent = COVER_GOLD_RGB

    # Sleek top progress bar + top-left chapter indicator
    prog = max(0.02, min(1.0, (beat_idx + 1) / max(total_beats, 1)))
    draw.rectangle([0, 0, W_16X9, 6], fill=(255, 255, 255, 40))
    draw.rectangle([0, 0, int(W_16X9 * prog), 6], fill=(accent[0], accent[1], accent[2], 245))

    if otype != "chapter_title" and chapter_label:
        lbl = chapter_label.upper()[:42]
        f_ch = get_font("sans_bold", 22)
        tw = draw.textbbox((0, 0), lbl, font=f_ch)[2]
        draw.rounded_rectangle([54, 38, 54 + tw + 60, 82], radius=22, fill=(10, 14, 22, 190))
        draw.rounded_rectangle([54, 38, 54 + tw + 60, 82], radius=22, outline=(255, 255, 255, 50), width=2)
        draw.ellipse([72, 52, 86, 66], fill=(accent[0], accent[1], accent[2], 255))
        draw.text((98, 46), lbl, font=f_ch, fill=(244, 247, 252, 240))

    # --- Template overlays ---
    if otype == "chapter_title":
        ch_num = str(od.get("chapter_num") or "CHAPTER").upper()
        heading = str(od.get("heading") or chapter_label).upper()
        sub = str(od.get("subtitle") or "")

        f_num = get_font("sans_bold", 30)
        nw = draw.textbbox((0, 0), ch_num, font=f_num)[2] + 52
        draw.rounded_rectangle([W_16X9 // 2 - nw // 2, 310, W_16X9 // 2 + nw // 2, 368], radius=14, fill=(accent[0], accent[1], accent[2], 255))
        draw.text((W_16X9 // 2 - nw // 2 + 26, 321), ch_num, font=f_num, fill=(14, 16, 22, 255))

        f_head = get_font("display", 84)
        lines = _wrap_text(heading, f_head, max_width=1560)[:2]
        y = 408
        for ln in lines:
            lw = draw.textbbox((0, 0), ln, font=f_head)[2]
            draw.text((W_16X9 // 2 - lw // 2 + 4, y + 6), ln, font=f_head, fill=(0, 0, 0, 210))
            draw.text((W_16X9 // 2 - lw // 2, y), ln, font=f_head, fill=(255, 255, 255, 255))
            y += 104

        draw.rounded_rectangle([W_16X9 // 2 - 140, y + 12, W_16X9 // 2 + 140, y + 20], radius=4, fill=(accent[0], accent[1], accent[2], 255))
        if sub:
            f_sub = get_font("sans_med", 34)
            sw = draw.textbbox((0, 0), sub, font=f_sub)[2]
            draw.text((W_16X9 // 2 - sw // 2, y + 48), sub, font=f_sub, fill=(215, 224, 238, 240))

    elif otype == "cinematic_photo":
        loc = str(od.get("location_or_year") or "").upper()
        cap = str(od.get("caption") or "")
        if loc or cap:
            bx, by = 64, 735
            draw.rounded_rectangle([bx, by, bx + 8, by + 98], radius=4, fill=(accent[0], accent[1], accent[2], 255))
            if loc:
                draw.text((bx + 26, by + 2), loc, font=get_font("sans_bold", 26), fill=(accent[0], accent[1], accent[2], 255))
            if cap:
                draw.text((bx + 26, by + 40), cap[:70], font=get_font("sans_bold", 34), fill=(250, 252, 255, 248))

    elif otype == "stat_callout":
        val = str(od.get("stat_value") or "100%")
        lbl = str(od.get("stat_label") or "KEY FACT").upper()
        note = str(od.get("sub_note") or "")

        cw, ch = 780, 420
        card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(card)
        d.rounded_rectangle([0, 0, cw, ch], radius=24, fill=(14, 18, 28, 226))
        d.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=24, outline=(accent[0], accent[1], accent[2], 210), width=3)
        d.rounded_rectangle([40, 34, 160, 44], radius=5, fill=(accent[0], accent[1], accent[2], 255))
        d.text((40, 62), "DATA POINT", font=get_font("sans_bold", 24), fill=(175, 188, 210, 255))

        f_big = get_font("display", 116 if len(val) <= 7 else 82)
        d.text((40, 108), val, font=f_big, fill=(accent[0], accent[1], accent[2], 255))
        ly = 255
        for ln in _wrap_text(lbl, get_font("sans_bold", 32), max_width=cw - 80)[:2]:
            d.text((40, ly), ln, font=get_font("sans_bold", 32), fill=(250, 252, 255, 255))
            ly += 42
        if note:
            d.text((40, ch - 58), note[:62], font=get_font("sans_med", 22), fill=(160, 174, 198, 255))
        _paste_shadow_card_16x9(canvas, card, 84, 240)

    elif otype == "news_clipping":
        src = str(od.get("source") or "ARCHIVE REPORT").upper()
        hl = str(od.get("headline") or "Documented Record")
        qt = str(od.get("quote") or "")
        hi = str(od.get("highlight") or "").lower()

        cw, ch = 820, 520
        card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(card)
        d.rounded_rectangle([0, 0, cw, ch], radius=16, fill=(247, 243, 232, 252))
        d.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=16, outline=(210, 202, 186, 255), width=3)
        d.rounded_rectangle([cw // 2 - 90, -4, cw // 2 + 90, 32], radius=6, fill=(235, 226, 196, 220))
        d.text((44, 44), src, font=get_font("sans_bold", 22), fill=(140, 32, 32, 255))
        d.line([(44, 78), (cw - 44, 78)], fill=(28, 30, 34, 220), width=4)

        y = 98
        f_hl = get_font("serif_bold", 42)
        for ln in _wrap_text(hl, f_hl, max_width=cw - 88)[:2]:
            d.text((44, y), ln, font=f_hl, fill=(20, 22, 28, 255))
            y += 52
        d.line([(44, y + 10), (cw - 44, y + 10)], fill=(185, 178, 162, 255), width=2)
        y += 28

        f_body = get_font("serif_reg", 30)
        for ln in _wrap_text(f'"{qt}"', f_body, max_width=cw - 88)[:4]:
            bb = d.textbbox((0, 0), ln, font=f_body)
            lw, lh = bb[2] - bb[0], bb[3] - bb[1]
            if hi and any(tok in ln.lower() for tok in hi.split() if len(tok) > 3):
                d.rounded_rectangle([38, y - 2, 44 + lw + 12, y + lh + 10], radius=6, fill=(255, 228, 56, 215))
            d.text((44, y), ln, font=f_body, fill=(32, 34, 40, 255))
            y += lh + 18
        _paste_shadow_card_16x9(canvas, card, 1000, 190, angle=-1.6)

    elif otype == "quote_card":
        tag = str(od.get("tag") or "KEY INSIGHT").upper()
        quote = str(od.get("quote") or "")
        cw, ch = 840, 360
        card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(card)
        d.rounded_rectangle([0, 0, cw, ch], radius=24, fill=(14, 18, 28, 232))
        d.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=24, outline=(accent[0], accent[1], accent[2], 215), width=3)
        tw = d.textbbox((0, 0), tag, font=get_font("sans_bold", 24))[2] + 44
        d.rounded_rectangle([42, 36, 42 + tw, 84], radius=12, fill=(accent[0], accent[1], accent[2], 255))
        d.text((64, 46), tag, font=get_font("sans_bold", 24), fill=(14, 16, 22, 255))
        y = 120
        f_q = get_font("display", 44)
        for ln in _wrap_text(quote, f_q, max_width=cw - 84)[:4]:
            d.text((42, y), ln, font=f_q, fill=(255, 255, 255, 255))
            y += 58
        _paste_shadow_card_16x9(canvas, card, 84, 270)

    elif otype == "timeline_card":
        title = str(od.get("title") or "TIMELINE").upper()
        steps = od.get("steps") or []
        cw, ch = 1580, 340
        card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(card)
        d.rounded_rectangle([0, 0, cw, ch], radius=24, fill=(14, 18, 28, 232))
        d.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=24, outline=(255, 255, 255, 60), width=2)
        d.text((46, 34), title, font=get_font("sans_bold", 26), fill=(accent[0], accent[1], accent[2], 255))
        # Horizontal rail cleanly above year labels (no text overlap!)
        d.line([(80, 108), (cw - 80, 108)], fill=(255, 255, 255, 70), width=4)
        col_w = (cw - 120) // max(len(steps[:3]), 1)
        for i, st in enumerate(steps[:3]):
            cx = 80 + i * col_w
            d.ellipse([cx - 14, 94, cx + 14, 122], fill=(accent[0], accent[1], accent[2], 255))
            d.text((cx, 136), str(st.get("year") or ""), font=get_font("display", 32), fill=(accent[0], accent[1], accent[2], 255))
            ly = 186
            for ln in _wrap_text(str(st.get("text") or ""), get_font("sans_bold", 26), max_width=col_w - 40)[:3]:
                d.text((cx, ly), ln, font=get_font("sans_bold", 26), fill=(244, 247, 252, 255))
                ly += 34
        _paste_shadow_card_16x9(canvas, card, 170, 360)

    elif otype == "comparison_card":
        l_lbl = str(od.get("left_label") or "BEFORE").upper()
        l_txt = str(od.get("left_text") or "")
        r_lbl = str(od.get("right_label") or "REALITY").upper()
        r_txt = str(od.get("right_text") or "")
        cw, ch = 760, 360

        c1 = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d1 = ImageDraw.Draw(c1)
        d1.rounded_rectangle([0, 0, cw, ch], radius=24, fill=(36, 18, 24, 234))
        d1.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=24, outline=(239, 68, 68, 225), width=3)
        bw1 = d1.textbbox((0, 0), l_lbl, font=get_font("sans_bold", 25))[2] + 54
        d1.rounded_rectangle([38, 34, 38 + bw1, 84], radius=12, fill=(239, 68, 68, 245))
        d1.text((64, 45), l_lbl, font=get_font("sans_bold", 25), fill=(255, 255, 255, 255))
        y1 = 122
        for ln in _wrap_text(l_txt, get_font("display", 40), max_width=cw - 76)[:3]:
            d1.text((38, y1), ln, font=get_font("display", 40), fill=(245, 238, 240, 255))
            y1 += 54
        _paste_shadow_card_16x9(canvas, c1, 160, 290)

        c2 = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d2 = ImageDraw.Draw(c2)
        d2.rounded_rectangle([0, 0, cw, ch], radius=24, fill=(14, 34, 28, 238))
        d2.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=24, outline=(34, 197, 94, 235), width=4)
        bw2 = d2.textbbox((0, 0), r_lbl, font=get_font("sans_bold", 25))[2] + 54
        d2.rounded_rectangle([38, 34, 38 + bw2, 84], radius=12, fill=(34, 197, 94, 245))
        d2.text((64, 45), r_lbl, font=get_font("sans_bold", 25), fill=(10, 22, 16, 255))
        y2 = 122
        for ln in _wrap_text(r_txt, get_font("display", 40), max_width=cw - 76)[:3]:
            d2.text((38, y2), ln, font=get_font("display", 40), fill=(255, 255, 255, 255))
            y2 += 54
        _paste_shadow_card_16x9(canvas, c2, 1000, 290)

    # Non-intrusive Subscribe + Like growth nudge at mid-video (~55%) and final takeaway beat
    mid_beat = total_beats // 2
    if total_beats >= 4 and beat_idx in (mid_beat, total_beats - 1) and otype != "chapter_title":
        pill_w, pill_h = 460, 56
        px0, py0 = W_16X9 - pill_w - 54, 38
        draw.rounded_rectangle([px0, py0, px0 + pill_w, py0 + pill_h], radius=28, fill=(14, 16, 24, 224))
        draw.rounded_rectangle([px0, py0, px0 + pill_w, py0 + pill_h], radius=28, outline=(239, 68, 68, 235), width=2)
        draw.rounded_rectangle([px0 + 12, py0 + 10, px0 + 58, py0 + 46], radius=10, fill=(235, 38, 38, 255))
        draw.polygon([(px0 + 30, py0 + 19), (px0 + 30, py0 + 37), (px0 + 45, py0 + 28)], fill=(255, 255, 255, 255))
        draw.text(
            (px0 + 72, py0 + 15),
            "LIKE & SUBSCRIBE · DAILY STORIES",
            font=get_font("sans_bold", 20),
            fill=(255, 255, 255, 248),
        )

    canvas.save(out_png, format="PNG")
    return out_png


def _render_single_beat_clip(
    bg_jpg: Path,
    overlay_png: Path,
    duration_sec: float,
    beat_idx: int,
    out_mp4: Path,
) -> Path:
    """Native FFmpeg Ken Burns zoom/pan + overlay fade-in at 1920x1080 @ 24fps."""
    dur = max(1.0, float(duration_sec))
    frames = max(24, int(round(dur * FPS_16X9)))
    # Cycle 4 subtle cinematic documentary camera moves (zoom-in, zoom-out, drift-right, drift-left)
    mode = beat_idx % 4
    if mode == 0:
        zp = (
            f"zoompan=z='min(1.0+0.10*on/{frames},1.10)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W_16X9}x{H_16X9}:fps={FPS_16X9}"
        )
    elif mode == 1:
        zp = (
            f"zoompan=z='max(1.10-0.10*on/{frames},1.0)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W_16X9}x{H_16X9}:fps={FPS_16X9}"
        )
    elif mode == 2:
        zp = (
            f"zoompan=z='1.08':"
            f"x='(iw-iw/zoom)*on/{frames}':y='ih/2-(ih/zoom/2)':d={frames}:s={W_16X9}x{H_16X9}:fps={FPS_16X9}"
        )
    else:
        zp = (
            f"zoompan=z='1.08':"
            f"x='(iw-iw/zoom)*(1-on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s={W_16X9}x{H_16X9}:fps={FPS_16X9}"
        )

    # First beat (beat_idx == 0) starts immediately bright (zero fade-from-black!)
    ov_fade = "format=rgba" if beat_idx == 0 else "format=rgba,fade=t=in:st=0:d=0.35:alpha=1"
    filter_complex = (
        f"[0:v]{zp},format=yuv420p[bg];"
        f"[1:v]{ov_fade}[ov];"
        f"[bg][ov]overlay=0:0:shortest=1,format=yuv420p[v]"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(bg_jpg),
        "-loop",
        "1",
        "-t",
        f"{dur:.3f}",
        "-i",
        str(overlay_png),
        "-filter_complex",
        filter_complex,
        "-map",
        "[v]",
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
    subprocess.run(cmd, check=True)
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


def build_youtube_thumbnail_16x9(
    script: dict[str, Any],
    hero_image_path: Path,
    out_thumb_jpg: Path,
) -> Path:
    """Generate a high-CTR 1280x720 YouTube documentary thumbnail (keeps bottom-right corner clear of duration badge)."""
    im = Image.open(hero_image_path).convert("RGB")
    bg = _cover_crop(im, THUMB_W, THUMB_H)
    bg = ImageEnhance.Contrast(bg).enhance(1.18)
    bg = ImageEnhance.Color(bg).enhance(1.12)
    canvas = bg.convert("RGBA")

    # Strong left-side cinematic dark gradient so bold title pops while right-side subject shines
    yy, xx = np.mgrid[0:THUMB_H, 0:THUMB_W].astype(np.float32)
    left_scrim = np.clip((860.0 - xx) / 860.0, 0.0, 1.0) ** 1.15 * 0.86
    edge_scrim = np.clip((yy - 500.0) / 220.0, 0.0, 1.0) * 0.35
    alpha = np.clip(0.10 + left_scrim + edge_scrim, 0.0, 0.90)
    scrim = np.zeros((THUMB_H, THUMB_W, 4), dtype=np.uint8)
    scrim[:, :, 0] = 8
    scrim[:, :, 1] = 10
    scrim[:, :, 2] = 18
    scrim[:, :, 3] = (alpha * 255).astype(np.uint8)
    canvas.alpha_composite(Image.fromarray(scrim, mode="RGBA"))

    draw = ImageDraw.Draw(canvas)

    # Category pill top-left
    cat = str(script.get("topic_category") or "geopolitics_world")
    badge = _NICHE_BADGE_LABELS.get(cat, cat.replace("_", " ").upper())
    f_badge = get_font("sans_bold", 24)
    bw = draw.textbbox((0, 0), badge, font=f_badge)[2] + 40
    draw.rounded_rectangle([54, 58, 54 + bw, 106], radius=12, fill=(COVER_GOLD_RGB[0], COVER_GOLD_RGB[1], COVER_GOLD_RGB[2], 250))
    draw.text((74, 68), badge, font=f_badge, fill=(14, 16, 22, 255))

    # Extract 3-4 bold hook words
    raw_hook = re.sub(r"[^A-Za-z0-9$%'’\- ]+", " ", str(script.get("thumbnail_hook") or script.get("youtube_title") or ""))
    words = [w.upper() for w in raw_hook.split() if w.strip()][:5]
    if not words:
        words = ["THE", "UNTOLD", "STORY"]
    hi_word = re.sub(r"[^A-Za-z0-9$%'’\-]+", "", str(script.get("thumbnail_highlight_word") or "")).upper()
    if not hi_word or hi_word not in words:
        hi_word = max(words, key=len)

    # Auto-fit huge Montserrat-Black hook in left 700px (avoiding right edge & bottom-right YouTube timer!)
    max_w = 720
    chosen_font = get_font("display", 94)
    lines: list[str] = []
    for sz in (98, 90, 82, 74, 66):
        f_try = get_font("display", sz)
        wrapped = _wrap_text(" ".join(words), f_try, max_width=max_w)
        too_wide = any((draw.textbbox((0, 0), ln, font=f_try)[2] - draw.textbbox((0, 0), ln, font=f_try)[0]) > max_w for ln in wrapped)
        if not too_wide and len(wrapped) <= 3:
            chosen_font = f_try
            lines = wrapped
            break
    if not lines:
        chosen_font = get_font("display", 66)
        lines = _wrap_text(" ".join(words), chosen_font, max_width=max_w)[:3]

    cur_y = 148
    space_w = draw.textbbox((0, 0), " ", font=chosen_font)[2]
    accent_done = False

    for ln in lines:
        toks = ln.split()
        bb_ln = draw.textbbox((0, 0), ln, font=chosen_font)
        lh = bb_ln[3] - bb_ln[1]
        cur_x = 54
        for tk in toks:
            tw = draw.textbbox((0, 0), tk, font=chosen_font)[2] - draw.textbbox((0, 0), tk, font=chosen_font)[0]
            if (not accent_done) and tk.upper() == hi_word:
                accent_done = True
                draw.rounded_rectangle(
                    [cur_x - 14, cur_y + 4, cur_x + tw + 14, cur_y + lh + 22],
                    radius=14,
                    fill=(COVER_GOLD_RGB[0], COVER_GOLD_RGB[1], COVER_GOLD_RGB[2], 255),
                )
                draw.text((cur_x, cur_y), tk, font=chosen_font, fill=(14, 16, 22, 255))
            else:
                draw.text(
                    (cur_x + 5, cur_y + 7),
                    tk,
                    font=chosen_font,
                    fill=(0, 0, 0, 225),
                    stroke_width=8,
                    stroke_fill=(0, 0, 0, 225),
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
        cur_y += lh + 38

    # Clean bottom-left accent bar & FULL DOCUMENTARY tag (bottom-right stays 100% clear of YT duration badge!)
    bar_y = min(615, cur_y + 18)
    draw.rounded_rectangle([54, bar_y, 240, bar_y + 8], radius=4, fill=(COVER_YELLOW_RGB[0], COVER_YELLOW_RGB[1], COVER_YELLOW_RGB[2], 255))
    draw.text((54, bar_y + 22), "FULL DOCUMENTARY EXPLAINED", font=get_font("sans_bold", 22), fill=(225, 232, 245, 235))

    out_thumb_jpg.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_thumb_jpg, format="JPEG", quality=94, optimize=True)
    print(f"[longform-render] Exported 1280x720 YouTube thumbnail -> {out_thumb_jpg}")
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
    """Render full 1920x1080 @ 24fps documentary video using parallel FFmpeg beat encoding + ASS subtitles."""
    clips_dir = work_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    total_beats = len(beats)

    # Step 1: Prepare 16:9 background JPEGs + crisp transparent overlay PNGs
    jobs_to_render: list[tuple[int, Path, Path, float, Path]] = []
    for idx, (beat, timing) in enumerate(zip(beats, beat_timings)):
        m = beat_media[idx]
        bg_jpg = clips_dir / f"bg_{idx:03d}.jpg"
        ov_png = clips_dir / f"ov_{idx:03d}.png"
        clip_mp4 = clips_dir / f"beat_{idx:03d}.mp4"
        _prepare_16x9_bg(Path(m["path"]), bg_jpg)
        render_beat_overlay_png(
            beat=beat,
            chapter_label=str(beat.get("_chapter_label") or ""),
            beat_idx=idx,
            total_beats=total_beats,
            out_png=ov_png,
        )
        jobs_to_render.append((idx, bg_jpg, ov_png, float(timing["duration"]), clip_mp4))

    # Step 2: Parallel FFmpeg Ken Burns encoding (fast & memory-safe!)
    print(f"[longform-render] Encoding {total_beats} documentary visual beats ({max_workers} parallel FFmpeg workers)...")
    clip_paths: dict[int, Path] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {
            pool.submit(_render_single_beat_clip, bg, ov, dur, idx, out): idx
            for idx, bg, ov, dur, out in jobs_to_render
        }
        done_cnt = 0
        for fut in as_completed(futs):
            idx = futs[fut]
            clip_paths[idx] = fut.result()
            done_cnt += 1
            if done_cnt % 10 == 0 or done_cnt == total_beats:
                print(f"[longform-render] Encoded {done_cnt}/{total_beats} beats...")

    # Step 3: Build ASS documentary subtitles + concat list
    concat_file = clips_dir / "concat.txt"
    concat_lines = [f"file '{clip_paths[i].resolve()}'" for i in range(total_beats)]
    concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    ass_path = clips_dir / "subtitles.ass"
    build_documentary_ass_subtitles(words, ass_path)

    # Step 4: Final fast concat + burn crisp subtitles + mux mastered audio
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
    print(f"[longform-render] Final 16:9 documentary ready -> {output_mp4} ({size_mb:.2f} MB)")
    return output_mp4
