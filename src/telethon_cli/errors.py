"""Errors the CLI raises itself. Each one carries the exit code it returns.

Telethon's own errors (RPCError and its subclasses) are mapped in cli.py.
"""


class CliError(Exception):
    """An error the user can act on. The message says what to do next."""

    exit_code = 1


class UsageError(CliError):
    """A bad argument value, such as a negative --limit."""

    exit_code = 2


class ConfigError(CliError):
    """A required setting is missing or malformed."""

    exit_code = 2


class NotLoggedIn(CliError):
    """The session file holds no logged-in account."""

    exit_code = 2


class GuardError(CliError):
    """A write was requested without the flag that confirms it."""

    exit_code = 2


class ChatNotFound(CliError):
    """Telethon could not resolve a chat, user or @username to an entity."""

    exit_code = 1


def chat_not_found(chat: object) -> ChatNotFound:
    """The error for entities Telethon could not resolve. Pass one value, or a list when a
    command has several chats and it is not known which one failed."""
    if isinstance(chat, (list, tuple)):
        shown = ", ".join(repr(item) for item in chat)
    else:
        shown = repr(chat)
    return ChatNotFound(
        f"no chat or user found for {shown}. Use a numeric ID, an existing @username, or 'me'."
    )
