"""Proceso aparte donde corre la librería MetaTrader5. Lo abre `mt5_process`.

La librería no suelta el GIL mientras espera al terminal: una orden que el broker tarde 100 s en responder congelaría
la página. Aquí solo espera este proceso.

Protocolo, con pickle por stdin y stdout:
- Llega primero un Mt5Config y después peticiones (operación, argumentos, argumentos con nombre), o None para salir.
- A cada petición se responde con ("ok", resultado) o ("err", error), y antes con cero o más ("log", nivel, nombre,
  texto).

Se usa pickle porque los dos extremos son este mismo programa y las tuberías son privadas: no llega nada de fuera. Así
viajan los tipos del dominio y los errores sin convertirlos."""

import importlib
import logging
import os
import pickle
import signal
import sys
from collections.abc import Callable
from typing import IO, Any

from app.repositories.broker.errors import BrokerConnectionError, OrderOutcomeUnknownError, OrderRejectedError
from app.repositories.broker.mt5_market import Mt5Config, Mt5Market
from app.repositories.broker.mt5_orders import Mt5Orders

log = logging.getLogger(__name__)

Send = Callable[[tuple[object, ...]], None]


class _Forward(logging.Handler):
    """Manda el registro al proceso principal, que es el que lo escribe."""

    def __init__(self, send: Send) -> None:
        super().__init__(logging.INFO)
        self._send = send

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._send(("log", record.levelno, record.name, self.format(record)))
        except Exception:
            self.handleError(record)


def _open_channel() -> Send:
    """Reserva la salida estándar para las respuestas. Lo que escriban `print` o la librería, también desde C, va a
    stderr y no las corrompe."""
    channel = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr

    def send(message: tuple[object, ...]) -> None:
        channel.write(pickle.dumps(message))  # se convierte entero antes de escribir: no deja medio mensaje
        channel.flush()

    logging.raiseExceptions = False  # sin el proceso principal no queda a quién avisar
    root = logging.getLogger()
    root.handlers[:] = [_Forward(send)]
    root.setLevel(logging.INFO)
    return send


def _receive(requests: IO[bytes]) -> Any:
    """None si el proceso principal pide salir o se ha cerrado, también a mitad de un mensaje."""
    try:
        return pickle.load(requests)
    except (EOFError, OSError, pickle.UnpicklingError):
        return None


def _execute(broker: Mt5Market, name: str, args: tuple[Any, ...], options: dict[str, Any]) -> tuple[str, object]:
    if name not in broker.OPERATIONS:
        return "err", PermissionError(f"Este proceso no puede ejecutar «{name}».")
    try:
        return "ok", getattr(broker, name)(*args, **options)
    except (BrokerConnectionError, OrderRejectedError, OrderOutcomeUnknownError) as error:
        return "err", error
    except Exception as error:
        log.exception("Error inesperado en %s", name)
        text = f"Error inesperado en MetaTrader 5 ({type(error).__name__}: {error})."
        if name in Mt5Orders.ORDER_OPERATIONS:  # pudo fallar después de enviarla
            return "err", OrderOutcomeUnknownError(f"{text} Comprueba si la orden entró antes de repetirla.")
        return "err", RuntimeError(text)


def serve(load_library: Callable[[], Any]) -> None:
    """Atiende peticiones hasta que el proceso principal pida salir o se cierre."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C lo atiende el proceso principal, que luego cierra este
    send = _open_channel()
    requests = sys.stdin.buffer
    config: Mt5Config | None = _receive(requests)
    if config is None:
        return
    broker: Mt5Market | None = None
    failure = ""
    try:
        library = load_library()
        broker = Mt5Orders(library, config) if config.trading else Mt5Market(library, config)
    except Exception as error:
        failure = f"No se pudo cargar la librería MetaTrader5: {error}"
    try:
        while request := _receive(requests):
            send(_execute(broker, *request) if broker else ("err", BrokerConnectionError(failure)))
    except OSError:
        pass  # el proceso principal se cerró de golpe: no queda a quién contestar
    finally:
        if broker:
            broker.shutdown()


if __name__ == "__main__":
    serve(lambda: importlib.import_module("MetaTrader5"))
