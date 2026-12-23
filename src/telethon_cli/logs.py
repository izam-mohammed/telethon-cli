"""Logging: one file per run, plus a console handler on stderr.

The file gets DEBUG and up. The console gets INFO and up, DEBUG with --verbose,
or WARNING and up with --quiet. Telethon's own logger passes only warnings and
errors through, to both outputs.

What a run logs about its arguments: numbers and switches are logged as they are.
Strings (message text, chat names, usernames, search words, file names) are logged
as a length only, and lists as a count. Secrets and personal data are not logged at all.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

LOG_FORMAT = "%(asctime)s %(levelname)-5s %(name)s: %(message)s"
DATE_FORMAT = "%Y-%m-%dT%H:%M:%S"
PACKAGE_LOGGER = "telethon_cli"
TELETHON_LOGGER = "telethon"

# Arguments that are secrets or personal data: never logged, not even a length.
SECRET_KEYS = frozenset({"password", "current_password", "new_password", "code", "phone", "email", "hint"})

_formatter = logging.Formatter(LOG_FORMAT, DATE_FORMAT)


def _reset(name: str) -> logging.Logger:
    """Return the named logger with no handlers, so repeated setup never duplicates lines."""
    logger = logging.getLogger(name)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
    return logger


def configure_console(verbose: bool = False, quiet: bool = False) -> None:
    """Attach the stderr handler. Call once at startup, before loading settings."""
    if verbose:
        level = logging.DEBUG
    elif quiet:
        level = logging.WARNING
    else:
        level = logging.INFO
    console = logging.StreamHandler(sys.stderr)
    console.setLevel(level)
    console.setFormatter(_formatter)

    package = _reset(PACKAGE_LOGGER)
    package.setLevel(logging.DEBUG)
    package.addHandler(console)

    telethon = _reset(TELETHON_LOGGER)
    telethon.setLevel(logging.WARNING)
    telethon.addHandler(console)


def add_file_log(command: str, log_dir: Path) -> Path:
    """Start a DEBUG log file for this run, named <command>-<timestamp>.log."""
    log_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = log_dir / f"{command}-{time.strftime('%Y%m%d-%H%M%S')}.log"
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(_formatter)
    logging.getLogger(PACKAGE_LOGGER).addHandler(handler)
    logging.getLogger(TELETHON_LOGGER).addHandler(handler)
    return path


def describe_args(args: argparse.Namespace) -> str:
    """Arguments as key=value pairs for the start-of-run line. See the module docstring."""
    parts = []
    for key, value in vars(args).items():
        if key == "handler":
            continue
        if key in SECRET_KEYS:
            parts.append(f"{key}=<redacted>")
        elif isinstance(value, str):
            parts.append(f"{key}_len={len(value)}")
        elif isinstance(value, Path):
            parts.append(f"{key}=<path>")
        elif isinstance(value, list):
            parts.append(f"{key}_count={len(value)}")
        else:
            parts.append(f"{key}={value!r}")
    return " ".join(parts)
