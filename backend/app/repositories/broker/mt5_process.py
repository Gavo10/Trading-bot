"""Cola de peticiones al proceso de MetaTrader (`mt5_child`), que se abre solo cuando hace falta."""

import asyncio
import contextlib
import itertools
import logging
import pickle
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from dataclasses import dataclass, field
from typing import IO, Any, Concatenate

from app.core.config import BACKEND_DIR
from app.repositories.broker.errors import BrokerConnectionError, OrderOutcomeUnknownError
from app.repositories.broker.mt5_market import Mt5Config, Mt5Market

log = logging.getLogger(__name__)

CHILD_COMMAND = (sys.executable, "-m", "app.repositories.broker.mt5_child")
SLOW_CALL = 10.0  # segundos; una petición más lenta se apunta en el registro
CLOSE_TIMEOUT = 10.0

_URGENT, _BACKGROUND, _SHUTDOWN = range(3)
_CONNECTIONS = (Mt5Market.connect.__name__, Mt5Market.reconnect.__name__)


@dataclass(frozen=True, slots=True)
class _Request:
    name: str
    args: tuple[Any, ...] = ()
    options: dict[str, Any] = field(default_factory=dict)
    is_order: bool = False
    future: Future[Any] = field(default_factory=Future)


class Mt5Process:
    """Atiende las peticiones de una en una, primero las urgentes. Si el proceso muere, el siguiente se abre y se
    conecta con la próxima petición. La que estaba en curso no se repite nunca."""

    def __init__(self, config: Mt5Config, command: Sequence[str] = CHILD_COMMAND) -> None:
        self._config = config
        self._command = command
        self._queue: queue.PriorityQueue[tuple[int, int, _Request | None]] = queue.PriorityQueue()
        self._order = itertools.count()
        self._process: subprocess.Popen[bytes] | None = None
        self._was_connected = False
        self._closed = False
        self._submitting = threading.Lock()
        self._thread = threading.Thread(target=self._run, name="mt5", daemon=True)
        self._thread.start()

    # ---------- Peticiones ----------

    async def read[**P, T](self, operation: Callable[Concatenate[Any, P], T], *args: P.args, **options: P.kwargs) -> T:
        """Ejecuta en el otro proceso una operación de Mt5Market, Mt5Account o Mt5Orders."""
        return await self._submit(_BACKGROUND, _Request(operation.__name__, args, options))

    async def read_first[**P, T](
        self, operation: Callable[Concatenate[Any, P], T], *args: P.args, **options: P.kwargs
    ) -> T:
        """Como `read`, por delante de las lecturas de fondo."""
        return await self._submit(_URGENT, _Request(operation.__name__, args, options))

    async def order[**P, T](self, operation: Callable[Concatenate[Any, P], T], *args: P.args, **options: P.kwargs) -> T:
        """Si la respuesta se pierde después de enviar la petición, lanza OrderOutcomeUnknownError. Cancelar la espera
        retira la orden si seguía en la cola; si ya se estaba enviando, sigue su curso."""
        return await self._submit(_URGENT, _Request(operation.__name__, args, options, is_order=True))

    async def _submit[T](self, priority: int, request: _Request) -> T:
        with self._submitting:
            if self._closed:
                raise BrokerConnectionError("La conexión con MetaTrader 5 ya está cerrada.")
            self._queue.put((priority, next(self._order), request))
        result: T = await asyncio.wrap_future(request.future)
        return result

    async def shutdown(self) -> None:
        """Acaba las peticiones pendientes, cierra la conexión con el terminal y termina el proceso."""
        with self._submitting:
            if not self._closed:
                self._closed = True
                self._queue.put((_SHUTDOWN, next(self._order), None))
        await asyncio.to_thread(self._thread.join, CLOSE_TIMEOUT)

    # ---------- Hilo que habla con el proceso ----------

    def _run(self) -> None:
        while request := self._queue.get()[2]:
            if not request.future.set_running_or_notify_cancel():
                continue
            start = time.perf_counter()
            try:
                request.future.set_result(self._call(request))
            except Exception as error:
                request.future.set_exception(error)
            if (elapsed := time.perf_counter() - start) > SLOW_CALL:
                log.warning("MetaTrader 5 tardó %.1f s en responder (%s)", elapsed, request.name)
        self._close()

    def _call(self, request: _Request) -> Any:
        process = self._process
        if process is None or process.poll() is not None:
            process = self._spawn()
            if self._was_connected and request.name not in _CONNECTIONS:
                self._exchange(process, _Request(Mt5Market.connect.__name__))
        result = self._exchange(process, request)
        if request.name in _CONNECTIONS and result:
            self._was_connected = True
        return result

    def _spawn(self) -> subprocess.Popen[bytes]:
        self._discard()
        flags = (
            subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        )  # Ctrl+C solo llega a este proceso
        try:
            process = subprocess.Popen(
                self._command, cwd=BACKEND_DIR, stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=flags
            )
        except OSError as error:
            raise BrokerConnectionError(f"No se pudo abrir el proceso de MetaTrader 5: {error}") from error
        self._process = process
        self._write(process, self._config)
        return process

    def _exchange(self, process: subprocess.Popen[bytes], request: _Request) -> Any:
        # Si falla la escritura, el otro lado no tiene el mensaje entero y no lo ejecuta.
        self._write(process, (request.name, request.args, request.options))
        try:
            kind, value = _read_reply(_pipe(process.stdout))
        except Exception as error:
            self._discard()
            if request.is_order:
                raise OrderOutcomeUnknownError(
                    "Se perdió la respuesta de MetaTrader 5 después de enviar la orden. Puede que se haya ejecutado: "
                    "compruébalo en MetaTrader antes de repetirla."
                ) from error
            raise _process_closed(error) from error
        if kind == "err":
            raise value
        return value

    def _write(self, process: subprocess.Popen[bytes], message: object) -> None:
        data = pickle.dumps(message)
        pipe = _pipe(process.stdin)
        try:
            pipe.write(data)
            pipe.flush()
        except OSError as error:
            self._discard()
            raise _process_closed(error) from error

    def _discard(self) -> None:
        """Termina el proceso. Cerrar sus tuberías hace salir también al intérprete que abre el python.exe del entorno
        virtual, que en Windows es un lanzador."""
        process, self._process = self._process, None
        if process is None:
            return
        process.kill()
        for pipe in (process.stdin, process.stdout):
            with contextlib.suppress(OSError):  # quedaba algo sin enviar a un proceso que ya no existe
                _pipe(pipe).close()
        process.wait()

    def _close(self) -> None:
        if self._process is not None and self._process.poll() is None:
            try:
                self._write(self._process, None)
                self._process.wait(timeout=CLOSE_TIMEOUT / 2)
            except (BrokerConnectionError, subprocess.TimeoutExpired):
                log.warning("El proceso de MetaTrader 5 no se cerró a tiempo")
        self._discard()


def _pipe(pipe: IO[bytes] | None) -> IO[bytes]:
    assert pipe is not None  # se abre con stdin y stdout
    return pipe


def _read_reply(pipe: IO[bytes]) -> tuple[str, Any]:
    """La respuesta. Lo que haya registrado el proceso mientras tanto pasa al registro de este."""
    while True:
        message = pickle.load(pipe)
        if message[0] != "log":
            kind, value = message
            return kind, value
        _, level, name, text = message
        logging.getLogger(name).log(level, "%s", text)


def _process_closed(error: Exception) -> BrokerConnectionError:
    return BrokerConnectionError(
        f"Se cerró el proceso de MetaTrader 5 ({type(error).__name__}: {error}); "
        "se vuelve a abrir en la siguiente llamada."
    )
