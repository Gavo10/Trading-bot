"""Lo que `order_service` y quien sigue las posiciones necesitan de quien lleva las operaciones."""

from typing import Protocol

from app.domain.broker import LostOpening, PositionStatus, SymbolSpec
from app.domain.models import Signal, TelegramTrade


class TradeBook(Protocol):
    """Las señales de un símbolo o las de Telegram. Solo cuentan las operaciones del modo actual."""

    @property
    def spec(self) -> SymbolSpec: ...

    def get(self, trade_id: str, /) -> Signal | TelegramTrade:
        """NotFoundError si ya no existe."""

    def open_tickets(self) -> dict[int, str]:
        """Las abiertas: ticket e identificador."""

    def known_tickets(self) -> set[int]:
        """Los de todas sus operaciones, también las cerradas."""

    def lost_openings(self) -> list[LostOpening]:
        """Órdenes de apertura en duda."""

    def give_up_opening(self, trade_id: str, /) -> bool:
        """Deja de buscar una orden en duda si ya pasó su plazo. True si ha pasado. No se volverá a enviar."""

    def update_position(self, trade_id: str, status: PositionStatus, /) -> bool: ...

    def set_close_at(
        self, trade_id: str, tp: int | None, /, *, final_tp: float | None = None, auto: bool = False
    ) -> None:
        """`final_tp`: el TP al que se vuelve al quitarlo; `auto`: lo puso el botón del símbolo."""

    def mark_closing(self, trade_id: str, /) -> None: ...
