"""La interfaz de React, ya compilada (`frontend/dist`), en la dirección principal."""

from pathlib import Path

from fastapi import HTTPException
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from app.core.config import BACKEND_DIR

PAGE_DIR = BACKEND_DIR.parent / "frontend" / "dist"
NOT_BUILT = "La interfaz no está compilada. En la carpeta frontend, ejecuta «npm.cmd ci» y después «npm.cmd run build»."


class Page(StaticFiles):
    """Puede no estar compilada: se comprueba en cada petición, sin impedir que arranque el programa.

    El navegador pregunta siempre si cambiaron los archivos: al actualizar el programa no se queda con los viejos."""

    def __init__(self, directory: Path = PAGE_DIR) -> None:
        super().__init__(directory=directory, html=True, check_dir=False)
        self._index = directory / "index.html"
        self.config_checked = True

    @property
    def is_built(self) -> bool:
        return self._index.is_file()

    async def get_response(self, path: str, scope: Scope) -> Response:
        if not self.is_built:
            raise HTTPException(404, NOT_BUILT)
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response
