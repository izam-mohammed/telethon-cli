"""Login and session commands: is-user-authorized, log-out, edit-2fa and qr-login.

Telethon methods: TelegramClient.is_user_authorized(), log_out(), edit_2fa() and
qr_login(), with the QRLogin object's url, expires and wait(). sign_in(password=...)
finishes a QR login on an account that has two-step verification.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import sys
from datetime import timezone
from typing import Any

from telethon.errors import CodeInvalidError, PasswordHashInvalidError, SessionPasswordNeededError

from telethon_cli.client import open_client
from telethon_cli.commands.spec import Arg, Spec
from telethon_cli.config import Settings
from telethon_cli.errors import NotLoggedIn, UsageError
from telethon_cli.output import user_dict

log = logging.getLogger(__name__)


def _require_terminal(hint_command: str, purpose: str) -> None:
    """Refuse before connecting when a password or code would have to be typed by hand."""
    if not sys.stdin.isatty():
        raise UsageError(
            f"{purpose} needs a terminal, and this is not one. Run `{hint_command}` in your own terminal."
        )


def _secret(prompt: str) -> str | None:
    """Read a password with getpass. A blank answer means None."""
    return getpass.getpass(prompt) or None


def _recovery_code(code_length: int) -> str:
    """Telethon calls this with the length of the code Telegram emailed to the recovery address."""
    return input(f"Enter the {code_length}-character code Telegram sent to the recovery email: ").strip()


async def _edit_2fa(args: argparse.Namespace, settings: Settings) -> Any:
    # Telethon's edit_2fa() returns False without doing anything when both passwords are None,
    # and ignores the recovery email in that case. So a blank answer to both is refused here.
    _require_terminal("tg edit-2fa --yes", "Changing the two-step verification password")
    async with open_client(settings, login=True, interactive=False) as client:
        current = _secret("Current two-step verification password (press Enter if there is none): ")
        new = _secret("New two-step verification password (press Enter to remove it): ")
        if new is not None:
            again = _secret("Type the new password again to confirm it: ")
            if again != new:
                raise UsageError("the two new passwords do not match. Nothing was changed.")
        if current is None and new is None:
            raise UsageError(
                "nothing to change. Enter the current password to remove it, a new password "
                "to set or change it, or both."
            )

        email: str | None = None
        code_callback = None
        if new is not None:
            email = input("Recovery email for password resets (press Enter to skip): ").strip() or None
            if email is not None:
                code_callback = _recovery_code

        try:
            changed = await client.edit_2fa(
                current_password=current,
                new_password=new,
                hint=args.hint or "",
                email=email,
                email_code_callback=code_callback,
            )
        except PasswordHashInvalidError as exc:
            raise UsageError(
                "Telegram rejected the current two-step verification password. Nothing was changed. "
                "Run `tg edit-2fa --yes` again with the right current password."
            ) from exc
        except CodeInvalidError as exc:
            raise UsageError(
                "Telegram rejected the code sent to the recovery email, so the email was not confirmed. "
                "Check the two-step verification settings in the Telegram app before you try again."
            ) from exc

    removed = new is None
    log.info("edit-2fa done password_removed=%s recovery_email=%s", removed, email is not None)
    return {"ok": bool(changed), "two_step_password": "removed" if removed else "set"}


async def _finish_with_password(client: Any) -> Any:
    """Telegram asked for the two-step verification password after the QR scan."""
    _require_terminal("tg qr-login", "The two-step verification password for this account")
    password = getpass.getpass("Two-step verification password for this account (to finish the login): ")
    if not password:
        raise UsageError("no password was entered, so the login was not finished. Run `tg qr-login` again.")
    try:
        return await client.sign_in(password=password)
    except PasswordHashInvalidError as exc:
        raise UsageError(
            "the two-step verification password is wrong, so the login was not finished. "
            "Run `tg qr-login` again."
        ) from exc


async def _qr_login(args: argparse.Namespace, settings: Settings) -> Any:
    if args.timeout <= 0:
        raise UsageError("--timeout must be a positive number of seconds")
    kwargs: dict[str, Any] = {}
    if args.ignored_ids:
        kwargs["ignored_ids"] = args.ignored_ids

    async with open_client(settings, login=False, interactive=False) as client:
        qr = await client.qr_login(**kwargs)
        expires = qr.expires.astimezone(timezone.utc).strftime("%H:%M:%S UTC")
        # The link is a login secret. It goes to stderr once, and never through the logger.
        print(
            "Scan a QR code made from the link below with the Telegram app, on a device where this "
            f"account is already logged in (or open the link there). It expires at {expires}. "
            f"Waiting up to {args.timeout:g} seconds. Do not share the link.",
            file=sys.stderr,
        )
        print(qr.url, file=sys.stderr, flush=True)
        log.info("qr-login waiting timeout=%s", args.timeout)
        try:
            user = await qr.wait(timeout=args.timeout)
        except asyncio.TimeoutError as exc:
            raise NotLoggedIn(
                f"no scan arrived within {args.timeout:g} seconds (the code expires at {expires}). "
                "Run `tg qr-login` again to get a new code."
            ) from exc
        except SessionPasswordNeededError:
            user = await _finish_with_password(client)

    log.info("qr-login done user_id=%s", user.id)
    return user_dict(user)


SPECS: tuple[Spec, ...] = (
    Spec(
        method="is_user_authorized",
        summary="Print true if the session holds a logged-in account, false if not. Does not fail when there is no login.",
        effect="read",
        login=False,
    ),
    Spec(
        method="log_out",
        summary=(
            "Log this account out of Telegram and delete the local session file. "
            "Run `tg start` or `tg qr-login` to log in again."
        ),
        effect="destructive",
        login=True,
        notes=(
            "Telethon deletes the *.session file after logging out. If Telegram refuses the logout, "
            "it returns false and keeps the session file.",
        ),
    ),
    Spec(
        method="edit_2fa",
        summary=(
            "Set, change or remove the two-step verification password. The passwords are typed in the "
            "terminal and are never given as flags."
        ),
        effect="write",
        login=True,
        args=(
            Arg(
                "hint",
                kind="str",
                help="hint Telegram shows when it asks for the new password (used only with a new password)",
            ),
        ),
        run=_edit_2fa,
        notes=(
            "current_password and new_password are read with getpass, and the new one is asked twice.",
            "A blank current password with a blank new one is refused: Telethon does nothing in that case.",
            "recovery email: asked with input() only when a new password is set. Its confirmation code "
            "is also asked with input(), through email_code_callback.",
            "Telethon's edit_2fa() also takes email_code_callback; the CLI answers it with that prompt.",
        ),
    ),
    Spec(
        method="qr_login",
        summary=(
            "Log in by scanning a QR code made from a link printed to stderr. Scan it in the Telegram app "
            "on a device where this account is already logged in."
        ),
        effect="login",
        login=False,
        args=(
            Arg("timeout", kind="float", default=60.0, help="seconds to wait for the scan (default 60)"),
            Arg(
                "ignored_ids",
                kind="int_list",
                many=True,
                help="IDs of accounts already logged in, so the same account is not logged in twice",
            ),
        ),
        run=_qr_login,
        notes=(
            "The link is printed once, to stderr. It is never logged and never printed to stdout.",
            "With two-step verification on, the password is asked in a terminal after the scan; "
            "without a terminal the command stops with an error.",
        ),
    ),
)
