"""Stage 1 Batch Generator — Daily 6-Option Pitch Generator & Summary Emailer.

Generates 6 completely distinct, zero-duplicate 30-40s Dhruv Rathee-style easy-English
Short concepts across 6 sub-niches:
  1. everyday_science  (Everyday Science)
  2. psychology_mind   (Psychology / Mind)
  3. weird_history     (Weird History)
  4. tech_space        (Tech / Space)
  5. geopolitics_world (Geopolitics / World)
  6. human_body        (Human Body)

Saves full scripts, metadata (title, description, hashtags, tags), cover hooks,
and scene-by-scene visual/SFX plans into `batches/YYYY-MM-DD.json`, backs up to
Google Drive, records the batch in `state/jobs.json`, and emails ONE clean
6-option summary pitch to GMAIL_USER.
"""

from __future__ import annotations

import argparse
import json
import re
import uuid
from pathlib import Path
from typing import Any

from scripts.core.config import (
    BATCHES_DIR,
    STYLE_GUIDE_PATH,
    get_batch_path,
    get_day_dir,
    now_utc,
    today_pkt_str,
)
from scripts.core.gemini_client import GeminiClient
from scripts.core.state_store import (
    load_jobs,
    load_performance_memory,
    read_json,
    save_jobs,
    write_json,
)
from scripts.generate_script import SCENE_TEMPLATES_DOC

SIX_SUBNICHES: list[tuple[str, str, str]] = [
    ("everyday_science", "Everyday Science", "Surprising physics, chemistry, and everyday objects explained simply"),
    ("psychology_mind", "Psychology / Mind", "Cognitive biases, brain tricks, habits, and human behavior"),
    ("weird_history", "Weird History", "Bizarre true historical events, forgotten inventions, and crazy coincidences"),
    ("tech_space", "Tech / Space", "Mind-blowing space discoveries, satellites, engineering, and hidden tech secrets"),
    ("geopolitics_world", "Geopolitics / World", "Strange borders, world maps, countries, trade routes, and global economics"),
    ("human_body", "Human Body", "Fascinating biology, reflexes, sleep, senses, and hidden body facts"),
]


def _collect_previous_topics() -> list[str]:
    """Gather all previously pitched, pending, and published titles so nothing repeats."""
    seen: set[str] = set()
    titles: list[str] = []

    def _add(title: str | None) -> None:
        t = (title or "").strip()
        if not t:
            return
        key = re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
        if key and key not in seen:
            seen.add(key)
            titles.append(t)

    jobs_state = load_jobs()
    for j in jobs_state.get("jobs", []):
        _add(j.get("title"))

    if BATCHES_DIR.exists():
        for bfile in sorted(BATCHES_DIR.glob("*.json"))[-30:]:
            bdata = read_json(bfile, {})
            for opt in bdata.get("options", []):
                _add(opt.get("youtube_title"))
                _add(opt.get("cover_hook"))
            for lopt in bdata.get("longform_options", []):
                _add(lopt.get("title"))
                _add(lopt.get("topic"))

    return titles[-120:]


def _build_wave_prompt(
    niches_subset: list[tuple[str, str, str]],
    start_option_num: int,
    style_guide: str,
    memory: dict[str, Any],
    breakdown: dict[str, Any],
    avoid_titles: list[str],
) -> str:
    niche_lines = "\n".join(
        f"  - Option #{start_option_num + idx}: topic_category=`{code}` ({label}) — {desc}"
        for idx, (code, label, desc) in enumerate(niches_subset)
    )
    return f"""You are a world-class educational YouTube Shorts writer & documentary motion-graphics director (Dhruv Rathee / Vox / Johnny Harris style).

=== CREATOR STYLE GUIDE ===
{style_guide}

=== CHANNEL SELF-LEARNING PERFORMANCE MEMORY ===
{json.dumps(memory, indent=2)}

=== TODAY'S VIRAL STRUCTURAL PATTERNS ===
{json.dumps(breakdown, indent=2)[:2400]}

=== PREVIOUSLY USED / PITCHED TOPICS (STRICTLY DO NOT REPEAT OR PARAPHRASE ANY OF THESE!) ===
{json.dumps(avoid_titles, indent=2)}

=== VISUAL SCENE TEMPLATES ===
{SCENE_TEMPLATES_DOC}

TASK:
Generate EXACTLY {len(niches_subset)} completely original, fact-checked, **28–36 second** (~75–95 spoken words each — the viral YouTube Shorts sweet spot!) educational Shorts in VERY EASY, SIMPLE ENGLISH — one for each sub-niche below:
{niche_lines}

REQUIREMENTS FOR EVERY OPTION:
- Completely unique topic (ZERO overlap with the avoid list or with the other options!).
- Easy, conversational English (short 6–12 word sentences, zero jargon).
- **Zero dead outro / Seamless Loop:** NEVER say "Thanks for watching" or "Bye". End sharply on an effortless 1-tap comment question ("Yes or No? Comment below!") so retention stays >95%.
- `youtube_title`: High-CTR curiosity-gap title **under 58 chars** (never spoil the twist!), includes `#Shorts`.
- `alt_titles`: 2 alternative high-CTR title ideas under 58 chars (for A/B title testing if CTR starts low).
- `engagement_comment`: 1 short, debate-sparking comment to auto-post immediately under the Short to boost early comments!
- `cover_hook`: A punchy **3 to 5 word** ALL-CAPS thumbnail title hook that complements (does NOT verbatim repeat) the title (NO emojis, NO hashtags).
- `cover_highlight_word`: EXACTLY ONE impactful word from `cover_hook` to highlight in warm gold/amber on the cover thumbnail.
- 5 to 6 visual scenes per Short (5–6 seconds each) using varied templates (use `stat_counter` or `comparison_split` whenever numbers, percentages, or dates appear!) and include `visual_cuts` (2 short 2–3 word Pixabay moving-video queries), `transition`, and `icon_hint` for every scene.

Return ONLY valid JSON matching this exact schema:
{{
  "options": [
    {{
      "option_number": {start_option_num},
      "topic_category": "{niches_subset[0][0]}",
      "sub_niche_label": "{niches_subset[0][1]}",
      "hook_style": "shocking_question | myth_buster | hidden_fact | counterintuitive_stat",
      "target_duration_sec": 32,
      "cover_hook": "3 TO 5 BOLD WORDS",
      "cover_highlight_word": "ONE_WORD",
      "one_line_hook": "Single scroll-stopping opening sentence.",
      "youtube_title": "High-CTR curiosity title under 58 chars #Shorts",
      "alt_titles": ["Alt high-CTR title 1 #Shorts", "Alt high-CTR title 2 #Shorts"],
      "engagement_comment": "Quick debate question for comments (Yes/No or A vs B)!",
      "youtube_description": "2-3 simple lines + question for comments + hashtags",
      "youtube_hashtags": ["#Shorts", "#Facts", "#Explained", "#Science"],
      "youtube_tags": ["tag1", "tag2", "tag3", "tag4", "shorts", "facts"],
      "why_chosen_summary": "1 sentence on why this topic hooks viewers.",
      "parts": {{
        "01_hook": "0-3s hook lines...",
        "02_setup_mystery": "3-8s mystery lines...",
        "03_twist_explanation": "8-26s clear reveal lines...",
        "04_cta": "26-35s comment question + follow CTA..."
      }},
      "scenes": [
        {{
          "scene_id": 1,
          "part": "01_hook",
          "chapter_label": "01 · THE HOOK",
          "narration": "Exact spoken lines for scene 1.",
          "visual_query": "2-3 moving video nouns for Pixabay",
          "visual_cuts": ["first moving shot query", "second moving shot query"],
          "transition": "zoom_cut",
          "icon_hint": "bolt",
          "template": "broll_kinetic",
          "sfx": "riser",
          "accent_color": "#F59E0B",
          "template_data": {{
            "badge": "EVERYDAY SCIENCE",
            "headline": "SHORT PUNCHY HEADLINE",
            "highlight_word": "PUNCHY"
          }}
        }}
      ]
    }}
  ]
}}
"""


def _mock_six_options() -> list[dict[str, Any]]:
    """6 distinct high-craft Dhruv Rathee-style mock Shorts across all 6 sub-niches."""
    return [
        {
            "option_number": 1,
            "topic_category": "everyday_science",
            "sub_niche_label": "Everyday Science",
            "hook_style": "shocking_question",
            "target_duration_sec": 34,
            "cover_hook": "WHY AIRPLANE WINDOWS HAVE HOLES",
            "cover_highlight_word": "HOLES",
            "one_line_hook": "Have you ever noticed that tiny hole at the bottom of every airplane window?",
            "youtube_title": "Why Every Airplane Window Has That Tiny Hole #Shorts",
            "youtube_description": "That tiny hole in an airplane window isn't a flaw—it actually saves your life at 35,000 feet! Did you ever notice it on a flight? Comment below! #Shorts #Science #Aviation #Facts",
            "youtube_hashtags": ["#Shorts", "#Science", "#Aviation", "#Facts", "#Explained"],
            "youtube_tags": ["airplane window hole", "aviation facts", "everyday science", "physics", "shorts", "explained"],
            "why_chosen_summary": "Everyday physical detail everyone has seen triggers instant curiosity and high retention.",
            "parts": {
                "01_hook": "Have you ever noticed that tiny hole at the bottom of every airplane window?",
                "02_setup_mystery": "At 35,000 feet, air outside is freezing and thin. So why drill a hole in the glass?",
                "03_twist_explanation": "Airplane windows actually have three strong layers. That tiny breather hole balances air pressure so only the tough outer pane handles the giant force. It also stops the glass from fogging up with ice.",
                "04_cta": "So that tiny dot is literally protecting the whole cabin! Window seat or aisle seat? Comment below!",
            },
            "scenes": [
                {
                    "scene_id": 1,
                    "part": "01_hook",
                    "chapter_label": "01 · THE HOOK",
                    "narration": "Have you ever noticed that tiny hole at the bottom of every airplane window?",
                    "visual_query": "airplane window clouds sky cabin",
                    "template": "broll_headline",
                    "sfx": "whoosh",
                    "accent_color": "#F59E0B",
                    "template_data": {"badge": "EVERYDAY SCIENCE", "headline": "WHY IS THERE A TINY HOLE?", "highlight_word": "HOLE"},
                },
                {
                    "scene_id": 2,
                    "part": "02_setup_mystery",
                    "chapter_label": "02 · THE MYSTERY",
                    "narration": "At 35,000 feet, air outside is freezing and thin. So why drill a hole in the glass?",
                    "visual_query": "commercial jet flying clouds",
                    "template": "stat_counter",
                    "sfx": "tick",
                    "accent_color": "#38BDF8",
                    "template_data": {"stat_value": 35000, "stat_prefix": "", "stat_suffix": " FT", "stat_label": "CRUISING ALTITUDE PRESSURE GAP", "bar_pct": 85, "sub_note": "Outside temp drops below -50°C"},
                },
                {
                    "scene_id": 3,
                    "part": "03_twist_explanation",
                    "chapter_label": "03 · THE SCIENCE",
                    "narration": "Airplane windows actually have three strong layers. That tiny breather hole balances air pressure so only the tough outer pane handles the giant force.",
                    "visual_query": "aircraft cockpit engineering metal",
                    "template": "comparison_split",
                    "sfx": "pop",
                    "accent_color": "#22C55E",
                    "template_data": {"top_label": "WHAT PEOPLE FEAR", "top_text": "Air leaking out of the plane.", "bottom_label": "WHAT IT ACTUALLY DOES", "bottom_text": "Balances pressure across 3 panes!"},
                },
                {
                    "scene_id": 4,
                    "part": "03_twist_explanation",
                    "chapter_label": "03 · BONUS TRICK",
                    "narration": "It also lets trapped moisture escape so the window never fogs up with frost while you look outside.",
                    "visual_query": "frost window ice crystals",
                    "template": "news_clipping",
                    "sfx": "highlighter",
                    "accent_color": "#FFD60A",
                    "template_data": {"source": "BOEING ENGINEERING MANUAL", "headline": "The Bleed Hole Safety System", "quote": "The small breather hole equalizes cabin pressure and prevents condensation between panes.", "highlight_phrase": "equalizes cabin pressure"},
                },
                {
                    "scene_id": 5,
                    "part": "04_cta",
                    "chapter_label": "04 · YOUR TURN",
                    "narration": "So that tiny dot is literally protecting the whole cabin! Window seat or aisle seat? Comment below!",
                    "visual_query": "passenger airplane cabin seats",
                    "template": "fact_callout",
                    "sfx": "pop",
                    "accent_color": "#F59E0B",
                    "template_data": {"tag": "NEXT FLIGHT", "statement": "That tiny hole is a lifesaving pressure valve.", "circled_word": "valve"},
                },
            ],
        },
        {
            "option_number": 2,
            "topic_category": "psychology_mind",
            "sub_niche_label": "Psychology / Mind",
            "hook_style": "myth_buster",
            "target_duration_sec": 34,
            "cover_hook": "WHY ELEVATORS ALWAYS HAVE MIRRORS",
            "cover_highlight_word": "MIRRORS",
            "one_line_hook": "Ever wondered why almost every elevator in the world has a giant mirror inside?",
            "youtube_title": "The Clever Psychology Behind Elevator Mirrors #Shorts",
            "youtube_description": "Elevator mirrors aren't just for checking your hair—they were installed to hack your sense of time! Do you check yourself in elevator mirrors? Comment below! #Shorts #Psychology #Facts",
            "youtube_hashtags": ["#Shorts", "#Psychology", "#MindTricks", "#Facts", "#Explained"],
            "youtube_tags": ["elevator mirrors psychology", "perception of time", "human mind", "psychology facts", "shorts"],
            "why_chosen_summary": "Relatable daily psychology hack with a surprising real historical backstory.",
            "parts": {
                "01_hook": "Ever wondered why almost every elevator in the world has a giant mirror inside?",
                "02_setup_mystery": "In the 1950s, tall office buildings grew fast and people kept complaining that elevators were way too slow.",
                "03_twist_explanation": "Upgrading the motors cost millions. So psychologists suggested a cheap trick: put mirrors inside. When people look at themselves, their brains stay busy and the wait feels twice as fast.",
                "04_cta": "They didn't make elevators faster—they just tricked your brain! Do you always check the mirror? Comment yes or no!",
            },
            "scenes": [
                {
                    "scene_id": 1,
                    "part": "01_hook",
                    "chapter_label": "01 · THE HOOK",
                    "narration": "Ever wondered why almost every elevator in the world has a giant mirror inside?",
                    "visual_query": "modern elevator lobby building interior",
                    "template": "broll_headline",
                    "sfx": "whoosh",
                    "accent_color": "#F59E0B",
                    "template_data": {"badge": "PSYCHOLOGY", "headline": "WHY MIRRORS IN ELEVATORS?", "highlight_word": "MIRRORS"},
                },
                {
                    "scene_id": 2,
                    "part": "02_setup_mystery",
                    "chapter_label": "02 · 1950s PROBLEM",
                    "narration": "In the 1950s, tall office buildings grew fast and people kept complaining that elevators were way too slow.",
                    "visual_query": "skyscraper city architecture downtown",
                    "template": "timeline_map",
                    "sfx": "riser",
                    "accent_color": "#38BDF8",
                    "template_data": {"location_tag": "NEW YORK · 1950s BOOM", "milestones": [{"year": "1950s", "text": "Skyscrapers get much taller"}, {"year": "PROBLEM", "text": "Tenants complain wait is too slow"}, {"year": "SOLUTION", "text": "Psychologists add cheap mirrors"}]},
                },
                {
                    "scene_id": 3,
                    "part": "03_twist_explanation",
                    "chapter_label": "03 · BRAIN HACK",
                    "narration": "Upgrading the motors cost millions. So psychologists suggested a cheap trick: put mirrors inside. When people look at themselves, their brains stay busy and the wait feels twice as fast.",
                    "visual_query": "mirror reflection person face",
                    "template": "comparison_split",
                    "sfx": "pop",
                    "accent_color": "#22C55E",
                    "template_data": {"top_label": "ENGINEERING FIX", "top_text": "Millions for faster motors.", "bottom_label": "PSYCHOLOGY FIX", "bottom_text": "Mirrors make time fly 2x faster!"},
                },
                {
                    "scene_id": 4,
                    "part": "04_cta",
                    "chapter_label": "04 · THINK ABOUT IT",
                    "narration": "They didn't make elevators faster—they just tricked your brain! Do you always check the mirror? Comment yes or no!",
                    "visual_query": "office worker smiling elevator",
                    "template": "fact_callout",
                    "sfx": "pop",
                    "accent_color": "#FFD60A",
                    "template_data": {"tag": "MIND TRICK", "statement": "Occupied time always feels shorter than empty time.", "circled_word": "shorter"},
                },
            ],
        },
        {
            "option_number": 3,
            "topic_category": "weird_history",
            "sub_niche_label": "Weird History",
            "hook_style": "hidden_fact",
            "target_duration_sec": 35,
            "cover_hook": "WHY NO FLAG HAS PURPLE",
            "cover_highlight_word": "PURPLE",
            "one_line_hook": "Look at all 195 country flags on Earth—almost NONE of them use the color purple!",
            "youtube_title": "Why Almost No Country Flag Uses Purple #Shorts",
            "youtube_description": "Out of 195 national flags, barely two tiny details use purple. The bizarre 3,000-year-old sea-snail reason will surprise you! #Shorts #History #Flags #Facts",
            "youtube_hashtags": ["#Shorts", "#History", "#Flags", "#WeirdHistory", "#Facts"],
            "youtube_tags": ["purple flag history", "weird history", "tyrian purple", "country flags", "shorts"],
            "why_chosen_summary": "Visual trivia mystery backed by a vivid ancient economic fact.",
            "parts": {
                "01_hook": "Look at all 195 country flags on Earth—almost NONE of them use the color purple!",
                "02_setup_mystery": "You see red, blue, green, and yellow everywhere. So why did whole empires avoid purple?",
                "03_twist_explanation": "Before 1856, purple dye came from one rare sea snail in the Mediterranean. It took 10,000 snails to make just one gram of dye! Purple cost more than pure gold, so no country could afford purple flags.",
                "04_cta": "Today only Dominica and Nicaragua have tiny touches of purple. What is your favorite flag? Comment below!",
            },
            "scenes": [
                {
                    "scene_id": 1,
                    "part": "01_hook",
                    "chapter_label": "01 · THE HOOK",
                    "narration": "Look at all 195 country flags on Earth—almost NONE of them use the color purple!",
                    "visual_query": "world flags united nations banners",
                    "template": "broll_headline",
                    "sfx": "whoosh",
                    "accent_color": "#F59E0B",
                    "template_data": {"badge": "WEIRD HISTORY", "headline": "WHY NO PURPLE FLAGS?", "highlight_word": "PURPLE"},
                },
                {
                    "scene_id": 2,
                    "part": "02_setup_mystery",
                    "chapter_label": "02 · RARE COLOR",
                    "narration": "You see red, blue, green, and yellow everywhere. So why did whole empires avoid purple?",
                    "visual_query": "ancient roman empire ruins history",
                    "template": "news_clipping",
                    "sfx": "highlighter",
                    "accent_color": "#FFD60A",
                    "template_data": {"source": "ANCIENT TRADE ARCHIVE", "headline": "Worth More Than Its Weight In Gold", "quote": "Tyrian purple dye was reserved strictly for emperors because common nations could not afford it.", "highlight_phrase": "reserved strictly for emperors"},
                },
                {
                    "scene_id": 3,
                    "part": "03_twist_explanation",
                    "chapter_label": "03 · SEA SNAILS",
                    "narration": "Before 1856, purple dye came from one rare sea snail in the Mediterranean. It took 10,000 snails to make just one gram of dye! Purple cost more than pure gold, so no country could afford purple flags.",
                    "visual_query": "sea shell snail ocean coast",
                    "template": "stat_counter",
                    "sfx": "tick",
                    "accent_color": "#A855F7",
                    "template_data": {"stat_value": 10000, "stat_prefix": "", "stat_suffix": "", "stat_label": "SEA SNAILS FOR 1 GRAM OF PURPLE DYE", "bar_pct": 94, "sub_note": "Synthetic purple wasn't invented until 1856"},
                },
                {
                    "scene_id": 4,
                    "part": "04_cta",
                    "chapter_label": "04 · FUN FACT",
                    "narration": "Today only Dominica and Nicaragua have tiny touches of purple. What is your favorite flag? Comment below!",
                    "visual_query": "world globe map colorful",
                    "template": "fact_callout",
                    "sfx": "pop",
                    "accent_color": "#22C55E",
                    "template_data": {"tag": "ONLY 2 FLAGS", "statement": "Dominica and Nicaragua are the tiny purple exceptions!", "circled_word": "tiny"},
                },
            ],
        },
        {
            "option_number": 4,
            "topic_category": "tech_space",
            "sub_niche_label": "Tech / Space",
            "hook_style": "counterintuitive_stat",
            "target_duration_sec": 34,
            "cover_hook": "SPACE SMELLS LIKE BURNT STEAK",
            "cover_highlight_word": "STEAK",
            "one_line_hook": "Space is a silent vacuum—so how do astronauts know it smells like burnt steak?",
            "youtube_title": "What Outer Space Actually Smells Like! #Shorts",
            "youtube_description": "Astronauts say outer space smells like seared steak, hot metal, and welding smoke. Here is the wild chemistry behind it! #Shorts #Space #NASA #Science",
            "youtube_hashtags": ["#Shorts", "#Space", "#NASA", "#Tech", "#Science"],
            "youtube_tags": ["what does space smell like", "astronaut facts", "nasa spacewalk", "space science", "shorts"],
            "why_chosen_summary": "Sensory space paradox that hooks viewers immediately.",
            "parts": {
                "01_hook": "Space is a silent vacuum—so how do astronauts know it smells like burnt steak?",
                "02_setup_mystery": "Of course you cannot take off your helmet outside. You would lose consciousness in seconds.",
                "03_twist_explanation": "After every spacewalk, tiny space particles stick to astronauts' spacesuits. Once back inside the station, they remove their helmets and smell hot metal, welding fumes, and seared steak—leftover molecules from dying stars!",
                "04_cta": "NASA even hired a chemist to recreate the scent for training. Would you smell outer space? Comment below!",
            },
            "scenes": [
                {
                    "scene_id": 1,
                    "part": "01_hook",
                    "chapter_label": "01 · THE HOOK",
                    "narration": "Space is a silent vacuum—so how do astronauts know it smells like burnt steak?",
                    "visual_query": "astronaut spacewalk earth orbit nasa",
                    "template": "broll_headline",
                    "sfx": "whoosh",
                    "accent_color": "#F59E0B",
                    "template_data": {"badge": "TECH & SPACE", "headline": "SPACE SMELLS LIKE STEAK?!", "highlight_word": "STEAK?!"},
                },
                {
                    "scene_id": 2,
                    "part": "02_setup_mystery",
                    "chapter_label": "02 · THE CATCH",
                    "narration": "Of course you cannot take off your helmet outside. You would lose consciousness in seconds.",
                    "visual_query": "international space station orbit",
                    "template": "comparison_split",
                    "sfx": "pop",
                    "accent_color": "#38BDF8",
                    "template_data": {"top_label": "OUTSIDE IN VACUUM", "top_text": "No air to breathe or smell.", "bottom_label": "INSIDE AIRLOCK", "bottom_text": "Suits bring space dust back inside!"},
                },
                {
                    "scene_id": 3,
                    "part": "03_twist_explanation",
                    "chapter_label": "03 · STARDUST",
                    "narration": "After every spacewalk, tiny space particles stick to astronauts' spacesuits. Once back inside the station, they remove their helmets and smell hot metal, welding fumes, and seared steak—leftover molecules from dying stars!",
                    "visual_query": "nebula stars galaxy telescope",
                    "template": "news_clipping",
                    "sfx": "highlighter",
                    "accent_color": "#FFD60A",
                    "template_data": {"source": "NASA ASTRONAUT LOGS", "headline": "The Distinct Metallic Scent Of Orbit", "quote": "Polycyclic aromatic hydrocarbons from dying stars cling to suits and smell like hot welding metal.", "highlight_phrase": "molecules from dying stars"},
                },
                {
                    "scene_id": 4,
                    "part": "04_cta",
                    "chapter_label": "04 · WILD FACT",
                    "narration": "NASA even hired a chemist to recreate the scent for training. Would you smell outer space? Comment below!",
                    "visual_query": "rocket launch space exploration",
                    "template": "fact_callout",
                    "sfx": "pop",
                    "accent_color": "#22C55E",
                    "template_data": {"tag": "REAL NASA TRAINING", "statement": "Dying stars actually smell like smoky barbecue!", "circled_word": "smoky"},
                },
            ],
        },
        {
            "option_number": 5,
            "topic_category": "geopolitics_world",
            "sub_niche_label": "Geopolitics / World",
            "hook_style": "hidden_fact",
            "target_duration_sec": 35,
            "cover_hook": "WHY PLANES AVOID TIBET",
            "cover_highlight_word": "TIBET",
            "one_line_hook": "Open any live flight tracker and you will notice a massive empty hole over Tibet!",
            "youtube_title": "Why Almost NO Planes Fly Over Tibet! #Shorts",
            "youtube_description": "Thousands of flights cross Asia daily, yet nearly every single one flies around the Tibetan Plateau. Here is the real life-or-death reason! #Shorts #Geography #Aviation",
            "youtube_hashtags": ["#Shorts", "#Geography", "#Geopolitics", "#Aviation", "#Facts"],
            "youtube_tags": ["why planes dont fly over tibet", "geography explained", "himalayas flights", "geopolitics", "shorts"],
            "why_chosen_summary": "High-performing aviation + map mystery in Dhruv Rathee explainer style.",
            "parts": {
                "01_hook": "Open any live flight tracker and you will notice a massive empty hole over Tibet!",
                "02_setup_mystery": "It's not a secret military ban. The real reason is hidden in the mountains below.",
                "03_twist_explanation": "Tibet sits over 14,000 feet high. If a plane loses cabin pressure, pilots must drop to 10,000 feet within 15 minutes so passengers can breathe. Over Tibet, you literally cannot drop low enough without hitting mountains!",
                "04_cta": "Add freezing jet-fuel temperatures and almost zero emergency airports—so airlines simply go around! Did you know this? Follow for more!",
            },
            "scenes": [
                {
                    "scene_id": 1,
                    "part": "01_hook",
                    "chapter_label": "01 · THE HOOK",
                    "narration": "Open any live flight tracker and you will notice a massive empty hole over Tibet!",
                    "visual_query": "himalayas mountains tibet aerial",
                    "template": "broll_headline",
                    "sfx": "whoosh",
                    "accent_color": "#F59E0B",
                    "template_data": {"badge": "WORLD EXPLAINED", "headline": "THE NO-FLY ZONE OVER TIBET", "highlight_word": "TIBET"},
                },
                {
                    "scene_id": 2,
                    "part": "02_setup_mystery",
                    "chapter_label": "02 · THE HEIGHT",
                    "narration": "It's not a secret military ban. The real reason is hidden in the mountains below.",
                    "visual_query": "snowy mountain peaks himalayas",
                    "template": "stat_counter",
                    "sfx": "tick",
                    "accent_color": "#38BDF8",
                    "template_data": {"stat_value": 14800, "stat_prefix": "", "stat_suffix": " FT", "stat_label": "AVERAGE HEIGHT OF TIBETAN PLATEAU", "bar_pct": 92, "sub_note": "Safe emergency breathing altitude is 10,000 ft"},
                },
                {
                    "scene_id": 3,
                    "part": "03_twist_explanation",
                    "chapter_label": "03 · OXYGEN RULE",
                    "narration": "Tibet sits over 14,000 feet high. If a plane loses cabin pressure, pilots must drop to 10,000 feet within 15 minutes so passengers can breathe. Over Tibet, you literally cannot drop low enough without hitting mountains!",
                    "visual_query": "airplane wing flying over mountains",
                    "template": "comparison_split",
                    "sfx": "riser",
                    "accent_color": "#22C55E",
                    "template_data": {"top_label": "EMERGENCY TARGET", "top_text": "Must descend to 10,000 ft fast.", "bottom_label": "TIBET GROUND LEVEL", "bottom_text": "Mountains rise 14,000–29,000 ft!"},
                },
                {
                    "scene_id": 4,
                    "part": "04_cta",
                    "chapter_label": "04 · SMART SAFETY",
                    "narration": "Add freezing jet-fuel temperatures and almost zero emergency airports—so airlines simply go around! Did you know this? Follow for more!",
                    "visual_query": "world map flight route globe",
                    "template": "fact_callout",
                    "sfx": "pop",
                    "accent_color": "#F59E0B",
                    "template_data": {"tag": "AVIATION SAFETY", "statement": "Mountain height + oxygen limits keep planes away.", "circled_word": "oxygen"},
                },
            ],
        },
        {
            "option_number": 6,
            "topic_category": "human_body",
            "sub_niche_label": "Human Body",
            "hook_style": "shocking_question",
            "target_duration_sec": 34,
            "cover_hook": "WHY YOU JERK BEFORE SLEEP",
            "cover_highlight_word": "JERK",
            "one_line_hook": "Why do you suddenly feel like falling and kick awake right before falling asleep?",
            "youtube_title": "Why Your Body Twitches Right Before Sleep! #Shorts",
            "youtube_description": "Ever felt like you're falling off a cliff right as you drift off to sleep? Scientists call it a hypnic jerk—and your brain is actually checking if you're still alive! #Shorts #HumanBody #Sleep",
            "youtube_hashtags": ["#Shorts", "#HumanBody", "#Sleep", "#Biology", "#Facts"],
            "youtube_tags": ["hypnic jerk sleep", "falling feeling before sleep", "human body facts", "brain sleep", "shorts"],
            "why_chosen_summary": "Universal human body sensation almost 70% of viewers personally experience.",
            "parts": {
                "01_hook": "Why do you suddenly feel like falling and kick awake right before falling asleep?",
                "02_setup_mystery": "Around 70 percent of humans feel this scary jolt. Scientists call it a hypnic jerk.",
                "03_twist_explanation": "As you drift off, your heart rate slows and your muscles go limp fast. Sometimes your half-asleep brain panics, thinking you are literally falling out of a tree, so it fires a quick electric shock to wake you up!",
                "04_cta": "Stress, caffeine, and late nights trigger it even more. Does this happen to you? Comment below!",
            },
            "scenes": [
                {
                    "scene_id": 1,
                    "part": "01_hook",
                    "chapter_label": "01 · THE HOOK",
                    "narration": "Why do you suddenly feel like falling and kick awake right before falling asleep?",
                    "visual_query": "person sleeping bed bedroom night",
                    "template": "broll_headline",
                    "sfx": "whoosh",
                    "accent_color": "#F59E0B",
                    "template_data": {"badge": "HUMAN BODY", "headline": "THE FALLING SLEEP JOLT", "highlight_word": "FALLING"},
                },
                {
                    "scene_id": 2,
                    "part": "02_setup_mystery",
                    "chapter_label": "02 · SUPER COMMON",
                    "narration": "Around 70 percent of humans feel this scary jolt. Scientists call it a hypnic jerk.",
                    "visual_query": "sleep brain science night stars",
                    "template": "stat_counter",
                    "sfx": "tick",
                    "accent_color": "#38BDF8",
                    "template_data": {"stat_value": 70, "stat_prefix": "", "stat_suffix": "%", "stat_label": "OF HUMANS EXPERIENCE HYPNIC JERKS", "bar_pct": 70, "sub_note": "Most common when overtired or stressed"},
                },
                {
                    "scene_id": 3,
                    "part": "03_twist_explanation",
                    "chapter_label": "03 · BRAIN ALARM",
                    "narration": "As you drift off, your heart rate slows and your muscles go limp fast. Sometimes your half-asleep brain panics, thinking you are literally falling out of a tree, so it fires a quick electric shock to wake you up!",
                    "visual_query": "human brain neurons electricity",
                    "template": "news_clipping",
                    "sfx": "highlighter",
                    "accent_color": "#FFD60A",
                    "template_data": {"source": "SLEEP MEDICINE REVIEW", "headline": "An Ancient Survival Reflex In Your Brain", "quote": "Rapid muscle relaxation can be misread by the brainstem as falling, triggering an instant reflex twitch.", "highlight_phrase": "misread by the brainstem as falling"},
                },
                {
                    "scene_id": 4,
                    "part": "04_cta",
                    "chapter_label": "04 · BETTER SLEEP",
                    "narration": "Stress, caffeine, and late nights trigger it even more. Does this happen to you? Comment below!",
                    "visual_query": "coffee cup night clock alarm",
                    "template": "fact_callout",
                    "sfx": "pop",
                    "accent_color": "#22C55E",
                    "template_data": {"tag": "SLEEP TIP", "statement": "Cutting late caffeine lowers sleep jolts fast.", "circled_word": "caffeine"},
                },
            ],
        },
    ]


def _normalize_option(opt: dict[str, Any], opt_num: int, niche_code: str, niche_label: str) -> dict[str, Any]:
    """Ensure every option has clean required fields, #Shorts tag, and sequential scene_ids."""
    out = dict(opt)
    out["option_number"] = opt_num
    out["topic_category"] = out.get("topic_category") or niche_code
    out["sub_niche_label"] = out.get("sub_niche_label") or niche_label
    out.setdefault("hook_style", "shocking_question")
    out.setdefault("target_duration_sec", 34)

    title = str(out.get("youtube_title") or f"Surprising {niche_label} Fact #Shorts").strip()
    desc = str(out.get("youtube_description") or "").strip()
    hashtags = [h if h.startswith("#") else f"#{h}" for h in (out.get("youtube_hashtags") or ["#Shorts", "#Facts", "#Explained"])]
    if not any(h.lower() == "#shorts" for h in hashtags):
        hashtags.insert(0, "#Shorts")
    if "#shorts" not in (title + " " + desc).lower():
        desc = f"{desc}\n\n{' '.join(hashtags)}".strip()
    out["youtube_title"] = title
    out["youtube_description"] = desc
    out["youtube_hashtags"] = hashtags
    out["youtube_tags"] = list(out.get("youtube_tags") or [niche_code.replace("_", " "), "facts", "shorts", "explained"])

    parts = out.get("parts") or {}
    if not out.get("one_line_hook"):
        out["one_line_hook"] = str(parts.get("01_hook") or "").strip()

    scenes = out.get("scenes") or []
    for idx, sc in enumerate(scenes, start=1):
        sc["scene_id"] = idx
    out["scenes"] = scenes
    return out


LONGFORM_SIX_NICHES: list[tuple[str, str, str]] = [
    ("geopolitics_world", "Geopolitics / World", "How countries rise, hidden trade routes, borders, global power shifts"),
    ("weird_history", "Untold History", "Gripping real historical events, empires, disasters, and turning points"),
    ("everyday_science", "Deep Science", "Big scientific breakthroughs, natural phenomena, and engineering marvels"),
    ("psychology_mind", "Human Psychology", "Famous psychology experiments, mass behavior, manipulation, and brain science"),
    ("mysteries_explained", "Real Mysteries", "Real-world unsolved/solved mysteries investigated with hard evidence"),
    ("tech_space", "Space & Tech", "Space missions, mega-projects, AI, internet infrastructure, and future tech"),
]


def _build_longform_pitch_prompt(avoid_titles: list[str], memory: dict[str, Any]) -> str:
    niche_lines = "\n".join(
        f"  - Option L{idx + 1}: topic_category=`{code}` ({label}) — {desc}"
        for idx, (code, label, desc) in enumerate(LONGFORM_SIX_NICHES)
    )
    return f"""You are a YouTube growth strategist & documentary showrunner (Dhruv Rathee / Johnny Harris / Fern style).

TASK:
Pitch **6 viral, binge-worthy 14 to 17 minute YouTube Documentary topics** — one per niche below — designed for high Click-Through Rate (CTR) and strong Wikipedia/Wikimedia historical photo coverage:
{niche_lines}

PREVIOUSLY USED TOPICS (STRICTLY DO NOT REPEAT):
{json.dumps(avoid_titles[-60:], indent=2)}

CHANNEL INSIGHTS:
Top niches so far: {json.dumps(memory.get('top_topics', []))}

Return ONLY valid JSON:
{{
  "longform_options": [
    {{
      "option_number": 1,
      "topic_category": "geopolitics_world",
      "sub_niche_label": "Geopolitics / World",
      "title": "High-CTR documentary title under 68 chars",
      "topic": "Clear full topic description for the script writer",
      "thumbnail_hook": "3 TO 4 BOLD WORDS",
      "one_line_hook": "Curiosity-gap 1-sentence hook explaining why viewers must watch.",
      "chapter_preview": ["Ch 1: ...", "Ch 2: ...", "Ch 3: ...", "Ch 4: ...", "Ch 5: ..."]
    }}
  ]
}}
"""


def _mock_six_longform_options() -> list[dict[str, Any]]:
    return [
        {
            "option_number": 1,
            "topic_category": "geopolitics_world",
            "sub_niche_label": "Geopolitics / World",
            "title": "How Singapore Went From Slums to Riches (Full Documentary)",
            "topic": "How Singapore transformed from a poor resource-less island in 1965 into one of the richest nations on Earth",
            "thumbnail_hook": "SLUMS TO BILLIONS",
            "one_line_hook": "Zero oil, zero gold, not even fresh water—how did Singapore pull off history's greatest economic miracle?",
            "chapter_preview": ["1965 Breakup", "Zero-Corruption Plan", "World Trade Choke Point", "Housing Revolution", "Lessons Today"],
        },
        {
            "option_number": 2,
            "topic_category": "weird_history",
            "sub_niche_label": "Untold History",
            "title": "The Real Story of Chernobyl: Minute by Minute",
            "topic": "The complete step-by-step true story of the 1986 Chernobyl nuclear disaster and the heroes who stopped a bigger catastrophe",
            "thumbnail_hook": "36 HOURS OF CHAOS",
            "one_line_hook": "How a routine nighttime safety test triggered the worst nuclear disaster in human history.",
            "chapter_preview": ["The Night Test", "Reactor 4 Explodes", "The Secret Cover-Up", "The Suicide Squad", "Ghost City Pripyat"],
        },
        {
            "option_number": 3,
            "topic_category": "everyday_science",
            "sub_niche_label": "Deep Science",
            "title": "Why The Deep Ocean Is Scarier Than Outer Space",
            "topic": "Exploring the Mariana Trench, crushing ocean pressure, hydrothermal vents, and why 80% of Earth's ocean remains unmapped",
            "thumbnail_hook": "80% STILL UNEXPLORED",
            "one_line_hook": "More humans have walked on the Moon than reached the deepest point of our own planet.",
            "chapter_preview": ["The Sunlight Zone", "Midnight Creatures", "Crushing Pressure", "Mariana Trench", "Hidden Underwater Mountains"],
        },
        {
            "option_number": 4,
            "topic_category": "psychology_mind",
            "sub_niche_label": "Human Psychology",
            "title": "How Social Media Algorithms Rewired The Human Brain",
            "topic": "The neuroscience of dopamine loops, infinite scroll, attention spans, and how tech platforms engineer daily habits",
            "thumbnail_hook": "THE DOPAMINE TRAP",
            "one_line_hook": "Why you unlock your phone 100 times a day without even realizing you picked it up.",
            "chapter_preview": ["Slot Machine Design", "Dopamine Prediction", "Shrinking Attention", "Social Comparison", "How To Reclaim Focus"],
        },
        {
            "option_number": 5,
            "topic_category": "mysteries_explained",
            "sub_niche_label": "Real Mysteries",
            "title": "The Real Science Behind The Bermuda Triangle",
            "topic": "Investigating famous Bermuda Triangle disappearances like Flight 19 with modern oceanography, weather science, and aviation data",
            "thumbnail_hook": "MYSTERY FINALLY SOLVED",
            "one_line_hook": "For decades ships and planes vanished without a trace—until radar and ocean science revealed the truth.",
            "chapter_preview": ["Flight 19 Vanishes", "The Legend Grows", "Rogue Waves & Gulf Stream", "Compass Myths", "Insurance Data Verdict"],
        },
        {
            "option_number": 6,
            "topic_category": "tech_space",
            "sub_niche_label": "Space & Tech",
            "title": "How Undersea Cables Secretly Run The Entire Internet",
            "topic": "How 99% of global internet data travels through fragile fiber-optic cables on the ocean floor instead of satellites",
            "thumbnail_hook": "99% UNDER THE SEA",
            "one_line_hook": "You think your Wi-Fi comes from space—actually, 99% of the internet sits at the bottom of the ocean.",
            "chapter_preview": ["The Satellite Myth", "Laying 1.4M km of Cable", "Shark Attacks & Anchors", "Geopolitical Choke Points", "Future of Global Data"],
        },
    ]


def format_short_idea_email(
    date_str: str,
    opt: dict[str, Any],
    memory: dict[str, Any],
) -> tuple[str, str]:
    """Build a clean, standalone Gmail thread for ONE Short/Reel idea."""
    num = int(opt["option_number"])
    title = str(opt.get("youtube_title") or f"Daily Short #{num} #Shorts").strip()
    clean_subj_title = title.replace("#Shorts", "").replace("#shorts", "").strip()[:75]
    subject = f"[Short #{num} · {date_str}] {clean_subj_title}"

    parts = opt.get("parts") or {}
    full_script = " ".join(
        str(parts.get(k) or "").strip()
        for k in ("01_hook", "02_setup_mystery", "03_twist_explanation", "04_cta")
        if str(parts.get(k) or "").strip()
    )
    if not full_script:
        full_script = " ".join(str(s.get("narration") or "").strip() for s in opt.get("scenes", []))
    hashtags_str = " ".join(opt.get("youtube_hashtags") or [])
    alt_titles = opt.get("alt_titles") or []
    alt_block = f"A/B Alt Titles: {' | '.join(alt_titles)}\n" if alt_titles else ""
    peak_slots = memory.get("ranked_peak_slots_pkt") or [memory.get("optimal_publish_hour_pkt", "20:00"), "22:00", "18:00"]
    peak_str = ", ".join(peak_slots[:3])

    body = f"""SHORT / REEL IDEA #{num} ({opt.get('sub_niche_label', opt.get('topic_category'))})

Title:       {title}
{alt_block}Cover Hook:  {opt.get('cover_hook', '')} (gold accent: {opt.get('cover_highlight_word', '')})
1-Line Hook: {opt.get('one_line_hook', '')}
Hashtags:    {hashtags_str}

------------------------------------------------------------
FULL 30-SECOND SCRIPT
------------------------------------------------------------
{full_script}

------------------------------------------------------------
HOW TO REPLY RIGHT HERE IN THIS CHAT
------------------------------------------------------------
  • YES              -> Render, attach custom cover thumbnail & auto-schedule at your peak active-viewer hour ({peak_str} PKT)
  • NOW              -> Render & publish IMMEDIATELY on YouTube
  • PREVIEW          -> Render & send MP4 + cover.jpg right here for review first
  • EDIT: <changes>  -> Rewrite this Short with your feedback & send preview
  • SKIP             -> Dismiss this idea

(Daily limit: max 3 Shorts + 2 Long Videos OR 4 Shorts + 1 Long Video per day — Long Videos always get priority!)
Need instant processing right after replying? Tap 'Run workflow' here:
https://github.com/aasharhussainn/daily-shorts-factory/actions/workflows/approval-and-publish.yml
"""
    return subject, body


def format_long_idea_email(
    date_str: str,
    lopt: dict[str, Any],
    memory: dict[str, Any],
) -> tuple[str, str]:
    """Build a clean, standalone Gmail thread for ONE 14-17 Min 16:9 Documentary idea."""
    num = int(lopt["option_number"])
    title = str(lopt.get("title") or f"Documentary #{num}").strip()
    subject = f"[Long #{num} · {date_str}] {title[:75]}"

    chapters = lopt.get("chapter_preview") or []
    ch_lines = "\n".join(f"  {i + 1}. {c}" for i, c in enumerate(chapters))
    peak_long = memory.get("ranked_longform_slots_pkt") or ["21:00", "19:00"]
    peak_str = " / ".join(peak_long[:2])

    body = f"""LONG-FORM 14–17 MIN DOCUMENTARY IDEA #{num} ({lopt.get('sub_niche_label', lopt.get('topic_category'))})
Format: 16:9 1080p HD · Animated Documentary Graphics & Free Stock/Wikipedia Video · Music & SFX · High-CTR 1280x720 Thumbnail

Title:          {title}
Thumbnail Hook: {lopt.get('thumbnail_hook', '')}
1-Line Hook:    {lopt.get('one_line_hook', '')}

------------------------------------------------------------
7-CHAPTER STORYLINE PREVIEW
------------------------------------------------------------
{ch_lines}

------------------------------------------------------------
HOW TO REPLY RIGHT HERE IN THIS CHAT
------------------------------------------------------------
  • YES                   -> Produce full 14–17 min animated documentary & auto-schedule at your peak active-viewer hour ({peak_str} PKT)
  • NOW                   -> Produce & publish IMMEDIATELY on YouTube
  • PREVIEW               -> Produce & send Google Drive streaming link + thumbnail.jpg here first
  • CUSTOM: <your topic>  -> Replace this topic with ANY custom documentary idea you want!
  • SKIP                  -> Dismiss this idea

(Daily limit: max 2 Long Videos + 3 Shorts OR 1 Long Video + 4 Shorts per day — Long Videos always run FIRST!)
Need instant processing right after replying? Tap 'Run workflow' here:
https://github.com/aasharhussainn/daily-shorts-factory/actions/workflows/approval-and-publish.yml
"""
    return subject, body


def generate_daily_batch(
    date_str: str | None = None,
    mock: bool = False,
    memory_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate 6 Shorts + 6 Long-Form 14-17 min pitches, save batches/YYYY-MM-DD.json, and send 12 separate Gmail threads."""
    from scripts.drive_client import backup_batch_file, backup_state_files
    from scripts.gmail_client import send_emails_batch

    date_val = date_str or today_pkt_str()
    day_dir = get_day_dir(date_val)
    batch_path = get_batch_path(date_val)

    style_guide = STYLE_GUIDE_PATH.read_text(encoding="utf-8") if STYLE_GUIDE_PATH.exists() else ""
    memory = memory_override or load_performance_memory()
    breakdown = read_json(day_dir / "breakdown.json", {})
    avoid_titles = _collect_previous_topics()

    if mock:
        print("[batch] Running in --mock mode: generating 6 Shorts + 6 Long-Form 14-17 min pitches...")
        raw_options = _mock_six_options()
        raw_long_options = _mock_six_longform_options()
    else:
        client = GeminiClient()
        raw_options = []
        wave1_niches = SIX_SUBNICHES[:3]
        wave2_niches = SIX_SUBNICHES[3:]

        print("[batch] Wave 1/3: Generating Shorts #1–#3 (Everyday Science, Psychology, Weird History)...")
        w1 = client.generate_json(
            prompt=_build_wave_prompt(wave1_niches, 1, style_guide, memory, breakdown, avoid_titles),
            temperature=0.82,
        )
        w1_opts = w1.get("options") if isinstance(w1, dict) else (w1 if isinstance(w1, list) else [])
        raw_options.extend(w1_opts[:3])

        wave1_titles = [str(o.get("youtube_title") or "") for o in raw_options]
        print("[batch] Wave 2/3: Generating Shorts #4–#6 (Tech/Space, Geopolitics, Human Body)...")
        w2 = client.generate_json(
            prompt=_build_wave_prompt(
                wave2_niches, 4, style_guide, memory, breakdown, avoid_titles + wave1_titles
            ),
            temperature=0.82,
        )
        w2_opts = w2.get("options") if isinstance(w2, dict) else (w2 if isinstance(w2, list) else [])
        raw_options.extend(w2_opts[:3])

        all_short_titles = [str(o.get("youtube_title") or "") for o in raw_options]
        print("[batch] Wave 3/3: Generating 6 Long-Form 14–17 Min Documentary pitches (L1–L6)...")
        w3 = client.generate_json(
            prompt=_build_longform_pitch_prompt(avoid_titles + all_short_titles, memory),
            temperature=0.80,
        )
        raw_long_options = (
            w3.get("longform_options") if isinstance(w3, dict) else (w3 if isinstance(w3, list) else [])
        )

    # Normalize & pad Shorts
    mock_fallback = _mock_six_options()
    options: list[dict[str, Any]] = []
    for idx, (code, label, _) in enumerate(SIX_SUBNICHES):
        src = raw_options[idx] if idx < len(raw_options) else mock_fallback[idx]
        options.append(_normalize_option(src, idx + 1, code, label))

    # Normalize & pad Long-Form pitches
    mock_long_fb = _mock_six_longform_options()
    longform_options: list[dict[str, Any]] = []
    for idx, (code, label, _) in enumerate(LONGFORM_SIX_NICHES):
        src = raw_long_options[idx] if idx < len(raw_long_options) else mock_long_fb[idx]
        l_out = dict(src)
        l_out["option_number"] = idx + 1
        l_out["topic_category"] = l_out.get("topic_category") or code
        l_out["sub_niche_label"] = l_out.get("sub_niche_label") or label
        l_out["title"] = str(l_out.get("title") or mock_long_fb[idx]["title"]).strip()
        l_out["topic"] = str(l_out.get("topic") or l_out["title"]).strip()
        l_out["thumbnail_hook"] = str(l_out.get("thumbnail_hook") or l_out["title"][:28]).upper()
        l_out["one_line_hook"] = str(l_out.get("one_line_hook") or "").strip()
        l_out["chapter_preview"] = list(l_out.get("chapter_preview") or mock_long_fb[idx]["chapter_preview"])
        longform_options.append(l_out)

    batch_id = f"batch-{date_val}-{uuid.uuid4().hex[:6]}"
    batch_payload = {
        "schema_version": 4,
        "batch_id": batch_id,
        "date": date_val,
        "generated_at_utc": now_utc().isoformat(),
        "mode": memory.get("mode", "exploration"),
        "optimal_publish_hour_pkt": memory.get("optimal_publish_hour_pkt", "20:00"),
        "ranked_peak_slots_pkt": memory.get("ranked_peak_slots_pkt", ["20:00", "22:00", "18:00", "23:30"]),
        "ranked_longform_slots_pkt": memory.get("ranked_longform_slots_pkt", ["21:00", "19:00", "22:30", "17:00"]),
        "option_count": len(options),
        "options": options,
        "longform_option_count": len(longform_options),
        "longform_options": longform_options,
    }
    write_json(batch_path, batch_payload)
    print(f"[batch] Saved 6 Shorts + 6 Long-Form batch -> {batch_path}")

    # Build 12 completely separate Gmail threads (6 Shorts + 6 Long Videos) so each idea is its own chat in Gmail!
    email_specs: list[dict[str, Any]] = []
    meta_specs: list[dict[str, Any]] = []

    # Send Shorts first so Long Videos sit right at the top of Gmail Inbox (or cleanly interleaved by timestamp)
    for opt in options:
        subj, body = format_short_idea_email(date_val, opt, memory)
        email_specs.append({"subject": subj, "body_text": body})
        meta_specs.append(
            {
                "format": "short",
                "option_number": int(opt["option_number"]),
                "title": str(opt.get("youtube_title") or ""),
                "topic": str(opt.get("youtube_title") or ""),
                "topic_category": str(opt.get("topic_category") or "everyday_science"),
                "subject": subj,
            }
        )

    for lopt in longform_options:
        subj, body = format_long_idea_email(date_val, lopt, memory)
        email_specs.append({"subject": subj, "body_text": body})
        meta_specs.append(
            {
                "format": "longform",
                "option_number": int(lopt["option_number"]),
                "title": str(lopt.get("title") or ""),
                "topic": str(lopt.get("topic") or lopt.get("title") or ""),
                "topic_category": str(lopt.get("topic_category") or "geopolitics_world"),
                "subject": subj,
            }
        )

    if mock:
        preview_path = day_dir / "mock_idea_emails.txt"
        chunks = [
            f"================ THREAD {i + 1}/12 ================\nSubject: {s['subject']}\n\n{s['body_text']}"
            for i, s in enumerate(email_specs)
        ]
        preview_path.write_text("\n\n".join(chunks), encoding="utf-8")
        print(f"[batch] Mock 12 separate Gmail threads written -> {preview_path}")
        return {
            "batch_id": batch_id,
            "date": date_val,
            "batch_file": str(batch_path.relative_to(batch_path.parents[1])),
            "batch_path": str(batch_path),
            "idea_thread_count": len(email_specs),
            "options": options,
            "longform_options": longform_options,
            "mock": True,
        }

    # Live: Send all 12 separate Gmail threads over one fast SMTP session & register each in state/jobs.json
    sent_msg_ids = send_emails_batch(email_specs, delay_between_sec=0.45)

    jobs_state = load_jobs()
    idea_threads = jobs_state.get("idea_threads", [])
    now_iso = now_utc().isoformat()
    created_threads: list[dict[str, Any]] = []

    for meta, mid in zip(meta_specs, sent_msg_ids):
        kind_tag = "long" if meta["format"] == "longform" else "short"
        th_rec = {
            "idea_id": f"idea-{date_val}-{kind_tag}-{meta['option_number']}-{uuid.uuid4().hex[:6]}",
            "batch_id": batch_id,
            "batch_file": f"batches/{date_val}.json",
            "date": date_val,
            "format": meta["format"],
            "option_number": meta["option_number"],
            "title": meta["title"],
            "topic": meta["topic"],
            "topic_category": meta["topic_category"],
            "status": "AWAITING_ACTION",
            "email_subject": meta["subject"],
            "email_message_id": mid,
            "latest_bot_message_id": mid,
            "processed_reply_message_ids": [],
            "created_at_utc": now_iso,
            "updated_at_utc": now_iso,
        }
        idea_threads.append(th_rec)
        created_threads.append(th_rec)

    jobs_state["idea_threads"] = idea_threads
    save_jobs(jobs_state)

    try:
        backup_batch_file(batch_path)
        backup_state_files()
    except Exception as exc:
        print(f"[batch] Non-fatal Google Drive backup warning: {exc}")

    print(
        f"[batch] Sent {len(created_threads)} separate Gmail idea threads (6 Shorts + 6 Long Videos) "
        f"for batch {batch_id}!"
    )
    return {
        "batch_id": batch_id,
        "date": date_val,
        "batch_file": f"batches/{date_val}.json",
        "idea_thread_count": len(created_threads),
        "idea_threads": created_threads,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 1: Generate 6 Shorts + 6 Long Videos as separate Gmail idea threads.")
    parser.add_argument("--date", default=None)
    parser.add_argument("--mock", action="store_true")
    args = parser.parse_args()
    generate_daily_batch(date_str=args.date, mock=args.mock)


if __name__ == "__main__":
    main()

