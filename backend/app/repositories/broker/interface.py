"""Lo que la aplicación usa de MetaTrader. Los datos de mercado van aparte de la cuenta y las órdenes, y las
órdenes aparte de las lecturas, para que solo las tenga quien puede enviarlas.

Cualquier método puede lanzar BrokerConnectionError. `urgent` adelanta una lectura a las de fondo, para lo que pide el
usuario; las órdenes siempre lo son."""

from collections.abc import Collection
from datetime import date
from typing import Protocol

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


class MarketData(Protocol):
    """Conexión, símbolos y precios. Las velas van de la más antigua a la más reciente, que es la que se está formando;
    sin historial, o mientras se descarga, la lista está vacía."""

    async def connect(self) -> dict[str, SymbolSpec]:
        """Fichas de los símbolos configurados, por su nombre del `.env`. Falla si falta el principal."""

    async def reconnect(self) -> bool:
        """Reinicia la conexión tras perder el terminal. True si lo logra."""

    async def shutdown(self) -> None:
        """Cierra la conexión cuando acabe lo que esté en curso."""

    async def terminal_status(self) -> TerminalStatus: ...

    async def symbol_spec(self, symbol: str) -> SymbolSpec | None:
        """Ficha actual de un símbolo, por su nombre en el broker. None si no responde."""

    async def quote(self, symbol: str, *, urgent: bool = False) -> Quote | None:
        """None si se perdió la conexión."""

    async def bars(self, symbol: str, timeframe: str, count: int) -> list[Bar]: ...

    async def bars_before(self, symbol: str, timeframe: str, before: int, count: int) -> list[Bar]:
        """Hasta `count` velas que abrieron antes de `before`."""

    async def bars_range(self, symbol: str, timeframe: str, start: int, end: int) -> list[Bar]:
        """Velas que abrieron entre `start` y `end`, incluidos."""

    async def bars_history(self, symbol: str, timeframe: str, want: int) -> list[Bar]:
        """Como `bars`, pero si se piden más de las que deja leer el terminal («Máx. barras») da las que haya."""

    async def max_bars(self) -> int | None:
        """Velas por temporalidad que deja leer el terminal («Máx. barras»)."""


class AccountReader(Protocol):
    """Cuenta y posiciones, sin las órdenes. Una lectura da None si no se pudo hacer."""

    async def account(self) -> Account | None: ...

    async def positions(self, symbol: str, *, urgent: bool = False) -> list[Position] | None: ...

    async def position_status(self, ticket: int, *, urgent: bool = False) -> PositionStatus | None:
        """None también si la posición ya no está abierta y su cierre aún no aparece en el historial."""

    async def trade_history(self) -> list[AccountTrade] | None:
        """Todas las operaciones de la cuenta: primero las abiertas y después las cerradas más recientes."""

    async def daily_between(self, symbol: str, first: date, last: date) -> DailyResults | None:
        """Como `daily_results`, de `first` a `last` (días del servidor), ambos incluidos."""

    async def daily_results(self, symbol: str, days: int) -> DailyResults | None:
        """Resultado de los últimos `days` días, incluido hoy. `symbol` solo sirve para saber qué día es en el
        servidor. Los grupos cuentan quién abrió la posición, no quién la cerró."""

    async def find_fill(
        self,
        symbol: str,
        side: Side,
        opener: BotOpener,
        comment: str,
        since: int,
        exclude: Collection[int] = (),
    ) -> Fill | None:
        """Busca la apertura que quedó en duda: la de ese símbolo, lado y `opener` hecha desde `since` (hora del
        servidor leída antes de enviarla), siga abierta o no. De una ya cerrada, `sl` y `tp` son 0. `exclude`: tickets
        que ya se sabe de quién son.

        None significa que aún no aparece. El broker puede tardar en ejecutarla: hay que repetir la búsqueda antes de
        darla por no enviada. Sin conexión lanza BrokerConnectionError."""


class Trading(AccountReader, Protocol):
    """Además, las órdenes. Lanzan OrderRejectedError si no entraron y OrderOutcomeUnknownError si no se sabe. Nunca se
    reintentan solas."""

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
        """Abre a mercado con el SL y el TP a esas distancias del precio de entrada."""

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
        """Abre a mercado con SL y TP fijos: una señal de Telegram o una operación abierta a mano en la página
        (`opener`). La rechaza si el precio ya pasó alguno de ellos o `skip_if_reached` (el TP1 de la señal)."""

    async def modify_position(self, ticket: int, sl: float, tp: float) -> bool:
        """False si la posición ya no está abierta."""

    async def close_position(self, ticket: int, comment: str, volume: float | None = None) -> bool:
        """Cierra a mercado la posición, o solo `volume` lotes. False si ya no estaba abierta."""
