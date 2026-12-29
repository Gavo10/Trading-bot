"""Agentes: sus casillas y qué señales abre cada uno.

- patterns (Pullback, RSI y Ruptura): no abre nada, decide si salen sus señales;
- zones (Order Blocks y FVG): abre las suyas;
- ict (ICT del oro): abre las suyas;
- caja, apertura935, rsi_soporte, ema_pullback y ema_pivotes (las de YouTube): cada uno abre las suyas;
- auto (Ejecutar solas): abre las de cualquier estrategia;
- telegram: solo su casilla; sus órdenes no pasan por aquí.
"""

import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace

from app.domain import backtest, ict, patterns, youtube, zones
from app.domain.models import AgentName, AgentSettings, Signal
from app.domain.results import MonteCarlo
from app.repositories.settings import AgentRepository
from app.services.errors import NotAllowedError
from app.services.order_service import BROKER_ERRORS, OrderFailure, OrderService
from app.services.signal_service import SignalService

log = logging.getLogger(__name__)

BacktestResults = Callable[[str], Mapping[tuple[str, str], MonteCarlo] | None]
"""Resultado de cada (estrategia, temporalidad) de un símbolo, o None si aún no se ha calculado."""

# Qué abre cada uno; None: todo.
_OPENERS: dict[AgentName, tuple[str, ...] | None] = {
    "zones": zones.SETUPS,
    "ict": (ict.SETUP,),
    **{s.agent: (s.setup,) for s in youtube.STRATEGIES},
    "auto": None,
}


@dataclass(frozen=True, slots=True)
class AgentRules:
    """Límites de los agentes que abren solos. `gate`: qué veredicto del backtest dejan pasar (None: cualquiera);
    `min_probability` y `min_samples`: además, en «Ejecutar solas», solo las de probabilidad mayor y con esos casos."""

    gate: backtest.Gate | None = "no_perdedora"
    min_probability: float | None = None
    min_samples: int = 0


class AgentService:
    def __init__(
        self,
        repository: AgentRepository,
        books: Mapping[str, SignalService],
        orders: OrderService,
        results: BacktestResults,
        rules: AgentRules | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.settings: AgentSettings = repository.load(books)
        self.rules = rules or AgentRules()
        self._repository, self._books, self._orders, self._results, self._clock = (
            *(repository, books, orders, results),
            clock,
        )
        self._since = dict.fromkeys(_OPENERS, clock())  # cada agente solo abre lo que aparece con su casilla marcada
        self._apply_patterns()
        for symbol, book in books.items():
            book.close_at = self.settings.close_at_all.get(symbol)

    # ---------- Ajustes ----------

    def set_enabled(self, agent: AgentName, enabled: bool) -> None:
        """OSError si no se puede guardar; el cambio vale igual mientras el programa siga abierto."""
        if enabled and not self.settings.enabled[agent]:
            self._since[agent] = self._clock()
        self.settings = replace(self.settings, enabled={**self.settings.enabled, agent: enabled})
        if agent == "patterns":
            self._apply_patterns()
        log.info("Agente %s %s", agent, "activado" if enabled else "desactivado")
        self._repository.save(self.settings)

    def _apply_patterns(self) -> None:
        """Con la casilla apagada no salen señales de esos patrones y se quitan las que nadie abrió."""
        for book in self._books.values():
            book.patterns_on = self.settings.enabled["patterns"]
            if not book.patterns_on:
                book.drop_unexecuted(patterns.PATTERNS)

    async def set_close_at_all(self, symbol: str, tp: int | None) -> list[OrderFailure]:
        """Botón TP1, TP2 o TP3 de un símbolo: vale para las abiertas y para las que se abran. Devuelve las que no se
        pudieron cambiar."""
        if tp not in (None, 1, 2, 3):
            raise NotAllowedError("Elige TP1, TP2 o TP3.")
        choices = {key: value for key, value in self.settings.close_at_all.items() if key != symbol}
        self.settings = replace(self.settings, close_at_all=choices | ({symbol: tp} if tp else {}))
        book = self._books[symbol]
        book.close_at = tp
        self._repository.save(self.settings)
        log.info("Botón TP de %s: %s", symbol, f"TP{tp}" if tp else "apagado")
        return await self._orders.close_all_at(book, tp)

    # ---------- Abrir solos ----------

    async def run(self, book: SignalService) -> bool:
        """Abre las señales nuevas que le tocan a cada agente. Cada uno intenta cada señal una vez; si no la abre, deja
        el motivo en su tarjeta. True si cambió alguna."""
        changed = False
        for agent, setups in _OPENERS.items():
            if not self.settings.enabled[agent] or self._orders.busy:
                continue
            limits = (self.rules.min_probability, self.rules.min_samples) if agent == "auto" else ()
            for signal_id in book.take_for_agent(agent, setups, self._since[agent], *limits):
                await self._try(book, signal_id, agent)
                changed = True
        return changed

    async def _try(self, book: SignalService, signal_id: str, agent: AgentName) -> None:
        signal = book.get(signal_id)
        if reason := self._strategy_busy(book, signal) or self._not_profitable(book, signal):
            book.set_note(signal_id, f"No se abrió sola: {reason}")
            return
        try:
            await self._orders.open_signal(book, signal_id, agent)
        except (NotAllowedError, *BROKER_ERRORS) as error:
            log.info("Agente %s: no abrió %s: %s", agent, signal_id, error)
            if book.get(signal_id).opening is None:  # si está en duda, su aviso ya lo dice
                text = str(error)
                if "netting" in text:
                    text = "ya hay una posición abierta (la cuenta netting solo permite una)"
                book.set_note(signal_id, f"El agente no la abrió: {text}")

    @staticmethod
    def _strategy_busy(book: SignalService, signal: Signal) -> str | None:
        """Una operación a la vez por estrategia, temporalidad y símbolo, la abriera quien la abriera. Cuentan las que
        están en duda. Sin esto, cada vela de una ruptura larga abriría otra igual. Las de YouTube no: sus reglas ya dan
        una entrada por cada ocasión y su backtest cuenta varias abiertas a la vez."""
        if signal.setup in youtube.SETUPS:
            return None
        for other in (*book.open_signals(), *book.doubtful()):
            if other.id != signal.id and (other.setup, other.timeframe) == (signal.setup, signal.timeframe):
                return (
                    f"ya hay una operación de {other.setup_name} {other.timeframe} abierta en {book.symbol} (una a la"
                    " vez por estrategia)"
                )
        return None

    def _not_profitable(self, book: SignalService, signal: Signal) -> str | None:
        if self.rules.gate is None:
            return None
        results = self._results(book.symbol)
        if results is None:
            return "aún se está calculando el backtest con Monte Carlo"
        name = zones.KIND_NAMES.get(signal.setup) or patterns.SETUP_NAMES.get(signal.setup, signal.setup)  # type: ignore[call-overload]
        what = f"{name} en {signal.timeframe} de {book.symbol}"
        return backtest.gate_reason(results.get((signal.setup, signal.timeframe)), what, self.rules.gate)
