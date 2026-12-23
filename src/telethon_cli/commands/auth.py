"""Commands that connect and log in: start and get-me.

Telethon methods: TelegramClient.start() and TelegramClient.get_me().
"""

from __future__ import annotations

import logging

from telethon_cli.client import open_client
from telethon_cli.commands.base import Command, no_arguments
from telethon_cli.config import Settings
from telethon_cli.errors import NotLoggedIn
from telethon_cli.output import user_dict

log = logging.getLogger(__name__)


async def _start(_args, settings: Settings):
    # Telethon's start(): connects, then asks for the phone, login code and 2FA
    # password if the session is new. An existing session just reconnects.
    async with open_client(settings, interactive=True) as client:
        me = await client.get_me()
    log.info("start ok user_id=%s", me.id)
    return user_dict(me)


async def _get_me(_args, settings: Settings):
    # Telethon's get_me() returns None when the session is not logged in.
    async with open_client(settings) as client:
        me = await client.get_me()
    if me is None:
        raise NotLoggedIn("session has no logged-in account. Run `tg start` in a terminal.")
    log.info("get-me user_id=%s", me.id)
    return user_dict(me)


COMMANDS = (
    Command(
        name="start",
        summary="Log in, or reconnect an existing session. Asks for the phone, code and 2FA password in the terminal.",
        configure=no_arguments,
        run=_start,
    ),
    Command(
        name="get-me",
        summary="Show the logged-in account (id, username, names).",
        configure=no_arguments,
        run=_get_me,
    ),
)
