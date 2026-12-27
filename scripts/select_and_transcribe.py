"""Stage 2 — Select Top 3 Viral Candidates & Generate Word-Timestamped Transcripts (24 -> 3).

Ranks candidates by engagement velocity + hook retention potential, selects the
top 3 diverse videos, extracts subtitles/captions via yt-dlp, and writes
transcript_1.txt, transcript_2.txt, and transcript_3.txt.
"""

from __future__ import annotations

import argparse
import html
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from scripts.core.config import get_day_dir
from scripts.core.state_store import read_json, write_json

HOOK_TRIGGER_WORDS = (
    "why",
    "how",
    "secret",
    "never",
    "hidden",
    "real reason",
    "trick",
    "actually",
    "nobody",
    "truth",
    "almost",
)


def _hook_retention_bonus(candidate: dict[str, Any]) -> float:
    title = (candidate.get("title") or "").lower()
    bonus = 0.0
    for word in HOOK_TRIGGER_WORDS:
        if word in title:
            bonus += 4.5
    dur = int(candidate.get("duration_sec", 38))
    if 28 <= dur <= 45:
        bonus += 8.0
    elif 20 <= dur <= 55:
        bonus += 3.0
    return bonus


def _select_top_3(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    scored = []
    for c in candidates:
        total = float(c.get("engagement_score", 0.0)) + _hook_retention_bonus(c)
        item = dict(c)
        item["selection_score"] = round(total, 2)
        scored.append(item)
    scored.sort(key=lambda x: x["selection_score"], reverse=True)

    # Encourage diversity: max 2 from the exact same sub-niche in top 3
    selected: list[dict[str, Any]] = []
    niche_counts: dict[str, int] = {}
    for item in scored:
        niche = item.get("sub_niche", "general")
        if niche_counts.get(niche, 0) >= 2 and len(scored) > 3:
            continue
        selected.append(item)
        niche_counts[niche] = niche_counts.get(niche, 0) + 1
        if len(selected) == 3:
            break
    return selected[:3]


def _vtt_time_to_sec(ts: str) -> float:
    parts = ts.strip().replace(",", ".").split(":")
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    return 0.0


def _parse_vtt_to_word_timestamps(vtt_text: str) -> str:
    """Parse WebVTT cues (including YouTube <00:00:01.200><c> word</c> tags) into timestamped lines."""
    lines_out: list[str] = []
    seen_words: list[str] = []
    blocks = re.split(r"\r?\n\r?\n", vtt_text)
    ts_pattern = re.compile(
        r"(\d{2}:\d{2}:\d{2}\.\d{3}|\d{2}:\d{2}\.\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}\.\d{3}|\d{2}:\d{2}\.\d{3})"
    )
    inline_word_ts = re.compile(r"<(\d{2}:\d{2}:\d{2}\.\d{3})><c>([^<]+)</c>")

    for block in blocks:
        m = ts_pattern.search(block)
        if not m:
            continue
        start_s = _vtt_time_to_sec(m.group(1))
        end_s = _vtt_time_to_sec(m.group(2))
        body = block[m.end() :].strip()
        if not body:
            continue

        # Check for YouTube word-level VTT tags first
        inline_matches = inline_word_ts.findall(body)
        if inline_matches:
            # Also grab leading word before first <timestamp>
            prefix = re.sub(r"<[^>]+>", "", body.split("<")[0]).strip()
            if prefix:
                for w in prefix.split():
                    lines_out.append(f"[{start_s:05.2f}s] {html.unescape(w)}")
            for w_ts, w_txt in inline_matches:
                wt = _vtt_time_to_sec(w_ts)
                for w in html.unescape(w_txt).strip().split():
                    lines_out.append(f"[{wt:05.2f}s] {w}")
            continue

        clean = html.unescape(re.sub(r"<[^>]+>", "", body))
        clean = " ".join(clean.split())
        if not clean or (seen_words and clean == seen_words[-1]):
            continue
        seen_words.append(clean)
        words = clean.split()
        step = max(end_s - start_s, 0.2) / max(len(words), 1)
        for idx, w in enumerate(words):
            wt = start_s + idx * step
            lines_out.append(f"[{wt:05.2f}s] {w}")

    return "\n".join(lines_out)


def _extract_transcript_ytdlp(url: str) -> str | None:
    if not url or "MOCK_SHORT_" in url:
        return None
    with tempfile.TemporaryDirectory() as tmpdir:
        cmd = [
            "yt-dlp",
            "--skip-download",
            "--write-auto-subs",
            "--write-subs",
            "--sub-langs",
            "en.*,en",
            "--sub-format",
            "vtt",
            "--no-warnings",
            "-o",
            f"{tmpdir}/sub.%(ext)s",
            url,
        ]
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=45, check=False)
            vtt_files = sorted(Path(tmpdir).glob("*.vtt"))
            if not vtt_files:
                return None
            raw_vtt = vtt_files[0].read_text(encoding="utf-8", errors="ignore")
            parsed = _parse_vtt_to_word_timestamps(raw_vtt)
            return parsed if len(parsed.splitlines()) >= 12 else None
        except Exception as exc:
            print(f"[stage-2] yt-dlp caption extraction skipped for {url}: {exc}")
            return None


def _synthesize_word_timestamps(text: str, total_duration: float = 36.0) -> str:
    words = text.split()
    step = total_duration / max(len(words), 1)
    return "\n".join(f"[{idx * step:05.2f}s] {w}" for idx, w in enumerate(words))


MOCK_TRANSCRIPTS = [
    (
        "Have you ever noticed that milk is ALWAYS at the very back of every supermarket? "
        "It is not an accident. You walk in for one bottle of milk. "
        "Store designers place everyday basics as far from the entrance as possible. "
        "To reach that milk, you must walk past colorful snacks, fresh bakery smells, and shiny discounts. "
        "Studies show this simple layout trick makes shoppers spend over 35 percent more money on items they never planned to buy. "
        "Even the floor tiles near expensive shelves are smaller, making your cart click faster so you slow down. "
        "Next time you shop, watch how far you walk for bread or milk. Did you know this trick? Comment below!"
    ),
    (
        "Why do airplane windows almost NEVER line up with your seat? "
        "When Boeing or Airbus builds a plane, the seats and windows match perfectly. "
        "So what goes wrong? The airlines themselves. "
        "Inside the cabin, seats sit on long metal tracks that can slide forward or backward. "
        "To squeeze in extra rows and sell more tickets, airlines move seats closer together by just two inches. "
        "Over twenty rows, that tiny shift pushes seats completely off the original window spacing. "
        "That is why you sometimes pay for a window seat and stare at a plastic wall! "
        "Has this happened to you? Follow for one real explainer every day."
    ),
    (
        "Did you know there is a tiny island that switches countries every six months? "
        "It is called Pheasant Island, sitting right between France and Spain. "
        "From February to July, it belongs to Spain. From August to January, it belongs to France. "
        "In 1659, both nations ended a brutal war by signing a peace treaty right on this river island. "
        "To keep the peace forever, they agreed to share ownership in equal six-month turns. "
        "For over 360 years, soldiers still hold a quiet handover ceremony twice a year, even though nobody lives there. "
        "Would you visit a country that changes twice a year? Comment your answer!"
    ),
]


def select_and_transcribe(date_str: str | None = None, mock: bool = False) -> list[dict[str, Any]]:
    day_dir = get_day_dir(date_str)
    cand_path = day_dir / "candidates.json"
    data = read_json(cand_path, {"candidates": []})
    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError(f"No candidates found in {cand_path}. Run Stage 1 first.")

    top3 = _select_top_3(candidates)
    results: list[dict[str, Any]] = []

    for idx, cand in enumerate(top3, start=1):
        transcript_path = day_dir / f"transcript_{idx}.txt"
        transcript_text: str | None = None

        if not mock:
            transcript_text = _extract_transcript_ytdlp(cand.get("url", ""))

        if not transcript_text:
            if mock:
                raw_text = MOCK_TRANSCRIPTS[(idx - 1) % len(MOCK_TRANSCRIPTS)]
            else:
                raw_text = (
                    f"{cand.get('title', '')}. {cand.get('description', '')}".strip()
                    or MOCK_TRANSCRIPTS[(idx - 1) % len(MOCK_TRANSCRIPTS)]
                )
            transcript_text = _synthesize_word_timestamps(
                raw_text, float(cand.get("duration_sec") or 37)
            )

        header = (
            f"# Candidate #{idx}: {cand.get('title')}\n"
            f"# Source: {cand.get('url')}\n"
            f"# Sub-niche: {cand.get('sub_niche')} | Views: {cand.get('views')} | Duration: {cand.get('duration_sec')}s\n\n"
        )
        transcript_path.write_text(header + transcript_text + "\n", encoding="utf-8")

        entry = dict(cand)
        entry["rank"] = idx
        entry["transcript_file"] = str(transcript_path.name)
        results.append(entry)
        print(f"[stage-2] Top #{idx}: '{cand.get('title')}' -> {transcript_path.name}")

    write_json(day_dir / "top3.json", {"top3": results})
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 2: Select Top 3 and extract timestamped transcripts.")
    parser.add_argument("--date", default=None)
    parser.add_argument("--mock", action="store_true")
    args = parser.parse_args()
    select_and_transcribe(date_str=args.date, mock=args.mock)


if __name__ == "__main__":
    main()
