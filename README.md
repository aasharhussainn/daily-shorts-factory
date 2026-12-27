# Autonomous Self-Learning Cloud Reel-to-YouTube Factory

A 100% standalone, zero-cost, cloud-automated AI Shorts/Reels production and publishing factory powered by **GitHub Actions + Free Gemini API + Edge-TTS + FFmpeg + Google Drive + Gmail + YouTube Data & Analytics APIs**.

No laptop left running. No paid subscriptions. No Antigravity runtime dependency after setup.

## How It Works Every Day
1. **6:00 AM PKT (`daily-produce.yml`):**
   - **Stage 0 (Self-Learning Analytics Sync):** Syncs 30-day YouTube Analytics (`views`, `averageViewPercentage`, `likes`, `comments`, `shares`, `subscribersGained`, `country`) + 1h/24h upload-hour velocity snapshots into `state/performance_memory.json`. Rotates evenly across 4 evening PKT slots (`18:00`, `20:00`, `22:00`, `23:30`) for the first 15 videos (**Exploration Mode**), then automatically switches to **80/20 Optimization Mode**.
   - **Stage 1 (Viral Discovery):** Discovers 20–24 trending educational/storytelling Shorts biased 80% toward winning sub-niches + 20% fresh exploration.
   - **Stage 2 (Top 3 & Transcribe):** Ranks by engagement velocity & hook retention, selects Top 3, and extracts word-timestamped transcripts via `yt-dlp`.
   - **Stage 3 (4-Part Breakdown):** Dissects each winner into `01 HOOK`, `02 SETUP/MYSTERY`, `03 TWIST/EXPLANATION`, and `04 CTA` via Gemini (`gemini-3.8-flash` with automatic fallback to `gemini-3.5-flash-lite` + retry/backoff).
   - **Stage 4 (Style-Matched Script):** Writes one original 30–45s easy-English Dhruv Rathee–style explainer script + YouTube metadata + scene-by-scene documentary visual cues.
   - **Stage 5 (9:16 Editorial Video Engine & QA):** Renders a real documentary-style 1080×1920 @ 30fps `.mp4` combining real stock B-roll / Wikimedia Commons photography, animated newspaper clippings with yellow highlighter sweeps, animated stat counters, myth-vs-reality splits, timeline dossiers, safe-zone karaoke captions synced to `edge-tts` `WordBoundary` timestamps, studio SFX, ducked royalty-free documentary BGM, and automated QA verification (`qa_report.json`).
   - **Stage 6 (Drive Backup & Gmail Review):** Uploads the full `.mp4` to `Daily-AI-Reels/Pending/` in Google Drive, backs up state JSONs, and emails you the script, QA status, analytics insight, Drive link, and `<18 MB` MP4 attachment.
2. **Every 20 Minutes (`approval-and-publish.yml`):**
   - **Fast Exit (<10s):** Exits immediately if no jobs are `PENDING_APPROVAL` and no 1h/24h velocity snapshots are due.
   - **Reply `APPROVE`** -> Downloads full MP4 from Drive, uploads to YouTube scheduled for `optimal_publish_hour_pkt`, moves Drive file to `Published/`, replies with confirmation link.
   - **Reply `APPROVE NOW`** -> Publishes immediately.
   - **Reply `EDIT: <feedback>`** -> Regenerates Stages 4–6 with your feedback and replies on the same Gmail thread!

## Quick Local Mock Test
```bash
pip install -r requirements.txt
python3 -m scripts.run_daily_pipeline --mock
```

See **[SETUP.md](SETUP.md)** for the full step-by-step zero-cost cloud setup instructions.