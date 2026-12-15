"""Errores de los casos de uso, con el mensaje para el usuario. Los del broker están en `repositories.broker.errors`."""


class NotFoundError(LookupError):
    """La señal ya no existe."""


class InvalidRequestError(ValueError):
    """Lo que se pide no existe o no tiene sentido."""


class InvalidLotError(InvalidRequestError):
    """El broker no admite ese lotaje."""


class NotAllowedError(ValueError):
    """La acción no se puede hacer en el estado actual. No se ha enviado nada."""
