"""Vida de una señal de Telegram y de su operación. `status`:

- waiting: llegó el aviso y se esperan los niveles, en la edición o en otro mensaje;
- executing: se va a enviar su orden o, con `opening`, se envió y no se sabe si entró;
- open y closed: la operación. Se abre con el último TP y el SL sube al tocar cada TP, sin parciales ni trailing;
- skipped: no se operó (`reason`);
- expired: el aviso no trajo niveles a tiempo, o los trajo otro mensaje.

Cada mensaje se opera como mucho una vez: lo que se edite después de enviar la orden se ignora.
"""

from app.domain import exits, odds
from app.domain.broker import ClosedStatus, Fill, OpenStatus
from app.domain.models import ChannelMessage, Side, TelegramTrade
from app.domain.results import Profile
from app.domain.telegram_parser import TelegramSignal

WAIT_SECONDS = 15 * 60
MAX_SIGNAL_AGE = 15 * 60  # una señal publicada hace más ya no se opera
SHOW_SKIPPED_SECONDS = 60

_MIN_PROFILE_SIGNALS = 20
_MAX_TEXT = 800


def create(message: ChannelMessage, side: Side, now: float) -> TelegramTrade:
    return TelegramTrade(
        id=f"{message.chat_id}:{message.msg_id}",
        chat_id=message.chat_id,
        channel=message.channel,
        msg_id=message.msg_id,
        posted=message.posted,
        created=now,
        side=side,
    )


def set_levels(trade: TelegramTrade, signal: TelegramSignal, text: str) -> None:
    trade.side, trade.zone, trade.sl, trade.tps = signal.side, signal.zone, signal.sl, signal.tps
    trade.setup_no, trade.text, trade.note = signal.setup_no, text[:_MAX_TEXT], None
    trade.fixes = "; ".join(signal.fixes) or None


def completes(message: ChannelMessage, side: Side, notice: TelegramTrade, now: float) -> bool:
    """El mensaje trae los niveles de un aviso anterior del mismo canal."""
    return (
        notice.status == "waiting"
        and (notice.chat_id, notice.side) == (message.chat_id, side)
        and notice.msg_id < message.msg_id
        and now - notice.created < WAIT_SECONDS
    )


def advantage(profile: Profile) -> float:
    """Ventaja de los canales sobre entrar al azar, para la probabilidad de éxito. 0 con pocas señales."""
    if profile["matched"] < _MIN_PROFILE_SIGNALS:
        return 0.0
    return odds.edge(profile["tp1_rate"], profile["random_tp1_rate"])


def execute(trade: TelegramTrade, fill: Fill, edge: float, digits: int, now: float) -> None:
    trade.status, trade.ticket, trade.opening, trade.note = "open", fill.ticket, None, None
    trade.entry, trade.lot, trade.open_time = round(fill.entry, digits), fill.volume, fill.time
    # Una posición que se encuentra ya cerrada no trae niveles.
    trade.cur_sl = round(fill.sl or trade.sl or 0.0, digits)
    trade.cur_tp = round(fill.tp or trade.tps[-1], digits)
    trade.stage, trade.live_pnl, trade.decided, trade.prob_edge = 0, 0.0, now, edge
    update_odds(trade, trade.entry, trade.entry)
    trade.prob_open = trade.prob_live


def update_odds(trade: TelegramTrade, bid: float, ask: float) -> bool:
    """Probabilidad de éxito con el precio actual. True si cambió."""
    before = trade.prob_live, trade.prob_target
    trade.prob_live, trade.prob_target = odds.live(
        trade.side, bid, ask, trade.cur_sl, trade.tps, trade.stage, trade.cur_tp, trade.prob_edge or 0.0
    )
    return before != (trade.prob_live, trade.prob_target)


def update_levels(trade: TelegramTrade, status: OpenStatus, digits: int) -> bool:
    """SL y TP de la posición, que se pueden mover desde otro sitio. True si cambiaron."""
    before = trade.cur_sl, trade.cur_tp
    trade.cur_sl, trade.cur_tp = round(status.sl, digits) or trade.cur_sl, round(status.tp, digits) or trade.cur_tp
    return before != (trade.cur_sl, trade.cur_tp)


def close(trade: TelegramTrade, status: ClosedStatus, digits: int, now: float) -> None:
    trade.status, trade.outcome, trade.pnl = "closed", status.outcome, status.pnl
    trade.exit_price, trade.closed_at, trade.live_pnl = round(status.exit_price, digits), now, None
    if status.outcome == "won":  # cerró en su TP: el último, salvo que se haya movido
        tp = trade.cur_tp or trade.tps[-1]
        trade.stage = exits.reached(trade.side, trade.tps, trade.stage, tp, tp)
