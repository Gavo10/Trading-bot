"""Historial de la cuenta: cada operación de MetaTrader con lo que el programa sabe de ella."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from app.domain import attribution
from app.domain.attribution import Strategy
from app.domain.broker import AccountTrade
from app.domain.models import OddsBasis
from app.domain.telegram_channels import names_by_key, without_provider
from app.repositories.broker.errors import BrokerConnectionError
from app.repositories.broker.interface import AccountReader
from app.repositories.odds import OddsRepository
from app.services.position_monitor import PositionMonitor
from app.services.server_clock import ServerClock
from app.services.signal_service import SignalService
from app.services.telegram_book import TelegramBook


@dataclass(frozen=True, slots=True)
class HistoryRow:
    """`trade`: sus horas son las del servidor; `open_utc` y `close_utc`, el instante real. `detail`: estrategia o canal
    que la abrió; `tps`: su escalera. `prob_open`: probabilidad de éxito al abrirla; `prob_live` y `prob_target`, la de
    ahora si sigue abierta."""

    trade: AccountTrade
    strategy: Strategy | None
    detail: str | None
    tps: Sequence[float] | None
    prob_open: float | None
    prob_basis: OddsBasis | None
    prob_live: float | None
    prob_target: float | None
    open_utc: int | None
    close_utc: int | None


@dataclass(frozen=True, slots=True)
class AccountHistory:
    """`digits` y `symbols` (nombre en la configuración), por el nombre en el broker; `now`: hora del servidor."""

    rows: list[HistoryRow]
    currency: str
    digits: Mapping[str, int]
    symbols: Mapping[str, str]
    now: int


@dataclass(frozen=True, slots=True)
class _Known:
    """Lo que se sabe de una posición por su ticket. `sl` y `tp`: los últimos que puso el programa."""

    detail: str | None = None
    sl: float | None = None
    tp: float | None = None
    tps: Sequence[float] | None = None
    prob_open: float | None = None
    prob_live: float | None = None
    prob_target: float | None = None


class HistoryService:
    """`channels`: los canales configurados."""

    def __init__(
        self,
        account: AccountReader,
        books: Mapping[str, SignalService],
        telegram: TelegramBook,
        monitor: PositionMonitor,
        odds: OddsRepository,
        server_clock: ServerClock,
        channels: Sequence[str],
    ) -> None:
        self._account, self._books, self._telegram, self._monitor = account, books, telegram, monitor
        self._odds, self._server_clock, self._channels = odds, server_clock, channels

    async def read(self) -> AccountHistory:
        """Una fila por operación, en el orden de MetaTrader. BrokerConnectionError si no responde."""
        trades = await self._account.trade_history()
        if trades is None:
            raise BrokerConnectionError("MetaTrader 5 no responde.")
        measured = await self._server_clock.measured_offset()
        account = await self._account.account()
        known = self._known()
        channels = names_by_key((*self._channels, *(t.channel for t in self._telegram.all_trades())))
        return AccountHistory(
            rows=[self._row(trade, known.get(trade.position, _Known()), channels, measured) for trade in trades],
            currency=account.currency if account else "",
            digits={book.spec.name: book.spec.digits for book in self._books.values()},
            symbols={book.spec.name: symbol for symbol, book in self._books.items()},
            now=self._server_clock.now(measured),
        )

    def _row(self, trade: AccountTrade, known: _Known, channels: Mapping[str, str], measured: int | None) -> HistoryRow:
        recorded = self._odds.get(trade.position)
        basis: OddsBasis | None = "estrategia" if known.prob_open is not None else None
        if trade.sl_tp_from == "open":  # MetaTrader no da los del cierre: valen los últimos que puso el programa
            trade = replace(trade, sl=known.sl or trade.sl, tp=known.tp or trade.tp)
        return HistoryRow(
            trade=trade,
            strategy=attribution.strategy_of(trade.comment, channels),
            detail=known.detail,
            tps=known.tps if known.tps and len(known.tps) > 1 else None,
            prob_open=recorded.open if recorded else known.prob_open,
            prob_basis=recorded.basis if recorded else basis,
            prob_live=known.prob_live if trade.is_open else None,
            prob_target=known.prob_target if trade.is_open else None,
            open_utc=self._server_clock.to_utc(trade.open_time, measured),
            close_utc=self._server_clock.to_utc(trade.close_time, measured),
        )

    def _known(self) -> dict[int, _Known]:
        known = {
            e.position.ticket: _Known(prob_live=e.probability)
            for positions in self._monitor.external.values()
            for e in positions
        }
        for s in (signal for book in self._books.values() for signal in book.executed()):
            prob_open = s.probability if s.prob_open is None else s.prob_open
            detail = attribution.signal_detail(s)
            known[s.ticket or 0] = _Known(detail, s.sl, s.tp, s.tps, prob_open, s.prob_live, s.prob_target)
        for t in self._telegram.all_trades():
            if t.ticket:
                detail = without_provider(t.channel)
                known[t.ticket] = _Known(detail, t.cur_sl, t.cur_tp, t.tps, t.prob_open, t.prob_live, t.prob_target)
        return known
