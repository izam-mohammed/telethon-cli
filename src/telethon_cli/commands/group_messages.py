"""Message commands: iter-messages, edit-message, delete-messages, forward-messages,
pin-message, unpin-message, send-read-acknowledge.

Telethon methods: iter_messages, edit_message, delete_messages, forward_messages,
pin_message, unpin_message, send_read_acknowledge.

Two runners check their input before Telethon sees it. Telethon reads a message ID of
0 or less in pin_message and unpin_message as "every message", so those are refused
here. iter-messages refuses negative limits, as the hand-written commands do.
"""

from __future__ import annotations

import argparse
from typing import Any

from telethon_cli.commands.base import limit_or_all
from telethon_cli.commands.spec import Arg, Spec, collect_kwargs, execute
from telethon_cli.config import Settings
from telethon_cli.errors import UsageError

CHAT_HELP = "chat ID (e.g. -1001234567890), @username, or 'me' for Saved Messages"


async def _run_iter_messages(args: argparse.Namespace, settings: Settings) -> Any:
    kwargs = collect_kwargs(ITER_MESSAGES, args)
    kwargs["limit"] = limit_or_all(args.limit)  # refuses negatives; 0 becomes None (all)
    return await execute(ITER_MESSAGES, kwargs, settings)


async def _run_forward_messages(args: argparse.Namespace, settings: Settings) -> Any:
    # Not a positional: "forward-messages @dest 7 8" would read 7 as the source chat.
    if args.from_peer is None:
        raise UsageError(
            "forward-messages needs --from-peer: the chat the messages come from. "
            "Telethon cannot find the messages without it."
        )
    return await execute(FORWARD_MESSAGES, collect_kwargs(FORWARD_MESSAGES, args), settings)


async def _run_pin_message(args: argparse.Namespace, settings: Settings) -> Any:
    if args.message < 1:
        raise UsageError(
            "pin-message: the message ID must be 1 or more. Telethon reads 0 or less as "
            "'unpin every message', so the call is refused."
        )
    return await execute(PIN_MESSAGE, collect_kwargs(PIN_MESSAGE, args), settings)


async def _run_unpin_message(args: argparse.Namespace, settings: Settings) -> Any:
    if args.message is not None and args.message < 1:
        raise UsageError(
            "unpin-message: --message must be 1 or more. Leave it out to unpin every "
            "pinned message in the chat."
        )
    return await execute(UNPIN_MESSAGE, collect_kwargs(UNPIN_MESSAGE, args), settings)


ITER_MESSAGES = Spec(
    method="iter_messages",
    summary="Read messages from one chat, newest first. Changes nothing.",
    effect="read",
    args=(
        Arg("entity", kind="entity", required=True, help=CHAT_HELP),
        Arg(
            "limit",
            kind="int",
            default=20,
            zero_is_all=True,
            help="how many messages to read; 0 means all, which can be slow (default: 20)",
        ),
        Arg("offset_date", kind="datetime", help="only messages older than this ISO 8601 date or date-time"),
        Arg("offset_id", kind="int", help="only messages older than this message ID"),
        Arg("max_id", kind="int", help="skip messages with an ID above this one"),
        Arg("min_id", kind="int", help="skip messages with an ID below this one"),
        Arg("add_offset", kind="int", help="extra number of messages to skip, added to the other offsets"),
        Arg("search", kind="str", help="only messages that contain this text"),
        Arg("from_user", kind="entity", help="only messages sent by this user"),
        Arg("wait_time", kind="float", help="seconds to wait between history requests, to avoid flood waits"),
        Arg(
            "ids",
            kind="int_list",
            many=True,
            help="read only these message IDs; an ID that does not exist comes back as null",
        ),
        Arg("reverse", kind="bool", help="oldest first instead of newest first"),
        Arg("reply_to", kind="int", help="only replies to this message ID"),
        Arg("scheduled", kind="bool", help="read scheduled messages instead of sent ones"),
    ),
    run=_run_iter_messages,
    notes=(
        "filter: takes a Telethon filter class, not exposed",
        "entity None (a search across all chats): not exposed, the CLI always names a chat",
    ),
)

EDIT_MESSAGE = Spec(
    method="edit_message",
    summary="Change the text of one of your messages. Needs --yes.",
    effect="write",
    args=(
        Arg("entity", kind="entity", required=True, help=CHAT_HELP),
        Arg("message", kind="int", required=True, help="ID of your message to edit"),
        Arg(
            "text",
            kind="str",
            required=True,
            help="the new text, parsed as Markdown by default, as Telethon does",
        ),
        Arg(
            "link_preview",
            kind="bool",
            help="show a preview of a link in the text (default: on, as Telethon does)",
        ),
        Arg("schedule", kind="datetime", help="make the edit at this ISO 8601 date-time instead of now"),
    ),
    notes=(
        "parse_mode: typed as object by Telethon, not exposed; the text is parsed as Markdown",
        "attributes, formatting_entities, buttons: Telethon objects, not exposed",
        "file, thumb, force_document, supports_streaming: change media, not exposed (use send-file)",
    ),
)

DELETE_MESSAGES = Spec(
    method="delete_messages",
    summary="Delete messages. Removes them for everyone by default. Needs --yes.",
    effect="destructive",
    args=(
        Arg("entity", kind="entity", required=True, help=CHAT_HELP),
        Arg("message_ids", kind="int_list", required=True, many=True, help="one or more message IDs"),
        Arg(
            "revoke",
            kind="bool",
            help=(
                "delete for everyone (default: on, as Telethon does). --no-revoke removes the "
                "messages only for you, in private chats"
            ),
        ),
    ),
    notes=("channels and supergroups: the messages are always deleted for everyone, whatever revoke says",),
)

FORWARD_MESSAGES = Spec(
    method="forward_messages",
    summary="Forward messages from one chat into another. Needs --yes.",
    effect="write",
    args=(
        Arg("entity", kind="entity", required=True, help="chat to forward the messages into"),
        Arg(
            "messages",
            kind="int_list",
            required=True,
            many=True,
            help="IDs of the messages in the source chat",
        ),
        Arg(
            "from_peer",
            kind="entity",
            help="chat the messages come from (required): Telethon needs it when messages are given as IDs",
        ),
        Arg("background", kind="bool", help="forward in the background"),
        Arg("with_my_score", kind="bool", help="keep your game score on forwarded games"),
        Arg("silent", kind="bool", help="send without a notification sound"),
        Arg("noforwards", kind="bool", help="stop the copies from being forwarded again"),
        Arg("allow_paid_floodskip", kind="bool", help="let a bot pay to skip broadcast limits"),
        Arg("top_msg_id", kind="int", help="send into this topic of a forum"),
        Arg("schedule", kind="datetime", help="send at this ISO 8601 date-time instead of now"),
        Arg("message_effect_id", kind="int", help="message effect ID, for private chats only"),
        Arg("drop_author", kind="bool", help="forward without the 'forwarded from' header"),
        Arg(
            "drop_media_captions",
            kind="bool",
            help="strip media captions; needs --drop-author as well",
        ),
        Arg("allow_paid_stars", kind="int", help="Stars to pay for messages to users who charge for them"),
        Arg("send_as", kind="entity", help="send as this channel or group you can post for"),
    ),
    notes=(
        "reply_to, quick_reply_shortcut, suggested_post: Telethon objects, not exposed",
        "as_album: Telethon says it has no effect, not exposed",
        "schedule_repeat_period: Telethon does not say what unit it uses, not exposed",
        "video_timestamp: Telethon has no docstring for it, not exposed",
    ),
    run=_run_forward_messages,
)

PIN_MESSAGE = Spec(
    method="pin_message",
    summary="Pin a message in a chat. Needs --yes.",
    effect="write",
    args=(
        Arg("entity", kind="entity", required=True, help=CHAT_HELP),
        Arg("message", kind="int", required=True, help="ID of the message to pin (1 or more)"),
        Arg("notify", kind="bool", help="notify the members (default: off, as Telethon does)"),
        Arg(
            "pm_oneside",
            kind="bool",
            help="in a private chat, pin only on your side (default: pin for both sides)",
        ),
    ),
    run=_run_pin_message,
)

UNPIN_MESSAGE = Spec(
    method="unpin_message",
    summary="Unpin one message, or every pinned message if no ID is given. Needs --yes.",
    effect="write",
    args=(
        Arg("entity", kind="entity", required=True, help=CHAT_HELP),
        Arg(
            "message",
            kind="int",
            help="ID of the message to unpin (1 or more). Leave it out to unpin every pinned message",
        ),
        Arg("notify", kind="bool", help="notify the members of the change (default: off, as Telethon does)"),
    ),
    run=_run_unpin_message,
)

SEND_READ_ACKNOWLEDGE = Spec(
    method="send_read_acknowledge",
    summary="Mark a chat as read, up to a message or all of it. Needs --yes.",
    effect="write",
    args=(
        Arg("entity", kind="entity", required=True, help=CHAT_HELP),
        Arg(
            "max_id",
            kind="int",
            help="mark read up to and including this message ID; leave it out to mark the whole chat",
        ),
        Arg("clear_mentions", kind="bool", help="also clear the mention badge"),
        Arg("clear_reactions", kind="bool", help="also clear the reaction badge"),
    ),
    notes=("message: Telethon reads .id from each Message object, so plain IDs fail there; use max_id",),
)

SPECS: tuple[Spec, ...] = (
    ITER_MESSAGES,
    EDIT_MESSAGE,
    DELETE_MESSAGES,
    FORWARD_MESSAGES,
    PIN_MESSAGE,
    UNPIN_MESSAGE,
    SEND_READ_ACKNOWLEDGE,
)
