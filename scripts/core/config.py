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

# Candidate evening PKT publish slots for Shorts (Exploration & Peak Active-Viewer Optimization)
CANDIDATE_PKT_SLOTS = ["20:00", "22:00", "18:00", "23:30"]
# Spaced daily PKT slots when publishing multiple picked Shorts in one day (peak evening first!)
BATCH_SPACED_PKT_SLOTS = ["20:00", "22:00", "18:00", "23:30", "15:00", "12:00"]
# Prime evening PKT slots for 14-17 min long-form documentaries (when viewers sit down to watch longer videos)
LONGFORM_PEAK_PKT_SLOTS = ["21:00", "19:00", "22:30", "17:00"]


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


def pick_next_peak_slot_utc(
    ranked_slots_pkt: list[str] | None = None,
    already_scheduled_isos: list[str] | None = None,
    min_lead_minutes: int = 20,
    min_gap_minutes: int = 75,
) -> tuple[str, str, str]:
    """Pick the highest-ranked active-viewer PKT slot that won't collide with already-scheduled videos.

    Checks today (and tomorrow if today's slots have passed) in priority order of `ranked_slots_pkt`,
    returning (slot_pkt, iso_utc, human_pkt).
    """
    slots = [s for s in (ranked_slots_pkt or CANDIDATE_PKT_SLOTS) if ":" in str(s)]
    if not slots:
        slots = list(CANDIDATE_PKT_SLOTS)

    booked_dts: list[datetime] = []
    for ts in already_scheduled_isos or []:
        if not ts:
            continue
        try:
            booked_dts.append(datetime.fromisoformat(str(ts).replace("Z", "+00:00")))
        except Exception:
            pass

    current_pkt = now_pkt()
    earliest_pkt = current_pkt + timedelta(minutes=min_lead_minutes)

    def _is_free(cand_utc: datetime) -> bool:
        for bdt in booked_dts:
            if abs((cand_utc - bdt).total_seconds()) < min_gap_minutes * 60:
                return False
        return True

    # Try day_offset 0 (today) first across ranked peak slots, then day_offset 1 (tomorrow), then 2
    for day_offset in (0, 1, 2):
        base_day = current_pkt + timedelta(days=day_offset)
        for slot in slots:
            try:
                hour, minute = [int(x) for x in slot.strip().split(":")]
            except Exception:
                continue
            cand_pkt = base_day.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if cand_pkt <= earliest_pkt:
                continue
            cand_utc = cand_pkt.astimezone(timezone.utc)
            if _is_free(cand_utc):
                return (
                    slot,
                    cand_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    cand_pkt.strftime("%Y-%m-%d %I:%M %p PKT"),
                )

    # Fallback: next occurrence of top-ranked slot
    iso_utc, human_pkt = compute_next_publish_at_utc(slots[0], min_lead_minutes=min_lead_minutes)
    return slots[0], iso_utc, human_pkt


def compute_spaced_publish_slots_utc(
    count: int,
    primary_slot_pkt: str = "20:00",
    min_lead_minutes: int = 15,
    ranked_slots_pkt: list[str] | None = None,
    already_scheduled_isos: list[str] | None = None,
) -> list[tuple[str, str, str]]:
    """Return list of (slot_pkt, iso_utc, human_pkt) prioritized by peak active-viewer hours without collisions."""
    ordered_slots: list[str] = []
    for s in [primary_slot_pkt, *(ranked_slots_pkt or []), *BATCH_SPACED_PKT_SLOTS]:
        if s and s not in ordered_slots:
            ordered_slots.append(s)

    booked = list(already_scheduled_isos or [])
    results: list[tuple[str, str, str]] = []
    for _ in range(max(1, count)):
        slot, iso_utc, human_pkt = pick_next_peak_slot_utc(
            ranked_slots_pkt=ordered_slots,
            already_scheduled_isos=booked,
            min_lead_minutes=min_lead_minutes,
        )
        results.append((slot, iso_utc, human_pkt))
        booked.append(iso_utc)

    results.sort(key=lambda item: item[1])
    return results


def env_str(name: str, default: str = "") -> str:
    val = os.getenv(name)
    return val.strip() if val is not None and val.strip() != "" else default

