from __future__ import annotations

import json

from telethon_cli.output import dialog_dict, message_dict, user_dict, write_json
from tests.conftest import make_dialog, make_message, make_user


def test_user_dict_has_the_documented_fields_and_no_phone_number():
    result = user_dict(make_user())
    assert result == {
        "id": 111,
        "username": "example_user",
        "first_name": "Example",
        "last_name": "User",
        "is_bot": False,
    }
    assert "phone" not in result


def test_dialog_kind_is_user_channel_group_or_unknown():
    assert dialog_dict(make_dialog(is_user=True, is_group=False))["kind"] == "user"
    assert dialog_dict(make_dialog(is_group=False, is_channel=True))["kind"] == "channel"
    assert dialog_dict(make_dialog())["kind"] == "group"
    assert dialog_dict(make_dialog(is_group=False))["kind"] == "unknown"


def test_message_dict_uses_raw_text_and_iso_date():
    result = message_dict(make_message())
    assert result["text"] == "hello there"
    assert result["date"] == "2026-12-23T09:30:00+00:00"
    assert result["outgoing"] is True


def test_message_without_date_serialises_as_null():
    assert message_dict(make_message(date=None))["date"] is None


def test_write_json_prints_one_document_to_stdout(capsys):
    write_json({"ok": True, "name": "Zoë"})
    out = capsys.readouterr().out
    assert json.loads(out) == {"ok": True, "name": "Zoë"}
    assert "Zoë" in out  # ensure_ascii is off, so non-ASCII stays readable
