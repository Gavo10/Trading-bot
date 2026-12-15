"""Las páginas: la del proyecto original en `/`, igual que allí, y la de React en `/nueva/`, hasta que la sustituya."""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from app.api.stream import PAGE_VERSION
from app.core.config import BACKEND_DIR

PAGE_DIR = BACKEND_DIR / "legacy_ui"
NEW_PAGE_DIR = BACKEND_DIR.parent / "frontend" / "dist"
NOT_BUILT = "La interfaz nueva no está compilada. En la carpeta frontend, ejecuta «npm ci» y después «npm run build»."

router = APIRouter(include_in_schema=False)


class PageFiles(StaticFiles):
    """El navegador pregunta siempre si cambiaron: al actualizar el programa no se queda con los viejos."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


class NewPage(PageFiles):
    """Puede no estar compilada: se comprueba en cada petición, sin impedir que arranque el programa."""

    def __init__(self, directory: Path = NEW_PAGE_DIR) -> None:
        super().__init__(directory=directory, html=True, check_dir=False)
        self._index = directory / "index.html"
        self.config_checked = True

    async def get_response(self, path: str, scope: Scope) -> Response:
        if not self._index.is_file():
            raise HTTPException(404, NOT_BUILT)
        return await super().get_response(path, scope)


@router.get("/")
def read_page() -> HTMLResponse:
    """Con la versión en las direcciones de sus archivos, para que una nueva nunca salga de la caché."""
    html = (PAGE_DIR / "index.html").read_text(encoding="utf-8")
    for name in ("app.js", "learning.js", "styles.css"):
        html = html.replace(f'/static/{name}"', f'/static/{name}?v={PAGE_VERSION}"')
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})
