"""Genera la referencia del broker: qué envía y qué devuelve el `mt5_client.py` original con una librería falsa.

Uso, desde `backend/`: python -m tests.characterization.generate_broker_reference <repositorio original>

Igual que `generate_reference`, extrae el commit fijado a una carpeta temporal. La librería MetaTrader5 se sustituye por
`FakeMetaTrader` antes de importar nada, así que no se conecta con ningún terminal. Tampoco se importa `config`.
"""

import argparse
import importlib
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, cast
from unittest.mock import patch

from tests.characterization import broker_cases, reference
from tests.characterization.generate_reference import COMMIT, extract
from tests.fakes.metatrader import FakeMetaTrader

NAME = "broker"


@contextmanager
def _original(directory: Path) -> Iterator[Any]:
    stubs = {
        "MetaTrader5": cast(ModuleType, FakeMetaTrader()),
        "config": cast(ModuleType, SimpleNamespace(Settings=object)),
    }
    with patch.dict(sys.modules, stubs), patch.object(sys, "path", [str(directory), *sys.path]):
        module = importlib.import_module("mt5_client")
        if Path(str(module.__file__)).resolve().parent != directory.resolve():
            raise RuntimeError(f"mt5_client no se ha cargado del commit extraído: {module.__file__}")
        with patch.object(module, "datetime", broker_cases.FixedDatetime):
            yield module


def _run(module: Any, case: broker_cases.Case) -> dict[str, Any]:
    fake = broker_cases.build_fake(case)
    settings = SimpleNamespace(**{**broker_cases.SETTINGS, **case.settings})

    def call(name: str, args: tuple[Any, ...]) -> Any:
        return getattr(module, name)(*((settings,) if name in ("start", "reconnect") else args))

    module._opener_cache.clear()
    with patch.object(module, "mt5", fake):
        return broker_cases.record(call, fake, case)


def generate(repository: Path, output: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="tradebot-original-") as temporary:
        directory = Path(temporary)
        extract(repository, directory)
        with _original(directory) as module:
            results = {name: _run(module, case) for name, case in broker_cases.CASES.items()}
    output.mkdir(parents=True, exist_ok=True)
    reference.save(NAME, {"commit": COMMIT, "cases": results}, output)


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera la referencia del broker con el código original.")
    parser.add_argument("repository", type=Path, help="carpeta del repositorio original")
    parser.add_argument("--output", type=Path, default=broker_cases.REFERENCES_DIR)
    arguments = parser.parse_args()
    generate(arguments.repository, arguments.output)
    size = (arguments.output / f"{NAME}.json").stat().st_size
    sys.stdout.write(f"{len(broker_cases.CASES)} situaciones, {size / 1024:.1f} KB\n")


if __name__ == "__main__":
    main()
