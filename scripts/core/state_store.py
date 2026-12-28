"""Atomic JSON state helpers for jobs, performance memory, and analytics history."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from scripts.core.config import (
    ANALYTICS_HISTORY_PATH,
    CANDIDATE_PKT_SLOTS,
    JOBS_STATE_PATH,
    PERF_MEMORY_PATH,
)


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def load_jobs() -> dict[str, Any]:
    data = read_json(JOBS_STATE_PATH, {"schema_version": 1, "jobs": [], "batches": []})
    data.setdefault("jobs", [])
    data.setdefault("batches", [])
    return data


def save_jobs(data: dict[str, Any]) -> None:
    data.setdefault("jobs", [])
    data.setdefault("batches", [])
    write_json(JOBS_STATE_PATH, data)


def load_performance_memory() -> dict[str, Any]:
    default = {
        "schema_version": 1,
        "last_synced_utc": None,
        "published_video_count": 0,
        "mode": "exploration",
        "exploration_threshold_videos": 15,
        "candidate_slots_pkt": list(CANDIDATE_PKT_SLOTS),
        "next_exploration_slot_index": 0,
        "optimal_publish_hour_pkt": "20:00",
        "slot_performance": {
            slot: {"videos": 0, "avg_views_1h": 0, "avg_views_24h": 0, "avg_retention_pct": 0}
            for slot in CANDIDATE_PKT_SLOTS
        },
        "top_topics": ["everyday_science", "psychology_mind", "geopolitics_world"],
        "top_hook_styles": ["shocking_question", "myth_buster", "hidden_fact"],
        "top_durations_sec": [35, 38, 42],
        "avoid_patterns": [],
        "top_viewer_countries": [],
        "strategy_notes": "Exploration Mode active.",
    }
    return read_json(PERF_MEMORY_PATH, default)


def save_performance_memory(data: dict[str, Any]) -> None:
    write_json(PERF_MEMORY_PATH, data)


def load_analytics_history() -> dict[str, Any]:
    return read_json(
        ANALYTICS_HISTORY_PATH,
        {"schema_version": 1, "last_updated_utc": None, "videos": []},
    )


def save_analytics_history(data: dict[str, Any]) -> None:
    write_json(ANALYTICS_HISTORY_PATH, data)
