"""The bot command: inline-query. It asks the bot for results and sends no message.

RecordingClient stands in for Telegram. Results are real Telethon InlineResults built from
messages.BotResults, so the printed shape is the one Telethon really gives.
"""

from __future__ import annotations

import json

import pytest
from telethon.tl import types
from telethon.tl.custom.inlineresults import InlineResults

from telethon_cli.cli import EXIT_OK, EXIT_USAGE, main
from telethon_cli.commands import COMMANDS, group_bots
from tests.conftest import RecordingClient

pytestmark = pytest.mark.usefixtures("credentials")

COMMAND = {command.name: command for command in COMMANDS}


def article(result_id="r1", title="Title", text="hi there"):
    return types.BotInlineResult(
        id=result_id,
        type="article",
        title=title,
        description="Desc",
        url="https://example.invalid/",
        send_message=types.BotInlineMessageText(message=text, no_webpage=True),
    )


def results(*items, next_offset=None):
    """A real InlineResults, as Telethon's inline_query returns it."""
    bot_results = types.messages.BotResults(
        query_id=9,
        results=list(items),
        cache_time=0,
        users=[],
        next_offset=next_offset,
        switch_pm=None,
        gallery=False,
    )
    return InlineResults(None, bot_results, entity=None)


# --- registration and effect -----------------------------------------------------


def test_inline_query_is_registered_with_a_summary():
    assert "inline-query" in COMMAND
    assert COMMAND["inline-query"].summary


def test_the_spec_is_a_read_of_inline_query():
    effects = {spec.method: spec.effect for spec in group_bots.SPECS}
    assert effects == {"inline_query": "read"}


# --- argument parsing -------------------------------------------------------------


def test_bot_and_query_are_passed_by_name(use_client):
    client = use_client(RecordingClient(returns={"inline_query": results()}))
    assert main(["inline-query", "@like", "Do you like Telethon?"]) == EXIT_OK
    assert client.method_calls("inline_query") == [{"bot": "@like", "query": "Do you like Telethon?"}]


def test_a_numeric_bot_becomes_an_integer(use_client):
    client = use_client(RecordingClient(returns={"inline_query": results()}))
    assert main(["inline-query", "12345", "q"]) == EXIT_OK
    assert client.method_calls("inline_query") == [{"bot": 12345, "query": "q"}]


def test_context_chat_and_offset_map_to_telethon_names(use_client):
    client = use_client(RecordingClient(returns={"inline_query": results()}))
    argv = ["inline-query", "@like", "q", "--entity", "-1001234567890", "--offset", "5"]
    assert main(argv) == EXIT_OK
    assert client.method_calls("inline_query") == [
        {"bot": "@like", "query": "q", "entity": -1001234567890, "offset": "5"}
    ]


def test_bot_and_query_are_both_required(use_client):
    use_client(RecordingClient())
    with pytest.raises(SystemExit) as excinfo:
        main(["inline-query", "@like"])
    assert excinfo.value.code == 2


def test_geo_point_is_not_exposed(use_client):
    client = use_client(RecordingClient())
    with pytest.raises(SystemExit) as excinfo:
        main(["inline-query", "@like", "q", "--geo-point", "1"])
    assert excinfo.value.code == 2
    assert client.calls == []


def test_inline_query_takes_no_yes_or_dry_run(use_client):
    use_client(RecordingClient())
    with pytest.raises(SystemExit):
        main(["inline-query", "@like", "q", "--dry-run"])


# --- output -----------------------------------------------------------------------


def test_results_print_in_the_documented_shape(use_client, capsys):
    use_client(RecordingClient(returns={"inline_query": results(article(), next_offset="n2")}))
    assert main(["inline-query", "@like", "q"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {
        "next_offset": "n2",
        "results": [
            {
                "id": "r1",
                "type": "article",
                "title": "Title",
                "description": "Desc",
                "url": "https://example.invalid/",
                "text": "hi there",
            }
        ],
    }


def test_no_results_print_an_empty_list_with_no_next_offset(use_client, capsys):
    use_client(RecordingClient(returns={"inline_query": results()}))
    assert main(["inline-query", "@like", "q"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {"next_offset": None, "results": []}


def test_inline_query_sends_no_message_to_any_chat(use_client):
    client = use_client(RecordingClient(returns={"inline_query": results(article())}))
    assert main(["inline-query", "@like", "q", "--entity", "-1001234567890"]) == EXIT_OK
    assert {name for name, _ in client.calls} == {
        "connect",
        "is_user_authorized",
        "inline_query",
        "disconnect",
    }


def test_the_query_text_is_not_written_to_the_console_log(use_client, capsys):
    use_client(RecordingClient(returns={"inline_query": results(article())}))
    assert main(["inline-query", "@like", "a private question"]) == EXIT_OK
    err = capsys.readouterr().err
    assert "inline_query done count=1" in err
    assert "a private question" not in err


def test_an_unknown_bot_is_a_clear_error(use_client, capsys):
    use_client(RecordingClient(errors={"inline_query": ValueError("no bot found")}))
    assert main(["inline-query", "@nobody_bot", "q"]) == 1  # ChatNotFound exits 1
    err = capsys.readouterr().err
    assert "no chat or user found for '@nobody_bot'" in err
    assert "Traceback" not in err


def test_inline_query_needs_a_logged_in_session(use_client, capsys):
    client = use_client(RecordingClient(authorized=False))
    assert main(["inline-query", "@like", "q"]) == EXIT_USAGE
    assert "tg start" in capsys.readouterr().err
    assert client.method_calls("inline_query") == []
