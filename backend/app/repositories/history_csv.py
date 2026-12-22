"""El historial de la cuenta en un CSV, con una fila por operación cerrada.

Lleva BOM para que Excel muestre bien los acentos. Solo se añaden filas: las que ya están no se cambian ni se borran,
aunque el programa haya olvidado después con qué señal se abrieron.
"""

import csv
import io
import logging
import os
from collections.abc import Iterable, Sequence
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

# «Posición» distingue unas de otras; las demás son las columnas de la tabla de la sección «Historial».
HEADERS = (
    *("Posición", "Apertura", "Símbolo", "Tipo", "Lotes", "Entrada", "SL", "TP", "Cierre", "Precio cierre"),
    *("Resultado", "Prob.", "Abierta por", "Cerrada por"),
)

type Row = Sequence[str]


class HistoryFile:
    def __init__(self, path: Path) -> None:
        self._path = path

    def add(self, rows: Iterable[Row]) -> int:
        """Añade las filas cuya posición no está y devuelve cuántas eran. OSError si no se puede leer o escribir, como
        cuando lo tiene abierto Excel: entonces no se ha escrito ninguna."""
        content = self._read()
        saved = _positions(content)
        if saved is None:
            self._set_aside()
            content, saved = b"", set()
        missing = [row for row in rows if row[0] not in saved]
        if not missing:
            return 0
        text = io.StringIO(newline="")
        if content and not content.endswith(b"\n"):
            text.write("\r\n")
        csv.writer(text).writerows(missing if content else [HEADERS, *missing])
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("ab") as file:
            file.write(text.getvalue().encode("utf-8" if content else "utf-8-sig"))
        return len(missing)

    def _read(self) -> bytes:
        try:
            return self._path.read_bytes()
        except FileNotFoundError:
            return b""

    def _set_aside(self) -> None:
        """Otro programa lo guardó con otro formato: se conserva con otro nombre y se empieza uno nuevo."""
        copy = self._path.with_stem(f"{self._path.stem}-anterior-{datetime.now():%Y%m%d-%H%M%S}")
        os.rename(self._path, copy)
        log.warning("%s no tiene el formato esperado. Se conserva como %s", self._path.name, copy.name)


def _positions(content: bytes) -> set[str] | None:
    """Las posiciones que ya están. None si no se entiende."""
    if not content:
        return set()
    try:
        header, *rows = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""))
    except ValueError:  # otra codificación, o vacío
        return None
    return {row[0] for row in rows if row} if tuple(header) == HEADERS else None
