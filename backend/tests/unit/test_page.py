"""La interfaz compilada, en la dirección principal."""

import asyncio
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import Response

from app.api.page import NOT_BUILT, Page
from tests.fakes.web import browser


def answers(directory: Path, *paths: str) -> list[Response]:
    async def scenario() -> list[Response]:
        app = FastAPI()
        app.mount("/", Page(directory))
        async with browser(app) as client:
            return [await client.get(path) for path in paths]

    return asyncio.run(scenario())


def test_without_building_it_says_what_to_do(tmp_path: Path) -> None:
    for response in answers(tmp_path / "dist", "/", "/assets/app.js"):
        assert (response.status_code, response.json()) == (404, {"detail": NOT_BUILT})


def test_once_built_it_is_served_without_stale_copies(tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<title>Nueva</title>", encoding="utf-8")
    (tmp_path / "assets" / "app.js").write_text("1", encoding="utf-8")
    page, script, missing = answers(tmp_path, "/", "/assets/app.js", "/assets/otro.js")
    assert (page.status_code, page.text) == (200, "<title>Nueva</title>")
    assert page.headers["cache-control"] == script.headers["cache-control"] == "no-cache"
    assert missing.status_code == 404


@pytest.mark.parametrize("path", ["/..%2Fsecreto.txt", "/%2e%2e/secreto.txt", "/..%5Csecreto.txt"])
def test_nothing_outside_its_folder_is_served(tmp_path: Path, path: str) -> None:
    (tmp_path / "secreto.txt").write_text("x", encoding="utf-8")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("", encoding="utf-8")
    (response,) = answers(tmp_path / "dist", path)
    assert response.status_code == 404
