"""La interfaz del proyecto original, hasta que esté la de React (fase 8). Se sirve igual que allí."""

from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from app.api.stream import PAGE_VERSION
from app.core.config import BACKEND_DIR

PAGE_DIR = BACKEND_DIR / "legacy_ui"

router = APIRouter(include_in_schema=False)


class PageFiles(StaticFiles):
    """El navegador pregunta siempre si cambiaron: al actualizar el programa no se queda con los viejos."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


@router.get("/")
def read_page() -> HTMLResponse:
    """Con la versión en las direcciones de sus archivos, para que una nueva nunca salga de la caché."""
    html = (PAGE_DIR / "index.html").read_text(encoding="utf-8")
    for name in ("app.js", "learning.js", "styles.css"):
        html = html.replace(f'/static/{name}"', f'/static/{name}?v={PAGE_VERSION}"')
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})
