"""Estado del servidor."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(tags=["estado"])


class HealthResponse(BaseModel):
    status: Literal["ok"]


@router.get("/health")
def read_health() -> HealthResponse:
    return HealthResponse(status="ok")
