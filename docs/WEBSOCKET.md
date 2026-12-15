# Datos en vivo: `WS /ws`

OpenAPI no describe los WebSocket. Los modelos están en `backend/app/api/schemas/stream.py`; este documento dice cuándo
llega cada mensaje.

## Conexión

`ws://127.0.0.1:8010/ws?symbol=XAUUSD&timeframe=M15`

| Parámetro | Valores | Si falta o no existe |
|---|---|---|
| `symbol` | `XAUUSD`, `EURUSD`, `BTCUSD` (los de la configuración) | el principal |
| `timeframe` | `M1`, `M15`, `M30`, `H1`, `H4` | `M15` |

- Solo se acepta con el `Host` y el `Origin` de la propia página. Si no, el servidor responde 403 y no la abre.
- La página no envía nada. Para ver otro símbolo u otra temporalidad, abre otra conexión.
- Si se corta, la página vuelve a conectar y empieza de cero con `history`.
- Cada mensaje es un JSON con `type`.

## `history`

Lo primero que llega, y otra vez cada vez que se recupera la conexión con MetaTrader o faltan velas en medio. Sustituye
a todo lo anterior.

| Campo | Qué es |
|---|---|
| `version` | versión de la página que entiende los mensajes: si no es la suya, debe recargarse |
| `mode` | `simulado` u `operar`. Nuevo: el original no lo tenía |
| `symbol`, `symbol_key` | el símbolo en el broker (`XAUUSD+`) y en la configuración (`XAUUSD`) |
| `main_symbol`, `symbols` | el principal y todos, cada uno con `key` y `name` |
| `digits`, `lot`, `timeframe` | decimales, lotaje (como `GET /api/lot`) y temporalidad |
| `bars` | hasta 500 velas; la última se está formando. Puede venir vacía |
| `utc_offset` | horas que el servidor del broker va por delante de UTC |

## `update`

Cada 0,25 segundos como mucho, y solo si algo cambió. Trae **solo los campos que han cambiado, cada uno entero**: un campo
que no viene sigue igual, y ninguno llega como `null`. Tras `history` llegan todos los que ya tengan datos.

| Campo | Qué es |
|---|---|
| `bars` | las últimas velas. La de una hora que ya se tiene sustituye a la anterior; las demás se añaden |
| `broker_connected` | el terminal está conectado al broker |
| `account` | saldo, capital, moneda y si es demo. Cada 2 segundos |
| `daily` | resultado por día, como `POST /api/daily/refresh` |
| `signals` | todas las señales visibles del símbolo. `in_doubt`: se envió su orden y no se sabe si entró. No se puede aceptar ni rechazar; `note` lo explica. Nuevo |
| `positions` | posiciones del símbolo que no abrió el programa |
| `telegram` | agente de Telegram, sus operaciones y el perfil de los canales |
| `patterns_agent`, `auto_agent`, `zones_agent` | casillas y parámetros de los agentes |
| `close_at_all` | TP elegido para todas, por símbolo. Sin elegir, el símbolo no está |
| `backtest` | resultado de cada estrategia y de cada canal |
| `zones` | zonas de la temporalidad que se mira |
| `watch`, `levels` | qué esperan los patrones y la tendencia; soportes, resistencias y Fibonacci |
| `alerts` | avisos nuevos de lo que no se está mirando. `kind`: `signal` o `telegram`; `ttl`: segundos que se muestra |

Si la página tarda en recoger los mensajes, los cambios se juntan: recibe lo último, no todos los pasos.

## `status`

`message`: se perdió la conexión con MetaTrader. Llega una vez; al recuperarla llega `history`.

## Obtener los tipos

Desde `backend/`, sin arrancar el programa. El primero da el OpenAPI de las rutas (también está en `/openapi.json`), y el
segundo, el JSON Schema de los mensajes:

```powershell
.\.venv\Scripts\python.exe -c "import json; from app.core.config import Settings; from app.main import create_app; print(json.dumps(create_app(Settings()).openapi()))"
.\.venv\Scripts\python.exe -c "import json; from pydantic import TypeAdapter; from app.api.schemas.stream import *; print(json.dumps(TypeAdapter(HistoryMessage | UpdateMessage | StatusMessage).json_schema(mode='serialization')))"
```

En `update`, el esquema marca los campos como opcionales y admite `null` porque así los declara Pydantic; nunca se envía.
