"""Update commands: run-until-disconnected (the listener) and set-receive-updates.

Telethon methods: TelegramClient.run_until_disconnected(), catch_up(), add_event_handler(),
remove_event_handler(), get_input_entity() and set_receive_updates(). The listener handles
telethon.events.NewMessage.
"""

from __future__ import annotations

import argparse
import logging
from typing import Any

from telethon import events

from telethon_cli.client import open_client
from telethon_cli.commands.spec import Arg, Spec
from telethon_cli.config import Settings
from telethon_cli.errors import UsageError, chat_not_found
from telethon_cli.output import NO_OUTPUT, message_dict, write_line

log = logging.getLogger(__name__)


async def _listen(args: argparse.Namespace, settings: Settings) -> Any:
    async with open_client(settings, login=True, interactive=False) as client:
        chats = args.chat
        # Check the chats now, so an unknown one fails here rather than never matching.
        for chat in chats or []:
            try:
                await client.get_input_entity(peer=chat)
            except ValueError as exc:
                raise chat_not_found(chat) from exc

        async def on_new_message(event: Any) -> None:
            # One compact JSON line per message. The text is printed, never logged.
            message = event.message
            log.debug("new message id=%s chat_id=%s", message.id, message.chat_id)
            write_line(message_dict(message))

        builder = events.NewMessage(chats=chats)
        client.add_event_handler(callback=on_new_message, event=builder)
        try:
            if args.catch_up:
                # Telethon replays the updates missed while offline through the handler,
                # so their messages are printed too. Must run after the handler is registered.
                log.info("catch-up: fetching the updates missed while offline")
                await client.catch_up()
            log.info("listening for new messages, press Ctrl-C to stop")
            # Blocks until Ctrl-C (KeyboardInterrupt, mapped to exit 130 in cli.py) or a disconnect.
            await client.run_until_disconnected()
        finally:
            client.remove_event_handler(callback=on_new_message, event=builder)
            log.info("listener stopped")
    return NO_OUTPUT


async def _set_receive_updates(args: argparse.Namespace, settings: Settings) -> Any:
    if args.receive_updates is None:
        raise UsageError("say --receive-updates or --no-receive-updates")
    async with open_client(settings, login=True, interactive=False) as client:
        await client.set_receive_updates(receive_updates=args.receive_updates)
    log.info("set-receive-updates done receive_updates=%s", args.receive_updates)
    return {"ok": True, "receive_updates": args.receive_updates}


SPECS: tuple[Spec, ...] = (
    Spec(
        method="run_until_disconnected",
        summary=(
            "Listen for new messages and print each one as a JSON line on stdout, until Ctrl-C. "
            "Logs go to stderr."
        ),
        effect="read",
        login=True,
        args=(
            Arg(
                "catch_up",
                kind="bool",
                help="first fetch the updates missed while offline; their messages are printed too",
            ),
            Arg(
                "chat",
                kind="entities",
                many=True,
                help="print only messages from these chats (IDs, @usernames or names)",
            ),
        ),
        run=_listen,
        notes=(
            "Each line has the fields of message_dict: id, chat_id, sender_id, date, outgoing, text.",
            "Your own outgoing messages are printed too; check the outgoing field.",
            "Message text is printed to stdout and never logged.",
        ),
    ),
    Spec(
        method="set_receive_updates",
        summary=(
            "Turn update delivery on or off (--receive-updates or --no-receive-updates). Telethon keeps "
            "this setting in memory only, so it ends when the command exits."
        ),
        effect="write",
        login=True,
        args=(
            Arg(
                "receive_updates",
                kind="bool",
                help="receive updates (--receive-updates) or stop them (--no-receive-updates)",
            ),
        ),
        run=_set_receive_updates,
        notes=(
            "Telethon's TelegramClient docs for receive_updates: with updates off, event handlers, "
            "conversations and QR login do not work.",
            "Telethon does not save the setting in the session file, so a new run starts with updates on.",
        ),
    ),
)
