#!/usr/bin/env python3
"""Upload rendered videos to Google Drive using the authenticated VPS 3 Google Workspace client."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

from googleapiclient.http import MediaFileUpload

GOOGLE_API_SCRIPT = Path("/home/ubuntu/.hermes/skills/productivity/google-workspace/scripts/google_api.py")
_SUBFOLDER_CACHE: dict[tuple[str, str], str] = {}


def _build_drive_service():
    spec = importlib.util.spec_from_file_location("ga", str(GOOGLE_API_SCRIPT))
    ga = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ga)
    return ga.build_service("drive", "v3")


def get_or_create_subfolder(parent_id: str, folder_name: str) -> str:
    """Find or create a named subfolder inside parent_id and cache its Drive ID."""
    clean_name = folder_name.strip()
    if not clean_name:
        return parent_id
    key = (parent_id, clean_name)
    if key in _SUBFOLDER_CACHE:
        return _SUBFOLDER_CACHE[key]
    svc = _build_drive_service()
    safe_q = clean_name.replace("'", "\\'")
    q = (
        f"'{parent_id}' in parents and name = '{safe_q}' "
        "and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    )
    res = svc.files().list(q=q, fields="files(id,name)", pageSize=5).execute()
    files = res.get("files") or []
    if files:
        fid = files[0]["id"]
    else:
        created = (
            svc.files()
            .create(
                body={
                    "name": clean_name,
                    "mimeType": "application/vnd.google-apps.folder",
                    "parents": [parent_id],
                },
                fields="id",
            )
            .execute()
        )
        fid = created["id"]
    _SUBFOLDER_CACHE[key] = fid
    return fid


def upload_to_drive(file_path: Path, folder_id: str, public_link: bool = True) -> dict[str, str]:
    """Upload a file into folder_id and return {'id', 'webViewLink', 'webContentLink'}."""
    svc = _build_drive_service()
    metadata = {"name": file_path.name, "parents": [folder_id]}
    ext = file_path.suffix.lower()
    mime_map = {
        ".mp4": "video/mp4",
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
    }
    mimetype = mime_map.get(ext, "application/octet-stream")
    media = MediaFileUpload(str(file_path), mimetype=mimetype, resumable=True)
    created = (
        svc.files()
        .create(body=metadata, media_body=media, fields="id,name,webViewLink,webContentLink")
        .execute()
    )
    file_id = created["id"]
    if public_link:
        try:
            svc.permissions().create(
                fileId=file_id,
                body={"type": "anyone", "role": "reader"},
            ).execute()
        except Exception:
            pass

    return {
        "id": file_id,
        "webViewLink": created.get("webViewLink", f"https://drive.google.com/file/d/{file_id}/view"),
        "webContentLink": created.get("webContentLink", f"https://drive.google.com/uc?id={file_id}&export=download"),
    }


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python drive_uploader.py <file_path> [folder_id]")
        raise SystemExit(1)
    fid = sys.argv[2] if len(sys.argv) >= 3 else os.getenv("GDRIVE_FOLDER_ID", "")
    if not fid:
        raise RuntimeError("Missing folder_id")
    print(upload_to_drive(Path(sys.argv[1]), fid))
