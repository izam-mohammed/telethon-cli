"""Message commands: registration, argument mapping, the --yes guard, dry runs, output and
the custom runners. Every call goes through RecordingClient, so nothing contacts Telegram.

Note: any test that calls main() builds the whole parser, so it needs spec.py to accept
bool arguments (see the shared-change note in the report). The rest of the file does not.
"""

from __future__ import annotations

import inspect
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from telethon import TelegramClient, types
from telethon.tl.custom.message import Message

from telethon_cli.cli import EXIT_OK, EXIT_TELEGRAM, EXIT_USAGE, main
from telethon_cli.commands import COMMANDS, group_messages
from tests.conftest import RecordingClient

COMMAND = {command.name: command for command in COMMANDS}
CHAT = "-1001234567890"
CHAT_ID = -1001234567890

# CLI name -> (Telethon method, effect), as planned in docs/COMMANDS.md.
EXPECTED = {
    "iter-messages": ("iter_messages", "read"),
    "edit-message": ("edit_message", "write"),
    "delete-messages": ("delete_messages", "destructive"),
    "forward-messages": ("forward_messages", "write"),
    "pin-message": ("pin_message", "write"),
    "unpin-message": ("unpin_message", "write"),
    "send-read-acknowledge": ("send_read_acknowledge", "write"),
}

# Minimal arguments for each guarded command. Each one is valid apart from --yes.
GUARDED_ARGV = {
    "edit-message": [CHAT, "5", "new text"],
    "delete-messages": [CHAT, "5"],
    "forward-messages": [CHAT, "5", "--from-peer", "@source"],
    "pin-message": [CHAT, "5"],
    "unpin-message": [CHAT],
    "send-read-acknowledge": [CHAT],
}


def real_message(**overrides) -> Message:
    """A real Telethon Message, so the output goes through message_dict as it does in use."""
    fields = {
        "id": 333,
        "peer_id": types.PeerChat(222),
        "date": datetime(2026, 12, 23, 9, 30, tzinfo=UTC),
        "message": "hello there",
        "out": True,
        "from_id": types.PeerUser(111),
    }
    fields.update(overrides)
    return Message(**fields)


def install(use_client, returns=None, **kwargs) -> RecordingClient:
    """Make every command use a RecordingClient with the given return values."""
    return use_client(RecordingClient(returns or {}, **kwargs))


# --- a. registration and contract -----------------------------------------


def test_every_message_command_is_registered():
    assert set(EXPECTED) <= set(COMMAND)


def test_each_command_wraps_the_expected_telethon_method_and_effect():
    actual = {spec.cli_name: (spec.method, spec.effect) for spec in group_messages.SPECS}
    assert actual == EXPECTED


@pytest.mark.parametrize("spec", group_messages.SPECS, ids=lambda spec: spec.cli_name)
def test_argument_names_are_telethon_parameter_names(spec):
    parameters = inspect.signature(getattr(TelegramClient, spec.method)).parameters
    unknown = [arg.name for arg in spec.args if arg.name not in parameters]
    assert unknown == []


# --- b. argument parsing ---------------------------------------------------


def test_iter_messages_turns_a_numeric_chat_into_an_integer(credentials, use_client, capsys):
    client = install(use_client, {"iter_messages": [real_message()]})
    assert main(["iter-messages", CHAT]) == EXIT_OK
    assert client.method_calls("iter_messages") == [{"entity": CHAT_ID, "limit": 20}]


def test_iter_messages_keeps_usernames_as_text(credentials, use_client, capsys):
    client = install(use_client, {"iter_messages": []})
    assert main(["iter-messages", "@somebody", "--limit", "3"]) == EXIT_OK
    assert client.method_calls("iter_messages") == [{"entity": "@somebody", "limit": 3}]


def test_iter_messages_limit_zero_means_all(credentials, use_client, capsys):
    client = install(use_client, {"iter_messages": []})
    assert main(["iter-messages", CHAT, "--limit", "0"]) == EXIT_OK
    assert client.method_calls("iter_messages")[0]["limit"] is None


def test_iter_messages_maps_every_option_to_its_telethon_name(credentials, use_client, capsys):
    client = install(use_client, {"iter_messages": []})
    argv = [
        "iter-messages",
        "@chat",
        "--limit",
        "0",
        "--offset-date",
        "2026-12-01",
        "--offset-id",
        "100",
        "--max-id",
        "90",
        "--min-id",
        "3",
        "--add-offset",
        "2",
        "--search",
        "invoice",
        "--from-user",
        "42",
        "--wait-time",
        "1.5",
        "--ids",
        "4",
        "5",
        "--reverse",
        "--reply-to",
        "7",
        "--scheduled",
    ]
    assert main(argv) == EXIT_OK
    assert client.method_calls("iter_messages") == [
        {
            "entity": "@chat",
            "limit": None,  # --limit 0 means all
            "offset_date": datetime(2026, 12, 1),
            "offset_id": 100,
            "max_id": 90,
            "min_id": 3,
            "add_offset": 2,
            "search": "invoice",
            "from_user": 42,
            "wait_time": 1.5,
            "ids": [4, 5],
            "reverse": True,
            "reply_to": 7,
            "scheduled": True,
        }
    ]


def test_edit_message_maps_ids_and_the_text(credentials, use_client, capsys):
    client = install(use_client, {"edit_message": real_message(id=5, message="new text")})
    assert main(["edit-message", CHAT, "5", "new text", "--yes"]) == EXIT_OK
    assert client.method_calls("edit_message") == [{"entity": CHAT_ID, "message": 5, "text": "new text"}]


def test_edit_message_link_preview_can_be_switched_off(credentials, use_client, capsys):
    client = install(use_client, {"edit_message": real_message()})
    assert main(["edit-message", CHAT, "5", "new text", "--yes", "--no-link-preview"]) == EXIT_OK
    assert client.method_calls("edit_message")[0]["link_preview"] is False


def test_delete_messages_takes_a_list_of_ids(credentials, use_client, capsys):
    client = install(use_client, {"delete_messages": []})
    assert main(["delete-messages", CHAT, "1", "2", "3", "--yes"]) == EXIT_OK
    assert client.method_calls("delete_messages") == [{"entity": CHAT_ID, "message_ids": [1, 2, 3]}]


def test_delete_messages_leaves_revoke_to_telethon_so_it_deletes_for_everyone(
    credentials, use_client, capsys
):
    client = install(use_client, {"delete_messages": []})
    assert main(["delete-messages", CHAT, "1", "--yes"]) == EXIT_OK
    assert "revoke" not in client.method_calls("delete_messages")[0]


def test_delete_messages_no_revoke_is_passed_through(credentials, use_client, capsys):
    client = install(use_client, {"delete_messages": []})
    assert main(["delete-messages", CHAT, "1", "--yes", "--no-revoke"]) == EXIT_OK
    assert client.method_calls("delete_messages")[0]["revoke"] is False


def test_forward_messages_maps_the_chats_and_the_ids(credentials, use_client, capsys):
    client = install(use_client, {"forward_messages": [real_message()]})
    argv = ["forward-messages", "-1001999", "7", "8", "--from-peer", CHAT, "--yes"]
    assert main(argv) == EXIT_OK
    assert client.method_calls("forward_messages") == [
        {"entity": -1001999, "messages": [7, 8], "from_peer": CHAT_ID}
    ]


def test_forward_messages_options_map_to_telethon_names(credentials, use_client, capsys):
    client = install(use_client, {"forward_messages": []})
    argv = [
        "forward-messages",
        "@dest",
        "7",
        "--from-peer",
        "@source",
        "--yes",
        "--silent",
        "--no-drop-author",
        "--top-msg-id",
        "4",
        "--schedule",
        "2026-12-30T09:00:00",
        "--send-as",
        "@mychannel",
        "--message-effect-id",
        "9",
    ]
    assert main(argv) == EXIT_OK
    kwargs = client.method_calls("forward_messages")[0]
    assert kwargs["silent"] is True
    assert kwargs["drop_author"] is False
    assert kwargs["top_msg_id"] == 4
    assert kwargs["schedule"] == datetime(2026, 12, 30, 9, 0)
    assert kwargs["send_as"] == "@mychannel"
    assert kwargs["message_effect_id"] == 9


def test_pin_message_maps_the_chat_and_the_id(credentials, use_client, capsys):
    client = install(use_client, {"pin_message": None})
    assert main(["pin-message", CHAT, "9", "--yes"]) == EXIT_OK
    assert client.method_calls("pin_message") == [{"entity": CHAT_ID, "message": 9}]


def test_pin_message_notify_and_pm_oneside_map_to_telethon_names(credentials, use_client, capsys):
    client = install(use_client, {"pin_message": None})
    assert main(["pin-message", CHAT, "9", "--yes", "--notify", "--pm-oneside"]) == EXIT_OK
    call = client.method_calls("pin_message")[0]
    assert call["notify"] is True
    assert call["pm_oneside"] is True


def test_unpin_message_with_an_id_passes_it_on(credentials, use_client, capsys):
    client = install(use_client, {"unpin_message": None})
    assert main(["unpin-message", CHAT, "--message", "9", "--yes"]) == EXIT_OK
    assert client.method_calls("unpin_message") == [{"entity": CHAT_ID, "message": 9}]


def test_unpin_message_without_an_id_leaves_message_out_so_telethon_unpins_all(
    credentials, use_client, capsys
):
    client = install(use_client, {"unpin_message": None})
    assert main(["unpin-message", CHAT, "--yes"]) == EXIT_OK
    assert client.method_calls("unpin_message") == [{"entity": CHAT_ID}]


def test_send_read_acknowledge_maps_max_id_and_the_clear_flags(credentials, use_client, capsys):
    client = install(use_client, {"send_read_acknowledge": True})
    argv = ["send-read-acknowledge", "@chat", "--max-id", "55", "--clear-mentions", "--yes"]
    assert main(argv) == EXIT_OK
    assert client.method_calls("send_read_acknowledge") == [
        {"entity": "@chat", "max_id": 55, "clear_mentions": True}
    ]


def test_send_read_acknowledge_without_max_id_marks_the_whole_chat(credentials, use_client, capsys):
    client = install(use_client, {"send_read_acknowledge": True})
    assert main(["send-read-acknowledge", "@chat", "--yes"]) == EXIT_OK
    assert client.method_calls("send_read_acknowledge") == [{"entity": "@chat"}]


def test_send_read_acknowledge_does_not_take_message_ids(credentials, use_client, capsys):
    # Telethon reads .id from each message here, so plain IDs would crash. Only max_id is offered.
    install(use_client)
    with pytest.raises(SystemExit) as excinfo:
        main(["send-read-acknowledge", "@chat", "--message", "5", "--yes"])
    assert excinfo.value.code == EXIT_USAGE


# --- c. the --yes guard ----------------------------------------------------


@pytest.mark.parametrize("name", sorted(GUARDED_ARGV))
def test_write_and_destructive_commands_refuse_without_yes(name, credentials, use_client, capsys):
    client = install(use_client)
    assert main([name, *GUARDED_ARGV[name]]) == EXIT_USAGE
    assert client.calls == []
    assert "--yes" in capsys.readouterr().err


def test_read_commands_need_no_yes(credentials, use_client, capsys):
    install(use_client, {"iter_messages": []})
    assert main(["iter-messages", CHAT]) == EXIT_OK


# --- d. dry runs -----------------------------------------------------------


@pytest.mark.parametrize("name", sorted(GUARDED_ARGV))
def test_dry_run_prints_the_plan_and_never_connects(name, credentials, forbid_client, capsys):
    assert main([name, *GUARDED_ARGV[name], "--dry-run"]) == EXIT_OK
    plan = json.loads(capsys.readouterr().out)
    method, effect = EXPECTED[name]
    assert plan["dry_run"] is True
    assert plan["method"] == method
    assert plan["effect"] == effect


def test_dry_run_of_edit_message_shows_the_arguments(credentials, forbid_client, capsys):
    assert main(["edit-message", CHAT, "5", "new text", "--dry-run"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {
        "dry_run": True,
        "method": "edit_message",
        "effect": "write",
        "arguments": {"entity": CHAT_ID, "message": 5, "text": "new text"},
    }


# --- e. output -------------------------------------------------------------


def test_iter_messages_prints_the_documented_message_shape(credentials, use_client, capsys):
    install(
        use_client, {"iter_messages": [real_message(), real_message(id=334, out=False, message="second")]}
    )
    assert main(["iter-messages", CHAT, "--limit", "2"]) == EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload[0] == {
        "id": 333,
        "chat_id": -222,
        "sender_id": 111,
        "date": "2026-12-23T09:30:00+00:00",
        "outgoing": True,
        "text": "hello there",
    }
    assert payload[1]["outgoing"] is False


def test_edit_message_prints_the_edited_message(credentials, use_client, capsys):
    install(use_client, {"edit_message": real_message(id=5, message="new text")})
    assert main(["edit-message", CHAT, "5", "new text", "--yes"]) == EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["id"] == 5
    assert payload["text"] == "new text"


def test_delete_messages_prints_telethon_results_and_drops_phone_numbers(credentials, use_client, capsys):
    affected = SimpleNamespace(to_dict=lambda: {"pts": 5, "pts_count": 2, "phone": "+10000000000"})
    install(use_client, {"delete_messages": [affected]})
    assert main(["delete-messages", CHAT, "1", "--yes"]) == EXIT_OK
    out = capsys.readouterr().out
    assert json.loads(out) == [{"pts": 5, "pts_count": 2}]
    assert "+10000000000" not in out


def test_pin_message_prints_ok_when_telethon_returns_nothing(credentials, use_client, capsys):
    install(use_client, {"pin_message": None})
    assert main(["pin-message", CHAT, "9", "--yes"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {"ok": True}


def test_send_read_acknowledge_prints_telethon_result(credentials, use_client, capsys):
    install(use_client, {"send_read_acknowledge": True})
    assert main(["send-read-acknowledge", "@chat", "--yes"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) is True


def test_message_output_never_contains_a_phone_number(credentials, use_client, capsys):
    install(use_client, {"iter_messages": [real_message()]})
    assert main(["iter-messages", CHAT]) == EXIT_OK
    out = capsys.readouterr().out
    assert "phone" not in out


# --- f. custom runners -----------------------------------------------------


def test_iter_messages_refuses_a_negative_limit_before_connecting(credentials, use_client, capsys):
    client = install(use_client, {"iter_messages": []})
    assert main(["iter-messages", CHAT, "--limit", "-1"]) == EXIT_USAGE
    assert client.method_calls("iter_messages") == []
    assert "--limit" in capsys.readouterr().err


def test_iter_messages_needs_a_login_and_never_prompts(credentials, use_client, capsys):
    client = install(use_client, authorized=False)
    assert main(["iter-messages", CHAT]) == EXIT_USAGE
    assert "tg start" in capsys.readouterr().err
    assert client.method_calls("iter_messages") == []


def test_iter_messages_unknown_chat_is_a_clear_error(credentials, use_client, capsys):
    install(use_client, errors={"iter_messages": ValueError('No user has "nobody" as username')})
    assert main(["iter-messages", "@nobody"]) == EXIT_TELEGRAM
    err = capsys.readouterr().err
    assert "no chat or user found" in err
    assert "Traceback" not in err


def test_forward_messages_needs_from_peer_and_refuses_before_connecting(credentials, use_client, capsys):
    client = install(use_client, {"forward_messages": []})
    assert main(["forward-messages", "@dest", "7", "--yes"]) == EXIT_USAGE
    assert client.calls == []
    assert "--from-peer" in capsys.readouterr().err


@pytest.mark.parametrize("bad", ["0", "-4"])
def test_pin_message_refuses_ids_that_would_unpin_everything(bad, credentials, use_client, capsys):
    client = install(use_client, {"pin_message": None})
    assert main(["pin-message", CHAT, bad, "--yes"]) == EXIT_USAGE
    assert client.method_calls("pin_message") == []
    assert "1 or more" in capsys.readouterr().err


def test_unpin_message_refuses_an_explicit_zero(credentials, use_client, capsys):
    client = install(use_client, {"unpin_message": None})
    assert main(["unpin-message", CHAT, "--message", "0", "--yes"]) == EXIT_USAGE
    assert client.method_calls("unpin_message") == []
    assert "leave it out" in capsys.readouterr().err.lower()


def test_unpin_all_dry_run_shows_no_message_so_the_plan_says_all(credentials, forbid_client, capsys):
    assert main(["unpin-message", CHAT, "--dry-run"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["arguments"] == {"entity": CHAT_ID}


def test_edit_message_log_has_the_text_length_but_never_the_text(credentials, use_client, capsys, tmp_path):
    install(use_client, {"edit_message": real_message(id=5, message="new text")})
    assert main(["edit-message", CHAT, "5", "a secret sentence", "--yes"]) == EXIT_OK
    logs = list((tmp_path / "logs").glob("edit-message-*.log"))
    assert len(logs) == 1
    content = logs[0].read_text(encoding="utf-8")
    assert "text_len=17" in content
    assert "a secret sentence" not in content
    assert "a secret sentence" not in capsys.readouterr().err
