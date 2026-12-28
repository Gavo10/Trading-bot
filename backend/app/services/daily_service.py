"""Resultado por día: el de la cuenta, según quién abrió cada posición, y el de las señales operadas."""

import asyncio
import calendar
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime

from app.domain.broker import DailyResults
from app.domain.daily import CHART_DAYS, DayTotals, operated_between, operated_days
from app.repositories.broker.errors import BrokerConnectionError
from app.repositories.broker.interface import AccountReader
from app.services.signal_service import SignalService

log = logging.getLogger(__name__)

INTERVAL = 3.0


@dataclass(frozen=True, slots=True)
class DailyReport:
    """`account`: por grupo, en `currency`; `operated`: las señales operadas, en `operated_currency`."""

    account: DailyResults
    currency: str
    operated: list[tuple[date, DayTotals]]
    operated_currency: str


class DailyService:
    """`report`: el último, o None si MetaTrader aún no ha dado datos. `main`: libro del símbolo principal;
    `books`: los de todos."""

    def __init__(
        self,
        account: AccountReader,
        main: SignalService,
        books: Sequence[SignalService],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.report: DailyReport | None = None
        self._account, self._main, self._books, self._clock = account, main, books, clock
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
        """Vuelve a leer la cuenta y las señales. Si MetaTrader no responde, sigue el resultado anterior de la
        cuenta."""
        async with self._lock:
            results = await self._account.daily_results(self._main.spec.name, CHART_DAYS)
            account = await self._account.account()
            operated = operated_days((s for book in self._books for s in book.finished()), self._server_today())
            if results is not None and account is not None:
                self.report = DailyReport(results, account.currency, operated, self._main.spec.currency_profit)
            elif self.report is not None:
                self.report = replace(self.report, operated=operated)
            return self.report

    async def month(self, year: int, month: int) -> DailyReport | None:
        """El resultado de cada día de un mes. None si MetaTrader no responde."""
        first = date(year, month, 1)
        last = date(year, month, calendar.monthrange(year, month)[1])
        results = await self._account.daily_between(self._main.spec.name, first, last)
        account = await self._account.account()
        if results is None or account is None:
            return None
        operated = operated_between((s for book in self._books for s in book.finished()), first, last)
        return DailyReport(results, account.currency, operated, self._main.spec.currency_profit)

    def _server_today(self) -> date:
        return datetime.fromtimestamp(max(self._clock(), self._main.latest_time), UTC).date()
