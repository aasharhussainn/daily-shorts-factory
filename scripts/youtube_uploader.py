"""YouTube Data API v3 uploader for both 9:16 Shorts and 16:9 Long-Form Documentaries (+ custom thumbnail)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from googleapiclient.http import MediaFileUpload

from scripts.core.config import env_str
from scripts.core.google_auth import build_youtube_service


def set_youtube_thumbnail(youtube_service, video_id: str, thumbnail_path: Path | None) -> bool:
    """Attach a custom 1280x720 thumbnail.jpg via YouTube Data API v3 (graceful if account unverified)."""
    if not thumbnail_path or not thumbnail_path.exists():
        return False
    try:
        media = MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg", resumable=False)
        youtube_service.thumbnails().set(videoId=video_id, media_body=media).execute()
        print(f"[youtube] Uploaded custom thumbnail {thumbnail_path.name} for video {video_id}")
        return True
    except Exception as exc:
        print(
            f"[youtube] Custom thumbnail upload skipped ({exc}). "
            "Tip: Verify your phone number once in YouTube Studio -> Settings -> Channel -> Feature eligibility "
            "to enable custom API thumbnails."
        )
        return False


def upload_short_to_youtube(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    publish_at_utc: str | None = None,
) -> dict[str, str]:
    """Upload a vertical Short to YouTube (scheduled at optimal PKT peak or immediate)."""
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


def upload_longform_to_youtube(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    thumbnail_path: Path | None = None,
    publish_at_utc: str | None = None,
) -> dict[str, Any]:
    """Upload a 16:9 14–17 minute documentary to YouTube with custom 1280x720 thumbnail."""
    yt = build_youtube_service()

    safe_title = title.strip()[:100]
    safe_desc = description.strip()[:4900]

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
            "tags": [t.strip() for t in tags if t.strip()][:30],
            "categoryId": "27",  # Education
            "defaultLanguage": "en",
        },
        "status": status_obj,
    }

    media = MediaFileUpload(
        str(video_path),
        mimetype="video/mp4",
        chunksize=8 * 1024 * 1024,
        resumable=True,
    )
    request = yt.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()

    vid_id = response["id"]
    url = f"https://www.youtube.com/watch?v={vid_id}"
    thumb_ok = set_youtube_thumbnail(yt, vid_id, thumbnail_path)

    mode_desc = f"scheduled for {publish_at_utc}" if publish_at_utc else f"live ({status_obj['privacyStatus']})"
    print(f"[youtube] Uploaded Long-Form Documentary {vid_id} ({mode_desc}, thumbnail={thumb_ok}) -> {url}")
    return {
        "youtube_video_id": vid_id,
        "youtube_url": url,
        "privacy_status": status_obj["privacyStatus"],
        "publish_at_utc": publish_at_utc or "",
        "thumbnail_uploaded": thumb_ok,
    }
