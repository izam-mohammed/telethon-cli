"""Chat, member and admin commands, checked against the recording fake client.

No test here contacts Telegram. Each test runs main() or a command runner with a fake
client, then checks the Telethon calls, the exit code and what was printed.
"""

from __future__ import annotations

import inspect
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from telethon import TelegramClient
from telethon.client.chats import _ChatAction
from telethon.errors import FloodWaitError, RPCError
from telethon.tl import types as tl
from telethon.tl.custom.participantpermissions import ParticipantPermissions

from telethon_cli.cli import EXIT_FLOOD, EXIT_OK, EXIT_TELEGRAM, EXIT_USAGE, main
from telethon_cli.commands import COMMANDS, group_chats
from telethon_cli.commands.group_chats import ACTION_CHOICES, SPECS
from tests.conftest import RecordingClient

COMMAND = {command.name: command for command in COMMANDS}
SPEC = {spec.cli_name: spec for spec in SPECS}

EXPECTED_EFFECTS = {
    "action": "write",
    "edit-admin": "write",
    "edit-permissions": "write",
    "get-admin-log": "read",
    "iter-admin-log": "read",
    "get-participants": "read",
    "iter-participants": "read",
    "get-permissions": "read",
    "get-profile-photos": "read",
    "iter-profile-photos": "read",
    "get-stats": "read",
    "kick-participant": "destructive",
}
# (CLI name, Telethon method) for the commands that return lists.
LIST_COMMANDS = [
    ("get-participants", "get_participants"),
    ("iter-participants", "iter_participants"),
    ("get-admin-log", "get_admin_log"),
    ("iter-admin-log", "iter_admin_log"),
    ("get-profile-photos", "get_profile_photos"),
    ("iter-profile-photos", "iter_profile_photos"),
]
ADMIN_LOG_FILTERS = [
    "join",
    "leave",
    "invite",
    "restrict",
    "unrestrict",
    "ban",
    "unban",
    "promote",
    "demote",
    "info",
    "settings",
    "pinned",
    "edit",
    "delete",
    "group_call",
]
EDIT_ADMIN_RIGHTS = [
    "change_info",
    "post_messages",
    "edit_messages",
    "delete_messages",
    "ban_users",
    "invite_users",
    "pin_messages",
    "add_admins",
    "manage_call",
    "anonymous",
]
EDIT_PERMISSION_RIGHTS = [
    "view_messages",
    "send_messages",
    "send_media",
    "send_stickers",
    "send_gifs",
    "send_games",
    "send_inline",
    "embed_link_previews",
    "send_polls",
    "change_info",
    "invite_users",
    "pin_messages",
]

WHEN = datetime(2026, 12, 23, 9, 30, tzinfo=UTC)
PHONE = "+10000000000"


# --- fakes ------------------------------------------------------------------------


def member(user_id: int = 111, username: str | None = "example_user") -> tl.User:
    """A real Telethon User, with a phone number that must never be printed."""
    return tl.User(
        id=user_id, first_name="Example", last_name="User", username=username, bot=False, phone=PHONE
    )


def admin_event(event_id: int = 5) -> SimpleNamespace:
    """The fields the CLI reads from an AdminLogEvent, with a real Telethon action class."""
    return SimpleNamespace(
        id=event_id,
        date=WHEN,
        user_id=111,
        action=tl.ChannelAdminLogEventActionChangeTitle(prev_value="Old", new_value="New"),
        old="Old",
        new="New",
    )


class DumpedResult:
    """A Telethon result with to_dict(), such as Updates or statistics."""

    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data

    def to_dict(self) -> dict[str, Any]:
        return self._data


async def _nothing() -> None:
    return None


class _ChatActionStub:
    """What client.action() returns: a context manager, which is also awaitable for 'cancel'."""

    def __init__(self, client: RecordingClient, action: str) -> None:
        self._client = client
        self._action = action

    async def __aenter__(self) -> _ChatActionStub:
        self._client.calls.append(("action_started", {"action": self._action}))
        return self

    async def __aexit__(self, *exc_info: Any) -> bool:
        self._client.calls.append(("action_stopped", {}))
        return False

    def __await__(self):
        self._client.calls.append(("action_cancelled", {"action": self._action}))
        return _nothing().__await__()


class ChatActionClient(RecordingClient):
    """A RecordingClient whose action() gives the two forms Telethon gives."""

    def action(self, entity: Any, action: str, **kwargs: Any) -> _ChatActionStub:
        self.calls.append(("action", {"entity": entity, "action": action, **kwargs}))
        if "action" in self.errors:
            raise self.errors["action"]
        return _ChatActionStub(self, action)


def assert_no_phone(text: str) -> None:
    assert PHONE not in text
    assert "10000000000" not in text
    assert "phone" not in text


def telethon_params(method: str) -> dict[str, inspect.Parameter]:
    """Telethon's own parameters for a client method, without self."""
    signature = inspect.signature(getattr(TelegramClient, method))
    return {name: param for name, param in signature.parameters.items() if name != "self"}


# --- registration and contract with Telethon ----------------------------------------


def test_all_twelve_commands_are_registered_with_their_effect():
    assert set(SPEC) == set(EXPECTED_EFFECTS)
    for name, effect in EXPECTED_EFFECTS.items():
        assert name in COMMAND, name
        assert SPEC[name].effect == effect, name
        assert SPEC[name].method == name.replace("-", "_"), name


def test_argument_names_are_telethon_parameter_names():
    for spec in SPECS:
        params = telethon_params(spec.method)
        names = {arg.name for arg in spec.args}
        if spec.cli_name == "action":
            names.discard("seconds")  # --seconds is the CLI's own: how long the action is shown
        assert names <= set(params), spec.cli_name


def test_required_arguments_are_exactly_the_telethon_required_parameters():
    for spec in SPECS:
        required_telethon = {
            name
            for name, param in telethon_params(spec.method).items()
            if param.default is inspect.Parameter.empty
        }
        required_cli = {arg.name for arg in spec.args if arg.required}
        assert required_cli == required_telethon, spec.cli_name


def test_every_telethon_parameter_is_exposed_or_explained_in_notes():
    for spec in SPECS:
        exposed = {arg.name for arg in spec.args}
        for name in telethon_params(spec.method):
            if name in exposed:
                continue
            assert any(note.startswith(f"{name}:") for note in spec.notes), f"{spec.cli_name}: {name}"


def test_action_choices_are_all_accepted_by_telethon():
    assert set(ACTION_CHOICES) <= set(_ChatAction._str_mapping)


# --- argument parsing: the Telethon call that is made -------------------------------


def test_numeric_chat_ids_become_integers_and_usernames_stay_text(credentials, use_client):
    fake = use_client(RecordingClient({"get_participants": []}))
    assert main(["get-participants", "-1001234567890"]) == EXIT_OK
    assert main(["get-participants", "@some_group"]) == EXIT_OK
    assert fake.method_calls("get_participants") == [
        {"entity": -1001234567890, "limit": 20},
        {"entity": "@some_group", "limit": 20},
    ]


@pytest.mark.parametrize("cli_name, method", LIST_COMMANDS)
def test_list_commands_default_to_twenty_and_zero_means_all(credentials, use_client, cli_name, method):
    fake = use_client(RecordingClient({method: []}))
    assert main([cli_name, "-100"]) == EXIT_OK
    assert main([cli_name, "-100", "--limit", "0"]) == EXIT_OK
    # With 0 the limit is left out, so Telethon's own no-limit default applies.
    assert fake.method_calls(method) == [{"entity": -100, "limit": 20}, {"entity": -100}]


def test_participant_search_maps_to_telethon_search(credentials, use_client):
    fake = use_client(RecordingClient({"get_participants": []}))
    assert main(["get-participants", "-100", "--search", "alice", "--limit", "5"]) == EXIT_OK
    assert fake.method_calls("get_participants") == [{"entity": -100, "limit": 5, "search": "alice"}]


def test_admin_log_options_map_to_telethon_names(credentials, use_client):
    fake = use_client(RecordingClient({"get_admin_log": []}))
    argv = [
        "get-admin-log",
        "-100",
        "--limit",
        "5",
        "--search",
        "heck",
        "--max-id",
        "900",
        "--min-id",
        "10",
        "--admins",
        "111",
        "@two",
        "--delete",
        "--no-promote",
        "--ban",
    ]
    assert main(argv) == EXIT_OK
    assert fake.method_calls("get_admin_log") == [
        {
            "entity": -100,
            "limit": 5,
            "search": "heck",
            "max_id": 900,
            "min_id": 10,
            "admins": [111, "@two"],
            "delete": True,
            "promote": False,
            "ban": True,
        }
    ]


@pytest.mark.parametrize("flag", ADMIN_LOG_FILTERS)
def test_each_admin_log_event_filter_is_a_flag_with_the_telethon_name(credentials, use_client, flag):
    fake = use_client(RecordingClient({"iter_admin_log": []}))
    assert main(["iter-admin-log", "-100", "--" + flag.replace("_", "-")]) == EXIT_OK
    assert fake.method_calls("iter_admin_log") == [{"entity": -100, "limit": 20, flag: True}]


@pytest.mark.parametrize("right", EDIT_ADMIN_RIGHTS)
def test_each_edit_admin_right_maps_to_its_telethon_name(credentials, use_client, right):
    fake = use_client(RecordingClient())
    argv = ["edit-admin", "-100", "111", "--" + right.replace("_", "-"), "--yes"]
    assert main(argv) == EXIT_OK
    assert fake.method_calls("edit_admin") == [{"entity": -100, "user": 111, right: True}]


def test_edit_admin_is_admin_and_title_are_passed_through(credentials, use_client):
    fake = use_client(RecordingClient())
    argv = ["edit-admin", "-100", "111", "--is-admin", "--no-pin-messages", "--title", "Ops lead", "--yes"]
    assert main(argv) == EXIT_OK
    assert fake.method_calls("edit_admin") == [
        {"entity": -100, "user": 111, "is_admin": True, "pin_messages": False, "title": "Ops lead"}
    ]


@pytest.mark.parametrize("right", EDIT_PERMISSION_RIGHTS)
def test_each_edit_permissions_right_maps_to_its_telethon_name(credentials, use_client, right):
    fake = use_client(RecordingClient())
    argv = ["edit-permissions", "-100", "--no-" + right.replace("_", "-"), "--yes"]
    assert main(argv) == EXIT_OK
    assert fake.method_calls("edit_permissions") == [{"entity": -100, right: False}]


def test_edit_permissions_passes_only_the_restrictions_given(credentials, use_client):
    fake = use_client(RecordingClient())
    argv = [
        "edit-permissions",
        "-100",
        "--user",
        "111",
        "--until-date",
        "2026-12-31T10:00:00",
        "--no-send-messages",
        "--no-send-media",
        "--yes",
    ]
    assert main(argv) == EXIT_OK
    assert fake.method_calls("edit_permissions") == [
        {
            "entity": -100,
            "user": 111,
            "until_date": datetime(2026, 12, 31, 10, 0),
            "send_messages": False,
            "send_media": False,
        }
    ]


def test_edit_permissions_with_no_flags_sends_no_rights_so_telethon_defaults_apply(credentials, use_client):
    # Telethon's default for every right is True (no restriction), so a right left out is not sent.
    fake = use_client(RecordingClient())
    assert main(["edit-permissions", "-100", "--yes"]) == EXIT_OK
    assert fake.method_calls("edit_permissions") == [{"entity": -100}]


def test_get_permissions_user_is_optional(credentials, use_client):
    fake = use_client(RecordingClient({"get_permissions": tl.ChatBannedRights(until_date=None)}))
    assert main(["get-permissions", "-100"]) == EXIT_OK
    assert main(["get-permissions", "-100", "--user", "@member"]) == EXIT_OK
    assert fake.method_calls("get_permissions") == [
        {"entity": -100},
        {"entity": -100, "user": "@member"},
    ]


def test_profile_photo_options_map_to_telethon_names(credentials, use_client):
    fake = use_client(RecordingClient({"get_profile_photos": []}))
    assert main(["get-profile-photos", "111", "--limit", "3", "--offset", "1", "--max-id", "900"]) == EXIT_OK
    assert fake.method_calls("get_profile_photos") == [
        {"entity": 111, "limit": 3, "offset": 1, "max_id": 900}
    ]


def test_get_stats_passes_a_single_message_id(credentials, use_client):
    fake = use_client(RecordingClient({"get_stats": DumpedResult({})}))
    assert main(["get-stats", "-100", "--message", "42"]) == EXIT_OK
    assert fake.method_calls("get_stats") == [{"entity": -100, "message": 42}]


def test_kick_participant_takes_the_user_and_me_for_leaving(credentials, use_client):
    fake = use_client(RecordingClient())
    assert main(["kick-participant", "-100", "me", "--yes"]) == EXIT_OK
    assert fake.method_calls("kick_participant") == [{"entity": -100, "user": "me"}]


def test_action_sends_the_chosen_action_with_telethon_delay(credentials, use_client):
    fake = use_client(ChatActionClient())
    assert main(["action", "-100", "typing", "--seconds", "0.01", "--yes"]) == EXIT_OK
    assert fake.method_calls("action") == [
        {"entity": -100, "action": "typing", "delay": group_chats.ACTION_DELAY}
    ]
    assert [name for name, _ in fake.calls if name.startswith("action_")] == [
        "action_started",
        "action_stopped",
    ]


def test_action_cancel_awaits_telethon_cancel_and_shows_nothing(credentials, use_client, capsys):
    fake = use_client(ChatActionClient())
    assert main(["action", "@some_group", "cancel", "--yes"]) == EXIT_OK
    assert fake.method_calls("action") == [{"entity": "@some_group", "action": "cancel"}]
    names = [name for name, _ in fake.calls]
    assert "action_cancelled" in names and "action_started" not in names
    assert json.loads(capsys.readouterr().out) == {"action": "cancel", "seconds": None}


def test_action_only_offers_the_names_in_choices(credentials, use_client):
    use_client(ChatActionClient())
    with pytest.raises(SystemExit) as excinfo:
        main(["action", "-100", "shout", "--yes"])
    assert excinfo.value.code == EXIT_USAGE


# --- guard: write and destructive commands need --yes -------------------------------

GUARDED_ARGV = [
    ["action", "-100", "typing"],
    ["edit-admin", "-100", "111", "--is-admin"],
    ["edit-permissions", "-100", "--no-send-messages"],
    ["kick-participant", "-100", "111"],
]


@pytest.mark.parametrize("argv", GUARDED_ARGV, ids=lambda argv: argv[0])
def test_write_and_destructive_commands_refuse_to_run_without_yes(credentials, use_client, capsys, argv):
    fake = use_client(ChatActionClient())
    assert main(argv) == EXIT_USAGE
    assert fake.calls == []
    assert "--yes" in capsys.readouterr().err


# --- dry run: the plan is printed and no client is made ------------------------------

DRY_RUNS = [
    (
        ["action", "-100", "typing", "--dry-run"],
        {
            "method": "action",
            "effect": "write",
            "arguments": {"entity": -100, "action": "typing", "seconds": 4.0},
        },
    ),
    (
        ["edit-admin", "-100", "111", "--is-admin", "--dry-run"],
        {
            "method": "edit_admin",
            "effect": "write",
            "arguments": {"entity": -100, "user": 111, "is_admin": True},
        },
    ),
    (
        ["edit-permissions", "-100", "--no-send-polls", "--dry-run"],
        {"method": "edit_permissions", "effect": "write", "arguments": {"entity": -100, "send_polls": False}},
    ),
    (
        ["kick-participant", "-100", "me", "--dry-run"],
        {"method": "kick_participant", "effect": "destructive", "arguments": {"entity": -100, "user": "me"}},
    ),
]


@pytest.mark.parametrize("argv, plan", DRY_RUNS)
def test_dry_run_prints_the_plan_and_never_creates_a_client(credentials, forbid_client, capsys, argv, plan):
    assert main(argv) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {"dry_run": True, **plan}


# --- output: documented shapes, and no phone number ---------------------------------


def test_participants_print_user_fields_and_never_the_phone(credentials, use_client, capsys):
    use_client(RecordingClient({"get_participants": [member(), member(222, None)]}))
    assert main(["get-participants", "-100"]) == EXIT_OK
    out = capsys.readouterr().out
    assert json.loads(out)[0] == {
        "id": 111,
        "username": "example_user",
        "first_name": "Example",
        "last_name": "User",
        "is_bot": False,
    }
    assert_no_phone(out)


def test_admin_log_events_print_their_documented_fields(credentials, use_client, capsys):
    use_client(RecordingClient({"get_admin_log": [admin_event()]}))
    assert main(["get-admin-log", "-100"]) == EXIT_OK
    [event] = json.loads(capsys.readouterr().out)
    assert event == {
        "id": 5,
        "date": "2026-12-23T09:30:00+00:00",
        "user_id": 111,
        "action": "ChannelAdminLogEventActionChangeTitle",
        "old": "Old",
        "new": "New",
    }


def test_iter_and_get_admin_log_print_the_same_events(credentials, use_client, capsys):
    events = [admin_event(1), admin_event(2)]
    use_client(RecordingClient({"get_admin_log": events, "iter_admin_log": events}))
    assert main(["get-admin-log", "-100"]) == EXIT_OK
    as_list = capsys.readouterr().out
    assert main(["iter-admin-log", "-100"]) == EXIT_OK
    assert capsys.readouterr().out == as_list


def test_get_permissions_for_an_admin_prints_role_and_rights(credentials, use_client, capsys):
    participant = tl.ChannelParticipantAdmin(
        user_id=111, promoted_by=1, date=WHEN, admin_rights=tl.ChatAdminRights(pin_messages=True)
    )
    use_client(RecordingClient({"get_permissions": ParticipantPermissions(participant, False)}))
    assert main(["get-permissions", "-100", "--user", "111"]) == EXIT_OK
    out = json.loads(capsys.readouterr().out)
    assert set(out) == {
        "is_creator",
        "is_admin",
        "is_banned",
        "has_left",
        "has_default_permissions",
        "rights",
    }
    assert out["is_admin"] is True and out["is_creator"] is False
    assert set(out["rights"]) == set(group_chats.RIGHT_NAMES)
    assert out["rights"]["pin_messages"] is True
    assert out["rights"]["ban_users"] is False  # unset in Telegram's answer, so reported as False


def test_get_permissions_for_a_plain_member_has_default_permissions(credentials, use_client, capsys):
    participant = tl.ChannelParticipant(user_id=111, date=WHEN)
    use_client(RecordingClient({"get_permissions": ParticipantPermissions(participant, False)}))
    assert main(["get-permissions", "-100", "--user", "111"]) == EXIT_OK
    out = json.loads(capsys.readouterr().out)
    assert out["has_default_permissions"] is True and out["is_admin"] is False


def test_get_permissions_without_a_user_prints_the_chat_default_rights(credentials, use_client, capsys):
    use_client(RecordingClient({"get_permissions": tl.ChatBannedRights(until_date=None, send_messages=True)}))
    assert main(["get-permissions", "-100"]) == EXIT_OK
    out = json.loads(capsys.readouterr().out)
    assert out["send_messages"] is True and out["until_date"] is None


def test_get_stats_prints_telethon_fields_without_the_phone(credentials, use_client, capsys):
    stats = DumpedResult({"followers": {"current": 1234}, "top_admins": [{"user_id": 111, "phone": PHONE}]})
    use_client(RecordingClient({"get_stats": stats}))
    assert main(["get-stats", "-100"]) == EXIT_OK
    out = capsys.readouterr().out
    assert json.loads(out)["followers"] == {"current": 1234}
    assert_no_phone(out)


def test_edit_admin_result_is_printed_without_the_phone(credentials, use_client, capsys):
    updates = DumpedResult({"updates": [], "users": [{"id": 111, "phone": PHONE}]})
    use_client(RecordingClient({"edit_admin": updates}))
    assert main(["edit-admin", "-100", "111", "--pin-messages", "--yes"]) == EXIT_OK
    assert_no_phone(capsys.readouterr().out)


def test_kick_participant_with_no_service_message_prints_ok(credentials, use_client, capsys):
    use_client(RecordingClient({"kick_participant": None}))
    assert main(["kick-participant", "-100", "111", "--yes"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {"ok": True}


def test_action_prints_the_action_and_seconds(credentials, use_client, capsys):
    use_client(ChatActionClient())
    assert main(["action", "-100", "photo", "--seconds", "0.01", "--yes"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {"action": "photo", "seconds": 0.01}


def test_action_has_a_default_of_four_seconds(credentials, forbid_client, capsys):
    assert main(["action", "-100", "typing", "--dry-run"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["arguments"]["seconds"] == 4.0


# --- custom runners: their own behaviour -------------------------------------------


def test_action_refuses_zero_seconds_before_connecting(credentials, use_client, capsys):
    fake = use_client(ChatActionClient())
    assert main(["action", "-100", "typing", "--seconds", "0", "--yes"]) == EXIT_USAGE
    assert fake.calls == []
    assert "more than 0" in capsys.readouterr().err


def test_action_unknown_chat_is_a_clear_chat_not_found(credentials, use_client, capsys):
    use_client(ChatActionClient(errors={"action": ValueError('No user has "nobody" as username')}))
    assert main(["action", "@nobody", "typing", "--yes"]) == EXIT_TELEGRAM
    err = capsys.readouterr().err
    assert "no chat or user found" in err
    assert "Traceback" not in err


@pytest.mark.parametrize(
    "cli_name, method", [("get-admin-log", "get_admin_log"), ("iter-admin-log", "iter_admin_log")]
)
def test_admin_log_unknown_chat_is_a_clear_chat_not_found(credentials, use_client, capsys, cli_name, method):
    use_client(RecordingClient(errors={method: ValueError('No user has "nobody" as username')}))
    assert main([cli_name, "@nobody"]) == EXIT_TELEGRAM
    err = capsys.readouterr().err
    assert "no chat or user found" in err
    assert "Traceback" not in err


def test_get_permissions_on_a_user_says_it_needs_a_chat(credentials, use_client, capsys):
    # Telethon returns nothing for a user, which would otherwise print {"ok": true}.
    use_client(RecordingClient({"get_permissions": None}))
    assert main(["get-permissions", "111"]) == EXIT_USAGE
    assert "chat or channel" in capsys.readouterr().err


def test_get_stats_on_a_non_channel_is_a_usage_error(credentials, use_client, capsys):
    use_client(RecordingClient(errors={"get_stats": TypeError("You must pass a channel entity")}))
    assert main(["get-stats", "111"]) == EXIT_USAGE
    err = capsys.readouterr().err
    assert "broadcast channel or megagroup" in err
    assert "Traceback" not in err


def test_get_stats_refusal_from_telegram_says_what_to_check(credentials, use_client, capsys):
    use_client(RecordingClient(errors={"get_stats": RPCError(None, "CHAT_ADMIN_REQUIRED")}))
    assert main(["get-stats", "-100"]) == EXIT_TELEGRAM
    err = capsys.readouterr().err
    assert "Telegram refused the statistics request" in err
    assert "at least 500" in err
    assert "Traceback" not in err


def test_get_stats_flood_wait_keeps_its_exit_code_and_is_not_retried(credentials, use_client):
    fake = use_client(RecordingClient(errors={"get_stats": FloodWaitError(request=None, capture=42)}))
    assert main(["get-stats", "-100"]) == EXIT_FLOOD
    assert len(fake.method_calls("get_stats")) == 1


def test_get_stats_unknown_chat_is_a_clear_chat_not_found(credentials, use_client, capsys):
    use_client(RecordingClient(errors={"get_stats": ValueError('No user has "nobody" as username')}))
    assert main(["get-stats", "@nobody"]) == EXIT_TELEGRAM
    assert "no chat or user found" in capsys.readouterr().err


def test_kick_participant_unknown_chat_is_a_clear_chat_not_found(credentials, use_client, capsys):
    use_client(RecordingClient(errors={"kick_participant": ValueError('No user has "nobody" as username')}))
    assert main(["kick-participant", "@nobody", "111", "--yes"]) == EXIT_TELEGRAM
    assert "no chat or user found" in capsys.readouterr().err


# --- logs: counts and IDs only -------------------------------------------------------


def test_run_log_records_the_count_but_not_the_names_returned(credentials, use_client, tmp_path):
    use_client(RecordingClient({"get_participants": [member()]}))
    assert main(["get-participants", "-100"]) == EXIT_OK
    [log_file] = (tmp_path / "logs").glob("get-participants-*.log")
    text = log_file.read_text(encoding="utf-8")
    assert "count=1" in text
    assert "example_user" not in text
    assert "Example" not in text
    assert PHONE not in text
