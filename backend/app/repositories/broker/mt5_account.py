"""Cuenta, posiciones e historial con la librería MetaTrader5. Aquí no se envía ninguna orden."""

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from app.domain.broker import (
    Account,
    AccountTrade,
    BotOpener,
    ClosedStatus,
    CloseReason,
    DailyResults,
    Fill,
    OpenStatus,
    Position,
    PositionOrigin,
    PositionOutcome,
    PositionStatus,
    TradeActor,
)
from app.domain.models import Side
from app.repositories.broker.errors import BrokerConnectionError
from app.repositories.broker.mt5_market import Mt5Config, Mt5Market
from app.repositories.broker.rules import COMMENT_LENGTH, DailyTotals, newest_first

# Identifican en MetaTrader quién abrió cada orden. Son los del original: así se reconocen sus operaciones.
MAGICS: dict[BotOpener, int] = {
    "app": 26112025,
    "telegram": 26112026,
    "zones": 26112027,
    "auto": 26112029,
    "ict": 26112030,
    "caja": 26112031,
    "apertura935": 26112032,
    "rsi_soporte": 26112033,
    "ema_pullback": 26112034,
    "ema_pivotes": 26112035,
}
_BOT_OPENERS: dict[int, BotOpener] = {magic: opener for opener, magic in MAGICS.items()}


class Mt5Account(Mt5Market):
    OPERATIONS = (
        *Mt5Market.OPERATIONS,
        *("account", "positions", "position_status", "trade_history", "daily_results", "daily_between", "find_fill"),
    )

    def __init__(self, mt5: Any, config: Mt5Config) -> None:
        super().__init__(mt5, config)
        self._trade_types = (mt5.DEAL_TYPE_BUY, mt5.DEAL_TYPE_SELL)  # no depósitos, retiros ni bonos
        self._closing_entries = (mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_INOUT, mt5.DEAL_ENTRY_OUT_BY)
        self._origins: dict[int, PositionOrigin] = {
            mt5.POSITION_REASON_CLIENT: "desktop",
            mt5.POSITION_REASON_MOBILE: "mobile",
            mt5.POSITION_REASON_WEB: "web",
            mt5.POSITION_REASON_EXPERT: "expert",
        }
        self._manual: dict[int, TradeActor] = {
            mt5.DEAL_REASON_CLIENT: "desktop",
            mt5.DEAL_REASON_MOBILE: "mobile",
            mt5.DEAL_REASON_WEB: "web",
        }
        self._automatic_closes: dict[int, CloseReason] = {
            mt5.DEAL_REASON_TP: "tp",
            mt5.DEAL_REASON_SL: "sl",
            mt5.DEAL_REASON_SO: "stopout",
        }
        self._openers: dict[int, TradeActor | None] = {}  # quién abrió cada posición: no cambia

    def account(self) -> Account | None:
        account = self._mt5.account_info()
        if account is None:
            return None
        return Account(account.balance, account.equity, account.currency, demo=self._is_demo(account))

    # ---------- Posiciones ----------

    def positions(self, symbol: str) -> list[Position] | None:
        positions = self._mt5.positions_get(symbol=symbol)
        if positions is None:
            return None
        return [
            Position(
                ticket=p.ticket,
                side=self._position_side(p),
                volume=p.volume,
                entry=p.price_open,
                sl=p.sl,
                tp=p.tp,
                profit=round(p.profit + p.swap, 2),
                time=p.time,
                origin=self._origins.get(p.reason, "other"),
            )
            for p in positions
        ]

    def _position_side(self, position: Any) -> Side:
        return "long" if position.type == self._mt5.POSITION_TYPE_BUY else "short"

    def position_status(self, ticket: int) -> PositionStatus | None:
        positions = self._mt5.positions_get(ticket=ticket)
        if positions is None:
            return None
        deals = self._mt5.history_deals_get(position=ticket) or ()
        closing = self._closing(deals)
        if positions:
            p = positions[0]
            return OpenStatus(p.sl, p.tp, round(p.profit + p.swap + sum(map(_result, closing)), 2), p.volume)
        if not closing:
            return None
        last = max(closing, key=lambda deal: deal.time_msc)
        outcomes: dict[CloseReason | None, PositionOutcome] = {"tp": "won", "sl": "lost"}
        outcome = outcomes.get(self._automatic_closes.get(last.reason), "closed")
        return ClosedStatus(outcome, last.price, round(sum(map(_result, deals)), 2), last.time)

    def _fill_of_order(self, order: int) -> Fill | None:
        """La posición que abrió una orden. Suelen compartir ticket; si no, la dicen sus operaciones."""
        if positions := self._mt5.positions_get(ticket=order):
            return _to_fill(positions[0])
        for deal in self._mt5.history_deals_get(ticket=order) or ():
            if positions := self._mt5.positions_get(ticket=deal.position_id):
                return _to_fill(positions[0])
        return None

    def find_fill(
        self,
        symbol: str,
        side: Side,
        opener: BotOpener,
        comment: str,
        since: int,
        exclude: Collection[int] = (),
    ) -> Fill | None:
        """El comentario solo desempata, porque algunos brokers lo cambian: exigirlo daría por perdida una orden que sí
        entró."""
        positions = self._mt5.positions_get(symbol=symbol)
        deals = self._mt5.history_deals_get(*_until_now(datetime.fromtimestamp(since, UTC)))
        if positions is None or deals is None:
            raise BrokerConnectionError(f"MetaTrader 5 no responde: {self._last_error()}")

        entry_type = self._mt5.DEAL_TYPE_BUY if side == "long" else self._mt5.DEAL_TYPE_SELL

        def matches(item: Any, ticket: int) -> bool:
            mine = item.symbol == symbol and item.magic == MAGICS[opener] and item.time >= since
            return bool(mine and ticket not in exclude)

        found = [(p.comment, _to_fill(p)) for p in positions if matches(p, p.ticket) and self._position_side(p) == side]
        found += [
            (deal.comment, Fill(deal.position_id, deal.price, 0.0, 0.0, deal.volume, deal.time))
            for deal in self._entries(deals)
            if matches(deal, deal.position_id) and deal.type == entry_type
        ]
        found.sort(key=lambda item: item[0] != comment[:COMMENT_LENGTH])
        return found[0][1] if found else None

    # ---------- Historial ----------

    def trade_history(self) -> list[AccountTrade] | None:
        period = _until_now(datetime(2000, 1, 1, tzinfo=UTC))
        deals = self._mt5.history_deals_get(*period)
        positions = self._mt5.positions_get()
        if deals is None or positions is None:
            return None
        orders = {order.ticket: order for order in self._mt5.history_orders_get(*period) or ()}
        open_tickets = {p.ticket for p in positions}
        closed = (
            self._closed_trade(position, group, orders)
            for position, group in self._by_position(deals).items()
            if position not in open_tickets
        )
        return newest_first([*closed, *(self._open_trade(p, orders) for p in positions)])

    def _by_position(self, deals: Iterable[Any]) -> dict[int, list[Any]]:
        groups: dict[int, list[Any]] = defaultdict(list)
        for deal in deals:
            if deal.type in self._trade_types and deal.position_id:
                groups[deal.position_id].append(deal)
        return groups

    def _entries(self, deals: Iterable[Any] | None) -> list[Any]:
        return [deal for deal in deals or () if deal.entry == self._mt5.DEAL_ENTRY_IN]

    def _closing(self, deals: Iterable[Any]) -> list[Any]:
        return [deal for deal in deals if deal.entry in self._closing_entries]

    def _closed_trade(self, position: int, deals: list[Any], orders: Mapping[int, Any]) -> AccountTrade:
        deals.sort(key=lambda deal: deal.time_msc)
        entries = self._entries(deals) or deals[:1]
        exits = self._closing(deals)
        first, last = entries[0], exits[-1] if exits else None
        sl_open, tp_open = _levels(orders.get(first.order))
        sl, tp = _levels(last)
        from_close = bool(sl or tp)
        entry = _average_price(entries)
        return AccountTrade(
            position=position,
            symbol=first.symbol,
            side="long" if first.type == self._mt5.DEAL_TYPE_BUY else "short",
            volume=round(sum(deal.volume for deal in entries), 2),
            open_time=first.time,
            entry=first.price if entry is None else entry,
            sl=sl if from_close else sl_open,
            tp=tp if from_close else tp_open,
            sl_open=sl_open,
            tp_open=tp_open,
            sl_tp_from="close" if from_close else "open",
            close_time=last.time if last else None,
            exit=_average_price(exits),
            profit=round(sum(map(_result, deals)), 2),
            opened_by=self._actor(first),
            closed_by=self._automatic_closes.get(last.reason, self._actor(last)) if last else None,
            comment=first.comment,
            is_open=False,
            magic=first.magic,
        )

    def _open_trade(self, position: Any, orders: Mapping[int, Any]) -> AccountTrade:
        sl_open, tp_open = _levels(orders.get(position.ticket))  # la orden que la abrió tiene su mismo ticket
        return AccountTrade(
            position=position.ticket,
            symbol=position.symbol,
            side=self._position_side(position),
            volume=position.volume,
            open_time=position.time,
            entry=position.price_open,
            sl=position.sl,
            tp=position.tp,
            sl_open=sl_open,
            tp_open=tp_open,
            sl_tp_from="now",
            close_time=None,
            exit=None,
            profit=round(position.profit + position.swap, 2),
            opened_by=self._actor(position),
            closed_by=None,
            comment=position.comment,
            is_open=True,
            magic=position.magic,
        )

    def _actor(self, item: Any) -> TradeActor:
        """Quién hizo una operación o abrió una posición."""
        return _BOT_OPENERS.get(item.magic) or self._manual.get(item.reason, "program")

    def daily_results(self, symbol: str, days: int) -> DailyResults | None:
        totals = self._daily_totals(symbol, datetime.now(UTC) - timedelta(days=days + 2))
        return None if totals is None else totals.last_days(days)

    def daily_between(self, symbol: str, first: date, last: date) -> DailyResults | None:
        start = datetime.combine(first, time(), UTC) - timedelta(days=1)  # el servidor va por delante de UTC
        totals = self._daily_totals(symbol, start)
        return None if totals is None else totals.between(first, last)

    def _daily_totals(self, symbol: str, start: datetime) -> DailyTotals | None:
        deals = self._mt5.history_deals_get(*_until_now(start))
        if deals is None:
            return None
        groups = self._by_position(deals)
        totals = DailyTotals(datetime.now(UTC).date())
        for deal in deals:
            if deal.type in self._trade_types:
                opener = self._opener(deal.position_id, groups) if deal.position_id else None
                totals.add(deal.time, opener, _result(deal), closes=deal.entry in self._closing_entries)
        if quote := self.quote(symbol):
            totals.see(quote.time)
        return totals

    def _opener(self, position: int, groups: Mapping[int, list[Any]]) -> TradeActor | None:
        """Si la posición se abrió antes de lo leído, busca su historial una sola vez."""
        if position not in self._openers:
            entries = self._entries(groups.get(position)) or self._entries(
                self._mt5.history_deals_get(position=position)
            )
            first = min(entries, key=lambda deal: deal.time_msc, default=None)
            self._openers[position] = self._actor(first) if first else None
        return self._openers[position]


def _until_now(start: datetime) -> tuple[datetime, datetime]:
    """El servidor puede ir varias horas por delante de UTC: se pide con margen."""
    return start, datetime.now(UTC) + timedelta(days=2)


def _to_fill(position: Any) -> Fill:
    return Fill(position.ticket, position.price_open, position.sl, position.tp, position.volume, position.time)


def _result(deal: Any) -> float:
    return float(deal.profit + deal.commission + deal.swap + deal.fee)


def _levels(item: Any | None) -> tuple[float, float]:
    """SL y TP de una orden o de una operación. La librería no siempre da los de una operación."""
    return getattr(item, "sl", 0.0) or 0.0, getattr(item, "tp", 0.0) or 0.0


def _average_price(deals: Iterable[Any]) -> float | None:
    deals = list(deals)
    volume = sum(deal.volume for deal in deals)
    return sum(deal.price * deal.volume for deal in deals) / volume if volume else None
