"""Dónde está cada archivo de datos. Los nombres son los del proyecto original.

Lo que se escribe en modo simulado va a su propia carpeta, para que ninguna prueba cambie los datos con los que se
opera. Los mensajes exportados y la sesión de Telegram valen para los dos modos.
"""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class DataPaths:
    data_dir: Path
    main_symbol: str
    simulated: bool = False

    @property
    def root(self) -> Path:
        """Carpeta de los datos del modo."""
        return self.data_dir / "simulado" if self.simulated else self.data_dir

    def signals(self, symbol: str) -> Path:
        return self.root / ("senales.json" if symbol == self.main_symbol else f"senales_{symbol}.json")

    @property
    def telegram_trades(self) -> Path:
        return self.root / "telegram_senales.json"

    @property
    def lots(self) -> Path:
        return self.root / "ajustes.json"

    @property
    def agents(self) -> Path:
        return self.root / "agentes.json"

    @property
    def simulated_positions(self) -> Path:
        """Las del modo simulado. No existe en el original."""
        return self.root / "simulado.json"

    @property
    def records(self) -> Path:
        return self.root / "registros"

    @property
    def odds(self) -> Path:
        return self.records / "probabilidades.json"

    @property
    def signal_history(self) -> Path:
        return self.records / "historial_senales.csv"

    @property
    def telegram_history(self) -> Path:
        return self.records / "historial_telegram.csv"

    @property
    def telegram_messages(self) -> Path:
        return self.data_dir / "registros" / "telegram_mensajes.json"

    @property
    def telegram_session(self) -> Path:
        """Da acceso a la cuenta de Telegram. No se llama como la del original, para no usarla por error."""
        return self.data_dir / "tradebot_telegram.session"

    @property
    def daily_all(self) -> Path:
        return self.records / "resultados_diarios.xlsx"

    @property
    def daily_operated(self) -> Path:
        return self.records / "resultados_operados.xlsx"
