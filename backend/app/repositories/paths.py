"""Dónde está cada archivo de datos. Los nombres son los del proyecto original."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class DataPaths:
    data_dir: Path
    main_symbol: str

    def signals(self, symbol: str) -> Path:
        return self.data_dir / ("senales.json" if symbol == self.main_symbol else f"senales_{symbol}.json")

    @property
    def telegram_trades(self) -> Path:
        return self.data_dir / "telegram_senales.json"

    @property
    def lots(self) -> Path:
        return self.data_dir / "ajustes.json"

    @property
    def agents(self) -> Path:
        return self.data_dir / "agentes.json"

    @property
    def records(self) -> Path:
        return self.data_dir / "registros"

    @property
    def odds(self) -> Path:
        return self.records / "probabilidades.json"

    @property
    def history(self) -> Path:
        """Las operaciones cerradas, en CSV. No existe en el original."""
        return self.records / "historial.csv"

    @property
    def telegram_messages(self) -> Path:
        return self.data_dir / "registros" / "telegram_mensajes.json"

    @property
    def telegram_session(self) -> Path:
        """Da acceso a la cuenta de Telegram. No se llama como la del original, para no usarla por error."""
        return self.data_dir / "tradebot_telegram.session"
