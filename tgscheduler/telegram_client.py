from pathlib import Path

import yaml
from telethon import TelegramClient
from telethon.sessions import StringSession


def load_config() -> dict:
    with open("config.yaml") as f:
        return yaml.safe_load(f)


def get_client(config: dict) -> TelegramClient:
    session_str = Path(config["session_path"]).read_text().strip()
    return TelegramClient(
        StringSession(session_str),
        config["api_id"],
        config["api_hash"],
    )


async def send_message(
    client: TelegramClient,
    target_id: int,
    text: str,
    topic_id: int | None = None,
) -> None:
    entity = await client.get_entity(target_id)
    kwargs = {"reply_to": topic_id} if topic_id else {}
    await client.send_message(entity, text, **kwargs)


async def list_dialogs(client: TelegramClient) -> list[tuple]:
    dialogs = await client.get_dialogs()
    return [(d.id, d.title, type(d.entity).__name__) for d in dialogs]
