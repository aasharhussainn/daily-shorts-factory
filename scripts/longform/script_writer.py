"""Long-Form 14–17 Minute Documentary Script Writer (7-Chapter Dhruv Rathee Style).

Uses free Google AI Studio Gemini API in modular calls (1 Outline + 7 Chapters)
to produce ~2,150–2,450 spoken words (~14–17 minutes at natural documentary pacing),
packed with concrete Wikipedia/Wikimedia visual queries, editorial overlay data,
open-loop retention bridges, and auto-generated YouTube chapters.
"""

from __future__ import annotations

import json
import time
from typing import Any

from scripts.core.config import STYLE_GUIDE_PATH, now_utc
from scripts.core.gemini_client import GeminiClient

LONGFORM_OVERLAY_DOC = """
Available 16:9 documentary overlay types (vary them across beats for a real human-edited Vox / Dhruv Rathee feel!):
1. "chapter_title": Clean full-screen cinematic chapter opener card (ONLY for Beat 1 of each chapter!).
   overlay_data: {"chapter_num": "CHAPTER 01", "heading": "Short Chapter Title", "subtitle": "5-8 word teaser"}
2. "cinematic_photo": Real Wikipedia/Wikimedia photograph with subtle documentary lower-third caption tag.
   overlay_data: {"location_or_year": "PRIPYAT · 1986", "caption": "Short 5-8 word editorial label"}
3. "stat_callout": Big bold amber/blue number overlay on the left side over darkened Wikipedia photo.
   overlay_data: {"stat_value": "$3.5 BILLION", "stat_label": "TOTAL ECONOMIC IMPACT", "sub_note": "Official estimate"}
4. "news_clipping": Tilted textured archival newspaper clipping card on the right half over real photo.
   overlay_data: {"source": "HISTORICAL ARCHIVE · 1986", "headline": "Short headline", "quote": "1-sentence real documented quote", "highlight": "key words"}
5. "quote_card": Bold documentary takeaway / insight callout box over real photo.
   overlay_data: {"tag": "KEY INSIGHT", "quote": "Short punchy 8-14 word insight sentence"}
6. "timeline_card": Compact 3-milestone horizontal or stepped timeline overlay.
   overlay_data: {"title": "HOW IT UNFOLDED", "steps": [{"year": "1970", "text": "Step 1"}, {"year": "1986", "text": "Step 2"}, {"year": "TODAY", "text": "Step 3"}]}
7. "comparison_card": Side-by-side MYTH vs REALITY (or BEFORE vs AFTER) glassmorphic panels.
   overlay_data: {"left_label": "WHAT PEOPLE BELIEVE", "left_text": "Short myth", "right_label": "THE REAL TRUTH", "right_text": "Short reality"}
"""


def _build_outline_prompt(topic: str, niche: str, style_guide: str) -> str:
    return f"""You are an elite YouTube documentary writer & retention strategist (Dhruv Rathee / Johnny Harris / Fern / Vox style).

=== CREATOR STYLE GUIDE ===
{style_guide}

TASK:
Design a deeply detailed, emotionally gripping, fact-checked **14 to 17 minute YouTube Documentary** (~2,250–2,500 spoken words total) on this topic:
- **Topic:** {topic}
- **Niche:** {niche}

IMMERSIVE STORYTELLING & GROWTH RULES:
- **Simple words, deep detail:** Write in crystal-clear everyday English (short 8–14 word sentences), NEVER academic jargon—yet go genuinely DEEP into the real dates, exact mechanisms, real human stories, mistakes, turning points, and surprising consequences!
- **Make the viewer FEEL the scene:** Every chapter must drop the viewer into a vivid real-world moment (time, place, atmosphere, tension, human perspective) rather than reading a dry Wikipedia summary.
- High-CTR YouTube Title (<68 chars, curiosity-driven, zero cheap clickbait).
- `thumbnail_hook`: **3 to 4 BOLD ALL-CAPS WORDS** (NO emojis, NO hashtags) that complement the title rather than repeating it word-for-word.
- `thumbnail_highlight_word`: EXACTLY ONE power word from `thumbnail_hook` to highlight in amber/gold.
- `thumbnail_query`: Best concrete 2–4 word English Wikipedia article query for the dramatic hero photo.
- Structure into **EXACTLY 7 chapters** (Chapter 0 = ~1:00 Cold Open Hook dropping viewers straight into a dramatic moment; Chapters 1–5 = ~2.5–3 min deep-dive scenes each; Chapter 6 = ~1.5 min Big Takeaway + Subscribe/Comment CTA).

Return ONLY valid JSON matching this schema:
{{
  "topic": "{topic}",
  "topic_category": "{niche}",
  "youtube_title": "High-CTR curiosity-gap title under 58 chars (never spoil the twist!)",
  "alt_titles": ["Alternative CTR title #1 under 58 chars", "Alternative CTR title #2 under 58 chars"],
  "engagement_comment": "A short, provocative 1-tap question to pin as the first YouTube comment to spark instant debate.",
  "thumbnail_hook": "3 TO 4 BOLD WORDS",
  "thumbnail_highlight_word": "ONE_WORD",
  "thumbnail_query": "concrete Wikipedia photo query",
  "youtube_description_intro": "3-4 engaging plain-English sentences summarizing the documentary + discussion question for comments.",
  "youtube_tags": ["tag1", "tag2", "tag3", "tag4", "tag5", "tag6", "tag7", "tag8", "documentary", "explained"],
  "chapters": [
    {{
      "chapter_index": 0,
      "chapter_label": "Intro: The Moment Everything Changed",
      "target_words": 170,
      "beat_count": 5,
      "summary": "Drop the viewer directly into the most vivid sensory moment of this story, expose the central mystery, and open a curiosity loop.",
      "cliffhanger_bridge": "Transition line pulling viewers into Chapter 1."
    }}
  ]
}}
Make sure `chapters` has EXACTLY 7 entries:
- chapter_index 0: Cold Open Scene (~170 words, 5 beats)
- chapter_index 1..5: 5 deep-dive chapters (~380 words each, 8 beats each = fresh scene every ~18 seconds!)
- chapter_index 6: Real-World Takeaway & Discussion CTA (~240 words, 5 beats)
"""


def _build_chapter_prompt(
    outline: dict[str, Any],
    chapter: dict[str, Any],
    previous_bridge: str,
    style_guide: str,
) -> str:
    idx = int(chapter["chapter_index"])
    target_words = int(chapter.get("target_words") or (170 if idx == 0 else (240 if idx == 6 else 380)))
    beat_count = int(chapter.get("beat_count") or (5 if idx in (0, 6) else 8))
    first_overlay = "cinematic_photo" if idx == 0 else "chapter_title"

    growth_beat_note = ""
    if idx in (2, 4):
        growth_beat_note = "- **RETENTION RE-HOOK:** Open Beat 2 with a strong pattern-interrupt ('Wait—if you thought that was wild, what happened next broke every rule...') to reset viewer attention!\n"
    elif idx == 3:
        growth_beat_note = "- **VALUE-FIRST SUBSCRIBE NUDGE:** In the final sentence of this chapter, include ONE warm, 1-second natural subscribe nudge ('If you are enjoying this deep dive, hit subscribe—it is free and helps us investigate real stories like this every day.').\n"
    elif idx == 6:
        growth_beat_note = "- **COMMENT DEBATE CTA:** End the final beat with a punchy opinion question viewers can answer in 3 words to boost comments, and NEVER drag out a boring goodbye!\n"

    return f"""You are writing Chapter {idx} of an immersive 15-minute easy-English YouTube documentary (Dhruv Rathee / Johnny Harris / Fern style).

Documentary Title: {outline.get('youtube_title')}
Topic: {outline.get('topic')}
All Chapters Outline:
{json.dumps([{"i": c["chapter_index"], "label": c["chapter_label"], "summary": c["summary"]} for c in outline.get("chapters", [])], indent=2)}

NOW WRITE CHAPTER {idx}: "{chapter.get('chapter_label')}"
- Chapter Goal: {chapter.get('summary')}
- Previous Chapter Bridge: {previous_bridge or "(This is the very opening — drop the viewer straight into a vivid real scene in the first 5 seconds!)"}
- End this chapter with this retention bridge: {chapter.get('cliffhanger_bridge', 'Keep viewers curious for the next chapter.')}
- Target length: **~{target_words} spoken words** split cleanly across **EXACTLY {beat_count} visual beats** (~{max(38, target_words // max(beat_count, 1))}–{max(55, target_words // max(beat_count, 1) + 12)} spoken words per beat).
{growth_beat_note}
DETAIL-ORIENTED & IMMERSIVE STORYTELLING RULES (CRITICAL):
1. **Simple Words, Rich Visual Feeling:** Use easy Grade 5–6 English words and short sentences (8–14 words), but paint the scene vividly so the listener FEELS like they are standing there! Mention real times, places, sounds, tension, human reactions, and exact numbers.
2. **Explain Deeply With Simple Analogies:** Never rush past how or why something happened. Break complex science, economics, or history into clear step-by-step cause-and-effect ("Think of it like...", "Here is what actually happened next...").
3. **Zero Robotic AI Clichés:** NEVER write "In this video", "It is important to note", "Furthermore", "Delve into", "Tapestry", or "In conclusion". Speak like a brilliant friend telling an unforgettable true story.
4. **Tight Visual-to-Narration Match:** Every beat MUST have a specific, real English Wikipedia article or Wikimedia Commons `visual_query` (2–4 plain nouns: real place, person, map, machine, historical event) matching the EXACT moment being narrated!
5. Beat 1 overlay_type MUST be `"{first_overlay}"`. Vary the remaining beats across `cinematic_photo`, `stat_callout`, `news_clipping`, `quote_card`, `timeline_card`, `comparison_card` so the viewer's eyes stay engaged every 15–18 seconds.

{LONGFORM_OVERLAY_DOC}

Return ONLY valid JSON:
{{
  "chapter_index": {idx},
  "chapter_label": "{chapter.get('chapter_label')}",
  "beats": [
    {{
      "beat_in_chapter": 1,
      "narration": "Vivid, detailed, easy-English narration sentences for this beat...",
      "visual_query": "concrete primary Pixabay moving-video query matching this beat",
      "visual_cuts": ["first 2-3 word moving shot", "second moving shot", "third moving shot"],
      "transition": "whip_pan | zoom_cut | slide_left | flash_cut | scale_pop",
      "icon_hint": "globe | brain | bolt | chart | warning | clock | rocket | shield | money | search | arrow_up | eye",
      "overlay_type": "{first_overlay}",
      "sfx": "whoosh | pop | highlighter | tick | riser | none",
      "overlay_data": {{}}
    }}
  ]
}}
"""


def _mock_longform_script(topic: str, niche: str, short_demo: bool = True) -> dict[str, Any]:
    """Build a crisp mock documentary script (short_demo=True gives a ~45s 16:9 sample for fast testing)."""
    chapters_full = [
        {
            "chapter_index": 0,
            "chapter_label": "The Impossible City",
            "beats": [
                {
                    "beat_in_chapter": 1,
                    "narration": "In 1965, almost nobody believed this tiny swampy island would survive even ten years. It had zero oil, zero gold, and not even enough drinking water.",
                    "visual_query": "Singapore Marina Bay skyline",
                    "overlay_type": "cinematic_photo",
                    "sfx": "whoosh",
                    "overlay_data": {"location_or_year": "SINGAPORE · 1965", "caption": "A tiny island with zero natural resources"},
                },
                {
                    "beat_in_chapter": 2,
                    "narration": "Yet in a single human lifetime, it transformed from poor wooden slums into one of the wealthiest nations on Planet Earth. How did they pull off the greatest economic miracle in modern history?",
                    "visual_query": "Port of Singapore container ships",
                    "overlay_type": "stat_callout",
                    "sfx": "tick",
                    "overlay_data": {"stat_value": "160x", "stat_label": "GDP PER PERSON GROWTH SINCE 1965", "sub_note": "World Bank Historical Data"},
                },
            ],
        },
        {
            "chapter_index": 1,
            "chapter_label": "The 1965 Crisis",
            "beats": [
                {
                    "beat_in_chapter": 1,
                    "narration": "Chapter One: The Unexpected Breakup. On August 9, 1965, Singapore did not celebrate independence—it was actually kicked out of Malaysia.",
                    "visual_query": "Lee Kuan Yew Singapore history",
                    "overlay_type": "chapter_title",
                    "sfx": "riser",
                    "overlay_data": {"chapter_num": "CHAPTER 01", "heading": "THE 1965 CRISIS", "subtitle": "Kicked out with zero resources and high unemployment"},
                },
                {
                    "beat_in_chapter": 2,
                    "narration": "Its first leader, Lee Kuan Yew, literally broke down on live television. Unemployment was sky-high, riots divided neighborhoods, and foreign investors refused to risk their money.",
                    "visual_query": "Singapore River historic boats 1960s",
                    "overlay_type": "news_clipping",
                    "sfx": "highlighter",
                    "overlay_data": {"source": "ASIA ARCHIVE · AUGUST 1965", "headline": "Tiny Island Faces Uncertain Future Alone", "quote": "With no hinterland and scarce fresh water, economists warned the new republic could collapse within a decade.", "highlight": "collapse within a decade"},
                },
            ],
        },
        {
            "chapter_index": 2,
            "chapter_label": "The Master Plan",
            "beats": [
                {
                    "beat_in_chapter": 1,
                    "narration": "Chapter Two: Turning Geography Into Gold. Instead of begging for aid, leaders looked at the world map. Nearly one-third of all global sea trade sailed right past their front door!",
                    "visual_query": "Strait of Malacca shipping map",
                    "overlay_type": "timeline_card",
                    "sfx": "pop",
                    "overlay_data": {
                        "title": "THE 3-STEP TRANSFORMATION",
                        "steps": [
                            {"year": "1968", "text": "Zero-tolerance anti-corruption & English schools"},
                            {"year": "1972", "text": "Built world's fastest container port & Changi Airport"},
                            {"year": "TODAY", "text": "Global finance, trade & tech powerhouse"},
                        ],
                    },
                },
                {
                    "beat_in_chapter": 2,
                    "narration": "So the big lesson is simple: a nation's greatest resource is never underground—it is trust, education, and smart systems. Which country's rise should we explain next? Comment below and subscribe!",
                    "visual_query": "Gardens by the Bay Singapore",
                    "overlay_type": "comparison_card",
                    "sfx": "pop",
                    "overlay_data": {
                        "left_label": "1965 REALITY",
                        "left_text": "No oil, no water, $500 GDP per person.",
                        "right_label": "MODERN SINGAPORE",
                        "right_text": "Global trade hub & $85,000+ GDP per person!",
                    },
                },
            ],
        },
    ]

    return {
        "generated_at_utc": now_utc().isoformat(),
        "topic": topic,
        "topic_category": niche,
        "youtube_title": "How Singapore Went From Slums to Riches (Full Documentary)",
        "thumbnail_hook": "SLUMS TO BILLIONS",
        "thumbnail_highlight_word": "BILLIONS",
        "thumbnail_query": "Singapore Marina Bay skyline",
        "youtube_description_intro": (
            "In 1965, Singapore had no oil, no minerals, and barely enough fresh water. "
            "In this deep-dive documentary, we break down the exact real-world strategy that turned a tiny island into a global superpower.\n\n"
            "Which country's story should we explain next? Tell me in the comments!"
        ),
        "youtube_tags": [
            "singapore documentary",
            "how singapore became rich",
            "economics explained",
            "geopolitics documentary",
            "lee kuan yew",
            "world history",
            "educational documentary",
        ],
        "chapters": chapters_full if short_demo else chapters_full,
    }


def generate_longform_script(
    topic: str,
    niche: str = "geopolitics_world",
    mock: bool = False,
    short_demo: bool = False,
) -> dict[str, Any]:
    """Generate a complete 7-chapter 14–17 minute documentary script + visual plan."""
    if mock:
        print(f"[longform-script] Running in --mock mode for '{topic}'...")
        return _mock_longform_script(topic=topic, niche=niche, short_demo=short_demo)

    style_guide = STYLE_GUIDE_PATH.read_text(encoding="utf-8") if STYLE_GUIDE_PATH.exists() else ""
    client = GeminiClient()

    print(f"[longform-script] Step 1/8: Generating 7-chapter documentary outline for '{topic}'...")
    outline = client.generate_json(
        prompt=_build_outline_prompt(topic=topic, niche=niche, style_guide=style_guide),
        temperature=0.72,
    )

    outline_chapters = outline.get("chapters") or []
    if len(outline_chapters) < 5:
        raise RuntimeError(f"Outline returned too few chapters ({len(outline_chapters)}) for '{topic}'.")

    full_chapters: list[dict[str, Any]] = []
    prev_bridge = ""

    for idx, ch_meta in enumerate(outline_chapters):
        ch_label = ch_meta.get("chapter_label") or f"Chapter {idx}"
        print(f"[longform-script] Step {idx + 2}/{len(outline_chapters) + 1}: Writing '{ch_label}'...")
        ch_data = client.generate_json(
            prompt=_build_chapter_prompt(
                outline=outline,
                chapter=ch_meta,
                previous_bridge=prev_bridge,
                style_guide=style_guide,
            ),
            temperature=0.75,
        )
        beats = ch_data.get("beats") or []
        if not beats:
            beats = [
                {
                    "beat_in_chapter": 1,
                    "narration": str(ch_meta.get("summary") or f"Let us explore {ch_label}."),
                    "visual_query": topic,
                    "overlay_type": "chapter_title" if idx > 0 else "cinematic_photo",
                    "sfx": "whoosh",
                    "overlay_data": {"chapter_num": f"CHAPTER 0{idx}", "heading": ch_label, "subtitle": ""},
                }
            ]
        full_chapters.append(
            {
                "chapter_index": idx,
                "chapter_label": ch_label,
                "beats": beats,
            }
        )
        prev_bridge = str(ch_meta.get("cliffhanger_bridge") or "")
        # Gentle 1.5s pause between chapter calls to respect free-tier RPM limits
        time.sleep(1.5)

    total_words = sum(
        len(str(b.get("narration") or "").split())
        for ch in full_chapters
        for b in ch.get("beats", [])
    )
    print(
        f"[longform-script] Completed 7-chapter script: {total_words} words "
        f"(~{total_words / 145.0:.1f} min estimated narration)."
    )

    return {
        "generated_at_utc": now_utc().isoformat(),
        "topic": topic,
        "topic_category": outline.get("topic_category") or niche,
        "youtube_title": str(outline.get("youtube_title") or topic)[:95],
        "alt_titles": list(outline.get("alt_titles") or []),
        "engagement_comment": str(outline.get("engagement_comment") or ""),
        "thumbnail_hook": str(outline.get("thumbnail_hook") or topic[:28]).upper(),
        "thumbnail_highlight_word": str(outline.get("thumbnail_highlight_word") or "").upper(),
        "thumbnail_query": str(outline.get("thumbnail_query") or topic),
        "youtube_description_intro": str(outline.get("youtube_description_intro") or ""),
        "youtube_tags": list(outline.get("youtube_tags") or [niche, "documentary", "explained"]),
        "chapters": full_chapters,
    }
