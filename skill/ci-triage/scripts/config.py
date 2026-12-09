"""Settings for the ci-triage pipeline: environment variables first, then a .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    account_id: str | None
    api_token: str | None
    system1: bool

    def __repr__(self) -> str:
        token = "***" if self.api_token else None
        return f"Settings(account_id={self.account_id!r}, api_token={token!r}, system1={self.system1})"


def _find_dotenv() -> Path | None:
    for directory in (Path.cwd(), *Path.cwd().parents):
        candidate = directory / ".env"
        if candidate.is_file():
            return candidate
    return None


def _read_dotenv(path: Path | None) -> dict[str, str]:
    if path is None or not path.is_file():
        return {}
    values: dict[str, str] = {}
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def load_settings(env: Mapping[str, str] | None = None, dotenv_path: Path | None = None) -> Settings:
    env = os.environ if env is None else env
    file_values = _read_dotenv(dotenv_path if dotenv_path is not None else _find_dotenv())

    def get(key: str) -> str | None:
        return env.get(key) or file_values.get(key) or None

    system1 = (get("CI_TRIAGE_SYSTEM1") or "on").lower() != "off"
    settings = Settings(account_id=get("CF_ACCOUNT_ID"), api_token=get("CF_API_TOKEN"), system1=system1)
    if system1 and not (settings.account_id and settings.api_token):
        raise ConfigError("CF_ACCOUNT_ID / CF_API_TOKEN missing: set them in the environment or .env")
    return settings
