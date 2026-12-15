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
│   │   ├── main.py            arranque de la aplicación web
│   │   ├── assembly.py        crea los servicios, los pone en marcha y los cierra en orden
│   │   ├── core/              configuración, registro y control de origen (`security.py`)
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
│   │   │   ├── telegram_parser.py, telegram_channels.py   mensajes y nombres de los canales
│   │   │   ├── telegram_lifecycle.py   vida de una operación de Telegram
│   │   │   ├── telegram_profile.py  estilo y acierto de los canales
│   │   │   ├── attribution.py qué estrategia o canal abrió una operación del historial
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
│   │   │   ├── trade_book.py        lo que `order_service` necesita de un libro de operaciones
│   │   │   ├── telegram_book.py     operaciones de Telegram: mensajes, niveles y cierre
│   │   │   ├── telegram_service.py  abre las señales de Telegram y sube su SL
│   │   │   ├── backtest_service.py  backtest, perfil de los canales y estudio de Fibonacci, en un hilo
│   │   │   ├── history_service.py   historial de la cuenta
│   │   │   ├── daily_service.py     resultado por día y Excel
│   │   │   ├── chart_service.py     velas anteriores, de una operación y de Fibonacci
│   │   │   ├── server_clock.py      horas del servidor del broker y UTC
│   │   │   ├── connection.py        vigila la conexión con MetaTrader y la recupera
│   │   │   ├── live_feed.py         una lectura de MetaTrader para todas las pestañas
│   │   │   ├── page_state.py        lo que enseña la página y ya está en memoria
│   │   │   └── alerts.py            avisos de lo que no está a la vista
│   │   ├── repositories/      disco y sistemas externos
│   │   │   ├── broker/        datos de mercado y órdenes: MetaTrader o simulado (ver 6)
│   │   │   ├── signals.py, telegram_trades.py, settings.py, odds.py
│   │   │   ├── history_csv.py, daily_excel.py, telegram_messages.py
│   │   │   ├── paths.py, files.py, records.py   rutas, escritura atómica y conversión de los JSON
│   │   │   └── telegram_client.py   mensajes de los canales, con Telethon
│   │   └── api/               un router por tema
│   │       ├── schemas/       modelos de entrada y salida, y de los mensajes de `/ws`
│   │       ├── views.py       de los datos de los servicios a esos modelos
│   │       ├── errors.py      de los errores a códigos HTTP
│   │       ├── dependencies.py  servicios y símbolo de cada petición
│   │       ├── stream.py      `/ws`
│   │       └── page.py        la página temporal en `/` y la nueva en `/nueva/`
│   ├── legacy_ui/             página del original, temporal: se borra en la fase 8
│   ├── tests/                 unit, characterization, integration; `demo.py`: la aplicación sin MetaTrader
│   └── pyproject.toml
├── frontend/
│   └── src/
│       ├── features/          chart, signals, agents, account, history, analysis, learning, alerts
│       ├── shared/            cliente API, WebSocket, formato, componentes comunes
│       └── app/               la página: cabecera, navegación y avisos de conexión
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

`LiveFeed.subscribe` da un buzón a cada página. `LiveFeed` lee una vez por vuelta y deja en cada buzón solo lo que ha
cambiado; lo nuevo sustituye a lo que la página aún no ha recogido, así que una lenta no frena a las demás ni acumula
datos. Sin páginas abiertas no lee nada.

Las estrategias no llevan jerarquía de clases: siguen siendo funciones.

## 5. Contrato entre backend y frontend

Se conservan las rutas actuales para poder comparar ambas versiones. Los esquemas pasan a Pydantic y los tipos de
TypeScript se generan desde OpenAPI (`/openapi.json`). Los mensajes del WebSocket están en `WEBSOCKET.md`, porque OpenAPI
no los describe.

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
| `GET /api/health` | estado y modo |

### Errores

Siempre `{"detail": "mensaje para el usuario"}`, salvo los de validación de FastAPI (422), donde `detail` es una lista. Se
traducen en `api/errors.py`.

| Código | Cuándo |
|---|---|
| 400 | petición con datos que no valen: temporalidad o símbolo no válidos |
| 403 | no viene de la propia página |
| 404 | no existe la señal, la operación, el símbolo o el agente |
| 409 | no se puede hacer ahora, o la orden no se envió o se rechazó (también si MetaTrader no da el precio o las posiciones) |
| 422 | lotaje fuera de los límites, o un campo que falta o no es del tipo |
| 503 | no hay conexión con MetaTrader, o aún no hay datos: no se envió nada y se puede repetir |
| 504 | se envió la orden y no se sabe si entró: no repetirla sin comprobarlo |
| 500 | error inesperado. El detalle queda en el registro |

### Diferencias con el original

`test_contract_parity.py` compara las respuestas y los mensajes. Solo cambia esto:

- 503 y 504 en vez de 409 o 500 cuando falla la conexión o no se sabe si entró la orden, y 403 a lo que no es la página.
- Campos nuevos: `mode` en `history` e `in_doubt` en las señales.
- Un dato que no ha cambiado no se vuelve a enviar, y `status` llega una vez, no en cada intento de conectar.
- Sin `/docs` ni `/redoc`: cargan programas de otra web. Queda `/openapi.json`.

### Página temporal

`legacy_ui/` es `static/` del commit de referencia con estos cambios:

- indicador permanente de modo simulado u operar;
- una señal con la orden en duda muestra su nota y desactiva Aceptar y Rechazar;
- la librería de la gráfica lleva `integrity`: el navegador no la ejecuta si no es exactamente la esperada;
- los textos que nombraban `server.py`.

## 6. Seguridad de las operaciones

- `TRADING_MODE=simulado` por defecto: los precios son los de MetaTrader y las órdenes se simulan. Operar exige cambiarlo
  a propósito.
- En modo simulado el proceso de MetaTrader se crea sin las operaciones de órdenes y no inicia sesión, porque cambiaría
  la cuenta del terminal que puede estar usando el original.
- Justo antes de cada orden se mira la cuenta abierta en el terminal. Si no es demo, hace falta `ALLOW_REAL_ACCOUNT=true`.
- Solo `repositories/broker/mt5_orders.py` llama a `order_send`, y ninguna orden se reintenta sola.
- Puerto 8010 por defecto, para no chocar con el original, que usa el 8000.
- El original y el nuevo no deben operar a la vez la misma cuenta: los dos gestionarían las mismas señales.
- Solo se atiende a la propia página (ver abajo).
- El puerto se reserva antes de conectar con MetaTrader: un segundo programa no llega a arrancar.

### Control de origen

`core/security.py` revisa cada petición HTTP y cada WebSocket antes de que lleguen a una ruta. Si no cumple, 403.

| Cabecera | Regla |
|---|---|
| `Host` | Una sola, y propia: `127.0.0.1`, `localhost`, `[::1]`, `HOST` o `ALLOWED_HOSTS`, con el puerto del programa. Impide el DNS rebinding |
| `Origin`, si viene | Una sola, e igual a `http://<Host>`. No valen `null`, otro puerto del equipo, `https` ni otro nombre del mismo equipo |
| Sin `Origin` | Solo `GET` y `HEAD`, y con `Sec-Fetch-Site` ausente, `same-origin` o `none`. `POST`, `PUT` y WebSocket se rechazan: un navegador siempre lo envía |

- `HOST=0.0.0.0` no añade ninguna dirección: hay que ponerla en `ALLOWED_HOSTS`. Al arrancar se avisa de que no hay
  contraseña.
- Un enlace a la página desde otra web también da 403: hay que escribir la dirección o usar un favorito.
- No hay CORS. `Content-Security-Policy` solo admite los programas propios y la librería de la gráfica; con
  `X-Frame-Options`, impide abrir la página dentro de otra web.
- No protege de otros programas del equipo, que pueden enviar las cabeceras que quieran.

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
| Abrir una de Telegram | Igual. Mientras tanto, otra señal de Telegram no se abre: queda omitida con el motivo | A los 5 minutos queda omitida con el aviso de comprobarlo en MetaTrader |
| Cerrar una parte | Si la posición tiene menos lotes que antes, entró. El SL se mueve sin esperar | A los 5 minutos con los mismos lotes, se da por no hecho y se vuelve a intentar |
| Cerrar entera | Vale si la posición ya está cerrada | Se avisa. Si se cierra más tarde, se registra sola |
| Cambiar SL o TP | Vale si la posición ya tiene esos niveles | Se avisa, o se repite el mismo valor |

Un mensaje de Telegram abre como mucho una orden, aunque llegue dos veces o lo editen. Una operación de Telegram que al
arrancar sigue en `executing` es una orden en duda: se busca desde la hora del mensaje y no se repite.

Al cerrar el programa se espera a las páginas abiertas 3 segundos como mucho, se paran los bucles, se espera a las órdenes
en curso y después se cierra la conexión.

Las operaciones de un modo no se gestionan, cierran ni muestran en el otro: se avisa en el registro al arrancar.

### Datos de cada modo

| Modo | Dónde se escribe |
|---|---|
| `operar` | `DATA_DIR`, donde también escribe el importador |
| `simulado` | `DATA_DIR/simulado/` |

Los mensajes exportados y la sesión de Telegram valen para los dos modos y están en `DATA_DIR`.

Las posiciones simuladas se guardan en `simulado.json`, con tickets negativos para que nunca coincidan con uno real. Lo
que no se simula está en `simulated.py`.

### Órdenes desde la interfaz

En `frontend/`, todas las peticiones sobre operaciones pasan por `features/signals/lib/orderDesk.ts`: una en marcha por
operación, ninguna se reintenta sola y, tras un 504, un 500 o quedarse sin respuesta, no se puede repetir sin comprobarlo.

El servidor de desarrollo de Vite solo cambia el `Origin` de las peticiones de su propia página. Si lo cambiara siempre,
otra web podría enviar órdenes a través de él (`dev-proxy.ts`).

## 7. Pruebas

- **Caracterización:** mismas velas de entrada en el código original y en el nuevo, y mismo resultado. Velas sintéticas,
  sin datos de la cuenta en el repositorio.
- **Broker:** el adaptador nuevo y el `mt5_client.py` original reciben la misma librería MetaTrader5 falsa y deben enviarle
  las mismas peticiones. El proceso aparte se prueba de verdad, con esa librería.
- **Servicios:** las decisiones de `server.py` y los servicios nuevos pasan por las mismas situaciones con el mismo broker
  falso. Los fallos corregidos se reproducen en el original. Telegram, el historial, las velas sueltas, el backtest y los
  avisos tienen su propia referencia (`page_references/`).
- **Unitarias:** dominio y servicios con el broker simulado y una fuente de mercado falsa (`tests/fakes`).
- **Contrato:** las rutas y `/ws` del original y los nuevos, en las mismas situaciones (`contract_references/`). Otra
  prueba comprueba que existe cada campo que lee la página.
- **Seguridad:** se recorren todas las rutas con peticiones ajenas. Una ruta nueva queda incluida sola.
- **Integración:** órdenes por HTTP, `/ws`, arranque y cierre, con el broker falso.
- **Frontend:** Vitest y Testing Library. `parity.test.ts` ejecuta funciones del `app.js` original y compara el resultado.
- Cada fase termina con pytest, ruff y mypy en verde; en el frontend, también `tsc` y lint.

Lo que no cubren las pruebas automáticas: el comportamiento real del broker. Se comprueba en una cuenta demo en la fase 9.
