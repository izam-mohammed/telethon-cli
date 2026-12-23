"""Details the other tests do not reach: converters, output shapes, logging levels,
the client factory, the module entry point, and the CLI's interrupt and crash paths."""

from __future__ import annotations

import argparse
import asyncio
import logging
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from telethon.tl import types as tl

from telethon_cli import client as client_module
from telethon_cli.cli import EXIT_INTERRUPTED, main
from telethon_cli.commands.spec import Arg, Spec, build_command, call_method, execute
from telethon_cli.config import Settings
from telethon_cli.errors import ChatNotFound, CliError
from telethon_cli.logs import configure_console, describe_args
from telethon_cli.output import entity_dict, to_plain
from tests.conftest import RecordingClient


def parser_for(spec: Spec) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tg")
    build_command(spec).configure(parser)
    return parser


def settings_for(tmp_path: Path) -> Settings:
    return Settings(api_id=1, api_hash="abcdefghij", session=tmp_path / "acct", log_dir=tmp_path / "logs")


# --- argument kinds ----------------------------------------------------------


def test_every_kind_parses_its_value():
    spec = Spec(
        method="get_me",
        summary="x",
        effect="read",
        args=(
            Arg("count", kind="int"),
            Arg("ratio", kind="float"),
            Arg("when", kind="datetime"),
            Arg("target", kind="path"),
            Arg("payload", kind="json"),
            Arg("chats", kind="entities", many=True),
            Arg("ids", kind="int_list", many=True),
        ),
    )
    args = parser_for(spec).parse_args(
        [
            "--count",
            "3",
            "--ratio",
            "0.5",
            "--when",
            "2026-12-23T10:00:00+00:00",
            "--target",
            "~/notes.txt",
            "--payload",
            "[1, 2]",
            "--chats",
            "@a",
            "-100123",
            "--ids",
            "7",
            "8",
        ]
    )
    assert args.count == 3
    assert args.ratio == 0.5
    assert args.when == datetime(2026, 12, 23, 10, 0, tzinfo=UTC)
    assert args.target == Path("~/notes.txt").expanduser()
    assert args.payload == [1, 2]
    assert args.chats == ["@a", -100123]
    assert args.ids == [7, 8]


@pytest.mark.parametrize(
    "kind, bad",
    [("int", "x"), ("float", "x"), ("datetime", "yesterday"), ("json", "{oops")],
)
def test_a_bad_value_is_a_usage_error_from_argparse(kind, bad):
    spec = Spec(method="get_me", summary="x", effect="read", args=(Arg("value", kind=kind),))
    with pytest.raises(SystemExit) as excinfo:
        parser_for(spec).parse_args(["--value", bad])
    assert excinfo.value.code == 2


def test_choices_are_enforced():
    spec = Spec(method="get_me", summary="x", effect="read", args=(Arg("mode", choices=("a", "b")),))
    assert parser_for(spec).parse_args(["--mode", "a"]).mode == "a"
    with pytest.raises(SystemExit):
        parser_for(spec).parse_args(["--mode", "z"])


def test_a_required_many_argument_takes_one_or_more_values():
    spec = Spec(
        method="get_entity",
        summary="x",
        effect="read",
        args=(Arg("entity", kind="entities", required=True, many=True),),
    )
    assert parser_for(spec).parse_args(["@a", "@b"]).entity == ["@a", "@b"]


def test_the_cli_name_can_be_set_explicitly():
    assert Spec(method="get_me", summary="x", effect="read", name="whoami").cli_name == "whoami"


@pytest.mark.parametrize(
    "factory",
    [
        lambda: Spec(method="get_me", summary="x", effect="maybe"),
        lambda: Arg("value", kind="unknown-kind"),
        lambda: Arg("yes"),
        lambda: Arg("dry_run"),
    ],
)
def test_invalid_specs_and_reserved_names_are_refused_when_defined(factory):
    with pytest.raises(ValueError):
        factory()


# --- running a spec ----------------------------------------------------------


def test_a_custom_runner_replaces_the_generic_call(tmp_path):
    async def runner(args, settings):
        return {"custom": args.name}

    spec = Spec(method="get_me", summary="x", effect="read", args=(Arg("name"),), run=runner)
    command = build_command(spec)
    parser = argparse.ArgumentParser(prog="tg")
    command.configure(parser)
    args = parser.parse_args(["--name", "x"])
    assert asyncio.run(command.run(args, settings_for(tmp_path))) == {"custom": "x"}


def test_a_list_result_is_counted_and_a_none_result_is_ok(tmp_path, use_client):
    fake = use_client(RecordingClient(returns={"get_me": [1, 2, 3], "is_bot": None}))
    spec_list = Spec(method="get_me", summary="x", effect="read")
    spec_none = Spec(method="is_bot", summary="x", effect="read")
    assert asyncio.run(execute(spec_list, {}, settings_for(tmp_path))) == [1, 2, 3]
    assert asyncio.run(execute(spec_none, {}, settings_for(tmp_path))) == {"ok": True}
    assert fake.method_calls("get_me") == [{}]


def test_an_async_iterator_result_is_collected_into_a_list(tmp_path):
    class Iterating:
        def iter_thing(self):
            async def gen():
                yield "a"
                yield "b"

            return gen()

    assert asyncio.run(call_method(Iterating(), "iter_thing", {})) == ["a", "b"]


def test_a_chat_not_found_on_send_message_is_reported_clearly(tmp_path, use_client):
    use_client(RecordingClient(errors={"send_message": ValueError('No user has "ghost" as username')}))
    with pytest.raises(ChatNotFound, match="ghost"):
        asyncio.run(
            execute(
                Spec(
                    method="send_message",
                    summary="x",
                    effect="write",
                    args=(Arg("entity", kind="entity", required=True), Arg("message", required=True)),
                ),
                {"entity": "@ghost", "message": "hi"},
                settings_for(tmp_path),
            )
        )


# --- output shapes -----------------------------------------------------------


def test_chats_and_channels_are_described_with_their_kind():
    chat = tl.Chat(
        id=5, title="Family", photo=tl.ChatPhotoEmpty(), participants_count=2, date=None, version=1
    )
    channel = tl.Channel(
        id=6, title="News", photo=tl.ChatPhotoEmpty(), date=None, creator=False, access_hash=1, broadcast=True
    )
    group = tl.Channel(
        id=7, title="Team", photo=tl.ChatPhotoEmpty(), date=None, creator=False, access_hash=1, megagroup=True
    )
    assert entity_dict(chat)["kind"] == "group"
    assert entity_dict(channel)["kind"] == "channel"
    assert entity_dict(group)["kind"] == "supergroup"
    assert entity_dict(chat)["title"] == "Family"


def test_plain_values_paths_bytes_sets_and_nesting_are_converted():
    assert to_plain(None) is None
    assert to_plain(b"abc") == "<3 bytes>"
    assert to_plain(Path("/tmp/x")) == "/tmp/x"
    assert to_plain({3, 1}) in ([3, 1], [1, 3])
    assert to_plain(datetime(2026, 12, 23, tzinfo=UTC)).startswith("2026-12-23")


def test_secret_keys_are_dropped_at_every_depth():
    value = {"ok": 1, "nested": {"phone": "+1555", "keep": True}, "items": [{"access_hash": 9, "id": 2}]}
    assert to_plain(value) == {"ok": 1, "nested": {"keep": True}, "items": [{"id": 2}]}


def test_objects_with_to_dict_are_converted_and_redacted():
    affected = tl.messages.AffectedMessages(pts=4, pts_count=2)
    result = to_plain(affected)
    assert result["pts"] == 4 and result["pts_count"] == 2


def test_very_deep_structures_are_cut_off_not_recursed_forever():
    deep: list = []
    node = deep
    for _ in range(20):
        child: list = []
        node.append(child)
        node = child
    assert "nested too deeply" in str(to_plain(deep))


def test_an_unknown_object_is_printed_as_text():
    class Thing:
        def __str__(self):
            return "a thing"

    assert to_plain(Thing()) == "a thing"


# --- logging -----------------------------------------------------------------


@pytest.mark.parametrize(
    "verbose, quiet, expected",
    [(True, False, logging.DEBUG), (False, True, logging.WARNING), (False, False, logging.INFO)],
)
def test_console_level_follows_the_verbose_and_quiet_flags(verbose, quiet, expected):
    configure_console(verbose=verbose, quiet=quiet)
    console = logging.getLogger("telethon_cli").handlers[0]
    assert console.level == expected


def test_describe_args_shows_list_counts_and_hides_secret_text():
    line = describe_args(argparse.Namespace(chats=["@a", "@b"], code="12345", target=Path("/x/y")))
    assert "chats_count=2" in line
    assert "12345" not in line and "<redacted>" in line
    assert "/x/y" not in line and "target=<path>" in line


# --- client factory ----------------------------------------------------------


def test_make_client_builds_a_client_for_the_session_without_connecting(tmp_path):
    settings = settings_for(tmp_path)
    built = client_module.make_client(settings)
    try:
        assert str(settings.session) in str(built.session.filename)
        assert not built.is_connected()
        assert settings.session.parent.is_dir()
    finally:
        built.session.close()


# --- entry point and CLI paths -----------------------------------------------


def test_python_dash_m_runs_the_cli():
    result = subprocess.run(
        [sys.executable, "-m", "telethon_cli", "--version"], capture_output=True, text=True
    )
    assert result.returncode == 0
    assert result.stdout.startswith("tg ")


def test_ctrl_c_during_a_command_exits_with_130(credentials, use_client, capsys):
    use_client(RecordingClient(errors={"get_dialogs": KeyboardInterrupt()}))
    assert main(["get-dialogs"]) == EXIT_INTERRUPTED
    assert "interrupted" in capsys.readouterr().err


def test_an_unexpected_crash_exits_1_and_says_so(credentials, use_client, capsys):
    use_client(RecordingClient(errors={"get_dialogs": RuntimeError("boom")}))
    assert main(["get-dialogs"]) == 1
    assert "unexpected error" in capsys.readouterr().err


def test_a_cli_error_keeps_its_exit_code(credentials, use_client):
    use_client(RecordingClient(authorized=False))
    assert main(["get-dialogs"]) == 2
    assert issubclass(ChatNotFound, CliError)
