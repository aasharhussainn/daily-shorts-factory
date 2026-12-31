"""Stage 5a — Pixabay-First HD Moving B-Roll Fetcher (24h API Cache, Zero Pexels).

Priority order (100% free tier):
  1. Pixabay Videos API (primary moving HD B-roll source via PIXABAY_API_KEY, cached 24h!)
  2. Wikimedia Commons Video / NASA Public-Domain HD Video (zero-key moving video fallback)
  3. Wikipedia Article Photo / Pixabay Photo / Wikimedia Commons Photo (rare historical fallback)
  4. Modern animated Remotion gradient canvas marker (`type="gradient"`) when offline / --mock
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import time
from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter

from scripts.core.config import REPO_ROOT, env_str

USER_AGENT = "DailyShortsFactory/2.0 (https://github.com/aasharhussainn/daily-shorts-factory; educational)"
TARGET_W, TARGET_H = 1080, 1920

# Pixabay API guideline: cache responses for 24 hours (86,400 seconds)
PIXABAY_CACHE_PATH = REPO_ROOT / "cache" / "pixabay_api_cache.json"
PIXABAY_CACHE_TTL_SEC = 86_400

_PIXABAY_MEM_CACHE: dict[str, dict[str, Any]] | None = None
_WIKIMEDIA_AVAILABLE = True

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

_NASA_HINT_WORDS = {
    "space", "rocket", "satellite", "planet", "earth", "orbit", "moon", "mars", "sun",
    "astronaut", "nasa", "ocean", "hurricane", "storm", "climate", "atmosphere", "jet",
    "aircraft", "airplane", "flight", "volcano", "glacier", "ice", "star", "galaxy", "solar",
}

_DEFAULT_TRANSITIONS = ["zoom_cut", "whip_pan", "slide_left", "flash_cut", "scale_pop"]


def _slug(text: str) -> str:
    h = hashlib.md5(text.encode("utf-8")).hexdigest()[:8]
    clean = "".join(c if c.isalnum() else "_" for c in text.lower())[:28].strip("_")
    return f"{clean}_{h}"


def _download_file(url: str, dest: Path, timeout: int = 30) -> bool:
    try:
        headers = {"User-Agent": USER_AGENT}
        with requests.get(url, headers=headers, stream=True, timeout=timeout) as r:
            if r.status_code != 200:
                return False
            with dest.open("wb") as fh:
                for chunk in r.iter_content(chunk_size=65536):
                    if chunk:
                        fh.write(chunk)
        return dest.exists() and dest.stat().st_size > 10_000
    except Exception:
        return False


# ---------------------------------------------------------------------------
# 24-Hour Persistent Pixabay API Response Cache
# ---------------------------------------------------------------------------
def _load_pixabay_cache() -> dict[str, dict[str, Any]]:
    global _PIXABAY_MEM_CACHE
    if _PIXABAY_MEM_CACHE is not None:
        return _PIXABAY_MEM_CACHE
    cache: dict[str, dict[str, Any]] = {}
    if PIXABAY_CACHE_PATH.exists():
        try:
            raw = json.loads(PIXABAY_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                now = time.time()
                cache = {
                    k: v
                    for k, v in raw.items()
                    if isinstance(v, dict) and (now - float(v.get("ts", 0))) < PIXABAY_CACHE_TTL_SEC
                }
        except Exception:
            cache = {}
    _PIXABAY_MEM_CACHE = cache
    return cache


def _save_pixabay_cache(cache: dict[str, dict[str, Any]]) -> None:
    try:
        PIXABAY_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        now = time.time()
        pruned = {
            k: v
            for k, v in cache.items()
            if isinstance(v, dict) and (now - float(v.get("ts", 0))) < PIXABAY_CACHE_TTL_SEC
        }
        PIXABAY_CACHE_PATH.write_text(json.dumps(pruned, indent=2), encoding="utf-8")
    except Exception as exc:
        print(f"[media] Non-fatal Pixabay cache write warning: {exc}")


def _query_pixabay_videos_cached(query: str, per_page: int = 10) -> list[dict[str, Any]]:
    """Query Pixabay Videos API with strict 24-hour disk+memory response caching."""
    api_key = env_str("PIXABAY_API_KEY")
    if not api_key:
        return []
    clean_q = " ".join(query.strip().lower().split())[:95]
    if not clean_q:
        return []

    cache = _load_pixabay_cache()
    key = f"video:{clean_q}:{per_page}"
    now = time.time()
    entry = cache.get(key)
    if entry and (now - float(entry.get("ts", 0))) < PIXABAY_CACHE_TTL_SEC:
        return list(entry.get("hits") or [])

    try:
        resp = requests.get(
            "https://pixabay.com/api/videos/",
            params={
                "key": api_key,
                "q": clean_q,
                "per_page": per_page,
                "safesearch": "true",
            },
            timeout=15,
        )
        if resp.status_code == 200:
            hits = list(resp.json().get("hits") or [])
            cache[key] = {"ts": now, "hits": hits}
            _save_pixabay_cache(cache)
            return hits
        print(f"[media] Pixabay video search HTTP {resp.status_code} for '{clean_q}'")
    except Exception as exc:
        print(f"[media] Pixabay video search error for '{clean_q}': {exc}")
    return []


def _query_pixabay_photos_cached(query: str, per_page: int = 6) -> list[dict[str, Any]]:
    """Query Pixabay Photos API with strict 24-hour disk+memory response caching."""
    api_key = env_str("PIXABAY_API_KEY")
    if not api_key:
        return []
    clean_q = " ".join(query.strip().lower().split())[:95]
    if not clean_q:
        return []

    cache = _load_pixabay_cache()
    key = f"photo:{clean_q}:{per_page}"
    now = time.time()
    entry = cache.get(key)
    if entry and (now - float(entry.get("ts", 0))) < PIXABAY_CACHE_TTL_SEC:
        return list(entry.get("hits") or [])

    try:
        resp = requests.get(
            "https://pixabay.com/api/",
            params={
                "key": api_key,
                "q": clean_q,
                "image_type": "photo",
                "per_page": per_page,
                "safesearch": "true",
            },
            timeout=15,
        )
        if resp.status_code == 200:
            hits = list(resp.json().get("hits") or [])
            cache[key] = {"ts": now, "hits": hits}
            _save_pixabay_cache(cache)
            return hits
    except Exception as exc:
        print(f"[media] Pixabay photo search error for '{clean_q}': {exc}")
    return []


def _pick_pixabay_video_url(hit: dict[str, Any], prefer_hd: bool = True) -> tuple[str | None, float]:
    """Select the cleanest HD MP4 URL and duration from a Pixabay video hit."""
    vids = hit.get("videos") or {}
    order = ("large", "medium", "small") if prefer_hd else ("medium", "large", "small")
    for tier in order:
        cand = vids.get(tier) or {}
        url = cand.get("url")
        if url:
            size_bytes = int(cand.get("size") or 0)
            # Guard against gigantic 4K/raw clips slowing down CI downloads (>45 MB -> step down to medium)
            if tier == "large" and size_bytes > 45 * 1024 * 1024 and (vids.get("medium") or {}).get("url"):
                continue
            dur = float(hit.get("duration") or 10.0)
            return str(url), dur
    return None, 0.0


def _fetch_pixabay_video_clip(
    query: str,
    media_dir: Path,
    used_urls: set[str] | None = None,
) -> tuple[Path | None, float, str, str]:
    """Download a Pixabay HD moving video clip matching query. Returns (path, duration, credit, url)."""
    used = used_urls if used_urls is not None else set()
    tokens = [t for t in query.strip().split() if len(t) > 2]
    q_attempts = [query]
    if len(tokens) > 2:
        q_attempts.append(" ".join(tokens[:2]))
        q_attempts.append(" ".join(tokens[-2:]))

    seen_q: set[str] = set()
    for q in q_attempts:
        ql = q.lower().strip()
        if not ql or ql in seen_q:
            continue
        seen_q.add(ql)
        hits = _query_pixabay_videos_cached(q, per_page=10)
        for hit in hits:
            url, dur = _pick_pixabay_video_url(hit, prefer_hd=True)
            if not url or url in used:
                continue
            out = media_dir / f"pixabay_{_slug(q)}_{hashlib.md5(url.encode()).hexdigest()[:6]}.mp4"
            if out.exists() and out.stat().st_size > 10_000:
                used.add(url)
                user_name = str(hit.get("user") or "Pixabay Creator")
                return out, dur, f"Pixabay Video: {user_name}", url
            if _download_file(url, out, timeout=35):
                used.add(url)
                user_name = str(hit.get("user") or "Pixabay Creator")
                return out, dur, f"Pixabay Video: {user_name}", url
    return None, 0.0, "", ""


def _fetch_pixabay_photo(
    query: str,
    media_dir: Path,
    used_urls: set[str] | None = None,
) -> tuple[Path | None, str]:
    used = used_urls if used_urls is not None else set()
    hits = _query_pixabay_photos_cached(query, per_page=6)
    for hit in hits:
        url = str(hit.get("largeImageURL") or "")
        if not url or url in used:
            continue
        out = media_dir / f"pixabay_img_{_slug(query)}_{hashlib.md5(url.encode()).hexdigest()[:6]}.jpg"
        if _download_file(url, out, timeout=20):
            used.add(url)
            user_name = str(hit.get("user") or "Pixabay Creator")
            return out, f"Pixabay Photo: {user_name}"
    return None, ""


# ---------------------------------------------------------------------------
# FFmpeg Trimmer & Hero Frame Extractor for Remotion / Thumbnails
# ---------------------------------------------------------------------------
def _probe_video_duration(video_path: Path) -> float:
    try:
        res = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode == 0 and res.stdout.strip():
            return max(0.5, float(res.stdout.strip()))
    except Exception:
        pass
    return 6.0


def trim_video_clip_for_remotion(
    src_path: Path,
    out_mp4: Path,
    duration_sec: float = 3.5,
    start_offset: float = 0.0,
    target_w: int = TARGET_W,
    target_h: int = TARGET_H,
) -> Path | None:
    """Trim & normalize any video clip into a crisp, frame-accurate 30fps H.264 MP4 for Remotion <OffthreadVideo>."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    dur = max(1.0, float(duration_sec))
    src_dur = _probe_video_duration(src_path)
    safe_offset = max(0.0, min(float(start_offset), max(0.0, src_dur - 1.0)))

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
    ]
    # Loop seamlessly if source clip is shorter than target cut duration
    if src_dur - safe_offset < dur:
        cmd += ["-stream_loop", "-1"]
    cmd += [
        "-ss",
        f"{safe_offset:.2f}",
        "-i",
        str(src_path),
        "-t",
        f"{dur:.3f}",
        "-vf",
        f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h},fps=30",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "22",
        "-pix_fmt",
        "yuv420p",
        "-an",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode == 0 and out_mp4.exists() and out_mp4.stat().st_size > 8_000:
        return out_mp4
    return None


def extract_hero_frame_from_video(video_path: Path, out_jpg: Path, at_sec: float = 0.8) -> Path | None:
    """Extract one sharp JPEG hero frame from an HD video clip for cover.jpg / thumbnail.jpg."""
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    dur = _probe_video_duration(video_path)
    ts = max(0.1, min(at_sec, max(0.1, dur * 0.35)))
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{ts:.2f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(out_jpg),
    ]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode == 0 and out_jpg.exists() and out_jpg.stat().st_size > 5_000:
        return out_jpg
    return None


# ---------------------------------------------------------------------------
# Free Zero-Key Fallbacks (Wikimedia Commons Video/Photo, Wikipedia, NASA)
# ---------------------------------------------------------------------------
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
    used = used_urls if used_urls is not None else set()
    try:
        s_resp = requests.get(
            "https://en.wikipedia.org/w/api.php",
            headers={"User-Agent": USER_AGENT},
            params={"action": "query", "format": "json", "list": "search", "srsearch": query, "srlimit": 4},
            timeout=10,
        )
        if s_resp.status_code != 200:
            return None, "", True
        hits = (s_resp.json().get("query") or {}).get("search") or []
        if not hits:
            return None, "", True
        titles = [h["title"] for h in hits if h.get("title")]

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


def _fetch_wikimedia_video(
    query: str,
    media_dir: Path,
    used_urls: set[str] | None = None,
    max_size_mb: float = 16.0,
) -> tuple[Path | None, str, bool]:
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
                if w < 420 or h < 240 or size < 150_000 or size > int(max_size_mb * 1024 * 1024):
                    continue
                ext = ".mp4" if "mp4" in mime or low.endswith(".mp4") else (".webm" if "webm" in mime or low.endswith(".webm") else ".ogv")
                clean_name = title.replace("File:", "")[:60]
                candidates.append((w * h, url, ext, f"Wikimedia Video: {clean_name}"))

            candidates.sort(key=lambda x: x[0], reverse=True)
            for _, url, ext, credit in candidates[:2]:
                out = media_dir / f"wikivid_{_slug(q)}_{hashlib.md5(url.encode()).hexdigest()[:6]}{ext}"
                if _download_file(url, out, timeout=22):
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
            mp4s = [u for u in assets if isinstance(u, str) and u.lower().endswith(".mp4") and u not in used]
            ranked = sorted(
                mp4s,
                key=lambda u: (0 if "~medium" in u else (1 if "~small" in u else (2 if "~mobile" in u else 3))),
            )
            for vurl in ranked[:2]:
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


def generate_editorial_backdrop(
    query: str,
    scene_id: int,
    out_path: Path,
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Create a richly textured dark editorial backdrop for fallback thumbnails/stills."""
    seed = int(hashlib.md5(f"{query}_{scene_id}".encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)

    palettes = [
        ((14, 19, 30), (34, 52, 78), (255, 214, 10)),
        ((20, 17, 26), (56, 39, 72), (56, 189, 248)),
        ((15, 24, 22), (32, 64, 54), (34, 197, 94)),
        ((24, 19, 16), (68, 48, 34), (249, 115, 22)),
    ]
    c_dark, c_mid, c_accent = palettes[(scene_id - 1) % len(palettes)]

    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    cx = width * (0.35 + 0.3 * ((seed % 100) / 100.0))
    cy = height * (0.28 + 0.25 * (((seed // 100) % 100) / 100.0))
    dist = np.sqrt(((xx - cx) / (width * 0.85)) ** 2 + ((yy - cy) / (height * 0.65)) ** 2)
    glow = np.clip(1.0 - dist, 0.0, 1.0) ** 1.7

    img_arr = np.zeros((height, width, 3), dtype=np.float32)
    for ch in range(3):
        img_arr[:, :, ch] = c_dark[ch] + (c_mid[ch] - c_dark[ch]) * glow

    grain = rng.normal(0.0, 4.0, size=(height, width, 1)).astype(np.float32)
    img_arr = np.clip(img_arr + grain, 0, 255).astype(np.uint8)
    img = Image.fromarray(img_arr, mode="RGB")

    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for gx in range(0, width, 80):
        draw.line([(gx, 0), (gx, height)], fill=(255, 255, 255, 13), width=1)
    for gy in range(0, height, 80):
        draw.line([(0, gy), (width, gy)], fill=(255, 255, 255, 13), width=1)

    rx, ry = int(cx), int(cy)
    for radius in (180, 320, 480):
        draw.ellipse(
            [rx - radius, ry - radius, rx + radius, ry + radius],
            outline=(c_accent[0], c_accent[1], c_accent[2], 24),
            width=2,
        )

    bokeh = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(bokeh)
    for _ in range(8):
        bx = int(rng.integers(80, max(81, width - 80)))
        by = int(rng.integers(120, max(121, height - 120)))
        br = int(rng.integers(40, 130))
        bdraw.ellipse([bx - br, by - br, bx + br, by + br], fill=(c_accent[0], c_accent[1], c_accent[2], 18))
    bokeh = bokeh.filter(ImageFilter.GaussianBlur(radius=30))

    combined = Image.alpha_composite(img.convert("RGBA"), bokeh)
    combined = Image.alpha_composite(combined, overlay).convert("RGB")
    combined.save(out_path, quality=92)
    return out_path


# ---------------------------------------------------------------------------
# Multi-Cut Moving HD B-Roll Planner for Remotion (2–4s cuts per scene!)
# ---------------------------------------------------------------------------
def fetch_scene_video_cuts(
    queries: list[str],
    duration_sec: float,
    media_dir: Path,
    used_urls: set[str] | None = None,
    target_w: int = TARGET_W,
    target_h: int = TARGET_H,
    cut_len_range: tuple[float, float] = (2.2, 3.8),
    transition_hint: str | None = None,
    tag_prefix: str = "s1",
    mock: bool = False,
) -> list[dict[str, Any]]:
    """Fetch fast 2–4 second moving HD B-roll cuts (Pixabay primary -> Wikimedia/NASA video -> photo -> gradient).

    Returns list of cut dicts:
      {'type': 'video'|'image'|'gradient', 'path': str, 'source': str, 'credit': str,
       'dur_sec': float, 'trim_start_sec': float, 'transition': str}
    """
    global _WIKIMEDIA_AVAILABLE
    media_dir.mkdir(parents=True, exist_ok=True)
    used = used_urls if used_urls is not None else set()

    clean_queries = [str(q).strip() for q in queries if str(q).strip()] or ["world map city timelapse"]
    target_cut = (cut_len_range[0] + cut_len_range[1]) / 2.0
    n_cuts = max(1, min(6, int(round(duration_sec / max(1.8, target_cut)))))
    each_dur = max(1.8, duration_sec / n_cuts)

    prefer_landscape = target_w >= target_h
    cuts: list[dict[str, Any]] = []
    last_raw_vid: tuple[Path, float, str] | None = None

    for ci in range(n_cuts):
        q = clean_queries[ci % len(clean_queries)]
        trans = (
            transition_hint
            if (ci == 0 and transition_hint in _DEFAULT_TRANSITIONS)
            else _DEFAULT_TRANSITIONS[(ci + len(tag_prefix)) % len(_DEFAULT_TRANSITIONS)]
        )
        cut_out = media_dir / f"{tag_prefix}_cut{ci + 1:02d}.mp4"

        if not mock:
            # 1. PRIMARY: Pixabay HD Moving Video (cached 24h!)
            raw_path, raw_dur, credit, _ = _fetch_pixabay_video_clip(q, media_dir, used_urls=used)
            if raw_path:
                last_raw_vid = (raw_path, raw_dur, credit)
                trimmed = trim_video_clip_for_remotion(
                    raw_path, cut_out, duration_sec=each_dur + 0.35, start_offset=0.2, target_w=target_w, target_h=target_h
                )
                if trimmed:
                    cuts.append(
                        {
                            "type": "video",
                            "path": str(trimmed),
                            "source": "pixabay_video",
                            "credit": credit,
                            "dur_sec": round(each_dur, 3),
                            "trim_start_sec": 0.0,
                            "transition": trans,
                        }
                    )
                    continue

            # If query had only 1 Pixabay video and it's long, grab a fresh time slice from it
            if last_raw_vid and last_raw_vid[1] >= each_dur * 2.2:
                raw_path, raw_dur, credit = last_raw_vid
                offset = min(max(0.5, raw_dur - each_dur - 0.5), ci * each_dur * 0.9 + 1.0)
                trimmed = trim_video_clip_for_remotion(
                    raw_path, cut_out, duration_sec=each_dur + 0.35, start_offset=offset, target_w=target_w, target_h=target_h
                )
                if trimmed:
                    cuts.append(
                        {
                            "type": "video",
                            "path": str(trimmed),
                            "source": "pixabay_video_slice",
                            "credit": credit,
                            "dur_sec": round(each_dur, 3),
                            "trim_start_sec": 0.0,
                            "transition": trans,
                        }
                    )
                    continue

            # 2. SECONDARY: NASA Public-Domain HD video / Wikimedia Commons video
            if _WIKIMEDIA_AVAILABLE:
                if set(q.lower().split()) & _NASA_HINT_WORDS:
                    nv, ncred = _fetch_nasa_video(q, media_dir, used_urls=used)
                    if nv:
                        trimmed = trim_video_clip_for_remotion(
                            nv, cut_out, duration_sec=each_dur + 0.35, start_offset=0.5, target_w=target_w, target_h=target_h
                        )
                        if trimmed:
                            cuts.append(
                                {
                                    "type": "video",
                                    "path": str(trimmed),
                                    "source": "nasa_video",
                                    "credit": ncred,
                                    "dur_sec": round(each_dur, 3),
                                    "trim_start_sec": 0.0,
                                    "transition": trans,
                                }
                            )
                            continue

                wv, wcred, net_ok = _fetch_wikimedia_video(q, media_dir, used_urls=used, max_size_mb=15.0)
                if not net_ok:
                    _WIKIMEDIA_AVAILABLE = False
                if wv:
                    trimmed = trim_video_clip_for_remotion(
                        wv, cut_out, duration_sec=each_dur + 0.35, start_offset=0.2, target_w=target_w, target_h=target_h
                    )
                    if trimmed:
                        cuts.append(
                            {
                                "type": "video",
                                "path": str(trimmed),
                                "source": "wikimedia_video",
                                "credit": wcred,
                                "dur_sec": round(each_dur, 3),
                                "trim_start_sec": 0.0,
                                "transition": trans,
                            }
                        )
                        continue

        # 3. HISTORICAL/NICHE FALLBACK: Wikipedia photo -> Pixabay photo -> Wikimedia photo
        if _WIKIMEDIA_AVAILABLE:
            wp, credit, net_ok = _fetch_wikipedia_article_photo(
                q, media_dir, prefer_landscape=prefer_landscape, used_urls=used
            )
            if not net_ok:
                _WIKIMEDIA_AVAILABLE = False
            if wp:
                cuts.append(
                    {
                        "type": "image",
                        "path": str(wp),
                        "source": "wikipedia",
                        "credit": credit,
                        "dur_sec": round(each_dur, 3),
                        "trim_start_sec": 0.0,
                        "transition": trans,
                    }
                )
                continue

        if not mock:
            pb_img, pb_cred = _fetch_pixabay_photo(q, media_dir, used_urls=used)
            if pb_img:
                cuts.append(
                    {
                        "type": "image",
                        "path": str(pb_img),
                        "source": "pixabay_image",
                        "credit": pb_cred,
                        "dur_sec": round(each_dur, 3),
                        "trim_start_sec": 0.0,
                        "transition": trans,
                    }
                )
                continue

        if _WIKIMEDIA_AVAILABLE:
            wiki, credit, net_ok = _fetch_wikimedia_photo(
                q, media_dir, prefer_landscape=prefer_landscape, used_urls=used
            )
            if not net_ok:
                _WIKIMEDIA_AVAILABLE = False
            if wiki:
                cuts.append(
                    {
                        "type": "image",
                        "path": str(wiki),
                        "source": "wikimedia_commons",
                        "credit": credit,
                        "dur_sec": round(each_dur, 3),
                        "trim_start_sec": 0.0,
                        "transition": trans,
                    }
                )
                continue

        # 4. Offline / mock animated Remotion gradient canvas
        cuts.append(
            {
                "type": "gradient",
                "path": "",
                "source": "remotion_gradient",
                "credit": "",
                "dur_sec": round(each_dur, 3),
                "trim_start_sec": 0.0,
                "transition": trans,
            }
        )

    return cuts


# ---------------------------------------------------------------------------
# Backward-Compatible Single-Asset Fetchers (Pixabay-First, Zero Pexels)
# ---------------------------------------------------------------------------
def fetch_scene_media(
    scene: dict[str, Any],
    media_dir: Path,
    mock: bool = False,
) -> dict[str, Any]:
    global _WIKIMEDIA_AVAILABLE
    media_dir.mkdir(parents=True, exist_ok=True)
    scene_id = int(scene.get("scene_id", 1))
    query = str(scene.get("visual_query") or "world map city timelapse")

    if not mock:
        raw_p, _, cred, _ = _fetch_pixabay_video_clip(query, media_dir)
        if raw_p:
            print(f"[media] Scene {scene_id}: fetched Pixabay HD video ({raw_p.name})")
            return {"type": "video", "path": raw_p, "source": "pixabay_video", "credit": cred}

        if _WIKIMEDIA_AVAILABLE:
            if set(query.lower().split()) & _NASA_HINT_WORDS:
                nv, ncred = _fetch_nasa_video(query, media_dir)
                if nv:
                    return {"type": "video", "path": nv, "source": "nasa_video", "credit": ncred}
            wv, wcred, net_ok = _fetch_wikimedia_video(query, media_dir)
            if not net_ok:
                _WIKIMEDIA_AVAILABLE = False
            if wv:
                return {"type": "video", "path": wv, "source": "wikimedia_video", "credit": wcred}

    if _WIKIMEDIA_AVAILABLE:
        wp, credit, net_ok = _fetch_wikipedia_article_photo(query, media_dir, prefer_landscape=False)
        if not net_ok:
            _WIKIMEDIA_AVAILABLE = False
        if wp:
            return {"type": "image", "path": wp, "source": "wikipedia", "credit": credit}

    if not mock:
        pb_img, pb_cred = _fetch_pixabay_photo(query, media_dir)
        if pb_img:
            return {"type": "image", "path": pb_img, "source": "pixabay_image", "credit": pb_cred}

    if _WIKIMEDIA_AVAILABLE:
        wiki, credit, net_ok = _fetch_wikimedia_photo(query, media_dir, prefer_landscape=False)
        if not net_ok:
            _WIKIMEDIA_AVAILABLE = False
        if wiki:
            return {"type": "image", "path": wiki, "source": "wikimedia_commons", "credit": credit}

    fallback = media_dir / f"editorial_bg_{scene_id:02d}.jpg"
    generate_editorial_backdrop(query, scene_id, fallback)
    return {"type": "image", "path": fallback, "source": "editorial_studio", "credit": ""}


def fetch_longform_beat_media(
    query: str,
    beat_idx: int,
    media_dir: Path,
    used_urls: set[str],
    mock: bool = False,
    allow_video: bool = True,
) -> dict[str, Any]:
    global _WIKIMEDIA_AVAILABLE
    media_dir.mkdir(parents=True, exist_ok=True)

    if allow_video and not mock:
        raw_p, _, cred, _ = _fetch_pixabay_video_clip(query, media_dir, used_urls=used_urls)
        if raw_p:
            return {"type": "video", "path": raw_p, "source": "pixabay_video", "credit": cred}

        if _WIKIMEDIA_AVAILABLE and (beat_idx % 2 == 0):
            if set(query.lower().split()) & _NASA_HINT_WORDS:
                nv, ncred = _fetch_nasa_video(query, media_dir, used_urls=used_urls)
                if nv:
                    return {"type": "video", "path": nv, "source": "nasa_video", "credit": ncred}
            wv, wcred, net_ok = _fetch_wikimedia_video(query, media_dir, used_urls=used_urls, max_size_mb=15.0)
            if not net_ok:
                _WIKIMEDIA_AVAILABLE = False
            if wv:
                return {"type": "video", "path": wv, "source": "wikimedia_video", "credit": wcred}

    if _WIKIMEDIA_AVAILABLE:
        wp, credit, net_ok = _fetch_wikipedia_article_photo(
            query, media_dir, prefer_landscape=True, used_urls=used_urls
        )
        if not net_ok:
            _WIKIMEDIA_AVAILABLE = False
        if wp:
            return {"type": "image", "path": wp, "source": "wikipedia", "credit": credit}

    if not mock:
        pb_img, pb_cred = _fetch_pixabay_photo(query, media_dir, used_urls=used_urls)
        if pb_img:
            return {"type": "image", "path": pb_img, "source": "pixabay_image", "credit": pb_cred}

    if _WIKIMEDIA_AVAILABLE:
        wiki, credit, net_ok = _fetch_wikimedia_photo(
            query, media_dir, prefer_landscape=True, used_urls=used_urls
        )
        if not net_ok:
            _WIKIMEDIA_AVAILABLE = False
        if wiki:
            return {"type": "image", "path": wiki, "source": "wikimedia_commons", "credit": credit}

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
    """Decode a real video clip cleanly via FFmpeg into cropped RGB frames."""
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
