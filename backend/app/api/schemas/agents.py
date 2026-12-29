"""Casillas de los agentes, con los parámetros que enseña la página, y el backtest que los filtra."""

from app.api.schemas.base import ApiModel
from app.api.schemas.trades import TelegramView
from app.domain.backtest import Gate
from app.domain.models import AgentName
from app.domain.results import ExitParameters, StrategyResult


class AgentRequest(ApiModel):
    enabled: bool


class PatternsAgent(ApiModel):
    enabled: bool
    timeframes: list[str]
    rsi_on: bool
    max_spread_atr: float
    exit: ExitParameters
    setups: dict[str, str]


class AutoAgent(ApiModel):
    enabled: bool
    min_probability: float | None
    min_samples: int
    gate: Gate | None


class ZonesAgent(ApiModel):
    """`count` y `counts`: zonas vigentes, en total y por símbolo."""

    enabled: bool
    ready: bool
    days: int
    timeframes: list[str]
    entry_timeframes: list[str]
    gate: Gate | None
    max_spread_atr: float
    exit: ExitParameters
    count: int
    counts: dict[str, int]
    min_checks: int


class IctAgent(ApiModel):
    """`session`: horas de Nueva York en las que busca entradas; `symbols`: los de oro, los únicos que opera."""

    enabled: bool
    gate: Gate | None
    symbols: list[str]
    timeframe: str
    session: list[int]
    target_r: float
    break_even_r: float


class StrategyAgent(ApiModel):
    """Agente de una estrategia de YouTube. `symbols`: los de la cuenta que opera; `close_hour`: hora de Nueva York a la
    que cierra lo que siga abierto, si la tiene."""

    agent: AgentName
    name: str
    video: str
    enabled: bool
    gate: Gate | None
    symbols: list[str]
    timeframe: str
    close_hour: int | None


class AgentsResponse(ApiModel):
    telegram: TelegramView
    zones_agent: ZonesAgent
    ict_agent: IctAgent
    strategy_agents: list[StrategyAgent]
    auto_agent: AutoAgent
    patterns_agent: PatternsAgent


class BacktestView(ApiModel):
    """`symbols`: por símbolo, solo los ya calculados; `telegram`: por canal."""

    ready: bool
    gate: Gate | None
    require_telegram: bool
    min_trades: int
    confidence: float
    bootstrap: int
    random_runs: int
    symbols: dict[str, list[StrategyResult]]
    telegram: list[StrategyResult]
