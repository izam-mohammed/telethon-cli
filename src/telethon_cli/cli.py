"""The `tg` command. Results are JSON on stdout. Logs go to stderr and to one file per run.

Exit codes:
  0    success
  1    Telegram error, or an unexpected one
  2    configuration, login, usage or guard error (the message says what to do)
  3    Telegram flood wait: the CLI does not retry, so wait and run it again
  130  interrupted with Ctrl-C
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
from pathlib import Path

from telethon.errors import FloodWaitError, RPCError

from telethon_cli import __version__
from telethon_cli.commands import COMMANDS
from telethon_cli.config import load_settings
from telethon_cli.errors import CliError
from telethon_cli.logs import add_file_log, configure_console, describe_args
from telethon_cli.output import NO_OUTPUT, write_json

log = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_TELEGRAM = 1
EXIT_USAGE = 2  # configuration, login and guard errors carry this code (see errors.py)
EXIT_FLOOD = 3
EXIT_INTERRUPTED = 130

DESCRIPTION = (
    "Command-line interface over Telethon's TelegramClient methods. "
    "Results are JSON on stdout. Logs go to stderr and to a file per run."
)
EPILOG = (
    "exit codes: 0 ok, 1 Telegram or unexpected error, 2 configuration, login or usage error, "
    "3 flood wait (do not retry in a loop), 130 interrupted"
)


def build_parser() -> argparse.ArgumentParser:
    """The top-level parser with one subcommand per entry in COMMANDS."""
    parser = argparse.ArgumentParser(prog="tg", description=DESCRIPTION, epilog=EPILOG)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="path to the .env file (default: ./.env, or $TG_ENV_FILE)",
    )
    verbosity = parser.add_mutually_exclusive_group()
    verbosity.add_argument("--verbose", action="store_true", help="also show DEBUG lines on stderr")
    verbosity.add_argument("--quiet", action="store_true", help="show only warnings and errors on stderr")

    subcommands = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)
    for command in COMMANDS:
        child = subcommands.add_parser(command.name, help=command.summary, description=command.summary)
        command.configure(child)
        child.set_defaults(handler=command.run)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point for the `tg` script. Returns the exit code."""
    os.umask(0o077)  # session and log files are created owner-only
    args = build_parser().parse_args(argv)
    configure_console(verbose=args.verbose, quiet=args.quiet)
    try:
        settings = load_settings(args.env_file)
        log_path = add_file_log(args.command, settings.log_dir)
        log.debug("run %s log=%s", describe_args(args), log_path)
        result = asyncio.run(args.handler(args, settings))
    except FloodWaitError as exc:
        log.error("telegram flood wait: retry after %s seconds. Not retrying.", exc.seconds)
        return EXIT_FLOOD
    except CliError as exc:
        log.error("%s", exc)
        return exc.exit_code
    except RPCError as exc:
        log.error("telegram error: %s: %s", type(exc).__name__, exc)
        return EXIT_TELEGRAM
    except KeyboardInterrupt:
        log.warning("interrupted")
        return EXIT_INTERRUPTED
    except Exception:
        log.exception("unexpected error")
        return EXIT_TELEGRAM

    if result is not NO_OUTPUT:
        write_json(result)
    log.info("done command=%s", args.command)
    return EXIT_OK
