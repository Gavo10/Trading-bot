"""Sigue las posiciones abiertas: las de las señales, hasta su cierre real, y las que se abrieron fuera del programa."""

from collections.abc import Sequence
from dataclasses import dataclass

from app.domain import odds
from app.domain.broker import OpenStatus, Position
from app.repositories.broker.interface import AccountReader, MarketData
from app.repositories.odds import OddsRepository
from app.services.order_service import OrderService
from app.services.signal_service import SignalService
from app.services.trade_book import TradeBook


@dataclass(frozen=True, slots=True)
class ExternalPosition:
    """Posición que no abrió el programa. `probability`: la de tocar su TP antes que su SL, solo por las distancias."""

    position: Position
    probability: float | None


class PositionMonitor:
    """`external`: por símbolo. Uno que falta aún no se ha leído."""

    def __init__(
        self,
        market: MarketData,
        account: AccountReader,
        orders: OrderService,
        books: Sequence[TradeBook],
        odds_log: OddsRepository,
    ) -> None:
        self._market, self._account, self._orders, self._books, self._odds = market, account, orders, books, odds_log
        self.external: dict[str, list[ExternalPosition]] = {}

    async def update(self, book: SignalService) -> bool:
        """Niveles, ganancia, probabilidad y cierre de las posiciones de las señales. True si cambió algo."""
        trades = book.open_signals()
        quote = await self._market.quote(book.spec.name) if trades else None
        changed = False
        for trade in trades:
            status = await self._account.position_status(trade.ticket) if trade.ticket else None
            if status is not None:
                changed |= book.update_position(trade.id, status)
            if quote is not None and isinstance(status, OpenStatus):
                changed |= book.update_odds(trade.id, quote.bid, quote.ask)
        return changed

    async def refresh_external(self, book: SignalService, *, force: bool = False) -> bool:
        """Lee las posiciones del símbolo abiertas fuera del programa. Con una orden en curso no se actualiza, salvo con
        `force`: una recién abierta aún no estaría apuntada como propia. True si cambiaron."""
        name = book.spec.name
        positions = await self._account.positions(name, urgent=force)
        if positions is None or (self._orders.busy and not force):
            return False
        ours = {ticket for owner in self._books for ticket in owner.open_tickets()}
        found = sorted((p for p in positions if p.ticket not in ours), key=lambda p: p.time, reverse=True)
        quote = await self._market.quote(name, urgent=force) if found else None
        external = []
        for p in found:
            sl, tp = p.sl or None, p.tp or None
            self._odds.record(p.ticket, odds.geometric(p.side, p.entry, p.entry, sl, tp), "distancias")
            now = odds.live(p.side, quote.bid, quote.ask, sl, None, 0, tp, 0.0)[0] if quote else None
            external.append(ExternalPosition(p, now))
        changed = external != self.external.get(book.symbol)
        self.external[book.symbol] = external
        return changed
