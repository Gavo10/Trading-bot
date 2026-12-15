"""Crea los servicios según la configuración, los pone en marcha y los cierra en orden."""

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator, Callable, Coroutine, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings
from app.domain.broker import SymbolSpec
from app.repositories.broker.factory import Broker, create_broker
from app.repositories.daily_excel import DailyExcel
from app.repositories.history_csv import SignalHistory, TelegramHistory
from app.repositories.odds import OddsRepository
from app.repositories.paths import DataPaths
from app.repositories.settings import AgentRepository, LotRepository
from app.repositories.signals import SignalRepository
from app.repositories.telegram_client import MessageSource, TelegramCredentials, TelethonSource
from app.repositories.telegram_trades import TelegramTradeRepository
from app.services.agent_service import AgentRules, AgentService
from app.services.backtest_service import BacktestService
from app.services.chart_service import ChartService
from app.services.connection import ConnectionMonitor
from app.services.daily_service import DailyService
from app.services.exit_manager import ExitManager
from app.services.history_service import HistoryService
from app.services.live_feed import LiveFeed
from app.services.market_scanner import MarketScanner
from app.services.order_service import OrderService
from app.services.page_state import PageState
from app.services.position_monitor import PositionMonitor
from app.services.server_clock import ServerClock
from app.services.signal_service import SignalService
from app.services.telegram_book import TelegramBook
from app.services.telegram_service import TelegramService
from app.services.trade_book import TradeBook
from app.services.trading_cycle import TradingCycle

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Services:
    """Lo que usan las rutas. `books`: por símbolo, el principal primero."""

    books: Mapping[str, SignalService]
    telegram_book: TelegramBook
    orders: OrderService
    agents: AgentService
    monitor: PositionMonitor
    cycle: TradingCycle
    telegram: TelegramService
    source: MessageSource
    connection: ConnectionMonitor
    backtests: BacktestService
    history: HistoryService
    daily: DailyService
    charts: ChartService
    page: PageState
    feed: LiveFeed


@asynccontextmanager
async def run_services(settings: Settings) -> AsyncIterator[Services]:
    """Conecta con MetaTrader y deja todo en marcha mientras dure el bloque. BrokerConnectionError si no conecta."""
    broker = create_broker(settings)
    try:
        specs = await broker.market.connect()
        services = create_services(settings, broker, specs, create_source(settings))
        async with running(services):
            yield services
    finally:
        await broker.market.shutdown()


@asynccontextmanager
async def running(services: Services) -> AsyncIterator[None]:
    """Los bucles de fondo. Al salir los para y espera a que acaben las órdenes en curso: después se puede cerrar la
    conexión."""
    loops: dict[str, Coroutine[Any, Any, None]] = {
        "conexión": services.connection.run(),
        "señales": services.cycle.run(),
        "operaciones de Telegram": services.telegram.run(),
        "mensajes de Telegram": services.source.run(services.telegram.receive),
        "backtest": services.backtests.run(),
        "resultado por día": services.daily.run(),
        "datos en vivo": services.feed.run(),
    }
    tasks = [asyncio.create_task(_logged(name, loop), name=name) for name, loop in loops.items()]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.gather(*tasks, return_exceptions=True)
        await services.orders.finish()


async def _logged(name: str, loop: Coroutine[Any, Any, None]) -> None:
    """Si un bucle se para por un error, que se sepa."""
    try:
        await loop
    except Exception:
        log.exception("Se paró el bucle «%s»", name)


def create_source(settings: Settings) -> MessageSource:
    api_id, api_hash = settings.telegram_api_id, settings.telegram_api_hash
    credentials = TelegramCredentials(api_id, api_hash.get_secret_value()) if api_id and api_hash else None
    return TelethonSource(credentials, settings.telegram_channels, data_paths(settings).telegram_session)


def data_paths(settings: Settings) -> DataPaths:
    return DataPaths(settings.data_dir, settings.symbol, simulated=settings.trading_mode == "simulado")


def create_services(
    settings: Settings,
    broker: Broker,
    specs: Mapping[str, SymbolSpec],
    source: MessageSource,
    clock: Callable[[], float] = time.time,
) -> Services:
    """`specs`: las fichas que da `connect`. No arranca nada."""
    paths, market, account = data_paths(settings), broker.market, broker.trading
    odds, signal_history = OddsRepository(paths.odds), SignalHistory(paths.signal_history)
    books = _create_books(settings, paths, specs, signal_history, clock)
    main = books[settings.symbol]
    telegram_book = TelegramBook(
        main=main,
        simulated=settings.trading_mode == "simulado",
        repository=TelegramTradeRepository(paths.telegram_trades),
        history=TelegramHistory(paths.telegram_history),
        clock=clock,
    )
    all_books: list[TradeBook] = [*books.values(), telegram_book]
    server_clock = ServerClock(market, [book.spec.name for book in books.values()], clock)
    orders = OrderService(broker.trading, market, all_books, odds)
    backtests = BacktestService(
        books,
        telegram_book,
        market,
        server_clock,
        paths.telegram_messages,
        require_profitable=settings.require_profitable_telegram,
        clock=clock,
    )
    rules = AgentRules(min_probability=settings.auto_min_probability, min_samples=settings.auto_min_samples)
    agents = AgentService(AgentRepository(paths.agents), books, orders, backtests.results, rules, clock)
    telegram = TelegramService(
        *(telegram_book, orders, market, account),
        *(lambda: agents.settings.enabled["telegram"], backtests.channel_reason, clock),
    )
    scanners = {symbol: MarketScanner(market, book) for symbol, book in books.items()}
    monitor = PositionMonitor(market, account, orders, all_books, odds)
    exits = ExitManager(market, account, orders, clock)
    excel = DailyExcel(paths.daily_all, paths.daily_operated, main.spec.currency_profit)
    daily = DailyService(account, main, signal_history, excel, clock)
    connection = ConnectionMonitor(market)
    page = PageState(scanners, monitor, agents, telegram_book, source, backtests, daily)
    return Services(
        books=books,
        telegram_book=telegram_book,
        orders=orders,
        agents=agents,
        monitor=monitor,
        cycle=TradingCycle(list(scanners.values()), orders, agents, exits, monitor),
        telegram=telegram,
        source=source,
        connection=connection,
        backtests=backtests,
        history=HistoryService(account, books, telegram_book, monitor, odds, server_clock, settings.telegram_channels),
        daily=daily,
        charts=ChartService(market, scanners, server_clock),
        page=page,
        feed=LiveFeed(market, account, connection, books, page, server_clock, clock),
    )


def _create_books(
    settings: Settings,
    paths: DataPaths,
    specs: Mapping[str, SymbolSpec],
    history: SignalHistory,
    clock: Callable[[], float],
) -> dict[str, SignalService]:
    """Uno por cada símbolo que tenga el broker."""
    lots = LotRepository(paths.lots, settings.symbol)
    return {
        symbol: SignalService(
            symbol=symbol,
            spec=specs[symbol],
            is_main=symbol == settings.symbol,
            simulated=settings.trading_mode == "simulado",
            repository=SignalRepository(paths.signals(symbol)),
            history=history,
            lot_repository=lots,
            clock=clock,
        )
        for symbol in settings.symbols
        if symbol in specs
    }
