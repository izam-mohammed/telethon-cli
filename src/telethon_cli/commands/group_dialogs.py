"""Chat list commands: iter-dialogs, get-drafts, iter-drafts, delete-dialog and edit-folder.

Telethon methods: TelegramClient.iter_dialogs, get_drafts, iter_drafts, delete_dialog and
edit_folder. Chats are printed by output.dialog_dict. Drafts are printed by draft_dict below,
because Telethon's Draft.to_dict() holds the markdown text and a whole entity object.
"""

from __future__ import annotations

import argparse
import logging
from typing import Any

from telethon import utils
from telethon.tl.custom.draft import Draft

from telethon_cli.client import open_client
from telethon_cli.commands.spec import Arg, Runner, Spec, call_method
from telethon_cli.config import Settings
from telethon_cli.errors import UsageError, chat_not_found
from telethon_cli.output import to_plain

log = logging.getLogger(__name__)


def draft_dict(draft: Draft) -> dict[str, Any]:
    """Telethon Draft -> dict. The text is the exact characters, not the markdown form."""
    entity = draft.entity
    return {
        "chat_id": utils.get_peer_id(entity) if entity is not None else None,
        "text": draft.raw_text,
        "date": draft.date.isoformat() if draft.date else None,
        "link_preview": bool(draft.link_preview),
        "reply_to_msg_id": draft.reply_to_msg_id,
    }


async def call_telethon(
    settings: Settings, method: str, kwargs: dict[str, Any], chats: list[Any] | None = None
) -> Any:
    """Open a logged-in client, make one Telethon call, and return its raw result.

    Telethon raises ValueError when a chat cannot be resolved. `chats` names the chat in
    that error, as the generic engine does: the first one when there is only one.
    """
    async with open_client(settings, login=True, interactive=False) as client:
        try:
            return await call_method(client, method, kwargs)
        except ValueError as exc:
            if not chats:
                raise
            raise chat_not_found(chats[0] if len(chats) == 1 else chats) from exc


def _drafts_run(method: str) -> Runner:
    """Runner for get_drafts and iter_drafts: the same call, with each draft printed as draft_dict."""

    async def run(args: argparse.Namespace, settings: Settings) -> Any:
        chats = args.entity
        kwargs = {} if chats is None else {"entity": chats}
        drafts = await call_telethon(settings, method, kwargs, chats)
        log.info("%s done count=%d", method, len(drafts))
        return to_plain([draft_dict(draft) for draft in drafts])

    return run


def _folders_for(args: argparse.Namespace) -> list[int]:
    """One folder number per chat. Refuses a missing or mismatched --folder before any call."""
    chats = args.entity
    folders = args.folder
    if folders is None:
        raise UsageError(
            "edit-folder needs --folder: 1 archives the chats, 0 moves them back to the main list."
        )
    if len(folders) == 1:
        return folders * len(chats)
    if len(folders) != len(chats):
        raise UsageError(
            f"got {len(folders)} folder numbers for {len(chats)} chats. "
            "Give one number for all of them, or one per chat, in the same order."
        )
    return folders


def _check_edit_folder(args: argparse.Namespace) -> None:
    """Runs before --dry-run, so a plan is never shown for a call that would be refused."""
    _folders_for(args)


async def _edit_folder(args: argparse.Namespace, settings: Settings) -> Any:
    """Runner for edit_folder. The folder numbers are checked first, by _check_edit_folder."""
    chats = args.entity
    folders = _folders_for(args)
    result = await call_telethon(settings, "edit_folder", {"entity": chats, "folder": folders}, chats)
    log.info("edit_folder done count=%d", len(chats))
    return {"ok": True} if result is None else to_plain(result)


SPECS: tuple[Spec, ...] = (
    Spec(
        method="iter_dialogs",
        summary="List your chats: pinned first, then most recent. Supports paging and folder filters.",
        effect="read",
        args=(
            Arg(
                "limit",
                kind="int",
                default=20,
                zero_is_all=True,
                help="how many chats; 0 returns all (default: 20)",
            ),
            Arg(
                "offset_date",
                kind="datetime",
                help="paging: continue from chats older than this ISO date-time",
            ),
            Arg("offset_id", kind="int", help="paging: the message ID to continue from, with --offset-date"),
            Arg("ignore_pinned", kind="bool", help="leave out pinned chats"),
            Arg(
                "ignore_migrated",
                kind="bool",
                help="leave out groups that were upgraded to supergroups",
            ),
            Arg("folder", kind="int", help="0 for chats outside any folder, 1 for archived chats"),
            Arg(
                "archived",
                kind="bool",
                help="true for archived chats, false for the main list; overrides --folder",
            ),
        ),
        notes=("offset_peer is an InputPeer object, so it is not exposed.",),
    ),
    Spec(
        method="get_drafts",
        summary="Show unsent drafts, for every chat or only the ones you name.",
        effect="read",
        args=(
            Arg(
                "entity",
                kind="entities",
                many=True,
                help="only these chats: IDs, @usernames or 'me' (default: every chat with a draft)",
            ),
        ),
        run=_drafts_run("get_drafts"),
    ),
    Spec(
        method="iter_drafts",
        summary="List unsent drafts, the same as get-drafts.",
        effect="read",
        args=(
            Arg(
                "entity",
                kind="entities",
                many=True,
                help="only these chats: IDs, @usernames or 'me' (default: every chat with a draft)",
            ),
        ),
        run=_drafts_run("iter_drafts"),
    ),
    Spec(
        method="delete_dialog",
        summary="Leave a group or channel, or clear a private chat from your list. Needs --yes.",
        effect="destructive",
        args=(
            Arg(
                "entity",
                kind="entity",
                required=True,
                help=(
                    "ID, @username or 'me'. Channel: you leave it, its history stays. "
                    "Group: you leave it and your history of it is cleared. "
                    "Private chat: your history is cleared and it leaves your list"
                ),
            ),
            Arg(
                "revoke",
                kind="bool",
                help=(
                    "private chats: also delete the messages for the other person "
                    "(default: off, so only your side is cleared)"
                ),
            ),
        ),
        notes=(
            "revoke is also passed on when leaving a group (Telethon sends it as revoke_history "
            "and to the history delete). Telethon's docstring only describes private chats, so "
            "check before using --revoke on a group.",
            "A bot account cannot clear a private chat with this method (Telethon does nothing).",
        ),
    ),
    Spec(
        method="edit_folder",
        summary="Archive chats (folder 1) or move them back to the main list (folder 0). Needs --yes.",
        effect="write",
        args=(
            Arg(
                "entity",
                kind="entities",
                required=True,
                many=True,
                help="chats to move: IDs, @usernames or 'me'",
            ),
            Arg(
                "folder",
                kind="int_list",
                many=True,
                help=(
                    "folder number, given after the chats: 1 archives, 0 returns to the main list. "
                    "One number applies to every chat; otherwise give one per chat, in order"
                ),
            ),
        ),
        notes=(
            "unpack is not exposed: it deletes a folder and moves its chats to folder 0. That "
            "removes data, so it needs its own destructive command.",
        ),
        run=_edit_folder,
        check=_check_edit_folder,
    ),
)
