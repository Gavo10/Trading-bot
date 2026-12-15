"""Elige el broker según TRADING_MODE."""

from typing import NamedTuple

from app.core.config import Settings
from app.repositories.broker.interface import MarketData, Trading
from app.repositories.broker.mt5_client import Mt5MarketClient, Mt5TradingClient
from app.repositories.broker.mt5_market import Mt5Config
from app.repositories.broker.mt5_process import Mt5Process
from app.repositories.broker.simulated import SimulatedTrading
from app.repositories.paths import DataPaths


class Broker(NamedTuple):
    market: MarketData
    trading: Trading


def create_broker(settings: Settings) -> Broker:
    """No conecta todavía: eso lo hace `market.connect()`. En modo simulado el proceso de MetaTrader se crea sin las
    operaciones de órdenes, y `SimulatedTrading` solo recibe los datos de mercado."""
    process = Mt5Process(
        Mt5Config(
            symbol=settings.symbol,
            symbols=settings.symbols,
            trading=settings.trading_mode == "operar",
            allow_real_account=settings.allow_real_account,
            path=settings.mt5_path,
            login=settings.mt5_login,
            password=settings.mt5_password,
            server=settings.mt5_server,
        )
    )
    market = Mt5MarketClient(process)
    if settings.trading_mode == "operar":
        return Broker(market, Mt5TradingClient(process))
    paths = DataPaths(settings.data_dir, settings.symbol, simulated=True)
    return Broker(market, SimulatedTrading(market, paths.simulated_positions))
