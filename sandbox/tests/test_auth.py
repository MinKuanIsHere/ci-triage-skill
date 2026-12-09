import pytest

from sandbox.auth import is_valid_token, status_for


def test_requires_token():
    assert status_for("/private", None) == 401


def test_invalid_token_is_forbidden():
    assert status_for("/private", "bad") == 403


@pytest.mark.parametrize("path", [f"/public/page-{i}" for i in range(10)])
def test_public_paths_are_open(path):
    assert status_for(path, None) == 200


@pytest.mark.parametrize("token", [f"tok_{'x' * n}" for n in range(8, 18)])
def test_valid_tokens(token):
    assert is_valid_token(token)
    assert status_for("/private/orders", token) == 200
