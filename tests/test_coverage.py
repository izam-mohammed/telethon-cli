"""Every public TelegramClient method is accounted for: a command, or a listed reason.

These tests read the installed Telethon, so a Telethon upgrade that adds a method fails
here until the method is either implemented or given a reason in NOT_APPLICABLE.
"""

from __future__ import annotations

import inspect

from telethon import TelegramClient

from telethon_cli.commands import COMMANDS, SPEC_MODULES
from telethon_cli.commands.coverage import NOT_APPLICABLE
from telethon_cli.commands.spec import EFFECTS

# The hand-written commands in auth.py, dialogs.py and messages.py, by Telethon method.
HAND_WRITTEN_METHODS = {"start", "get_me", "get_dialogs", "get_messages", "send_message"}


def public_methods() -> set[str]:
    return {
        name
        for name, member in inspect.getmembers(TelegramClient, inspect.isfunction)
        if not name.startswith("_")
    }


def spec_methods() -> set[str]:
    return {spec.method for module in SPEC_MODULES for spec in module.SPECS}


def test_every_public_method_is_a_command_or_has_a_reason():
    covered = HAND_WRITTEN_METHODS | spec_methods() | set(NOT_APPLICABLE)
    missing = public_methods() - covered
    assert not missing, f"Telethon methods with no command and no reason: {sorted(missing)}"


def test_no_method_is_both_a_command_and_not_applicable():
    overlap = (HAND_WRITTEN_METHODS | spec_methods()) & set(NOT_APPLICABLE)
    assert not overlap, f"listed as both a command and not applicable: {sorted(overlap)}"


def test_every_listed_method_exists_on_the_installed_telethon():
    unknown = (spec_methods() | set(NOT_APPLICABLE) | HAND_WRITTEN_METHODS) - public_methods()
    assert not unknown, f"not Telethon methods: {sorted(unknown)}"


def test_every_not_applicable_entry_has_a_real_reason():
    for method, reason in NOT_APPLICABLE.items():
        assert len(reason.strip()) > 20, f"{method}: the reason is too short to be useful"


def test_command_names_are_unique_and_kebab_case():
    names = [command.name for command in COMMANDS]
    assert len(names) == len(set(names))
    for name in names:
        assert name == name.lower() and "_" not in name, name


def test_every_spec_has_a_valid_effect():
    for module in SPEC_MODULES:
        for spec in module.SPECS:
            assert spec.effect in EFFECTS, f"{spec.method}: {spec.effect}"


def test_the_count_matches_the_plan():
    # 62 public methods = 5 hand-written + the spec commands + the not-applicable list.
    assert len(public_methods()) == len(HAND_WRITTEN_METHODS) + len(spec_methods()) + len(NOT_APPLICABLE)
    assert len(COMMANDS) == len(HAND_WRITTEN_METHODS) + len(spec_methods())
