import pytest

from app.core.config import Settings, TradingMode
from app.main import create_app
from tests.fakes.web import browser

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def get_health(settings: Settings) -> tuple[int, object]:
    async with browser(create_app(settings)) as client:
        response = await client.get("/api/health")
    return response.status_code, response.json()


@pytest.mark.parametrize("mode", ["simulado", "operar"])
async def test_health_reports_status_and_mode(mode: TradingMode) -> None:
    assert await get_health(Settings(trading_mode=mode)) == (200, {"status": "ok", "mode": mode})


async def test_health_default_mode_is_simulated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRADING_MODE", raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", None)

    assert await get_health(Settings()) == (200, {"status": "ok", "mode": "simulado"})
