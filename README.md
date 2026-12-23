<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/banner-light.svg">
    <img src="docs/assets/banner-light.svg" alt="telethon-cli banner: three speech bubbles hung out to dry on a washing line" width="100%">
  </picture>
</p>

# telethon-cli

A command-line interface (`tg`) over Telethon's `TelegramClient` methods, for your own Telegram
account. Results print as JSON on stdout, so scripts and Claude can read them.

- [docs/COMMANDS.md](docs/COMMANDS.md): every command, the Telethon method behind it, its effect and its arguments.
- [docs/command-plan.html](docs/command-plan.html): the same plan as a visual page.
- [CHANGELOG.md](CHANGELOG.md): what changed in each release. The current release is 1.0.0.

Only Telethon is a runtime dependency. The standard library does the rest.

## Status

Every public method of Telethon's `TelegramClient` (62 in the installed version) is accounted for:
43 are commands, and 19 are not applicable as a one-shot command. Each of the 19 has a stated reason
in [docs/COMMANDS.md](docs/COMMANDS.md#not-applicable). A test fails if a method is left out.

Four commands have been checked against a real account: `get-me`, `get-dialogs`, `get-messages` and
`start`. The others are covered by tests with a fake client only. `send-message` has not yet been
sent to a real chat, apart from one test message to a bot.

## Setup

You need Python 3.13 and [uv](https://docs.astral.sh/uv/).

1. Create your own API credentials at [my.telegram.org/apps](https://my.telegram.org/apps). Telegram
   requires each app to use its own `api_id` and `api_hash`.
2. Create your `.env` file from the template, then fill it in:

   ```sh
   cp .env.example .env
   ```

   Put `TG_API_ID` and `TG_API_HASH` in `.env`. Do not paste them into a chat.
3. Log in once, in a terminal of your own:

   ```sh
   uv run tg start
   ```

   It asks for your phone number, the code Telegram sends to your app, and your 2FA password if you
   have one. The session is saved to `~/.config/telethon-cli/account.session`.
4. Check it works:

   ```sh
   uv run tg get-me
   ```

## Usage

```sh
uv run tg get-dialogs --limit 10
uv run tg get-messages me --limit 5
uv run tg iter-messages @someone --limit 20 --search "invoice"
uv run tg send-message me "hello from telethon-cli" --yes
uv run tg send-message @someone "text" --dry-run   # previews, sends nothing
uv run tg run-until-disconnected --chat @someone   # streams new messages, one JSON line each
uv run tg --help
```

Anything that changes the account needs `--yes`, and most of those accept `--dry-run` to print the
call without making it. Commands that send text send it as plain text. Chat arguments accept a
numeric ID, `@username`, a name, or `me` (your Saved Messages). `--limit 0` means all.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | Telegram error, or an unexpected one |
| 2 | Configuration, login or usage error. The message says what to do. |
| 3 | Flood wait. The CLI does not retry. Wait and run it again. |
| 130 | Interrupted with Ctrl-C |

## Logs and privacy

Each run writes a DEBUG log to `~/.local/state/telethon-cli/logs/`. Message text, chat names,
usernames, search words and file paths are logged as lengths only. Secrets, phone numbers and codes
are not logged. The session file gives full access to the account, so keep it private. Delete it
(`rm ~/.config/telethon-cli/account.session`) to log this CLI out.

## Development

```sh
uv run pytest        # the whole suite, against a fake client: nothing contacts Telegram
uv build             # builds the wheel and sdist into dist/
```

`pytest` also measures coverage and fails below 90%. The current figure is shown at the end of
each run.

The `reference/Telethon` folder (git-ignored) is a read-only copy of Telethon's v1 source, used to
check method behaviour. The installed version is the one the code is tested against.

## Layout

```
src/telethon_cli/
  cli.py            argument parsing, exit codes, error mapping
  config.py         settings from .env and the environment
  client.py         opens the Telethon client; only `start` and `qr-login` may prompt for login
  output.py         Telethon objects to JSON-ready values, with secrets and phone numbers removed
  logs.py           stderr and per-run file logging
  errors.py         errors that carry their exit code
  commands/
    spec.py         the declarative engine: one Spec per Telethon method becomes one command
    coverage.py     the methods that are not commands, each with its reason
    auth.py, dialogs.py, messages.py    hand-written commands (the first five)
    group_*.py      the Spec lists, one module per group of methods
tests/              fake client, unit and end-to-end tests, and the coverage check
docs/               COMMANDS.md and command-plan.html
```
