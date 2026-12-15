# Tradebot-with-metatrader

Versión reestructurada del bot de trading con MetaTrader 5 (XAUUSD, EURUSD y BTCUSD).

Versión 1.0.0, en prueba. Mientras no se complete la prueba en una cuenta demo, úsalo en modo simulado: el bot original
sigue siendo el que opera.

- Arquitectura: `docs/ARCHITECTURE.md`
- Plan por fases: `docs/PLAN.md`
- Prueba en una cuenta demo: `docs/PRUEBA-DEMO.md`
- Mensajes en vivo: `docs/WEBSOCKET.md`
- Decisiones: `docs/adr/`

## Ponerlo en marcha, paso a paso

Para Windows. Los comandos se escriben en PowerShell (menú Inicio, escribe «PowerShell»). Cada bloque se copia, se pega y
se ejecuta con Intro.

### 1. Instalar (una sola vez)

1. Instala MetaTrader 5, ábrelo e inicia sesión en tu cuenta.
2. Instala Python 3.12 o posterior desde https://www.python.org/downloads/ y marca «Add python.exe to PATH». Para
   comprobarlo, `python --version` debe mostrar el número.
3. Instala Node.js, en su versión LTS, desde https://nodejs.org. Solo hace falta para compilar la interfaz.
4. Entra en la carpeta del proyecto. Cambia la ruta por la tuya y conserva las comillas:

```powershell
cd "C:\ruta\a\Tradebot-with-metatrader\backend"
```

5. Instala el programa. Tarda unos minutos:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install --no-binary mypy -e . --group dev
```

6. Compila la interfaz. Hay que repetirlo cada vez que se actualice el programa (con `.cmd`, porque PowerShell puede
   bloquear `npm`):

```powershell
cd ..\frontend
npm.cmd ci
npm.cmd run build
cd ..\backend
```

### 2. Configurar

```powershell
Copy-Item .env.example .env
notepad .env
```

No hace falta cambiar nada para empezar: viene en **modo simulado**, que no envía ninguna orden. Cada ajuste está
explicado en el propio archivo. Comprueba que dice `TRADING_MODE=simulado`.

### 3. Traer los datos del bot original (opcional)

Solo lee del original, que puede seguir abierto. Cambia la ruta de la primera línea:

```powershell
$original = "C:\ruta\al\bot\original"
.\.venv\Scripts\python.exe ..\scripts\import_data.py --from $original --dry-run
.\.venv\Scripts\python.exe ..\scripts\import_data.py --from $original
```

La segunda línea solo muestra lo que se importaría; la tercera lo importa. Las señales y los históricos importados son
para cuando se opere: el modo simulado empieza con los suyos, vacíos. Más detalles en
[Importar los datos](#importar-los-datos-del-bot-original).

### 4. Arrancar

Con MetaTrader abierto, desde la carpeta `backend`:

```powershell
.\.venv\Scripts\python.exe -m app.main
```

Espera a que aparezca `Página lista: abre http://127.0.0.1:8010`. Deja esa ventana abierta: si la cierras, se cierra el
programa. Para cerrarlo bien, pulsa Ctrl+C en ella.

### 5. Abrir la página

Escribe http://127.0.0.1:8010 en el navegador. Arriba, junto al símbolo, debe poner **Modo simulado** en amarillo. Si
pone **Modo operar**, las órdenes van a MetaTrader.

### Si algo falla

| Mensaje | Qué hacer |
|---|---|
| `No se pudo conectar con MetaTrader 5` | Abre MetaTrader, inicia sesión y vuelve a arrancar |
| `No se puede usar http://127.0.0.1:8010` | El programa ya está abierto en otra ventana. Si lo usa otro, cambia `PORT` en `.env` |
| `Petición rechazada` en el navegador | Escribe la dirección a mano, tal como aparece en la ventana del programa |
| `La interfaz no está compilada` | Repite el paso 6 de [Instalar](#1-instalar-una-sola-vez) |
| `python` no se reconoce | Vuelve a instalar Python marcando «Add python.exe to PATH» y abre otra ventana |

### Ver la página sin MetaTrader

Una demostración con precios y operaciones inventados. No se conecta a nada, no puede enviar órdenes y no guarda nada:

```powershell
.\.venv\Scripts\python.exe -m tests.demo
```

Se abre en http://127.0.0.1:8011. Se cierra con Ctrl+C.

## Abrirla desde otro equipo

Por defecto solo se puede abrir en este equipo. Para otro de la misma red, en `.env`: `HOST=0.0.0.0` y
`ALLOWED_HOSTS=` con la dirección que se escribirá en el navegador, sin puerto. **La página no tiene contraseña:**
cualquiera de esa red podría operar.

## Control inteligente de aplicaciones de Windows

Bloquea los binarios de mypy por no estar firmados. Por eso se usa mypy 1.18, la última versión que funciona entera en
Python puro, y se instala con `--no-binary mypy`. No hay que desactivar la protección.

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

## Historial en CSV

El bot añade cada operación cerrada a `data/registros/historial.csv` (en modo simulado, `data/simulado/registros/`). Al
arrancar apunta también las que ya estaban en MetaTrader.

- **Columnas:** las de la sección «Historial», con la probabilidad, quién la abrió y quién la cerró, y el número de
  posición. Las horas son las del servidor del broker.
- **Las filas guardadas no cambian**, aunque el bot olvide después con qué señal se abrieron.
- **Se puede abrir en Excel.** Mientras esté abierto no se añade nada; al cerrarlo se ponen al día las que falten. No lo
  guardes desde Excel: si cambia su formato, el bot lo aparta y empieza otro.
- **Si cambias de cuenta**, mueve antes el archivo o usa otra `DATA_DIR`: si no, se mezclan las operaciones de las dos.

## Importar los datos del bot original

Copia señales, operaciones de Telegram, lotajes, agentes, probabilidades y mensajes exportados a la carpeta de datos
(`DATA_DIR`, por defecto `data/`). Desde la raíz del repositorio:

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
- **No se copian** `.env` ni `telegram.session`: se configuran aparte. Tampoco los históricos en CSV ni los Excel,
  que son otros. El historial de este bot se llena solo con el de MetaTrader.
- **Si algo está dañado o no cuadra**, no se importa nada y el código de salida no es 0.

## Cambiar del bot original a este

Después de la prueba en una cuenta demo:

1. Cierra las operaciones abiertas, o espera a que se cierren, y cierra el bot original.
2. [Importa sus datos](#importar-los-datos-del-bot-original).
3. En `backend/.env`, pon `TRADING_MODE=operar`. Para una cuenta que no sea demo, además, `ALLOW_REAL_ACCOUNT=true`: desde
   ese momento, las órdenes mueven dinero de verdad.
4. Arranca y comprueba que pone **Modo operar** y que la cuenta es la tuya.
5. Los agentes que abren operaciones empiezan apagados. Enciende solo los que quieras.

**Para volver atrás:** cierra este bot, pon `TRADING_MODE=simulado` y abre el original. Sigue como lo dejaste, sin lo que se
haya operado con este.

## Comprobar

Desde `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check . ../scripts
.\.venv\Scripts\python.exe -m ruff format --check . ../scripts
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -m vulture
```

Las de la interfaz, desde `frontend/`:

```powershell
npm.cmd run typecheck
npm.cmd run lint
npm.cmd test
```

## Cambiar la interfaz

Con el programa o la demostración en marcha, desde `frontend/`. Se abre en http://127.0.0.1:5173 y se actualiza al
guardar:

```powershell
$env:BACKEND_URL = "http://127.0.0.1:8011"   # la demostración; sin esta línea, el programa
npm.cmd run dev
```

Si cambian las rutas o los mensajes del backend, `npm.cmd run contract` vuelve a generar los tipos.

Vite se queda en la versión 7, con Rollup en WebAssembly (`overrides` de `package.json`): el Control inteligente de
aplicaciones de Windows bloquea el compilador de Vite 8. No hay que desactivar la protección.

## Resultados de referencia

`backend/tests/characterization/references/` guarda lo que calcula el proyecto original (commit `877c5ed`) con velas
sintéticas. El código nuevo debe dar lo mismo. Las pruebas no necesitan el original; solo hace falta para regenerarlas:

```powershell
.\.venv\Scripts\python.exe -m tests.characterization.generate_reference "C:\ruta\al\proyecto\original"
git diff --stat tests/characterization/references   # sin cambios si nada se ha movido
```

El generador extrae el commit a una carpeta temporal. No modifica el original, no lee su `.env` y no conecta con
MetaTrader.

Los archivos JSON que guarda el original tienen su propio generador, que deja en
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

Lo que responde a cada petición de la página y lo que envía por `/ws` está en `contract_references/`:

```powershell
.\.venv\Scripts\python.exe -m tests.characterization.generate_contract_reference "C:\ruta\al\proyecto\original"
```

Los textos y los cálculos de la interfaz original están en `frontend/tests/references/`. Se generan desde `frontend/`:

```powershell
npm.cmd run references -- "C:\ruta\al\proyecto\original"
```

- **Paridad:** `test_parity.py` pasa el dominio nuevo por los mismos casos. `new_modules.py` solo adapta nombres y tipos.
- **Qué se prueba:** `cases.py` define las llamadas, `candles.py` las velas y `telegram_messages.py` los mensajes,
  todos inventados.
- **Tolerancia:** los decimales se guardan con 12 cifras significativas y se comparan con una diferencia relativa de
  1e-9 (absoluta de 1e-12 cerca de cero). Lo demás debe ser idéntico. El comparador está en `reference.py`.
- **numpy:** el Monte Carlo depende de su generador aleatorio. `manifest.json` guarda la versión usada; si otra versión
  cambia la secuencia, hay que regenerar las referencias.
