"""User and entity commands: get-entity, get-input-entity, get-peer-id and is-bot.

Telethon methods: TelegramClient.get_entity, get_input_entity, get_peer_id and is_bot.
Users and chats are printed by output.to_plain, which never includes a phone number and
never prints access hashes.
"""

from telethon_cli.commands.spec import Arg, Spec

SPECS: tuple[Spec, ...] = (
    Spec(
        method="get_entity",
        summary="Look up users, groups or channels. Prints a list, one item per entry.",
        effect="read",
        args=(
            Arg(
                "entity",
                kind="entities",
                required=True,
                many=True,
                help=(
                    "ID, @username or 'me'. A numeric ID must already be known to your session "
                    "(see iter-dialogs)"
                ),
            ),
        ),
    ),
    Spec(
        method="get_input_entity",
        summary="Show the input peer for a chat or user: its type and ID. Access hashes are not printed.",
        effect="read",
        args=(
            Arg(
                "peer",
                kind="entity",
                required=True,
                help="ID, @username, 'me' or a phone number in your contacts",
            ),
        ),
    ),
    Spec(
        method="get_peer_id",
        summary="Show the numeric ID of a chat or user, in the signed bot-API form by default.",
        effect="read",
        args=(
            Arg(
                "peer",
                kind="entity",
                required=True,
                help="ID, @username, 'me' or a phone number in your contacts",
            ),
            Arg(
                "add_mark",
                kind="bool",
                help=(
                    "signed bot-API style, e.g. -100... for channels (default: on). "
                    "--no-add-mark gives the plain positive ID"
                ),
            ),
        ),
    ),
    Spec(
        method="is_bot",
        summary="Say whether the logged-in account is a bot: prints true or false.",
        effect="read",
    ),
)
