"""Stage 3 — 4-Part Structural Breakdown using Gemini API.

Dissects each of the Top 3 viral transcripts into:
  1. 01 HOOK (0–3s)
  2. 02 SETUP / MYSTERY (3–8s)
  3. 03 TWIST / EXPLANATION (8–25s)
  4. 04 CTA (25–40s)
Saves output to data/YYYY-MM-DD/breakdown.json.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from scripts.core.config import get_day_dir, now_utc
from scripts.core.gemini_client import GeminiClient
from scripts.core.state_store import read_json, write_json

SYSTEM_PROMPT = """You are an elite viral YouTube Shorts & documentary video-essay analyst.
Analyze each educational storytelling transcript strictly into 4 structural parts.
Return ONLY valid JSON matching the requested schema."""


def _build_prompt(items: list[dict[str, Any]]) -> str:
    blocks = []
    for it in items:
        blocks.append(
            f"=== VIDEO #{it['rank']} ===\n"
            f"Title: {it['title']}\n"
            f"Sub-niche: {it['sub_niche']}\n"
            f"Views: {it['views']} | Duration: {it['duration_sec']}s\n"
            f"Timestamped Transcript:\n{it['transcript_text']}\n"
        )
    joined = "\n".join(blocks)
    return f"""Dissect these 3 viral educational Shorts into the exact 4-part structure:
1. "01_hook" (0-3s): Scroll-stopping opening question or shocking fact.
2. "02_setup_mystery" (3-8s): Curiosity gap or misconception keeping viewers hooked.
3. "03_twist_explanation" (8-25s): Clear, simple reveal of how/why it actually works.
4. "04_cta" (25-40s): Engaging closing question for comments or subscribe prompt.

Return JSON with this exact shape:
{{
  "breakdowns": [
    {{
      "rank": 1,
      "title": "...",
      "sub_niche": "...",
      "hook_style": "shocking_question | myth_buster | hidden_fact | counterintuitive_stat",
      "01_hook": {{"timeframe": "0-3s", "excerpt": "...", "why_it_works": "..."}},
      "02_setup_mystery": {{"timeframe": "3-8s", "excerpt": "...", "curiosity_gap": "..."}},
      "03_twist_explanation": {{"timeframe": "8-25s", "excerpt": "...", "key_proof_or_twist": "..."}},
      "04_cta": {{"timeframe": "25-40s", "excerpt": "...", "engagement_trigger": "..."}}
    }}
  ],
  "winning_patterns": ["pattern 1", "pattern 2", "pattern 3"]
}}

{joined}
"""


def _mock_breakdown(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "generated_at_utc": now_utc().isoformat(),
        "breakdowns": [
            {
                "rank": items[0]["rank"],
                "title": items[0]["title"],
                "sub_niche": items[0]["sub_niche"],
                "hook_style": "shocking_question",
                "01_hook": {
                    "timeframe": "0-3s",
                    "excerpt": "Have you ever noticed that milk is ALWAYS at the very back of every supermarket?",
                    "why_it_works": "Relatable everyday observation triggers instant recognition.",
                },
                "02_setup_mystery": {
                    "timeframe": "3-8s",
                    "excerpt": "It is not an accident. You walk in for one bottle of milk.",
                    "curiosity_gap": "Signals hidden corporate psychology behind a normal habit.",
                },
                "03_twist_explanation": {
                    "timeframe": "8-25s",
                    "excerpt": "Designers place basics farthest away + smaller tiles near pricey shelves boost spending by 35%.",
                    "key_proof_or_twist": "Concrete 35% statistic + physical floor-tile detail viewers can verify.",
                },
                "04_cta": {
                    "timeframe": "25-40s",
                    "excerpt": "Did you know this trick? Comment below!",
                    "engagement_trigger": "Simple yes/no reflection invites quick comments.",
                },
            },
            {
                "rank": items[1]["rank"] if len(items) > 1 else 2,
                "title": items[1]["title"] if len(items) > 1 else "Airplane Windows",
                "sub_niche": items[1]["sub_niche"] if len(items) > 1 else "everyday_science",
                "hook_style": "myth_buster",
                "01_hook": {
                    "timeframe": "0-3s",
                    "excerpt": "Why do airplane windows almost NEVER line up with your seat?",
                    "why_it_works": "Calls out an annoying universal travel mystery.",
                },
                "02_setup_mystery": {
                    "timeframe": "3-8s",
                    "excerpt": "Boeing builds them aligned—so what goes wrong?",
                    "curiosity_gap": "Redirects blame to an unexpected culprit.",
                },
                "03_twist_explanation": {
                    "timeframe": "8-25s",
                    "excerpt": "Airlines slide seats 2 inches closer on metal tracks to fit more rows.",
                    "key_proof_or_twist": "Visual mechanical explanation anyone can picture immediately.",
                },
                "04_cta": {
                    "timeframe": "25-40s",
                    "excerpt": "Has this happened to you? Follow for one real explainer every day.",
                    "engagement_trigger": "Shared frustration + daily habit promise.",
                },
            },
            {
                "rank": items[2]["rank"] if len(items) > 2 else 3,
                "title": items[2]["title"] if len(items) > 2 else "Pheasant Island",
                "sub_niche": items[2]["sub_niche"] if len(items) > 2 else "geopolitics_world",
                "hook_style": "hidden_fact",
                "01_hook": {
                    "timeframe": "0-3s",
                    "excerpt": "Did you know there is a tiny island that switches countries every six months?",
                    "why_it_works": "Surprising geographical rule-breaker hooks curiosity fast.",
                },
                "02_setup_mystery": {
                    "timeframe": "3-8s",
                    "excerpt": "Spain holds it half the year, France holds it the other half.",
                    "curiosity_gap": "Leaves viewer asking why two countries agreed to share an island.",
                },
                "03_twist_explanation": {
                    "timeframe": "8-25s",
                    "excerpt": "1659 peace treaty created a 360-year alternating handover ritual.",
                    "key_proof_or_twist": "Historical date + modern ceremonial proof.",
                },
                "04_cta": {
                    "timeframe": "25-40s",
                    "excerpt": "Would you visit a country that changes twice a year?",
                    "engagement_trigger": "Imagination prompt boosts comments.",
                },
            },
        ],
        "winning_patterns": [
            "Open with an everyday physical object or universal annoyance in the first 2.5 seconds.",
            "Include at least one verifiable number, percentage, or historical year in the twist.",
            "Keep sentences under 12 simple words with visual contrast (myth vs reality).",
        ],
    }


def breakdown_scripts(date_str: str | None = None, mock: bool = False) -> Path:
    day_dir = get_day_dir(date_str)
    top3_data = read_json(day_dir / "top3.json", {"top3": []})
    top3 = top3_data.get("top3", [])
    if not top3:
        raise RuntimeError(f"No top3.json found in {day_dir}. Run Stage 2 first.")

    items = []
    for entry in top3:
        t_path = day_dir / entry["transcript_file"]
        t_text = t_path.read_text(encoding="utf-8") if t_path.exists() else ""
        items.append({**entry, "transcript_text": t_text[:3500]})

    if mock:
        print("[stage-3] Running in --mock mode: generating 4-part structural breakdown...")
        result = _mock_breakdown(items)
    else:
        client = GeminiClient()
        print("[stage-3] Calling Gemini API for 4-part structural breakdown...")
        result = client.generate_json(
            prompt=_build_prompt(items),
            system_instruction=SYSTEM_PROMPT,
            temperature=0.4,
        )
        result["generated_at_utc"] = now_utc().isoformat()

    out_path = day_dir / "breakdown.json"
    write_json(out_path, result)
    print(f"[stage-3] Saved 4-part breakdown -> {out_path}")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 3: Dissect top 3 transcripts into 4-part structure.")
    parser.add_argument("--date", default=None)
    parser.add_argument("--mock", action="store_true")
    args = parser.parse_args()
    breakdown_scripts(date_str=args.date, mock=args.mock)


if __name__ == "__main__":
    main()
