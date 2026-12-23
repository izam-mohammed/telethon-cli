from __future__ import annotations

from pathlib import Path

import pytest

from telethon_cli.config import load_settings, mask, parse_dotenv
from telethon_cli.errors import ConfigError


def test_parse_dotenv_skips_comments_and_blanks_and_strips_quotes_and_export():
    text = "\n".join(
        [
            "# a comment",
            "",
            "TG_API_ID=123",
            'TG_API_HASH="quoted value"',
            "export TG_SESSION='single quoted'",
            "not a pair",
        ]
    )
    assert parse_dotenv(text) == {
        "TG_API_ID": "123",
        "TG_API_HASH": "quoted value",
        "TG_SESSION": "single quoted",
    }


def test_load_settings_reads_the_env_file(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text("TG_API_ID=42\nTG_API_HASH=hashvalue\n", encoding="utf-8")
    settings = load_settings(env_file=env_file, environ={})
    assert settings.api_id == 42
    assert settings.api_hash == "hashvalue"


def test_real_environment_overrides_the_env_file(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text("TG_API_ID=42\nTG_API_HASH=from-file\n", encoding="utf-8")
    settings = load_settings(
        env_file=env_file,
        environ={"TG_API_ID": "99", "TG_API_HASH": "from-env"},
    )
    assert settings.api_id == 99
    assert settings.api_hash == "from-env"


def test_missing_credentials_name_the_variables(tmp_path: Path):
    with pytest.raises(ConfigError) as excinfo:
        load_settings(env_file=tmp_path / "none.env", environ={})
    message = str(excinfo.value)
    assert "TG_API_ID" in message and "TG_API_HASH" in message
    assert ".env.example" in message


def test_api_id_must_be_a_number(tmp_path: Path):
    with pytest.raises(ConfigError, match="whole number"):
        load_settings(env_file=tmp_path / "none.env", environ={"TG_API_ID": "abc", "TG_API_HASH": "x"})


def test_session_suffix_is_removed_because_telethon_adds_it(tmp_path: Path):
    settings = load_settings(
        env_file=tmp_path / "none.env",
        environ={"TG_API_ID": "1", "TG_API_HASH": "x", "TG_SESSION": str(tmp_path / "acct.session")},
    )
    assert settings.session == tmp_path / "acct"


def test_mask_keeps_only_the_last_three_characters():
    assert mask("abcdef0123") == "***123"
    assert mask("ab") == "***"
