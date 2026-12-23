"""File and media commands: registration, argument mapping, the send-file checks, the
download runners and their output. Every call goes through RecordingClient, so nothing
contacts Telegram, and nothing is read from or written to a real session or download folder.

Note: any test that calls main() builds the whole parser, so it needs spec.py to accept
bool arguments (see the shared-change note in the report). The rest of the file does not.
"""

from __future__ import annotations

import inspect
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from telethon import TelegramClient, types
from telethon.tl.custom.message import Message

from telethon_cli.cli import EXIT_OK, EXIT_TELEGRAM, EXIT_USAGE, main
from telethon_cli.commands import COMMANDS, group_files
from tests.conftest import RecordingClient

COMMAND = {command.name: command for command in COMMANDS}
CHAT = "-1001234567890"
CHAT_ID = -1001234567890
ROOT = hasattr(os, "geteuid") and os.geteuid() == 0

# CLI name -> (Telethon method, effect), as planned in docs/COMMANDS.md.
EXPECTED = {
    "send-file": ("send_file", "write"),
    "download-media": ("download_media", "read"),
    "download-profile-photo": ("download_profile_photo", "read"),
}


def real_message(**overrides) -> Message:
    """A real Telethon Message, so output goes through message_dict as it does in use."""
    fields = {
        "id": 333,
        "peer_id": types.PeerChat(222),
        "date": datetime(2026, 12, 23, 9, 30, tzinfo=UTC),
        "message": "hello there",
        "out": True,
        "from_id": types.PeerUser(111),
    }
    fields.update(overrides)
    return Message(**fields)


def install(use_client, returns=None, **kwargs) -> RecordingClient:
    """Make every command use a RecordingClient with the given return values."""
    return use_client(RecordingClient(returns or {}, **kwargs))


def make_source(tmp_path: Path, name: str = "photo.jpg") -> Path:
    path = tmp_path / name
    path.write_bytes(b"not really a jpeg")
    return path


def make_folder(tmp_path: Path, name: str = "downloads") -> Path:
    path = tmp_path / name
    path.mkdir()
    return path


# --- a. registration and contract -----------------------------------------


def test_every_file_command_is_registered():
    assert set(EXPECTED) <= set(COMMAND)


def test_download_file_is_deliberately_not_registered():
    # Its input is a raw InputFileLocation, which the CLI cannot obtain. download-media covers it.
    assert "download-file" not in COMMAND


def test_each_command_wraps_the_expected_telethon_method_and_effect():
    actual = {spec.cli_name: (spec.method, spec.effect) for spec in group_files.SPECS}
    assert actual == EXPECTED


@pytest.mark.parametrize("spec", group_files.SPECS, ids=lambda spec: spec.cli_name)
def test_argument_names_are_telethon_parameter_names(spec):
    parameters = inspect.signature(getattr(TelegramClient, spec.method)).parameters
    unknown = [arg.name for arg in spec.args if arg.name not in parameters]
    # download-media also takes `entity`: it is the chat used to fetch the message first.
    allowed = {"entity"} if spec.cli_name == "download-media" else set()
    assert set(unknown) <= allowed


# --- send-file: arguments --------------------------------------------------


def test_send_file_maps_the_chat_and_the_path(credentials, use_client, tmp_path, capsys):
    source = make_source(tmp_path)
    client = install(use_client, {"send_file": real_message()})
    assert main(["send-file", CHAT, str(source), "--yes"]) == EXIT_OK
    [call] = client.method_calls("send_file")
    assert call == {"entity": CHAT_ID, "file": source}
    assert isinstance(call["file"], Path)


def test_send_file_options_map_to_telethon_names(credentials, use_client, tmp_path, capsys):
    source = make_source(tmp_path)
    client = install(use_client, {"send_file": real_message()})
    argv = [
        "send-file",
        CHAT,
        str(source),
        "--yes",
        "--caption",
        "hi there",
        "--force-document",
        "--reply-to",
        "4",
        "--silent",
        "--no-clear-draft",
        "--mime-type",
        "image/jpeg",
        "--schedule",
        "2026-12-30T09:00:00",
        "--send-as",
        "@mychannel",
        "--ttl",
        "30",
        "--comment-to",
        "12",
    ]
    assert main(argv) == EXIT_OK
    assert client.method_calls("send_file")[0] == {
        "entity": CHAT_ID,
        "file": source,
        "caption": "hi there",
        "force_document": True,
        "reply_to": 4,
        "silent": True,
        "clear_draft": False,
        "mime_type": "image/jpeg",
        "schedule": datetime(2026, 12, 30, 9, 0),
        "send_as": "@mychannel",
        "ttl": 30,
        "comment_to": 12,
    }


def test_send_file_expands_a_tilde_in_the_path(credentials, use_client, tmp_path, monkeypatch, capsys):
    source = make_source(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    client = install(use_client, {"send_file": real_message()})
    assert main(["send-file", CHAT, "~/photo.jpg", "--yes"]) == EXIT_OK
    assert client.method_calls("send_file")[0]["file"] == source


def test_send_file_sends_once_and_prints_the_sent_message(credentials, use_client, tmp_path, capsys):
    source = make_source(tmp_path)
    client = install(use_client, {"send_file": real_message(id=77, message="hi")})
    assert main(["send-file", CHAT, str(source), "--yes"]) == EXIT_OK
    assert len(client.method_calls("send_file")) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["id"] == 77
    assert payload["text"] == "hi"
    assert "phone" not in payload


# --- send-file: the checks -------------------------------------------------


def test_send_file_refuses_a_missing_file_before_connecting(credentials, use_client, tmp_path, capsys):
    client = install(use_client, {"send_file": real_message()})
    assert main(["send-file", CHAT, str(tmp_path / "missing.jpg"), "--yes"]) == EXIT_USAGE
    assert client.calls == []
    err = capsys.readouterr().err
    assert "no file at that path" in err
    assert "chat" not in err.lower()  # not mistaken for an unknown chat


def test_send_file_refuses_a_folder(credentials, use_client, tmp_path, capsys):
    client = install(use_client, {"send_file": real_message()})
    assert main(["send-file", CHAT, str(make_folder(tmp_path)), "--yes"]) == EXIT_USAGE
    assert client.calls == []
    assert "not a folder" in capsys.readouterr().err


@pytest.mark.skipif(ROOT, reason="root can read any file, so the permission check cannot fail")
def test_send_file_refuses_an_unreadable_file(credentials, use_client, tmp_path, capsys):
    source = make_source(tmp_path)
    source.chmod(0)
    client = install(use_client, {"send_file": real_message()})
    try:
        assert main(["send-file", CHAT, str(source), "--yes"]) == EXIT_USAGE
    finally:
        source.chmod(0o600)
    assert client.calls == []
    assert "cannot be read" in capsys.readouterr().err


def test_send_file_without_yes_is_refused_and_never_connects(credentials, use_client, tmp_path, capsys):
    source = make_source(tmp_path)
    client = install(use_client, {"send_file": real_message()})
    assert main(["send-file", CHAT, str(source)]) == EXIT_USAGE
    assert client.calls == []
    assert "--yes" in capsys.readouterr().err


def test_send_file_dry_run_needs_no_client(credentials, forbid_client, tmp_path, capsys):
    source = make_source(tmp_path)
    assert main(["send-file", CHAT, str(source), "--yes", "--dry-run"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {
        "dry_run": True,
        "method": "send_file",
        "effect": "write",
        "arguments": {"entity": CHAT_ID, "file": str(source)},
    }


def test_send_file_unknown_chat_is_a_clear_error(credentials, use_client, tmp_path, capsys):
    source = make_source(tmp_path)
    install(use_client, errors={"send_file": ValueError('No user has "nobody" as username')})
    assert main(["send-file", "@nobody", str(source), "--yes"]) == EXIT_TELEGRAM
    err = capsys.readouterr().err
    assert "no chat or user found" in err
    assert "Traceback" not in err


# --- download-profile-photo -----------------------------------------------


def test_profile_photo_sends_only_the_entity_by_default(credentials, use_client, capsys):
    client = install(use_client, {"download_profile_photo": "/somewhere/photo.jpg"})
    assert main(["download-profile-photo", "@someone"]) == EXIT_OK
    assert client.method_calls("download_profile_photo") == [{"entity": "@someone"}]


def test_profile_photo_prints_the_path_that_was_written(credentials, use_client, tmp_path, capsys):
    written = str(tmp_path / "photo.jpg")
    install(use_client, {"download_profile_photo": written})
    assert main(["download-profile-photo", CHAT]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {"path": written}


def test_profile_photo_options_map_to_telethon_names(credentials, use_client, tmp_path, capsys):
    folder = make_folder(tmp_path)
    client = install(use_client, {"download_profile_photo": str(folder / "photo.jpg")})
    assert main(["download-profile-photo", CHAT, "--file", str(folder), "--no-download-big"]) == EXIT_OK
    assert client.method_calls("download_profile_photo") == [
        {"entity": CHAT_ID, "file": folder, "download_big": False}
    ]


def test_profile_photo_without_a_photo_is_a_clear_error(credentials, use_client, capsys):
    install(use_client, {"download_profile_photo": None})
    assert main(["download-profile-photo", "@someone"]) == EXIT_TELEGRAM
    assert "no profile photo" in capsys.readouterr().err


def test_profile_photo_unknown_entity_is_a_clear_error(credentials, use_client, capsys):
    install(use_client, errors={"download_profile_photo": ValueError("No user has 'x' as username")})
    assert main(["download-profile-photo", "@nobody"]) == EXIT_TELEGRAM
    assert "no chat or user found" in capsys.readouterr().err


def test_profile_photo_refuses_a_missing_folder_before_connecting(credentials, use_client, tmp_path, capsys):
    client = install(use_client, {"download_profile_photo": "x"})
    missing = tmp_path / "no-such-folder" / "photo.jpg"
    assert main(["download-profile-photo", "@someone", "--file", str(missing)]) == EXIT_USAGE
    assert client.calls == []
    assert "does not exist" in capsys.readouterr().err


def test_profile_photo_needs_a_login_and_never_prompts(credentials, use_client, capsys):
    client = install(use_client, authorized=False)
    assert main(["download-profile-photo", "@someone"]) == EXIT_USAGE
    assert "tg start" in capsys.readouterr().err
    assert client.method_calls("download_profile_photo") == []


# --- download-media --------------------------------------------------------


def test_download_media_fetches_the_message_then_downloads_that_object(credentials, use_client, capsys):
    found = real_message(id=5)
    client = install(use_client, {"get_messages": found, "download_media": "/somewhere/photo.jpg"})
    assert main(["download-media", "@chat", "5"]) == EXIT_OK
    assert client.method_calls("get_messages") == [{"entity": "@chat", "ids": 5}]
    [call] = client.method_calls("download_media")
    assert call["message"] is found
    assert "file" not in call  # Telethon then saves into the current folder


def test_download_media_reports_the_path_telethon_wrote(credentials, use_client, tmp_path, capsys):
    folder = make_folder(tmp_path)
    written = str(folder / "photo_2026-12-23_09-30-00.jpg")  # Telethon names files in a folder
    client = install(use_client, {"get_messages": real_message(id=5), "download_media": written})
    assert main(["download-media", CHAT, "5", "--file", str(folder)]) == EXIT_OK
    assert client.method_calls("download_media")[0]["file"] == folder
    assert json.loads(capsys.readouterr().out) == {"path": written}


def test_download_media_writes_to_a_named_file(credentials, use_client, tmp_path, capsys):
    folder = make_folder(tmp_path)
    target = folder / "cat.jpg"
    client = install(use_client, {"get_messages": real_message(id=5), "download_media": str(target)})
    assert main(["download-media", CHAT, "5", "--file", str(target)]) == EXIT_OK
    assert client.method_calls("download_media")[0]["file"] == target
    assert json.loads(capsys.readouterr().out) == {"path": str(target)}


def test_download_media_thumb_zero_is_kept_not_dropped(credentials, use_client, tmp_path, capsys):
    client = install(use_client, {"get_messages": real_message(id=5), "download_media": "/x/thumb.jpg"})
    assert main(["download-media", CHAT, "5", "--thumb", "0"]) == EXIT_OK
    assert client.method_calls("download_media")[0]["thumb"] == 0


def test_download_media_refuses_a_missing_folder_before_connecting(credentials, use_client, tmp_path, capsys):
    client = install(use_client, {"get_messages": real_message(id=5), "download_media": "x"})
    missing = tmp_path / "no-such-folder" / "cat.jpg"
    assert main(["download-media", CHAT, "5", "--file", str(missing)]) == EXIT_USAGE
    assert client.calls == []


def test_download_media_message_not_found_is_a_clear_error(credentials, use_client, capsys):
    client = install(use_client, {"get_messages": None})
    assert main(["download-media", CHAT, "999"]) == EXIT_TELEGRAM
    assert "was not found" in capsys.readouterr().err
    assert client.method_calls("download_media") == []


def test_download_media_with_no_media_is_a_clear_error(credentials, use_client, capsys):
    install(use_client, {"get_messages": real_message(id=5), "download_media": None})
    assert main(["download-media", CHAT, "5"]) == EXIT_TELEGRAM
    assert "has no media" in capsys.readouterr().err


def test_download_media_unknown_chat_is_a_clear_error(credentials, use_client, capsys):
    install(use_client, errors={"get_messages": ValueError('No user has "nobody" as username')})
    assert main(["download-media", "@nobody", "5"]) == EXIT_TELEGRAM
    assert "no chat or user found" in capsys.readouterr().err


def test_download_media_needs_no_yes_because_it_changes_nothing_on_the_account(
    credentials, use_client, capsys
):
    install(use_client, {"get_messages": real_message(id=5), "download_media": "/x/cat.jpg"})
    assert main(["download-media", CHAT, "5"]) == EXIT_OK


def test_download_media_needs_a_login_and_never_prompts(credentials, use_client, capsys):
    client = install(use_client, authorized=False)
    assert main(["download-media", CHAT, "5"]) == EXIT_USAGE
    assert "tg start" in capsys.readouterr().err
    assert client.method_calls("get_messages") == []
