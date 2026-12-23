"""Create and open Telethon clients for the commands.

Only `start` may log in interactively. Every other command fails with a clear
message when the session is not logged in, so a run started by Claude or a
script cannot hang waiting for input().
"""

from __future__ import annotations

import logging
import re
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from telethon import TelegramClient

from telethon_cli.config import Settings, mask
from telethon_cli.errors import NotLoggedIn

log = logging.getLogger(__name__)

NOT_LOGGED_IN = "not logged in. Run `tg start` in a terminal first, then retry."


def make_client(settings: Settings) -> TelegramClient:
    """Build a TelegramClient for the configured session file. Connects nothing."""
    settings.session.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    log.debug("client session=%s api_hash=%s", settings.session, mask(settings.api_hash))
    return TelegramClient(str(settings.session), settings.api_id, settings.api_hash)


def to_entity(value: str) -> int | str:
    """Numeric IDs become integers. Anything else (@name, name, +phone, 'me') passes through as text."""
    text = value.strip()
    return int(text) if re.fullmatch(r"-?\d+", text) else text


@asynccontextmanager
async def open_client(
    settings: Settings, *, interactive: bool = False, login: bool = True
) -> AsyncIterator[TelegramClient]:
    """Connect, optionally check the session is logged in, yield the client, then disconnect.

    login=False only connects, for commands that run before a login exists (QR login).
    interactive=True (only `start` uses it) completes a missing login by asking for the
    phone, code and 2FA password. That needs a terminal.
    """
    client = make_client(settings)
    await client.connect()
    try:
        if login and not await client.is_user_authorized():
            if not interactive:
                raise NotLoggedIn(NOT_LOGGED_IN)
            if not sys.stdin.isatty():
                raise NotLoggedIn(
                    "not logged in, and there is no terminal to ask for the login code. "
                    "Run `tg start` in your own terminal."
                )
            log.info("no session yet, starting interactive login")
            await client.start()
        yield client
    finally:
        await client.disconnect()
