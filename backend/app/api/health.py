"""Estado del servidor."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import Settings, TradingMode, get_settings

router = APIRouter(tags=["estado"])


class HealthResponse(BaseModel):
    status: Literal["ok"]
    mode: TradingMode


@router.get("/health")
def read_health(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    return HealthResponse(status="ok", mode=settings.trading_mode)
