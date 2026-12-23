"""JSON-ready values for the commands, and the printers that write them.

Known Telethon types get the documented field lists. Other Telethon objects are
converted with their own to_dict(). Keys that could carry a secret or a phone
number are dropped at every depth. Message text uses raw_text, the exact characters.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from telethon import utils
from telethon.tl import types as tl
from telethon.tl.custom.dialog import Dialog
from telethon.tl.custom.message import Message

# A command that already printed its own output (for example a streamed listener).
NO_OUTPUT = object()

# Keys removed wherever they appear: phone numbers, login state and key material.
REDACT_KEYS = frozenset(
    {
        "phone",
        "phone_number",
        "phone_code_hash",
        "access_hash",
        "file_reference",
        "password",
        "key",
        "iv",
        "salt",
        "session_string",
    }
)
MAX_DEPTH = 12


def user_dict(user: Any) -> dict[str, Any]:
    """Telethon User -> dict. The phone number is never included."""
    return {
        "id": user.id,
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "is_bot": bool(user.bot),
    }


def dialog_dict(dialog: Any) -> dict[str, Any]:
    """Telethon Dialog -> dict."""
    return {
        "id": dialog.id,
        "name": dialog.name,
        "kind": _dialog_kind(dialog),
        "unread_count": dialog.unread_count,
        "pinned": dialog.pinned,
        "archived": dialog.archived,
    }


def message_dict(message: Any) -> dict[str, Any]:
    """Telethon Message -> dict."""
    return {
        "id": message.id,
        "chat_id": message.chat_id,
        "sender_id": message.sender_id,
        "date": message.date.isoformat() if message.date else None,
        "outgoing": bool(message.out),
        "text": message.raw_text,
    }


def entity_dict(entity: Any) -> dict[str, Any]:
    """Telethon Chat or Channel -> dict. Users use user_dict."""
    if isinstance(entity, tl.User):
        return user_dict(entity)
    if isinstance(entity, tl.Chat):
        kind = "group"
    elif getattr(entity, "megagroup", False):
        kind = "supergroup"
    else:
        kind = "channel"
    return {
        "id": utils.get_peer_id(entity),
        "kind": kind,
        "title": entity.title,
        "username": getattr(entity, "username", None),
    }


def to_plain(value: Any, depth: int = 0) -> Any:
    """Turn any command result into JSON-ready data, with secrets and phone numbers removed."""
    if depth > MAX_DEPTH:
        return f"<{type(value).__name__}: nested too deeply>"
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, bytes):
        return f"<{len(value)} bytes>"
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Message):
        return message_dict(value)
    if isinstance(value, Dialog):
        return dialog_dict(value)
    if isinstance(value, (tl.User, tl.Chat, tl.Channel)):
        return entity_dict(value)
    if isinstance(value, dict):
        return {
            str(key): to_plain(item, depth + 1)
            for key, item in value.items()
            if str(key) not in REDACT_KEYS
        }
    if isinstance(value, (list, tuple, set)):
        return [to_plain(item, depth + 1) for item in value]
    if hasattr(value, "to_dict"):
        return to_plain(value.to_dict(), depth + 1)
    return str(value)


def _dialog_kind(dialog: Any) -> str:
    if dialog.is_user:
        return "user"
    if dialog.is_channel:
        return "channel"
    if dialog.is_group:
        return "group"
    return "unknown"


def write_json(payload: Any) -> None:
    """Print one JSON document to stdout. Logs never go here."""
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2, default=str)
    sys.stdout.write("\n")
    sys.stdout.flush()


def write_line(payload: Any) -> None:
    """Print one compact JSON object on its own line, for streamed output."""
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()
