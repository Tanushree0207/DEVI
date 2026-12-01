"""Secure diagnostic report storage and validation outside public static paths."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from app.config import MAX_REPORT_UPLOAD_BYTES, UPLOAD_DIR

ALLOWED_REPORT_TYPES: dict[str, tuple[str, ...]] = {
    ".pdf": ("application/pdf",),
    ".png": ("image/png",),
    ".jpg": ("image/jpeg", "image/jpg"),
    ".jpeg": ("image/jpeg", "image/jpg"),
}

CANONICAL_MIME_BY_EXT: dict[str, str] = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


def _matches_magic_bytes(ext: str, content: bytes) -> bool:
    if ext == ".pdf":
        return content.startswith(b"%PDF-")
    if ext == ".png":
        return content.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".jpg", ".jpeg"):
        return content.startswith(b"\xff\xd8\xff")
    return False


async def save_diagnostic_report_file(upload: UploadFile) -> dict:
    """Validate and save an uploaded PDF/PNG/JPEG diagnostic report securely on disk."""
    original_name = Path(upload.filename or "report").name
    ext = Path(original_name).suffix.lower()

    if ext not in ALLOWED_REPORT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Only PDF, PNG, JPG, and JPEG files are allowed.",
        )

    declared_mime = (upload.content_type or "").lower().strip()
    if declared_mime and declared_mime not in ALLOWED_REPORT_TYPES[ext] and declared_mime != "application/octet-stream":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File MIME type '{declared_mime}' does not match extension '{ext}'.",
        )

    content = await upload.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    if len(content) > MAX_REPORT_UPLOAD_BYTES:
        max_mb = MAX_REPORT_UPLOAD_BYTES // (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {max_mb} MB.",
        )

    if not _matches_magic_bytes(ext, content):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content does not match a valid PDF, PNG, or JPEG signature.",
        )

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    report_uid = uuid.uuid4().hex
    stored_filename = f"{report_uid}{ext}"
    target_path = (UPLOAD_DIR / stored_filename).resolve()

    if target_path.parent != UPLOAD_DIR.resolve():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid storage path",
        )

    target_path.write_bytes(content)

    return {
        "report_uid": report_uid,
        "original_filename": original_name,
        "stored_filename": stored_filename,
        "storage_reference": f"reports/{stored_filename}",
        "content_type": CANONICAL_MIME_BY_EXT[ext],
        "file_size_bytes": len(content),
    }


def resolve_report_path(stored_filename: str) -> Path:
    """Resolve an existing report file safely inside UPLOAD_DIR."""
    safe_name = Path(stored_filename).name
    candidate = (UPLOAD_DIR / safe_name).resolve()
    upload_root = UPLOAD_DIR.resolve()
    if candidate.parent != upload_root or not candidate.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Diagnostic report file not found on storage.",
        )
    return candidate
