"""Genera los resultados de referencia con el código del proyecto original.

Uso, desde `backend/`: python -m tests.characterization.generate_reference <repositorio original> [--output carpeta]

El original no se modifica ni se arranca: se extrae el commit fijado a una carpeta temporal y de ahí se importan solo
los módulos de cálculo, que no leen la configuración ni importan MetaTrader.
"""

import argparse
import importlib
import io
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import fields
from pathlib import Path

import numpy as np

from tests.characterization import reference
from tests.characterization.cases import CASES, Modules, input_fingerprints
from tests.characterization.coverage import count_signals, missing_signals

COMMIT = "877c5ed"
FORBIDDEN_MODULES = ("MetaTrader5", "config", "server")


def extract(repository: Path, target: Path) -> None:
    command = ["git", "-C", str(repository), "archive", "--format=tar", COMMIT]
    archive = subprocess.run(command, check=True, stdout=subprocess.PIPE).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(target, filter="data")


@contextmanager
def original_modules(directory: Path) -> Iterator[Modules]:
    """Los módulos originales, comprobando que salen de `directory` y que no arrastran la conexión al broker."""
    sys.path.insert(0, str(directory))
    try:
        loaded = {field.name: importlib.import_module(field.name) for field in fields(Modules)}
        for name, module in loaded.items():
            if Path(str(module.__file__)).resolve().parent != directory.resolve():
                raise RuntimeError(f"{name} no se ha cargado del commit extraído: {module.__file__}")
        if found := [name for name in FORBIDDEN_MODULES if name in sys.modules]:
            raise RuntimeError(f"No se debe importar: {', '.join(found)}")
        yield Modules(**loaded)
    finally:
        sys.path.remove(str(directory))


def generate(repository: Path, output: Path) -> dict[str, int]:
    """Escribe las referencias en `output` y devuelve cuántas señales contienen."""
    with tempfile.TemporaryDirectory(prefix="tradebot-original-") as temporary:
        directory = Path(temporary)
        extract(repository, directory)
        with original_modules(directory) as modules:
            payloads = {name: reference.normalize(build(modules)) for name, build in CASES.items()}
    if missing := missing_signals(payloads):
        raise RuntimeError(f"Las velas sintéticas no producen: {', '.join(missing)}")
    counts = count_signals(payloads)
    manifest = {
        "commit": COMMIT,
        "numpy": np.__version__,  # el Monte Carlo depende de su generador de números aleatorios
        "inputs": input_fingerprints(),
        "signals": counts,
    }
    output.mkdir(parents=True, exist_ok=True)
    for name, payload in {**payloads, "manifest": manifest}.items():
        reference.save(name, payload, output)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera los resultados de referencia con el código original.")
    parser.add_argument("repository", type=Path, help="carpeta del repositorio original")
    parser.add_argument("--output", type=Path, default=reference.REFERENCES_DIR)
    arguments = parser.parse_args()
    for name, count in generate(arguments.repository, arguments.output).items():
        sys.stdout.write(f"{name}: {count}\n")
    for path in sorted(arguments.output.glob("*.json")):
        sys.stdout.write(f"{path.name}: {path.stat().st_size / 1024:.1f} KB\n")


if __name__ == "__main__":
    main()
