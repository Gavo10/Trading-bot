# Arquitectura

Estado: aprobada el 14 de diciembre de 2026.
Las referencias `archivo.py:línea` de este documento apuntan al proyecto original (commit `877c5ed`).

## 1. Qué hace la aplicación

Dashboard local que se conecta a MetaTrader 5 y:

- muestra la gráfica en vivo de XAUUSD, EURUSD y BTCUSD, con zonas, soportes, resistencias y Fibonacci;
- detecta posibles trades (Pullback, RSI, Ruptura, Order Blocks y FVG) en M15, M30 y H1;
- abre, gestiona y cierra operaciones, a mano o mediante agentes;
- opera las señales de canales de Telegram;
- evalúa cada estrategia con un backtest y Monte Carlo;
- muestra el historial de la cuenta, el análisis por agente y una sección de aprendizaje.

Puntos de entrada: `server.py` (aplicación), `mt5_process.py` (proceso hijo que habla con MetaTrader) y
`telegram_login.py` (inicio de sesión, una vez).

## 2. Diagnóstico del original

| Medida | Valor |
|---|---|
| Python | 20 módulos, unas 6.700 líneas |
| Interfaz | unas 7.700 líneas (`app.js` 4.514, `learning.js` 1.517, `styles.css` 1.279, `index.html` 458) |
| Pruebas automáticas | ninguna |
| Archivo más cargado | `server.py`, 2.012 líneas |

### Lo que está bien y se conserva

- MetaTrader corre en un proceso aparte: una orden lenta del broker no congela la página.
- Los cálculos (`signals`, `zones`, `exits`, `levels`, `backtest`) casi no tienen efectos externos.
- Los JSON se guardan en un temporal y luego se reemplazan.
- Las órdenes pasan de una en una por un candado y tienen prioridad sobre las lecturas.

### Problemas de estructura

1. `server.py` mezcla API, WebSocket, bucles de fondo, reglas de trading, agentes y arranque. El estado
   compartido vive en unos 30 atributos sueltos de `app.state`.
2. Cada pestaña abierta consulta MetaTrader 4 veces por segundo (`server.py:1867`). El coste crece con las pestañas.
3. `SignalBook` y `TelegramBook` mezclan reglas, persistencia en JSON y escritura de CSV.
4. Las señales son diccionarios sin tipo, con unos 40 campos. Un error en un nombre no se detecta.
5. `lot_settings.py` depende de `mt5_client.py`, así que no se puede probar sin la librería de MetaTrader.
6. `app.js` es un solo archivo con estado global y actualización manual del DOM.
7. La historia de versiones (v48, v58, v60...) está en los comentarios y en un README de 98 KB.

### Fallos confirmados

Reproducidos con funciones simuladas, sin conectar con MetaTrader.

| # | Fallo | Dónde | Efecto |
|---|---|---|---|
| F1 | Cierre parcial repetido | `server.py:984-993` | Al tocar TP1 se cierra la parte y después se mueve el SL. Si MetaTrader rechaza el SL, no se guarda que TP1 ya se procesó y, a los 5 segundos, se cierra otra parte. No ocurre con 0,01 lotes, porque ahí no hay parciales. |
| F2 | La API no comprueba el origen | `server.py:1082`, sin middleware | Aceptar una señal o cerrar una posición no exige cuerpo ni token, y la petición se procesa aunque venga de otra web. Una página abierta en el mismo navegador podría intentar enviar órdenes. |

### Riesgos leídos en el código, sin reproducir

| # | Riesgo | Dónde |
|---|---|---|
| R1 | Si el proceso de MetaTrader muere durante una orden, el error es `MT5Error`, que la ruta de aceptar no trata. La señal sigue pendiente aunque la orden pudo haber entrado. | `server.py:222`, `server.py:1339` |
| R2 | `.env.example` está en `.gitignore`: quien clone el repositorio no recibe la plantilla. | `.gitignore` |

## 3. Código inútil

Revisado con vulture, ruff y un conteo propio de referencias. Hay poco código muerto: el problema principal es la
mezcla de responsabilidades. En JavaScript y CSS no se encontraron funciones, clases ni ids sin uso.

| Elemento | Motivo | Acción |
|---|---|---|
| `backtest.VERDICTS` | sin referencias | eliminar |
| `zones.describe` | sin referencias | eliminar |
| Serie `"all"` que devuelve `DailySummary.update` | se calcula y nadie la lee | eliminar la serie; el Excel se conserva |
| `reached` y `targets` de `telegram_parser` | repiten `exits.reached` y `exits.stop_after` | unificar en `domain/exits.py` |
| `_wilder` (2 copias) y `_ema` (2 copias) | duplicadas | unificar en `domain/indicators.py`, comparando resultados |
| Segundos por temporalidad (4 copias en Python, 2 en JS) | duplicados | una sola definición por lenguaje |
| Conversión de formatos antiguos al cargar señales | solo sirve para archivos viejos | mover al importador de datos |
| `AUTO_MIN_PROBABILITY` y `REQUIRE_PROFITABLE_TELEGRAM` | opciones apagadas | conservar como configuración |
| Seguimiento de M5 para señales anteriores a la v60 | no hay posiciones abiertas en los datos revisados | eliminar el seguimiento; M5 se sigue leyendo para zonas y backtest |

## 4. Arquitectura objetivo

```
Tradebot-with-metatrader/
├── backend/
│   ├── app/
│   │   ├── main.py            arranque y montaje
│   │   ├── core/              configuración, registro, dependencias, seguridad
│   │   ├── domain/            reglas puras: sin FastAPI, sin disco y sin MetaTrader
│   │   │   ├── models.py      Signal, TelegramTrade, Bar, Zone...
│   │   │   ├── broker.py      SymbolSpec, Quote, Fill, Position, AccountTrade...
│   │   │   ├── indicators.py  EMA, RSI, ATR, ADX
│   │   │   ├── patterns.py    Pullback, RSI, Ruptura
│   │   │   ├── zones.py       Order Blocks y FVG
│   │   │   ├── levels.py      soportes, resistencias, Fibonacci
│   │   │   ├── exits.py       SL, TP1-TP3, parciales, trailing
│   │   │   ├── lots.py        lotajes que admite el broker
│   │   │   ├── scanning.py    todo lo que se saca de las velas al cerrar una
│   │   │   ├── lifecycle.py   vida de una señal: caducidad, resultado y ejecución
│   │   │   ├── odds.py        probabilidad de éxito
│   │   │   ├── backtest.py    simulación y Monte Carlo
│   │   │   ├── watch.py       qué falta para cada señal y tendencia
│   │   │   ├── broker_time.py hora del servidor del broker
│   │   │   ├── telegram_parser.py
│   │   │   ├── telegram_profile.py  estilo y acierto de los canales
│   │   │   └── results.py     forma de los datos que salen del dominio
│   │   ├── services/          casos de uso
│   │   │   ├── market_scanner.py    busca señales al cerrar cada vela
│   │   │   ├── signal_service.py    ciclo de vida de una señal
│   │   │   ├── order_service.py     abrir, cerrar, parciales (único que envía órdenes)
│   │   │   ├── exit_manager.py      escalera y trailing
│   │   │   ├── position_monitor.py  posiciones de las señales y las abiertas fuera del programa
│   │   │   ├── agent_service.py     casillas y reglas de los agentes
│   │   │   ├── trading_cycle.py     bucle de fondo: repasa cada símbolo cada 2 segundos
│   │   │   ├── errors.py            lo que no existe y lo que no se puede hacer
│   │   │   ├── telegram_service.py
│   │   │   ├── backtest_service.py
│   │   │   ├── history_service.py   historial, resultados diarios y Excel
│   │   │   └── live_feed.py         una lectura de MetaTrader para todas las pestañas
│   │   ├── repositories/      disco y sistemas externos
│   │   │   ├── broker/        datos de mercado y órdenes: MetaTrader o simulado (ver 6)
│   │   │   ├── signals.py, telegram_trades.py, settings.py, odds.py
│   │   │   ├── history_csv.py, daily_excel.py, telegram_messages.py
│   │   │   ├── paths.py, files.py, records.py   rutas, escritura atómica y conversión de los JSON
│   │   │   └── telegram_client.py
│   │   └── api/               routers, esquemas Pydantic y WebSocket
│   ├── tests/                 unit, characterization, integration
│   └── pyproject.toml
├── frontend/
│   └── src/
│       ├── features/          chart, signals, agents, account, history, analysis, learning, alerts
│       └── shared/            cliente API, WebSocket, formato, componentes comunes
├── scripts/                   importar datos, iniciar sesión en Telegram
├── data/                      datos locales, fuera de git
└── docs/
```

### Reglas de dependencia

- `api` usa `services`. `services` usa `domain` y las interfaces de `repositories`. `domain` no importa nada de las otras capas.
- Solo `order_service` puede enviar órdenes. Es el único lugar que hay que auditar para saber qué mueve dinero. Los demás
  servicios reciben `AccountReader`, que solo lee, y una prueba lo comprueba.
- Los parámetros de trading no cambian con la reestructuración.

### Patrones, solo donde resuelven un problema

| Patrón | Dónde | Problema que resuelve |
|---|---|---|
| Adapter | `repositories/broker` | probar sin MetaTrader y sin enviar órdenes |
| Repository | señales, ajustes, historial | separar reglas y archivos |
| Observer | `live_feed` | leer una vez y repartir a todas las pestañas |

Las estrategias no llevan jerarquía de clases: siguen siendo funciones.

## 5. Contrato entre backend y frontend

Se conservan las rutas actuales para poder comparar ambas versiones. Los esquemas pasan a Pydantic y los tipos de
TypeScript se generan desde OpenAPI. Los mensajes del WebSocket se documentan aparte, porque OpenAPI no los describe.

| Ruta | Uso |
|---|---|
| `GET/PUT /api/lot` | lotaje por símbolo |
| `POST /api/daily/refresh` | resultado por día |
| `POST /api/signals/{id}/{accept, close, reject, decline, dismiss}` | decisiones sobre una señal |
| `PUT /api/signals/{id}/close-at`, `PUT /api/telegram/{id}/close-at`, `PUT /api/close-at-all` | TP en el que se cierra todo |
| `POST /api/telegram/{id}/close`, `POST /api/positions/{ticket}/close`, `POST /api/close-trades` | cierres |
| `PUT /api/agents/{name}` | casillas de los agentes |
| `GET /api/history`, `GET /api/trade-bars`, `GET /api/bars`, `GET /api/fibonacci` | consultas |
| `WS /ws` | mensajes `history`, `update` y `status` |

## 6. Seguridad de las operaciones

- `TRADING_MODE=simulado` por defecto: los precios son los de MetaTrader y las órdenes se simulan. Operar exige cambiarlo
  a propósito.
- En modo simulado el proceso de MetaTrader se crea sin las operaciones de órdenes y no inicia sesión, porque cambiaría
  la cuenta del terminal que puede estar usando el original.
- Justo antes de cada orden se mira la cuenta abierta en el terminal. Si no es demo, hace falta `ALLOW_REAL_ACCOUNT=true`.
- Solo `repositories/broker/mt5_orders.py` llama a `order_send`, y ninguna orden se reintenta sola.
- Puerto 8010 por defecto, para no chocar con el original, que usa el 8000.
- El original y el nuevo no deben operar a la vez la misma cuenta: los dos gestionarían las mismas señales.
- El servidor rechaza peticiones y WebSockets cuyo `Origin` o `Host` no sea el propio.

### El broker

`MarketData` (conexión, símbolos, velas y precios) y `Trading` (cuenta, posiciones y órdenes) son dos interfaces, en
`repositories/broker/interface.py`. La parte de `Trading` que solo lee es `AccountReader`. `factory.create_broker` elige la segunda: `Mt5TradingClient` o `SimulatedTrading`, que
solo recibe la primera.

```
servicios -> Mt5MarketClient / Mt5TradingClient -> Mt5Process (cola, urgentes primero) -> mt5_child -> MetaTrader5
```

Una orden puede acabar con uno de estos errores:

| Error | Significado | Qué hacer |
|---|---|---|
| `BrokerConnectionError` | No hay conexión y no se envió nada | Se puede volver a intentar |
| `OrderRejectedError` | No se envió o MetaTrader la rechazó | Mostrar el mensaje |
| `OrderOutcomeUnknownError` | Se envió y no se sabe si entró, entera o en parte | Comprobarlo antes de repetirla: una apertura con `find_fill`; un cierre o un cambio de SL/TP con `position_status` |

Es dudosa una orden si el proceso muere o falla después de recibirla, si `order_send` no devuelve nada (salvo los errores
que aseguran que no salió) o si responde 10010, 10011, 10012, 10023, 10028, 10031 o un código sin documentar.

### Órdenes en duda

Antes de abrir o de cerrar una parte se guarda en la señal lo que se va a hacer (`opening`, `partial`). Así, perder la
respuesta, cerrar la página o reiniciar el programa dejan el mismo rastro, y la orden no se repite sola.

| Orden | Cómo se aclara | Si no se aclara |
|---|---|---|
| Abrir | Cada vuelta se busca con `find_fill`, por símbolo, lado, quién la abrió y hora, sin contar los tickets conocidos. Mientras tanto nadie puede aceptar, rechazar ni quitar esa señal, y no se abre otra del mismo origen en el símbolo | A los 5 minutos se deja de buscar y no se envía otra. La señal queda a la vista con un aviso hasta que el usuario la declina. Si la orden entrara después, saldría como posición de fuera |
| Cerrar una parte | Si la posición tiene menos lotes que antes, entró. El SL se mueve sin esperar | A los 5 minutos con los mismos lotes, se da por no hecho y se vuelve a intentar |
| Cerrar entera | Vale si la posición ya está cerrada | Se avisa. Si se cierra más tarde, se registra sola |
| Cambiar SL o TP | Vale si la posición ya tiene esos niveles | Se avisa, o se repite el mismo valor |

Las operaciones de un modo no se gestionan, cierran ni muestran en el otro: se avisa en el registro al arrancar.

Las posiciones simuladas se guardan en `simulado.json`, con tickets negativos para que nunca coincidan con uno real. Lo
que no se simula está en `simulated.py`.

## 7. Pruebas

- **Caracterización:** mismas velas de entrada en el código original y en el nuevo, y mismo resultado. Velas sintéticas,
  sin datos de la cuenta en el repositorio.
- **Broker:** el adaptador nuevo y el `mt5_client.py` original reciben la misma librería MetaTrader5 falsa y deben enviarle
  las mismas peticiones. El proceso aparte se prueba de verdad, con esa librería.
- **Servicios:** las decisiones de `server.py` y los servicios nuevos pasan por las mismas situaciones con el mismo broker
  falso. Los fallos corregidos se reproducen en el original.
- **Unitarias:** dominio y servicios con el broker simulado y una fuente de mercado falsa (`tests/fakes`).
- **Integración:** rutas y WebSocket con pytest y httpx.
- **Frontend:** Vitest y Testing Library.
- Cada fase termina con pytest, ruff y mypy en verde; en el frontend, también `tsc` y lint.

Lo que no cubren las pruebas automáticas: el comportamiento real del broker. Se comprueba en una cuenta demo en la fase 9.
