"""Nombres de los canales de Telegram: cómo se buscan, cómo quedan en la orden y cómo se muestran."""

import re
from collections.abc import Iterable

from app.domain.backtest import channel_name

COMMENT_PREFIX = "tg "

_PROVIDER = re.compile(r"^fx kings\s*-\s*", re.IGNORECASE)
_COMMENT_NAME_LENGTH = 14


def normalize(title: str) -> str:
    """Sin emojis, mayúsculas ni espacios de más."""
    return " ".join(re.sub(r"[^\w\s-]", " ", title).split()).casefold()


def without_provider(channel: str) -> str:
    return _PROVIDER.sub("", channel)


def order_comment(channel: str, setup_no: int | None = None) -> str:
    """Comentario de la orden. El historial saca de él el canal."""
    name = without_provider(normalize(channel)).upper().encode("ascii", "ignore").decode()[:_COMMENT_NAME_LENGTH]
    return f"{COMMENT_PREFIX}{name} {setup_no or ''}".strip()


def comment_key(comment: str) -> str:
    """El canal de un comentario, sin el número de la señal: vale aunque el nombre esté recortado."""
    return re.sub(r"[\s\-\d]+$", "", comment.removeprefix(COMMENT_PREFIX)).strip().upper()


def names_by_key(channels: Iterable[str]) -> dict[str, str]:
    """Nombre para mostrar de cada `comment_key`; si hay varios, el más completo."""
    names: dict[str, str] = {}
    for channel in channels:
        key, shown = comment_key(order_comment(channel)), channel_name(channel)
        if key and len(shown) > len(names.get(key, "")):
            names[key] = shown
    return names
