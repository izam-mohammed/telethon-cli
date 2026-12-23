"""Update commands against a fake client: the listener's registration and JSON lines, Ctrl-C, and
set-receive-updates. No test contacts Telegram. The listener's handler is driven with fake events
(SimpleNamespace objects with a message attribute), and run_until_disconnected returns at once."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from telethon import events

from telethon_cli.cli import EXIT_INTERRUPTED, EXIT_OK, EXIT_TELEGRAM, EXIT_USAGE, main
from telethon_cli.commands import COMMANDS
from telethon_cli.commands import group_events
from tests.conftest import RecordingClient, make_message

COMMAND = {command.name: command for command in COMMANDS}
SPEC = {spec.method: spec for spec in group_events.SPECS}


class ListenerClient(RecordingClient):
    """A RecordingClient with the listener's update methods.

    add_event_handler and remove_event_handler are synchronous in Telethon, so they are plain
    methods here. run_until_disconnected returns at once: it hands each event in `incoming` to the
    registered callbacks, as the update loop would, then returns. With `interrupt` set it raises
    KeyboardInterrupt instead, as Ctrl-C does.
    """

    def __init__(self, *, incoming=(), interrupt: bool = False, **kwargs) -> None:
        super().__init__(**kwargs)
        self.incoming = list(incoming)
        self.interrupt = interrupt
        self.handlers: list[tuple] = []

    def add_event_handler(self, callback, event=None) -> None:
        self.calls.append(("add_event_handler", {"callback": callback, "event": event}))
        self.handlers.append((callback, event))

    def remove_event_handler(self, callback, event=None) -> int:
        self.calls.append(("remove_event_handler", {"callback": callback, "event": event}))
        before = len(self.handlers)
        self.handlers = [(cb, ev) for cb, ev in self.handlers if cb is not callback]
        return before - len(self.handlers)

    async def run_until_disconnected(self) -> None:
        self.calls.append(("run_until_disconnected", {}))
        if self.interrupt:
            raise KeyboardInterrupt
        for event in self.incoming:
            for callback, _ in list(self.handlers):
                await callback(event)


def log_text(tmp_path, command: str) -> str:
    """Every debug log file written by one command in this test."""
    return "".join(path.read_text(encoding="utf-8") for path in (tmp_path / "logs").glob(f"{command}-*.log"))


# --- registration ---------------------------------------------------------

@pytest.mark.parametrize("name", ["run-until-disconnected", "set-receive-updates"])
def test_update_command_is_registered(name):
    assert name in COMMAND


def test_update_specs_have_the_planned_effects():
    assert (SPEC["run_until_disconnected"].effect, SPEC["run_until_disconnected"].login) == ("read", True)
    assert (SPEC["set_receive_updates"].effect, SPEC["set_receive_updates"].login) == ("write", True)


# --- run-until-disconnected: registration and the loop -------------------

def test_listener_registers_one_new_message_handler_and_removes_it_on_exit(credentials, use_client, capsys):
    fake = use_client(ListenerClient())
    assert main(["run-until-disconnected"]) == EXIT_OK

    added = fake.method_calls("add_event_handler")
    assert len(added) == 1
    assert isinstance(added[0]["event"], events.NewMessage)
    assert added[0]["event"].chats is None
    removed = fake.method_calls("remove_event_handler")
    assert [call["callback"] for call in removed] == [added[0]["callback"]]
    assert fake.handlers == []
    assert capsys.readouterr().out == ""  # nothing printed when no message arrived


def test_read_listener_runs_without_yes(credentials, use_client):
    fake = use_client(ListenerClient())
    assert main(["run-until-disconnected"]) == EXIT_OK  # no --yes: the effect is read
    assert fake.method_calls("run_until_disconnected") == [{}]


def test_catch_up_runs_after_the_handler_is_registered_and_before_listening(credentials, use_client):
    fake = use_client(ListenerClient())
    assert main(["run-until-disconnected", "--catch-up"]) == EXIT_OK
    order = [
        name
        for name, _ in fake.calls
        if name in ("add_event_handler", "catch_up", "run_until_disconnected")
    ]
    assert order == ["add_event_handler", "catch_up", "run_until_disconnected"]


def test_without_catch_up_the_missed_updates_are_not_fetched(credentials, use_client):
    fake = use_client(ListenerClient())
    assert main(["run-until-disconnected"]) == EXIT_OK
    assert fake.method_calls("catch_up") == []


def test_chat_option_checks_each_chat_and_restricts_the_listener(credentials, use_client):
    fake = use_client(ListenerClient())
    assert main(["run-until-disconnected", "--chat", "@somebody", "-100123"]) == EXIT_OK
    assert fake.method_calls("get_input_entity") == [{"peer": "@somebody"}, {"peer": -100123}]
    builder = fake.method_calls("add_event_handler")[0]["event"]
    assert builder.chats == ["@somebody", -100123]


def test_unknown_chat_fails_before_the_listener_starts(credentials, use_client, capsys):
    fake = use_client(
        ListenerClient(errors={"get_input_entity": ValueError('No user has "nobody_here" as username')})
    )
    assert main(["run-until-disconnected", "--chat", "@nobody_here"]) == EXIT_TELEGRAM
    captured = capsys.readouterr()
    assert "no chat or user found" in captured.err
    assert "Traceback" not in captured.err
    assert fake.method_calls("add_event_handler") == []
    assert fake.method_calls("run_until_disconnected") == []


def test_refuses_without_a_login_and_starts_nothing(credentials, use_client, capsys):
    fake = use_client(ListenerClient(authorized=False))
    assert main(["run-until-disconnected"]) == EXIT_USAGE
    assert fake.method_calls("add_event_handler") == []
    assert fake.method_calls("run_until_disconnected") == []
    assert "tg start" in capsys.readouterr().err


def test_ctrl_c_exits_130_and_the_handler_is_still_removed(credentials, use_client, capsys):
    fake = use_client(ListenerClient(interrupt=True))
    assert main(["run-until-disconnected"]) == EXIT_INTERRUPTED
    assert fake.handlers == []
    assert "interrupted" in capsys.readouterr().err


# --- run-until-disconnected: output ---------------------------------------

def test_each_new_message_is_one_json_line_in_the_message_dict_shape(credentials, use_client, capsys):
    message = make_message(id=7, chat_id=222, sender_id=111, out=False, raw_text="hi there")
    use_client(ListenerClient(incoming=[SimpleNamespace(message=message)]))
    assert main(["run-until-disconnected"]) == EXIT_OK

    out = capsys.readouterr().out
    lines = out.splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == {
        "id": 7,
        "chat_id": 222,
        "sender_id": 111,
        "date": "2026-12-23T09:30:00+00:00",
        "outgoing": False,
        "text": "hi there",
    }
    assert "+10000000000" not in out


def test_several_messages_come_out_in_order_one_line_each(credentials, use_client, capsys):
    incoming = [
        SimpleNamespace(message=make_message(id=1, raw_text="first", out=False)),
        SimpleNamespace(message=make_message(id=2, raw_text="second", out=True)),
    ]
    use_client(ListenerClient(incoming=incoming))
    assert main(["run-until-disconnected"]) == EXIT_OK

    lines = capsys.readouterr().out.splitlines()
    assert [json.loads(line)["id"] for line in lines] == [1, 2]
    assert [json.loads(line)["outgoing"] for line in lines] == [False, True]


def test_message_text_is_printed_but_never_logged(credentials, use_client, capsys, tmp_path):
    message = make_message(id=8, chat_id=222, raw_text="a private sentence")
    use_client(ListenerClient(incoming=[SimpleNamespace(message=message)]))
    assert main(["run-until-disconnected"]) == EXIT_OK

    captured = capsys.readouterr()
    assert "a private sentence" in captured.out
    assert "a private sentence" not in captured.err
    log = log_text(tmp_path, "run-until-disconnected")
    assert "a private sentence" not in log
    assert "new message id=8 chat_id=222" in log  # IDs only


def test_read_listener_takes_no_dry_run_and_no_yes(credentials, use_client):
    use_client(ListenerClient())
    for extra in ("--dry-run", "--yes"):
        with pytest.raises(SystemExit) as excinfo:
            main(["run-until-disconnected", extra])
        assert excinfo.value.code == EXIT_USAGE


# --- set-receive-updates --------------------------------------------------

def test_set_receive_updates_without_yes_is_refused_before_connecting(credentials, use_client, capsys):
    fake = use_client(RecordingClient())
    assert main(["set-receive-updates", "--no-receive-updates"]) == EXIT_USAGE
    assert "--yes" in capsys.readouterr().err
    assert fake.calls == []


def test_set_receive_updates_dry_run_prints_the_plan_and_creates_no_client(credentials, forbid_client, capsys):
    assert main(["set-receive-updates", "--no-receive-updates", "--dry-run"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {
        "dry_run": True,
        "method": "set_receive_updates",
        "effect": "write",
        "arguments": {"receive_updates": False},
    }


@pytest.mark.parametrize(("flag", "value"), [("--receive-updates", True), ("--no-receive-updates", False)])
def test_set_receive_updates_passes_the_flag_as_a_bool(credentials, use_client, capsys, flag, value):
    fake = use_client(RecordingClient())
    assert main(["set-receive-updates", flag, "--yes"]) == EXIT_OK
    assert fake.method_calls("set_receive_updates") == [{"receive_updates": value}]
    assert json.loads(capsys.readouterr().out) == {"ok": True, "receive_updates": value}


def test_set_receive_updates_needs_one_of_the_two_flags(credentials, use_client, capsys):
    fake = use_client(RecordingClient())
    assert main(["set-receive-updates", "--yes"]) == EXIT_USAGE
    assert "--receive-updates or --no-receive-updates" in capsys.readouterr().err
    assert fake.calls == []


def test_set_receive_updates_refuses_without_a_login(credentials, use_client):
    fake = use_client(RecordingClient(authorized=False))
    assert main(["set-receive-updates", "--receive-updates", "--yes"]) == EXIT_USAGE
    assert fake.method_calls("set_receive_updates") == []


def test_set_receive_updates_help_says_the_setting_is_not_saved(credentials, capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["set-receive-updates", "--help"])
    assert excinfo.value.code == EXIT_OK
    assert "in memory only" in " ".join(capsys.readouterr().out.split())
