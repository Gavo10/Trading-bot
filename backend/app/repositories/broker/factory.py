"""Crea el broker de la aplicación: el de MetaTrader."""

from typing import NamedTuple

from app.core.config import Settings
from app.repositories.broker.interface import MarketData, Trading
from app.repositories.broker.mt5_client import Mt5MarketClient, Mt5TradingClient
from app.repositories.broker.mt5_market import Mt5Config
from app.repositories.broker.mt5_process import Mt5Process


class Broker(NamedTuple):
    market: MarketData
    trading: Trading


def create_broker(settings: Settings) -> Broker:
    """No conecta todavía: eso lo hace `market.connect()`."""
    process = Mt5Process(
        Mt5Config(
            symbol=settings.symbol,
            symbols=settings.symbols,
            allow_real_account=settings.allow_real_account,
            path=settings.mt5_path,
            login=settings.mt5_login,
            password=settings.mt5_password,
            server=settings.mt5_server,
        )
    )
    return Broker(Mt5MarketClient(process), Mt5TradingClient(process))
