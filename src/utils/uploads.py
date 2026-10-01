"""Upload hardening helpers.

Uploads are read incrementally so the API rejects oversized payloads before buffering
an unbounded request body. Declared source types are checked against minimal file
signatures before the data reaches object storage or asynchronous workers.
"""
from fastapi import UploadFile


class UploadLimitExceeded(ValueError):
    pass


async def read_upload_limited(
    upload: UploadFile,
    max_bytes: int,
    *,
    chunk_size: int = 1024 * 1024,
) -> bytes:
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")

    parts: list[bytes] = []
    total = 0
    while True:
        remaining = max_bytes - total
        chunk = await upload.read(min(chunk_size, remaining + 1))
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise UploadLimitExceeded(f"Upload exceeds {max_bytes} bytes")
        parts.append(chunk)
    return b"".join(parts)


def validate_source_signature(data: bytes, source_type: str) -> None:
    if not data:
        raise ValueError("Empty upload")

    if source_type == "OFFLINE_EKYC_ZIP":
        if not data.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
            raise ValueError("File content is not a ZIP archive")
        return

    if source_type == "OFFLINE_EKYC_XML":
        normalized = data
        if normalized.startswith(b"\xef\xbb\xbf"):
            normalized = normalized[3:]
        if not normalized.lstrip().startswith(b"<"):
            raise ValueError("File content is not XML")
        return

    if source_type == "PDF":
        if not data.startswith(b"%PDF-"):
            raise ValueError("File content is not a PDF")
        return

    if source_type == "IMAGE":
        jpeg = data.startswith(b"\xff\xd8\xff")
        png = data.startswith(b"\x89PNG\r\n\x1a\n")
        webp = len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
        if not (jpeg or png or webp):
            raise ValueError("File content is not a supported image")
        return

    raise ValueError(f"Unsupported source type: {source_type}")
