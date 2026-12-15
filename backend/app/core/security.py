"""Solo atiende a la propia página: nadie más puede leer datos ni enviar órdenes desde otra web abierta en el navegador.

La página no tiene contraseña. Lo que la protege es que el navegador dice a qué dirección llama (`Host`) y desde qué web
(`Origin`, `Sec-Fetch-Site`), y que una web no puede falsificarlo.
"""

import logging
from collections.abc import Iterator

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings

log = logging.getLogger(__name__)

CHART_LIBRARY = "https://unpkg.com/lightweight-charts@5.3.0/dist/lightweight-charts.standalone.production.js"
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        f"default-src 'self'; script-src 'self' {CHART_LIBRARY}; "
        "style-src 'self' 'unsafe-inline'; "  # la gráfica y las columnas del historial crean sus estilos al vuelo
        "img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}

_LOOPBACK = ("127.0.0.1", "localhost", "::1")
_EVERY_ADDRESS = ("0.0.0.0", "::", "")
_SAFE_METHODS = ("GET", "HEAD")


def own_hosts(settings: Settings) -> frozenset[str]:
    """Valores de `Host` con los que se puede llamar a este servidor."""
    names = {*_LOOPBACK, settings.host, *settings.allowed_hosts} - {*_EVERY_ADDRESS}
    return frozenset(host for name in names for host in _with_port(name.lower(), settings.port))


def _with_port(name: str, port: int) -> Iterator[str]:
    name = f"[{name}]" if ":" in name else name
    yield f"{name}:{port}"
    if port == 80:  # el navegador no lo escribe
        yield name


def is_local(settings: Settings) -> bool:
    """Solo se puede abrir desde este equipo."""
    return settings.host in _LOOPBACK


class OwnPageOnly:
    """Responde 403 a lo que no venga de la propia página, antes de que llegue a ninguna ruta."""

    def __init__(self, app: ASGIApp, hosts: frozenset[str]) -> None:
        self._app, self._hosts = app, hosts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._app(scope, receive, send)
            return
        if reason := self._objection(scope):
            log.warning("Rechazado %s %r: %s", scope.get("method", "WebSocket"), scope["path"], reason)
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            response = JSONResponse({"detail": f"Petición rechazada: {reason}."}, status_code=403)
            await response(scope, receive, _with_security_headers(send))
            return
        await self._app(scope, receive, _with_security_headers(send))

    def _objection(self, scope: Scope) -> str | None:
        headers = Headers(scope=scope)
        hosts, origins = headers.getlist("host"), headers.getlist("origin")
        if len(hosts) != 1 or hosts[0].lower() not in self._hosts:
            return "la dirección no es la de este servidor (si es tuya, añádela a ALLOWED_HOSTS)"
        if origins:
            return None if origins == [f"http://{hosts[0].lower()}"] else "viene de otra web"
        if scope["type"] == "websocket" or scope["method"] not in _SAFE_METHODS:
            return "falta la cabecera Origin"  # los navegadores siempre la envían
        if headers.get("sec-fetch-site", "none") not in ("same-origin", "none"):
            return "viene de otra web; escribe la dirección en el navegador"
        return None


def _with_security_headers(send: Send) -> Send:
    async def send_with_headers(message: Message) -> None:
        if message["type"] == "http.response.start":
            MutableHeaders(scope=message).update(SECURITY_HEADERS)
        await send(message)

    return send_with_headers
