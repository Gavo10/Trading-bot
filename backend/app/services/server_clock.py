"""Hora del servidor del broker, medida con el último tick. Los gráficos y el historial van en esa hora, no en UTC."""

import time
from collections.abc import Callable, Sequence

from app.domain import broker_time
from app.repositories.broker.interface import MarketData


class ServerClock:
    """`symbols`: nombres en el broker. Con el mercado de uno cerrado sirve el de otro."""

    def __init__(self, market: MarketData, symbols: Sequence[str], clock: Callable[[], float] = time.time) -> None:
        self._market, self._symbols, self._clock = market, symbols, clock

    async def offset_of(self, symbol: str) -> int | None:
        """Horas que va por delante de UTC según el último tick del símbolo. None si no es reciente."""
        quote = await self._market.quote(symbol)
        return broker_time.measure_offset(quote.time, self._clock()) if quote else None

    async def measured_offset(self) -> int | None:
        """La del primer símbolo que la dé. None con todo cerrado: entonces vale el horario de Vantage."""
        for symbol in self._symbols:
            if (offset := await self.offset_of(symbol)) is not None:
                return offset
        return None

    def now(self, measured: int | None) -> int:
        return broker_time.server_clock(self._clock(), measured)

    def current_offset(self, measured: int | None) -> int:
        return broker_time.current_offset(self._clock(), measured)

    def to_utc(self, server_time: int | None, measured: int | None) -> int | None:
        return broker_time.to_utc(server_time, self._clock(), measured) if server_time else None
