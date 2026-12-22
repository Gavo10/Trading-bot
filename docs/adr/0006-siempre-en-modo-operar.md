# 0006. Siempre en modo operar

Estado: aceptada. Sustituye a la 0004

**Contexto.** El modo simulado protegía mientras se rehacía el bot. Con la versión 1.0.0 terminada, el usuario pide quitarlo
y que el programa arranque siempre operando.

**Decisión.** No hay modos: al arrancar, las órdenes van a la cuenta abierta en MetaTrader. Se conserva `ALLOW_REAL_ACCOUNT`:
sin `true`, se rechaza cada orden en una cuenta que no sea demo. El broker que simula las órdenes queda solo en las pruebas
y en la demostración.

**Consecuencias.** Hay menos código y menos ajustes. Para ver la página sin enviar órdenes está la demostración. No se puede
tener abierto a la vez que el bot original en la misma cuenta. `TRADING_MODE` y `data/simulado/` ya no se usan.
