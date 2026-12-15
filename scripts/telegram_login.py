"""Inicia sesión en Telegram una vez, para que el bot escuche los canales de señales.

Uso, desde la raíz: backend\\.venv\\Scripts\\python.exe scripts\\telegram_login.py

Pide el teléfono (con el prefijo del país), el código que llega a la aplicación de Telegram y, si la hay, la contraseña
de la verificación en dos pasos. Se escriben solo aquí: no se guardan. Lo que se guarda es la sesión, que da acceso a la
cuenta: no la compartas. Después busca los canales y guarda sus últimos mensajes, con los que se calcula su perfil.
"""

import asyncio
import sys
from typing import Any

from app.assembly import data_paths
from app.core.config import Settings, get_settings
from app.repositories.files import write_json
from app.repositories.telegram_client import find_channels, missing_channels
from app.repositories.telegram_messages import ExportedMessage

MESSAGES_PER_CHANNEL = 300


async def read_messages(client: Any, channels: dict[int, str]) -> list[ExportedMessage]:
    return [
        {
            "canal": title,
            "id": message.id,
            "fecha": message.date.isoformat(),
            "editado": message.edit_date.isoformat() if message.edit_date else None,
            "texto": message.message,
        }
        for chat_id, title in channels.items()
        async for message in client.iter_messages(chat_id, limit=MESSAGES_PER_CHANNEL)
        if message.message
    ]


async def login(client: Any, settings: Settings) -> None:
    """`client`: el de Telethon, sin conectar."""
    await client.start()
    try:
        channels = await find_channels(client, settings.telegram_channels)
        print("\nSesión iniciada. Canales encontrados:")
        for title in channels.values():
            print(f"  {title}")
        for name in missing_channels(settings.telegram_channels, channels.values()):
            print(f"  Falta «{name}»: revisa TELEGRAM_CHANNELS en backend/.env")
        messages = await read_messages(client, channels)
        path = data_paths(settings).telegram_messages
        write_json(path, messages, ensure_ascii=False)
        print(f"\n{len(messages)} mensajes guardados en {path}")
    finally:
        await client.disconnect()


def main() -> int:
    settings = get_settings()
    if not settings.telegram_api_id or not settings.telegram_api_hash:
        print("Faltan TELEGRAM_API_ID y TELEGRAM_API_HASH en backend/.env")
        return 1
    from telethon import TelegramClient

    session = data_paths(settings).telegram_session
    session.parent.mkdir(parents=True, exist_ok=True)
    client = TelegramClient(str(session), settings.telegram_api_id, settings.telegram_api_hash.get_secret_value())
    asyncio.run(login(client, settings))
    return 0


if __name__ == "__main__":
    sys.exit(main())
