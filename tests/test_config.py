import pytest

from config import ConfigError, Settings, load_settings


def write_dotenv(tmp_path, text):
    path = tmp_path / ".env"
    path.write_text(text)
    return path


def test_env_overrides_dotenv(tmp_path):
    dotenv = write_dotenv(tmp_path, "CF_ACCOUNT_ID=from_file\nCF_API_TOKEN=file_token\n")
    s = load_settings(env={"CF_ACCOUNT_ID": "from_env"}, dotenv_path=dotenv)
    assert s.account_id == "from_env"
    assert s.api_token == "file_token"


def test_dotenv_used_when_env_missing(tmp_path):
    dotenv = write_dotenv(tmp_path, "CF_ACCOUNT_ID=acct\nCF_API_TOKEN=tok\n")
    s = load_settings(env={}, dotenv_path=dotenv)
    assert (s.account_id, s.api_token, s.system1) == ("acct", "tok", True)


def test_system1_off_needs_no_credentials(tmp_path):
    s = load_settings(env={"CI_TRIAGE_SYSTEM1": "OFF"}, dotenv_path=tmp_path / "missing")
    assert s.system1 is False
    assert s.api_token is None


def test_missing_credentials_raises_when_system1_on(tmp_path):
    with pytest.raises(ConfigError, match="CF_ACCOUNT_ID / CF_API_TOKEN missing"):
        load_settings(env={}, dotenv_path=tmp_path / "missing")


def test_settings_repr_masks_token():
    s = Settings(account_id="acct", api_token="cfut_secret", system1=True)
    assert "cfut_secret" not in repr(s)
    assert "***" in repr(s)


def test_dotenv_ignores_comments_and_quotes(tmp_path):
    dotenv = write_dotenv(tmp_path, '# comment\n\nCF_ACCOUNT_ID=\'acct\'\nCF_API_TOKEN="abc"\n')
    s = load_settings(env={}, dotenv_path=dotenv)
    assert s.account_id == "acct"
    assert s.api_token == "abc"
