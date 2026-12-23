"""The `tg` entry point end to end: arguments, exit codes, stdout and the log file."""

from __future__ import annotations

import json
import os

import pytest
from telethon.errors import FloodWaitError, RPCError

from telethon_cli.cli import EXIT_FLOOD, EXIT_OK, EXIT_TELEGRAM, EXIT_USAGE, build_parser, main
from telethon_cli.commands import COMMANDS
from tests.conftest import FakeClient, make_dialog, make_user


def test_help_lists_every_registered_command(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    for command in COMMANDS:
        assert command.name in out


def test_subcommand_help_works(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["send-message", "--help"])
    assert excinfo.value.code == 0
    assert "--yes" in capsys.readouterr().out


def test_missing_subcommand_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main([])
    assert excinfo.value.code == 2


def test_missing_credentials_exit_with_usage_code(capsys):
    assert main(["get-me"]) == EXIT_USAGE
    assert "TG_API_ID" in capsys.readouterr().err


def test_get_dialogs_prints_json_on_stdout_and_logs_to_stderr(credentials, use_client, capsys):
    use_client(FakeClient(dialogs=[make_dialog()]))
    assert main(["get-dialogs", "--limit", "5"]) == EXIT_OK
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload[0]["name"] == "Test Group"
    assert "get-dialogs count=1" in captured.err
    assert "Test Group" not in captured.err  # names are data, not log lines


def test_get_me_when_not_logged_in_exits_with_usage_code(credentials, use_client, capsys):
    use_client(FakeClient(authorized=False))
    assert main(["get-me"]) == EXIT_USAGE
    assert "tg start" in capsys.readouterr().err


def test_send_message_without_yes_exits_before_any_client_is_made(credentials, forbid_client, capsys):
    assert main(["send-message", "@somebody", "hello"]) == EXIT_USAGE
    assert "--yes" in capsys.readouterr().err


def test_send_message_dry_run_needs_no_client_and_prints_the_plan(credentials, forbid_client, capsys):
    assert main(["send-message", "@somebody", "hello", "--dry-run"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {"dry_run": True, "chat": "@somebody", "text_len": 5}


def test_send_message_with_yes_sends_once(credentials, use_client, capsys):
    from tests.conftest import make_message

    fake = use_client(FakeClient(sent=make_message(id=77, raw_text="hello")))
    assert main(["send-message", "@somebody", "hello", "--yes"]) == EXIT_OK
    assert [c for c in fake.calls if c[0] == "send_message"] == [("send_message", "@somebody", "hello")]
    assert json.loads(capsys.readouterr().out)["id"] == 77


def test_flood_wait_exits_with_its_own_code_and_is_not_retried(credentials, use_client, capsys):
    fake = use_client(FakeClient(error=FloodWaitError(request=None, capture=42)))
    assert main(["get-dialogs"]) == EXIT_FLOOD
    assert "retry after 42 seconds" in capsys.readouterr().err
    assert sum(1 for c in fake.calls if c[0] == "get_dialogs") == 1


def test_other_telegram_errors_exit_with_telegram_code(credentials, use_client, capsys):
    use_client(FakeClient(error=RPCError(None, "CHAT_WRITE_FORBIDDEN")))
    assert main(["get-dialogs"]) == EXIT_TELEGRAM
    assert "RPCError" in capsys.readouterr().err


def test_a_run_writes_a_debug_log_file_that_never_contains_message_text(credentials, use_client, tmp_path):
    from tests.conftest import make_message

    use_client(FakeClient(sent=make_message(id=5, raw_text="a secret sentence")))
    assert main(["send-message", "@somebody", "a secret sentence", "--yes"]) == EXIT_OK
    logs = list((tmp_path / "logs").glob("send-message-*.log"))
    assert len(logs) == 1
    text = logs[0].read_text(encoding="utf-8")
    assert "text_len=17" in text
    assert "a secret sentence" not in text
    assert oct(os.stat(logs[0]).st_mode & 0o777) == "0o600"


def test_unknown_chat_exits_1_with_one_clear_line_and_no_traceback(credentials, use_client, capsys):
    use_client(FakeClient(error=ValueError('No user has "nobody_here" as username')))
    assert main(["get-messages", "@nobody_here"]) == EXIT_TELEGRAM
    err = capsys.readouterr().err
    assert "no chat or user found" in err
    assert "Traceback" not in err


def test_quiet_and_verbose_are_mutually_exclusive(capsys):
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--quiet", "--verbose", "get-me"])


def test_every_command_is_reachable_from_the_parser():
    parser = build_parser()
    subparsers = next(a for a in parser._actions if a.dest == "command")
    assert set(subparsers.choices) == {command.name for command in COMMANDS}
