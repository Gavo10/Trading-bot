"""Lee los mensajes de los canales de señales de oro y saca la operación.

No depende de un formato fijo: busca por palabras clave, en el mensaje nuevo o en cada edición.

- Dirección: BUY, SELL, COMPRA, VENTA o «Direction: LONG / SHORT». Si no la dice, la de los niveles.
- Entrada: ENTRY, ENTRADA, ZONE, ZONA o «BUY @ 3525», con un precio o un rango.
- SL: SL, S/L, S.L o Stop Loss.
- TP: TP1, TP-1, T.P.1, Take Profit 1, Target 1 o sin número («TPs: 3530 / 3540»).
- Entre la palabra y el precio vale «:», «=», «-», «@», flechas, emojis o espacios. Un valor en pips no es un precio.

Los canales suelen publicar primero un aviso corto y al poco lo editan con los niveles: por eso hay `Announcement`.

Se toleran las erratas habituales: una zona imposible («3624-320») se ignora y, si un solo TP rompe el orden, se
descarta. Lo corregido se apunta en `fixes`. Un mensaje que no nombra ningún instrumento se toma como oro, porque los
canales son de oro; MetaTrader no entra si el precio no está entre el SL y el TP1.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal, NamedTuple

from app.domain.models import Side

_I = re.IGNORECASE
# Un precio: no seguido de más cifras (para no partir números) ni de "pips" o "points" (eso es una distancia).
_PRICE = r"(\d{1,6}(?:\.\d{1,5})?)(?![\d.])(?!\s*(?:pips?|points?|pts|puntos)\b)"
_GAP = r"[^\w\n]{0,8}?"  # entre la palabra clave y el precio
_RANGE = r"\s*(?:[-–—/~]|\bto\b|\ba\b)\s*"
_SIDES: dict[str, Side] = {
    "buy": "long",
    "compra": "long",
    "long": "long",
    "sell": "short",
    "venta": "short",
    "short": "short",
}

_GOLD = re.compile(r"\b(?:gold|oro|xau\s*/?\s*usd|xau)", _I)
_OTHER = re.compile(  # otros instrumentos conocidos (si el mensaje no nombra el oro, la señal no es de oro)
    r"\b(?:(?:EUR|GBP|AUD|NZD|USD|CAD|CHF|JPY)\s*/?\s*(?:USD|JPY|CAD|CHF|GBP|AUD|NZD|EUR)|BTC(?:USDT?)?|BITCOIN|"
    r"ETH(?:USDT?)?|XAG(?:USD)?|SILVER|NAS\s*100|NASDAQ|US\s*30|DJ\s*30|DOW\s*JONES|US\s*500|SPX\d*|SP\s*500|"
    r"GER\s*40|DAX\d*|UK\s*100|USOIL|UKOIL|WTI|BRENT|CRUDE)\b",
    _I,
)

_SIDE_LABELED = re.compile(
    r"\b(?:direction|direcci[oó]n|side|type|tipo|order|orden)\b[^\w\n]{0,6}"
    r"(buy|sell|long|short|compra|venta)\b",
    _I,
)
_SIDE = re.compile(r"\b(buy|sell|compra|venta)\b", _I)
_SIDE_LS = re.compile(r"\b(long|short)\b", _I)
_PAIR = re.compile(
    r"\b(?:par|pair|currency|symbol|s[ií]mbolo|instrumento?|asset|activo)\b[^\w\n]{0,6}#?"
    r"([A-Za-z][A-Za-z0-9/.]{1,11})",
    _I,
)
_INSTRUMENT = re.compile(r"#?\b([A-Za-z][A-Za-z0-9/]{1,11})\s+(?:buy|sell)\s+(?:zone|setup|now|limit|stop)\b", _I)

_ENTRY = re.compile(
    r"\b(?:entry(?:\s*(?:price|zone|point|level)s?)?|entrada|precio\s+de\s+entrada|"
    r"zona(?:\s+de\s+entrada)?|zone|open(?:\s+price)?)\b" + _GAP + _PRICE + f"(?:{_RANGE}{_PRICE})?",
    _I,
)
_ENTRY_AT = re.compile(
    r"\b(?:buy|sell|compra|venta)(?:\s+(?:now|limit|stop|zone|ya|ahora))?\s*(?:@|\bat\b|\ben\b)?\s*"
    + _PRICE
    + f"(?:{_RANGE}{_PRICE})?",
    _I,
)
_SL = re.compile(r"\b(?:s\s*[/.]?\s*l|stop\s*-?\s*loss|stoploss)\b\.?" + _GAP + _PRICE, _I)
_SL_WORD = re.compile(r"\b(?:s\s*[/.]\s*l|sl|stop\s*-?\s*loss|stoploss)\b", _I)
_TP_LABEL = re.compile(r"\b(?:t\s*\.?\s*p|take\s*-?\s*profit|target)s?\s*\.?\s*-?\s*(\d{1,2})?\b(?!\.\d)", _I)
_TP_HIT = re.compile(r"\b(?:hit\s+TP\s*(\d)|TP\s*(\d)\s*(?:hit|alcanzado|done|smashed|✅))", _I)
_SETUP_NO = re.compile(r"^\s*(\d{1,3})\s*[.)]\s*(?:gold|xau)", _I | re.MULTILINE)
_ANNOUNCE = re.compile(r"\b(?:zone|zona|se[ñn]al|signal|setup)\b", _I)
_NOW = re.compile(r"\b(?:buy|sell|compra|venta)\s+(?:now|ya|ahora)\b", _I)  # "XAUUSD SELL NOW"
_SPREAD = 1.05  # SL, entrada y TP a más de un 5 % unos de otros no son precios de una misma señal
_SHORT_MESSAGE = 200  # caracteres: un aviso es corto; un comentario que nombra una zona, no


@dataclass(frozen=True, slots=True)
class TelegramSignal:
    """Señal completa de oro. `setup_no`: el número que le da el canal; `fixes`: lo que se ha corregido o supuesto."""

    side: Side
    zone: tuple[float, float] | None
    sl: float
    tps: tuple[float, ...]
    setup_no: int | None
    fixes: tuple[str, ...]
    symbol: str = "XAUUSD"
    kind: Literal["setup"] = "setup"


@dataclass(frozen=True, slots=True)
class Announcement:
    """Aviso o señal a medias: los niveles llegan en la edición o en otro mensaje."""

    side: Side
    kind: Literal["announcement"] = "announcement"


@dataclass(frozen=True, slots=True)
class InvalidSignal:
    """Niveles incoherentes: se espera que el canal los corrija editando."""

    side: Side
    reason: str
    kind: Literal["invalid"] = "invalid"


@dataclass(frozen=True, slots=True)
class OtherSymbol:
    """Señal de otro instrumento: se ignora."""

    symbol: str
    side: Side
    kind: Literal["other_symbol"] = "other_symbol"


@dataclass(frozen=True, slots=True)
class TargetHit:
    """Seguimiento «HIT TP1», solo informativo."""

    n: int
    kind: Literal["tp_hit"] = "tp_hit"


ParsedMessage = TelegramSignal | Announcement | InvalidSignal | OtherSymbol | TargetHit


class _Instrument(NamedTuple):
    name: str
    is_gold: bool


def _clean(text: str) -> str:
    """Espacios y cifras normales: «1️⃣» y «①» pasan a «1», «3,469.50» a «3469.50» y «3469,50» a «3469.50»."""
    text = text.replace("\u00a0", " ")
    text = re.sub("(\\d)\ufe0f?\u20e3", r"\1", text)
    text = re.sub("[①-⑨]", lambda m: str(ord(m.group(0)) - ord("①") + 1), text)
    text = re.sub(r"(\d),(\d{3})\b", r"\1\2", text)
    return re.sub(r"(\d),(\d{1,2})\b", r"\1.\2", text)


def _instrument(text: str) -> _Instrument | None:
    """Instrumento que nombra el mensaje. Una etiqueta («Par: XAUUSD») manda; el nombre antes de «BUY ZONE» solo cuenta
    si es conocido; si nombra otro conocido y no el oro, es de otro."""
    label = _PAIR.search(text)
    if label is None:
        label = _INSTRUMENT.search(text)
        if label and not (_GOLD.search(label.group(1)) or _OTHER.search(label.group(1))):
            label = None
    if label:
        return _Instrument(label.group(1), bool(_GOLD.search(label.group(1))))
    other = _OTHER.search(text)
    return _Instrument(other.group(0), is_gold=False) if other and not _GOLD.search(text) else None


def _side(text: str) -> Side | None:
    match = _SIDE_LABELED.search(text) or _SIDE.search(text)
    return _SIDES[match.group(1).lower()] if match else None


def _implied_side(text: str, sl: float, tps: Sequence[float]) -> tuple[Side | None, list[str]]:
    """(dirección de un mensaje sin BUY ni SELL, correcciones): la de un LONG o SHORT suelto o la de los niveles, si no
    hay duda."""
    match = _SIDE_LS.search(text)
    if match:
        return _SIDES[match.group(1).lower()], []
    if len(tps) >= 2 and _ordered("long", tps) and tps[0] > sl:
        return "long", ["no dice BUY ni SELL: compra por sus niveles"]
    if len(tps) >= 2 and _ordered("short", tps) and tps[0] < sl:
        return "short", ["no dice BUY ni SELL: venta por sus niveles"]
    return None, []


def _tps(text: str) -> dict[int, float]:
    """{número: precio}. Sin número, los precios de esa línea van en orden detrás de los que ya hay. «TP4: Hold», sin
    precio, no cuenta."""
    found: dict[int, float] = {}
    loose: list[float] = []
    labels = list(_TP_LABEL.finditer(text))
    ends = [label.start() for label in labels[1:]] + [len(text)]
    for label, end in zip(labels, ends, strict=False):  # sin etiquetas sobra el final del texto
        line = text[label.end() : end].partition("\n")[0]
        cut = _SL_WORD.search(line)  # "TP 3530 SL 3500" en una línea: el SL no es un TP
        line = line[: cut.start()] if cut else line
        if label.group(1):
            value = re.match(_GAP + _PRICE, line)
            if value:
                found.setdefault(int(label.group(1)), float(value.group(1)))
        else:
            loose.extend(float(price) for price in re.findall(_PRICE, line))
    for price in loose:
        found[max(found, default=0) + 1] = price
    return found


def _entry(text: str) -> list[float]:
    match = _ENTRY.search(text) or _ENTRY_AT.search(text)
    return [float(price) for price in match.groups() if price] if match else []


def _near(value: float, levels: Sequence[float]) -> bool:
    return min(levels) / _SPREAD <= value <= max(levels) * _SPREAD


def _zone(entry: Sequence[float], levels: Sequence[float]) -> tuple[tuple[float, float] | None, list[str]]:
    """(zona de entrada, correcciones). Con un solo precio, la zona es ese precio. Sin ninguno que se parezca a los
    niveles («SELL 1 lot») no hay zona: se entra a mercado."""
    if not any(_near(price, levels) for price in entry):
        return None, []
    low, high = min(entry), max(entry)
    if high > low * _SPREAD or not all(_near(price, levels) for price in entry):
        return None, [f"zona ignorada ({'-'.join(f'{price:g}' for price in entry)}, parece una errata)"]
    return (low, high), []


def _ordered_targets(side: Side, tps: dict[int, float]) -> tuple[list[float], list[str]]:
    """(precios por número de TP, correcciones). Si quitando uno solo quedan en orden, ese es una errata."""
    numbers = sorted(tps)
    targets = [tps[n] for n in numbers]
    if _ordered(side, targets) or len(targets) <= 2:
        return targets, []
    shorter = [targets[:i] + targets[i + 1 :] for i in range(len(targets))]
    fixable = [i for i, rest in enumerate(shorter) if _ordered(side, rest)]
    if len(fixable) != 1:
        return targets, []
    i = fixable[0]
    return shorter[i], [f"se ignoró el TP{numbers[i]} ({targets[i]:g}), parece una errata"]


def _ordered(side: Side, tps: Sequence[float]) -> bool:
    return all((b > a) if side == "long" else (b < a) for a, b in pairwise(tps))


def _problem(side: Side, zone: tuple[float, float] | None, sl: float, tps: Sequence[float]) -> str | None:
    """Incoherencia de los niveles, o None. Un SL justo en el borde de la zona vale."""
    long, first = side == "long", tps[0]
    if not _ordered(side, tps):
        return "los TP no van en orden"
    low, high = zone or (first, first)
    if (long and not sl <= low) or (long and first <= sl):
        return "el SL de una compra debe quedar por debajo de la entrada"
    if not long and (sl < high or first >= sl):
        return "el SL de una venta debe quedar por encima de la entrada"
    if zone and (first <= low if long else first >= high):
        return "el TP1 está del lado equivocado de la zona"
    return None


def parse(text: str | None) -> ParsedMessage | None:
    """Lo que dice un mensaje, o None si no es una señal ni su seguimiento."""
    if not text or not text.strip():
        return None
    text = _clean(text)
    stop = _SL.search(text)
    sl = float(stop.group(1)) if stop else None
    hit = _TP_HIT.search(text)
    if hit and sl is None:
        return TargetHit(int(hit.group(1) or hit.group(2)))

    tps = _tps(text)
    side, fixes = _side(text), list[str]()
    if side is None and sl is not None and tps:
        side, fixes = _implied_side(text, sl, [tps[n] for n in sorted(tps)])
    if side is None:
        return None
    instrument = _instrument(text)
    if instrument and not instrument.is_gold:
        return OtherSymbol(instrument.name.upper(), side)
    if sl is None or not tps:
        return Announcement(side) if sl is not None or tps or _announces(text) else None
    if not (instrument or _GOLD.search(text)):
        fixes.append("no dice el instrumento: se toma como XAUUSD (canal de oro)")
    return _signal(text, side, sl, tps, fixes)


def _announces(text: str) -> bool:
    if _entry(text):
        return True
    return bool(_ANNOUNCE.search(text) or _NOW.search(text)) and len(text) < _SHORT_MESSAGE


def _signal(
    text: str, side: Side, sl: float, tps: dict[int, float], fixes: list[str]
) -> TelegramSignal | InvalidSignal:
    levels = [sl, *tps.values()]
    zone, zone_fixes = _zone(_entry(text), levels)
    if max(levels) > min(levels) * _SPREAD:
        reason = "el SL y los TP están demasiado separados (¿alguno en pips en vez de precio?)"
        return InvalidSignal(side, reason)
    targets, target_fixes = _ordered_targets(side, tps)
    problem = _problem(side, zone, sl, targets)
    if problem:
        return InvalidSignal(side, problem)
    number = _SETUP_NO.search(text)
    return TelegramSignal(
        side=side,
        zone=zone,
        sl=sl,
        tps=tuple(targets),
        setup_no=int(number.group(1)) if number else None,
        fixes=(*fixes, *zone_fixes, *target_fixes),
    )
