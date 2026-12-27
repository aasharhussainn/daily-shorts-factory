"""YouTube Data API v3 Shorts uploader (scheduled peak PKT or immediate publish)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from googleapiclient.http import MediaFileUpload

from scripts.core.config import env_str
from scripts.core.google_auth import build_youtube_service


def upload_short_to_youtube(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    publish_at_utc: str | None = None,
) -> dict[str, str]:
    """Upload a vertical Short to YouTube.

    If publish_at_utc is provided (ISO-8601 UTC), sets privacyStatus='private' and
    status.publishAt so YouTube automatically publishes at the optimal PKT peak hour.
    Otherwise publishes immediately using YOUTUBE_PRIVACY_STATUS (default 'public').
    """
    yt = build_youtube_service()

    safe_title = title.strip()[:100]
    safe_desc = description.strip()
    if "#shorts" not in (safe_title + " " + safe_desc).lower():
        safe_desc = f"{safe_desc}\n\n#Shorts"

    status_obj: dict[str, Any] = {
        "selfDeclaredMadeForKids": False,
    }
    if publish_at_utc:
        status_obj["privacyStatus"] = "private"
        status_obj["publishAt"] = publish_at_utc
    else:
        status_obj["privacyStatus"] = env_str("YOUTUBE_PRIVACY_STATUS", "public")

    body = {
        "snippet": {
            "title": safe_title,
            "description": safe_desc,
            "tags": [t.strip() for t in tags if t.strip()][:25],
            "categoryId": "27",  # Education
            "defaultLanguage": "en",
        },
        "status": status_obj,
    }

    media = MediaFileUpload(str(video_path), mimetype="video/mp4", resumable=True)
    request = yt.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()

    vid_id = response["id"]
    url = f"https://www.youtube.com/shorts/{vid_id}"
    mode_desc = f"scheduled for {publish_at_utc}" if publish_at_utc else f"live ({status_obj['privacyStatus']})"
    print(f"[youtube] Uploaded Short {vid_id} ({mode_desc}) -> {url}")
    return {
        "youtube_video_id": vid_id,
        "youtube_url": url,
        "privacy_status": status_obj["privacyStatus"],
        "publish_at_utc": publish_at_utc or "",
    }
