"""Stage 5a — Free Real-World Stock Video & Documentary Photo Fetcher.

Sources (100% free tier / zero cost):
  1. Pexels Video API (free API key, real HD/vertical B-roll video)
  2. Pixabay Video/Photo API (free API key)
  3. Wikimedia Commons API (100% FREE, ZERO API key needed — real documentary photos & maps!)
  4. Procedural editorial studio/blueprint fallback (if offline or no results)
"""

from __future__ import annotations

import hashlib
import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter

from scripts.core.config import env_str

USER_AGENT = "DailyShortsFactory/1.0 (https://github.com/aasharhussainn/daily-shorts-factory; educational)"
TARGET_W, TARGET_H = 1080, 1920


def _slug(text: str) -> str:
    h = hashlib.md5(text.encode("utf-8")).hexdigest()[:8]
    clean = "".join(c if c.isalnum() else "_" for c in text.lower())[:28].strip("_")
    return f"{clean}_{h}"


def _download_file(url: str, dest: Path, timeout: int = 25) -> bool:
    try:
        headers = {"User-Agent": USER_AGENT}
        with requests.get(url, headers=headers, stream=True, timeout=timeout) as r:
            if r.status_code != 200:
                return False
            with dest.open("wb") as fh:
                for chunk in r.iter_content(chunk_size=65536):
                    if chunk:
                        fh.write(chunk)
        return dest.exists() and dest.stat().st_size > 8000
    except Exception:
        return False


def _fetch_pexels_video(query: str, media_dir: Path) -> Path | None:
    api_key = env_str("PEXELS_API_KEY")
    if not api_key:
        return None
    try:
        resp = requests.get(
            "https://api.pexels.com/videos/search",
            headers={"Authorization": api_key, "User-Agent": USER_AGENT},
            params={"query": query, "orientation": "portrait", "per_page": 5, "size": "medium"},
            timeout=15,
        )
        if resp.status_code != 200:
            return None
        videos = resp.json().get("videos", [])
        if not videos:
            # Retry without portrait restriction
            resp = requests.get(
                "https://api.pexels.com/videos/search",
                headers={"Authorization": api_key, "User-Agent": USER_AGENT},
                params={"query": query, "per_page": 5},
                timeout=15,
            )
            videos = resp.json().get("videos", []) if resp.status_code == 200 else []

        for v in videos:
            files = sorted(
                v.get("video_files", []),
                key=lambda f: abs((f.get("height") or 0) - 1280),
            )
            for vf in files:
                link = vf.get("link")
                if link and vf.get("file_type") == "video/mp4":
                    out = media_dir / f"pexels_{_slug(query)}.mp4"
                    if _download_file(link, out, timeout=35):
                        return out
    except Exception as exc:
        print(f"[media] Pexels search error for '{query}': {exc}")
    return None


def _fetch_pixabay_media(query: str, media_dir: Path) -> tuple[str, Path] | None:
    api_key = env_str("PIXABAY_API_KEY")
    if not api_key:
        return None
    # Try video first
    try:
        resp = requests.get(
            "https://pixabay.com/api/videos/",
            params={"key": api_key, "q": query, "per_page": 5, "safesearch": "true"},
            timeout=15,
        )
        if resp.status_code == 200:
            for hit in resp.json().get("hits", []):
                vids = hit.get("videos", {})
                candidate = vids.get("medium") or vids.get("small") or vids.get("large")
                if candidate and candidate.get("url"):
                    out = media_dir / f"pixabay_{_slug(query)}.mp4"
                    if _download_file(candidate["url"], out, timeout=35):
                        return ("video", out)
    except Exception:
        pass
    # Fallback to Pixabay real photo
    try:
        resp = requests.get(
            "https://pixabay.com/api/",
            params={
                "key": api_key,
                "q": query,
                "image_type": "photo",
                "per_page": 5,
                "safesearch": "true",
            },
            timeout=15,
        )
        if resp.status_code == 200:
            for hit in resp.json().get("hits", []):
                url = hit.get("largeImageURL")
                if url:
                    out = media_dir / f"pixabay_{_slug(query)}.jpg"
                    if _download_file(url, out, timeout=20):
                        return ("image", out)
    except Exception:
        pass
    return None


def _fetch_wikimedia_photo(query: str, media_dir: Path) -> tuple[Path | None, bool]:
    """Fetch a real documentary photograph from Wikimedia Commons (100% free, zero API key).

    Returns (path_or_none, network_ok). Tries full query then shorter 2-word/1-word queries.
    """
    tokens = [t for t in query.strip().split() if len(t) > 2]
    attempts = [query]
    if len(tokens) >= 2:
        attempts.append(" ".join(tokens[:2]))
        attempts.append(" ".join(tokens[-2:]))
    if tokens:
        attempts.append(tokens[0])

    seen_q: set[str] = set()
    for q in attempts:
        if q in seen_q:
            continue
        seen_q.add(q)
        try:
            resp = requests.get(
                "https://commons.wikimedia.org/w/api.php",
                headers={"User-Agent": USER_AGENT},
                params={
                    "action": "query",
                    "format": "json",
                    "generator": "search",
                    "gsrsearch": f"{q} filetype:bitmap",
                    "gsrnamespace": 6,
                    "gsrlimit": 10,
                    "prop": "imageinfo",
                    "iiprop": "url|size|mime",
                    "iiurlwidth": 1280,
                },
                timeout=10,
            )
            if resp.status_code != 200:
                continue
            pages = (resp.json().get("query") or {}).get("pages") or {}
            candidates = []
            for p in pages.values():
                infos = p.get("imageinfo") or []
                if not infos:
                    continue
                info = infos[0]
                mime = info.get("mime", "")
                w = int(info.get("width") or 0)
                h = int(info.get("height") or 0)
                if mime not in ("image/jpeg", "image/png") or w < 600 or h < 450:
                    continue
                thumb = info.get("thumburl") or info.get("url")
                if thumb:
                    candidates.append((w * h, thumb))
            candidates.sort(reverse=True)
            for _, url in candidates[:3]:
                out = media_dir / f"wiki_{_slug(q)}.jpg"
                if _download_file(url, out, timeout=15):
                    try:
                        with Image.open(out) as im:
                            im.verify()
                        return out, True
                    except Exception:
                        out.unlink(missing_ok=True)
        except requests.RequestException as exc:
            print(f"[media] Wikimedia network unavailable ({exc})")
            return None, False
        except Exception as exc:
            print(f"[media] Wikimedia lookup skipped for '{q}': {exc}")
    return None, True


def generate_editorial_backdrop(query: str, scene_id: int, out_path: Path) -> Path:
    """Create a richly textured editorial documentary desk/studio backdrop when offline."""
    seed = int(hashlib.md5(f"{query}_{scene_id}".encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)

    # Curated dark documentary palettes (slate, navy, warm charcoal, emerald dark, sepia charcoal)
    palettes = [
        ((14, 19, 30), (34, 52, 78), (255, 214, 10)),
        ((20, 17, 26), (56, 39, 72), (56, 189, 248)),
        ((15, 24, 22), (32, 64, 54), (34, 197, 94)),
        ((24, 19, 16), (68, 48, 34), (249, 115, 22)),
        ((16, 20, 28), (44, 56, 76), (250, 204, 21)),
        ((22, 16, 22), (62, 34, 48), (244, 63, 94)),
    ]
    c_dark, c_mid, c_accent = palettes[(scene_id - 1) % len(palettes)]

    w, h = 1280, 2160  # Oversized for smooth Ken Burns pan/zoom!
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx = w * (0.35 + 0.3 * ((seed % 100) / 100.0))
    cy = h * (0.28 + 0.25 * (((seed // 100) % 100) / 100.0))
    dist = np.sqrt(((xx - cx) / (w * 0.85)) ** 2 + ((yy - cy) / (h * 0.65)) ** 2)
    glow = np.clip(1.0 - dist, 0.0, 1.0) ** 1.7

    img_arr = np.zeros((h, w, 3), dtype=np.float32)
    for ch in range(3):
        img_arr[:, :, ch] = c_dark[ch] + (c_mid[ch] - c_dark[ch]) * glow

    # Subtle diagonal studio light shaft
    beam = np.exp(-(((xx - yy * 0.45 - w * 0.2) / 260.0) ** 2)) * 22.0
    for ch in range(3):
        img_arr[:, :, ch] += beam * (0.6 + 0.4 * (c_accent[ch] / 255.0))

    # Subtle organic film/paper grain
    grain = rng.normal(0.0, 4.2, size=(h, w, 1)).astype(np.float32)
    img_arr = np.clip(img_arr + grain, 0, 255).astype(np.uint8)
    img = Image.fromarray(img_arr, mode="RGB")

    # Overlay crisp architectural/editorial documentary grid + subtle topographic/world-map rings
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    grid_step = 80
    for gx in range(0, w, grid_step):
        draw.line([(gx, 0), (gx, h)], fill=(255, 255, 255, 13), width=1)
    for gy in range(0, h, grid_step):
        draw.line([(0, gy), (w, gy)], fill=(255, 255, 255, 13), width=1)

    # Subtle radar/dossier concentric circles in background
    rx, ry = int(cx), int(cy)
    for radius in (180, 320, 480, 660):
        draw.ellipse(
            [rx - radius, ry - radius, rx + radius, ry + radius],
            outline=(c_accent[0], c_accent[1], c_accent[2], 24),
            width=2,
        )
    # Crosshair ticks
    draw.line([(rx - 700, ry), (rx + 700, ry)], fill=(255, 255, 255, 16), width=1)
    draw.line([(rx, ry - 700), (rx, ry + 700)], fill=(255, 255, 255, 16), width=1)

    # Subtle abstract bokeh depth circles (blurred)
    bokeh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(bokeh)
    for _ in range(9):
        bx = int(rng.integers(80, w - 80))
        by = int(rng.integers(120, h - 120))
        br = int(rng.integers(40, 140))
        bdraw.ellipse(
            [bx - br, by - br, bx + br, by + br],
            fill=(c_accent[0], c_accent[1], c_accent[2], 18),
        )
    bokeh = bokeh.filter(ImageFilter.GaussianBlur(radius=32))

    combined = Image.alpha_composite(img.convert("RGBA"), bokeh)
    combined = Image.alpha_composite(combined, overlay).convert("RGB")
    combined.save(out_path, quality=92)
    return out_path


_WIKIMEDIA_AVAILABLE = True


def fetch_scene_media(
    scene: dict[str, Any],
    media_dir: Path,
    mock: bool = False,
) -> dict[str, Any]:
    """Return {'type': 'video'|'image', 'path': Path, 'source': str} for a scene."""
    global _WIKIMEDIA_AVAILABLE
    media_dir.mkdir(parents=True, exist_ok=True)
    scene_id = int(scene.get("scene_id", 1))
    query = str(scene.get("visual_query") or "world map documentary")

    # Try real stock video & Wikimedia Commons real documentary photos
    if not mock:
        vid = _fetch_pexels_video(query, media_dir)
        if vid:
            print(f"[media] Scene {scene_id}: fetched real Pexels B-roll video ({vid.name})")
            return {"type": "video", "path": vid, "source": "pexels_video"}

        pb = _fetch_pixabay_media(query, media_dir)
        if pb:
            mtype, mpath = pb
            print(f"[media] Scene {scene_id}: fetched real Pixabay {mtype} ({mpath.name})")
            return {"type": mtype, "path": mpath, "source": f"pixabay_{mtype}"}

    # Try Wikimedia Commons real documentary photography (zero API key!)
    if _WIKIMEDIA_AVAILABLE:
        wiki, net_ok = _fetch_wikimedia_photo(query, media_dir)
        if not net_ok:
            _WIKIMEDIA_AVAILABLE = False
        if wiki:
            print(f"[media] Scene {scene_id}: fetched real Wikimedia Commons photo ({wiki.name})")
            return {"type": "image", "path": wiki, "source": "wikimedia_commons"}

    fallback = media_dir / f"editorial_bg_{scene_id:02d}.jpg"
    generate_editorial_backdrop(query, scene_id, fallback)
    print(f"[media] Scene {scene_id}: generated editorial documentary studio backdrop ({fallback.name})")
    return {"type": "image", "path": fallback, "source": "editorial_studio"}


def extract_video_frames(video_path: Path, fps: int, num_frames: int) -> list[Image.Image]:
    """Decode a real stock video clip cleanly via FFmpeg into 1080x1920 cropped frames."""
    frames: list[Image.Image] = []
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-stream_loop",
        "-1",
        "-i",
        str(video_path),
        "-vf",
        f"fps={fps},scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
        "-frames:v",
        str(num_frames),
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "pipe:1",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    frame_bytes = TARGET_W * TARGET_H * 3
    try:
        assert proc.stdout is not None
        for _ in range(num_frames):
            raw = proc.stdout.read(frame_bytes)
            if len(raw) < frame_bytes:
                break
            frames.append(Image.frombytes("RGB", (TARGET_W, TARGET_H), raw))
    finally:
        proc.kill()
        proc.wait()
    return frames
