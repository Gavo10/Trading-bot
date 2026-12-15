"""Conversión entre los registros de un JSON y los modelos del dominio."""

import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter, ValidationError

from app.repositories.files import keep_damaged

log = logging.getLogger(__name__)


class RecordCodec[T]:
    """`optional`: campos que no se escriben si están vacíos (None o False). El original tampoco los escribía."""

    def __init__(self, model: type[T], optional: Iterable[str] = ()) -> None:
        self._adapter: TypeAdapter[T] = TypeAdapter(model)
        self._names = frozenset(self._adapter.json_schema()["properties"])
        self._optional = frozenset(optional)

    def decode(self, raw: object) -> T:
        """ValidationError, que es un ValueError, si falta un campo obligatorio o un valor no es válido."""
        return self._adapter.validate_python(raw)

    def encode(self, record: T) -> dict[str, Any]:
        values: dict[str, Any] = self._adapter.dump_python(record, mode="json")
        return {
            name: value
            for name, value in values.items()
            if name not in self._optional or (value is not None and value is not False)
        }

    def unknown_fields(self, raw: object) -> set[str]:
        return set(raw) - self._names if isinstance(raw, dict) else set()

    def decode_all(self, path: Path, items: Iterable[tuple[str, object]]) -> dict[str, T]:
        """Los registros válidos de `path`, por su clave. Si alguno no se entiende del todo, guarda antes una copia del
        archivo, porque al volver a guardarlo se perdería."""
        records, problems = {}, []
        for key, raw in items:
            try:
                records[key] = self.decode(raw)
            except ValidationError as error:
                problems.append(f"{key}: {describe(error)}")
            if unknown := self.unknown_fields(raw):
                problems.append(f"{key}: campos desconocidos {', '.join(sorted(unknown))}")
        if problems:
            log.error("%s tiene registros dañados; copia en %s. %s", path.name, keep_damaged(path), "; ".join(problems))
        return records


def describe(error: ValidationError) -> str:
    """Qué campos fallan, sin sus valores."""
    return ", ".join(
        f"{'.'.join(map(str, detail['loc'])) or 'registro'} ({detail['type']})" for detail in error.errors()
    )
