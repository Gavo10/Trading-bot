"""El historial en CSV."""

import asyncio
import csv
import logging
import re
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

import pytest

from app.domain.broker import DayResult
from app.repositories.history_csv import HEADERS, HistoryFile
from tests.characterization.page_cases import MAIN, account_trade
from tests.characterization.service_cases import signal
from tests.fakes.page import ServicePage

COLUMNS = Path(__file__).parents[3] / "frontend" / "src" / "features" / "history" / "lib" / "columns.ts"


def run(work: Coroutine[Any, Any, None]) -> None:
    asyncio.run(work)


def row(position: int, opened_by: str = "Aplicación") -> tuple[str, ...]:
    return (str(position), *[""] * (len(HEADERS) - 3), opened_by, "")


def read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


class Page(ServicePage):
    """Cambia el resultado por día, como al cerrarse una operación."""

    @property
    def csv_path(self) -> Path:
        return self.folder / "registros" / "historial.csv"

    async def close(self, *trades: Any) -> None:
        self.broker.history = list(trades)
        self.broker.daily = {"all": [DayResult("2026-01-14", 0.0, len(trades))], "mobile": [], "telegram": []}
        await self.services.daily.refresh()


def test_columns_are_those_of_the_page() -> None:
    labels = re.findall(r'label: "([^"]+)"', COLUMNS.read_text(encoding="utf-8"))

    assert tuple(labels) == HEADERS[1:]


def test_closed_trades_are_saved_with_what_the_program_knows(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = Page(tmp_path)
        page.set_signals(MAIN, [signal(1, ticket=501, status="archived", outcome="closed", prob_open=0.615)])
        still_open: dict[str, Any] = {"is_open": True, "close_time": None, "exit": None, "closed_by": None}
        other: dict[str, Any] = {
            "opened_by": "program",
            "closed_by": "sl",
            "magic": 7,
            "side": "short",
            "tp": 0.0,
            "profit": -3.456,
        }
        await page.close(account_trade(503, **still_open), account_trade(502, "EA", **other), account_trade(501))
        for _ in range(3):
            await page.services.recorder.review()

        first, second = read(page.csv_path)
        assert first == {
            **{"Posición": "501", "Apertura": first["Apertura"], "Símbolo": "XAUUSD+", "Tipo": "Compra"},
            **{"Lotes": "0.03", "Entrada": "2650.00", "SL": "2640.00", "TP": "2670.00", "Cierre": first["Cierre"]},
            **{"Precio cierre": "2655.00", "Resultado": "15.00", "Prob.": "62%", "Cerrada por": "Aplicación (Cerrar)"},
            "Abierta por": f"Aplicación · {page.services.books[MAIN].get(signal(1)['id']).setup_name} · M15",
        }
        assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", first["Cierre"])
        assert (second["Tipo"], second["TP"], second["Resultado"], second["Prob."]) == ("Venta", "", "-3.46", "")
        assert (second["Abierta por"], second["Cerrada por"]) == ("Otro programa · magic 7 · EA", "SL alcanzado")

    run(scenario())


def test_rows_stay_when_the_program_forgets_the_signal(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = Page(tmp_path)
        page.set_signals(MAIN, [signal(1, ticket=501, status="archived", outcome="closed")])
        await page.close(account_trade(501))
        await page.services.recorder.review()
        await page.services.recorder.review()
        before = read(page.csv_path)
        page.restart()
        page.set_signals(MAIN, [])
        await page.close(account_trade(502), account_trade(501))
        await page.services.recorder.review()
        await page.services.recorder.review()
        assert read(page.csv_path)[:1] == before
        assert [r["Posición"] for r in read(page.csv_path)] == ["501", "502"]

    run(scenario())


def test_a_trade_read_halfway_waits(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = Page(tmp_path)
        await page.close(account_trade(501, profit=1.0))  # falta su último cierre
        await page.services.recorder.review()
        assert not page.csv_path.exists()
        page.broker.history = [account_trade(501, profit=15.0)]
        await page.services.recorder.review()
        assert not page.csv_path.exists()
        await page.services.recorder.review()
        assert [r["Resultado"] for r in read(page.csv_path)] == ["15.00"]

    run(scenario())


def test_history_is_only_read_after_a_change(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = Page(tmp_path)
        reads, original = 0, page.services.history.read

        async def counted() -> Any:
            nonlocal reads
            reads += 1
            return await original()

        page.services.history.read = counted  # type: ignore[method-assign]
        await page.services.recorder.review()
        assert reads == 0  # MetaTrader aún no ha dado datos
        await page.close(account_trade(501))
        for _ in range(5):
            await page.services.recorder.review()
        assert reads == 2

    run(scenario())


def test_locked_file_is_retried_and_warned_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def scenario() -> None:
        page = Page(tmp_path)
        await page.close(account_trade(501))
        with monkeypatch.context() as patched:

            def blocked(*_: object) -> int:
                raise PermissionError(13, "abierto en Excel")

            patched.setattr(HistoryFile, "add", blocked)
            for _ in range(3):
                await page.services.recorder.review()
        assert not page.csv_path.exists()
        await page.services.recorder.review()
        assert [r["Posición"] for r in read(page.csv_path)] == ["501"]

    caplog.set_level(logging.WARNING)
    run(scenario())
    assert len([r for r in caplog.records if "abierto en Excel" in r.message]) == 1


# ---------- Archivo ----------


def test_file_has_bom_and_no_repeats(tmp_path: Path) -> None:
    path = tmp_path / "registros" / "historial.csv"

    assert HistoryFile(path).add([row(1), row(2)]) == 2
    assert HistoryFile(path).add([row(2, "otro"), row(3)]) == 1

    assert path.read_bytes().count(b"\xef\xbb\xbf") == 1
    assert [(r["Posición"], r["Abierta por"]) for r in read(path)] == [(n, "Aplicación") for n in ("1", "2", "3")]


def test_missing_last_line_end_does_not_join_rows(tmp_path: Path) -> None:
    path = tmp_path / "historial.csv"
    HistoryFile(path).add([row(1)])
    path.write_bytes(path.read_bytes().rstrip(b"\r\n"))

    HistoryFile(path).add([row(2)])

    assert [r["Posición"] for r in read(path)] == ["1", "2"]


@pytest.mark.parametrize("content", ["Posici\xf3n,Apertura\r\n1,x\r\n".encode("cp1252"), b"a;b\r\n1;2\r\n"])
def test_file_saved_with_another_format_is_kept_apart(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "historial.csv"
    path.write_bytes(content)

    assert HistoryFile(path).add([row(1)]) == 1

    (copy,) = tmp_path.glob("historial-anterior-*.csv")
    assert copy.read_bytes() == content
    assert [r["Posición"] for r in read(path)] == ["1"]
