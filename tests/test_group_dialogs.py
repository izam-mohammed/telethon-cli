"""The chat list commands: iter-dialogs, get-drafts, iter-drafts, delete-dialog and edit-folder.

Every test uses RecordingClient, so nothing here contacts Telegram. Telethon objects are
real TL types, built from telethon.tl.types, so the output is checked against what Telethon
really returns.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from telethon import utils
from telethon.tl import types
from telethon.tl.custom.dialog import Dialog
from telethon.tl.custom.draft import Draft

from telethon_cli.cli import EXIT_OK, EXIT_USAGE, main
from telethon_cli.commands import COMMANDS, group_dialogs
from tests.conftest import RecordingClient

pytestmark = pytest.mark.usefixtures("credentials")

COMMAND = {command.name: command for command in COMMANDS}
PHONE = "+10000000000"
DATE = datetime(2026, 12, 23, 9, 30, tzinfo=UTC)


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


def group():
    return types.Chat(
        id=7,
        title="Test Group",
        photo=types.ChatPhotoEmpty(),
        participants_count=3,
        date=DATE,
        version=1,
    )


def channel():
    return types.Channel(
        id=5,
        title="News",
        photo=types.ChatPhotoEmpty(),
        date=DATE,
        access_hash=4,
        broadcast=True,
    )


def dialog(entity, *, unread=3, pinned=False, folder_id=None):
    """A real Telethon Dialog for an entity, as iter_dialogs yields it."""
    raw = types.Dialog(
        peer=utils.get_peer(entity),
        top_message=0,
        read_inbox_max_id=0,
        read_outbox_max_id=0,
        unread_count=unread,
        unread_mentions_count=0,
        unread_reactions_count=0,
        unread_poll_votes_count=0,
        notify_settings=None,
        pinned=pinned,
        folder_id=folder_id,
    )
    return Dialog(None, raw, {utils.get_peer_id(entity): entity}, None)


def draft(entity, text="hello there", *, entities=None, link_preview=False):
    """A real Telethon Draft, as get_drafts yields it."""
    message = types.DraftMessage(
        message=text,
        no_webpage=not link_preview,
        reply_to=None,
        entities=entities,
        date=DATE,
    )
    return Draft(None, entity, message)


# --- registration ---------------------------------------------------------


def test_every_command_in_this_group_is_registered():
    for name in ("iter-dialogs", "get-drafts", "iter-drafts", "delete-dialog", "edit-folder"):
        assert name in COMMAND
        assert COMMAND[name].summary


def test_specs_name_the_telethon_method_and_its_effect():
    effects = {spec.method: spec.effect for spec in group_dialogs.SPECS}
    assert effects == {
        "iter_dialogs": "read",
        "get_drafts": "read",
        "iter_drafts": "read",
        "delete_dialog": "destructive",
        "edit_folder": "write",
    }


# --- iter-dialogs: argument parsing ----------------------------------------


def test_iter_dialogs_defaults_to_twenty(use_client):
    client = use_client(RecordingClient(returns={"iter_dialogs": []}))
    assert main(["iter-dialogs"]) == EXIT_OK
    assert client.method_calls("iter_dialogs") == [{"limit": 20}]


def test_iter_dialogs_zero_means_all_so_no_limit_is_sent(use_client):
    client = use_client(RecordingClient(returns={"iter_dialogs": []}))
    assert main(["iter-dialogs", "--limit", "0"]) == EXIT_OK
    assert client.method_calls("iter_dialogs") == [{}]


def test_iter_dialogs_options_use_the_telethon_parameter_names(use_client):
    client = use_client(RecordingClient(returns={"iter_dialogs": []}))
    argv = [
        "iter-dialogs",
        "--limit",
        "5",
        "--offset-date",
        "2026-12-01T10:00:00",
        "--offset-id",
        "9",
        "--ignore-pinned",
        "--no-ignore-migrated",
        "--folder",
        "1",
        "--archived",
    ]
    assert main(argv) == EXIT_OK
    assert client.method_calls("iter_dialogs") == [
        {
            "limit": 5,
            "offset_date": datetime(2026, 12, 1, 10, 0, 0),
            "offset_id": 9,
            "ignore_pinned": True,
            "ignore_migrated": False,
            "folder": 1,
            "archived": True,
        }
    ]


def test_iter_dialogs_rejects_a_date_that_is_not_iso(use_client):
    client = use_client(RecordingClient())
    with pytest.raises(SystemExit) as excinfo:
        main(["iter-dialogs", "--offset-date", "next tuesday"])
    assert excinfo.value.code == 2
    assert client.calls == []


def test_iter_dialogs_prints_each_chat_in_the_documented_shape(use_client, capsys):
    chats = [dialog(user()), dialog(group(), pinned=True), dialog(channel(), folder_id=1)]
    use_client(RecordingClient(returns={"iter_dialogs": chats}))
    assert main(["iter-dialogs", "--limit", "0"]) == EXIT_OK
    out = capsys.readouterr().out
    assert json.loads(out) == [
        {
            "id": 1,
            "name": "Example User",
            "kind": "user",
            "unread_count": 3,
            "pinned": False,
            "archived": False,
        },
        {
            "id": -7,
            "name": "Test Group",
            "kind": "group",
            "unread_count": 3,
            "pinned": True,
            "archived": False,
        },
        {
            "id": -1000000000005,
            "name": "News",
            "kind": "channel",
            "unread_count": 3,
            "pinned": False,
            "archived": True,
        },
    ]
    assert PHONE not in out


def test_iter_dialogs_is_a_read_command_and_takes_no_yes(use_client):
    use_client(RecordingClient(returns={"iter_dialogs": []}))
    with pytest.raises(SystemExit):
        main(["iter-dialogs", "--yes"])


# --- get-drafts and iter-drafts: custom runner -----------------------------


@pytest.mark.parametrize("command, method", [("get-drafts", "get_drafts"), ("iter-drafts", "iter_drafts")])
def test_drafts_without_entity_send_no_entity(command, method, use_client, capsys):
    client = use_client(RecordingClient(returns={method: []}))
    assert main([command]) == EXIT_OK
    assert client.method_calls(method) == [{}]
    assert json.loads(capsys.readouterr().out) == []


@pytest.mark.parametrize("command, method", [("get-drafts", "get_drafts"), ("iter-drafts", "iter_drafts")])
def test_drafts_turn_numeric_chats_into_ids(command, method, use_client):
    client = use_client(RecordingClient(returns={method: []}))
    assert main([command, "--entity", "me", "-1001234567890", "@somebody"]) == EXIT_OK
    assert client.method_calls(method) == [{"entity": ["me", -1001234567890, "@somebody"]}]


@pytest.mark.parametrize("command, method", [("get-drafts", "get_drafts"), ("iter-drafts", "iter_drafts")])
def test_drafts_print_the_exact_text_and_chat_id(command, method, use_client, capsys):
    entity = user()
    emphasised = draft(
        entity,
        "hello there",
        entities=[types.MessageEntityBold(offset=0, length=5)],
        link_preview=True,
    )
    use_client(RecordingClient(returns={method: [emphasised]}))
    assert main([command]) == EXIT_OK
    out = capsys.readouterr().out
    assert json.loads(out) == [
        {
            "chat_id": 1,
            "text": "hello there",
            "date": "2026-12-23T09:30:00+00:00",
            "link_preview": True,
            "reply_to_msg_id": None,
        }
    ]
    assert "**" not in out  # the markdown form is not printed
    assert PHONE not in out


def test_drafts_log_counts_but_not_the_text(use_client, capsys):
    use_client(RecordingClient(returns={"get_drafts": [draft(user(), "a private draft")]}))
    assert main(["get-drafts"]) == EXIT_OK
    err = capsys.readouterr().err
    assert "get_drafts done count=1" in err
    assert "a private draft" not in err


def test_drafts_for_an_unknown_chat_are_a_clear_error(use_client, capsys):
    use_client(RecordingClient(errors={"get_drafts": ValueError("no entity found")}))
    assert main(["get-drafts", "--entity", "@nobody_here"]) == 1  # ChatNotFound exits 1
    err = capsys.readouterr().err
    assert "no chat or user found for '@nobody_here'" in err
    assert "Traceback" not in err


def test_drafts_need_a_logged_in_session(use_client, capsys):
    client = use_client(RecordingClient(authorized=False))
    assert main(["iter-drafts"]) == EXIT_USAGE
    assert "tg start" in capsys.readouterr().err
    assert client.method_calls("iter_drafts") == []


# --- delete-dialog ----------------------------------------------------------


def test_delete_dialog_sends_the_chat_and_leaves_revoke_to_telethon(use_client, capsys):
    client = use_client(RecordingClient())
    assert main(["delete-dialog", "-1001234567890", "--yes"]) == EXIT_OK
    assert client.method_calls("delete_dialog") == [{"entity": -1001234567890}]
    assert json.loads(capsys.readouterr().out) == {"ok": True}


def test_delete_dialog_revoke_flag_maps_to_revoke(use_client):
    client = use_client(RecordingClient())
    assert main(["delete-dialog", "@somebody", "--yes", "--revoke"]) == EXIT_OK
    assert main(["delete-dialog", "@somebody", "--yes", "--no-revoke"]) == EXIT_OK
    assert client.method_calls("delete_dialog") == [
        {"entity": "@somebody", "revoke": True},
        {"entity": "@somebody", "revoke": False},
    ]


def test_delete_dialog_without_yes_is_refused_and_makes_no_call(use_client, capsys):
    client = use_client(RecordingClient())
    assert main(["delete-dialog", "@somebody"]) == EXIT_USAGE
    assert "--yes" in capsys.readouterr().err
    assert client.calls == []


def test_delete_dialog_dry_run_prints_the_plan_and_never_connects(forbid_client, capsys):
    assert main(["delete-dialog", "@somebody", "--revoke", "--dry-run"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {
        "dry_run": True,
        "method": "delete_dialog",
        "effect": "destructive",
        "arguments": {"entity": "@somebody", "revoke": True},
    }


def test_delete_dialog_prints_telethon_updates_without_the_phone(use_client, capsys):
    updates = types.Updates(updates=[], users=[user()], chats=[], date=DATE, seq=0)
    use_client(RecordingClient(returns={"delete_dialog": updates}))
    assert main(["delete-dialog", "@somebody", "--yes"]) == EXIT_OK
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert payload["_"] == "Updates"
    assert PHONE not in out
    assert "phone" not in out


def test_delete_dialog_for_an_unknown_chat_is_a_clear_error(use_client, capsys):
    use_client(RecordingClient(errors={"delete_dialog": ValueError("no entity found")}))
    assert main(["delete-dialog", "@nobody_here", "--yes"]) == 1
    assert "no chat or user found for '@nobody_here'" in capsys.readouterr().err


# --- edit-folder: custom runner ---------------------------------------------


def test_edit_folder_one_number_applies_to_every_chat(use_client):
    client = use_client(RecordingClient())
    assert main(["edit-folder", "@alpha", "-1001234567890", "--folder", "1", "--yes"]) == EXIT_OK
    assert client.method_calls("edit_folder") == [{"entity": ["@alpha", -1001234567890], "folder": [1, 1]}]


def test_edit_folder_one_number_per_chat_in_order(use_client):
    client = use_client(RecordingClient())
    assert main(["edit-folder", "@alpha", "@beta", "--folder", "1", "0", "--yes"]) == EXIT_OK
    assert client.method_calls("edit_folder") == [{"entity": ["@alpha", "@beta"], "folder": [1, 0]}]


def test_edit_folder_refuses_a_count_mismatch_before_connecting(forbid_client, capsys):
    assert main(["edit-folder", "@a", "@b", "@c", "--folder", "1", "0", "--yes"]) == EXIT_USAGE
    assert "got 2 folder numbers for 3 chats" in capsys.readouterr().err


def test_edit_folder_refuses_a_missing_folder_before_connecting(forbid_client, capsys):
    assert main(["edit-folder", "@a", "--yes"]) == EXIT_USAGE
    assert "--folder" in capsys.readouterr().err


def test_edit_folder_without_yes_is_refused_and_makes_no_call(use_client, capsys):
    client = use_client(RecordingClient())
    assert main(["edit-folder", "@a", "--folder", "1"]) == EXIT_USAGE
    assert "--yes" in capsys.readouterr().err
    assert client.calls == []


def test_edit_folder_dry_run_prints_the_plan_and_never_connects(forbid_client, capsys):
    assert main(["edit-folder", "@a", "@b", "--folder", "1", "0", "--dry-run"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {
        "dry_run": True,
        "method": "edit_folder",
        "effect": "write",
        "arguments": {"entity": ["@a", "@b"], "folder": [1, 0]},
    }


def test_edit_folder_does_not_expose_unpack(use_client):
    client = use_client(RecordingClient())
    with pytest.raises(SystemExit) as excinfo:
        main(["edit-folder", "--unpack", "1", "--yes"])
    assert excinfo.value.code == 2
    assert client.calls == []


def test_edit_folder_prints_the_telethon_updates_without_the_phone(use_client, capsys):
    updates = types.Updates(updates=[], users=[user()], chats=[], date=DATE, seq=0)
    use_client(RecordingClient(returns={"edit_folder": updates}))
    assert main(["edit-folder", "@a", "--folder", "1", "--yes"]) == EXIT_OK
    out = capsys.readouterr().out
    assert json.loads(out)["_"] == "Updates"
    assert PHONE not in out


def test_edit_folder_for_an_unknown_chat_is_a_clear_error(use_client, capsys):
    use_client(RecordingClient(errors={"edit_folder": ValueError("no entity found")}))
    assert main(["edit-folder", "@nobody_here", "--folder", "1", "--yes"]) == 1
    assert "no chat or user found for '@nobody_here'" in capsys.readouterr().err
