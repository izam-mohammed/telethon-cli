"""Every public TelegramClient method is either a command or listed here with the reason it is not.

tests/test_coverage.py checks that the commands and this table together cover every
public method of the installed Telethon, so nothing is dropped without a reason.
"""

from __future__ import annotations

NOT_APPLICABLE: dict[str, str] = {
    "sign_up": "Telethon refuses it: the method raises ValueError. Use `start` to log in.",
    "sign_in": "`start` already does the whole phone, code and 2FA login in one run. "
    "Telethon keeps the code hash in memory, so the two steps cannot be split across runs.",
    "send_code_request": "Same as sign_in: it only makes sense as the first half of a login "
    "that cannot be split across runs. Use `start`.",
    "conversation": "An interactive Python context for back-and-forth scripts. It has no "
    "one-shot command form.",
    "build_reply_markup": "Builds a button layout for another call and makes no Telegram call. "
    "Buttons are not part of this CLI.",
    "upload_file": "Uploads a file without sending it, and the handle cannot be used by a later "
    "run. Use `send-file`, which uploads and sends in one step.",
    "connect": "Every command connects and disconnects by itself.",
    "disconnect": "Every command disconnects by itself.",
    "is_connected": "Always False once a command has finished. Use `is-user-authorized` to check the session.",
    "set_proxy": "Changes the proxy of a running client, and a one-shot run starts from settings. "
    "A future TG_PROXY setting would do the same job.",
    "takeout": "A takeout session has to span several calls, which a one-shot command cannot do.",
    "end_takeout": "Ends a takeout session. See takeout.",
    "iter_download": "Streams raw file chunks. Use `download-media`, which writes to a path.",
    "download_file": "Takes a raw file location (an ID, an access hash and a file reference). The "
    "CLI never prints those, so no command could build one. Use `download-media`.",
    "add_event_handler": "Registers an in-process callback, so it only matters inside a running "
    "listener. Covered by `run-until-disconnected`.",
    "remove_event_handler": "Removes an in-process callback. Covered by `run-until-disconnected`.",
    "list_event_handlers": "Lists in-process callbacks. Covered by `run-until-disconnected`.",
    "on": "A decorator form of add_event_handler, for Python code only.",
    "catch_up": "Replays updates missed while offline. Available as `run-until-disconnected --catch-up`.",
}
