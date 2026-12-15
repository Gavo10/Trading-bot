"""La aplicación entera con un mercado inventado que se mueve, para revisar la página sin MetaTrader.

Uso, desde `backend/`: python -m tests.demo [puerto]

No puede enviar órdenes: no hay ninguna conexión con MetaTrader ni con Telegram, y las operaciones se simulan. Los datos
van a una carpeta temporal que se borra al cerrar.
"""

import asyncio
import json
import logging
import random
import sys
import tempfile
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

from app.assembly import Services, create_services, data_paths, running
from app.core.config import Settings
from app.core.logging import configure_logging
from app.domain import exits, lifecycle
from app.domain.broker import BotOpener, Position, Quote, SymbolSpec, TerminalStatus
from app.domain.models import SIDES, TIMEFRAME_SECONDS, Bar, ChannelMessage, Setup, SetupKind, Side, Zone, direction
from app.main import serve
from app.repositories.broker.factory import Broker
from app.repositories.broker.simulated import _CODEC, SimulatedPosition, SimulatedTrading
from app.repositories.files import write_json
from app.repositories.telegram_client import TelegramStatus
from app.services.signal_service import SignalService
from tests.characterization.candles import M1, M5, M15, MARKETS, Market, history, resample

log = logging.getLogger("demo")

PORT = 8011
SERVER_AHEAD = 2 * 3600  # la hora del servidor va dos horas por delante de UTC
MINUTE_DAYS = 12
CHANNELS = ("FX KINGS - PULSE", "FX KINGS - LONDRES", "FX KINGS - NEW YORK")
SETUPS: tuple[tuple[SetupKind, str], ...] = (("pullback", "M15"), ("rsi", "M30"), ("breakout", "H1"), ("ob", "M15"))
PAST_TRADES: tuple[tuple[BotOpener, str], ...] = (
    *(("app", "bot pullback M15"), ("auto", "agente breakout H1"), ("zones", "agente ob H1>M15")),
    *(("zones", "agente fvg H4>M30"), ("telegram", "tg PULSE 3"), ("telegram", "tg LONDRES")),
)


def server_now() -> int:
    return int(time.time()) + SERVER_AHEAD


class SymbolPrices:
    """Velas de un símbolo hasta ahora. Al leerlas, el precio avanza un paso por cada segundo que haya pasado."""

    def __init__(self, market: Market) -> None:
        self.market = market
        self.spec = SymbolSpec(
            name=f"{market.name}+",
            digits=market.digits,
            point=market.point,
            volume_min=0.01,
            volume_max=50.0,
            volume_step=0.01,
            contract_size=market.contract,
            currency_profit="USD",
            stops_level=0,
        )
        self._rng = random.Random(market.seed)
        self._now = server_now()
        candles = history(market)
        shift = self._now - self._now % M5 - candles[-1]["time"]
        fine = [candle | {"time": candle["time"] + shift} for candle in candles]
        self.series = {
            tf: [Bar(**candle) for candle in resample(fine, step)]
            for tf, step in TIMEFRAME_SECONDS.items()
            if step > M1
        }
        self.series["M1"] = [bar for candle in self.series["M5"][-MINUTE_DAYS * 288 :] for bar in _split(candle)]
        self.price = fine[-1]["close"]

    def advance(self) -> None:
        now = server_now()
        for second in range(self._now + 1, now + 1):
            step = self.market.volatility * 0.07 * (self._rng.random() - 0.5)
            self.price = round(self.price + step, self.market.digits)
            for timeframe, bars in self.series.items():
                self._update(bars, second - second % TIMEFRAME_SECONDS[timeframe])
        self._now = now

    def _update(self, bars: list[Bar], start: int) -> None:
        last, price = bars[-1], self.price
        if start > last.time:
            bars.append(Bar(start, price, price, price, price, 1, self.market.spread))
        else:
            high, low = max(last.high, price), min(last.low, price)
            bars[-1] = replace(last, high=high, low=low, close=price, volume=last.volume + 1)

    @property
    def quote(self) -> Quote:
        ask = round(self.price + self.market.spread * self.spec.point, self.market.digits)
        return Quote(self.price, ask, self._now)


def _split(bar: Bar) -> list[Bar]:
    """Cinco velas de M1 con el mismo recorrido que una de M5."""
    points = (bar.open, bar.low, bar.high, bar.low, bar.high, bar.close)
    return [
        Bar(bar.time + i * M1, a, max(a, b), min(a, b), b, bar.volume // 5 + 1, bar.spread)
        for i, (a, b) in enumerate(pairwise(points))
    ]


class DemoMarket:
    """`MarketData` con tres símbolos inventados."""

    def __init__(self) -> None:
        self.symbols = {market.name: SymbolPrices(market) for market in MARKETS}
        self._by_name = {prices.spec.name: prices for prices in self.symbols.values()}

    def _series(self, symbol: str, timeframe: str) -> list[Bar]:
        if symbol not in self._by_name:
            return []
        self._by_name[symbol].advance()
        return self._by_name[symbol].series[timeframe]

    async def connect(self) -> dict[str, SymbolSpec]:
        return {name: prices.spec for name, prices in self.symbols.items()}

    async def reconnect(self) -> bool:
        return True

    async def shutdown(self) -> None: ...

    async def terminal_status(self) -> TerminalStatus:
        return TerminalStatus(responds=True, connected=True)

    async def symbol_spec(self, symbol: str) -> SymbolSpec | None:
        return self._by_name[symbol].spec if symbol in self._by_name else None

    async def quote(self, symbol: str, *, urgent: bool = False) -> Quote | None:
        if symbol not in self._by_name:
            return None
        self._by_name[symbol].advance()
        return self._by_name[symbol].quote

    async def bars(self, symbol: str, timeframe: str, count: int) -> list[Bar]:
        return self._series(symbol, timeframe)[-count:]

    async def bars_history(self, symbol: str, timeframe: str, want: int) -> list[Bar]:
        return await self.bars(symbol, timeframe, want)

    async def bars_before(self, symbol: str, timeframe: str, before: int, count: int) -> list[Bar]:
        return [bar for bar in self._series(symbol, timeframe) if bar.time < before][-count:]

    async def bars_range(self, symbol: str, timeframe: str, start: int, end: int) -> list[Bar]:
        return [bar for bar in self._series(symbol, timeframe) if start <= bar.time <= end]

    async def max_bars(self) -> int | None:
        return 100_000


class DemoTrading(SimulatedTrading):
    """Con posiciones que parecen abiertas desde el celular: las que llevan PHONE de comentario."""

    PHONE = "celular"

    async def positions(self, symbol: str, *, urgent: bool = False) -> list[Position] | None:
        found = await super().positions(symbol, urgent=urgent)
        return found and [
            replace(p, origin="mobile") if self._positions[p.ticket].comment == self.PHONE else p for p in found
        ]


# ---------- Lo que ya había ----------


def past_trades(market: DemoMarket, rng: random.Random) -> list[SimulatedPosition]:
    """Operaciones cerradas de las últimas semanas, con los precios que tenía el mercado."""
    trades = []
    for number in range(90):
        opener, comment = rng.choice(PAST_TRADES)
        symbol = "XAUUSD" if opener == "telegram" else rng.choice(list(market.symbols))
        prices, side = market.symbols[symbol], rng.choice(SIDES)
        bars = prices.series["M5"]
        first = rng.randrange(len(bars) - 12_000, len(bars) - 300)
        ladder = exits.plan(side, bars[first].open, prices.market.volatility * 2)
        trade = SimulatedPosition(
            ticket=-(number + 1),
            symbol=prices.spec.name,
            side=side,
            opener=opener,
            comment=comment,
            volume=0.03,
            contract_size=prices.spec.contract_size,
            entry=ladder.entry,
            sl=ladder.sl,
            tp=ladder.tps[-1],
            sl_open=ladder.sl,
            tp_open=ladder.tps[-1],
            open_time=bars[first].time,
            levels_time=bars[first].time,
        )
        trades.append(_finish(trade, bars[first : first + 250]))
    return trades


def _finish(trade: SimulatedPosition, bars: list[Bar]) -> SimulatedPosition:
    """En su SL, en su TP o, si no llega a ninguno, en la última vela."""
    for bar in bars:
        if hit := trade.touched(bar.open, bar.high, bar.low):
            price, reason = hit
            return trade.closed(bar.time, price, trade.volume, reason)
    return trade.closed(bars[-1].time, bars[-1].close, trade.volume, "app")


def telegram_text(side: Side, price: float) -> str:
    sign = direction(side)
    levels = [f"TP{n}: {price + sign * n * 4:.2f}" for n in (1, 2, 3)]
    zone = f"{price:.2f} - {price - sign * 3:.2f}"
    return "\n".join(
        (f"GOLD {'BUY' if side == 'long' else 'SELL'} ZONE {zone}", f"SL: {price - sign * 8:.2f}", *levels)
    )


def past_messages(market: DemoMarket, rng: random.Random) -> list[dict[str, Any]]:
    bars = market.symbols["XAUUSD"].series["M5"]
    return [
        {
            "canal": rng.choice(CHANNELS),
            "id": number,
            "fecha": datetime.fromtimestamp(bars[i].time - SERVER_AHEAD, UTC).isoformat(),
            "texto": telegram_text(rng.choice(SIDES), bars[i].open),
        }
        for number, i in enumerate(sorted(rng.sample(range(len(bars) - 3000, len(bars) - 300), 120)))
    ]


# ---------- Lo que va pasando ----------


class DemoMessages:
    """Un mensaje de Telegram al arrancar y otro cada minuto y medio, en un canal distinto cada vez."""

    status = TelegramStatus("connected", "Conectado (demostración)", CHANNELS)

    def __init__(self, market: DemoMarket) -> None:
        self._gold = market.symbols["XAUUSD"]

    async def run(self, on_message: Callable[[ChannelMessage], Awaitable[None]]) -> None:
        number = 0
        while True:
            side, price = SIDES[number % 2], self._gold.quote.bid
            texts = telegram_text(side, price), f"XAUUSD {'BUY' if side == 'long' else 'SELL'} NOW {price:.2f}"
            text = texts[number % 3 == 1]  # uno de cada tres es solo un aviso, sin niveles
            await on_message(ChannelMessage(100 + number % 3, CHANNELS[number % 3], number, text, time.time()))
            number += 1
            await asyncio.sleep(5 if number < 3 else 90)


def add_signal(book: SignalService, prices: SymbolPrices, number: int) -> str:
    """Una señal pendiente con los niveles de ahora. Como todas, se quita sola al minuto."""
    (kind, timeframe), side = SETUPS[number % len(SETUPS)], SIDES[number // 2 % 2]
    entry, bar = prices.quote.bid, prices.series[timeframe][-2]
    ladder = exits.plan(side, entry, prices.market.volatility * 2)
    zone = None
    if kind == "ob":
        height, start = prices.market.volatility, bar.time - 40 * M15
        zone = Zone(f"demo-{number}", "H1", "ob", side, entry - height, entry + height, start, start + M15)
    setup = Setup(kind, side, entry, ladder.sl, tuple(ladder.tps), zone, None if zone else "martillo")
    signal_id = f"{book.symbol}-demo-{number}"
    record = (50 + number * 7 % 30, 110)
    signal = lifecycle.create(setup, signal_id, book.symbol, timeframe, bar.time, record, prices.spec.digits)
    signal.lot, signal.created = book.lot, time.time()
    book._signals[signal_id] = signal
    return signal_id


async def play(services: Services, market: DemoMarket) -> None:
    """Mantiene señales a la vista en los tres símbolos, una operación abierta y las órdenes en duda del principio."""
    gold, euro = services.books["XAUUSD"], services.books["EURUSD"]
    number = 0

    def add(book: SignalService) -> str:
        nonlocal number
        number += 1
        return add_signal(book, market.symbols[book.symbol], number)

    lost = add(gold)
    gold.begin_opening(lost, server_now(), None)
    if sent := gold.get(lost).opening:
        gold._signals[lost].opening = replace(sent, sent=0)  # hace tanto que ya no se busca
    euro.begin_opening(add(euro), server_now(), None)
    await asyncio.sleep(5)  # lo que tarda en darse por perdida la primera
    while True:
        if not gold.open_signals():
            await services.orders.open_signal(gold, add(gold))
        for book in services.books.values():
            if sum(signal.status == "pending" for signal in book.visible()) < 2:
                add(book)
        await asyncio.sleep(20)


def _tell_if_failed(task: asyncio.Task[None]) -> None:
    if not task.cancelled():
        log.error("La demostración dejó de crear señales", exc_info=task.exception())


@asynccontextmanager
async def start(settings: Settings) -> AsyncIterator[Services]:
    market, rng, paths = DemoMarket(), random.Random(5), data_paths(settings)
    paths.simulated_positions.parent.mkdir(parents=True)
    write_json(paths.simulated_positions, [_CODEC.encode(trade) for trade in past_trades(market, rng)])
    paths.telegram_messages.parent.mkdir(parents=True)
    paths.telegram_messages.write_text(json.dumps(past_messages(market, rng)), encoding="utf-8")
    trading = DemoTrading(market, paths.simulated_positions)
    services = create_services(settings, Broker(market, trading), await market.connect(), DemoMessages(market))
    services.agents.set_enabled("telegram", True)
    await trading.open_by_distance("XAUUSD+", "short", 0.02, 12.0, 20.0, DemoTrading.PHONE, "app")
    async with running(services):
        player = asyncio.create_task(play(services, market))
        player.add_done_callback(_tell_if_failed)
        try:
            yield services
        finally:
            player.cancel()
            await asyncio.wait([player])


def demo_settings(folder: Path, port: int = PORT) -> Settings:
    """Sin leer el `.env` ni depender de las variables de entorno."""
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        host="127.0.0.1",
        port=port,
        allowed_hosts=(),
        trading_mode="simulado",
        data_dir=folder,
        symbol="XAUUSD",
        extra_symbols=("EURUSD", "BTCUSD"),
        telegram_channels=CHANNELS,
    )


def main() -> None:
    configure_logging()
    with tempfile.TemporaryDirectory(prefix="tradebot-demo-") as folder:
        serve(demo_settings(Path(folder), int(sys.argv[1]) if len(sys.argv) > 1 else PORT), start)


if __name__ == "__main__":
    main()
