"""YouTube Data API v3 uploader for 9:16 Shorts & 16:9 Documentaries (+ custom thumbnails, auto engagement comments & cross-promo funnel)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from googleapiclient.http import MediaFileUpload

from scripts.core.config import env_str
from scripts.core.google_auth import build_youtube_service
from scripts.core.state_store import load_jobs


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


def post_engagement_comment(
    video_id: str,
    comment_text: str,
    youtube_service=None,
) -> bool:
    """Post a conversation-starting first comment via YouTube Data API v3 (boosts early comment velocity!)."""
    text = (comment_text or "").strip()
    if not (video_id and text):
        return False
    try:
        yt = youtube_service or build_youtube_service()
        body = {
            "snippet": {
                "videoId": video_id,
                "topLevelComment": {
                    "snippet": {
                        "textOriginal": text[:900],
                    }
                },
            }
        }
        yt.commentThreads().insert(part="snippet", body=body).execute()
        print(f"[youtube] Posted engagement starter comment on video {video_id}")
        return True
    except Exception as exc:
        print(f"[youtube] Engagement comment skipped for {video_id} ({exc})")
        return False


def build_default_engagement_comment(title: str, is_longform: bool = False) -> str:
    clean = (title or "this story").replace("#Shorts", "").replace("#Facts", "").strip()
    if is_longform:
        return (
            f"Honest question after watching \"{clean}\": Which part surprised you the most? 👇\n"
            f"Drop your thoughts below + comment any topic you want us to investigate in our next 15-minute documentary!"
        )
    return (
        "Did you already know this, or did this blow your mind? 👇\n"
        "Comment YES or NO — and tell me what real-world mystery we should explain tomorrow!"
    )


def _append_channel_cross_promo(description: str, is_longform: bool = False) -> str:
    """Auto-link latest full documentary inside Shorts (and latest video inside Long-Form) to grow watch hours."""
    try:
        jobs = load_jobs().get("jobs", [])
        published = [j for j in jobs if j.get("status") == "PUBLISHED" and j.get("youtube_url")]
        if not published:
            return description

        if not is_longform:
            # Funnel Shorts viewers -> latest full 14-17 min documentary (huge monetization watch-hour booster!)
            long_vids = [j for j in published if j.get("format") == "longform"]
            if long_vids:
                latest = long_vids[-1]
                promo = f"\n\n🎬 Watch our latest full documentary: {latest.get('title', '')}\n👉 {latest['youtube_url']}"
                if latest["youtube_url"] not in description:
                    return (description + promo).strip()
        else:
            # Funnel Long-Form viewers -> another published documentary to grow session watch time!
            long_vids = [j for j in published if j.get("format") == "longform"]
            if long_vids:
                latest = long_vids[-1]
                promo = f"\n\n📺 Watch next: {latest.get('title', '')}\n👉 {latest['youtube_url']}"
                if latest["youtube_url"] not in description:
                    return (description + promo).strip()
    except Exception:
        pass
    return description


def upload_short_to_youtube(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    publish_at_utc: str | None = None,
    engagement_comment: str | None = None,
) -> dict[str, Any]:
    """Upload a vertical Short to YouTube (+ cross-promo link + auto engagement comment if live)."""
    yt = build_youtube_service()

    safe_title = title.strip()[:100]
    safe_desc = _append_channel_cross_promo(description.strip(), is_longform=False)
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
            "description": safe_desc[:4900],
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

    comment_text = engagement_comment or build_default_engagement_comment(safe_title, is_longform=False)
    comment_posted = False
    if not publish_at_utc and status_obj["privacyStatus"] == "public":
        comment_posted = post_engagement_comment(vid_id, comment_text, youtube_service=yt)

    mode_desc = f"scheduled for {publish_at_utc}" if publish_at_utc else f"live ({status_obj['privacyStatus']})"
    print(f"[youtube] Uploaded Short {vid_id} ({mode_desc}, comment={comment_posted}) -> {url}")
    return {
        "youtube_video_id": vid_id,
        "youtube_url": url,
        "privacy_status": status_obj["privacyStatus"],
        "publish_at_utc": publish_at_utc or "",
        "engagement_comment": comment_text,
        "engagement_comment_posted": comment_posted,
    }


def upload_longform_to_youtube(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    thumbnail_path: Path | None = None,
    publish_at_utc: str | None = None,
    engagement_comment: str | None = None,
) -> dict[str, Any]:
    """Upload a 16:9 14–17 minute documentary to YouTube (+ custom thumbnail, cross-promo & engagement comment)."""
    yt = build_youtube_service()

    safe_title = title.strip()[:100]
    safe_desc = _append_channel_cross_promo(description.strip(), is_longform=True)[:4900]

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

    comment_text = engagement_comment or build_default_engagement_comment(safe_title, is_longform=True)
    comment_posted = False
    if not publish_at_utc and status_obj["privacyStatus"] == "public":
        comment_posted = post_engagement_comment(vid_id, comment_text, youtube_service=yt)

    mode_desc = f"scheduled for {publish_at_utc}" if publish_at_utc else f"live ({status_obj['privacyStatus']})"
    print(f"[youtube] Uploaded Long-Form Documentary {vid_id} ({mode_desc}, thumbnail={thumb_ok}, comment={comment_posted}) -> {url}")
    return {
        "youtube_video_id": vid_id,
        "youtube_url": url,
        "privacy_status": status_obj["privacyStatus"],
        "publish_at_utc": publish_at_utc or "",
        "thumbnail_uploaded": thumb_ok,
        "engagement_comment": comment_text,
        "engagement_comment_posted": comment_posted,
    }
