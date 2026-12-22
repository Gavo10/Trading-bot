import pytest

from app.core.config import Settings
from app.main import create_app
from tests.fakes.web import browser

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_health_reports_status() -> None:
    async with browser(create_app(Settings())) as client:
        response = await client.get("/api/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})
