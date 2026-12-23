"""Settings from the environment and an optional .env file.

Precedence: real environment variables, then the .env file, then defaults.
Secrets come only from the environment or .env, never from command-line
flags, so they stay out of shell history and logs.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from telethon_cli.errors import ConfigError

ENV_API_ID = "TG_API_ID"
ENV_API_HASH = "TG_API_HASH"
ENV_SESSION = "TG_SESSION"
ENV_LOG_DIR = "TG_LOG_DIR"
ENV_FILE = "TG_ENV_FILE"

DEFAULT_ENV_FILE = Path(".env")
DEFAULT_SESSION = Path("~/.config/telethon-cli/account")
DEFAULT_LOG_DIR = Path("~/.local/state/telethon-cli/logs")


@dataclass(frozen=True)
class Settings:
    """Everything a command needs to reach Telegram."""

    api_id: int
    api_hash: str
    session: Path  # Telethon adds the ".session" suffix itself
    log_dir: Path


def parse_dotenv(text: str) -> dict[str, str]:
    """Read KEY=VALUE lines. Skips blanks and comments, accepts 'export ' and quoted values."""
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :]
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def load_settings(
    env_file: Path | None = None, environ: Mapping[str, str] | None = None
) -> Settings:
    """Build Settings from the .env file and the environment. Raises ConfigError if incomplete."""
    environ = os.environ if environ is None else environ
    path = env_file or Path(environ.get(ENV_FILE) or DEFAULT_ENV_FILE)
    file_values = parse_dotenv(path.read_text(encoding="utf-8")) if path.is_file() else {}
    merged = {**file_values, **environ}  # real environment wins over the file

    missing = [name for name in (ENV_API_ID, ENV_API_HASH) if not merged.get(name)]
    if missing:
        raise ConfigError(
            f"missing {', '.join(missing)}. Set them in the environment or in {path}. "
            "See .env.example for what each one is."
        )
    try:
        api_id = int(merged[ENV_API_ID])
    except ValueError as exc:
        raise ConfigError(f"{ENV_API_ID} must be a whole number from my.telegram.org") from exc

    session = Path(merged.get(ENV_SESSION) or DEFAULT_SESSION).expanduser()
    if session.suffix == ".session":
        session = session.with_suffix("")
    log_dir = Path(merged.get(ENV_LOG_DIR) or DEFAULT_LOG_DIR).expanduser()
    return Settings(
        api_id=api_id,
        api_hash=merged[ENV_API_HASH],
        session=session,
        log_dir=log_dir,
    )


def mask(value: str) -> str:
    """Hide a secret for log lines, keeping only its last three characters."""
    return f"***{value[-3:]}" if len(value) > 3 else "***"
