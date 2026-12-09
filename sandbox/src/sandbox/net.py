"""Health check against the inventory service."""

from __future__ import annotations

import requests


def health(host: str, timeout: float = 10) -> bool:
    response = requests.get(f"http://{host}/health", timeout=timeout)
    return response.status_code == 200
