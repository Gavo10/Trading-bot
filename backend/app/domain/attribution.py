"""Con qué estrategia o canal de Telegram se abrió una operación de la cuenta. Sale del comentario de su orden."""

import re
from collections.abc import Mapping
from typing import NamedTuple

from app.domain import patterns
from app.domain.models import Signal
from app.domain.telegram_channels import COMMENT_PREFIX, comment_key

_BOT_COMMENT = re.compile(r"^(?:agente|bot) ([a-z]+) (?:([MHD]\d+)>)?([MHD]\d+)$")


class Strategy(NamedTuple):
    """`timeframe`: «H1>M15» si entró en M15 en una zona de H1."""

    key: str
    name: str
    timeframe: str | None


def strategy_of(comment: str, channels: Mapping[str, str]) -> Strategy | None:
    """None si no la abrió el programa. `channels`: `telegram_channels.names_by_key`."""
    comment = comment.strip()
    if comment.startswith(COMMENT_PREFIX) and (key := comment_key(comment)):
        return Strategy(key, channels.get(key, key), None)
    if not (match := _BOT_COMMENT.match(comment)):
        return None
    setup, zone_tf, timeframe = match.groups()
    return Strategy(setup, patterns.SETUP_NAMES.get(setup, setup), f"{zone_tf}>{timeframe}" if zone_tf else timeframe)


def signal_detail(signal: Signal) -> str:
    return f"{signal.setup_name} {'→' if signal.zone else '·'} {signal.timeframe}"
