"""One-Time Local Helper: Mint GOOGLE_REFRESH_TOKEN covering ALL 4 Google scopes at once.

Scopes requested:
  1. https://www.googleapis.com/auth/drive.file             (Google Drive backup/Pending/Published)
  2. https://www.googleapis.com/auth/youtube.upload         (YouTube Data API v3 upload)
  3. https://www.googleapis.com/auth/youtube.readonly       (YouTube Data API v3 stats & discovery)
  4. https://www.googleapis.com/auth/yt-analytics.readonly  (YouTube Analytics API 30-day metrics)

Usage (run ONCE on your computer):
  1. Download OAuth Desktop Client JSON from Google Cloud Console -> save as client_secret.json
     (OR set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in your environment / .env)
  2. Run: python scripts/get_google_token.py
  3. Sign in with your YouTube/Google account in the browser window that opens.
  4. Copy the printed GOOGLE_REFRESH_TOKEN into GitHub Repository Secrets!
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from google_auth_oauthlib.flow import InstalledAppFlow

REPO_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(REPO_ROOT / ".env")

SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="One-time OAuth token generator for Drive + YouTube + YouTube Analytics."
    )
    parser.add_argument(
        "--client-secret",
        default="client_secret.json",
        help="Path to downloaded Google OAuth Desktop client JSON (optional if env vars set).",
    )
    parser.add_argument("--port", type=int, default=8085, help="Local callback port (default: 8085)")
    args = parser.parse_args()

    secret_path = Path(args.client_secret)
    if secret_path.exists():
        flow = InstalledAppFlow.from_client_secrets_file(str(secret_path), scopes=SCOPES)
    else:
        client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
        client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
        if not (client_id and client_secret):
            print(
                "ERROR: Provide client_secret.json OR set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env.\n"
                "See SETUP.md Step 3 for exact instructions.",
                file=sys.stderr,
            )
            sys.exit(1)
        client_config = {
            "installed": {
                "client_id": client_id,
                "client_secret": client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [f"http://localhost:{args.port}/"],
            }
        }
        flow = InstalledAppFlow.from_client_config(client_config, scopes=SCOPES)

    print("Opening browser for ONE-TIME Google consent (Drive + YouTube Upload + YouTube Analytics)...")
    creds = flow.run_local_server(
        port=args.port,
        access_type="offline",
        prompt="consent",
        include_granted_scopes="true",
    )

    if not creds.refresh_token:
        print(
            "\nWARNING: Google did not return a refresh_token. Go to "
            "https://myaccount.google.com/permissions, revoke this app, and re-run this script.",
            file=sys.stderr,
        )
        sys.exit(1)

    print("\n" + "=" * 72)
    print(" SUCCESS! Paste these 3 values into GitHub Repository Secrets:")
    print("=" * 72)
    print(f"GOOGLE_CLIENT_ID     = {creds.client_id}")
    print(f"GOOGLE_CLIENT_SECRET = {creds.client_secret}")
    print(f"GOOGLE_REFRESH_TOKEN = {creds.refresh_token}")
    print("=" * 72)
    print("Granted scopes:", ", ".join(creds.scopes or SCOPES))


if __name__ == "__main__":
    main()
