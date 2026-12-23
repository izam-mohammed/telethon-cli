"""The shape every command module fills in."""

from __future__ import annotations

import argparse
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from telethon_cli.config import Settings
from telethon_cli.errors import UsageError

Configure = Callable[[argparse.ArgumentParser], None]
Handler = Callable[[argparse.Namespace, Settings], Awaitable[Any]]


@dataclass(frozen=True)
class Command:
    """One `tg <name>` subcommand.

    name:      the CLI name, which is the Telethon method name in kebab-case.
    summary:   one line shown in `tg --help`.
    configure: adds this command's arguments to its parser.
    run:       async handler; returns the JSON payload to print.
    """

    name: str
    summary: str
    configure: Configure
    run: Handler


def no_arguments(parser: argparse.ArgumentParser) -> None:
    """For commands that take no arguments."""


def limit_or_all(value: int) -> int | None:
    """Turn --limit into Telethon's form: 0 means no limit (None), negative values are refused."""
    if value < 0:
        raise UsageError("--limit must be 0 (all) or a positive number")
    return value or None
