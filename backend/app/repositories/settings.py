"""Lo que se configura desde la página: lotaje por símbolo y agentes."""

from collections.abc import Collection
from pathlib import Path

from app.domain.models import AGENT_NAMES, AGENTS_ON_BY_DEFAULT, AgentSettings
from app.repositories.files import load_json, write_json


class LotRepository:
    """{"lots": {símbolo: lotaje}, "lot": el del principal}. "lot" solo se escribe, por compatibilidad."""

    def __init__(self, path: Path, main_symbol: str) -> None:
        self._path = path
        self._main_symbol = main_symbol
        self._data = load_json(path, dict)

    def _lots(self) -> dict[str, object]:
        lots = self._data.get("lots")
        return lots if isinstance(lots, dict) else {}

    def get(self, symbol: str) -> float | None:
        """El lotaje guardado, sin ajustar a los límites del broker. None si no hay uno válido."""
        value = self._lots().get(symbol)
        return float(value) if isinstance(value, int | float) else None

    def set(self, symbol: str, lot: float) -> None:
        """OSError si no se puede guardar; entonces sigue el anterior."""
        data = {**self._data, "lots": {**self._lots(), symbol: lot}}
        if symbol == self._main_symbol:
            data["lot"] = lot
        write_json(self._path, data, indent=2)
        self._data = data


class AgentRepository:
    """{agente: casilla, ..., "close_at_all": {símbolo: TP}}."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self, symbols: Collection[str]) -> AgentSettings:
        data = load_json(self._path, dict)
        saved = data.get("close_at_all")
        choices = saved if isinstance(saved, dict) else {}
        return AgentSettings(
            enabled={name: bool(data.get(name, name in AGENTS_ON_BY_DEFAULT)) for name in AGENT_NAMES},
            close_at_all={symbol: int(tp) for symbol, tp in choices.items() if symbol in symbols and tp in (1, 2, 3)},
        )

    def save(self, settings: AgentSettings) -> None:
        """OSError si no se puede guardar."""
        write_json(self._path, dict(settings.enabled) | {"close_at_all": settings.close_at_all}, indent=2)
