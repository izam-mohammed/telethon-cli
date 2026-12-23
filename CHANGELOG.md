# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.0.0] - 23/12/2026

The first stable release: a command-line interface, `tg`, for your own Telegram account,
built on Telethon 1.46.

### Added

- `tg`, a command-line interface over Telethon's `TelegramClient` methods. It prints JSON on
  stdout and keeps logs on stderr and in one file per run.
- 43 commands, covering 43 of the 62 public `TelegramClient` methods. The other 19 are listed in
  `docs/COMMANDS.md`, each with the reason it is not a one-shot command.
- Read commands: `get-dialogs`, `get-messages`, `iter-messages` (with search), `get-entity`,
  `get-drafts`, `get-participants`, `get-admin-log`, `get-stats`, `inline-query` and others.
- Write commands: `send-message` (plain text), `edit-message`, `forward-messages`, `pin-message`,
  `send-file`, `send-read-acknowledge`, `edit-folder` and others.
- Destructive commands: `delete-messages`, `delete-dialog`, `kick-participant` and `log-out`.
- `run-until-disconnected`, a listener that streams each new message as one JSON line.
- A safety guard: write and destructive commands need `--yes`, and `--dry-run` prints the call
  without connecting. Passwords and codes are read only from a terminal, never from a flag.
- Telegram's own limits are respected: a flood wait exits with code 3 and is not retried.
- A test suite of 395 tests against a fake client, at 99% statement coverage. The coverage
  threshold is 90%.

### Fixed before release

- An unknown chat or username gives one clear line and exit code 1, not a traceback.
- `send-message` sends its text as typed. Telethon reads Markdown by default; the CLI turns that off.
- Boolean options build the command parser, and negative limits are refused before any call.

### Tested

- Live, against a real account: `start`, `get-me`, `get-dialogs`, `get-messages`, and one test
  message to a bot.
- All other commands are tested with a fake client only.

[Unreleased]: https://github.com/izam-mohammed/telethon-cli/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/izam-mohammed/telethon-cli/releases/tag/v1.0.0
