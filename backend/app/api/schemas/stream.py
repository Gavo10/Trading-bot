"""Mensajes del WebSocket. OpenAPI no los describe: están en `docs/WEBSOCKET.md`."""

from typing import Literal

from app.api.schemas.agents import AutoAgent, BacktestView, IctAgent, PatternsAgent, StrategyAgent, ZonesAgent
from app.api.schemas.base import ApiModel
from app.api.schemas.charts import Candle
from app.api.schemas.daily import DailyResponse
from app.api.schemas.trades import LotResponse, PositionItem, SignalItem, TelegramItem, TelegramView
from app.domain.results import ChartLevels, PublicZone, Trend, WatchItem


class SymbolName(ApiModel):
    """`key`: en la configuración; `name`: en el broker."""

    key: str
    name: str


class HistoryMessage(ApiModel):
    """Lo primero que llega, también tras recuperar la conexión: la página empieza de cero con esto. `symbol`: nombre en
    el broker; `utc_offset`: horas que el servidor va por delante de UTC; `version`: de la página que lo entiende."""

    type: Literal["history"]
    version: int
    symbol: str
    symbol_key: str
    main_symbol: str
    symbols: list[SymbolName]
    digits: int
    lot: LotResponse
    timeframe: str
    bars: list[Candle]
    utc_offset: int


class Account(ApiModel):
    balance: float
    equity: float
    currency: str
    demo: bool


class ZonesView(ApiModel):
    """Zonas de la temporalidad que se mira, de los últimos `days` días."""

    symbol: str
    timeframe: str
    days: int
    zones: list[PublicZone]


class WatchView(ApiModel):
    """Qué esperan los patrones, y la tendencia de cada temporalidad."""

    symbol: str
    items: list[WatchItem]
    trends: dict[str, Trend]


class LevelsView(ApiModel):
    symbol: str
    timeframes: dict[str, ChartLevels]


class SignalAlert(SignalItem):
    """Señal nueva de un símbolo que no es el que se mira. `ttl`: segundos que se muestra."""

    kind: Literal["signal"]
    digits: int
    ttl: int


class TelegramAlert(TelegramItem):
    """Señal nueva de Telegram, si no se mira el símbolo principal."""

    kind: Literal["telegram"]
    symbol: str
    digits: int
    ttl: int


class UpdateMessage(ApiModel):
    """Solo trae los campos que han cambiado, cada uno entero; los demás no vienen. `bars`: las últimas velas, que
    sustituyen a las de la misma hora; `broker_connected`: si el terminal está conectado al broker; `alerts`: avisos
    nuevos."""

    type: Literal["update"]
    broker_connected: bool | None = None
    bars: list[Candle] | None = None
    account: Account | None = None
    daily: DailyResponse | None = None
    signals: list[SignalItem] | None = None
    positions: list[PositionItem] | None = None
    telegram: TelegramView | None = None
    auto_agent: AutoAgent | None = None
    patterns_agent: PatternsAgent | None = None
    backtest: BacktestView | None = None
    zones_agent: ZonesAgent | None = None
    ict_agent: IctAgent | None = None
    strategy_agents: list[StrategyAgent] | None = None
    zones: ZonesView | None = None
    watch: WatchView | None = None
    levels: LevelsView | None = None
    close_at_all: dict[str, int] | None = None
    alerts: list[SignalAlert | TelegramAlert] | None = None


class StatusMessage(ApiModel):
    """Se perdió la conexión con MetaTrader."""

    type: Literal["status"]
    message: str
