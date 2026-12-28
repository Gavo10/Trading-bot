"""Órdenes con la librería MetaTrader5. `_send` es el único lugar del programa que llama a `order_send`."""

import logging
from typing import Any

from app.domain.broker import BotOpener, Fill
from app.domain.models import Side
from app.repositories.broker.errors import OrderOutcomeUnknownError, OrderRejectedError
from app.repositories.broker.mt5_account import MAGICS, Mt5Account
from app.repositories.broker.rules import COMMENT_LENGTH, Levels, entry_levels, fixed_levels, levels_at_distance

log = logging.getLogger(__name__)

DEVIATION_POINTS = 20  # deslizamiento máximo al abrir o cerrar

# Bits de symbol_info().filling_mode. La librería no los define.
_SYMBOL_FILLING_FOK = 1
_SYMBOL_FILLING_IOC = 2

# Respuestas (TRADE_RETCODE_*) con las que se sabe que la petición no se ejecutó. Cualquier otra deja la duda: 10010
# (ejecutada en parte), 10011 (error al procesarla), 10012 (tiempo agotado), 10023 (la orden cambió de estado), 10028
# (en proceso), 10031 (sin conexión con el servidor) y las que no estén documentadas.
_REFUSED = {10004, 10006, 10007, *range(10013, 10023), *range(10024, 10028), 10029, 10030}
_REFUSED |= {*range(10032, 10037), *range(10038, 10047)}

# Si order_send no devuelve nada, solo estos errores de la librería aseguran que la petición no salió: parámetros no
# válidos, operación no admitida y trading algorítmico desactivado. Los de comunicación con el terminal no lo aseguran.
_NOT_SENT = {-2, -7, -8}

_ALGO_OFF = (
    "Activa el trading algorítmico en MetaTrader 5 (Ctrl+E, o el botón «Algo Trading» / «Trading algorítmico» de la "
    "barra superior) para que el programa pueda abrir y cerrar operaciones."
)
_REAL_ACCOUNT = (
    "La cuenta abierta en MetaTrader 5 no es demo y el programa no tiene permiso para operar en ella: no se ha enviado "
    "nada. Para permitirlo, pon ALLOW_REAL_ACCOUNT=true en .env y reinicia."
)
_CHECK_FIRST = "Puede que se haya ejecutado: compruébalo en MetaTrader antes de repetirla."


class Mt5Orders(Mt5Account):
    ORDER_OPERATIONS = ("open_by_distance", "open_at_levels", "modify_position", "close_position")
    OPERATIONS = (*Mt5Account.OPERATIONS, *ORDER_OPERATIONS)

    def open_by_distance(
        self,
        symbol: str,
        side: Side,
        lot: float,
        sl_distance: float,
        tp_distance: float,
        comment: str,
        opener: BotOpener,
    ) -> Fill:
        return self._open(symbol, side, lot, levels_at_distance(side, sl_distance, tp_distance), comment, opener)

    def open_at_levels(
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
        return self._open(symbol, side, lot, fixed_levels(side, sl, tp, skip_if_reached), comment, opener)

    def _open(self, symbol: str, side: Side, lot: float, levels: Levels, comment: str, opener: BotOpener) -> Fill:
        terminal, account = self._mt5.terminal_info(), self._mt5.account_info()
        info, tick = self._mt5.symbol_info(symbol), self._mt5.symbol_info_tick(symbol)
        if terminal is None or account is None or info is None or tick is None:
            raise self._no_response()
        self._check_can_open(terminal, account, symbol)
        buy = side == "long"
        price = tick.ask if buy else tick.bid
        sl, tp = entry_levels(levels, price, info.digits, info.trade_stops_level * info.point)
        market = self._market_request(info, symbol, lot, comment, MAGICS[opener], buy=buy, price=price)
        request = {**market, "sl": sl, "tp": tp}
        self._check(request, "la orden")
        result = self._send(request, "No se pudo enviar la orden", "MetaTrader rechazó la orden")
        kind = "compra" if buy else "venta"
        log.info("Orden abierta: %s %s lotes de %s a %s (orden #%s)", kind, lot, symbol, result.price, result.order)
        return self._fill_of_order(result.order) or Fill(
            result.order, result.price or price, sl, tp, result.volume or lot, tick.time
        )

    def _check_can_open(self, terminal: Any, account: Any, symbol: str) -> None:
        if not terminal.trade_allowed:
            raise OrderRejectedError(_ALGO_OFF)
        if not account.trade_allowed or not account.trade_expert:
            raise OrderRejectedError(
                "Tu cuenta no permite operar desde programas (el broker tiene desactivado el trading automático)."
            )
        netting = account.margin_mode == self._mt5.ACCOUNT_MARGIN_MODE_RETAIL_NETTING
        if netting and self._mt5.positions_get(symbol=symbol):
            raise OrderRejectedError(
                f"Tu cuenta es de tipo netting y ya tiene una posición abierta en {symbol}: otra orden la modificaría "
                "en vez de abrir una nueva. Ciérrala antes de abrir otra (puedes hacerlo aquí con «Cerrar»)."
            )

    def modify_position(self, ticket: int, sl: float, tp: float) -> bool:
        positions = self._mt5.positions_get(ticket=ticket)
        if positions is None:
            raise self._no_response()
        if not positions:
            return False
        position = positions[0]
        info = self._mt5.symbol_info(position.symbol)
        if info is None:
            raise self._no_response()
        sl, tp = round(sl, info.digits), round(tp, info.digits)
        if (sl, tp) == (round(position.sl, info.digits), round(position.tp, info.digits)):
            return True
        request = {
            "action": self._mt5.TRADE_ACTION_SLTP,
            "symbol": position.symbol,
            "position": ticket,
            "sl": sl,
            "tp": tp,
            "magic": position.magic,
        }
        self._send(
            request,
            "No se pudo modificar la posición",
            "MetaTrader rechazó el cambio de SL/TP",
            also_done=(self._mt5.TRADE_RETCODE_NO_CHANGES,),
        )
        log.info("Posición #%s: SL %s, TP %s", ticket, sl, tp)
        return True

    def close_position(self, ticket: int, comment: str, volume: float | None = None) -> bool:
        terminal = self._mt5.terminal_info()
        positions = self._mt5.positions_get(ticket=ticket)
        if terminal is None or positions is None:
            raise self._no_response()
        if not positions:
            return False
        if not terminal.trade_allowed:
            raise OrderRejectedError(_ALGO_OFF)
        position = positions[0]
        symbol = position.symbol
        info, tick = self._mt5.symbol_info(symbol), self._mt5.symbol_info_tick(symbol)
        if info is None or tick is None:
            raise self._no_response()
        was_buy = self._position_side(position) == "long"
        lots = position.volume if volume is None else min(volume, position.volume)
        price = tick.bid if was_buy else tick.ask
        market = self._market_request(info, symbol, lots, comment, MAGICS["app"], buy=not was_buy, price=price)
        request = {**market, "position": position.ticket}
        self._check(request, "el cierre")
        result = self._send(request, "No se pudo enviar el cierre", "MetaTrader rechazó el cierre")
        log.info("Posición #%s cerrada a %s (%s de %s lotes)", ticket, result.price, lots, position.volume)
        return True

    def _market_request(
        self, info: Any, symbol: str, lot: float, comment: str, magic: int, *, buy: bool, price: float
    ) -> dict[str, object]:
        return {
            "action": self._mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": lot,
            "type": self._mt5.ORDER_TYPE_BUY if buy else self._mt5.ORDER_TYPE_SELL,
            "price": price,
            "deviation": DEVIATION_POINTS,
            "magic": magic,
            "comment": comment[:COMMENT_LENGTH],
            "type_time": self._mt5.ORDER_TIME_GTC,
            "type_filling": self._filling_mode(info),
        }

    def _filling_mode(self, info: Any) -> int:
        if info.filling_mode & _SYMBOL_FILLING_FOK:
            return int(self._mt5.ORDER_FILLING_FOK)
        if info.filling_mode & _SYMBOL_FILLING_IOC:
            return int(self._mt5.ORDER_FILLING_IOC)
        return int(self._mt5.ORDER_FILLING_RETURN)

    def _check(self, request: dict[str, object], what: str) -> None:
        check = self._mt5.order_check(request)
        if check is None:
            raise OrderRejectedError(f"No se pudo validar {what}: {self._last_error()}")
        if check.retcode != 0:
            raise OrderRejectedError(f"MetaTrader no aceptaría {what}: {check.comment} (código {check.retcode}).")

    def _send(self, request: dict[str, object], not_sent: str, refused: str, also_done: tuple[int, ...] = ()) -> Any:
        """Comprueba la cuenta cada vez, porque se puede cambiar en el terminal con el programa en marcha."""
        account = self._mt5.account_info()
        if account is None:
            raise self._no_response()
        if not self._is_demo(account) and not self._config.allow_real_account:
            raise OrderRejectedError(_REAL_ACCOUNT)
        result = self._mt5.order_send(request)
        if result is None:
            message = f"{not_sent}: {self._last_error()}"
            if self._mt5.last_error()[0] in _NOT_SENT:
                raise OrderRejectedError(message)
            raise OrderOutcomeUnknownError(f"{message}. {_CHECK_FIRST}")
        if result.retcode in (self._mt5.TRADE_RETCODE_DONE, self._mt5.TRADE_RETCODE_PLACED, *also_done):
            return result
        reason = f"{result.comment} (código {result.retcode})."
        if result.retcode in _REFUSED:
            raise OrderRejectedError(f"{refused}: {reason}")
        raise OrderOutcomeUnknownError(f"MetaTrader no confirmó la orden: {reason} {_CHECK_FIRST}")

    def _no_response(self) -> OrderRejectedError:
        return OrderRejectedError(f"MetaTrader 5 no responde: {self._last_error()}")
