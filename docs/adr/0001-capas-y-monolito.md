# 0001. Un solo backend por capas

Estado: propuesta

**Contexto.** `server.py` concentra la API, los bucles y las reglas de trading. El bot lo usa una persona en su equipo.

**Decisión.** Un único proceso FastAPI dividido en `api`, `services`, `domain`, `repositories` y `core`. MetaTrader sigue en
un proceso aparte.

**Consecuencias.** Las reglas se prueban sin MetaTrader. No se añaden microservicios ni colas, que aquí no resuelven nada.
