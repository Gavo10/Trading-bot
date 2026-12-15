# Tradebot-with-metatrader

Versión reestructurada del bot de trading con MetaTrader 5 (XAUUSD, EURUSD y BTCUSD).

Estado: en la fase 5. Están las reglas de trading (`backend/app/domain/`), los datos y la conexión con MetaTrader
(`backend/app/repositories/`) y los servicios (`backend/app/services/`): señales, órdenes, salidas, agentes, Telegram,
backtest, historial y datos en vivo. Faltan la API y la interfaz: la aplicación todavía no usa nada de eso, ni se conecta
con MetaTrader o Telegram, ni opera.

- Arquitectura: `docs/ARCHITECTURE.md`
- Plan por fases: `docs/PLAN.md`
- Decisiones: `docs/adr/`

## Instalar

Hace falta Python 3.12 o posterior. En PowerShell, desde la raíz del repositorio:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install --no-binary mypy -e . --group dev
Copy-Item .env.example .env   # opcional: solo para cambiar los valores por defecto
```

**Control inteligente de aplicaciones de Windows.** Bloquea los binarios de mypy por no estar firmados. Por eso se usa
mypy 1.18, la última versión que funciona entera en Python puro, y se instala con `--no-binary mypy`. No hay que
desactivar la protección.

## Arrancar

Desde `backend/`:

```powershell
.\.venv\Scripts\python.exe -m app.main
Invoke-RestMethod http://127.0.0.1:8010/api/health   # en otra ventana: status "ok", mode "simulado"
```

Las variables disponibles están en `backend/.env.example`. Lo que
diga `.env` tiene prioridad sobre las variables de entorno, como en el proyecto original.

## MetaTrader

Los ajustes `MT5_*` de `backend/.env` son opcionales: sin ellos se usa el terminal abierto y su cuenta.

- **`TRADING_MODE=simulado`** (por defecto): precios reales y órdenes simuladas. Todo lo que escribe va a
  `data/simulado/`, aparte de los datos con los que se opera. No inicia sesión aunque haya `MT5_LOGIN`.
- **`TRADING_MODE=operar`**: envía las órdenes. Si la cuenta no es demo, además hace falta `ALLOW_REAL_ACCOUNT=true`. Con
  `MT5_LOGIN` cambia la cuenta del terminal, también para otros programas que lo usen.

## Telegram

Es opcional. Para que el bot escuche los canales de señales:

1. Crea una aplicación en https://my.telegram.org (API development tools).
2. Copia sus datos en `TELEGRAM_API_ID` y `TELEGRAM_API_HASH` de `backend/.env`. Revisa también `TELEGRAM_CHANNELS`.
3. Inicia sesión una vez, desde la raíz del repositorio:

```powershell
.\backend\.venv\Scripts\python.exe scripts\telegram_login.py
```

Pide el teléfono, el código y, si la hay, la contraseña de la verificación en dos pasos. La sesión queda en
`data/tradebot_telegram.session`, fuera de git. Da acceso a tu cuenta: no la compartas. No uses la del bot original.

## Importar los datos del bot original

Copia señales, operaciones de Telegram, lotajes, agentes, probabilidades, históricos en CSV y mensajes exportados a la
carpeta de datos (`DATA_DIR`, por defecto `data/`). Los dos Excel diarios se regeneran. Desde la raíz del repositorio:

```powershell
$original = "C:\ruta\al\proyecto\original"
.\backend\.venv\Scripts\python.exe scripts\import_data.py --from $original --dry-run   # solo muestra qué se importaría
.\backend\.venv\Scripts\python.exe scripts\import_data.py --from $original
$LASTEXITCODE   # 0 si todo se ha importado y comprobado
```

- **El original no se modifica** y puede estar en marcha. Para el cambio definitivo, ciérralo antes: lo que haga después
  de importar no llega al bot nuevo.
- **Destino con datos:** no se toca salvo con `--replace`, que los mueve antes a `data/respaldo-<fecha>/`. Cierra antes
  el bot nuevo. Con `--to <carpeta>` se elige otro destino.
- **Agentes:** los que abren operaciones se importan apagados. El programa dice cuáles estaban encendidos.
- **Operaciones abiertas:** si las hay, avisa. Los dos bots no deben gestionarlas a la vez.
- **Símbolos:** `SYMBOL` y `EXTRA_SYMBOLS` de `backend/.env` deben ser los del original.
- **No se copian** `.env` ni `telegram.session`: se configuran aparte.
- **Si algo está dañado o no cuadra**, no se importa nada y el código de salida no es 0.

## Comprobar

Desde `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check . ../scripts
.\.venv\Scripts\python.exe -m ruff format --check . ../scripts
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -m vulture
```

## Resultados de referencia

`backend/tests/characterization/references/` guarda lo que calcula el proyecto original (commit `877c5ed`) con velas
sintéticas. El código nuevo debe dar lo mismo. Las pruebas no necesitan el original; solo hace falta para regenerarlas:

```powershell
.\.venv\Scripts\python.exe -m tests.characterization.generate_reference "C:\ruta\al\proyecto\original"
git diff --stat tests/characterization/references   # sin cambios si nada se ha movido
```

El generador extrae el commit a una carpeta temporal. No modifica el original, no lee su `.env` y no conecta con
MetaTrader.

Los archivos que guarda el original (JSON, CSV y Excel) tienen su propio generador, que deja en
`storage_references/` lo que escribe con datos inventados:

```powershell
.\.venv\Scripts\python.exe -m tests.characterization.generate_storage_reference "C:\ruta\al\proyecto\original"
```

Lo que el original envía a MetaTrader y lo que devuelve, con una librería MetaTrader5 falsa, está en `broker_references/`:

```powershell
.\.venv\Scripts\python.exe -m tests.characterization.generate_broker_reference "C:\ruta\al\proyecto\original"
```

Lo que decide `server.py` con las señales, las órdenes y los agentes, con un broker falso, está en `services_references/`:

```powershell
.\.venv\Scripts\python.exe -m tests.characterization.generate_services_reference "C:\ruta\al\proyecto\original"
```

Lo que hace con Telegram, el historial, las velas sueltas, el backtest y los avisos está en `page_references/`:

```powershell
.\.venv\Scripts\python.exe -m tests.characterization.generate_page_reference "C:\ruta\al\proyecto\original"
```

- **Paridad:** `test_parity.py` pasa el dominio nuevo por los mismos casos. `new_modules.py` solo adapta nombres y tipos.
- **Qué se prueba:** `cases.py` define las llamadas, `candles.py` las velas y `telegram_messages.py` los mensajes,
  todos inventados.
- **Tolerancia:** los decimales se guardan con 12 cifras significativas y se comparan con una diferencia relativa de
  1e-9 (absoluta de 1e-12 cerca de cero). Lo demás debe ser idéntico. El comparador está en `reference.py`.
- **numpy:** el Monte Carlo depende de su generador aleatorio. `manifest.json` guarda la versión usada; si otra versión
  cambia la secuencia, hay que regenerar las referencias.
