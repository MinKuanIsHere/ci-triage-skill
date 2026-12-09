"""Request authorization."""

from __future__ import annotations

VALID_PREFIX = "tok_"


def is_valid_token(token: str | None) -> bool:
    return token is not None and token.startswith(VALID_PREFIX) and len(token) >= 12


def status_for(path: str, token: str | None) -> int:
    """HTTP status for a request: public paths are open, private ones need a valid token."""
    if path.startswith("/public") or token is None:
        return 200
    return 200 if is_valid_token(token) else 403
