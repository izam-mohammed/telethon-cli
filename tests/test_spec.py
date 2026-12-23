"""The spec engine: argument kinds, the guard, value checks and error mapping."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

import pytest

from telethon_cli.commands.spec import Arg, Spec, build_command, check_guard, collect_kwargs, execute
from telethon_cli.config import Settings
from telethon_cli.errors import ChatNotFound, CliError, GuardError, UsageError
from telethon_cli.logs import describe_args
from tests.conftest import RecordingClient


def settings_for(tmp_path: Path) -> Settings:
    return Settings(api_id=1, api_hash="abcdefghij", session=tmp_path / "acct", log_dir=tmp_path / "logs")


def parse(spec: Spec, argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="tg")
    command = build_command(spec)
    command.configure(parser)
    return parser.parse_args(argv)


def test_a_bool_argument_builds_a_parser_and_is_left_unset_unless_given():
    spec = Spec(method="get_me", summary="x", effect="read", args=(Arg("flag", kind="bool"),))
    assert parse(spec, ["--flag"]).flag is True
    assert parse(spec, ["--no-flag"]).flag is False
    assert parse(spec, []).flag is None


def test_an_entity_option_is_converted_to_an_integer_when_numeric():
    spec = Spec(
        method="get_messages", summary="x", effect="read", args=(Arg("entity", kind="entity", required=True),)
    )
    assert parse(spec, ["-100123"]).entity == -100123
    assert parse(spec, ["@someone"]).entity == "@someone"


def test_a_negative_limit_is_refused_before_any_call():
    spec = Spec(
        method="iter_dialogs",
        summary="x",
        effect="read",
        args=(Arg("limit", kind="int", default=20, zero_is_all=True),),
    )
    with pytest.raises(UsageError, match="0 .all. or a positive number"):
        collect_kwargs(spec, argparse.Namespace(limit=-1))


def test_zero_for_a_zero_is_all_argument_becomes_no_limit():
    spec = Spec(
        method="iter_dialogs",
        summary="x",
        effect="read",
        args=(Arg("limit", kind="int", default=20, zero_is_all=True),),
    )
    assert collect_kwargs(spec, argparse.Namespace(limit=0)) == {}
    assert collect_kwargs(spec, argparse.Namespace(limit=7)) == {"limit": 7}


def test_a_write_without_yes_is_refused():
    with pytest.raises(GuardError):
        check_guard(
            Spec(method="pin_message", summary="x", effect="write"),
            argparse.Namespace(yes=False, dry_run=False),
        )


def test_a_check_hook_runs_before_a_dry_run_so_a_bad_plan_is_never_shown(tmp_path):
    def refuse(args: argparse.Namespace) -> None:
        raise UsageError("refused by the check")

    spec = Spec(method="get_me", summary="x", effect="read", check=refuse)
    command = build_command(spec)
    with pytest.raises(UsageError, match="refused by the check"):
        asyncio.run(command.run(argparse.Namespace(dry_run=True), settings_for(tmp_path)))


def test_an_unknown_chat_becomes_a_chat_not_found_error(tmp_path, use_client):
    use_client(RecordingClient(errors={"get_entity": ValueError('No user has "nobody" as username')}))
    spec = Spec(
        method="get_entity", summary="x", effect="read", args=(Arg("entity", kind="entity", required=True),)
    )
    with pytest.raises(ChatNotFound, match="nobody"):
        asyncio.run(execute(spec, {"entity": "@nobody"}, settings_for(tmp_path)))


def test_another_value_error_keeps_telethons_words_and_is_not_called_a_chat_problem(tmp_path, use_client):
    use_client(RecordingClient(errors={"edit_admin": ValueError("the chat type does not support admins")}))
    spec = Spec(
        method="edit_admin", summary="x", effect="write", args=(Arg("entity", kind="entity", required=True),)
    )
    with pytest.raises(CliError, match="does not support admins") as excinfo:
        asyncio.run(execute(spec, {"entity": "@group"}, settings_for(tmp_path)))
    assert not isinstance(excinfo.value, ChatNotFound)


def test_run_logs_show_lengths_for_strings_and_never_the_strings_themselves():
    args = argparse.Namespace(
        command="iter-messages", chat="@somebody", search="private topic", limit=5, text="secret"
    )
    described = describe_args(args)
    assert "chat_len=9" in described
    assert "search_len=13" in described
    assert "limit=5" in described
    assert "somebody" not in described and "private topic" not in described and "secret" not in described


def test_secret_keys_are_redacted_completely():
    described = describe_args(argparse.Namespace(password="hunter2", phone="+15551234567"))
    assert "hunter2" not in described and "+15551234567" not in described
    assert described.count("<redacted>") == 2
