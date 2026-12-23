"""The user and entity commands: get-entity, get-input-entity, get-peer-id and is-bot.

Every test uses RecordingClient, so nothing here contacts Telegram. The test values are real
Telethon TL types, so the output is checked against the shapes Telethon really produces.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from telethon.tl import types

from telethon_cli.cli import EXIT_OK, EXIT_USAGE, main
from telethon_cli.commands import COMMANDS, group_users
from tests.conftest import RecordingClient

pytestmark = pytest.mark.usefixtures("credentials")

COMMAND = {command.name: command for command in COMMANDS}
PHONE = "+10000000000"
DATE = datetime(2026, 12, 23, 9, 30, tzinfo=timezone.utc)


def user(**overrides):
    data = {
        "id": 1,
        "first_name": "Example",
        "last_name": "User",
        "username": "example_user",
        "access_hash": 99,
        "phone": PHONE,
    }
    data.update(overrides)
    return types.User(**data)


def channel():
    return types.Channel(
        id=5,
        title="News",
        photo=types.ChatPhotoEmpty(),
        date=DATE,
        access_hash=4,
        broadcast=True,
    )


# --- registration and effects ------------------------------------------------


def test_every_command_in_this_group_is_registered():
    for name in ("get-entity", "get-input-entity", "get-peer-id", "is-bot"):
        assert name in COMMAND
        assert COMMAND[name].summary


def test_specs_name_the_telethon_method_and_its_effect():
    effects = {spec.method: spec.effect for spec in group_users.SPECS}
    assert effects == {
        "get_entity": "read",
        "get_input_entity": "read",
        "get_peer_id": "read",
        "is_bot": "read",
    }


def test_is_bot_takes_no_arguments():
    (spec,) = [spec for spec in group_users.SPECS if spec.method == "is_bot"]
    assert spec.args == ()


# --- get-entity -------------------------------------------------------------


def test_get_entity_turns_numeric_entries_into_ids_and_passes_a_list(use_client):
    client = use_client(RecordingClient(returns={"get_entity": []}))
    assert main(["get-entity", "-1001234567890", "@somebody", "me"]) == EXIT_OK
    assert client.method_calls("get_entity") == [{"entity": [-1001234567890, "@somebody", "me"]}]


def test_get_entity_needs_at_least_one_entry(use_client):
    use_client(RecordingClient())
    with pytest.raises(SystemExit) as excinfo:
        main(["get-entity"])
    assert excinfo.value.code == 2


def test_get_entity_always_prints_a_list_and_no_phone(use_client, capsys):
    use_client(RecordingClient(returns={"get_entity": [user(), channel()]}))
    assert main(["get-entity", "@somebody"]) == EXIT_OK
    out = capsys.readouterr().out
    assert json.loads(out) == [
        {"id": 1, "username": "example_user", "first_name": "Example", "last_name": "User", "is_bot": False},
        {"id": -1000000000005, "kind": "channel", "title": "News", "username": None},
    ]
    assert PHONE not in out
    assert "phone" not in out


def test_get_entity_logs_counts_and_not_names(use_client, capsys):
    use_client(RecordingClient(returns={"get_entity": [user()]}))
    assert main(["get-entity", "@somebody"]) == EXIT_OK
    err = capsys.readouterr().err
    assert "get_entity count=1" in err
    assert "Example" not in err


def test_get_entity_for_an_unknown_username_is_a_clear_error(use_client, capsys):
    use_client(RecordingClient(errors={"get_entity": ValueError("no user has that username")}))
    assert main(["get-entity", "@nobody_here"]) == 1  # ChatNotFound exits 1
    err = capsys.readouterr().err
    assert "no chat or user found for" in err
    assert "@nobody_here" in err
    assert "Traceback" not in err


# --- get-input-entity ---------------------------------------------------------


def test_get_input_entity_turns_numeric_ids_into_ids(use_client):
    client = use_client(RecordingClient())
    assert main(["get-input-entity", "-1001234567890"]) == EXIT_OK
    assert client.method_calls("get_input_entity") == [{"peer": -1001234567890}]


def test_get_input_entity_passes_usernames_through_as_text(use_client):
    client = use_client(RecordingClient())
    assert main(["get-input-entity", "@somebody"]) == EXIT_OK
    assert client.method_calls("get_input_entity") == [{"peer": "@somebody"}]


def test_get_input_entity_prints_the_type_and_id_but_not_the_access_hash(use_client, capsys):
    peer = types.InputPeerChannel(channel_id=5, access_hash=7741)
    use_client(RecordingClient(returns={"get_input_entity": peer}))
    assert main(["get-input-entity", "-1000000000005"]) == EXIT_OK
    out = capsys.readouterr().out
    assert json.loads(out) == {"_": "InputPeerChannel", "channel_id": 5}
    assert "access_hash" not in out
    assert "7741" not in out


def test_get_input_entity_for_an_unknown_chat_is_a_clear_error(use_client, capsys):
    use_client(RecordingClient(errors={"get_input_entity": ValueError("no entity")}))
    assert main(["get-input-entity", "@nobody_here"]) == 1
    assert "no chat or user found for '@nobody_here'" in capsys.readouterr().err


# --- get-peer-id ---------------------------------------------------------------


def test_get_peer_id_uses_telethon_default_when_add_mark_is_not_given(use_client, capsys):
    client = use_client(RecordingClient(returns={"get_peer_id": -1000000000005}))
    assert main(["get-peer-id", "@somebody"]) == EXIT_OK
    assert client.method_calls("get_peer_id") == [{"peer": "@somebody"}]
    assert json.loads(capsys.readouterr().out) == -1000000000005


def test_get_peer_id_no_add_mark_asks_for_the_plain_id(use_client, capsys):
    client = use_client(RecordingClient(returns={"get_peer_id": 5}))
    assert main(["get-peer-id", "-1000000000005", "--no-add-mark"]) == EXIT_OK
    assert client.method_calls("get_peer_id") == [{"peer": -1000000000005, "add_mark": False}]
    assert json.loads(capsys.readouterr().out) == 5


def test_get_peer_id_add_mark_on_is_passed_through(use_client):
    client = use_client(RecordingClient(returns={"get_peer_id": 1}))
    assert main(["get-peer-id", "1", "--add-mark"]) == EXIT_OK
    assert client.method_calls("get_peer_id") == [{"peer": 1, "add_mark": True}]


# --- is-bot ---------------------------------------------------------------------


def test_is_bot_prints_true_for_a_bot_account(use_client, capsys):
    client = use_client(RecordingClient(returns={"is_bot": True}))
    assert main(["is-bot"]) == EXIT_OK
    assert client.method_calls("is_bot") == [{}]
    assert json.loads(capsys.readouterr().out) is True


def test_is_bot_prints_false_for_a_user_account(use_client, capsys):
    use_client(RecordingClient(returns={"is_bot": False}))
    assert main(["is-bot"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) is False


def test_is_bot_refuses_arguments(use_client):
    client = use_client(RecordingClient())
    with pytest.raises(SystemExit) as excinfo:
        main(["is-bot", "@somebody"])
    assert excinfo.value.code == 2
    assert client.calls == []


def test_read_commands_refuse_to_run_without_a_session(use_client, capsys):
    client = use_client(RecordingClient(authorized=False))
    assert main(["is-bot"]) == EXIT_USAGE
    assert "tg start" in capsys.readouterr().err
    assert client.method_calls("is_bot") == []
