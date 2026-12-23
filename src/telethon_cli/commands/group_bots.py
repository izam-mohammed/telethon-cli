"""Bot commands: inline-query.

Telethon method: TelegramClient.inline_query(bot, query, entity=..., offset=...). It asks the
bot for its inline results and sends no message. Each result is printed with its id, type,
title, description, url and the text the bot would send if the result were clicked.
"""

from __future__ import annotations

import argparse
import logging
from typing import Any

from telethon_cli.commands.group_dialogs import call_telethon
from telethon_cli.commands.spec import Arg, Spec
from telethon_cli.config import Settings
from telethon_cli.output import to_plain

log = logging.getLogger(__name__)


def inline_result_dict(result: Any) -> dict[str, Any]:
    """Telethon InlineResult -> dict. `text` is the message the bot would send on a click."""
    return {
        "id": result.result.id,
        "type": result.type,
        "title": result.title,
        "description": result.description,
        "url": result.url,
        "text": getattr(result.message, "message", None),
    }


async def _inline_query(args: argparse.Namespace, settings: Settings) -> Any:
    kwargs: dict[str, Any] = {"bot": args.bot, "query": args.query}
    if args.entity is not None:
        kwargs["entity"] = args.entity
    if args.offset is not None:
        kwargs["offset"] = args.offset
    results = await call_telethon(settings, "inline_query", kwargs, [args.bot])
    log.info("inline_query done count=%d", len(results))
    return to_plain(
        {
            "next_offset": results.next_offset,
            "results": [inline_result_dict(result) for result in results],
        }
    )


SPECS: tuple[Spec, ...] = (
    Spec(
        method="inline_query",
        summary="Ask a bot for its inline results to a query. Sends no message.",
        effect="read",
        args=(
            Arg("bot", kind="entity", required=True, help="the bot, as @username or ID, e.g. @like"),
            Arg("query", kind="str", required=True, help="the text to send to the bot"),
            Arg(
                "entity",
                kind="entity",
                help=(
                    "the chat the query is made from; some bots answer differently there. "
                    "Context only: nothing is sent"
                ),
            ),
            Arg("offset", kind="str", help="paging: next_offset from an earlier result"),
        ),
        notes=("geo_point is a GeoPoint object, so it is not exposed.",),
        run=_inline_query,
    ),
)
