"""Mensajes de los canales exportados al iniciar sesión en Telegram. Solo se leen, para el perfil de los canales."""

import logging
from pathlib import Path

from pydantic import TypeAdapter

from app.domain.results import StoredMessage
from app.repositories.files import parse_json

log = logging.getLogger(__name__)


class ExportedMessage(StoredMessage, total=False):
    """`editado`: hora de la última edición, en ISO 8601."""

    editado: str | None


_MESSAGES: TypeAdapter[list[ExportedMessage]] = TypeAdapter(list[ExportedMessage])


def parse_messages(content: bytes) -> list[ExportedMessage]:
    """ValueError si no tiene el formato de los mensajes exportados."""
    return _MESSAGES.validate_python(parse_json(content, list))


def load_messages(path: Path) -> list[ExportedMessage]:
    """Los mensajes guardados. Ninguno si el archivo no existe o no se puede leer: solo falta el perfil."""
    try:
        return parse_messages(path.read_bytes())
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as error:
        log.warning("No se pudo leer %s: %s", path.name, error)
        return []
