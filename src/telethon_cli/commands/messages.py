"""Commands for messages: get-messages and send-message.

Telethon methods: TelegramClient.get_messages(entity, limit=...) and
TelegramClient.send_message(entity, message).
"""

from __future__ import annotations

import argparse
import logging

from telethon_cli.client import open_client, to_entity
from telethon_cli.commands.base import Command, limit_or_all
from telethon_cli.config import Settings
from telethon_cli.errors import ChatNotFound, GuardError
from telethon_cli.output import message_dict

log = logging.getLogger(__name__)

CHAT_HELP = "chat ID (e.g. -1001234567890), @username, or 'me' for Saved Messages"


def _chat_not_found(chat: str) -> ChatNotFound:
    # Telethon raises ValueError when it cannot resolve a name or ID to an entity.
    return ChatNotFound(
        f"no chat or user found for {chat!r}. Use a numeric ID, an existing @username, or 'me'."
    )


def _configure_get_messages(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("chat", help=CHAT_HELP)
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="how many messages, newest first; 0 returns all, which can be slow (default: 20)",
    )


async def _get_messages(args: argparse.Namespace, settings: Settings):
    limit = limit_or_all(args.limit)
    async with open_client(settings) as client:
        try:
            messages = await client.get_messages(to_entity(args.chat), limit=limit)
        except ValueError as exc:
            raise _chat_not_found(args.chat) from exc
    log.info("get-messages count=%d limit=%s", len(messages), limit)
    return [message_dict(message) for message in messages]


def _configure_send_message(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("chat", help=CHAT_HELP)
    parser.add_argument("text", help="message text, sent as plain text")
    parser.add_argument(
        "--yes",
        action="store_true",
        help="required to send: confirms the message goes out as your account",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print what would be sent and exit, without connecting to Telegram",
    )


async def _send_message(args: argparse.Namespace, settings: Settings):
    if args.dry_run:
        return {"dry_run": True, "chat": args.chat, "text_len": len(args.text)}
    if not args.yes:
        raise GuardError(
            "send-message sends as your account and cannot be undone. Re-run with --yes to send."
        )
    async with open_client(settings) as client:
        try:
            # parse_mode=None sends the characters as they are. Telethon's default parses Markdown.
            sent = await client.send_message(to_entity(args.chat), args.text, parse_mode=None)
        except ValueError as exc:
            raise _chat_not_found(args.chat) from exc
    log.info("send-message sent id=%s chat_id=%s text_len=%d", sent.id, sent.chat_id, len(args.text))
    return message_dict(sent)


COMMANDS = (
    Command(
        name="get-messages",
        summary="Read recent messages from one chat, newest first.",
        configure=_configure_get_messages,
        run=_get_messages,
    ),
    Command(
        name="send-message",
        summary="Send a text message as your account. Needs --yes.",
        configure=_configure_send_message,
        run=_send_message,
    ),
)
