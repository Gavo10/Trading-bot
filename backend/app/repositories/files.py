"""Escritura atómica y lectura de los JSON de datos."""

import json
import logging
import os
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)


@contextmanager
def replacing(path: Path) -> Iterator[Path]:
    """Da un temporal donde escribir y, si todo va bien, lo pone en lugar de `path`. Si algo falla, `path` no cambia."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp")
    try:
        yield temporary
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path: Path, data: object, *, indent: int = 1, ensure_ascii: bool = True) -> None:
    with replacing(path) as temporary:
        temporary.write_text(json.dumps(data, indent=indent, ensure_ascii=ensure_ascii), encoding="utf-8")


def parse_json[T: (dict[str, Any], list[Any])](content: bytes, expected: type[T]) -> T:
    """ValueError si no es un JSON o no contiene lo que se espera."""
    data = json.loads(content.decode("utf-8"))
    if not isinstance(data, expected):
        raise ValueError(f"se esperaba {expected.__name__} y hay {type(data).__name__}")
    return data


def load_json[T: (dict[str, Any], list[Any])](path: Path, expected: type[T]) -> T:
    """Contenido de `path`, o vacío si no existe o está dañado. Si está dañado, antes guarda una copia.

    Si no se puede leer o copiar, lanza OSError: seguir con datos vacíos acabaría sobrescribiéndolo."""
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        return expected()
    try:
        return parse_json(content, expected)
    except ValueError as error:
        log.error("%s está dañado (%s). Se sigue sin sus datos; copia en %s", path.name, error, keep_damaged(path))
        return expected()


def keep_damaged(path: Path) -> str:
    """Copia un archivo dañado como `<nombre>.danado-<fecha>` y devuelve el nombre de la copia."""
    name = f"{path.name}.danado-{datetime.now():%Y%m%d-%H%M%S}"
    copy, number = path.with_name(name), 2
    while copy.exists():
        copy, number = path.with_name(f"{name}-{number}"), number + 1
    shutil.copy2(path, copy)
    return copy.name
