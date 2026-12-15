"""El proceso de MetaTrader con la librería falsa: python -m tests.fakes.child <estado guardado por FakeMetaTrader>."""

import os
import pickle
import sys
from pathlib import Path

from app.repositories.broker.mt5_child import serve
from tests.fakes.metatrader import FakeMetaTrader


def load() -> FakeMetaTrader:
    print("ruido de Python")  # la librería real podría escribir en la salida estándar
    os.write(1, b"ruido desde C\n")
    fake: FakeMetaTrader = pickle.loads(Path(sys.argv[1]).read_bytes())
    return fake


if __name__ == "__main__":
    serve(load)
