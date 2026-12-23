"""Each command against the fake client: what it asks Telethon for, and what it returns."""

from __future__ import annotations

import argparse
import asyncio
from types import SimpleNamespace

import pytest

from telethon_cli.client import open_client, to_entity
from telethon_cli.commands import COMMANDS
from telethon_cli.config import Settings
from telethon_cli.errors import CliError, GuardError, NotLoggedIn, UsageError
from tests.conftest import FakeClient, make_dialog, make_message, make_user

COMMAND = {command.name: command for command in COMMANDS}


def settings_for(tmp_path) -> Settings:
    return Settings(api_id=1, api_hash="abcdefghij", session=tmp_path / "acct", log_dir=tmp_path / "logs")


def run(name: str, tmp_path, **fields) -> object:
    args = argparse.Namespace(**fields)
    return asyncio.run(COMMAND[name].run(args, settings_for(tmp_path)))


# --- get-me ---------------------------------------------------------------


def test_get_me_returns_the_user_without_phone(tmp_path, use_client):
    use_client(FakeClient(me=make_user()))
    result = run("get-me", tmp_path)
    assert result["id"] == 111 and result["username"] == "example_user"
    assert "phone" not in result


def test_get_me_raises_not_logged_in_when_telethon_returns_none(tmp_path, use_client):
    use_client(FakeClient(authorized=True, me=None))
    with pytest.raises(NotLoggedIn):
        run("get-me", tmp_path)


# --- start ----------------------------------------------------------------


def set_tty(monkeypatch, is_terminal: bool) -> None:
    """Pretend stdin is (or is not) a terminal, as the client module checks it."""
    monkeypatch.setattr("telethon_cli.client.sys.stdin", SimpleNamespace(isatty=lambda: is_terminal))


def test_start_is_the_only_path_that_may_prompt(tmp_path, use_client, monkeypatch):
    fake = use_client(FakeClient(authorized=False, me=make_user()))
    set_tty(monkeypatch, True)
    run("start", tmp_path)
    assert ("start",) in fake.calls


def test_start_refuses_to_prompt_without_a_terminal(tmp_path, use_client, monkeypatch):
    fake = use_client(FakeClient(authorized=False, me=make_user()))
    set_tty(monkeypatch, False)
    with pytest.raises(CliError, match="no terminal"):
        run("start", tmp_path)
    assert ("start",) not in fake.calls


def test_other_commands_never_prompt_when_not_logged_in(tmp_path, use_client):
    fake = use_client(FakeClient(authorized=False, me=make_user()))
    with pytest.raises(NotLoggedIn, match="tg start"):
        run("get-me", tmp_path)
    assert ("start",) not in fake.calls


# --- get-dialogs ----------------------------------------------------------


def test_get_dialogs_default_limit_is_twenty(tmp_path, use_client):
    fake = use_client(FakeClient(dialogs=[make_dialog(id=i) for i in range(30)]))
    result = run("get-dialogs", tmp_path, limit=20)
    assert ("get_dialogs", 20) in fake.calls
    assert len(result) == 20
    assert result[0]["kind"] == "group"


def test_get_dialogs_zero_means_all(tmp_path, use_client):
    fake = use_client(FakeClient(dialogs=[make_dialog(id=i) for i in range(5)]))
    result = run("get-dialogs", tmp_path, limit=0)
    assert ("get_dialogs", None) in fake.calls
    assert len(result) == 5


def test_get_dialogs_refuses_a_negative_limit(tmp_path, use_client):
    use_client(FakeClient())
    with pytest.raises(UsageError):
        run("get-dialogs", tmp_path, limit=-1)


# --- get-messages ---------------------------------------------------------


def test_get_messages_passes_numeric_ids_as_integers(tmp_path, use_client):
    fake = use_client(FakeClient(messages=[make_message()]))
    result = run("get-messages", tmp_path, chat="-1001234567890", limit=20)
    assert ("get_messages", -1001234567890, 20) in fake.calls
    assert result[0]["text"] == "hello there"


def test_unknown_username_becomes_a_clear_chat_not_found_error(tmp_path, use_client):
    from telethon_cli.errors import ChatNotFound

    use_client(FakeClient(error=ValueError('No user has "nobody_here" as username')))
    with pytest.raises(ChatNotFound, match="nobody_here"):
        run("get-messages", tmp_path, chat="@nobody_here", limit=1)


def test_get_messages_passes_usernames_through_as_text(tmp_path, use_client):
    fake = use_client(FakeClient(messages=[]))
    run("get-messages", tmp_path, chat="@somebody", limit=5)
    assert ("get_messages", "@somebody", 5) in fake.calls


def test_to_entity_treats_only_whole_numbers_as_ids():
    assert to_entity(" 42 ") == 42
    assert to_entity("-100") == -100
    assert to_entity("me") == "me"
    assert to_entity("+15551234567") == "+15551234567"


# --- send-message ---------------------------------------------------------


def test_send_message_without_yes_is_refused_and_never_connects(tmp_path, forbid_client):
    with pytest.raises(GuardError, match="--yes"):
        run("send-message", tmp_path, chat="@somebody", text="hi", yes=False, dry_run=False)


def test_send_message_dry_run_returns_the_plan_and_never_connects(tmp_path, forbid_client):
    result = run("send-message", tmp_path, chat="@somebody", text="hi there", yes=False, dry_run=True)
    assert result == {"dry_run": True, "chat": "@somebody", "text_len": 8}


def test_send_message_with_yes_sends_and_returns_the_message(tmp_path, use_client):
    fake = use_client(FakeClient(sent=make_message(id=900, raw_text="hi there")))
    result = run("send-message", tmp_path, chat="-100555", text="hi there", yes=True, dry_run=False)
    assert ("send_message", -100555, "hi there") in fake.calls
    assert result["id"] == 900
    assert result["text"] == "hi there"


# --- open_client ----------------------------------------------------------


def test_open_client_always_disconnects(tmp_path, use_client):
    fake = use_client(FakeClient(authorized=True, me=make_user()))

    async def use():
        async with open_client(settings_for(tmp_path)) as client:
            assert client.is_connected()

    asyncio.run(use())
    assert fake.calls[-1] == ("disconnect",)


# --- registry -------------------------------------------------------------


def test_every_implemented_command_has_a_unique_kebab_case_name():
    names = [command.name for command in COMMANDS]
    assert len(names) == len(set(names))
    assert all(name == name.lower() and "_" not in name for name in names)
