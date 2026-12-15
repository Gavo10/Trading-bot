"""Estado del servidor."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.dependencies import SettingsDep
from app.core.config import TradingMode

router = APIRouter(tags=["estado"])


class HealthResponse(BaseModel):
    status: Literal["ok"]
    mode: TradingMode


@router.get("/health")
def read_health(settings: SettingsDep) -> HealthResponse:
    return HealthResponse(status="ok", mode=settings.trading_mode)
