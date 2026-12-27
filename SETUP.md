# Step-by-Step Zero-Cost Setup Guide (`SETUP.md`)

Everything in this repository runs **100% FREE in the cloud on GitHub Actions** — no paid AI subscriptions, no paid video editors, no laptop left running, and 0 GB of local storage used after setup!

---

## What It Costs: \$0 / Month
| Component | Free Tool Used | Cost |
| :--- | :--- | :--- |
| Cloud Runner | GitHub Actions (`ubuntu-latest`) | \$0 (unlimited on public repo; 2,000 min/mo free on private repo) |
| AI Script & Analysis | Google AI Studio (`GEMINI_API_KEY`) | \$0 (free tier) |
| Voiceover + Word Timestamps | Microsoft Edge-TTS (`en-US-BrianNeural`) | \$0 (unlimited, no key needed) |
| Real Documentary Visuals | Wikimedia Commons (no key) + optional Pexels / Pixabay free keys | \$0 |
| Video Editing & SFX/Music | Python + Pillow + FFmpeg + Procedural Royalty-Free SFX/BGM | \$0 |
| Cloud Storage | Google Drive (`Daily-AI-Reels/` folder) | \$0 (15 GB free) |
| Review & Approval | Gmail SMTP + IMAP (Google App Password) | \$0 |
| Publishing & Self-Learning | YouTube Data API v3 + YouTube Analytics API | \$0 |

---

## Step 1 — Create Your Free Google AI Studio API Key (`GEMINI_API_KEY`)
1. Go to [Google AI Studio API Keys](https://aistudio.google.com/apikey) and sign in with your Google account.
2. Click **Create API Key** -> choose or create a free project -> copy the key.
3. Save this key as `GEMINI_API_KEY` (you will paste it into GitHub Secrets in Step 5).

---

## Step 2 — Create Your Gmail App Password (`GMAIL_USER` & `GMAIL_APP_PASSWORD`)
1. Go to [Google Account Security](https://myaccount.google.com/security) and make sure **2-Step Verification** is turned **ON**.
2. Open [Google App Passwords](https://myaccount.google.com/apppasswords).
3. Under **App name**, type `Daily Shorts Factory` and click **Create**.
4. Copy the 16-character password (spaces don't matter).
5. Also in Gmail web settings (**Settings -> See all settings -> Forwarding and POP/IMAP**), confirm **IMAP** is enabled.
6. Save your email as `GMAIL_USER` and the 16-character code as `GMAIL_APP_PASSWORD`.

---

## Step 3 — Enable Google Drive + YouTube APIs in Google Cloud Console (Free)
1. Go to [Google Cloud Console](https://console.cloud.google.com/) and create a new project (e.g., `daily-shorts-factory`).
2. In the left menu go to **APIs & Services -> Library**, search for, and click **Enable** on ALL THREE APIs:
   - **Google Drive API**
   - **YouTube Data API v3**
   - **YouTube Analytics API**
3. Go to **APIs & Services -> OAuth consent screen**:
   - Choose **External** -> click **Create**.
   - App name: `Daily Shorts Factory`, User support email & Developer contact: your Gmail.
   - Click **Save and Continue** through Scopes.
   - On **Test users**, click **+ ADD USERS** and add **your exact Google/YouTube email address** (this is required while the app is in Testing mode!).
   - Click **Save and Continue**.
   > **Important Note on Refresh Token Expiry:** Google OAuth apps in `Testing` mode expire refresh tokens after 7 days. To make your refresh token last indefinitely without renewing weekly, go to **OAuth consent screen -> Publishing status** and click **Publish App** (for personal use on your own single YouTube channel, Google lets you proceed past the unverified app warning once during Step 4 and your refresh token stays valid permanently!).
4. Go to **APIs & Services -> Credentials**:
   - Click **+ CREATE CREDENTIALS -> OAuth client ID**.
   - Application type: **Desktop app** (name it `Daily Shorts Desktop`).
   - Click **Create**, then click **Download JSON** and save it as `client_secret.json` in this repo folder (it is `.gitignore`d so it will never be committed).

---

## Step 4 — Generate Your Single `GOOGLE_REFRESH_TOKEN` (One-Time Run)
Run this once on your laptop (takes 30 seconds):

```bash
pip install google-auth-oauthlib python-dotenv
python scripts/get_google_token.py
```

1. A browser window opens asking you to sign in to your Google / YouTube account.
2. If you see "Google hasn't verified this app", click **Advanced -> Go to Daily Shorts Factory (unsafe)** (this is your own private app!).
3. Approve all 4 permissions (Google Drive, YouTube Upload, YouTube Read, YouTube Analytics).
4. Your terminal prints:
   - `GOOGLE_CLIENT_ID`
   - `GOOGLE_CLIENT_SECRET`
   - `GOOGLE_REFRESH_TOKEN`
5. Delete `client_secret.json` from your laptop once you have pasted those 3 values into GitHub Secrets!

---

## Step 5 — Optional FREE Real Stock Video Keys (Highly Recommended!)
Wikimedia Commons real documentary photos already work with **zero API key**. To ALSO pull real 1080p HD stock B-roll videos automatically for free:
- **Pexels (100% Free):** Sign up at [pexels.com/api](https://www.pexels.com/api/) -> copy your key -> add as `PEXELS_API_KEY`.
- **Pixabay (100% Free):** Sign up at [pixabay.com/api/docs](https://pixabay.com/api/docs/) -> copy your key -> add as `PIXABAY_API_KEY`.

---

## Step 6 — Add Secrets to Your GitHub Repository
Open your GitHub repository -> **Settings -> Secrets and variables -> Actions -> New repository secret** and add:

### Required Secrets (6 total)
| Secret Name | Value |
| :--- | :--- |
| `GEMINI_API_KEY` | Free key from Google AI Studio |
| `GOOGLE_CLIENT_ID` | From Step 4 output |
| `GOOGLE_CLIENT_SECRET` | From Step 4 output |
| `GOOGLE_REFRESH_TOKEN` | From Step 4 output |
| `GMAIL_USER` | Your Gmail address (`you@gmail.com`) |
| `GMAIL_APP_PASSWORD` | 16-character Google App Password |

### Optional Free Secrets
| Secret Name | Purpose |
| :--- | :--- |
| `PEXELS_API_KEY` | Free HD real stock B-roll videos |
| `PIXABAY_API_KEY` | Free HD stock videos & photos backup |
| `YOUTUBE_API_KEY` | Optional extra quota for viral discovery search |
| `APPROVAL_RECIPIENT_EMAIL` | If you want review emails sent to a different inbox than `GMAIL_USER` |
| `APIFY_TOKEN` | Optional Instagram Reels viral discovery |
| `ELEVENLABS_API_KEY` / `ELEVENLABS_VOICE_ID` | Optional future paid voice upgrade (leave empty for free Edge-TTS!) |

### Optional Repository Variables (**Variables** tab)
- `GEMINI_MODEL` — defaults to `gemini-3.8-flash` (auto-falls back to `gemini-3.5-flash-lite`)
- `YOUTUBE_PRIVACY_STATUS` — defaults to `public` (set to `unlisted` while testing!)
- `TTS_VOICE` — defaults to `en-US-BrianNeural` (alternatives: `en-US-AndrewNeural`, `en-US-GuyNeural`, `en-GB-RyanNeural`, `en-IN-PrabhatNeural`)

---

## Step 7 — Enable Workflow Write Permissions & Test!
1. Go to **Settings -> Actions -> General -> Workflow permissions**.
2. Select **Read and write permissions** -> click **Save**.
3. Go to the **Actions** tab -> click **Daily Self-Learning & Production Pipeline** -> **Run workflow**:
   - First try with `mock_mode: true` to confirm everything builds cleanly in GitHub Actions.
   - Then run with `mock_mode: false`! Within ~2–3 minutes you will receive your first review email in Gmail with the `.mp4` attached and a Google Drive link!
4. Reply from your phone:
   - `APPROVE` -> auto-schedules on YouTube at the optimal PKT peak hour (`18:00` / `20:00` / `22:00` / `23:30`).
   - `APPROVE NOW` -> publishes immediately.
   - `EDIT: make the hook shorter and add a real example` -> regenerates script + video and replies to the same email thread!

That's it — you can close your laptop and manage your entire YouTube Shorts channel from Gmail!
