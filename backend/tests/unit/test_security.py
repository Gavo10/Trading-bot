"""Nadie más que la propia página puede usar la aplicación. Recorre todas las rutas: una nueva queda incluida."""

import asyncio
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts

from app.api.page import PAGE_DIR
from app.core.config import Settings
from app.core.security import CHART_LIBRARY, own_hosts
from app.main import create_app
from tests.fakes.web import HOST, ORIGIN, PageSocket, browser

FOREIGN: dict[str, dict[str, str]] = {
    "otra web": {"host": HOST, "origin": "https://web-ajena.example"},
    "otra web, sin CORS": {"host": HOST, "origin": "https://web-ajena.example", "content-type": "text/plain"},
    "DNS rebinding": {"host": "web-ajena.example:8010", "origin": "http://web-ajena.example:8010"},
    "DNS rebinding sin Origin": {"host": "web-ajena.example:8010", "sec-fetch-site": "same-origin"},
    "marco o archivo local": {"host": HOST, "origin": "null"},
    "otro puerto del equipo": {"host": HOST, "origin": "http://127.0.0.1:3000"},
    "el original": {"host": HOST, "origin": "http://127.0.0.1:8000"},
    "con https": {"host": HOST, "origin": f"https://{HOST}"},
    "otro nombre del equipo": {"host": HOST, "origin": "http://localhost:8010"},
    "Host de otro puerto": {"host": "127.0.0.1:8000", "origin": "http://127.0.0.1:8000"},
    "Host sin puerto": {"host": "127.0.0.1", "origin": "http://127.0.0.1"},
    "Host parecido": {"host": f"{HOST}.web-ajena.example", "origin": ORIGIN},
    "Origin vacío": {"host": HOST, "origin": ""},
    "imagen o enlace de otra web": {"host": HOST, "sec-fetch-site": "cross-site"},
    "otro puerto, sin Origin": {"host": HOST, "sec-fetch-site": "same-site"},
}
SETTINGS = Settings(_env_file=None, port=8010, host="127.0.0.1", allowed_hosts=())  # type: ignore[call-arg]


class Untouchable:
    """Servicios que apuntan si alguien los usa."""

    def __init__(self) -> None:
        self.used: list[str] = []

    def __getattr__(self, name: str) -> Any:
        self.used.append(name)
        raise AssertionError(f"La petición llegó a los servicios: {name}")


def make_app() -> tuple[FastAPI, Untouchable]:
    app = create_app(SETTINGS)
    app.state.services = services = Untouchable()
    return app, services


def every_request() -> list[tuple[str, str]]:
    """Método y dirección de cada ruta HTTP, también las de archivos y las que pone FastAPI."""
    found = []
    for route in iter_route_contexts(create_app(SETTINGS).routes):
        path = cast(str, route.path)
        for name, value in (("ticket", "1"), ("action", "accept")):
            path = path.replace(f"{{{name}}}", value)
        if path == "/static":
            found.append(("GET", "/static/app.js"))
        elif path == "/nueva":
            found.append(("GET", "/nueva/"))
        elif path != "/ws":
            found += [(method, path) for method in sorted(route.methods or ())]
    return found


def test_every_route_is_checked() -> None:
    requests = every_request()
    paths = create_app(SETTINGS).openapi()["paths"]
    described = {(method.upper(), path) for path, methods in paths.items() for method in methods}
    assert len(described) == 16
    assert len(requests) == len(described) + 5  # /openapi.json (GET y HEAD), la página, sus archivos y la nueva


@pytest.mark.parametrize("attack", FOREIGN)
def test_foreign_requests_do_not_reach_any_route(attack: str) -> None:
    async def scenario() -> None:
        app, services = make_app()
        async with browser(app, FOREIGN[attack]) as client:
            for method, path in [*every_request(), ("OPTIONS", "/api/lot"), ("POST", "/no-existe")]:
                response = await client.request(method, path, content='{"lot": 1, "which": "all", "enabled": true}')
                assert response.status_code == 403, (method, path)
                assert "access-control-allow-origin" not in response.headers
                if method != "HEAD":
                    assert response.json()["detail"].startswith("Petición rechazada: ")
        assert services.used == []

    asyncio.run(scenario())


@pytest.mark.parametrize("attack", FOREIGN)
def test_foreign_pages_cannot_open_the_socket(attack: str) -> None:
    async def scenario() -> None:
        app, services = make_app()
        async with PageSocket(app, headers=FOREIGN[attack]) as page:
            assert page.answer == {"type": "websocket.close", "code": 1008}
        assert services.used == []

    asyncio.run(scenario())


def test_the_own_page_passes_everywhere() -> None:
    async def scenario() -> None:
        app, _ = make_app()
        async with browser(app) as client:
            for method, path in every_request():
                assert (await client.request(method, path)).status_code != 403, (method, path)

    asyncio.run(scenario())


def test_without_origin_only_reading_is_allowed() -> None:
    """Escribir la dirección o abrir un favorito no lleva Origin; enviar algo desde un navegador, siempre."""

    async def scenario() -> None:
        app, services = make_app()
        for extra in ({}, {"sec-fetch-site": "none"}, {"sec-fetch-site": "same-origin"}):
            async with browser(app, {"host": HOST, **extra}) as client:
                assert (await client.get("/")).status_code == 200
                assert (await client.get("/api/health")).status_code == 200
                for method, path in every_request():
                    if method in ("POST", "PUT"):
                        assert (await client.request(method, path)).status_code == 403
            async with PageSocket(app, headers={"host": HOST, **extra}) as page:
                assert page.answer["type"] == "websocket.close"
        assert services.used == []

    asyncio.run(scenario())


def test_repeated_headers_are_rejected() -> None:
    async def scenario() -> None:
        app, _ = make_app()
        for repeated in ([("host", HOST), ("host", "otro")], [("host", HOST), ("origin", ORIGIN), ("origin", "null")]):
            async with browser(app, {}) as client:
                assert (await client.get("/api/health", headers=repeated)).status_code == 403

    asyncio.run(scenario())


def own(**values: Any) -> frozenset[str]:
    return own_hosts(SETTINGS.model_copy(update=values))


def test_own_addresses() -> None:
    local = {"127.0.0.1:8010", "localhost:8010", "[::1]:8010"}
    assert own() == local
    assert own(host="0.0.0.0") == local  # abrirlo a la red no basta: hay que decir con qué dirección
    assert own(host="0.0.0.0", allowed_hosts=("192.168.1.20", "Mi-PC")) == {*local, "192.168.1.20:8010", "mi-pc:8010"}
    assert own(host="192.168.1.20") == {*local, "192.168.1.20:8010"}
    assert own(port=80) >= {"localhost", "localhost:80"}


def test_responses_protect_the_page() -> None:
    async def scenario() -> None:
        app, _ = make_app()
        async with browser(app, {"host": HOST}) as client:
            for path, status in (("/", 200), ("/static/app.js", 200), ("/api/health", 200), ("/nada", 404)):
                response = await client.get(path)
                assert response.status_code == status
                policy = response.headers["content-security-policy"]
                assert "frame-ancestors 'none'" in policy
                assert "'unsafe-inline'" not in policy.split("script-src")[1].split(";")[0]
                assert response.headers["x-frame-options"] == "DENY"
                assert response.headers["x-content-type-options"] == "nosniff"
            page = await client.get("/")
            assert page.headers["cache-control"].startswith("no-")

    asyncio.run(scenario())


def test_the_chart_library_is_pinned() -> None:
    html = (PAGE_DIR / "index.html").read_text(encoding="utf-8")
    script = html.split(CHART_LIBRARY)[1].split(">")[0]
    assert 'integrity="sha256-' in script
    assert 'crossorigin="anonymous"' in script
