"""Stage 4 — Style-Matched & Data-Informed Fresh Script + Interactive Scene Plan.

Reads config/my_style.md, state/performance_memory.json, and Stage 3 breakdown.json
(plus optional Gmail EDIT: feedback) to generate ONE original 30–45 second
Dhruv Rathee-style easy-English script + YouTube Shorts metadata + scene-by-scene
documentary motion-graphics & SFX cues.
Writes fresh_script.md and script_plan.json.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from scripts.core.config import STYLE_GUIDE_PATH, get_day_dir, now_utc
from scripts.core.gemini_client import GeminiClient
from scripts.core.state_store import load_jobs, load_performance_memory, read_json, write_json

SCENE_TEMPLATES_DOC = """
Available Remotion animated motion-graphics templates (vary them across scenes so visuals change every 2–3 seconds!):
1. "broll_kinetic": Full-bleed moving HD Pixabay B-roll video with vignette, light-leak, animated category pill + SVG icon + bold headline with sweeping yellow highlighter.
   Extra fields: {"badge": "SCIENCE EXPLAINED", "headline": "SHORT PUNCHY TITLE", "highlight_word": "KEY WORD"}
2. "news_clipping": Tilted archival newspaper clipping with animated sweeping yellow highlighter & slamming "VERIFIED" stamp over moving B-roll.
   Extra fields: {"source": "AVIATION ARCHIVE · 2024", "headline": "Article Headline Here", "quote": "Short real evidence line...", "highlight_phrase": "exact phrase to highlight"}
3. "stat_counter": Animated spring number counter (counts up smoothly!) + 4-bar rising chart over darkened moving B-roll — ALWAYS use whenever the script mentions numbers, percentages, dollars, or dates!
   Extra fields: {"stat_value": 87, "stat_prefix": "", "stat_suffix": "%", "stat_label": "of people miss this detail", "bar_pct": 87, "sub_note": "Source: Industry study"}
4. "comparison_split": 3D-tilted MYTH vs REALITY (or THEN vs NOW) cards slamming in with a spring-popping center VS medallion.
   Extra fields: {"top_label": "WHAT PEOPLE THINK", "top_text": "Short myth text", "bottom_label": "THE REAL TRUTH", "bottom_text": "Short real fact"}
5. "timeline_map": Animated dossier timeline with a glowing yellow progress beam shooting across 3 milestone dots.
   Extra fields: {"location_tag": "WORLDWIDE · TIMELINE", "milestones": [{"year": "1954", "text": "Short step 1"}, {"year": "1972", "text": "Short step 2"}, {"year": "TODAY", "text": "Short step 3"}]}
6. "fact_callout": 3D-tilted glowing callout card + animated hand-drawn red SVG circle & curved red arrow pointing at the focal detail.
   Extra fields: {"tag": "KEY TAKEAWAY", "statement": "Short clear reveal sentence", "circled_word": "ONE WORD"}

Extra Remotion motion-graphics fields for EVERY scene:
- "visual_cuts": array of 2 short concrete moving-video search queries for Pixabay Videos API (2–3 visual action nouns each, e.g. ["airplane takeoff clouds", "cockpit instruments night"]).
- "transition": "whip_pan" | "zoom_cut" | "slide_left" | "flash_cut" | "scale_pop"
- "icon_hint": "globe" | "brain" | "bolt" | "chart" | "warning" | "clock" | "rocket" | "shield" | "money" | "search" | "arrow_up" | "eye"
"""


def _build_generation_prompt(
    style_guide: str,
    memory: dict[str, Any],
    breakdown: dict[str, Any],
    recent_titles: list[str],
    edit_feedback: str | None = None,
    previous_plan: dict[str, Any] | None = None,
) -> str:
    feedback_section = ""
    if edit_feedback:
        feedback_section = f"""
=== URGENT REVISION REQUEST FROM CREATOR ===
The creator reviewed the previous draft and replied:
"EDIT: {edit_feedback}"

Previous script plan to revise:
{json.dumps(previous_plan or {}, indent=2)[:2800]}

Apply the creator's feedback faithfully while keeping all style rules, easy English, and animated motion graphics intact!
"""

    return f"""You are a world-class educational YouTube Shorts writer & Remotion motion-graphics director (Dhruv Rathee / Vox / Johnny Harris style).

=== CREATOR STYLE GUIDE ===
{style_guide}

=== CHANNEL SELF-LEARNING PERFORMANCE MEMORY ===
{json.dumps(memory, indent=2)}

=== TODAY'S VIRAL STRUCTURAL BREAKDOWN ===
{json.dumps(breakdown, indent=2)[:3500]}

=== RECENTLY PRODUCED TITLES (DO NOT REPEAT THESE TOPICS) ===
{json.dumps(recent_titles[-15:], indent=2)}
{feedback_section}

=== VISUAL SCENE TEMPLATES ===
{SCENE_TEMPLATES_DOC}

TASK:
Create ONE completely original, fact-checked, 30–38 second (80–100 spoken words) educational Short in VERY EASY, SIMPLE ENGLISH.
- Double down on winning sub-niches/hooks from performance memory (80% proven, 20% fresh angle) and strictly avoid any patterns listed in `avoid_patterns`.
- NEVER copy any of the 3 viral transcripts—use their structural rhythm to explain a FRESH, fascinating real-world topic!
- Break the narration into 6 to 7 tight visual scenes (4–6 seconds each).
- For EVERY scene, provide `visual_query` (primary Pixabay HD video keywords), `visual_cuts` (2 distinct 2–3 word moving-footage queries for fast 2–4s cuts!), `transition`, `icon_hint`, and a varied `template` (use `stat_counter` or `comparison_split` whenever numbers, percentages, or dates are spoken!).
- For EVERY scene, choose an `sfx` cue: "whoosh" | "pop" | "highlighter" | "tick" | "riser" | "none".

Return ONLY valid JSON with this exact schema:
{{
  "topic_category": "everyday_science | psychology_mind | hidden_history | geopolitics_world | mysteries_explained | money_economics",
  "hook_style": "shocking_question | myth_buster | hidden_fact | counterintuitive_stat",
  "target_duration_sec": 34,
  "cover_hook": "3 TO 5 BOLD UPPERCASE WORDS",
  "cover_highlight_word": "ONE_WORD",
  "youtube_title": "Catchy curiosity title under 58 chars #Shorts",
  "youtube_description": "2-3 simple lines explaining the topic + engaging question + #Shorts #Facts #Explained",
  "youtube_tags": ["tag1", "tag2", "tag3", "tag4", "tag5", "tag6", "shorts", "facts"],
  "why_chosen_summary": "1-2 sentences explaining how performance_memory and today's viral patterns shaped this topic & hook.",
  "parts": {{
    "01_hook": "0-3s spoken lines...",
    "02_setup_mystery": "3-8s spoken lines...",
    "03_twist_explanation": "8-26s spoken lines...",
    "04_cta": "26-34s spoken lines..."
  }},
  "scenes": [
    {{
      "scene_id": 1,
      "part": "01_hook",
      "chapter_label": "01 · THE HOOK",
      "narration": "Exact simple English spoken sentences for this scene.",
      "visual_query": "2-3 moving video nouns for Pixabay",
      "visual_cuts": ["first moving shot query", "second moving shot query"],
      "transition": "zoom_cut",
      "icon_hint": "bolt",
      "template": "broll_kinetic",
      "sfx": "riser",
      "accent_color": "#FFD60A",
      "template_data": {{
        "badge": "EVERYDAY MYSTERY",
        "headline": "WHY DOES THIS HAPPEN?",
        "highlight_word": "WHY"
      }}
    }}
  ]
}}
"""


def _mock_script_plan(edit_feedback: str | None = None) -> dict[str, Any]:
    """High-craft Dhruv Rathee-style easy-English script for deterministic --mock testing."""
    title = "Why Supermarket Prices Always End In 99 #Shorts"
    if edit_feedback:
        title = "The 99-Cent Brain Trick Every Store Uses #Shorts"

    scenes = [
        {
            "scene_id": 1,
            "part": "01_hook",
            "chapter_label": "01 · THE HOOK",
            "narration": "Why does almost everything you buy cost 9 dollars 99 instead of 10?",
            "visual_query": "supermarket shopping price tag aisle",
            "template": "broll_headline",
            "sfx": "whoosh",
            "accent_color": "#FFD60A",
            "template_data": {
                "badge": "PSYCHOLOGY EXPLAINED",
                "headline": "WHY $9.99 INSTEAD OF $10?",
                "highlight_word": "$9.99",
            },
        },
        {
            "scene_id": 2,
            "part": "02_setup_mystery",
            "chapter_label": "02 · THE MYTH",
            "narration": "You might think one tiny penny makes zero difference to a smart adult. Right?",
            "visual_query": "coins currency wallet hands",
            "template": "comparison_split",
            "sfx": "pop",
            "accent_color": "#22C55E",
            "template_data": {
                "top_label": "WHAT WE THINK",
                "top_text": "1 cent is basically nothing.",
                "bottom_label": "WHAT OUR BRAIN SEES",
                "bottom_text": "A completely cheaper price!",
            },
        },
        {
            "scene_id": 3,
            "part": "03_twist_explanation",
            "chapter_label": "03 · BRAIN TRICK",
            "narration": "Psychologists call this the Left-Digit Effect. Because we read left to right, your brain locks onto the first number fast.",
            "visual_query": "human brain science research book",
            "template": "news_clipping",
            "sfx": "highlighter",
            "accent_color": "#FFD60A",
            "template_data": {
                "source": "JOURNAL OF CONSUMER RESEARCH",
                "headline": "How One Cent Hacks Human Decision Making",
                "quote": "Shoppers anchor heavily on the leftmost digit before reading the rest of the price.",
                "highlight_phrase": "anchor heavily on the leftmost digit",
            },
        },
        {
            "scene_id": 4,
            "part": "03_twist_explanation",
            "chapter_label": "03 · REAL PROOF",
            "narration": "In real retail tests, dropping a shirt from 34 dollars to 39 dollars actually sold 24 percent MORE when priced ending in 9.",
            "visual_query": "clothing store retail shopping mall",
            "template": "stat_counter",
            "sfx": "tick",
            "accent_color": "#38BDF8",
            "template_data": {
                "stat_value": 24,
                "stat_prefix": "+",
                "stat_suffix": "%",
                "stat_label": "HIGHER SALES WITH .99 PRICING",
                "bar_pct": 78,
                "sub_note": "MIT & University of Chicago field study",
            },
        },
        {
            "scene_id": 5,
            "part": "03_twist_explanation",
            "chapter_label": "03 · HIDDEN ORIGIN",
            "narration": "Wait, it started in 1875 for a totally different reason. Store owners wanted cashiers to open the cash register to give one cent back, so staff could not pocket cash.",
            "visual_query": "vintage cash register antique shop",
            "template": "timeline_map",
            "sfx": "riser",
            "accent_color": "#F97316",
            "template_data": {
                "location_tag": "CHICAGO · RETAIL HISTORY",
                "milestones": [
                    {"year": "1875", "text": "Used to force cashiers to open registers"},
                    {"year": "1930s", "text": "Stores notice buyers spend much more"},
                    {"year": "TODAY", "text": "Used on 60% of all retail tags"},
                ],
            },
        },
        {
            "scene_id": 6,
            "part": "04_cta",
            "chapter_label": "04 · THINK ABOUT IT",
            "narration": "Next time you see 9.99, just round it up in your head first. Do you still fall for this trick? Tell me in the comments!",
            "visual_query": "grocery checkout receipt person",
            "template": "fact_callout",
            "sfx": "pop",
            "accent_color": "#22C55E",
            "template_data": {
                "tag": "SMART HABIT",
                "statement": "Always round .99 UP before you decide to buy.",
                "circled_word": "UP",
            },
        },
    ]

    return {
        "generated_at_utc": now_utc().isoformat(),
        "topic_category": "psychology_mind",
        "hook_style": "shocking_question",
        "target_duration_sec": 38,
        "youtube_title": title,
        "youtube_description": (
            "Why does almost everything cost $9.99 instead of $10? "
            "It started as an anti-theft trick in 1875 and turned into one of the biggest psychology hacks in history!\n\n"
            "Do you round prices up in your head? Comment below!\n"
            "#Shorts #Psychology #Facts #Explained"
        ),
        "youtube_tags": [
            "psychology",
            "supermarket tricks",
            "why prices end in 99",
            "left digit effect",
            "explained",
            "facts",
            "shorts",
            "educational",
        ],
        "why_chosen_summary": (
            "Selected psychology_mind + shocking_question hook because performance_memory shows "
            "everyday psychology explainers achieve 83%+ retention and strong comment engagement."
        ),
        "edit_feedback_applied": edit_feedback or "",
        "parts": {
            "01_hook": scenes[0]["narration"],
            "02_setup_mystery": scenes[1]["narration"],
            "03_twist_explanation": " ".join(s["narration"] for s in scenes[2:5]),
            "04_cta": scenes[5]["narration"],
        },
        "scenes": scenes,
    }


def _render_markdown(plan: dict[str, Any]) -> str:
    parts = plan.get("parts", {})
    lines = [
        f"# {plan.get('youtube_title', 'Untitled Short')}",
        "",
        f"- **Sub-niche:** `{plan.get('topic_category')}`",
        f"- **Hook Style:** `{plan.get('hook_style')}`",
        f"- **Target Duration:** ~{plan.get('target_duration_sec', 38)}s",
        f"- **Why Chosen:** {plan.get('why_chosen_summary', '')}",
        "",
        "## 4-Part Script",
        f"### 01 HOOK (0–3s)\n{parts.get('01_hook', '')}",
        "",
        f"### 02 SETUP / MYSTERY (3–9s)\n{parts.get('02_setup_mystery', '')}",
        "",
        f"### 03 TWIST / EXPLANATION (9–32s)\n{parts.get('03_twist_explanation', '')}",
        "",
        f"### 04 CTA (32–40s)\n{parts.get('04_cta', '')}",
        "",
        "## YouTube Metadata",
        f"**Title:** {plan.get('youtube_title', '')}",
        "",
        f"**Description:**\n{plan.get('youtube_description', '')}",
        "",
        f"**Tags:** {', '.join(plan.get('youtube_tags', []))}",
        "",
        "## Scene-by-Scene Visual & SFX Plan",
    ]
    for sc in plan.get("scenes", []):
        lines.append(
            f"- **Scene {sc.get('scene_id')} (`{sc.get('template')}` | SFX: `{sc.get('sfx')}` | Query: `{sc.get('visual_query')}`):** "
            f"{sc.get('narration')}"
        )
    return "\n".join(lines) + "\n"


def generate_script(
    date_str: str | None = None,
    mock: bool = False,
    edit_feedback: str | None = None,
    memory_override: dict[str, Any] | None = None,
) -> Path:
    day_dir = get_day_dir(date_str)
    style_guide = STYLE_GUIDE_PATH.read_text(encoding="utf-8") if STYLE_GUIDE_PATH.exists() else ""
    memory = memory_override or load_performance_memory()
    breakdown = read_json(day_dir / "breakdown.json", {})
    jobs_state = load_jobs()
    recent_titles = [j.get("title", "") for j in jobs_state.get("jobs", []) if j.get("title")]

    prev_plan = read_json(day_dir / "script_plan.json", None) if edit_feedback else None

    if mock:
        print("[stage-4] Running in --mock mode: generating Dhruv Rathee-style easy-English script plan...")
        plan = _mock_script_plan(edit_feedback=edit_feedback)
    else:
        client = GeminiClient()
        print("[stage-4] Calling Gemini API to write style-matched, data-informed script & scene plan...")
        plan = client.generate_json(
            prompt=_build_generation_prompt(
                style_guide=style_guide,
                memory=memory,
                breakdown=breakdown,
                recent_titles=recent_titles,
                edit_feedback=edit_feedback,
                previous_plan=prev_plan,
            ),
            temperature=0.75,
        )
        plan["generated_at_utc"] = now_utc().isoformat()
        if edit_feedback:
            plan["edit_feedback_applied"] = edit_feedback
        # Ensure #Shorts tag in title or description
        if "#shorts" not in (plan.get("youtube_title", "") + plan.get("youtube_description", "")).lower():
            plan["youtube_description"] = (plan.get("youtube_description", "") + "\n#Shorts").strip()

    plan_path = day_dir / "script_plan.json"
    md_path = day_dir / "fresh_script.md"
    write_json(plan_path, plan)
    md_path.write_text(_render_markdown(plan), encoding="utf-8")
    print(f"[stage-4] Saved script plan -> {plan_path} & {md_path}")
    return plan_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 4: Generate style-matched easy-English script & scene plan.")
    parser.add_argument("--date", default=None)
    parser.add_argument("--mock", action="store_true")
    parser.add_argument("--feedback", default=None, help="Optional creator EDIT: feedback for regeneration.")
    args = parser.parse_args()
    generate_script(date_str=args.date, mock=args.mock, edit_feedback=args.feedback)


if __name__ == "__main__":
    main()
