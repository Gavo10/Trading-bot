"""Conexión y datos de mercado con la librería MetaTrader5, que llega como argumento: solo la importa `mt5_child`.

La librería tiene una única conexión por proceso, bloquea mientras espera al terminal y no lanza errores: devuelve None
y deja el motivo en `last_error`."""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from pydantic import SecretStr

from app.domain.broker import Quote, SymbolSpec, TerminalStatus
from app.domain.models import TIMEFRAME_SECONDS, Bar
from app.repositories.broker.errors import BrokerConnectionError

log = logging.getLogger(__name__)

_FEWEST_BARS = 1000  # desde aquí ya no se prueba con menos


@dataclass(frozen=True, slots=True, kw_only=True)
class Mt5Config:
    """`trading`: si el proceso puede enviar órdenes. Sin él tampoco se inicia sesión: cambiaría la cuenta del terminal,
    que puede estar usando otro programa."""

    symbol: str
    symbols: tuple[str, ...]
    trading: bool = False
    allow_real_account: bool = False
    path: str | None = None
    login: int | None = None
    password: SecretStr | None = None
    server: str | None = None


class Mt5Market:
    OPERATIONS: tuple[str, ...] = (
        *("connect", "reconnect", "terminal_status", "symbol_spec", "quote"),
        *("bars", "bars_before", "bars_range", "bars_history", "max_bars"),
    )

    def __init__(self, mt5: Any, config: Mt5Config) -> None:
        self._mt5 = mt5
        self._config = config
        self._timeframes = {name: getattr(mt5, f"TIMEFRAME_{name}") for name in TIMEFRAME_SECONDS}

    # ---------- Conexión ----------

    def connect(self) -> dict[str, SymbolSpec]:
        if not self._mt5.initialize(**self._options()):
            error = self._last_error()
            self._mt5.shutdown()
            raise BrokerConnectionError(f"No se pudo conectar con MetaTrader 5: {error}")
        account = self._mt5.account_info()
        if account is None:
            raise BrokerConnectionError(
                "MetaTrader 5 está abierto pero no hay ninguna cuenta iniciada. "
                "Inicia sesión en el terminal o rellena MT5_LOGIN/MT5_PASSWORD/MT5_SERVER en .env."
            )
        specs = {}
        for base in self._config.symbols:
            try:
                specs[base] = self._activate(base)
            except BrokerConnectionError as error:
                if base == self._config.symbol:
                    raise
                log.warning("%s Se sigue sin %s.", error, base)
        log.info(
            "Conectado a la cuenta %s (%s, %s) · símbolos %s",
            account.login,
            account.server,
            "demo" if self._is_demo(account) else "REAL",
            ", ".join(spec.name for spec in specs.values()),
        )
        return specs

    def _options(self) -> dict[str, object]:
        config = self._config
        options: dict[str, object] = {"path": config.path} if config.path else {}
        if config.trading and config.login:
            password = config.password.get_secret_value() if config.password else ""
            options.update(login=config.login, password=password, server=config.server or "")
        return options

    def _is_demo(self, account: Any) -> bool:
        """Todo lo que no sea demo cuenta como real, también las cuentas de concurso."""
        return bool(account.trade_mode == self._mt5.ACCOUNT_TRADE_MODE_DEMO)

    def reconnect(self) -> bool:
        self.shutdown()
        try:
            self.connect()
        except BrokerConnectionError as error:
            log.warning("%s", error)
            return False
        return True

    def shutdown(self) -> None:
        self._mt5.shutdown()

    def terminal_status(self) -> TerminalStatus:
        info = self._mt5.terminal_info()
        return TerminalStatus(responds=info is not None, connected=bool(info and info.connected))

    def _last_error(self) -> str:
        code, message = self._mt5.last_error()
        return f"{message} (código {code})"

    # ---------- Símbolos ----------

    def _activate(self, base: str) -> SymbolSpec:
        """Busca cómo llama el broker al símbolo y lo activa en Observación del mercado, para recibir sus precios."""
        name = base if self._mt5.symbol_info(base) is not None else self._similar_name(base)
        if not self._mt5.symbol_select(name, True):
            raise BrokerConnectionError(f"No se pudo activar {name} en Observación del mercado: {self._last_error()}")
        spec = self.symbol_spec(name)
        if spec is None:
            raise BrokerConnectionError(f"No se pudo leer la ficha de {name}: {self._last_error()}")
        return spec

    def _similar_name(self, base: str) -> str:
        candidates = self._mt5.symbols_get(f"*{base}*") or ()
        names = [symbol.name for symbol in candidates if symbol.name.upper().startswith(base.upper())]
        if not names:
            raise BrokerConnectionError(f"Tu cuenta no tiene ningún símbolo que empiece por {base}.")
        return str(min(names, key=len))

    def symbol_spec(self, symbol: str) -> SymbolSpec | None:
        info = self._mt5.symbol_info(symbol)
        if info is None:
            return None
        return SymbolSpec(
            name=symbol,
            digits=info.digits,
            point=info.point,
            volume_min=info.volume_min,
            volume_max=info.volume_max,
            volume_step=info.volume_step,
            contract_size=info.trade_contract_size,
            currency_profit=info.currency_profit,
            stops_level=info.trade_stops_level,
        )

    # ---------- Precios ----------

    def quote(self, symbol: str) -> Quote | None:
        tick = self._mt5.symbol_info_tick(symbol)
        return None if tick is None else Quote(tick.bid, tick.ask, int(tick.time))

    def bars(self, symbol: str, timeframe: str, count: int) -> list[Bar]:
        return _to_bars(self._mt5.copy_rates_from_pos(symbol, self._timeframes[timeframe], 0, count))

    def bars_before(self, symbol: str, timeframe: str, before: int, count: int) -> list[Bar]:
        rates = self._mt5.copy_rates_from(symbol, self._timeframes[timeframe], before - 1, count)
        return [bar for bar in _to_bars(rates) if bar.time < before]

    def bars_range(self, symbol: str, timeframe: str, start: int, end: int) -> list[Bar]:
        return _to_bars(self._mt5.copy_rates_range(symbol, self._timeframes[timeframe], start, end))

    def bars_history(self, symbol: str, timeframe: str, want: int) -> list[Bar]:
        """Si se piden más velas que «Máx. barras», la librería no da las que hay, sino ninguna. Puede pasar lo mismo si
        el terminal tiene menos, así que se van pidiendo menos."""
        limit = self.max_bars()
        count = min(want, limit - 1) if limit and limit > 1 else want
        while not (bars := self.bars(symbol, timeframe, count)) and count > _FEWEST_BARS:
            count = int(count * 0.7)
        return bars

    def max_bars(self) -> int | None:
        info = self._mt5.terminal_info()
        return info.maxbars if info else None


def _to_bars(rates: Iterable[Any] | None) -> list[Bar]:
    if rates is None:
        return []
    return [
        Bar(
            time=int(rate["time"]),
            open=float(rate["open"]),
            high=float(rate["high"]),
            low=float(rate["low"]),
            close=float(rate["close"]),
            volume=int(rate["tick_volume"]),
            spread=int(rate["spread"]),
        )
        for rate in rates
    ]
