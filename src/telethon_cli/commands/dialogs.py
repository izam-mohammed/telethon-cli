"""Commands for the chat list: get-dialogs.

Telethon method: TelegramClient.get_dialogs(limit=...).
"""

from __future__ import annotations

import argparse
import logging

from telethon_cli.client import open_client
from telethon_cli.commands.base import Command, limit_or_all
from telethon_cli.config import Settings
from telethon_cli.output import dialog_dict

log = logging.getLogger(__name__)


def _configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="how many chats to return, most recent first; 0 returns all (default: 20)",
    )


async def _get_dialogs(args: argparse.Namespace, settings: Settings):
    limit = limit_or_all(args.limit)
    async with open_client(settings) as client:
        dialogs = await client.get_dialogs(limit=limit)
    log.info("get-dialogs count=%d limit=%s", len(dialogs), limit)
    return [dialog_dict(dialog) for dialog in dialogs]


COMMANDS = (
    Command(
        name="get-dialogs",
        summary="List your chats: users, groups and channels, with unread counts.",
        configure=_configure,
        run=_get_dialogs,
    ),
)
