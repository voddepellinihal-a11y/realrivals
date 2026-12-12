"""Validate proof URLs at the API boundary.

The SPA renders proof URLs as links or image sources. Only explicit schemes are
allowed so a proof can never become a ``javascript:`` link or an HTML data URL
running in the victim's signed-in session.
"""
from urllib.parse import urlparse

from fastapi import HTTPException

ALLOWED_LINK_SCHEMES = ("http", "https")
ALLOWED_IMAGE_PREFIXES = (
    "data:image/png;base64,",
    "data:image/jpeg;base64,",
    "data:image/jpg;base64,",
    "data:image/gif;base64,",
    "data:image/webp;base64,",
)
MAX_URL_LENGTH = 4096


def validate_proof_url(value: object, proof_type: str) -> str:
    """Return a safe URL, or raise 422 for anything outside the allowlist."""
    if not isinstance(value, str):
        raise HTTPException(status_code=422,
                            detail="proof_url must be a string")
    url = value.strip()
    if not url or len(url) > MAX_URL_LENGTH:
        raise HTTPException(status_code=422,
                            detail="proof_url is empty or too long")

    lowered = url.lower()
    if proof_type == "photo" and any(lowered.startswith(p) for p in ALLOWED_IMAGE_PREFIXES):
        if len(url.split(",", 1)[1]) == 0:
            raise HTTPException(status_code=422,
                                detail="proof_url image data is empty")
        return url

    parsed = urlparse(url)
    if parsed.scheme not in ALLOWED_LINK_SCHEMES or not parsed.netloc:
        raise HTTPException(status_code=422,
                            detail="proof_url must be an http(s) URL or a supported image data URL")
    return url
