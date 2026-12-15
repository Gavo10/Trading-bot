# Tradebot-with-metatrader

Versión reestructurada del bot de trading con MetaTrader 5 (XAUUSD, EURUSD y BTCUSD).

Estado: terminada la fase 2 (reglas de trading en `backend/app/domain/`, con el mismo resultado que el original). Todavía
no opera ni se conecta con MetaTrader.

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

## Comprobar

Desde `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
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

- **Paridad:** `test_parity.py` pasa el dominio nuevo por los mismos casos. `new_modules.py` solo adapta nombres y tipos.
- **Qué se prueba:** `cases.py` define las llamadas, `candles.py` las velas y `telegram_messages.py` los mensajes,
  todos inventados.
- **Tolerancia:** los decimales se guardan con 12 cifras significativas y se comparan con una diferencia relativa de
  1e-9 (absoluta de 1e-12 cerca de cero). Lo demás debe ser idéntico. El comparador está en `reference.py`.
- **numpy:** el Monte Carlo depende de su generador aleatorio. `manifest.json` guarda la versión usada; si otra versión
  cambia la secuencia, hay que regenerar las referencias.
