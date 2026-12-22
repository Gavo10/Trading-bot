"""Cobertura de las referencias: una referencia sin señales no probaría nada."""

from collections import Counter
from collections.abc import Iterator
from typing import Any

SETUPS = ("pullback", "rsi", "breakout", "ob", "fvg")


def table_rows(table: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Las filas de una tabla {"columns": [...], "rows": [...]} como diccionarios."""
    for row in table["rows"]:
        yield dict(zip(table["columns"], row, strict=True))


def count_signals(references: dict[str, Any]) -> dict[str, int]:
    """Señales guardadas por estrategia y lado: {"pullback long": 12, ...}."""
    tables = [case["scan"] for case in references["signals"].values()]
    tables += [
        table for case in references["zones"].values() for name, table in case.items() if name.startswith("entries")
    ]
    counts = Counter(f"{row['setup']} {row['side']}" for table in tables for row in table_rows(table))
    return {f"{setup} {side}": counts[f"{setup} {side}"] for setup in SETUPS for side in ("long", "short")}


def missing_signals(references: dict[str, Any]) -> list[str]:
    return [name for name, count in count_signals(references).items() if count == 0]
