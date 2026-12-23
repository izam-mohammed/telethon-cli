"""File and media commands: send-file, download-media, download-profile-photo.

Telethon methods: send_file, download_media, download_profile_photo.

download-file is deliberately not registered. Its input is a raw InputFileLocation
(an ID, access hash and file reference), and the CLI never prints those fields, so no
command could build one. download-media covers the same need from a message ID.

Downloads write files to this machine. They change nothing on the account, so they are
read commands and need no --yes. Each one reports the path Telethon wrote.
"""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path
from typing import Any

from telethon_cli.client import open_client
from telethon_cli.commands.spec import Arg, Spec, call_method, collect_kwargs, execute
from telethon_cli.config import Settings
from telethon_cli.errors import CliError, UsageError, chat_not_found

log = logging.getLogger(__name__)

CHAT_HELP = "chat ID (e.g. -1001234567890), @username, or 'me' for Saved Messages"
DESTINATION_HELP = (
    "where to save it: a file path, or a folder to save into (default: the current folder). "
    "An existing file at that path is overwritten"
)


def _check_source(path: Path) -> None:
    """Telethon reads a missing path as an unknown file and reports it as a chat error.

    Checking here gives the real problem. The check runs before any connection is made.
    """
    if not path.is_file():
        raise UsageError(
            "no file at that path. Check the spelling, and that the path names a file, not a folder."
        )
    if not os.access(path, os.R_OK):
        raise UsageError("the file cannot be read. Check its permissions.")


def _check_destination(path: Path | None) -> None:
    """A download needs an existing folder, or a file path inside one."""
    if path is None or path.is_dir():
        return
    if not path.parent.is_dir():
        raise UsageError(
            "the folder for --file does not exist. Create it, or choose a path inside a folder that exists."
        )


async def _run_send_file(args: argparse.Namespace, settings: Settings) -> Any:
    _check_source(args.file)
    return await execute(SEND_FILE, collect_kwargs(SEND_FILE, args), settings)


async def _run_download_profile_photo(args: argparse.Namespace, settings: Settings) -> Any:
    _check_destination(args.file)
    kwargs = collect_kwargs(DOWNLOAD_PROFILE_PHOTO, args)
    async with open_client(settings, login=True, interactive=False) as client:
        try:
            path = await call_method(client, DOWNLOAD_PROFILE_PHOTO.method, kwargs)
        except ValueError as exc:
            raise chat_not_found(args.entity) from exc
    if path is None:
        raise CliError("no profile photo to download for this chat or user.")
    log.info("download-profile-photo done")
    return {"path": str(path)}


async def _run_download_media(args: argparse.Namespace, settings: Settings) -> Any:
    _check_destination(args.file)
    kwargs = collect_kwargs(DOWNLOAD_MEDIA, args)
    media_kwargs = {key: kwargs[key] for key in ("file", "thumb") if key in kwargs}
    async with open_client(settings, login=True, interactive=False) as client:
        # download_media takes a Message object, so the message is fetched first.
        try:
            message = await call_method(
                client, "get_messages", {"entity": args.entity, "ids": args.message}
            )
        except ValueError as exc:
            raise chat_not_found(args.entity) from exc
        if message is None:
            raise CliError(f"message {args.message} was not found in that chat.")
        path = await call_method(client, DOWNLOAD_MEDIA.method, {"message": message, **media_kwargs})
    if path is None:
        raise CliError(
            f"message {args.message} has no media to download, or no thumbnail at that index."
        )
    log.info("download-media done message_id=%s", args.message)
    return {"path": str(path)}


SEND_FILE = Spec(
    method="send_file",
    summary="Send a local file to a chat as your account. Needs --yes.",
    effect="write",
    args=(
        Arg("entity", kind="entity", required=True, help=CHAT_HELP),
        Arg("file", kind="path", required=True, help="path to a local file to send"),
        Arg("caption", kind="str", help="text shown with the file, parsed as Markdown by default"),
        Arg("force_document", kind="bool", help="send as a document, not as a photo or video"),
        Arg("mime_type", kind="str", help="MIME type to report, for example image/png"),
        Arg("clear_draft", kind="bool", help="clear the draft in the chat when sending"),
        Arg("reply_to", kind="int", help="ID of the message to reply to"),
        Arg("comment_to", kind="int", help="ID of a channel post to comment on, in its linked group"),
        Arg("voice_note", kind="bool", help="send an audio file as a voice note"),
        Arg("video_note", kind="bool", help="send a video as a round video note"),
        Arg("supports_streaming", kind="bool", help="mark a video as streamable (Telegram accepts MP4)"),
        Arg("nosound_video", kind="bool", help="mark a video as having no sound"),
        Arg("silent", kind="bool", help="send without a notification sound"),
        Arg("background", kind="bool", help="send in the background"),
        Arg("schedule", kind="datetime", help="send at this ISO 8601 date-time instead of now"),
        Arg("ttl", kind="int", help="self-destruct timer in seconds, for private chats"),
        Arg("send_as", kind="entity", help="send as this channel or group you can post for"),
        Arg("message_effect_id", kind="int", help="message effect ID, for private chats only"),
    ),
    run=_run_send_file,
    notes=(
        "file: local paths only. A URL or a bot file ID cannot be given, because the path type reads it as a path",
        "progress_callback, buttons, attributes, thumb, formatting_entities, parse_mode: objects or callbacks, not exposed",
        "allow_cache: Telethon has not implemented it yet (a TODO in its source), not exposed",
        "file_size: only needed for streams, and the CLI sends files by path, not exposed",
    ),
)

DOWNLOAD_MEDIA = Spec(
    method="download_media",
    summary="Download the media attached to a message, to this machine. Changes nothing on the account.",
    effect="read",
    args=(
        Arg("entity", kind="entity", required=True, help=CHAT_HELP),
        Arg("message", kind="int", required=True, help="ID of the message that carries the media"),
        Arg("file", kind="path", help=DESTINATION_HELP),
        Arg(
            "thumb",
            kind="int",
            help="download this thumbnail size instead of the media: 0 is the smallest, the largest index is the biggest",
        ),
    ),
    run=_run_download_media,
    notes=(
        "entity is used to fetch the message (Telethon's get_messages); Telethon's download_media itself takes the message",
        "progress_callback: not exposed",
        "file as bytes or a stream: not exposed, the CLI writes to disk",
    ),
)

DOWNLOAD_PROFILE_PHOTO = Spec(
    method="download_profile_photo",
    summary="Download the profile photo of a user, group or channel, to this machine. Changes nothing on the account.",
    effect="read",
    args=(
        Arg("entity", kind="entity", required=True, help="user, group or channel: ID, @username, or 'me'"),
        Arg("file", kind="path", help=DESTINATION_HELP),
        Arg(
            "download_big",
            kind="bool",
            help="download the largest size (default: on, as Telethon does)",
        ),
    ),
    run=_run_download_profile_photo,
    notes=("file as bytes or a stream: not exposed, the CLI writes to disk",),
)

SPECS: tuple[Spec, ...] = (SEND_FILE, DOWNLOAD_MEDIA, DOWNLOAD_PROFILE_PHOTO)
