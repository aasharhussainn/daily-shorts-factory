# Autonomous Self-Learning Cloud Reel-to-YouTube Factory

A 100% standalone, zero-cost, cloud-automated 2-stage AI Shorts/Reels production and publishing factory powered by **GitHub Actions + Free Gemini API + Edge-TTS + FFmpeg + Google Drive + Gmail + YouTube Data & Analytics APIs**.

No laptop left running. No paid subscriptions. No Antigravity runtime dependency after setup.

## How the 2-Stage Daily Batch System Works
1. **Stage 1 — Daily 6-Option Pitch (`daily-produce.yml`, 6:00 AM PKT):**
   - Syncs 30-day YouTube Analytics + discovers trending Shorts patterns.
   - Generates **6 distinct, zero-duplicate Short concepts** across 6 sub-niches (**Everyday Science**, **Psychology / Mind**, **Weird History**, **Tech / Space**, **Geopolitics / World**, **Human Body**) and saves all 6 full scripts, metadata, cover hooks, and visual plans to `batches/YYYY-MM-DD.json` (plus Google Drive backup).
   - Sends ONE clean pitch email (`[Daily Pitch YYYY-MM-DD] Pick Your Shorts (6 Options)`) with all 6 full 30-second scripts.
2. **Stage 2 — Render Only Your Picks + Auto Topic Cover Frame (`approval-and-publish.yml`, every 20 min):**
   - Exits in `<10s` when idle (`--fast-check`) to save GitHub Actions minutes.
   - Reply **`PICK 1, 3, 5`** → Renders ONLY those Shorts (with an immediately bright **0.4s Topic Cover Frame** at frame 0 + exported **`cover.jpg`** thumbnail in the Shorts/Reels center safe zone), backs up MP4 + `cover.jpg` to Google Drive, auto-schedules spaced across today's best PKT slots (e.g., 12:00 PM, 6:00 PM, 10:00 PM PKT), and replies with YouTube links, Drive links, and attached `cover.jpg` thumbnails for Instagram Reels!
   - Reply **`PICK NOW 2, 4`** → Renders and publishes immediately.
   - Reply **`PREVIEW 1, 2`** → Renders and emails MP4s + `cover.jpg` thumbnails + Drive links as individual preview threads (reply `APPROVE`, `APPROVE NOW`, or `EDIT: <notes>` on any preview).

## Quick Local Mock Test
```bash
pip install -r requirements.txt
python3 -m scripts.run_daily_pipeline --mock
```

See **[SETUP.md](SETUP.md)** for the full step-by-step zero-cost cloud setup instructions.