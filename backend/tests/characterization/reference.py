"""Lectura, escritura y comparación de los resultados de referencia.

Tolerancia: los decimales se guardan con 12 cifras significativas y se comparan con una diferencia relativa de 1e-9
(o absoluta de 1e-12, cerca de cero). Enteros, textos, booleanos y nulos deben coincidir exactamente. Las huellas
SHA-256 solo se usan con velas, cuyos precios ya están redondeados: ahí no hay margen que aplicar.
"""

import hashlib
import json
import math
from collections.abc import Iterator
from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import Any

import numpy as np

REFERENCES_DIR = Path(__file__).parent / "references"
SIGNIFICANT_DIGITS = 12
RELATIVE_TOLERANCE = 1e-9
ABSOLUTE_TOLERANCE = 1e-12


def normalize(value: Any) -> Any:
    """Convierte un resultado (tuplas, dataclasses, numpy) en lo que se guarda en JSON."""
    if isinstance(value, np.ndarray | np.generic):
        return normalize(value.tolist())
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: normalize(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, dict):
        return {str(key): normalize(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [normalize(item) for item in value]
    if isinstance(value, float):
        return float(f"{value:.{SIGNIFICANT_DIGITS}g}") + 0.0  # + 0.0 convierte -0.0 en 0.0
    if value is None or isinstance(value, bool | int | str):
        return value
    raise TypeError(f"No se puede guardar un valor de tipo {type(value).__name__}")


def fingerprint(candles: Any) -> str:
    """Huella de unas velas, para comprobar que son las mismas sin guardarlas."""
    text = json.dumps(normalize(candles), sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(text.encode()).hexdigest()


def load(name: str, directory: Path = REFERENCES_DIR) -> Any:
    return json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))


def _compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _lines(value: Any) -> str:
    """JSON compacto con un salto de línea por elemento, para que los cambios se puedan leer en git."""
    if isinstance(value, dict) and value:
        return "{\n" + ",\n".join(f"{_compact(key)}:{_compact(item)}" for key, item in value.items()) + "\n}"
    if isinstance(value, list) and value:
        return "[\n" + ",\n".join(map(_compact, value)) + "\n]"
    return _compact(value)


def save(name: str, payload: dict[str, Any], directory: Path) -> None:
    content = normalize(payload)
    body = ",\n".join(f"{_compact(key)}:{_lines(item)}" for key, item in content.items())
    (directory / f"{name}.json").write_text(f"{{\n{body}\n}}\n", encoding="utf-8", newline="\n")


def differences(expected: Any, actual: Any) -> list[str]:
    """Diferencias entre una referencia y un resultado nuevo, con su ruta. Vacía si coinciden."""
    return list(_compare(expected, normalize(actual), "$"))


def _compare(expected: Any, actual: Any, path: str) -> Iterator[str]:
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(expected.keys() | actual.keys()):
            if key not in expected or key not in actual:
                yield f"{path}.{key}: {'sobra' if key in actual else 'falta'}"
            else:
                yield from _compare(expected[key], actual[key], f"{path}.{key}")
    elif isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            yield f"{path}: {len(actual)} elementos en vez de {len(expected)}"
        for index, (left, right) in enumerate(zip(expected, actual, strict=False)):
            yield from _compare(left, right, f"{path}[{index}]")
    elif not _same_scalar(expected, actual):
        yield f"{path}: {actual!r} en vez de {expected!r}"


def _same_scalar(expected: Any, actual: Any) -> bool:
    if isinstance(expected, float) and isinstance(actual, float):
        return math.isclose(expected, actual, rel_tol=RELATIVE_TOLERANCE, abs_tol=ABSOLUTE_TOLERANCE)
    return type(expected) is type(actual) and bool(expected == actual)
