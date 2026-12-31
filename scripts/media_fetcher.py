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


_WIKI_SKIP_TOKENS = (
    "icon",
    "logo",
    "flag_of",
    "commons-logo",
    "wiki",
    "symbol",
    "stub",
    "ambox",
    "edit-clear",
    "question_book",
    "crystal_clear",
    "padlock",
    "nuvola",
)


def _is_good_doc_image_title(title: str) -> bool:
    low = (title or "").lower()
    if not (low.endswith(".jpg") or low.endswith(".jpeg") or low.endswith(".png")):
        return False
    return not any(tok in low for tok in _WIKI_SKIP_TOKENS)


def _fetch_wikipedia_article_photo(
    query: str,
    media_dir: Path,
    prefer_landscape: bool = False,
    used_urls: set[str] | None = None,
) -> tuple[Path | None, str, bool]:
    """Fetch a curated documentary photograph directly from English Wikipedia articles (100% free, zero API key).

    Returns (path_or_none, credit_str, network_ok).
    """
    used = used_urls if used_urls is not None else set()
    try:
        # Step 1: Search Wikipedia for matching encyclopedia articles
        s_resp = requests.get(
            "https://en.wikipedia.org/w/api.php",
            headers={"User-Agent": USER_AGENT},
            params={
                "action": "query",
                "format": "json",
                "list": "search",
                "srsearch": query,
                "srlimit": 4,
            },
            timeout=10,
        )
        if s_resp.status_code != 200:
            return None, "", True
        hits = (s_resp.json().get("query") or {}).get("search") or []
        if not hits:
            return None, "", True

        titles = [h["title"] for h in hits if h.get("title")]

        # Step 2: Grab high-res lead pageimages for those exact Wikipedia articles
        p_resp = requests.get(
            "https://en.wikipedia.org/w/api.php",
            headers={"User-Agent": USER_AGENT},
            params={
                "action": "query",
                "format": "json",
                "titles": "|".join(titles),
                "prop": "pageimages|images",
                "piprop": "thumbnail|name",
                "pithumbsize": 1600,
                "imlimit": 12,
                "redirects": 1,
            },
            timeout=10,
        )
        if p_resp.status_code != 200:
            return None, "", True
        pages = (p_resp.json().get("query") or {}).get("pages") or {}

        candidates: list[tuple[float, str, str]] = []
        extra_file_titles: list[str] = []

        for page in pages.values():
            page_title = str(page.get("title") or query)
            thumb = page.get("thumbnail") or {}
            img_name = str(page.get("pageimage") or "")
            if thumb.get("source") and _is_good_doc_image_title(img_name or thumb["source"]):
                w = int(thumb.get("width") or 0)
                h = int(thumb.get("height") or 0)
                url = str(thumb["source"])
                if w >= 600 and h >= 420 and url not in used:
                    aspect_bonus = 1.4 if (prefer_landscape and w >= h) else 1.0
                    candidates.append((w * h * aspect_bonus, url, f"Wikipedia: {page_title}"))
            for im in (page.get("images") or []):
                ft = str(im.get("title") or "")
                if _is_good_doc_image_title(ft) and len(extra_file_titles) < 12:
                    extra_file_titles.append(ft)

        # Step 3: If lead pageimage was already used or unavailable, inspect curated article images
        if (not candidates or len(candidates) < 2) and extra_file_titles:
            i_resp = requests.get(
                "https://en.wikipedia.org/w/api.php",
                headers={"User-Agent": USER_AGENT},
                params={
                    "action": "query",
                    "format": "json",
                    "titles": "|".join(extra_file_titles[:10]),
                    "prop": "imageinfo",
                    "iiprop": "url|size|mime",
                    "iiurlwidth": 1600,
                },
                timeout=10,
            )
            if i_resp.status_code == 200:
                ipages = (i_resp.json().get("query") or {}).get("pages") or {}
                for ip in ipages.values():
                    infos = ip.get("imageinfo") or []
                    if not infos:
                        continue
                    info = infos[0]
                    mime = info.get("mime", "")
                    w = int(info.get("width") or 0)
                    h = int(info.get("height") or 0)
                    url = str(info.get("thumburl") or info.get("url") or "")
                    if mime not in ("image/jpeg", "image/png") or w < 650 or h < 450 or not url or url in used:
                        continue
                    aspect_bonus = 1.4 if (prefer_landscape and w >= h) else 1.0
                    clean_name = str(ip.get("title") or "").replace("File:", "")[:60]
                    candidates.append((w * h * aspect_bonus, url, f"Wikimedia/Wikipedia: {clean_name}"))

        candidates.sort(key=lambda x: x[0], reverse=True)
        for _, url, credit in candidates[:4]:
            out = media_dir / f"wikipedia_{_slug(query)}_{hashlib.md5(url.encode()).hexdigest()[:6]}.jpg"
            if _download_file(url, out, timeout=15):
                try:
                    with Image.open(out) as im:
                        im.verify()
                    used.add(url)
                    return out, credit, True
                except Exception:
                    out.unlink(missing_ok=True)
    except requests.RequestException as exc:
        print(f"[media] Wikipedia network unavailable ({exc})")
        return None, "", False
    except Exception as exc:
        print(f"[media] Wikipedia lookup skipped for '{query}': {exc}")
    return None, "", True


def _fetch_wikimedia_photo(
    query: str,
    media_dir: Path,
    prefer_landscape: bool = False,
    used_urls: set[str] | None = None,
) -> tuple[Path | None, str, bool]:
    """Fetch a real documentary photograph from Wikimedia Commons (100% free, zero API key).

    Returns (path_or_none, credit_str, network_ok). Tries full query then shorter 2-word/1-word queries.
    """
    used = used_urls if used_urls is not None else set()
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
                    "gsrlimit": 12,
                    "prop": "imageinfo",
                    "iiprop": "url|size|mime",
                    "iiurlwidth": 1600,
                },
                timeout=10,
            )
            if resp.status_code != 200:
                continue
            pages = (resp.json().get("query") or {}).get("pages") or {}
            candidates = []
            for p in pages.values():
                title = str(p.get("title") or "")
                if not _is_good_doc_image_title(title):
                    continue
                infos = p.get("imageinfo") or []
                if not infos:
                    continue
                info = infos[0]
                mime = info.get("mime", "")
                w = int(info.get("width") or 0)
                h = int(info.get("height") or 0)
                if mime not in ("image/jpeg", "image/png") or w < 600 or h < 450:
                    continue
                thumb = str(info.get("thumburl") or info.get("url") or "")
                if thumb and thumb not in used:
                    aspect_bonus = 1.4 if (prefer_landscape and w >= h) else 1.0
                    clean_name = title.replace("File:", "")[:60]
                    candidates.append((w * h * aspect_bonus, thumb, f"Wikimedia Commons: {clean_name}"))
            candidates.sort(key=lambda x: x[0], reverse=True)
            for _, url, credit in candidates[:4]:
                out = media_dir / f"wiki_{_slug(q)}_{hashlib.md5(url.encode()).hexdigest()[:6]}.jpg"
                if _download_file(url, out, timeout=15):
                    try:
                        with Image.open(out) as im:
                            im.verify()
                        used.add(url)
                        return out, credit, True
                    except Exception:
                        out.unlink(missing_ok=True)
        except requests.RequestException as exc:
            print(f"[media] Wikimedia network unavailable ({exc})")
            return None, "", False
        except Exception as exc:
            print(f"[media] Wikimedia lookup skipped for '{q}': {exc}")
    return None, "", True


def generate_editorial_backdrop(
    query: str,
    scene_id: int,
    out_path: Path,
    width: int = 1280,
    height: int = 2160,
) -> Path:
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

    w, h = width, height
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
        bx = int(rng.integers(80, max(81, w - 80)))
        by = int(rng.integers(120, max(121, h - 120)))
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


def _fetch_wikimedia_video(
    query: str,
    media_dir: Path,
    used_urls: set[str] | None = None,
    max_size_mb: float = 16.0,
) -> tuple[Path | None, str, bool]:
    """Fetch a real free Creative Commons / Public Domain video clip (.webm/.mp4/.ogv) from Wikimedia Commons."""
    used = used_urls if used_urls is not None else set()
    tokens = [t for t in query.strip().split() if len(t) > 2]
    attempts = [query]
    if len(tokens) >= 2:
        attempts.append(" ".join(tokens[:2]))
    if tokens:
        attempts.append(tokens[0])

    seen_q: set[str] = set()
    for q in attempts[:2]:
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
                    "gsrsearch": f"{q} filetype:video",
                    "gsrnamespace": 6,
                    "gsrlimit": 8,
                    "prop": "imageinfo",
                    "iiprop": "url|size|mime",
                },
                timeout=10,
            )
            if resp.status_code != 200:
                continue
            pages = (resp.json().get("query") or {}).get("pages") or {}
            candidates: list[tuple[int, str, str, str]] = []
            for p in pages.values():
                title = str(p.get("title") or "")
                low = title.lower()
                if any(tok in low for tok in ("pronunciation", "spoken", "sign_language", "lecture", "interview")):
                    continue
                infos = p.get("imageinfo") or []
                if not infos:
                    continue
                info = infos[0]
                mime = str(info.get("mime") or "").lower()
                size = int(info.get("size") or 0)
                w = int(info.get("width") or 0)
                h = int(info.get("height") or 0)
                url = str(info.get("url") or "")
                if not url or url in used:
                    continue
                if not any(ext in mime or low.endswith(ext) for ext in ("webm", "mp4", "ogg", "ogv")):
                    continue
                if w < 420 or h < 240:
                    continue
                if size < 150_000 or size > int(max_size_mb * 1024 * 1024):
                    continue
                ext = ".mp4" if "mp4" in mime or low.endswith(".mp4") else (".webm" if "webm" in mime or low.endswith(".webm") else ".ogv")
                clean_name = title.replace("File:", "")[:60]
                candidates.append((w * h, url, ext, f"Wikimedia Video: {clean_name}"))

            candidates.sort(key=lambda x: x[0], reverse=True)
            for _, url, ext, credit in candidates[:2]:
                out = media_dir / f"wikivid_{_slug(q)}_{hashlib.md5(url.encode()).hexdigest()[:6]}{ext}"
                if _download_file(url, out, timeout=22):
                    # Verify FFmpeg can decode at least 1 video stream quickly
                    probe = subprocess.run(
                        [
                            "ffprobe",
                            "-v",
                            "error",
                            "-select_streams",
                            "v:0",
                            "-show_entries",
                            "stream=width,height",
                            "-of",
                            "csv=p=0",
                            str(out),
                        ],
                        capture_output=True,
                        text=True,
                    )
                    if probe.returncode == 0 and probe.stdout.strip():
                        used.add(url)
                        return out, credit, True
                    out.unlink(missing_ok=True)
        except requests.RequestException:
            return None, "", False
        except Exception as exc:
            print(f"[media] Wikimedia video lookup skipped for '{q}': {exc}")
    return None, "", True


def _fetch_nasa_video(
    query: str,
    media_dir: Path,
    used_urls: set[str] | None = None,
) -> tuple[Path | None, str]:
    """Fetch a 100% free public-domain HD MP4 video clip from NASA Images API (zero API key needed)."""
    used = used_urls if used_urls is not None else set()
    try:
        resp = requests.get(
            "https://images-api.nasa.gov/search",
            headers={"User-Agent": USER_AGENT},
            params={"q": query, "media_type": "video", "page_size": 5},
            timeout=10,
        )
        if resp.status_code != 200:
            return None, ""
        items = ((resp.json().get("collection") or {}).get("items")) or []
        for item in items[:3]:
            href = item.get("href")
            data_list = item.get("data") or [{}]
            title = str(data_list[0].get("title") or query)[:55]
            if not href:
                continue
            a_resp = requests.get(href, headers={"User-Agent": USER_AGENT}, timeout=8)
            if a_resp.status_code != 200:
                continue
            assets = a_resp.json() if isinstance(a_resp.json(), list) else []
            # Prefer ~medium or ~mobile MP4 (fast download, crisp HD, <15 MB)
            mp4s = [u for u in assets if isinstance(u, str) and u.lower().endswith(".mp4") and u not in used]
            ranked = sorted(
                mp4s,
                key=lambda u: (0 if "~medium" in u else (1 if "~small" in u else (2 if "~mobile" in u else 3))),
            )
            for vurl in ranked[:2]:
                # Quick HEAD check so we don't download a 200 MB raw NASA reel
                try:
                    h_resp = requests.head(vurl, headers={"User-Agent": USER_AGENT}, timeout=6, allow_redirects=True)
                    cl = int(h_resp.headers.get("Content-Length") or 0)
                    if cl > 18 * 1024 * 1024:
                        continue
                except Exception:
                    pass
                out = media_dir / f"nasa_{_slug(query)}_{hashlib.md5(vurl.encode()).hexdigest()[:6]}.mp4"
                if _download_file(vurl, out, timeout=22):
                    used.add(vurl)
                    return out, f"NASA Public Domain: {title}"
    except Exception:
        pass
    return None, ""


_WIKIMEDIA_AVAILABLE = True
_NASA_HINT_WORDS = {
    "space", "rocket", "satellite", "planet", "earth", "orbit", "moon", "mars", "sun",
    "astronaut", "nasa", "ocean", "hurricane", "storm", "climate", "atmosphere", "jet",
    "aircraft", "airplane", "flight", "volcano", "glacier", "ice", "star", "galaxy", "solar",
}


def fetch_scene_media(
    scene: dict[str, Any],
    media_dir: Path,
    mock: bool = False,
) -> dict[str, Any]:
    """Return {'type': 'video'|'image', 'path': Path, 'source': str, 'credit': str} for a Short scene."""
    global _WIKIMEDIA_AVAILABLE
    media_dir.mkdir(parents=True, exist_ok=True)
    scene_id = int(scene.get("scene_id", 1))
    query = str(scene.get("visual_query") or "world map documentary")

    # 1. Try real stock video (optional free Pexels/Pixabay keys)
    if not mock:
        vid = _fetch_pexels_video(query, media_dir)
        if vid:
            print(f"[media] Scene {scene_id}: fetched real Pexels B-roll video ({vid.name})")
            return {"type": "video", "path": vid, "source": "pexels_video", "credit": "Pexels"}

        pb = _fetch_pixabay_media(query, media_dir)
        if pb:
            mtype, mpath = pb
            print(f"[media] Scene {scene_id}: fetched real Pixabay {mtype} ({mpath.name})")
            return {"type": mtype, "path": mpath, "source": f"pixabay_{mtype}", "credit": "Pixabay"}

    # 2. Try ZERO-API-KEY real public-domain video footage (NASA for science/space/earth + Wikimedia Commons video!)
    if _WIKIMEDIA_AVAILABLE and not mock:
        q_words = set(query.lower().split())
        if q_words & _NASA_HINT_WORDS:
            nv, ncred = _fetch_nasa_video(query, media_dir)
            if nv:
                print(f"[media] Scene {scene_id}: fetched real NASA HD video ({nv.name})")
                return {"type": "video", "path": nv, "source": "nasa_video", "credit": ncred}

        # Mix real Wikimedia moving video clips on alternating scenes so Shorts have real motion!
        if scene_id in (1, 3, 5):
            wv, wcred, net_ok = _fetch_wikimedia_video(query, media_dir)
            if not net_ok:
                _WIKIMEDIA_AVAILABLE = False
            if wv:
                print(f"[media] Scene {scene_id}: fetched real Wikimedia Commons video ({wv.name})")
                return {"type": "video", "path": wv, "source": "wikimedia_video", "credit": wcred}

    # 3. Try curated English Wikipedia article photos (100% free, zero API key!)
    if _WIKIMEDIA_AVAILABLE:
        wp, credit, net_ok = _fetch_wikipedia_article_photo(query, media_dir, prefer_landscape=False)
        if not net_ok:
            _WIKIMEDIA_AVAILABLE = False
        if wp:
            print(f"[media] Scene {scene_id}: fetched real Wikipedia photo ({wp.name})")
            return {"type": "image", "path": wp, "source": "wikipedia", "credit": credit}

    # 4. Try Wikimedia Commons search (100% free, zero API key!)
    if _WIKIMEDIA_AVAILABLE:
        wiki, credit, net_ok = _fetch_wikimedia_photo(query, media_dir, prefer_landscape=False)
        if not net_ok:
            _WIKIMEDIA_AVAILABLE = False
        if wiki:
            print(f"[media] Scene {scene_id}: fetched real Wikimedia Commons photo ({wiki.name})")
            return {"type": "image", "path": wiki, "source": "wikimedia_commons", "credit": credit}

    fallback = media_dir / f"editorial_bg_{scene_id:02d}.jpg"
    generate_editorial_backdrop(query, scene_id, fallback)
    print(f"[media] Scene {scene_id}: generated editorial documentary studio backdrop ({fallback.name})")
    return {"type": "image", "path": fallback, "source": "editorial_studio", "credit": ""}


def fetch_longform_beat_media(
    query: str,
    beat_idx: int,
    media_dir: Path,
    used_urls: set[str],
    mock: bool = False,
    allow_video: bool = True,
) -> dict[str, Any]:
    """Fetch real moving video footage (Pexels/Pixabay/NASA/Wikimedia) or curated 16:9 Wikipedia photos."""
    global _WIKIMEDIA_AVAILABLE
    media_dir.mkdir(parents=True, exist_ok=True)

    # 1. Mix real moving video clips into documentary beats (~every 2nd/3rd beat) for dynamic motion!
    if allow_video and not mock:
        # Optional free Pexels/Pixabay HD video if configured
        pvid = _fetch_pexels_video(query, media_dir)
        if pvid:
            return {"type": "video", "path": pvid, "source": "pexels_video", "credit": "Pexels"}

        pb = _fetch_pixabay_media(query, media_dir)
        if pb and pb[0] == "video":
            return {"type": "video", "path": pb[1], "source": "pixabay_video", "credit": "Pixabay"}

        # Zero-API-key real public-domain video footage (NASA + Wikimedia Commons video)
        if _WIKIMEDIA_AVAILABLE and (beat_idx % 3 == 1):
            q_words = set(query.lower().split())
            if q_words & _NASA_HINT_WORDS:
                nv, ncred = _fetch_nasa_video(query, media_dir, used_urls=used_urls)
                if nv:
                    return {"type": "video", "path": nv, "source": "nasa_video", "credit": ncred}
            wv, wcred, net_ok = _fetch_wikimedia_video(query, media_dir, used_urls=used_urls, max_size_mb=14.0)
            if not net_ok:
                _WIKIMEDIA_AVAILABLE = False
            if wv:
                return {"type": "video", "path": wv, "source": "wikimedia_video", "credit": wcred}

    # 2. Curated Wikipedia Article photo (100% free, zero API key, highest topic accuracy!)
    if _WIKIMEDIA_AVAILABLE:
        wp, credit, net_ok = _fetch_wikipedia_article_photo(
            query, media_dir, prefer_landscape=True, used_urls=used_urls
        )
        if not net_ok:
            _WIKIMEDIA_AVAILABLE = False
        if wp:
            return {"type": "image", "path": wp, "source": "wikipedia", "credit": credit}

    # 3. Wikimedia Commons high-res landscape documentary photo (100% free, zero API key!)
    if _WIKIMEDIA_AVAILABLE:
        wiki, credit, net_ok = _fetch_wikimedia_photo(
            query, media_dir, prefer_landscape=True, used_urls=used_urls
        )
        if not net_ok:
            _WIKIMEDIA_AVAILABLE = False
        if wiki:
            return {"type": "image", "path": wiki, "source": "wikimedia_commons", "credit": credit}

    # 4. Optional free Pixabay photo if configured
    if not mock:
        pb = _fetch_pixabay_media(query, media_dir)
        if pb and pb[0] == "image":
            return {"type": "image", "path": pb[1], "source": "pixabay_image", "credit": "Pixabay"}

    # 5. Crisp 16:9 editorial documentary backdrop fallback
    fallback = media_dir / f"editorial_16x9_{beat_idx:03d}.jpg"
    generate_editorial_backdrop(query, beat_idx, fallback, width=1920, height=1080)
    return {"type": "image", "path": fallback, "source": "editorial_studio", "credit": ""}


def extract_video_frames(
    video_path: Path,
    fps: int,
    num_frames: int,
    target_w: int = TARGET_W,
    target_h: int = TARGET_H,
) -> list[Image.Image]:
    """Decode a real stock/Wikimedia/NASA video clip cleanly via FFmpeg into cropped RGB frames."""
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
        f"fps={fps},scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h}",
        "-frames:v",
        str(num_frames),
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "pipe:1",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    frame_bytes = target_w * target_h * 3
    try:
        assert proc.stdout is not None
        for _ in range(num_frames):
            raw = proc.stdout.read(frame_bytes)
            if len(raw) < frame_bytes:
                break
            frames.append(Image.frombytes("RGB", (target_w, target_h), raw))
    finally:
        proc.kill()
        proc.wait()
    return frames

