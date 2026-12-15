"""Situaciones de Telegram y de las consultas de la página, para el `server.py` original y los servicios nuevos.

`PageDesk` es lo que se puede hacer: el original lo implementa `generate_page_reference` y el nuevo, `tests.fakes.page`.
Los mensajes, los precios y las operaciones son inventados.
"""

from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, Protocol

from app.domain.broker import AccountTrade, DailyResults, DayResult, Quote
from app.domain.models import Bar
from app.repositories.broker.errors import OrderOutcomeUnknownError, OrderRejectedError
from tests.characterization.candles import H1, M15, M30, MARKETS, history, minutes, resample
from tests.characterization.service_cases import NOW, Clock, Recorder, signal, zone_signal
from tests.characterization.telegram_messages import MESSAGES
from tests.fakes.broker import FakeBroker, Reply
from tests.fakes.market import GOLD, START

REFERENCES_DIR = Path(__file__).parent / "page_references"
MAIN, OTHER = "XAUUSD", "EURUSD"
LATEST_BAR = 1_900_000_000  # posterior a hoy: el día del servidor es siempre el mismo
SPECS = {MAIN: GOLD, OTHER: replace(GOLD, name="EURUSD+", digits=5, point=0.00001)}
CHANNELS = ("FX KINGS - NEW YORK", "FX KINGS - GOLD SCALPER")
PULSE, SCALPER = "FX KINGS - PULSE 🥇", "FX Kings - Gold Scalper - IA ⚡"
CHAT = 100
BUY = "GOLD BUY ZONE 2650 - 2646\nSL 2640\nTP1 2655\nTP2 2660\nTP3 2665"
SELL = "7. GOLD SELL ZONE 2650 - 2654\nSL 2660\nTP1 2645\nTP2 2640"
NOTICE, INVALID = "XAUUSD BUY NOW 2650", "GOLD BUY ZONE 2650 - 2646\nSL 2660\nTP1 2655\nTP2 2665"
REJECTED = "MetaTrader rechazó la orden: No money (código 10019)."
IGNORED_FIELDS = ("opening", "closing", "logged")  # `closing` se queda puesto en el original aunque siga abierta
COMPLETED_NOTICE = "sus niveles llegaron en otro mensaje"  # el original borra ese aviso


class PageDesk(Protocol):
    broker: FakeBroker
    clock: Clock

    async def cycle(self) -> Any:
        """Una vuelta del seguimiento de Telegram."""

    async def message(self, msg_id: int, text: str, *, age: float, channel: str, chat: int) -> Any: ...
    async def close_telegram(self, trade_id: str) -> Any: ...
    async def telegram_close_at(self, trade_id: str, tp: int | None) -> Any: ...
    def set_enabled(self, enabled: bool) -> None: ...
    def set_profile(self, matched: int) -> None: ...
    def set_channel_verdicts(self, verdicts: dict[str, str] | None) -> None:
        """Con REQUIRE_PROFITABLE_TELEGRAM activado."""

    def set_signals(self, symbol: str, signals: list[dict[str, Any]]) -> None: ...
    def set_external(self, probabilities: dict[int, float | None]) -> None: ...
    def record_odds(self, ticket: int, probability: float, basis: Any) -> None: ...
    def stored(self) -> list[dict[str, Any]]: ...
    async def visible(self) -> Any: ...
    async def csv(self) -> Any:
        """El histórico de Telegram, sin las fechas, que dependen de la zona horaria."""

    async def history(self) -> Any: ...
    async def trade_bars(self, symbol: str, start: int, end: int | None, timeframe: str | None) -> Any: ...
    async def older_bars(self, timeframe: str, before: int, count: int) -> Any: ...
    def set_fibonacci(self, timeframe: str, start: int) -> None:
        """Hora a la que empieza el impulso actual."""

    async def fibonacci(self, timeframe: str) -> Any: ...
    async def daily(self) -> Any: ...
    async def backtest(self, messages: list[dict[str, Any]]) -> Any:
        """El perfil, el backtest y el estudio."""

    async def open_page(self, symbol: str) -> Any: ...
    async def alerts(self) -> Any:
        """Los avisos nuevos de la última página abierta."""


def comparable_trade(trade: dict[str, Any]) -> dict[str, Any]:
    """Sin los campos vacíos, que el nuevo no escribe, ni los que solo tiene uno de los dos."""
    return {k: v for k, v in trade.items() if k not in IGNORED_FIELDS and v is not None and v is not False}


class PageRecorder(Recorder):
    desk: PageDesk  # type: ignore[assignment]

    async def message(self, msg_id: int, text: str, *, age: float = 5, channel: str = PULSE, chat: int = CHAT) -> None:
        await self.do(f"mensaje {msg_id}", self.desk.message(msg_id, text, age=age, channel=channel, chat=chat))

    async def finish(self) -> None:
        await self.do("lista", self.desk.visible())
        await self.do("csv", self.desk.csv())


type Play = Callable[[PageRecorder], Awaitable[None]]


def key(msg_id: int) -> str:
    return f"{CHAT}:{msg_id}"


# ---------- Mensajes ----------


async def _messages(r: PageRecorder) -> None:
    r.broker.replies = [Reply() for _ in MESSAGES]
    for number, text in enumerate(MESSAGES.values()):
        await r.message(number, text or "", chat=CHAT + number)
    await r.finish()


async def _notice_then_edit(r: PageRecorder) -> None:
    await r.message(1, NOTICE)
    await r.message(1, NOTICE)
    await r.message(1, BUY)
    await r.message(1, BUY.replace("2640", "2630"))  # editado tras la orden
    await r.message(1, BUY)
    await r.finish()


async def _notice_then_message(r: PageRecorder) -> None:
    await r.message(1, "XAUUSD SELL NOW 2650")
    await r.message(2, NOTICE)
    await r.message(3, NOTICE)
    await r.message(4, BUY)  # completa el aviso más reciente de su lado
    await r.message(5, BUY, chat=CHAT + 1)
    await r.finish()


async def _corrections(r: PageRecorder) -> None:
    await r.message(1, INVALID)
    await r.message(1, BUY)
    await r.message(2, INVALID)
    await r.message(3, NOTICE)
    await r.message(3, MESSAGES["otro_par"] or "")
    await r.cycle(after=59)
    await r.cycle(after=2)
    await r.cycle(after=900)  # caduca el que no se corrigió
    await r.finish()


async def _old_or_disabled(r: PageRecorder) -> None:
    await r.message(1, BUY, age=901)
    await r.message(2, NOTICE, age=800)
    r.clock.now += 200
    await r.message(2, BUY, age=1000)
    r.desk.set_enabled(False)
    await r.message(3, BUY)
    r.desk.set_enabled(True)
    await r.message(3, BUY)  # editada con la casilla ya marcada: no se abre
    await r.finish()


# ---------- Operaciones ----------


async def _ladder_buy(r: PageRecorder) -> None:
    r.desk.set_profile(40)
    await r.message(1, BUY)
    for bid in (2651, 2654.99, 2655, 2654, 2660.5, 2650, 2665):
        r.broker.price(bid)
        r.broker.touch_levels()
        await r.cycle(f"precio {bid}", after=1)
    await r.finish()


async def _ladder_sell(r: PageRecorder) -> None:
    r.desk.set_profile(19)  # pocas señales: sin ventaja
    await r.message(1, SELL, channel=SCALPER)
    for bid in (2645, 2644.8, 2644, 2650.1):
        r.broker.price(bid)
        r.broker.touch_levels()
        await r.cycle(f"precio {bid}", after=1)
    await r.finish()


async def _jump_over_targets(r: PageRecorder) -> None:
    await r.message(1, BUY)
    await r.at(2661, after=1)  # TP1 y TP2 en la misma vuelta
    await r.finish()


async def _manual_levels(r: PageRecorder) -> None:
    """Un SL puesto a mano más ajustado no se afloja, y el TP movido se respeta."""
    await r.message(1, BUY)
    await r.broker.modify_position(101, 2653.0, 2664.0)
    await r.at(2655, after=1)
    r.broker.finish(101, "won", 2664.0)
    await r.cycle(after=1)
    await r.finish()


async def _rejected_stop(r: PageRecorder) -> None:
    await r.message(1, BUY)
    r.broker.replies = [Reply(OrderRejectedError("Invalid stops"))]
    await r.at(2655, after=1)
    await r.cycle(after=1)
    await r.cycle(after=4)
    await r.cycle(after=1)
    await r.finish()


async def _rejected_opening(r: PageRecorder) -> None:
    r.broker.replies = [Reply(OrderRejectedError(REJECTED))]
    await r.message(1, BUY)
    r.broker.price(2656)  # ya pasó TP1
    await r.message(2, BUY)
    r.broker.price(2639)  # y el SL
    await r.message(3, BUY)
    await r.message(1, BUY)  # editada después: no se repite
    await r.finish()


async def _closing(r: PageRecorder) -> None:
    await r.message(1, BUY)
    await r.message(2, SELL)
    await r.do("TP4", r.desk.telegram_close_at(key(1), 4))
    await r.do("TP2", r.desk.telegram_close_at(key(1), 2))
    await r.do("último TP", r.desk.telegram_close_at(key(1), None))
    r.broker.price(2656.0)
    await r.do("TP1 ya pasado", r.desk.telegram_close_at(key(1), 1))
    await r.do("cerrar cerrada", r.desk.close_telegram(key(1)))
    await r.do("cerrar", r.desk.close_telegram(key(2)))
    await r.do("no existe", r.desk.close_telegram(key(9)))
    await r.finish()


async def _close_without_history(r: PageRecorder) -> None:
    await r.message(1, BUY)
    r.broker.history_ready = False
    await r.do("cerrar", r.desk.close_telegram(key(1)))
    await r.do("lista", r.desk.visible())
    await r.cycle(after=1)
    r.broker.history_ready = True
    await r.cycle(after=1)
    await r.finish()


async def _channel_filter(r: PageRecorder) -> None:
    r.desk.set_channel_verdicts(None)
    await r.message(1, BUY)
    r.desk.set_channel_verdicts({"PULSE": "no rentable", "GOLD SCALPER - IA ⚡": "rentable", "ASIA": "sin confirmar"})
    await r.message(2, BUY)
    await r.message(3, BUY, channel="FX KINGS - ASIA")
    await r.message(4, BUY, channel="FX KINGS - LONDRES")
    await r.message(5, BUY, channel=SCALPER)
    await r.finish()


# ---------- Historial y velas ----------

JANUARY, JULY = 1768000000, 1783000000


def account_trade(position: int, comment: str = "", **changes: Any) -> AccountTrade:
    values: dict[str, Any] = {
        **{"position": position, "symbol": "XAUUSD+", "side": "long", "volume": 0.03, "open_time": JANUARY},
        **{"entry": 2650.0, "sl": 2640.0, "tp": 2670.0, "sl_open": 2640.0, "tp_open": 2670.0, "sl_tp_from": "close"},
        **{"close_time": JULY, "exit": 2655.0, "profit": 15.0, "opened_by": "app", "closed_by": "app"},
        **{"comment": comment, "is_open": False, "magic": 0},
    }
    return AccountTrade(**values | changes)


def _open(position: int, comment: str = "", **changes: Any) -> AccountTrade:
    values = {"is_open": True, "close_time": None, "exit": None, "closed_by": None, "sl_tp_from": "now"}
    return account_trade(position, comment, **values | changes)


async def _history(r: PageRecorder) -> None:
    await r.message(1, BUY)
    await r.message(2, SELL, channel=SCALPER)
    executed: dict[str, Any] = {
        "status": "accepted",
        "ticket": 501,
        "prob_open": 0.61,
        "prob_live": 0.7,
        "prob_target": 2,
    }
    single = signal(3, ticket=503, status="archived", outcome="closed", tps=None, probability=0.55)
    r.desk.set_signals(MAIN, [signal(1, **executed), zone_signal(2, ticket=502, status="archived"), single])
    r.desk.set_external({601: 0.4, 602: None})
    r.desk.record_odds(502, 0.333, "estrategia")
    r.desk.record_odds(601, 0.45, "distancias")
    r.broker.history = [
        *(_open(501, "agente pullback M15", opened_by="auto", magic=5), _open(101, "tg PULSE", opened_by="telegram")),
        *(_open(601, "manual", opened_by="mobile"), _open(602, opened_by="desktop", symbol="EURUSD+")),
        *(account_trade(502, "agente ob H1>M15", sl_tp_from="open", sl=0.0, tp=0.0), account_trade(503, "bot rsi H1")),
        *(account_trade(102, "tg GOLD SCALPER 7", sl_tp_from="open"), account_trade(701, "tg GOLD SCALPER -")),
        *(
            account_trade(702, "tg ASIA 3"),
            account_trade(703, "tg 12"),
            account_trade(704, "bot nueva H4"),
            account_trade(705, "bot pullback"),
        ),
        *(account_trade(706, " bot breakout M30 ", close_time=None), account_trade(707, "tg LONDRES 2", open_time=0)),
    ]
    await r.do("historial", r.desk.history())
    r.broker.now = replace(r.broker.now, time=int(r.clock.now) + 5 * 3600 + 30)  # otro broker: UTC+5
    await r.do("historial UTC+5", r.desk.history())
    r.broker.now = replace(r.broker.now, time=int(r.clock.now) - 86400)
    r.broker.other_quotes = {"EURUSD+": Quote(1.1, 1.1001, int(r.clock.now) + 2 * 3600 - 20)}
    await r.do("historial con el oro cerrado", r.desk.history())
    r.broker.responds = False
    await r.do("historial sin conexión", r.desk.history())


def _bars(candles: list[dict[str, Any]]) -> list[Bar]:
    return [Bar(**candle) for candle in candles]


def _set_series(broker: FakeBroker, *, m5: int = 3000) -> None:
    gold = history(MARKETS[0])[-m5:]
    broker.series = {"M5": _bars(gold), "M1": _bars(minutes()[-3000:])}
    broker.series |= {tf: _bars(resample(gold, step)) for tf, step in (("M15", M15), ("M30", M30), ("H1", H1))}


async def _trade_bars(r: PageRecorder) -> None:
    _set_series(r.broker)
    m5, m1 = r.broker.series["M5"], r.broker.series["M1"]
    r.clock.now = float(m5[-1].time)
    r.broker.now = replace(r.broker.now, time=m5[-1].time + 7200)
    for start, length, timeframe in (
        *((m1[1500].time + 7, 600, None), (m5[1500].time, 30 * 300, None), (m5[1500].time, 200 * 300, None)),
        *((m5[1500].time, 600, "M15"), (m5[1500].time, 600, "M1"), (m5[0].time - 86400, 600, "M5")),
        *((m5[-20].time, None, None), (m5[100].time, None, "M1"), (m5[1500].time, 600, "H4")),
        *((m5[1500].time, -600, None), (m5[1500].time, 600, "D1")),
    ):
        end = None if length is None else start + length
        await r.do(f"{length} s en {timeframe}", r.desk.trade_bars("XAUUSD+", start, end, timeframe))
    await r.do("símbolo raro", r.desk.trade_bars("XAU USD", START, None, None))


async def _older_bars(r: PageRecorder) -> None:
    _set_series(r.broker)
    times = [bar.time for bar in r.broker.series["M15"]]
    for before, count in ((times[500], 100), (times[3], 5000), (times[3], 0), (times[0], 100)):
        await r.do(f"{count} velas", r.desk.older_bars("M15", before, count))
    await r.do("M5", r.desk.older_bars("M5", times[500], 10))


async def _fibonacci(r: PageRecorder) -> None:
    _set_series(r.broker)
    times = [bar.time for bar in r.broker.series["M15"]]
    await r.do("sin impulso", r.desk.fibonacci("M15"))
    for start in (times[-50], times[-400], times[0] - 90 * 86400):
        r.desk.set_fibonacci("M15", start)
        await r.do(f"desde {start}", r.desk.fibonacci("M15"))
    await r.do("H4", r.desk.fibonacci("H4"))


async def _daily(r: PageRecorder) -> None:
    await r.do("sin datos", r.desk.daily())
    day = [DayResult("2026-01-14", 12.5, 2)]
    results: DailyResults = {"all": day, "mobile": [], "telegram": day}
    r.broker.daily = results
    await r.do("con datos", r.desk.daily())
    r.broker.responds = False
    await r.do("sin conexión", r.desk.daily())


async def _backtest(r: PageRecorder) -> None:
    _set_series(r.broker, m5=9000)
    m1 = r.broker.series["M1"] = _bars(minutes())
    r.clock.now = float(m1[-1].time)
    r.broker.now = replace(r.broker.now, time=m1[-1].time + 3 * 3600)
    for number, at in enumerate(range(6000, 6300, 100)):
        price, posted = m1[at].close, m1[at].time - 3 * 3600
        text = f"GOLD BUY {price:.2f}\nSL {price - 6:.2f}\nTP1 {price + 3:.2f}\nTP2 {price + 7:.2f}"
        await r.message(number, text.replace("BUY", "BUY ZONE"), age=r.clock.now - posted)
    messages = [
        {
            **{"canal": (PULSE, SCALPER)[number % 2], "id": number, "editado": None},
            **{"fecha": f"2026-03-{9 + number // 20:02}T{6 + number % 12:02}:{number % 60:02}:00+00:00"},
            "texto": f"GOLD SELL ZONE {price} - {price + 4}\nSL {price + 9}\nTP1 {price - 4}\nTP2 {price - 9}",
        }
        for number, price in enumerate(round(m1[300 + 100 * n].close) for n in range(60))
    ]
    await r.do("backtest", r.desk.backtest(messages))


# ---------- Avisos ----------


def _other(number: int, **changes: Any) -> dict[str, Any]:
    values: dict[str, Any] = {"symbol": OTHER, "created": NOW, "id": f"EURUSD-{number}"}
    return signal(number, **values | changes)


async def _alerts_of_other_symbols(r: PageRecorder) -> None:
    known = _other(1)
    r.desk.set_signals(OTHER, [known])
    await r.desk.open_page(MAIN)
    await r.do("lo que ya había", r.desk.alerts())
    r.clock.now += 20
    accepted = _other(3, status="accepted", ticket=700)
    new = [_other(2), accepted, _other(4, status="missed"), _other(5, initial=True), _other(6, created=NOW - 100)]
    r.desk.set_signals(OTHER, [known, *new])
    r.desk.set_signals(MAIN, [signal(9)])
    await r.message(1, NOTICE)
    await r.do("nuevas", r.desk.alerts())
    await r.do("otra vez", r.desk.alerts())


async def _alerts_of_telegram(r: PageRecorder) -> None:
    await r.message(1, NOTICE)
    await r.desk.open_page(OTHER)
    await r.do("lo que ya había", r.desk.alerts())
    await r.message(2, SELL)
    await r.message(3, NOTICE, age=301)
    r.desk.set_enabled(False)
    await r.message(4, BUY)
    await r.do("nuevas", r.desk.alerts())
    await r.do("otra vez", r.desk.alerts())


CASES: dict[str, Play] = {
    "todos los mensajes": _messages,
    "aviso y edición": _notice_then_edit,
    "aviso y otro mensaje": _notice_then_message,
    "correcciones y caducidad": _corrections,
    "mensajes viejos y agente apagado": _old_or_disabled,
    "escalera de una compra": _ladder_buy,
    "escalera de una venta": _ladder_sell,
    "salto de dos TP": _jump_over_targets,
    "niveles puestos a mano": _manual_levels,
    "sl rechazado": _rejected_stop,
    "órdenes rechazadas": _rejected_opening,
    "cierres": _closing,
    "cierre sin historial": _close_without_history,
    "filtro de canales": _channel_filter,
    "historial de la cuenta": _history,
    "velas de una operación": _trade_bars,
    "velas anteriores": _older_bars,
    "fibonacci": _fibonacci,
    "resultado por día": _daily,
    "backtest y perfil": _backtest,
    "avisos de otros símbolos": _alerts_of_other_symbols,
    "avisos de Telegram": _alerts_of_telegram,
}


# ---------- Corregido ----------


async def _edited_notice(r: PageRecorder) -> None:
    """El canal completa el aviso en otro mensaje y después edita el aviso con los mismos niveles."""
    await r.message(1, NOTICE)
    await r.message(2, BUY)
    await r.message(1, BUY)


async def _lost_answer(r: PageRecorder) -> None:
    r.broker.replies = [Reply(OrderOutcomeUnknownError("MetaTrader no respondió a tiempo."), executes=True)]
    await r.message(1, BUY)
    await r.cycle(after=1)
    await r.at(2655, after=1)


FIXED: dict[str, Play] = {"aviso editado tarde": _edited_notice, "respuesta perdida al abrir": _lost_answer}
