"""`MarketData` y `Trading` sobre el proceso de MetaTrader. Van separados: quien solo recibe el primero no tiene cómo
enviar órdenes."""

from collections.abc import Collection
from datetime import date

from app.domain.broker import (
    Account,
    AccountTrade,
    BotOpener,
    DailyResults,
    Fill,
    Position,
    PositionStatus,
    Quote,
    SymbolSpec,
    TerminalStatus,
)
from app.domain.models import Bar, Side
from app.repositories.broker.mt5_account import Mt5Account
from app.repositories.broker.mt5_market import Mt5Market
from app.repositories.broker.mt5_orders import Mt5Orders
from app.repositories.broker.mt5_process import Mt5Process


class Mt5MarketClient:
    def __init__(self, process: Mt5Process) -> None:
        self._process = process

    async def connect(self) -> dict[str, SymbolSpec]:
        return await self._process.read(Mt5Market.connect)

    async def reconnect(self) -> bool:
        return await self._process.read(Mt5Market.reconnect)

    async def shutdown(self) -> None:
        await self._process.shutdown()

    async def terminal_status(self) -> TerminalStatus:
        return await self._process.read(Mt5Market.terminal_status)

    async def symbol_spec(self, symbol: str) -> SymbolSpec | None:
        return await self._process.read_first(Mt5Market.symbol_spec, symbol)

    async def quote(self, symbol: str, *, urgent: bool = False) -> Quote | None:
        read = self._process.read_first if urgent else self._process.read
        return await read(Mt5Market.quote, symbol)

    async def bars(self, symbol: str, timeframe: str, count: int) -> list[Bar]:
        return await self._process.read(Mt5Market.bars, symbol, timeframe, count)

    async def bars_before(self, symbol: str, timeframe: str, before: int, count: int) -> list[Bar]:
        return await self._process.read(Mt5Market.bars_before, symbol, timeframe, before, count)

    async def bars_range(self, symbol: str, timeframe: str, start: int, end: int) -> list[Bar]:
        return await self._process.read(Mt5Market.bars_range, symbol, timeframe, start, end)

    async def bars_history(self, symbol: str, timeframe: str, want: int) -> list[Bar]:
        return await self._process.read(Mt5Market.bars_history, symbol, timeframe, want)

    async def max_bars(self) -> int | None:
        return await self._process.read(Mt5Market.max_bars)


class Mt5TradingClient:
    def __init__(self, process: Mt5Process) -> None:
        self._process = process

    async def account(self) -> Account | None:
        return await self._process.read(Mt5Account.account)

    async def positions(self, symbol: str, *, urgent: bool = False) -> list[Position] | None:
        read = self._process.read_first if urgent else self._process.read
        return await read(Mt5Account.positions, symbol)

    async def position_status(self, ticket: int, *, urgent: bool = False) -> PositionStatus | None:
        read = self._process.read_first if urgent else self._process.read
        return await read(Mt5Account.position_status, ticket)

    async def trade_history(self) -> list[AccountTrade] | None:
        return await self._process.read(Mt5Account.trade_history)

    async def daily_between(self, symbol: str, first: date, last: date) -> DailyResults | None:
        return await self._process.read(Mt5Account.daily_between, symbol, first, last)

    async def daily_results(self, symbol: str, days: int) -> DailyResults | None:
        return await self._process.read(Mt5Account.daily_results, symbol, days)

    async def find_fill(
        self,
        symbol: str,
        side: Side,
        opener: BotOpener,
        comment: str,
        since: int,
        exclude: Collection[int] = (),
    ) -> Fill | None:
        return await self._process.read_first(
            Mt5Account.find_fill, symbol, side, opener, comment, since, frozenset(exclude)
        )

    async def open_by_distance(
        self,
        symbol: str,
        side: Side,
        lot: float,
        sl_distance: float,
        tp_distance: float,
        comment: str,
        opener: BotOpener,
    ) -> Fill:
        return await self._process.order(
            Mt5Orders.open_by_distance, symbol, side, lot, sl_distance, tp_distance, comment, opener
        )

    async def open_at_levels(
        self,
        symbol: str,
        side: Side,
        lot: float,
        sl: float,
        tp: float,
        comment: str,
        skip_if_reached: float | None = None,
        opener: BotOpener = "telegram",
    ) -> Fill:
        return await self._process.order(
            Mt5Orders.open_at_levels, symbol, side, lot, sl, tp, comment, skip_if_reached, opener
        )

    async def modify_position(self, ticket: int, sl: float, tp: float) -> bool:
        return await self._process.order(Mt5Orders.modify_position, ticket, sl, tp)

    async def close_position(self, ticket: int, comment: str, volume: float | None = None) -> bool:
        return await self._process.order(Mt5Orders.close_position, ticket, comment, volume)
