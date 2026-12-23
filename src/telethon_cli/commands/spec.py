"""Declarative commands: one Spec per Telethon method, turned into a Command.

How a spec becomes a command:
  1. argparse gets a positional for each required Arg and a --option for each other Arg.
     The option is the Telethon parameter name with dashes: `pin_message` -> `--notify`.
     Write and destructive commands also get --yes and --dry-run.
  2. Guard: a write or destructive command needs --yes. --dry-run prints the call it
     would make and stops before any connection is made.
  3. open_client() connects. Unless login=False it also requires a logged-in session.
  4. The Telethon method is called with keyword arguments. Options that were not given
     are left out, so Telethon's own defaults apply. Awaitables are awaited, and async
     iterators are collected into a list.
  5. to_plain() turns the result into JSON, which is printed. A `run` function replaces
     steps 3 to 5 when a command makes more than one call or streams its output.

Kinds of Arg and how they are parsed:
  str, int, float      plain values
  bool                 --name / --no-name, left unset unless given
  entity               a chat or user: numeric ID, @username, name, phone or 'me'
  entities             one or more of the above (use many=True)
  datetime             an ISO 8601 date or date-time
  path                 a file path, with ~ expanded
  json                 a JSON value, for example a list of ids written as [1, 2]
  int_list             one or more integers (use many=True)

Example:

    Spec(
        method="pin_message",
        summary="Pin a message in a chat.",
        effect="write",
        args=(
            Arg("entity", kind="entity", required=True, help="chat ID, @username or 'me'"),
            Arg("message", kind="int", required=True, help="ID of the message to pin"),
            Arg("notify", kind="bool", help="notify the members"),
        ),
    )
"""

from __future__ import annotations

import argparse
import inspect
import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from telethon_cli.client import open_client, to_entity
from telethon_cli.commands.base import Command
from telethon_cli.config import Settings
from telethon_cli.errors import CliError, GuardError, UsageError, chat_not_found
from telethon_cli.output import NO_OUTPUT, to_plain

log = logging.getLogger(__name__)

# The wording Telethon uses when it cannot turn a chat, user or username into an entity.
_ENTITY_ERROR = re.compile(r"entity|username|no user has|could not find|cannot find", re.IGNORECASE)

Effect = Literal["read", "local", "login", "write", "destructive"]
EFFECTS: frozenset[str] = frozenset({"read", "local", "login", "write", "destructive"})
GUARDED: frozenset[str] = frozenset({"write", "destructive"})
KINDS: frozenset[str] = frozenset(
    {"str", "int", "float", "bool", "entity", "entities", "datetime", "path", "json", "int_list"}
)
# Names that argparse or the CLI already uses. An Arg may not take one of these.
RESERVED_NAMES: frozenset[str] = frozenset(
    {"command", "handler", "env_file", "verbose", "quiet", "yes", "dry_run", "version"}
)

Runner = Callable[[argparse.Namespace, Settings], Awaitable[Any]]


@dataclass(frozen=True)
class Arg:
    """One CLI argument, mapped to one parameter of the Telethon method."""

    name: str
    kind: str = "str"
    help: str = ""
    required: bool = False
    default: Any = None
    choices: tuple[str, ...] | None = None
    many: bool = False
    zero_is_all: bool = False  # the CLI value 0 means "no limit": Telethon gets None

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"Arg {self.name!r}: unknown kind {self.kind!r}")
        if self.name in RESERVED_NAMES:
            raise ValueError(f"Arg {self.name!r} clashes with a reserved CLI name")


@dataclass(frozen=True)
class Spec:
    """One Telethon method as a CLI command."""

    method: str
    summary: str
    effect: Effect
    args: tuple[Arg, ...] = ()
    login: bool = True
    name: str | None = None
    run: Runner | None = None
    # Checks the arguments before anything else, including --dry-run. Raise a CliError to refuse.
    check: Callable[[argparse.Namespace], None] | None = None
    notes: tuple[str, ...] = field(default=())

    def __post_init__(self) -> None:
        if self.effect not in EFFECTS:
            raise ValueError(f"{self.method}: unknown effect {self.effect!r}")

    @property
    def cli_name(self) -> str:
        return self.name or self.method.replace("_", "-")


def _int(raw: str) -> int:
    try:
        return int(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a whole number: {raw!r}") from exc


def _float(raw: str) -> float:
    try:
        return float(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a number: {raw!r}") from exc


def _datetime(raw: str) -> datetime:
    try:
        return datetime.fromisoformat(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not an ISO date or date-time: {raw!r}") from exc


def _json(raw: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise argparse.ArgumentTypeError(f"not valid JSON: {raw!r}") from exc


_CONVERTERS: dict[str, Callable[[str], Any]] = {
    "str": str,
    "int": _int,
    "float": _float,
    "entity": to_entity,
    "entities": to_entity,
    "datetime": _datetime,
    "path": lambda raw: Path(raw).expanduser(),
    "json": _json,
    "int_list": _int,
}


def _flag(arg: Arg) -> str:
    return "--" + arg.name.replace("_", "-")


def _configure(spec: Spec) -> Callable[[argparse.ArgumentParser], None]:
    def configure(parser: argparse.ArgumentParser) -> None:
        for arg in spec.args:
            converter = _CONVERTERS.get(arg.kind)  # bool has no converter: it uses a switch
            nargs = "+" if arg.many else None
            if arg.required:
                parser.add_argument(arg.name, type=converter, nargs=nargs, choices=arg.choices, help=arg.help)
            elif arg.kind == "bool":
                parser.add_argument(
                    _flag(arg),
                    dest=arg.name,
                    action=argparse.BooleanOptionalAction,
                    default=None,
                    help=arg.help,
                )
            else:
                parser.add_argument(
                    _flag(arg),
                    dest=arg.name,
                    type=converter,
                    nargs=nargs,
                    default=arg.default,
                    choices=arg.choices,
                    help=arg.help,
                )
        if spec.effect in GUARDED:
            parser.add_argument("--yes", action="store_true", help="required: this changes the account")
            parser.add_argument(
                "--dry-run",
                action="store_true",
                help="print the call that would be made, and stop before connecting",
            )

    return configure


def collect_kwargs(spec: Spec, args: argparse.Namespace) -> dict[str, Any]:
    """The keyword arguments for the Telethon call. Unset options are left out."""
    kwargs: dict[str, Any] = {}
    for arg in spec.args:
        value = getattr(args, arg.name, None)
        if arg.zero_is_all and isinstance(value, int) and value < 0:
            raise UsageError(f"--{arg.name.replace('_', '-')} must be 0 (all) or a positive number")
        if arg.zero_is_all and value == 0:
            value = None
        if value is not None:
            kwargs[arg.name] = value
    return kwargs


def check_guard(spec: Spec, args: argparse.Namespace) -> None:
    """Refuse a write or destructive command that was not confirmed with --yes."""
    if spec.effect in GUARDED and not getattr(args, "yes", False) and not getattr(args, "dry_run", False):
        raise GuardError(
            f"{spec.cli_name} changes the account ({spec.effect}). "
            "Re-run with --yes to do it, or --dry-run to preview."
        )


async def call_method(client: Any, method: str, kwargs: dict[str, Any]) -> Any:
    """Call a client method. Awaitables are awaited; async iterators are collected."""
    result = getattr(client, method)(**kwargs)
    if inspect.isawaitable(result):
        result = await result
    if hasattr(result, "__aiter__"):
        result = [item async for item in result]
    return result


async def execute(spec: Spec, kwargs: dict[str, Any], settings: Settings) -> Any:
    """Connect, call the Telethon method, and return the JSON-ready result."""
    async with open_client(settings, login=spec.login) as client:
        try:
            result = await call_method(client, spec.method, kwargs)
        except ValueError as exc:
            named: list[Any] = []
            for a in spec.args:
                if a.kind in ("entity", "entities") and a.name in kwargs:
                    value = kwargs[a.name]
                    named.extend(value if isinstance(value, list) else [value])
            # Telethon raises ValueError both for an unknown chat and for other refusals.
            # Only the first kind is reported as a chat problem; the rest keep Telethon's words.
            if named and _ENTITY_ERROR.search(str(exc)):
                raise chat_not_found(named[0] if len(named) == 1 else named) from exc
            raise CliError(f"Telegram refused the request: {exc}") from exc
    count = f" count={len(result)}" if isinstance(result, list) else ""
    log.info("%s done method=%s%s", spec.cli_name, spec.method, count)
    return {"ok": True} if result is None else to_plain(result)


def build_command(spec: Spec) -> Command:
    """Turn a Spec into the Command the CLI registers."""

    async def run(args: argparse.Namespace, settings: Settings) -> Any:
        check_guard(spec, args)
        if spec.check is not None:
            spec.check(args)
        kwargs = collect_kwargs(spec, args)
        if getattr(args, "dry_run", False):
            log.info("%s dry run method=%s", spec.cli_name, spec.method)
            return {
                "dry_run": True,
                "method": spec.method,
                "effect": spec.effect,
                "arguments": to_plain(kwargs),
            }
        if spec.run is not None:
            return await spec.run(args, settings)
        return await execute(spec, kwargs, settings)

    return Command(name=spec.cli_name, summary=spec.summary, configure=_configure(spec), run=run)


__all__ = [
    "Arg",
    "NO_OUTPUT",
    "Spec",
    "build_command",
    "call_method",
    "check_guard",
    "collect_kwargs",
    "execute",
]
