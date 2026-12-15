"""Cada campo que lee `legacy_ui/app.js` existe en lo que envía la API. Se borra con la página."""

import re
from typing import Any

import pytest
from pydantic import TypeAdapter

from app.api.page import PAGE_DIR
from app.api.schemas import charts, stream
from app.api.schemas.agents import AutoAgent, BacktestView, PatternsAgent, ZonesAgent
from app.api.schemas.history import HistoryItem, HistoryResponse
from app.api.schemas.trades import PositionItem, SignalItem, TelegramAgent, TelegramItem
from app.core.config import Settings
from app.domain.results import Fibonacci, Profile, PublicZone, Study, StudyRow, StudyTarget, WatchItem
from app.main import create_app

MESSAGES = (stream.HistoryMessage, stream.UpdateMessage, stream.StatusMessage)
READERS: dict[str, tuple[Any, ...]] = {
    "msg": MESSAGES,
    "account": (stream.Account,),
    "alert": (stream.SignalAlert, stream.TelegramAlert),
    "signal": (SignalItem, stream.SignalAlert, TelegramItem),
    "item": (SignalItem, TelegramItem, PositionItem, charts.TradeBarsResponse),
    "position": (PositionItem,),
    "agent": (TelegramAgent,),
    "profile": (Profile,),
    "zone": (PublicZone,),
    "it": (WatchItem,),
    "fib": (Fibonacci,),
    "data": (charts.OlderBarsResponse, charts.TradeBarsResponse, charts.FibonacciResponse),
    "historyData": (HistoryResponse,),
    "row": (HistoryItem, StudyRow),
    "target": (StudyTarget,),
    "study": (Study,),
    "patternsView": (PatternsAgent,),
    "zonesView": (ZonesAgent,),
    "view": (AutoAgent, BacktestView, PatternsAgent, ZonesAgent),
}
# Lo que añade la propia página o es de otra variable que se llama igual.
OF_THE_PAGE = {
    "signal": {"key"},
    "item": {"key", "kind", "price", "signalSl", "title"},
    "position": {"id"},
    "row": {"dataset", "title"},
    "target": {"id", "edge"},
    "view": {"currency"},
}


def code() -> str:
    return re.sub(r"//.*", "", (PAGE_DIR / "app.js").read_text(encoding="utf-8"))


def properties(schema: Any) -> set[str]:
    """Los nombres de campo de un esquema y de todo lo que contiene."""
    if isinstance(schema, list):
        return set().union(*map(properties, schema))
    if not isinstance(schema, dict):
        return set()
    own = schema.get("properties")
    return set().union(own if isinstance(own, dict) else (), *map(properties, schema.values()))


def test_every_long_name_is_sent() -> None:
    """Los nombres con guion bajo solo los usa la API: lo propio de la página va en camelCase."""
    read = set(re.findall(r"\.([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b", code()))
    sent = properties(create_app(Settings()).openapi()).union(*(properties(m.model_json_schema()) for m in MESSAGES))
    assert len(read) > 40
    assert read - sent == set()


@pytest.mark.parametrize("variable", READERS)
def test_every_field_is_sent(variable: str) -> None:
    read = set(re.findall(rf"(?<![\w.]){variable}\??\.([a-z]\w*)\b(?!\()", code()))
    sent = set().union(*(TypeAdapter(model).json_schema()["properties"] for model in READERS[variable]))
    assert read
    assert read - sent == OF_THE_PAGE.get(variable, set())
