"""Errores del broker. La diferencia importa al enviar una orden: solo el último deja en duda si entró."""


class BrokerConnectionError(RuntimeError):
    """No hay conexión con MetaTrader, o se perdió antes de enviar nada. Una orden que falla así no entró."""


class OrderRejectedError(RuntimeError):
    """La orden no se envió o MetaTrader la rechazó: se sabe que no entró. El mensaje es para el usuario."""


class OrderOutcomeUnknownError(RuntimeError):
    """La orden se envió y no se sabe si entró, entera o en parte. No se debe repetir sin comprobarlo antes:

    - una apertura, con `Trading.find_fill`;
    - un cierre o un cambio de SL/TP, con `Trading.position_status`."""
