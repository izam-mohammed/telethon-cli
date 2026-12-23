# telethon-cli commands

This is the command reference for `tg`. Every public method on Telethon's `TelegramClient` (62 in total, from Telethon 1.46.0) is either a command or listed under [not applicable](#not-applicable) with the reason it is not one. **43 commands are implemented**, and 19 methods are not applicable as a one-shot command.

The table rows are generated from the installed Telethon and the command registry, so they match the code. A test (`tests/test_coverage.py`) fails if a Telethon method is left out.

## How method names map to commands

- The command name is the method name in kebab-case: `send_message` becomes `tg send-message`.
- Each required parameter becomes a positional argument, in Telethon's order.
- Each optional parameter becomes a `--flag`. Booleans become `--name` / `--no-name`.
- Chat arguments accept a numeric ID, a `@username`, a name, a phone number or `me`. Numeric text becomes an integer; everything else is passed through as text.
- Limits: `--limit 0` means all. Negative limits are refused.
- Parameters whose type is an object (buttons, formatting entities, input peers, callbacks) are not exposed. Each command lists what it leaves out in its notes.

## Global options

| Option | Meaning |
|---|---|
| `--env-file PATH` | `.env` file to read. Default `./.env`, or `$TG_ENV_FILE`. |
| `--verbose` | Also show DEBUG lines on stderr. |
| `--quiet` | Show only warnings and errors on stderr. |
| `--version` | Print the version and exit. |

## Output, logs and exit codes

- **stdout** carries only the result, as JSON. `run-until-disconnected` is the exception: it streams one JSON object per line. **stderr** carries log lines.
- Every run writes a DEBUG log file: `<log dir>/<command>-<timestamp>.log`. The default log directory is `~/.local/state/telethon-cli/logs`, set with `TG_LOG_DIR`. Free text, names, usernames and file paths are logged as lengths only, and secrets are not logged.
- Exit codes: `0` success, `1` Telegram or unexpected error, `2` configuration, login or usage error, `3` flood wait (the CLI does not retry), `130` interrupted.

## Effects and confirmation

Each command has an effect on the account. Commands marked **write** or **destructive** need `--yes` before they change anything, and accept `--dry-run` to print the call without making it.

| Effect | Meaning | Examples |
|---|---|---|
| read | Reads data, changes nothing | `get-dialogs`, `get-messages`, `download-media` |
| local | Changes only this CLI or the connection | none yet |
| login | Logs in or starts a login | `start`, `qr-login` |
| write | Changes something visible to others or the account | `send-message`, `edit-message`, `pin-message` |
| destructive | Removes data or leaves a chat | `delete-messages`, `delete-dialog`, `kick-participant`, `log-out` |

## Implemented commands in detail

The five commands written first are described here in full. Every other implemented command
is in the tables below, with its effect and its arguments. The code is in `src/telethon_cli/commands/`.
Commands that use the generic engine (`spec.py`) share the same steps: parse, guard, dry run,
connect, one Telethon call, and print.

### start

- **Usage:** `tg start`
- **Telethon call:** `client.connect()`, then `client.start()` if the session is not logged in.
- **Logic:** connect, check `is_user_authorized()`, then ask for the phone, code and 2FA password only on a terminal. Then `get_me()` and print the account.
- **Output:** `{"id", "username", "first_name", "last_name", "is_bot"}`.

### get-me

- **Usage:** `tg get-me`
- **Telethon call:** `client.get_me()`. Telethon returns `None` when not logged in, which becomes an error that says to run `tg start`.

### get-dialogs

- **Usage:** `tg get-dialogs [--limit N]`
- **Telethon call:** `client.get_dialogs(limit=N)`. `--limit 0` means all.
- **Output:** a list of `{"id", "name", "kind", "unread_count", "pinned", "archived"}`.

### get-messages

- **Usage:** `tg get-messages <chat> [--limit N]`
- **Telethon call:** `client.get_messages(entity, limit=N)`, newest first.
- **Output:** a list of `{"id", "chat_id", "sender_id", "date", "outgoing", "text"}`. `text` is the exact characters.

### send-message

- **Usage:** `tg send-message <chat> <text> --yes`, or `--dry-run` to preview.
- **Telethon call:** `client.send_message(entity, text, parse_mode=None)`. `parse_mode=None` sends the characters as they are. Telethon's default would read them as Markdown.
- **Logic:** with `--dry-run`, print the plan and stop, with no connection. Without `--yes`, refuse before connecting. Then send, and log the IDs and the text length, never the text.


## Every public method

One section per group of `TelegramClient` methods. Implemented methods show their command and effect. Not-applicable methods show the reason.

### Login, session and account (12)

| Command | Telethon method | Effect | Usage | Status | Telethon says |
|---|---|---|---|---|---|
| not a command | `connect` | - | - | not applicable | Every command connects and disconnects by itself. |
| not a command | `disconnect` | - | - | not applicable | Every command disconnects by itself. |
| `tg edit-2fa` | `edit_2fa` | write | [+5 options] | implemented | Changes the 2FA settings of the logged in user. |
| not a command | `is_connected` | - | - | not applicable | Always False once a command has finished. Use `is-user-authorized` to check the session. |
| `tg is-user-authorized` | `is_user_authorized` | read | (no arguments) | implemented | Returns True if the user is authorized (logged in). |
| `tg log-out` | `log_out` | destructive | (no arguments) | implemented | Logs out Telegram and deletes the current *.session file. |
| `tg qr-login` | `qr_login` | login | [+1 options] | implemented | Initiates the QR login procedure. |
| not a command | `send_code_request` | - | - | not applicable | Same as sign_in: it only makes sense as the first half of a login that cannot be split across runs. Use `start`. |
| not a command | `set_proxy` | - | - | not applicable | Changes the proxy of a running client, and a one-shot run starts from settings. A future TG_PROXY setting would do the same job. |
| not a command | `sign_in` | - | - | not applicable | `start` already does the whole phone, code and 2FA login in one run. Telethon keeps the code hash in memory, so the two steps cannot be split across runs. |
| not a command | `sign_up` | - | - | not applicable | Telethon refuses it: the method raises ValueError. Use `start` to log in. |
| `tg start` | `start` | login | [+8 options] | implemented | Starts the client (connects and logs in if necessary). |

### Users and entities (5)

| Command | Telethon method | Effect | Usage | Status | Telethon says |
|---|---|---|---|---|---|
| `tg get-entity` | `get_entity` | read | <entity> | implemented | Turns the given entity into a valid Telegram User, Chat or Channel. You can also pass a list or iterable of entities, and they will be efficiently fetched from the network. |
| `tg get-input-entity` | `get_input_entity` | read | <peer> | implemented | Turns the given entity into its input entity version. |
| `tg get-me` | `get_me` | read | [+1 options] | implemented | Gets "me", the current User who is logged in. |
| `tg get-peer-id` | `get_peer_id` | read | <peer> [+1 options] | implemented | Gets the ID for the given entity. |
| `tg is-bot` | `is_bot` | read | (no arguments) | implemented | Return True if the signed-in user is a bot, False otherwise. |

### Chat list (dialogs) (7)

| Command | Telethon method | Effect | Usage | Status | Telethon says |
|---|---|---|---|---|---|
| not a command | `conversation` | - | - | not applicable | An interactive Python context for back-and-forth scripts. It has no one-shot command form. |
| `tg delete-dialog` | `delete_dialog` | destructive | <entity> [+1 options] | implemented | Deletes a dialog (leaves a chat or channel). |
| `tg edit-folder` | `edit_folder` | write | [+3 options] | implemented | Edits the folder used by one or more dialogs to archive them. |
| `tg get-dialogs` | `get_dialogs` | read | [+8 options] | implemented | Same as iter_dialogs(), but returns a TotalList instead. |
| `tg get-drafts` | `get_drafts` | read | [+1 options] | implemented | Same as iter_drafts(), but returns a list instead. |
| `tg iter-dialogs` | `iter_dialogs` | read | [+8 options] | implemented | Iterator over the dialogs (open conversations/subscribed channels). |
| `tg iter-drafts` | `iter_drafts` | read | [+1 options] | implemented | Iterator over draft messages. |

### Messages (9)

| Command | Telethon method | Effect | Usage | Status | Telethon says |
|---|---|---|---|---|---|
| `tg delete-messages` | `delete_messages` | destructive | <entity> <message_ids> [+1 options] | implemented | Deletes the given messages, optionally "for everyone". |
| `tg edit-message` | `edit_message` | write | <entity> [+12 options] | implemented | Edits the given message to change its text or media. |
| `tg forward-messages` | `forward_messages` | write | <entity> <messages> [+19 options] | implemented | Forwards the given messages to the specified entity. |
| `tg get-messages` | `get_messages` | read | <entity> [+14 options] | implemented | Same as iter_messages(), but returns a TotalList instead. |
| `tg iter-messages` | `iter_messages` | read | <entity> [+14 options] | implemented | Iterator over the messages for the given chat. |
| `tg pin-message` | `pin_message` | write | <entity> <message> [+2 options] | implemented | Pins a message in a chat. |
| `tg send-message` | `send_message` | write | <entity> [+27 options] | implemented | Sends a message to the specified user, chat or channel. |
| `tg send-read-acknowledge` | `send_read_acknowledge` | write | <entity> [+4 options] | implemented | Marks messages as read and optionally clears mentions. |
| `tg unpin-message` | `unpin_message` | write | <entity> [+2 options] | implemented | Unpins a message in a chat. |

### Files and media (6)

| Command | Telethon method | Effect | Usage | Status | Telethon says |
|---|---|---|---|---|---|
| not a command | `download_file` | - | - | not applicable | Takes a raw file location (an ID, an access hash and a file reference). The CLI never prints those, so no command could build one. Use `download-media`. |
| `tg download-media` | `download_media` | read | <message> [+3 options] | implemented | Downloads the given media from a message object. |
| `tg download-profile-photo` | `download_profile_photo` | read | <entity> [+2 options] | implemented | Downloads the profile photo from the given user, chat or channel. |
| not a command | `iter_download` | - | - | not applicable | Streams raw file chunks. Use `download-media`, which writes to a path. |
| `tg send-file` | `send_file` | write | <entity> <file> [+24 options] | implemented | Sends message with the given file to the specified entity. |
| not a command | `upload_file` | - | - | not applicable | Uploads a file without sending it, and the handle cannot be used by a later run. Use `send-file`, which uploads and sends in one step. |

### Chats, members and admin (12)

| Command | Telethon method | Effect | Usage | Status | Telethon says |
|---|---|---|---|---|---|
| `tg action` | `action` | write | <entity> <action> [+2 options] | implemented | Returns a context-manager object to represent a "chat action". |
| `tg edit-admin` | `edit_admin` | write | <entity> <user> [+12 options] | implemented | Edits admin permissions for someone in a chat. |
| `tg edit-permissions` | `edit_permissions` | write | <entity> [+14 options] | implemented | Edits user restrictions in a chat. |
| `tg get-admin-log` | `get_admin_log` | read | <entity> [+20 options] | implemented | Same as iter_admin_log(), but returns a list instead. |
| `tg get-participants` | `get_participants` | read | <entity> [+4 options] | implemented | Same as iter_participants(), but returns a TotalList instead. |
| `tg get-permissions` | `get_permissions` | read | <entity> [+1 options] | implemented | Fetches the permissions of a user in a specific chat or channel or get Default Restricted Rights of Chat or Channel. |
| `tg get-profile-photos` | `get_profile_photos` | read | <entity> [+3 options] | implemented | Same as iter_profile_photos(), but returns a TotalList instead. |
| `tg get-stats` | `get_stats` | read | <entity> [+1 options] | implemented | Retrieves statistics from the given megagroup or broadcast channel. |
| `tg iter-admin-log` | `iter_admin_log` | read | <entity> [+20 options] | implemented | Iterator over the admin log for the specified channel. |
| `tg iter-participants` | `iter_participants` | read | <entity> [+4 options] | implemented | Iterator over the participants belonging to the specified chat. |
| `tg iter-profile-photos` | `iter_profile_photos` | read | <entity> [+3 options] | implemented | Iterator over a user's profile photos or a chat's photos. |
| `tg kick-participant` | `kick_participant` | destructive | <entity> <user> | implemented | Kicks a user from a chat. |

### Updates and event handlers (7)

| Command | Telethon method | Effect | Usage | Status | Telethon says |
|---|---|---|---|---|---|
| not a command | `add_event_handler` | - | - | not applicable | Registers an in-process callback, so it only matters inside a running listener. Covered by `run-until-disconnected`. |
| not a command | `catch_up` | - | - | not applicable | Replays updates missed while offline. Available as `run-until-disconnected --catch-up`. |
| not a command | `list_event_handlers` | - | - | not applicable | Lists in-process callbacks. Covered by `run-until-disconnected`. |
| not a command | `on` | - | - | not applicable | A decorator form of add_event_handler, for Python code only. |
| not a command | `remove_event_handler` | - | - | not applicable | Removes an in-process callback. Covered by `run-until-disconnected`. |
| `tg run-until-disconnected` | `run_until_disconnected` | read | (no arguments) | implemented | Runs the event loop until the library is disconnected. |
| `tg set-receive-updates` | `set_receive_updates` | write | <receive_updates> | implemented | Change the value of receive_updates. |

### Bots, inline queries and buttons (2)

| Command | Telethon method | Effect | Usage | Status | Telethon says |
|---|---|---|---|---|---|
| not a command | `build_reply_markup` | - | - | not applicable | Builds a button layout for another call and makes no Telegram call. Buttons are not part of this CLI. |
| `tg inline-query` | `inline_query` | read | <bot> <query> [+3 options] | implemented | Makes an inline query to the specified bot (@vote New Poll). |

### Account sessions (takeout) (2)

| Command | Telethon method | Effect | Usage | Status | Telethon says |
|---|---|---|---|---|---|
| not a command | `end_takeout` | - | - | not applicable | Ends a takeout session. See takeout. |
| not a command | `takeout` | - | - | not applicable | A takeout session has to span several calls, which a one-shot command cannot do. |

## Not applicable

These Telethon methods have no one-shot command form. Each has a reason. Where a command covers the same need, the reason says which one.

| Telethon method | Reason |
|---|---|
| `connect` | Every command connects and disconnects by itself. |
| `disconnect` | Every command disconnects by itself. |
| `is_connected` | Always False once a command has finished. Use `is-user-authorized` to check the session. |
| `send_code_request` | Same as sign_in: it only makes sense as the first half of a login that cannot be split across runs. Use `start`. |
| `set_proxy` | Changes the proxy of a running client, and a one-shot run starts from settings. A future TG_PROXY setting would do the same job. |
| `sign_in` | `start` already does the whole phone, code and 2FA login in one run. Telethon keeps the code hash in memory, so the two steps cannot be split across runs. |
| `sign_up` | Telethon refuses it: the method raises ValueError. Use `start` to log in. |
| `conversation` | An interactive Python context for back-and-forth scripts. It has no one-shot command form. |
| `download_file` | Takes a raw file location (an ID, an access hash and a file reference). The CLI never prints those, so no command could build one. Use `download-media`. |
| `iter_download` | Streams raw file chunks. Use `download-media`, which writes to a path. |
| `upload_file` | Uploads a file without sending it, and the handle cannot be used by a later run. Use `send-file`, which uploads and sends in one step. |
| `add_event_handler` | Registers an in-process callback, so it only matters inside a running listener. Covered by `run-until-disconnected`. |
| `catch_up` | Replays updates missed while offline. Available as `run-until-disconnected --catch-up`. |
| `list_event_handlers` | Lists in-process callbacks. Covered by `run-until-disconnected`. |
| `on` | A decorator form of add_event_handler, for Python code only. |
| `remove_event_handler` | Removes an in-process callback. Covered by `run-until-disconnected`. |
| `build_reply_markup` | Builds a button layout for another call and makes no Telegram call. Buttons are not part of this CLI. |
| `end_takeout` | Ends a takeout session. See takeout. |
| `takeout` | A takeout session has to span several calls, which a one-shot command cannot do. |

## Not included in this version

- **Raw API requests** (`client(request)` with classes from `telethon.tl.functions`). These are the whole Telegram API. They need peer types and bot or user rules handled, so they would be a separate, allowlisted command.
- **Attributes and properties** of the client, such as `disconnected` or `loop`. They are state, not commands.
- **Bot-token login.** This CLI is for a personal account only.
