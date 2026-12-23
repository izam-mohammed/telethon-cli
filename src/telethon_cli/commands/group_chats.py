"""Chat, member and admin commands.

Telethon methods (client/chats.py): action, edit_admin, edit_permissions, get_admin_log,
iter_admin_log, get_participants, iter_participants, get_permissions, get_stats,
kick_participant, get_profile_photos and iter_profile_photos.

Output shapes:
  get-participants, iter-participants     user objects: id, username, first_name, last_name, is_bot
  get-admin-log, iter-admin-log           events: id, date, user_id, action (Telethon class name), old, new
  get-permissions with --user             role flags (is_creator, is_admin, is_banned, has_left,
                                          has_default_permissions) and a `rights` map
  action                                  action and seconds
  everything else                         Telethon's to_dict() fields, with phone and secret keys removed
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from typing import Any

from telethon.errors import FloodWaitError, RPCError
from telethon.tl.custom.participantpermissions import ParticipantPermissions

from telethon_cli.client import open_client
from telethon_cli.commands.spec import Arg, Spec, call_method, collect_kwargs
from telethon_cli.config import Settings
from telethon_cli.errors import CliError, UsageError, chat_not_found
from telethon_cli.output import to_plain

log = logging.getLogger(__name__)

ENTITY_HELP = "chat or channel: numeric ID (e.g. -1001234567890), @username or 'me'"
USER_HELP = "user: numeric ID, @username or 'me'"
LIMIT_HELP = "how many to return; 0 means all (default: 20)"

# Telethon's accepted chat actions. The aliases (record-voice, voice, song, file) also work
# in Telethon, but only the main names are offered here.
ACTION_CHOICES: tuple[str, ...] = (
    "typing",
    "contact",
    "game",
    "location",
    "sticker",
    "record-audio",
    "record-round",
    "record-video",
    "audio",
    "round",
    "video",
    "photo",
    "document",
    "cancel",
)
# Telethon sends a chat action again every `delay` seconds while it is shown. This is Telethon's
# own default. --seconds sets how long the action is shown, and this value is left unchanged.
ACTION_DELAY = 4

RIGHT_NAMES: tuple[str, ...] = (
    "change_info",
    "post_messages",
    "edit_messages",
    "delete_messages",
    "ban_users",
    "invite_users",
    "pin_messages",
    "add_admins",
    "anonymous",
    "manage_call",
)


def admin_event_dict(event: Any) -> dict[str, Any]:
    """An AdminLogEvent as JSON-ready data. Telethon's class has no to_dict(), so its fields are listed."""
    return {
        "id": event.id,
        "date": event.date,
        "user_id": event.user_id,
        "action": type(event.action).__name__,
        "old": event.old,
        "new": event.new,
    }


def permission_dict(perms: ParticipantPermissions) -> dict[str, Any]:
    """A member's rights in a chat as JSON-ready data. Telethon's class has no to_dict()."""
    return {
        "is_creator": perms.is_creator,
        "is_admin": perms.is_admin,
        "is_banned": perms.is_banned,
        "has_left": perms.has_left,
        "has_default_permissions": perms.has_default_permissions,
        "rights": {name: bool(getattr(perms, name)) for name in RIGHT_NAMES},
    }


# --- custom runners --------------------------------------------------------------------


async def _run_action(args: argparse.Namespace, settings: Settings) -> Any:
    cancel = args.action == "cancel"
    if not cancel and args.seconds <= 0:
        raise UsageError("--seconds must be more than 0")
    async with open_client(settings, login=True, interactive=False) as client:
        try:
            if cancel:
                await client.action(args.entity, "cancel")
            else:
                async with client.action(args.entity, args.action, delay=ACTION_DELAY):
                    await asyncio.sleep(args.seconds)
        except ValueError as exc:
            raise chat_not_found(args.entity) from exc
    log.info("action done action=%s", args.action)
    return {"action": args.action, "seconds": None if cancel else args.seconds}


async def _run_events(spec: Spec, args: argparse.Namespace, settings: Settings) -> Any:
    """Collect an admin log with the spec's method and print each event in admin_event_dict's shape."""
    kwargs = collect_kwargs(spec, args)
    async with open_client(settings, login=spec.login, interactive=False) as client:
        try:
            events = await call_method(client, spec.method, kwargs)
        except ValueError as exc:
            raise chat_not_found(kwargs["entity"]) from exc
    log.info("%s done method=%s count=%d", spec.cli_name, spec.method, len(events))
    return to_plain([admin_event_dict(event) for event in events])


async def _run_get_admin_log(args: argparse.Namespace, settings: Settings) -> Any:
    return await _run_events(GET_ADMIN_LOG, args, settings)


async def _run_iter_admin_log(args: argparse.Namespace, settings: Settings) -> Any:
    return await _run_events(ITER_ADMIN_LOG, args, settings)


async def _run_get_permissions(args: argparse.Namespace, settings: Settings) -> Any:
    kwargs = collect_kwargs(GET_PERMISSIONS, args)
    async with open_client(settings, login=True, interactive=False) as client:
        try:
            result = await client.get_permissions(**kwargs)
        except ValueError as exc:
            raise chat_not_found(args.entity) from exc
    if result is None:
        # Telethon returns nothing when the entity is a user, not a chat or channel.
        raise UsageError(
            "get-permissions needs a chat or channel as the first argument, not a user. "
            "Pass the chat and give the member with --user."
        )
    log.info("get-permissions done has_user=%s", args.user is not None)
    if isinstance(result, ParticipantPermissions):
        return to_plain(permission_dict(result))
    return to_plain(result)


STATS_REFUSED = (
    "Telegram refused the statistics request ({detail}). Statistics need enough members "
    "(a megagroup needs at least 500) and an account that can view them."
)


async def _run_get_stats(args: argparse.Namespace, settings: Settings) -> Any:
    kwargs = collect_kwargs(GET_STATS, args)
    async with open_client(settings, login=True, interactive=False) as client:
        try:
            stats = await client.get_stats(**kwargs)
        except FloodWaitError:
            raise  # main() reports the flood wait and its own exit code
        except RPCError as exc:
            raise CliError(STATS_REFUSED.format(detail=f"{type(exc).__name__}: {exc}")) from exc
        except TypeError as exc:
            raise UsageError(
                "get-stats needs a broadcast channel or megagroup, not a basic group or a user"
            ) from exc
        except ValueError as exc:
            raise chat_not_found(args.entity) from exc
    log.info("get-stats done")
    return to_plain(stats)


# --- specs -----------------------------------------------------------------------------

ACTION = Spec(
    method="action",
    summary="Show a chat action, such as typing, for some seconds. Needs --yes.",
    effect="write",
    args=(
        Arg("entity", kind="entity", required=True, help=ENTITY_HELP),
        Arg(
            "action", required=True, choices=ACTION_CHOICES, help="what to show; cancel clears a pending one"
        ),
        Arg(
            "seconds", kind="float", default=4.0, help="how long to show it (default: 4); ignored for cancel"
        ),
    ),
    run=_run_action,
    notes=(
        "delay: left at Telethon's default of 4 seconds, so the action is re-sent while it is shown",
        "auto_cancel: always on, so the action stops when the command ends",
    ),
)

EDIT_ADMIN = Spec(
    method="edit_admin",
    summary="Grant or change a user's admin rights in a chat. Needs --yes.",
    effect="write",
    args=(
        Arg("entity", kind="entity", required=True, help=ENTITY_HELP),
        Arg("user", kind="entity", required=True, help=USER_HELP),
        Arg("change_info", kind="bool", help="may change the chat's name, photo and other info"),
        Arg("post_messages", kind="bool", help="may post in a broadcast channel"),
        Arg("edit_messages", kind="bool", help="may edit messages in a broadcast channel"),
        Arg("delete_messages", kind="bool", help="may delete messages"),
        Arg("ban_users", kind="bool", help="may ban users"),
        Arg("invite_users", kind="bool", help="may invite users"),
        Arg("pin_messages", kind="bool", help="may pin messages"),
        Arg("add_admins", kind="bool", help="may add other admins"),
        Arg("manage_call", kind="bool", help="may manage group calls"),
        Arg("anonymous", kind="bool", help="stays anonymous when posting"),
        Arg(
            "is_admin",
            kind="bool",
            help="full admin; in a supergroup, rights left out take this value",
        ),
        Arg(
            "title",
            kind="str",
            help="custom admin title; empty shows the default 'admin' badge (channels and supergroups)",
        ),
    ),
    notes=(
        "rights left out are not granted, unless --is-admin is given: then they take its value (supergroups)",
    ),
)

EDIT_PERMISSIONS = Spec(
    method="edit_permissions",
    summary="Restrict or allow what a member, or every member, may do in a supergroup or channel. Needs --yes.",
    effect="write",
    args=(
        Arg(
            "entity",
            kind="entity",
            required=True,
            help="supergroup or channel: numeric ID, @username or 'me'",
        ),
        Arg(
            "user",
            kind="entity",
            help="member to restrict; leave out to change the default rights of every member",
        ),
        Arg(
            "until_date",
            kind="datetime",
            help="when the restriction ends: ISO date or date-time (no timezone means UTC); "
            "over 366 days away means forever",
        ),
        Arg("view_messages", kind="bool", help="allow reading messages (--no-view-messages bans the member)"),
        Arg("send_messages", kind="bool", help="allow sending messages"),
        Arg("send_media", kind="bool", help="allow sending photos, videos and files"),
        Arg("send_stickers", kind="bool", help="allow sending stickers"),
        Arg("send_gifs", kind="bool", help="allow sending GIFs"),
        Arg("send_games", kind="bool", help="allow sending games"),
        Arg("send_inline", kind="bool", help="allow using inline bots"),
        Arg("embed_link_previews", kind="bool", help="allow link previews in messages"),
        Arg("send_polls", kind="bool", help="allow sending polls"),
        Arg("change_info", kind="bool", help="allow changing the chat's info"),
        Arg("invite_users", kind="bool", help="allow inviting users"),
        Arg("pin_messages", kind="bool", help="allow pinning messages"),
    ),
    notes=(
        "every right is a restriction flag: --no-X restricts it. Leaving it out sets no restriction, "
        "because Telethon's default is to allow, so it lifts any earlier restriction",
        "without --user this changes the default rights of every member of the chat",
    ),
)

GET_ADMIN_LOG = Spec(
    method="get_admin_log",
    summary="Read a channel's admin log, newest first. You must be an admin there.",
    effect="read",
    args=(
        Arg("entity", kind="entity", required=True, help=ENTITY_HELP),
        Arg("limit", kind="int", default=20, zero_is_all=True, help=LIMIT_HELP),
        Arg("max_id", kind="int", help="skip events with this ID or a newer one"),
        Arg("min_id", kind="int", help="skip events with this ID or an older one"),
        Arg("search", kind="str", help="only events whose text matches"),
        Arg("admins", kind="entities", many=True, help="only events caused by these users"),
        Arg("join", kind="bool", help="joins"),
        Arg("leave", kind="bool", help="leaves"),
        Arg("invite", kind="bool", help="joins through an invite link"),
        Arg("restrict", kind="bool", help="restrictions added (the API's ban)"),
        Arg("unrestrict", kind="bool", help="restrictions removed (the API's unban)"),
        Arg("ban", kind="bool", help="events applying or removing every restriction (the API's kick)"),
        Arg("unban", kind="bool", help="every restriction removed (the API's unkick)"),
        Arg("promote", kind="bool", help="promotions to admin"),
        Arg("demote", kind="bool", help="demotions from admin"),
        Arg("info", kind="bool", help="changes to the chat's info"),
        Arg("settings", kind="bool", help="changes to the chat's settings"),
        Arg("pinned", kind="bool", help="pinned messages"),
        Arg("edit", kind="bool", help="edited messages"),
        Arg("delete", kind="bool", help="deleted messages"),
        Arg("group_call", kind="bool", help="group call events"),
    ),
    run=_run_get_admin_log,
    notes=(
        "if any event flag is set, only the flagged event types are returned; with none, every type is",
        "limit defaults to 20 here. Telethon's own default is the whole history",
    ),
)

ITER_ADMIN_LOG = Spec(
    method="iter_admin_log",
    summary="Read a channel's admin log. Same data as get-admin-log. You must be an admin there.",
    effect="read",
    args=GET_ADMIN_LOG.args,
    run=_run_iter_admin_log,
    notes=("same arguments and output as get-admin-log: the CLI collects the events into one JSON list",),
)

PARTICIPANT_ARGS: tuple[Arg, ...] = (
    Arg("entity", kind="entity", required=True, help=ENTITY_HELP),
    Arg("limit", kind="int", default=20, zero_is_all=True, help=LIMIT_HELP),
    Arg("search", kind="str", help="only members whose name or username matches"),
)
PARTICIPANT_NOTES: tuple[str, ...] = (
    "filter: not exposed, because it is a Telethon filter object. Admin-only lists are not available yet",
    "aggressive: not exposed, because Telethon ignores it",
)

GET_PARTICIPANTS = Spec(
    method="get_participants",
    summary="List members of a chat or channel, up to --limit.",
    effect="read",
    args=PARTICIPANT_ARGS,
    notes=PARTICIPANT_NOTES,
)

ITER_PARTICIPANTS = Spec(
    method="iter_participants",
    summary="List members of a chat or channel. Same data as get-participants.",
    effect="read",
    args=PARTICIPANT_ARGS,
    notes=PARTICIPANT_NOTES,
)

GET_PERMISSIONS = Spec(
    method="get_permissions",
    summary="Show a member's rights in a chat, or the chat's default rights without --user.",
    effect="read",
    args=(
        Arg("entity", kind="entity", required=True, help=ENTITY_HELP),
        Arg("user", kind="entity", help=USER_HELP),
    ),
    run=_run_get_permissions,
    notes=("without --user the output is the chat's default rights, where true means restricted",),
)

PHOTO_ARGS: tuple[Arg, ...] = (
    Arg("entity", kind="entity", required=True, help="user or chat: numeric ID, @username or 'me'"),
    Arg(
        "limit",
        kind="int",
        default=20,
        zero_is_all=True,
        help="how many photos, newest first; 0 means all (default: 20)",
    ),
    Arg("offset", kind="int", help="how many of the newest photos to skip"),
    Arg("max_id", kind="int", help="highest photo ID to return"),
)

GET_PROFILE_PHOTOS = Spec(
    method="get_profile_photos",
    summary="List a user's or a chat's profile photos, newest first.",
    effect="read",
    args=PHOTO_ARGS,
)

ITER_PROFILE_PHOTOS = Spec(
    method="iter_profile_photos",
    summary="List a user's or a chat's profile photos. Same data as get-profile-photos.",
    effect="read",
    args=PHOTO_ARGS,
)

GET_STATS = Spec(
    method="get_stats",
    summary="Show statistics for a broadcast channel or megagroup.",
    effect="read",
    args=(
        Arg(
            "entity",
            kind="entity",
            required=True,
            help="broadcast channel or megagroup: numeric ID, @username or 'me'",
        ),
        Arg("message", kind="int", help="statistics for this one message ID only"),
    ),
    run=_run_get_stats,
    notes=("only works on a broadcast channel or megagroup. A megagroup needs at least 500 members",),
)

KICK_PARTICIPANT = Spec(
    method="kick_participant",
    summary="Remove a user from a chat. Use 'me' to leave it. Needs --yes.",
    effect="destructive",
    args=(
        Arg("entity", kind="entity", required=True, help=ENTITY_HELP),
        Arg("user", kind="entity", required=True, help=USER_HELP),
    ),
    notes=("in a channel, kicking is a ban followed by an unban, so the user can join again",),
)

SPECS: tuple[Spec, ...] = (
    ACTION,
    EDIT_ADMIN,
    EDIT_PERMISSIONS,
    GET_ADMIN_LOG,
    ITER_ADMIN_LOG,
    GET_PARTICIPANTS,
    ITER_PARTICIPANTS,
    GET_PERMISSIONS,
    GET_PROFILE_PHOTOS,
    ITER_PROFILE_PHOTOS,
    GET_STATS,
    KICK_PARTICIPANT,
)
