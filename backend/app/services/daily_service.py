"""Resultado por día: el de la cuenta, según quién abrió cada posición, y el de las señales operadas, que además se
guarda en Excel."""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime

from app.domain.broker import DailyResults
from app.repositories.broker.errors import BrokerConnectionError
from app.repositories.broker.interface import AccountReader
from app.repositories.daily_excel import CHART_DAYS, DailyExcel, DailySummary
from app.repositories.history_csv import SignalHistory
from app.services.signal_service import SignalService

log = logging.getLogger(__name__)

INTERVAL = 3.0


@dataclass(frozen=True, slots=True)
class DailyReport:
    """`account`: por grupo, en `currency`; `summary`: las señales operadas y si los Excel están al día."""

    account: DailyResults
    currency: str
    summary: DailySummary


class DailyService:
    """`report`: el último, o None si MetaTrader aún no ha dado datos. `main`: libro del símbolo principal."""

    def __init__(
        self,
        account: AccountReader,
        main: SignalService,
        history: SignalHistory,
        excel: DailyExcel,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.report: DailyReport | None = None
        self._account, self._main, self._history, self._excel, self._clock = account, main, history, excel, clock
        self._summary: DailySummary | None = None
        self._summary_key: tuple[int, date] | None = None
        self._lock = asyncio.Lock()

    async def run(self) -> None:
        while True:
            try:
                await self.refresh()
            except BrokerConnectionError as error:
                log.warning("No se pudo leer el resultado por día: %s", error)
            except Exception:
                log.exception("Error al actualizar el resultado por día")
            await asyncio.sleep(INTERVAL)

    async def refresh(self) -> DailyReport | None:
        """Vuelve a leer la cuenta. Los Excel, solo si hay filas nuevas, cambió el día o quedaron sin guardar. Si
        MetaTrader no responde, sigue el resultado anterior de la cuenta."""
        async with self._lock:
            key = self._history.version, self._server_today()
            if self._summary is None or key != self._summary_key or not self._summary.saved:
                self._summary = await asyncio.to_thread(self._excel.update, self._history, key[1])
                self._summary_key = key
            results = await self._account.daily_results(self._main.spec.name, CHART_DAYS)
            account = await self._account.account()
            if results is not None and account is not None:
                self.report = DailyReport(results, account.currency, self._summary)
            elif self.report is not None:
                self.report = DailyReport(self.report.account, self.report.currency, self._summary)
            return self.report

    def _server_today(self) -> date:
        return datetime.fromtimestamp(max(self._clock(), self._main.latest_time), UTC).date()
