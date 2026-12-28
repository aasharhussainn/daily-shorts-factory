"""Central configuration, directory paths, and PKT timezone helpers."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")

CONFIG_DIR = REPO_ROOT / "config"
STATE_DIR = REPO_ROOT / "state"
DATA_DIR = REPO_ROOT / "data"
BATCHES_DIR = REPO_ROOT / "batches"
OUTPUT_DIR = REPO_ROOT / "output"

STYLE_GUIDE_PATH = CONFIG_DIR / "my_style.md"
JOBS_STATE_PATH = STATE_DIR / "jobs.json"
PERF_MEMORY_PATH = STATE_DIR / "performance_memory.json"
ANALYTICS_HISTORY_PATH = STATE_DIR / "analytics_history.json"

# Pakistan Standard Time (UTC+5, no DST)
PKT_TZ = timezone(timedelta(hours=5), name="PKT")

# All Google OAuth scopes requested in one single refresh token
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]

# Candidate evening PKT publish slots for Exploration & 80/20 Optimization
CANDIDATE_PKT_SLOTS = ["18:00", "20:00", "22:00", "23:30"]
# Spaced daily PKT slots when publishing multiple picked Shorts in one day
BATCH_SPACED_PKT_SLOTS = ["12:00", "18:00", "22:00", "20:00", "23:30", "15:00"]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_pkt() -> datetime:
    return datetime.now(PKT_TZ)


def today_pkt_str() -> str:
    return now_pkt().strftime("%Y-%m-%d")


def get_day_dir(date_str: str | None = None) -> Path:
    d = DATA_DIR / (date_str or today_pkt_str())
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_batch_path(date_str: str | None = None) -> Path:
    BATCHES_DIR.mkdir(parents=True, exist_ok=True)
    return BATCHES_DIR / f"{date_str or today_pkt_str()}.json"


def compute_next_publish_at_utc(slot_pkt: str, min_lead_minutes: int = 20) -> tuple[str, str]:
    """Return (iso_utc, human_pkt) for the next upcoming occurrence of HH:MM PKT."""
    hour, minute = [int(x) for x in slot_pkt.strip().split(":")]
    current_pkt = now_pkt()
    target_pkt = current_pkt.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target_pkt <= current_pkt + timedelta(minutes=min_lead_minutes):
        target_pkt += timedelta(days=1)
    target_utc = target_pkt.astimezone(timezone.utc)
    iso_utc = target_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    human_pkt = target_pkt.strftime("%Y-%m-%d %I:%M %p PKT")
    return iso_utc, human_pkt


def compute_spaced_publish_slots_utc(
    count: int,
    primary_slot_pkt: str = "18:00",
    min_lead_minutes: int = 15,
) -> list[tuple[str, str, str]]:
    """Return list of (slot_pkt, iso_utc, human_pkt) spaced across PKT slots.

    For 1 video: uses primary_slot_pkt.
    For 2+ videos: spaces across 12:00, 18:00, 22:00 PKT (and remaining evening slots if >3),
    sorted chronologically so YouTube releases them evenly across the day.
    """
    if count <= 1:
        iso_utc, human_pkt = compute_next_publish_at_utc(primary_slot_pkt, min_lead_minutes)
        return [(primary_slot_pkt, iso_utc, human_pkt)]

    if count == 2:
        chosen_slots = [primary_slot_pkt, "22:00" if primary_slot_pkt != "22:00" else "18:00"]
    else:
        chosen_slots = list(BATCH_SPACED_PKT_SLOTS[:count])
        if primary_slot_pkt not in chosen_slots and chosen_slots:
            chosen_slots[-1] = primary_slot_pkt

    results: list[tuple[str, str, str]] = []
    for s in chosen_slots[:count]:
        iso_utc, human_pkt = compute_next_publish_at_utc(s, min_lead_minutes)
        results.append((s, iso_utc, human_pkt))

    results.sort(key=lambda item: item[1])
    return results


def env_str(name: str, default: str = "") -> str:
    val = os.getenv(name)
    return val.strip() if val is not None and val.strip() != "" else default
