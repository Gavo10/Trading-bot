"""Configuración por variables de entorno o por el archivo `backend/.env` (ver `.env.example`)."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, PydanticBaseSettingsSource, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]

TradingMode = Literal["simulado", "operar"]


class Settings(BaseSettings):
    """Ajustes de la aplicación. Los valores por defecto nunca envían órdenes."""

    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    host: str = "127.0.0.1"
    port: int = Field(default=8010, ge=1, le=65535)
    allowed_hosts: Annotated[tuple[str, ...], NoDecode] = ()
    trading_mode: TradingMode = "simulado"
    allow_real_account: bool = False
    symbol: str = "XAUUSD"
    extra_symbols: Annotated[tuple[str, ...], NoDecode] = ("EURUSD", "BTCUSD")
    data_dir: Path = BACKEND_DIR.parent / "data"
    mt5_path: str | None = None
    mt5_login: int | None = None
    mt5_password: SecretStr | None = None
    mt5_server: str | None = None
    telegram_api_id: int | None = None
    telegram_api_hash: SecretStr | None = None
    telegram_channels: Annotated[tuple[str, ...], NoDecode] = (
        *("FX KINGS - NEW YORK", "FX KINGS - LONDRES"),
        *("FX KINGS - PULSE", "FX KINGS - GOLD SCALPER"),
    )
    require_profitable_telegram: bool = False
    auto_min_probability: float | None = Field(default=None, ge=0, lt=1)
    auto_min_samples: int = Field(default=0, ge=0)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """El `.env` manda: la terminal de VS Code puede conservar valores viejos, también de TRADING_MODE."""
        return init_settings, dotenv_settings, env_settings, file_secret_settings

    @field_validator(
        *("mt5_path", "mt5_login", "mt5_password", "mt5_server"),
        *("telegram_api_id", "telegram_api_hash", "auto_min_probability"),
        mode="before",
    )
    @classmethod
    def _empty_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("symbol")
    @classmethod
    def _clean_symbol(cls, value: str) -> str:
        symbol = value.strip().upper()
        if not symbol:
            raise ValueError("SYMBOL no puede estar vacío")
        return symbol

    @field_validator("extra_symbols", mode="before")
    @classmethod
    def _split_symbols(cls, value: object) -> object:
        """Acepta la lista separada por comas del `.env`."""
        if isinstance(value, str):
            return tuple(part.strip().upper() for part in value.split(",") if part.strip())
        return value

    @field_validator("telegram_channels", "allowed_hosts", mode="before")
    @classmethod
    def _split_list(cls, value: object) -> object:
        return tuple(part.strip() for part in value.split(",") if part.strip()) if isinstance(value, str) else value

    @field_validator("data_dir")
    @classmethod
    def _absolute_data_dir(cls, value: Path) -> Path:
        """Una ruta relativa parte de `backend/`, no de la carpeta desde la que se arranque."""
        return value if value.is_absolute() else (BACKEND_DIR / value).resolve()

    @property
    def symbols(self) -> tuple[str, ...]:
        """Símbolos que se operan, sin repetir y con el principal primero."""
        return tuple(dict.fromkeys((self.symbol, *self.extra_symbols)))


@lru_cache
def get_settings() -> Settings:
    return Settings()
