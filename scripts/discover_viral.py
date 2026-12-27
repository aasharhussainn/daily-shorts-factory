"""Stage 1 — Viral Discovery (20–24 Trending Educational/Storytelling Shorts & Reels).

Reads state/performance_memory.json to bias 80% of search queries toward winning
sub-niches while reserving 20% for exploration variety.
Supports YouTube Data API v3 Shorts search (100% free default) + optional Apify
Instagram Reels Scraper when APIFY_TOKEN is provided.
"""

from __future__ import annotations

import argparse
import math
import random
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from scripts.core.config import env_str, get_day_dir, now_utc
from scripts.core.google_auth import build_youtube_service, has_google_oauth_config
from scripts.core.state_store import load_performance_memory, write_json

SUBNICHE_QUERIES: dict[str, list[str]] = {
    "everyday_science": [
        "why does this happen explained shorts",
        "mind blowing everyday science facts shorts",
        "science mystery explained simply shorts",
    ],
    "psychology_mind": [
        "human psychology tricks explained shorts",
        "dark psychology cognitive bias explained shorts",
        "why your brain does this shorts",
    ],
    "hidden_history": [
        "crazy forgotten history facts explained shorts",
        "weird history mystery solved shorts",
        "secret history story explained shorts",
    ],
    "geopolitics_world": [
        "geography geopolitics explained map shorts",
        "why this border exists explained shorts",
        "crazy country facts explained shorts",
    ],
    "mysteries_explained": [
        "real life mystery solved science shorts",
        "unbelievable true story explained shorts",
        "strange phenomenon explained shorts",
    ],
    "money_economics": [
        "how companies trick you economics shorts",
        "hidden business secret explained shorts",
        "why things cost so much explained shorts",
    ],
}


def _parse_iso8601_duration(duration_str: str) -> int:
    """Convert ISO-8601 duration like PT42S or PT1M2S to seconds."""
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", duration_str or "")
    if not m:
        return 0
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2) or 0)
    seconds = int(m.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


def _engagement_score(views: int, likes: int, comments: int, age_hours: float) -> float:
    age_h = max(age_hours, 1.0)
    velocity = views / age_h
    like_ratio = likes / max(views, 1)
    comment_ratio = comments / max(views, 1)
    score = (
        math.log10(max(views, 10)) * 22.0
        + math.log10(max(velocity, 1.0)) * 18.0
        + (like_ratio * 600.0)
        + (comment_ratio * 2500.0)
    )
    return round(score, 2)


def _choose_queries(memory: dict[str, Any]) -> list[tuple[str, str]]:
    """Select 4 queries: 80% biased to top_topics, 20% exploration variety."""
    all_niches = list(SUBNICHE_QUERIES.keys())
    top_niches = [n for n in memory.get("top_topics", []) if n in SUBNICHE_QUERIES]
    if not top_niches:
        top_niches = ["everyday_science", "psychology_mind", "geopolitics_world"]

    explore_pool = [n for n in all_niches if n not in top_niches] or all_niches
    chosen_niches = list(top_niches[:3]) + [random.choice(explore_pool)]

    queries: list[tuple[str, str]] = []
    for niche in chosen_niches:
        q = random.choice(SUBNICHE_QUERIES[niche])
        queries.append((niche, q))
    return queries


def _fetch_youtube_candidates(memory: dict[str, Any], target_count: int = 24) -> list[dict[str, Any]]:
    yt = build_youtube_service(use_api_key_if_no_oauth=True)
    queries = _choose_queries(memory)
    published_after = (now_utc() - timedelta(days=45)).strftime("%Y-%m-%dT%H:%M:%SZ")

    found_ids: list[tuple[str, str]] = []
    seen: set[str] = set()
    per_query = max(6, math.ceil(target_count / len(queries)) + 2)

    for niche, query in queries:
        try:
            res = (
                yt.search()
                .list(
                    part="id",
                    q=query,
                    type="video",
                    videoDuration="short",
                    relevanceLanguage="en",
                    order="viewCount",
                    publishedAfter=published_after,
                    maxResults=min(per_query, 15),
                )
                .execute()
            )
            for item in res.get("items", []):
                vid = item.get("id", {}).get("videoId")
                if vid and vid not in seen:
                    seen.add(vid)
                    found_ids.append((vid, niche))
        except Exception as exc:
            print(f"[stage-1] YouTube search failed for '{query}': {exc}")

    if not found_ids:
        return []

    niche_by_id = dict(found_ids)
    id_list = [vid for vid, _ in found_ids[:36]]
    candidates: list[dict[str, Any]] = []
    now = now_utc()

    for i in range(0, len(id_list), 50):
        batch = id_list[i : i + 50]
        details = (
            yt.videos()
            .list(part="snippet,statistics,contentDetails", id=",".join(batch))
            .execute()
        )
        for item in details.get("items", []):
            vid = item["id"]
            snippet = item.get("snippet", {})
            stats = item.get("statistics", {})
            dur_s = _parse_iso8601_duration(item.get("contentDetails", {}).get("duration", ""))
            # Keep true Shorts (15s to 65s)
            if dur_s < 15 or dur_s > 65:
                continue
            views = int(stats.get("viewCount", 0))
            likes = int(stats.get("likeCount", 0))
            comments = int(stats.get("commentCount", 0))
            pub_str = snippet.get("publishedAt", "")
            try:
                pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                age_hours = max((now - pub_dt).total_seconds() / 3600.0, 1.0)
            except Exception:
                age_hours = 168.0

            candidates.append(
                {
                    "id": vid,
                    "source": "youtube_shorts",
                    "url": f"https://www.youtube.com/shorts/{vid}",
                    "title": snippet.get("title", ""),
                    "channel": snippet.get("channelTitle", ""),
                    "description": (snippet.get("description") or "")[:500],
                    "sub_niche": niche_by_id.get(vid, "everyday_science"),
                    "published_at": pub_str,
                    "age_hours": round(age_hours, 1),
                    "views": views,
                    "likes": likes,
                    "comments": comments,
                    "duration_sec": dur_s,
                    "engagement_score": _engagement_score(views, likes, comments, age_hours),
                }
            )

    candidates.sort(key=lambda x: x["engagement_score"], reverse=True)
    return candidates[:target_count]


def _fetch_apify_reels_optional(limit: int = 6) -> list[dict[str, Any]]:
    token = env_str("APIFY_TOKEN")
    if not token:
        return []
    print("[stage-1] APIFY_TOKEN detected: querying Apify Instagram Reels Scraper...")
    url = (
        "https://api.apify.com/v2/acts/apify~instagram-reel-scraper/"
        f"run-sync-get-dataset-items?token={token}&timeout=60"
    )
    payload = {
        "username": ["nasdaily", "voxdotcom", "johnny.harris"],
        "resultsLimit": limit,
    }
    try:
        resp = requests.post(url, json=payload, timeout=75)
        if resp.status_code not in (200, 201):
            print(f"[stage-1] Apify returned HTTP {resp.status_code}; skipping IG Reels.")
            return []
        items = resp.json()
        out: list[dict[str, Any]] = []
        for idx, it in enumerate(items[:limit]):
            views = int(it.get("videoPlayCount") or it.get("videoViewCount") or 50000)
            likes = int(it.get("likesCount") or 2000)
            comments = int(it.get("commentsCount") or 80)
            dur = int(float(it.get("videoDuration") or 38))
            out.append(
                {
                    "id": str(it.get("shortCode") or f"ig_{idx}"),
                    "source": "instagram_reels",
                    "url": str(it.get("url") or ""),
                    "title": (it.get("caption") or "Instagram Educational Reel")[:120],
                    "channel": str(it.get("ownerUsername") or "ig_creator"),
                    "description": (it.get("caption") or "")[:500],
                    "sub_niche": "everyday_science",
                    "published_at": str(it.get("timestamp") or now_utc().isoformat()),
                    "age_hours": 72.0,
                    "views": views,
                    "likes": likes,
                    "comments": comments,
                    "duration_sec": dur,
                    "engagement_score": _engagement_score(views, likes, comments, 72.0),
                }
            )
        return out
    except Exception as exc:
        print(f"[stage-1] Optional Apify scrape failed gracefully: {exc}")
        return []


def _mock_candidates() -> list[dict[str, Any]]:
    topics = [
        ("Why Supermarket Milk Is ALWAYS In The Back Corner", "psychology_mind", 1920000, 142000, 3800, 38, 42),
        ("Why Airplane Seats Never Match The Windows", "everyday_science", 1540000, 118000, 2900, 36, 55),
        ("The Tiny Island That Splits Two Countries Every 6 Months", "geopolitics_world", 1310000, 105000, 2400, 41, 68),
        ("Why You Can Never Remember Your Own Dreams", "psychology_mind", 980000, 74000, 1900, 35, 90),
        ("The Real Reason Traffic Jams Start Out Of Nowhere", "everyday_science", 860000, 62000, 1400, 39, 110),
        ("How One Spelling Mistake Cost NASA 125 Million Dollars", "hidden_history", 810000, 69000, 1700, 40, 120),
        ("Why Hotel Mirrors Are Always Placed Near The Door", "psychology_mind", 740000, 51000, 1150, 34, 140),
        ("Why Almost Every Country Flag Avoids The Color Purple", "hidden_history", 690000, 58000, 1300, 37, 160),
        ("The Optical Illusion Hidden Inside Every Speed Bump", "everyday_science", 620000, 44000, 980, 33, 180),
        ("Why Shipping Containers Changed The Entire World Economy", "money_economics", 590000, 41000, 820, 43, 210),
        ("Why Your Phone Battery Drops Faster In Cold Weather", "everyday_science", 540000, 39000, 790, 35, 220),
        ("The Village Where Nobody Locks Their Doors For 400 Years", "mysteries_explained", 510000, 36000, 880, 41, 240),
        ("Why Restaurant Menus Never Put Currency Signs Next To Prices", "money_economics", 480000, 35000, 710, 36, 260),
        ("Why Fast Food Logos Are Almost Always Red And Yellow", "psychology_mind", 460000, 31000, 650, 34, 280),
        ("The Ocean Point Furthest From Any Human Being On Earth", "geopolitics_world", 430000, 34000, 910, 42, 300),
        ("Why We Feel Like Falling Right Before We Sleep", "everyday_science", 410000, 29000, 610, 32, 310),
        ("How A Paperclip Helped People Survive World War 2", "hidden_history", 390000, 33000, 740, 44, 330),
        ("Why Time Feels Faster Every Year You Grow Older", "psychology_mind", 370000, 28000, 620, 39, 340),
        ("Why Elevators Have Mirrors Inside Them", "psychology_mind", 350000, 25000, 520, 33, 360),
        ("Why Antarctica Belongs To No Country On Earth", "geopolitics_world", 330000, 24000, 490, 40, 380),
        ("The Hidden Reason Popcorn Pops At Exact Temperatures", "everyday_science", 310000, 21000, 430, 34, 400),
        ("Why Airline Tickets Change Price Within Minutes", "money_economics", 295000, 19500, 410, 38, 420),
    ]
    out: list[dict[str, Any]] = []
    for idx, (title, niche, views, likes, comments, dur, age_h) in enumerate(topics, start=1):
        out.append(
            {
                "id": f"MOCK_SHORT_{idx:02d}",
                "source": "youtube_shorts",
                "url": f"https://www.youtube.com/shorts/MOCK_SHORT_{idx:02d}",
                "title": title,
                "channel": f"ExplainerLab_{idx % 5 + 1}",
                "description": f"Quick educational breakdown: {title}. #Shorts #Facts",
                "sub_niche": niche,
                "published_at": (now_utc() - timedelta(hours=age_h)).isoformat(),
                "age_hours": float(age_h),
                "views": views,
                "likes": likes,
                "comments": comments,
                "duration_sec": dur,
                "engagement_score": _engagement_score(views, likes, comments, float(age_h)),
            }
        )
    out.sort(key=lambda x: x["engagement_score"], reverse=True)
    return out


def discover_viral(
    date_str: str | None = None,
    mock: bool = False,
    memory_override: dict[str, Any] | None = None,
) -> Path:
    day_dir = get_day_dir(date_str)
    out_path = day_dir / "candidates.json"
    memory = memory_override or load_performance_memory()

    if mock:
        print("[stage-1] Running in --mock mode: generating 22 viral educational Shorts candidates...")
        candidates = _mock_candidates()
    else:
        candidates = []
        if has_google_oauth_config() or env_str("YOUTUBE_API_KEY"):
            candidates.extend(_fetch_youtube_candidates(memory, target_count=22))
        else:
            print("[stage-1] No YouTube credentials configured; falling back to seed candidates.")
        candidates.extend(_fetch_apify_reels_optional(limit=4))
        if len(candidates) < 6:
            print("[stage-1] Fewer than 6 live candidates found; padding with curated evergreen ideas.")
            candidates.extend(_mock_candidates()[: 20 - len(candidates)])
        candidates.sort(key=lambda x: x["engagement_score"], reverse=True)
        candidates = candidates[:24]

    payload = {
        "generated_at_utc": now_utc().isoformat(),
        "mode": memory.get("mode", "exploration"),
        "biased_top_topics": memory.get("top_topics", []),
        "candidate_count": len(candidates),
        "candidates": candidates,
    }
    write_json(out_path, payload)
    print(f"[stage-1] Saved {len(candidates)} viral candidates -> {out_path}")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 1: Discover 20-24 viral educational Shorts.")
    parser.add_argument("--date", default=None, help="YYYY-MM-DD (PKT)")
    parser.add_argument("--mock", action="store_true")
    args = parser.parse_args()
    discover_viral(date_str=args.date, mock=args.mock)


if __name__ == "__main__":
    main()
