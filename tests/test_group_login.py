"""Login commands against a fake client: what each one asks Telethon for, what it prints, and how
passwords, codes and the QR link are handled. No test contacts Telegram, and none reads or writes
a session file, .env file or config folder."""

from __future__ import annotations

import asyncio
import builtins
import getpass
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from telethon.errors import CodeInvalidError, PasswordHashInvalidError, SessionPasswordNeededError

from telethon_cli.cli import EXIT_OK, EXIT_USAGE, main
from telethon_cli.commands import COMMANDS
from telethon_cli.commands import group_login
from tests.conftest import RecordingClient, make_user

COMMAND = {command.name: command for command in COMMANDS}
SPEC = {spec.method: spec for spec in group_login.SPECS}


class Answers:
    """Stands in for getpass.getpass or input(). Returns the answers in order and records each prompt."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    def __call__(self, prompt: str = "") -> str:
        self.prompts.append(prompt)
        if not self.answers:
            raise AssertionError(f"unexpected prompt: {prompt!r}")
        return self.answers.pop(0)


class FakeQRLogin:
    """Stands in for telethon.tl.custom.qrlogin.QRLogin. wait() raises `error` when one is given."""

    def __init__(self, *, user=None, error=None) -> None:
        self.url = "tg://login?token=TOKEN-FOR-TESTS"
        self.expires = datetime(2026, 12, 23, 10, 0, 30, tzinfo=timezone.utc)
        self.user = user
        self.error = error
        self.timeouts: list = []

    async def wait(self, timeout=None):
        self.timeouts.append(timeout)
        if self.error is not None:
            raise self.error
        return self.user


def set_tty(monkeypatch, is_terminal: bool) -> None:
    """Pretend stdin is (or is not) a terminal, as group_login checks it."""
    monkeypatch.setattr(
        "telethon_cli.commands.group_login.sys.stdin", SimpleNamespace(isatty=lambda: is_terminal)
    )


def use_answers(monkeypatch, *secrets: str, typed: tuple[str, ...] = ()) -> tuple[Answers, Answers]:
    """Script getpass (secrets) and input() (typed answers). Returns both prompt recorders."""
    secret_answers = Answers(*secrets)
    typed_answers = Answers(*typed)
    monkeypatch.setattr(getpass, "getpass", secret_answers)
    monkeypatch.setattr(builtins, "input", typed_answers)
    return secret_answers, typed_answers


def forbid_prompts(monkeypatch) -> None:
    """Fail the test if anything asks for a password or a code."""

    def boom(prompt: str = ""):
        raise AssertionError(f"no prompt may appear here, but one was shown: {prompt!r}")

    monkeypatch.setattr(getpass, "getpass", boom)
    monkeypatch.setattr(builtins, "input", boom)


def log_text(tmp_path, command: str) -> str:
    """Every debug log file written by one command in this test."""
    return "".join(path.read_text(encoding="utf-8") for path in (tmp_path / "logs").glob(f"{command}-*.log"))


# --- registration ---------------------------------------------------------

@pytest.mark.parametrize("name", ["is-user-authorized", "log-out", "edit-2fa", "qr-login"])
def test_login_command_is_registered(name):
    assert name in COMMAND


def test_login_specs_have_the_planned_effects_and_login_flags():
    assert (SPEC["is_user_authorized"].effect, SPEC["is_user_authorized"].login) == ("read", False)
    assert (SPEC["log_out"].effect, SPEC["log_out"].login) == ("destructive", True)
    assert (SPEC["edit_2fa"].effect, SPEC["edit_2fa"].login) == ("write", True)
    assert (SPEC["qr_login"].effect, SPEC["qr_login"].login) == ("login", False)


# --- is-user-authorized ---------------------------------------------------

def test_is_user_authorized_prints_true_for_a_logged_in_session(credentials, use_client, capsys):
    fake = use_client(RecordingClient(authorized=True))
    assert main(["is-user-authorized"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) is True
    assert fake.method_calls("is_user_authorized") == [{}]


def test_is_user_authorized_does_not_fail_without_a_session(credentials, use_client, capsys):
    fake = use_client(RecordingClient(authorized=False))
    assert main(["is-user-authorized"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) is False
    assert fake.method_calls("is_user_authorized") == [{}]  # asked once, by the command itself


def test_is_user_authorized_takes_no_dry_run_or_yes(credentials, use_client):
    use_client(RecordingClient())
    for extra in ("--dry-run", "--yes"):
        with pytest.raises(SystemExit) as excinfo:
            main(["is-user-authorized", extra])
        assert excinfo.value.code == EXIT_USAGE


# --- log-out --------------------------------------------------------------

def test_log_out_without_yes_is_refused_before_any_connection(credentials, use_client, capsys):
    fake = use_client(RecordingClient())
    assert main(["log-out"]) == EXIT_USAGE
    assert "--yes" in capsys.readouterr().err
    assert fake.calls == []


def test_log_out_dry_run_prints_the_plan_and_creates_no_client(credentials, forbid_client, capsys):
    assert main(["log-out", "--dry-run"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {
        "dry_run": True,
        "method": "log_out",
        "effect": "destructive",
        "arguments": {},
    }


def test_log_out_with_yes_logs_out_and_prints_the_result(credentials, use_client, capsys):
    fake = use_client(RecordingClient(returns={"log_out": True}))
    assert main(["log-out", "--yes"]) == EXIT_OK
    assert fake.method_calls("log_out") == [{}]
    assert json.loads(capsys.readouterr().out) is True


def test_log_out_refuses_when_not_logged_in(credentials, use_client, capsys):
    fake = use_client(RecordingClient(authorized=False))
    assert main(["log-out", "--yes"]) == EXIT_USAGE
    assert fake.method_calls("log_out") == []
    assert "tg start" in capsys.readouterr().err


def test_log_out_help_says_the_session_file_is_deleted(credentials, capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["log-out", "--help"])
    assert excinfo.value.code == EXIT_OK
    assert "session file" in " ".join(capsys.readouterr().out.split())


# --- edit-2fa -------------------------------------------------------------

def test_edit_2fa_has_no_password_flags(credentials, use_client):
    use_client(RecordingClient())
    for flag in ("--current-password", "--new-password", "--email"):
        with pytest.raises(SystemExit) as excinfo:
            main(["edit-2fa", flag, "x", "--yes"])
        assert excinfo.value.code == EXIT_USAGE


def test_edit_2fa_without_yes_is_refused_before_any_connection(credentials, use_client, monkeypatch, capsys):
    fake = use_client(RecordingClient())
    set_tty(monkeypatch, True)
    forbid_prompts(monkeypatch)
    assert main(["edit-2fa"]) == EXIT_USAGE
    assert "--yes" in capsys.readouterr().err
    assert fake.calls == []


def test_edit_2fa_dry_run_shows_the_hint_and_never_asks_for_passwords(credentials, forbid_client, monkeypatch, capsys):
    forbid_prompts(monkeypatch)
    assert main(["edit-2fa", "--dry-run", "--hint", "pet name"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {
        "dry_run": True,
        "method": "edit_2fa",
        "effect": "write",
        "arguments": {"hint": "pet name"},
    }


def test_edit_2fa_refuses_without_a_terminal_before_connecting(credentials, forbid_client, monkeypatch, capsys):
    set_tty(monkeypatch, False)
    forbid_prompts(monkeypatch)
    assert main(["edit-2fa", "--yes"]) == EXIT_USAGE
    assert "needs a terminal" in capsys.readouterr().err


def test_edit_2fa_sets_a_password_when_the_account_has_none(credentials, use_client, monkeypatch, capsys, tmp_path):
    fake = use_client(RecordingClient(returns={"edit_2fa": True}))
    set_tty(monkeypatch, True)
    secrets, typed = use_answers(monkeypatch, "", "fresh secret", "fresh secret", typed=("",))
    assert main(["edit-2fa", "--yes"]) == EXIT_OK

    assert fake.method_calls("edit_2fa") == [
        {
            "current_password": None,
            "new_password": "fresh secret",
            "hint": "",
            "email": None,
            "email_code_callback": None,
        }
    ]
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {"ok": True, "two_step_password": "set"}
    assert "fresh secret" not in captured.out + captured.err
    assert "fresh secret" not in log_text(tmp_path, "edit-2fa")
    assert "current two-step verification password" in secrets.prompts[0].lower()
    assert "new two-step verification password" in secrets.prompts[1].lower()
    assert "again" in secrets.prompts[2].lower()
    assert "recovery email" in typed.prompts[0].lower()


def test_edit_2fa_changes_the_password_with_the_current_one(credentials, use_client, monkeypatch, capsys):
    fake = use_client(RecordingClient(returns={"edit_2fa": True}))
    set_tty(monkeypatch, True)
    use_answers(monkeypatch, "old secret", "new secret", "new secret", typed=("",))
    assert main(["edit-2fa", "--yes"]) == EXIT_OK
    kwargs = fake.method_calls("edit_2fa")[0]
    assert kwargs["current_password"] == "old secret"
    assert kwargs["new_password"] == "new secret"
    assert json.loads(capsys.readouterr().out)["two_step_password"] == "set"


def test_edit_2fa_removes_the_password_when_only_the_current_one_is_given(credentials, use_client, monkeypatch, capsys):
    fake = use_client(RecordingClient(returns={"edit_2fa": True}))
    set_tty(monkeypatch, True)
    _, typed = use_answers(monkeypatch, "old secret", "")
    assert main(["edit-2fa", "--yes"]) == EXIT_OK
    kwargs = fake.method_calls("edit_2fa")[0]
    assert kwargs["current_password"] == "old secret"
    assert kwargs["new_password"] is None
    assert kwargs["email"] is None
    assert json.loads(capsys.readouterr().out) == {"ok": True, "two_step_password": "removed"}
    assert typed.prompts == []  # no recovery email question when no new password is set


def test_edit_2fa_refuses_when_both_passwords_are_blank(credentials, use_client, monkeypatch, capsys):
    fake = use_client(RecordingClient())
    set_tty(monkeypatch, True)
    use_answers(monkeypatch, "", "")
    assert main(["edit-2fa", "--yes"]) == EXIT_USAGE
    assert "nothing to change" in capsys.readouterr().err
    assert fake.method_calls("edit_2fa") == []


def test_edit_2fa_refuses_mismatched_new_passwords(credentials, use_client, monkeypatch, capsys):
    fake = use_client(RecordingClient())
    set_tty(monkeypatch, True)
    use_answers(monkeypatch, "", "one", "two")
    assert main(["edit-2fa", "--yes"]) == EXIT_USAGE
    assert "do not match" in capsys.readouterr().err
    assert fake.method_calls("edit_2fa") == []


def test_edit_2fa_reports_a_wrong_current_password_as_a_clear_error(credentials, use_client, monkeypatch, capsys):
    use_client(RecordingClient(errors={"edit_2fa": PasswordHashInvalidError(request=None)}))
    set_tty(monkeypatch, True)
    use_answers(monkeypatch, "hunter2", "new secret", "new secret", typed=("",))
    assert main(["edit-2fa", "--yes"]) == EXIT_USAGE
    captured = capsys.readouterr()
    assert "rejected the current two-step verification password" in captured.err
    assert "Nothing was changed" in captured.err
    assert "hunter2" not in captured.err + captured.out
    assert "Traceback" not in captured.err


def test_edit_2fa_answers_the_recovery_email_code_with_a_prompt(credentials, use_client, monkeypatch, capsys, tmp_path):
    codes_sent: list[str] = []

    def confirm_recovery_email(kwargs: dict) -> bool:
        """Acts as Telethon does when the recovery email needs a code: it asks the callback."""
        codes_sent.append(kwargs["email_code_callback"](6))
        return True

    fake = use_client(RecordingClient(returns={"edit_2fa": confirm_recovery_email}))
    set_tty(monkeypatch, True)
    _, typed = use_answers(
        monkeypatch, "", "fresh secret", "fresh secret", typed=("owner@example.com", "123456")
    )
    assert main(["edit-2fa", "--yes"]) == EXIT_OK

    assert fake.method_calls("edit_2fa")[0]["email"] == "owner@example.com"
    assert codes_sent == ["123456"]
    assert "recovery email" in typed.prompts[0].lower()
    assert "6-character" in typed.prompts[1]
    captured = capsys.readouterr()
    assert "owner@example.com" not in captured.out + captured.err
    assert "123456" not in captured.out + captured.err
    assert "owner@example.com" not in log_text(tmp_path, "edit-2fa")


def test_edit_2fa_reports_a_rejected_recovery_code(credentials, use_client, monkeypatch, capsys):
    def reject_code(kwargs: dict):
        kwargs["email_code_callback"](6)
        raise CodeInvalidError(request=None)

    use_client(RecordingClient(returns={"edit_2fa": reject_code}))
    set_tty(monkeypatch, True)
    use_answers(monkeypatch, "", "fresh secret", "fresh secret", typed=("owner@example.com", "000000"))
    assert main(["edit-2fa", "--yes"]) == EXIT_USAGE
    captured = capsys.readouterr()
    assert "recovery email" in captured.err
    assert "Traceback" not in captured.err


def test_edit_2fa_refuses_before_any_prompt_when_not_logged_in(credentials, use_client, monkeypatch, capsys):
    fake = use_client(RecordingClient(authorized=False))
    set_tty(monkeypatch, True)
    forbid_prompts(monkeypatch)
    assert main(["edit-2fa", "--yes"]) == EXIT_USAGE
    assert fake.method_calls("edit_2fa") == []
    assert "tg start" in capsys.readouterr().err


# --- qr-login -------------------------------------------------------------

def test_qr_login_prints_the_user_without_a_phone_and_asks_nothing(credentials, use_client, monkeypatch, capsys):
    qr = FakeQRLogin(user=make_user())
    fake = use_client(RecordingClient(returns={"qr_login": qr}))
    forbid_prompts(monkeypatch)
    assert main(["qr-login"]) == EXIT_OK

    out = capsys.readouterr().out
    assert json.loads(out) == {
        "id": 111,
        "username": "example_user",
        "first_name": "Example",
        "last_name": "User",
        "is_bot": False,
    }
    assert "+10000000000" not in out
    assert fake.method_calls("qr_login") == [{}]
    assert qr.timeouts == [60.0]
    assert fake.method_calls("is_user_authorized") == []  # there is no login yet to check


def test_qr_login_prints_the_link_once_to_stderr_and_never_to_stdout_or_the_log(
    credentials, use_client, capsys, tmp_path
):
    qr = FakeQRLogin(user=make_user())
    use_client(RecordingClient(returns={"qr_login": qr}))
    assert main(["qr-login"]) == EXIT_OK

    captured = capsys.readouterr()
    assert captured.err.count(qr.url) == 1
    assert qr.url not in captured.out
    assert qr.url not in log_text(tmp_path, "qr-login")
    assert "Telegram app" in captured.err
    assert "10:00:30 UTC" in captured.err
    assert "Do not share the link" in captured.err


def test_qr_login_takes_a_timeout_and_ignored_ids(credentials, use_client):
    qr = FakeQRLogin(user=make_user())
    fake = use_client(RecordingClient(returns={"qr_login": qr}))
    assert main(["qr-login", "--timeout", "5.5", "--ignored-ids", "111", "222"]) == EXIT_OK
    assert fake.method_calls("qr_login") == [{"ignored_ids": [111, 222]}]
    assert qr.timeouts == [5.5]


def test_qr_login_refuses_a_zero_timeout_before_connecting(credentials, use_client, capsys):
    fake = use_client(RecordingClient())
    assert main(["qr-login", "--timeout", "0"]) == EXIT_USAGE
    assert "positive" in capsys.readouterr().err
    assert fake.calls == []


def test_qr_login_timeout_is_a_clear_error_that_says_how_to_retry(credentials, use_client, capsys):
    use_client(RecordingClient(returns={"qr_login": FakeQRLogin(error=asyncio.TimeoutError())}))
    assert main(["qr-login", "--timeout", "3"]) == EXIT_USAGE
    captured = capsys.readouterr()
    assert "no scan arrived within 3 seconds" in captured.err
    assert "tg qr-login" in captured.err
    assert "Traceback" not in captured.err


def test_qr_login_needs_a_terminal_for_the_two_step_password(credentials, use_client, monkeypatch, capsys):
    fake = use_client(
        RecordingClient(returns={"qr_login": FakeQRLogin(error=SessionPasswordNeededError(request=None))})
    )
    set_tty(monkeypatch, False)
    forbid_prompts(monkeypatch)
    assert main(["qr-login"]) == EXIT_USAGE
    assert "needs a terminal" in capsys.readouterr().err
    assert fake.method_calls("sign_in") == []


def test_qr_login_asks_for_the_two_step_password_in_a_terminal_and_signs_in(
    credentials, use_client, monkeypatch, capsys, tmp_path
):
    fake = use_client(
        RecordingClient(
            returns={
                "qr_login": FakeQRLogin(error=SessionPasswordNeededError(request=None)),
                "sign_in": make_user(id=111),
            }
        )
    )
    set_tty(monkeypatch, True)
    secrets, _ = use_answers(monkeypatch, "correct horse battery")
    assert main(["qr-login"]) == EXIT_OK

    assert fake.method_calls("sign_in") == [{"password": "correct horse battery"}]
    assert "two-step verification" in secrets.prompts[0].lower()
    captured = capsys.readouterr()
    assert json.loads(captured.out)["id"] == 111
    assert "correct horse battery" not in captured.out + captured.err
    assert "correct horse battery" not in log_text(tmp_path, "qr-login")


def test_qr_login_refuses_an_empty_two_step_password(credentials, use_client, monkeypatch, capsys):
    fake = use_client(
        RecordingClient(returns={"qr_login": FakeQRLogin(error=SessionPasswordNeededError(request=None))})
    )
    set_tty(monkeypatch, True)
    use_answers(monkeypatch, "")
    assert main(["qr-login"]) == EXIT_USAGE
    assert "no password was entered" in capsys.readouterr().err
    assert fake.method_calls("sign_in") == []


def test_qr_login_reports_a_wrong_two_step_password_clearly(credentials, use_client, monkeypatch, capsys):
    use_client(
        RecordingClient(
            returns={"qr_login": FakeQRLogin(error=SessionPasswordNeededError(request=None))},
            errors={"sign_in": PasswordHashInvalidError(request=None)},
        )
    )
    set_tty(monkeypatch, True)
    use_answers(monkeypatch, "hunter2")
    assert main(["qr-login"]) == EXIT_USAGE
    captured = capsys.readouterr()
    assert "password is wrong" in captured.err
    assert "hunter2" not in captured.err + captured.out
    assert "Traceback" not in captured.err


def test_qr_login_takes_no_password_flag_and_no_dry_run(credentials, use_client):
    use_client(RecordingClient())
    for argv in (["qr-login", "--password", "x"], ["qr-login", "--dry-run"]):
        with pytest.raises(SystemExit) as excinfo:
            main(argv)
        assert excinfo.value.code == EXIT_USAGE
