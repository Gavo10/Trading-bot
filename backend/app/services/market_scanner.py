"""Busca zonas y señales de un símbolo al cerrar cada vela."""

import asyncio
import logging
from collections.abc import Sequence

from app.domain import youtube, zones
from app.domain.models import CHART_TIMEFRAMES, DAY_SECONDS, Bar, Zone
from app.domain.results import ChartLevels, PublicZone, Trend, WatchItem
from app.domain.scanning import analyze
from app.repositories.broker.interface import MarketData
from app.services.signal_service import SignalService

log = logging.getLogger(__name__)

# Velas de cada temporalidad, en el orden en que se revisan. En H4 no hay señales, solo tendencia y niveles, y en M1
# solo las de ICT del oro: le basta un día para el máximo y el mínimo de M15 de antes de su sesión. M5 no se ve en la
# gráfica y solo se revisa en los símbolos con estrategias de YouTube en M5: sus 5000 velas dan la EMA 50 de H1.
HISTORY_BARS = {"M15": 5000, "M30": 5000, "H1": 5000, "M1": 1500, "H4": 1000, "M5": 5000}
ZONE_BARS = {"H1": 2000, "H4": 1000}  # cubren de sobra los días que mira el agente
CHART_ONLY_ZONES = ("M1", "M15", "M30")  # solo se dibujan; en las de H1 y H4 también se buscan entradas


class MarketScanner:
    """Lo que enseña la gráfica, por temporalidad: `watch` (qué esperan los patrones), `trends`, `levels` y
    `chart_zones`. `zones`: las de H1 y H4, en las que se buscan entradas."""

    def __init__(self, market: MarketData, book: SignalService) -> None:
        self._market, self.book = market, book
        self.watch: dict[str, list[WatchItem]] = {}
        self.trends: dict[str, Trend | None] = {}
        self.levels: dict[str, ChartLevels] = {}
        self.chart_zones: dict[str, list[PublicZone]] = {}
        self.zones: list[Zone] = []
        self.zones_ready = False
        self._zones_time = 0
        self._zoned: dict[str, int] = {}  # temporalidad -> última vela cerrada con la que se calcularon sus zonas

    @property
    def active_zones(self) -> int:
        """Zonas vigentes en las que se buscan entradas."""
        since = self._zones_time - zones.AGENT_DAYS * DAY_SECONDS
        return sum(zone.end is None and zone.start >= since for zone in self.zones)

    async def scan(self) -> bool:
        """Primero las zonas: la vela de M15 que cierra con una de H1 ya debe verlas. Un fallo en una temporalidad no
        impide revisar las demás. True si cambió alguna señal."""
        try:
            await self._refresh_zones()
        except Exception:
            log.exception("Error al buscar las zonas de %s", self.book.symbol)
        changed = False
        for timeframe in HISTORY_BARS:
            if timeframe not in CHART_TIMEFRAMES and not youtube.for_symbol(self.book.spec.name, timeframe):
                continue
            try:
                changed |= await self._scan_signals(timeframe)
            except Exception:
                log.exception("Error al revisar las señales de %s %s", self.book.symbol, timeframe)
        return changed

    async def _scan_signals(self, timeframe: str) -> bool:
        book, name = self.book, self.book.spec.name
        recent = await self._market.bars(name, timeframe, 3)
        if len(recent) < 2:
            return False
        if not book.needs_analysis(timeframe, recent[-2].time):
            return book.on_tick(timeframe, recent)
        bars = await self._market.bars(name, timeframe, HISTORY_BARS[timeframe])
        analysis = await asyncio.to_thread(
            analyze, bars[:-1], timeframe, self.zones, book.spec, patterns_on=book.patterns_on
        )
        if analysis is None:
            return False
        if timeframe in CHART_TIMEFRAMES:
            self.watch[timeframe] = analysis.watch
            self.trends[timeframe] = analysis.trend
            self.levels[timeframe] = analysis.levels
        return book.on_closed_bars(timeframe, bars, analysis)

    async def _refresh_zones(self) -> None:
        """Las de H1 y H4, al cerrar cada vela de H1; las de las demás, al cerrar una suya. Si el terminal aún descarga
        el historial, se repite en la vuelta siguiente."""
        first, digits = zones.ZONE_TIMEFRAMES[0], self.book.spec.digits
        if closed := await self._newly_closed(first):
            found: list[Zone] = []
            complete = True
            for tf in zones.ZONE_TIMEFRAMES:
                bars, fine = await self._zone_bars(tf, ZONE_BARS[tf])
                complete &= len(bars) > 1 and fine != []
                tf_zones = await asyncio.to_thread(zones.find_zones, bars[:-1], tf, None, fine)
                found += tf_zones
                if len(bars) > 1:
                    self.chart_zones[tf] = zones.public(tf_zones, _drawn_since(tf, bars), digits)
                    self._zones_time = max(self._zones_time, bars[-1].time)
            self.zones = found
            if complete:
                self._zoned[first], self.zones_ready = closed, True
        for tf in CHART_ONLY_ZONES:
            if closed := await self._newly_closed(tf):
                bars, fine = await self._zone_bars(tf, zones.chart_bars(tf))
                if len(bars) > 1 and fine != []:
                    since = _drawn_since(tf, bars)
                    tf_zones = await asyncio.to_thread(zones.find_zones, bars[:-1], tf, since, fine)
                    self.chart_zones[tf] = zones.public(tf_zones, since, digits)
                    self._zoned[tf] = closed

    async def _newly_closed(self, tf: str) -> int | None:
        """Hora de la última vela cerrada, si sus zonas aún no se han calculado con ella."""
        recent = await self._market.bars(self.book.spec.name, tf, 2)
        return recent[-2].time if len(recent) == 2 and recent[-2].time != self._zoned.get(tf) else None

    async def _zone_bars(self, tf: str, count: int) -> tuple[list[Bar], list[Bar] | None]:
        """`count` velas cerradas y la que se forma, y las finas cerradas para el perfil de volumen: None si son las
        mismas y vacía si el terminal aún no las tiene."""
        name, fine_count = self.book.spec.name, zones.source_bars(tf, count)
        bars = await self._market.bars_history(name, tf, count + 1)
        if fine_count is None:
            return bars, None
        return bars, (await self._market.bars_history(name, zones.VOLUME_SOURCE[tf], fine_count + 1))[:-1]


def _drawn_since(tf: str, bars: Sequence[Bar]) -> int:
    return bars[-1].time - zones.ZONE_DAYS[tf] * DAY_SECONDS
