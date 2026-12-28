"""Google Drive API helper (Pending/, Published/, Batches/, State-Backups/ folders)."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

from scripts.core.config import STATE_DIR
from scripts.core.google_auth import build_drive_service

ROOT_FOLDER_NAME = "Daily-AI-Reels"


def _get_or_create_folder(service, name: str, parent_id: str | None = None) -> str:
    q_parts = [
        f"name = '{name}'",
        "mimeType = 'application/vnd.google-apps.folder'",
        "trashed = false",
    ]
    if parent_id:
        q_parts.append(f"'{parent_id}' in parents")
    resp = (
        service.files()
        .list(q=" and ".join(q_parts), spaces="drive", fields="files(id, name)", pageSize=5)
        .execute()
    )
    files = resp.get("files", [])
    if files:
        return files[0]["id"]

    meta: dict[str, Any] = {
        "name": name,
        "mimeType": "application/vnd.google-apps.folder",
    }
    if parent_id:
        meta["parents"] = [parent_id]
    folder = service.files().create(body=meta, fields="id").execute()
    return folder["id"]


def ensure_drive_folders(service=None) -> dict[str, str]:
    svc = service or build_drive_service()
    root_id = _get_or_create_folder(svc, ROOT_FOLDER_NAME)
    pending_id = _get_or_create_folder(svc, "Pending", parent_id=root_id)
    published_id = _get_or_create_folder(svc, "Published", parent_id=root_id)
    batches_id = _get_or_create_folder(svc, "Batches", parent_id=root_id)
    backups_id = _get_or_create_folder(svc, "State-Backups", parent_id=root_id)
    return {
        "root": root_id,
        "pending": pending_id,
        "published": published_id,
        "batches": batches_id,
        "backups": backups_id,
    }


def _upload_file_to_folder(
    file_path: Path,
    folder_key: str,
    mime_type: str,
    filename: str | None = None,
    resumable: bool = True,
) -> dict[str, str]:
    svc = build_drive_service()
    folders = ensure_drive_folders(svc)
    file_meta = {
        "name": filename or file_path.name,
        "parents": [folders[folder_key]],
    }
    media = MediaFileUpload(str(file_path), mimetype=mime_type, resumable=resumable)
    created = (
        svc.files()
        .create(body=file_meta, media_body=media, fields="id, webViewLink, webContentLink")
        .execute()
    )
    folder_title = folder_key.capitalize()
    print(f"[drive] Uploaded {file_meta['name']} to Daily-AI-Reels/{folder_title}/ (id={created['id']})")
    return {
        "drive_file_id": created["id"],
        "drive_web_link": created.get("webViewLink", f"https://drive.google.com/file/d/{created['id']}/view"),
    }


def upload_video_to_pending(video_path: Path, filename: str | None = None) -> dict[str, str]:
    return _upload_file_to_folder(video_path, "pending", "video/mp4", filename=filename, resumable=True)


def upload_video_to_published(video_path: Path, filename: str | None = None) -> dict[str, str]:
    return _upload_file_to_folder(video_path, "published", "video/mp4", filename=filename, resumable=True)


def upload_cover_to_pending(cover_path: Path, filename: str | None = None) -> dict[str, str]:
    return _upload_file_to_folder(cover_path, "pending", "image/jpeg", filename=filename, resumable=False)


def upload_cover_to_published(cover_path: Path, filename: str | None = None) -> dict[str, str]:
    return _upload_file_to_folder(cover_path, "published", "image/jpeg", filename=filename, resumable=False)


def download_video(drive_file_id: str, dest_path: Path) -> Path:
    svc = build_drive_service()
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    request = svc.files().get_media(fileId=drive_file_id)
    with io.FileIO(str(dest_path), "wb") as fh:
        downloader = MediaIoBaseDownload(fh, request, chunksize=4 * 1024 * 1024)
        done = False
        while not done:
            _, done = downloader.next_chunk()
    print(f"[drive] Downloaded file {drive_file_id} -> {dest_path}")
    return dest_path


def move_file_to_published(drive_file_id: str) -> None:
    svc = build_drive_service()
    folders = ensure_drive_folders(svc)
    f = svc.files().get(fileId=drive_file_id, fields="parents").execute()
    prev_parents = ",".join(f.get("parents", []))
    svc.files().update(
        fileId=drive_file_id,
        addParents=folders["published"],
        removeParents=prev_parents,
        fields="id, parents",
    ).execute()
    print(f"[drive] Moved file {drive_file_id} -> Daily-AI-Reels/Published/")


def backup_batch_file(batch_path: Path) -> None:
    """Mirror batches/YYYY-MM-DD.json into Daily-AI-Reels/Batches/ (update in place)."""
    if not batch_path.exists():
        return
    svc = build_drive_service()
    folders = ensure_drive_folders(svc)
    folder_id = folders["batches"]
    q = f"name = '{batch_path.name}' and '{folder_id}' in parents and trashed = false"
    existing = svc.files().list(q=q, fields="files(id)").execute().get("files", [])
    media = MediaFileUpload(str(batch_path), mimetype="application/json", resumable=False)
    if existing:
        svc.files().update(fileId=existing[0]["id"], media_body=media).execute()
    else:
        svc.files().create(
            body={"name": batch_path.name, "parents": [folder_id]},
            media_body=media,
            fields="id",
        ).execute()
    print(f"[drive] Backed up {batch_path.name} to Daily-AI-Reels/Batches/")


def backup_state_files() -> None:
    """Mirror state/*.json into Daily-AI-Reels/State-Backups/ (update in place)."""
    svc = build_drive_service()
    folders = ensure_drive_folders(svc)
    backup_folder_id = folders["backups"]
    for json_file in sorted(STATE_DIR.glob("*.json")):
        q = f"name = '{json_file.name}' and '{backup_folder_id}' in parents and trashed = false"
        existing = svc.files().list(q=q, fields="files(id)").execute().get("files", [])
        media = MediaFileUpload(str(json_file), mimetype="application/json", resumable=False)
        if existing:
            svc.files().update(fileId=existing[0]["id"], media_body=media).execute()
        else:
            svc.files().create(
                body={"name": json_file.name, "parents": [backup_folder_id]},
                media_body=media,
                fields="id",
            ).execute()
    print("[drive] Backed up state/*.json to Daily-AI-Reels/State-Backups/")
