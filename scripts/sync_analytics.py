"""Stage 0 — Self-Learning Analytics Sync (YouTube Analytics API + Data API v3).

Fetches 30-day performance metrics for published Shorts, tracks 1h/24h view velocity
per upload time slot in state/analytics_history.json, and updates
state/performance_memory.json (Exploration Mode for first 15 videos -> 80/20 Optimization).
"""

from __future__ import annotations

import argparse
import random
from collections import defaultdict
from datetime import timedelta
from typing import Any

from scripts.core.config import CANDIDATE_PKT_SLOTS, now_utc
from scripts.core.google_auth import (
    build_youtube_analytics_service,
    build_youtube_service,
    has_google_oauth_config,
)
from scripts.core.state_store import (
    load_analytics_history,
    load_jobs,
    load_performance_memory,
    save_analytics_history,
    save_performance_memory,
)


def _score_video(v: dict[str, Any]) -> float:
    views = float(v.get("views", 0))
    ret = float(v.get("average_view_percentage", 0))
    likes = float(v.get("likes", 0))
    comments = float(v.get("comments", 0))
    shares = float(v.get("shares", 0))
    subs = float(v.get("subscribers_gained", 0))
    v24 = float(v.get("views_24h") or views)
    eng_rate = ((likes + comments * 2.0 + shares * 3.0) / max(views, 1.0)) * 100.0
    return (v24 * 0.04) + (ret * 2.2) + (eng_rate * 8.0) + (subs * 12.0)


def _compute_memory_from_history(
    history: dict[str, Any], prev_memory: dict[str, Any]
) -> dict[str, Any]:
    videos: list[dict[str, Any]] = history.get("videos", [])
    threshold = int(prev_memory.get("exploration_threshold_videos", 15))
    published_count = len(videos)
    slots = prev_memory.get("candidate_slots_pkt", list(CANDIDATE_PKT_SLOTS))

    slot_stats: dict[str, dict[str, Any]] = {}
    for slot in slots:
        slot_vids = [v for v in videos if v.get("publish_slot_pkt") == slot]
        if slot_vids:
            v1_vals = [float(v.get("views_1h", 0)) for v in slot_vids if v.get("views_1h") is not None]
            v24_vals = [
                float(v.get("views_24h") or v.get("views", 0))
                for v in slot_vids
            ]
            ret_vals = [float(v.get("average_view_percentage", 0)) for v in slot_vids]
            slot_stats[slot] = {
                "videos": len(slot_vids),
                "avg_views_1h": round(sum(v1_vals) / max(len(v1_vals), 1), 1),
                "avg_views_24h": round(sum(v24_vals) / max(len(v24_vals), 1), 1),
                "avg_retention_pct": round(sum(ret_vals) / max(len(ret_vals), 1), 1),
            }
        else:
            slot_stats[slot] = {
                "videos": 0,
                "avg_views_1h": 0.0,
                "avg_views_24h": 0.0,
                "avg_retention_pct": 0.0,
            }

    # Mode selection: Exploration (<15 videos) vs 80/20 Optimization (>=15 videos)
    if published_count < threshold:
        mode = "exploration"
        # Pick the candidate slot with the fewest published videos (even rotation)
        min_count = min(slot_stats[s]["videos"] for s in slots)
        least_used = [s for s in slots if slot_stats[s]["videos"] == min_count]
        next_idx = int(prev_memory.get("next_exploration_slot_index", 0)) % len(slots)
        chosen_slot = least_used[0] if least_used else slots[next_idx]
        optimal_slot = chosen_slot
        next_idx = (slots.index(chosen_slot) + 1) % len(slots)
        strategy_notes = (
            f"Exploration Mode ({published_count}/{threshold} videos). "
            f"Rotating evenly across evening PKT slots — today's slot: {optimal_slot} PKT."
        )
    else:
        mode = "optimization_80_20"
        ranked_slots = sorted(
            slots,
            key=lambda s: (
                slot_stats[s]["avg_views_24h"] * 0.6
                + slot_stats[s]["avg_views_1h"] * 3.0
                + slot_stats[s]["avg_retention_pct"] * 15.0
            ),
            reverse=True,
        )
        best_slot = ranked_slots[0]
        # 80% best slot, 20% exploration of other candidate slots
        if random.random() < 0.20 and len(ranked_slots) > 1:
            optimal_slot = random.choice(ranked_slots[1:])
            slot_choice_reason = f"20% exploration test slot ({optimal_slot} PKT; leader is {best_slot} PKT)"
        else:
            optimal_slot = best_slot
            slot_choice_reason = f"80% winning peak slot ({best_slot} PKT)"
        next_idx = slots.index(optimal_slot)
        strategy_notes = (
            f"80/20 Optimization Mode ({published_count} videos analyzed). "
            f"Using {slot_choice_reason}."
        )

    # Aggregate topic, hook style, duration, and country insights
    topic_scores: dict[str, list[float]] = defaultdict(list)
    hook_scores: dict[str, list[float]] = defaultdict(list)
    duration_scores: list[tuple[int, float]] = []
    country_counts: dict[str, int] = defaultdict(int)

    topic_sub_rates: dict[str, list[float]] = defaultdict(list)
    hook_sub_rates: dict[str, list[float]] = defaultdict(list)

    for v in videos:
        sc = _score_video(v)
        views_v = max(float(v.get("views", 0)), 1.0)
        subs_per_1k = (float(v.get("subscribers_gained", 0)) / views_v) * 1000.0
        if v.get("topic_category"):
            topic_scores[v["topic_category"]].append(sc)
            topic_sub_rates[v["topic_category"]].append(subs_per_1k)
        if v.get("hook_style"):
            hook_scores[v["hook_style"]].append(sc)
            hook_sub_rates[v["hook_style"]].append(subs_per_1k)
        if v.get("duration_sec"):
            duration_scores.append((int(v["duration_sec"]), sc))
        if v.get("top_country"):
            country_counts[v["top_country"]] += 1

    if topic_scores:
        ranked_topics = sorted(
            topic_scores.items(), key=lambda kv: sum(kv[1]) / len(kv[1]), reverse=True
        )
        top_topics = [k for k, _ in ranked_topics[:3]]
        weak_topics = [k for k, _ in ranked_topics[-3:] if k not in top_topics]
    else:
        top_topics = prev_memory.get(
            "top_topics", ["everyday_science", "psychology_mind", "geopolitics_world"]
        )
        weak_topics = []

    if hook_scores:
        ranked_hooks = sorted(
            hook_scores.items(), key=lambda kv: sum(kv[1]) / len(kv[1]), reverse=True
        )
        top_hooks = [k for k, _ in ranked_hooks[:3]]
        weak_hooks = [k for k, _ in ranked_hooks[-2:] if k not in top_hooks]
    else:
        top_hooks = prev_memory.get(
            "top_hook_styles", ["shocking_question", "myth_buster", "hidden_fact"]
        )
        weak_hooks = []

    best_sub_topics = [
        k
        for k, _ in sorted(
            topic_sub_rates.items(), key=lambda kv: sum(kv[1]) / len(kv[1]), reverse=True
        )[:3]
    ] or top_topics
    best_sub_hooks = [
        k
        for k, _ in sorted(
            hook_sub_rates.items(), key=lambda kv: sum(kv[1]) / len(kv[1]), reverse=True
        )[:3]
    ] or top_hooks

    if duration_scores:
        duration_scores.sort(key=lambda x: x[1], reverse=True)
        top_durations = [d for d, _ in duration_scores[:3]]
    else:
        top_durations = prev_memory.get("top_durations_sec", [32, 35, 38])

    avoid_patterns = []
    for wt in weak_topics:
        avoid_patterns.append(f"low_performing_topic:{wt}")
    for wh in weak_hooks:
        avoid_patterns.append(f"weak_hook_style:{wh}")
    # Also flag videos with <55% average retention as patterns to avoid
    low_ret_vids = sorted(
        [v for v in videos if float(v.get("average_view_percentage", 100)) < 55.0],
        key=lambda x: float(x.get("average_view_percentage", 100)),
    )[:3]
    for lv in low_ret_vids:
        note = f"low_retention({lv.get('average_view_percentage', 0):.0f}%):{lv.get('title', '')[:45]}"
        avoid_patterns.append(note)
    avoid_patterns = avoid_patterns[:3]

    top_countries = [
        c for c, _ in sorted(country_counts.items(), key=lambda kv: kv[1], reverse=True)[:5]
    ]

    return {
        "schema_version": 1,
        "last_synced_utc": now_utc().isoformat(),
        "published_video_count": published_count,
        "mode": mode,
        "exploration_threshold_videos": threshold,
        "candidate_slots_pkt": slots,
        "next_exploration_slot_index": next_idx,
        "optimal_publish_hour_pkt": optimal_slot,
        "slot_performance": slot_stats,
        "top_topics": top_topics,
        "top_hook_styles": top_hooks,
        "best_subscriber_topics": best_sub_topics,
        "best_subscriber_hooks": best_sub_hooks,
        "top_durations_sec": top_durations,
        "avoid_patterns": avoid_patterns,
        "top_viewer_countries": top_countries,
        "strategy_notes": strategy_notes,
    }


def _seed_mock_history() -> dict[str, Any]:
    """Generate realistic mock 30-day analytics data for testing self-learning loop in --mock mode."""
    base_time = now_utc() - timedelta(days=6)
    mock_videos = [
        {
            "youtube_video_id": "MOCK_VID_001",
            "title": "Why Airplane Windows Have That Tiny Hole #Shorts",
            "topic_category": "everyday_science",
            "hook_style": "shocking_question",
            "duration_sec": 37,
            "publish_slot_pkt": "20:00",
            "published_at_utc": (base_time + timedelta(days=0)).isoformat(),
            "views": 18420,
            "views_1h": 1420,
            "views_24h": 12900,
            "average_view_percentage": 88.4,
            "likes": 1290,
            "comments": 94,
            "shares": 310,
            "subscribers_gained": 112,
            "top_country": "IN",
        },
        {
            "youtube_video_id": "MOCK_VID_002",
            "title": "The Psychology Trick Supermarkets Use On You #Shorts",
            "topic_category": "psychology_mind",
            "hook_style": "myth_buster",
            "duration_sec": 40,
            "publish_slot_pkt": "22:00",
            "published_at_utc": (base_time + timedelta(days=2)).isoformat(),
            "views": 14250,
            "views_1h": 1180,
            "views_24h": 10300,
            "average_view_percentage": 83.2,
            "likes": 960,
            "comments": 71,
            "shares": 240,
            "subscribers_gained": 86,
            "top_country": "PK",
        },
        {
            "youtube_video_id": "MOCK_VID_003",
            "title": "Why Almost No Planes Fly Over Tibet #Shorts",
            "topic_category": "geopolitics_world",
            "hook_style": "hidden_fact",
            "duration_sec": 38,
            "publish_slot_pkt": "18:00",
            "published_at_utc": (base_time + timedelta(days=4)).isoformat(),
            "views": 6400,
            "views_1h": 410,
            "views_24h": 4200,
            "average_view_percentage": 69.5,
            "likes": 380,
            "comments": 29,
            "shares": 65,
            "subscribers_gained": 28,
            "top_country": "US",
        },
        {
            "youtube_video_id": "MOCK_VID_004",
            "title": "The Forgotten Roman Concrete Secret #Shorts",
            "topic_category": "hidden_history",
            "hook_style": "chronological_intro",
            "duration_sec": 49,
            "publish_slot_pkt": "23:30",
            "published_at_utc": (base_time + timedelta(days=5)).isoformat(),
            "views": 2150,
            "views_1h": 190,
            "views_24h": 1680,
            "average_view_percentage": 51.2,
            "likes": 95,
            "comments": 8,
            "shares": 14,
            "subscribers_gained": 6,
            "top_country": "GB",
        },
    ]
    return {
        "schema_version": 1,
        "last_updated_utc": now_utc().isoformat(),
        "videos": mock_videos,
    }


def sync_analytics(mock: bool = False) -> dict[str, Any]:
    prev_memory = load_performance_memory()
    history = load_analytics_history()
    jobs_state = load_jobs()

    if mock:
        print("[stage-0] Running in --mock mode: simulating 30-day YouTube Analytics sync...")
        mock_history = _seed_mock_history()
        memory = _compute_memory_from_history(mock_history, prev_memory)
        print(
            f"[stage-0] Mock sync complete -> mode={memory['mode']}, "
            f"optimal_slot={memory['optimal_publish_hour_pkt']} PKT, "
            f"top_topics={memory['top_topics']}"
        )
        return {"memory": memory, "history": mock_history, "mock": True}

    published_jobs = [
        j for j in jobs_state.get("jobs", []) if j.get("status") == "PUBLISHED" and j.get("youtube_video_id")
    ]

    if not published_jobs:
        print("[stage-0] No published videos yet. Keeping default Exploration Mode settings.")
        memory = _compute_memory_from_history(history, prev_memory)
        save_performance_memory(memory)
        return {"memory": memory, "history": history, "mock": False}

    if not has_google_oauth_config():
        print("[stage-0] Google OAuth not configured; skipping live YouTube Analytics sync gracefully.")
        memory = _compute_memory_from_history(history, prev_memory)
        save_performance_memory(memory)
        return {"memory": memory, "history": history, "mock": False}

    yt = build_youtube_service()
    yt_analytics = build_youtube_analytics_service()

    end_date = now_utc().strftime("%Y-%m-%d")
    start_date = (now_utc() - timedelta(days=30)).strftime("%Y-%m-%d")

    video_index: dict[str, dict[str, Any]] = {
        v["youtube_video_id"]: v for v in history.get("videos", []) if v.get("youtube_video_id")
    }

    # Index job metadata by YouTube video ID
    job_by_vid = {j["youtube_video_id"]: j for j in published_jobs}
    vid_ids = list(job_by_vid.keys())

    # 1. Fetch fresh stats from YouTube Data API v3 in batches of 50
    for i in range(0, len(vid_ids), 50):
        batch = vid_ids[i : i + 50]
        resp = yt.videos().list(part="statistics,snippet", id=",".join(batch)).execute()
        for item in resp.get("items", []):
            vid = item["id"]
            stats = item.get("statistics", {})
            job = job_by_vid.get(vid, {})
            rec = video_index.get(vid, {"youtube_video_id": vid})
            rec.update(
                {
                    "title": job.get("title") or item.get("snippet", {}).get("title", ""),
                    "topic_category": job.get("topic_category", "everyday_science"),
                    "hook_style": job.get("hook_style", "shocking_question"),
                    "duration_sec": job.get("target_duration_sec", 38),
                    "publish_slot_pkt": job.get("publish_slot_pkt", "20:00"),
                    "published_at_utc": job.get("published_at_utc"),
                    "views": int(stats.get("viewCount", rec.get("views", 0))),
                    "likes": int(stats.get("likeCount", rec.get("likes", 0))),
                    "comments": int(stats.get("commentCount", rec.get("comments", 0))),
                }
            )
            video_index[vid] = rec

    # 2. Fetch retention, shares, subscribersGained from YouTube Analytics API
    try:
        report = (
            yt_analytics.reports()
            .query(
                ids="channel==MINE",
                startDate=start_date,
                endDate=end_date,
                metrics="views,averageViewPercentage,likes,comments,shares,subscribersGained",
                dimensions="video",
                filters=f"video=={','.join(vid_ids[:200])}",
                maxResults=200,
                sort="-views",
            )
            .execute()
        )
        headers = [h["name"] for h in report.get("columnHeaders", [])]
        for row in report.get("rows", []):
            row_map = dict(zip(headers, row))
            vid = str(row_map.get("video", ""))
            if vid in video_index:
                video_index[vid]["views"] = int(row_map.get("views", video_index[vid].get("views", 0)))
                video_index[vid]["average_view_percentage"] = round(
                    float(row_map.get("averageViewPercentage", 0.0)), 2
                )
                video_index[vid]["shares"] = int(row_map.get("shares", 0))
                video_index[vid]["subscribers_gained"] = int(row_map.get("subscribersGained", 0))
    except Exception as exc:
        print(f"[stage-0] YouTube Analytics per-video query skipped/failed gracefully: {exc}")

    # 3. Fetch top viewer country per video (best-effort)
    for vid in vid_ids[:20]:
        try:
            c_rep = (
                yt_analytics.reports()
                .query(
                    ids="channel==MINE",
                    startDate=start_date,
                    endDate=end_date,
                    metrics="views",
                    dimensions="country",
                    filters=f"video=={vid}",
                    sort="-views",
                    maxResults=1,
                )
                .execute()
            )
            rows = c_rep.get("rows", [])
            if rows:
                video_index[vid]["top_country"] = str(rows[0][0])
        except Exception:
            pass

    history["last_updated_utc"] = now_utc().isoformat()
    history["videos"] = list(video_index.values())
    save_analytics_history(history)

    memory = _compute_memory_from_history(history, prev_memory)
    save_performance_memory(memory)
    print(
        f"[stage-0] Analytics sync complete ({len(history['videos'])} videos). "
        f"Mode={memory['mode']}, optimal_slot={memory['optimal_publish_hour_pkt']} PKT."
    )
    return {"memory": memory, "history": history, "mock": False}


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 0: Sync YouTube Analytics & update performance memory.")
    parser.add_argument("--mock", action="store_true", help="Run with mock analytics data (no live API calls).")
    args = parser.parse_args()
    sync_analytics(mock=args.mock)


if __name__ == "__main__":
    main()
