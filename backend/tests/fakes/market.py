"""Fuente de mercado falsa (`MarketData`) con los precios que ponga cada prueba."""

from app.domain.broker import Quote, SymbolSpec, TerminalStatus
from app.domain.models import Bar

START = 1768399200  # múltiplo de 60: empieza una vela M1

GOLD = SymbolSpec(
    name="XAUUSD+",
    digits=2,
    point=0.01,
    volume_min=0.01,
    volume_max=50.0,
    volume_step=0.01,
    contract_size=100.0,
    currency_profit="USD",
    stops_level=20,
)


class FakeMarket:
    """`responds=False`: se perdió la conexión."""

    def __init__(self) -> None:
        self.responds = True
        self.now = Quote(2650.0, 2650.2, START)
        self.minutes: list[Bar] = []

    def move(self, bid: float, seconds: int = 1) -> None:
        """Cambia el precio pasados unos segundos, con el mismo spread de 0,20."""
        self.now = Quote(bid, round(bid + 0.2, 2), self.now.time + seconds)

    async def connect(self) -> dict[str, SymbolSpec]:
        return {"XAUUSD": GOLD}

    async def reconnect(self) -> bool:
        return self.responds

    async def shutdown(self) -> None:
        self.responds = False

    async def terminal_status(self) -> TerminalStatus:
        return TerminalStatus(self.responds, self.responds)

    async def symbol_spec(self, symbol: str) -> SymbolSpec | None:
        return GOLD if self.responds and symbol == GOLD.name else None

    async def quote(self, symbol: str, *, urgent: bool = False) -> Quote | None:
        return self.now if self.responds and symbol == GOLD.name else None

    async def bars(self, symbol: str, timeframe: str, count: int) -> list[Bar]:
        return self.minutes[-count:]

    async def bars_before(self, symbol: str, timeframe: str, before: int, count: int) -> list[Bar]:
        return [bar for bar in self.minutes if bar.time < before][-count:]

    async def bars_range(self, symbol: str, timeframe: str, start: int, end: int) -> list[Bar]:
        return [bar for bar in self.minutes if start <= bar.time <= end]

    async def bars_history(self, symbol: str, timeframe: str, want: int) -> list[Bar]:
        return self.minutes[-want:]

    async def max_bars(self) -> int | None:
        return 100_000
