"""Shared Google OAuth2 credentials loader for Drive, YouTube Data v3, and YouTube Analytics."""

from __future__ import annotations

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from scripts.core.config import GOOGLE_SCOPES, env_str

GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"


def has_google_oauth_config() -> bool:
    return bool(
        env_str("GOOGLE_CLIENT_ID")
        and env_str("GOOGLE_CLIENT_SECRET")
        and env_str("GOOGLE_REFRESH_TOKEN")
    )


def get_google_credentials() -> Credentials:
    """Build and refresh OAuth2 credentials from GitHub Secrets / env vars."""
    client_id = env_str("GOOGLE_CLIENT_ID")
    client_secret = env_str("GOOGLE_CLIENT_SECRET")
    refresh_token = env_str("GOOGLE_REFRESH_TOKEN")

    if not (client_id and client_secret and refresh_token):
        raise RuntimeError(
            "Missing GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, or GOOGLE_REFRESH_TOKEN. "
            "Run scripts/get_google_token.py locally once and add the values to GitHub Secrets."
        )

    # Omit `scopes` when refreshing a refresh_token so Google returns an access
    # token with all scopes originally granted to that token (works with both
    # broad scopes like `drive`/`youtube` and narrow scopes like `drive.file`).
    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri=GOOGLE_TOKEN_URI,
        client_id=client_id,
        client_secret=client_secret,
    )
    creds.refresh(Request())
    return creds


def build_drive_service():
    return build("drive", "v3", credentials=get_google_credentials(), cache_discovery=False)


def build_youtube_service(use_api_key_if_no_oauth: bool = False):
    if has_google_oauth_config():
        return build("youtube", "v3", credentials=get_google_credentials(), cache_discovery=False)
    api_key = env_str("YOUTUBE_API_KEY")
    if use_api_key_if_no_oauth and api_key:
        return build("youtube", "v3", developerKey=api_key, cache_discovery=False)
    raise RuntimeError("No YouTube credentials configured (OAuth or YOUTUBE_API_KEY).")


def build_youtube_analytics_service():
    return build(
        "youtubeAnalytics",
        "v2",
        credentials=get_google_credentials(),
        cache_discovery=False,
    )
