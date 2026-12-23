"""Registry of every command.

Two kinds of module feed it:
  - hand-written modules (auth, dialogs, messages) with a COMMANDS tuple of Command objects;
  - group_* modules with a SPECS tuple of Spec objects, built into commands by spec.build_command.
"""

from telethon_cli.commands import (
    auth,
    dialogs,
    group_bots,
    group_chats,
    group_dialogs,
    group_events,
    group_files,
    group_login,
    group_messages,
    group_users,
    messages,
)
from telethon_cli.commands.base import Command
from telethon_cli.commands.spec import build_command

SPEC_MODULES = (
    group_login,
    group_users,
    group_dialogs,
    group_messages,
    group_files,
    group_chats,
    group_events,
    group_bots,
)

COMMANDS: tuple[Command, ...] = (
    *auth.COMMANDS,
    *dialogs.COMMANDS,
    *messages.COMMANDS,
    *(build_command(spec) for module in SPEC_MODULES for spec in module.SPECS),
)

__all__ = ["COMMANDS", "Command", "SPEC_MODULES"]
