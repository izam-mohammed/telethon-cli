"""Shared test helpers: a fake TelegramClient and environment isolation.

No test here contacts Telegram. The fake client records every call so tests can
check what a command asked Telethon to do.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

import pytest

from telethon_cli import client as client_module


class FakeClient:
    """Stands in for telethon.TelegramClient. Only the methods the commands use."""

    def __init__(
        self,
        *,
        authorized: bool = True,
        me: Any = None,
        dialogs: list[Any] | None = None,
        messages: list[Any] | None = None,
        sent: Any = None,
        error: Exception | None = None,
    ) -> None:
        self.authorized = authorized
        self.me = me
        self.dialogs = dialogs or []
        self.messages = messages or []
        self.sent = sent
        self.error = error
        self.connected = False
        self.calls: list[tuple] = []

    async def connect(self) -> None:
        self.connected = True
        self.calls.append(("connect",))

    async def disconnect(self) -> None:
        self.connected = False
        self.calls.append(("disconnect",))

    def is_connected(self) -> bool:
        return self.connected

    async def is_user_authorized(self) -> bool:
        self.calls.append(("is_user_authorized",))
        return self.authorized

    async def start(self) -> None:
        self.calls.append(("start",))
        self.authorized = True

    async def get_me(self, input_peer: bool = False) -> Any:
        self.calls.append(("get_me",))
        return self.me

    async def get_dialogs(self, limit: int | None = None) -> list[Any]:
        self.calls.append(("get_dialogs", limit))
        if self.error:
            raise self.error
        return self.dialogs if limit is None else self.dialogs[:limit]

    async def get_messages(self, entity: Any, limit: int | None = None) -> list[Any]:
        self.calls.append(("get_messages", entity, limit))
        if self.error:
            raise self.error
        return self.messages if limit is None else self.messages[:limit]

    async def send_message(self, entity: Any, message: str, parse_mode: Any = None) -> Any:
        self.calls.append(("send_message", entity, message))
        if self.error:
            raise self.error
        return self.sent


class RecordingClient:
    """A fake TelegramClient for the generic commands.

    Any public method name works. Each call is recorded as (method_name, kwargs) in
    `calls`. Results come from `returns`: a value, or a callable that receives the kwargs.
    Names listed in `errors` raise that exception. Methods named iter_* return an
    async iterator, as Telethon does. Others return an awaitable.
    """

    def __init__(
        self,
        returns: dict[str, Any] | None = None,
        *,
        errors: dict[str, Exception] | None = None,
        authorized: bool = True,
    ) -> None:
        self.returns = returns or {}
        self.errors = errors or {}
        self.authorized = authorized
        self.connected = False
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def method_calls(self, name: str) -> list[dict[str, Any]]:
        """The kwargs of every call to one method, in order."""
        return [kwargs for method, kwargs in self.calls if method == name]

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)

        def call(**kwargs: Any):
            self.calls.append((name, kwargs))
            if name in self.errors:
                raise self.errors[name]
            value = self._value_for(name, kwargs)
            if name.startswith("iter_"):
                return _async_iter(value)
            return _awaitable(value)

        return call

    def _value_for(self, name: str, kwargs: dict[str, Any]) -> Any:
        if name == "connect":
            self.connected = True
            return None
        if name == "disconnect":
            self.connected = False
            return None
        if name == "is_connected":
            return self.connected
        if name == "is_user_authorized":
            return self.authorized
        value = self.returns.get(name)
        return value(kwargs) if callable(value) else value


async def _awaitable(value: Any) -> Any:
    return value


async def _async_iter(value: Any):
    for item in value or []:
        yield item


def make_user(**overrides: Any) -> SimpleNamespace:
    data = {
        "id": 111,
        "username": "example_user",
        "first_name": "Example",
        "last_name": "User",
        "bot": False,
        "phone": "+10000000000",  # present on real objects; must never be printed
    }
    data.update(overrides)
    return SimpleNamespace(**data)


def make_dialog(**overrides: Any) -> SimpleNamespace:
    data = {
        "id": 222,
        "name": "Test Group",
        "is_user": False,
        "is_group": True,
        "is_channel": False,
        "unread_count": 3,
        "pinned": False,
        "archived": False,
    }
    data.update(overrides)
    return SimpleNamespace(**data)


def make_message(**overrides: Any) -> SimpleNamespace:
    data = {
        "id": 333,
        "chat_id": 222,
        "sender_id": 111,
        "date": datetime(2026, 12, 23, 9, 30, tzinfo=timezone.utc),
        "out": True,
        "raw_text": "hello there",
    }
    data.update(overrides)
    return SimpleNamespace(**data)


@pytest.fixture(autouse=True)
def _isolated_environment(tmp_path, monkeypatch):
    """Clear every TG_* variable, point the session and logs into tmp_path, and restore umask."""
    for name in list(os.environ):
        if name.startswith("TG_"):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TG_ENV_FILE", str(tmp_path / "absent.env"))
    monkeypatch.setenv("TG_SESSION", str(tmp_path / "session" / "account"))
    monkeypatch.setenv("TG_LOG_DIR", str(tmp_path / "logs"))
    previous = os.umask(0o022)
    yield
    os.umask(previous)


@pytest.fixture
def credentials(monkeypatch):
    """Fake but well-formed API credentials, so settings load."""
    monkeypatch.setenv("TG_API_ID", "12345")
    monkeypatch.setenv("TG_API_HASH", "0123456789abcdef0123456789abcdef")


@pytest.fixture
def use_client(monkeypatch):
    """Return a function that makes every command use the given fake client."""

    def install(fake: FakeClient) -> FakeClient:
        monkeypatch.setattr(client_module, "make_client", lambda settings: fake)
        return fake

    return install


@pytest.fixture
def forbid_client(monkeypatch):
    """Make any attempt to build a client fail the test. Used for dry-run and guard checks."""

    def boom(settings):
        raise AssertionError("a Telegram client was created but must not be")

    monkeypatch.setattr(client_module, "make_client", boom)
