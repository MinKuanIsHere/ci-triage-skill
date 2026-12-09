import os

from sandbox.net import health


def test_service_health():
    assert health(os.environ.get("INTEGRATION_HOST", "127.0.0.1:8000"), timeout=10)
