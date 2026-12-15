// XAUUSD, EURUSD y BTCUSD en vivo: velas, capital y resultados diarios llegan desde server.py por
// WebSocket (uno por símbolo y temporalidad); el lotaje de cada símbolo se lee y guarda con /api/lot.
const LWC = LightweightCharts;
const DASHBOARD_VERSION = 60; // debe coincidir con DASHBOARD_VERSION de server.py
const TIMEFRAMES = ["M1", "M15", "M30", "H1", "H4"];
// v60, day trading: M1 para seguir el scalping de Telegram; M15, M30 y H1, las de los agentes del bot; H4, las zonas de
// OB/FVG. M5 (de la v48 a la v59 eran M1, M5 y M15): solo señales guardadas de antes.
const PATTERN_TFS = ["M15", "M30", "H1"];  // las de Pullback, RSI y Ruptura (signals.TIMEFRAMES) hasta que lleguen del servidor
const ZONE_ENTRY_TFS = ["M15", "M30"];  // donde confirman las zonas de OB/FVG (zones.CONFIRM_BARS) hasta que lleguen
function patternTfs() { return state.patternsAgent?.timeframes ?? PATTERN_TFS; }
const TIMEFRAME_SECONDS = { M1: 60, M5: 300, M15: 900, M30: 1800, H1: 3600, H4: 14400, D1: 86400 };
const TIMEFRAME_KEY = "dashboard.timeframe";
const SYMBOL_KEY = "dashboard.symbol";
const IDLE_AFTER_MS = 60_000; // sin movimiento durante 1 min => probablemente mercado cerrado
const VISIBLE_BARS = 150;

const $ = (id) => document.getElementById(id);
const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
// ["M15", "M30", "H1"] -> "M15, M30 y H1"
const andList = (items) => items.length <= 1 ? items.join("") : `${items.slice(0, -1).join(", ")} y ${items.at(-1)}`;

const savedTimeframe = localStorage.getItem(TIMEFRAME_KEY);

const state = {
  timeframe: TIMEFRAMES.includes(savedTimeframe) ? savedTimeframe : "M15",
  symbolKey: localStorage.getItem(SYMBOL_KEY),  // XAUUSD, EURUSD, BTCUSD (null: el principal)
  loadedSymbol: null,  // el de la gráfica que está cargada
  mainSymbol: null,    // el del agente de Telegram (oro)
  utcOffset: null,     // horas que el servidor del broker va por delante de UTC (cuenta atrás de la vela de H4)
  symbols: [],         // [{ key, name }] los que tiene la cuenta
  symbol: "XAUUSD",    // nombre en el broker (XAUUSD+)
  digits: 2,
  socket: null,
  reconnectTimer: null,
  socketOpen: false,
  terminalLost: false,
  brokerConnected: true,
  historyAt: 0,    // cuándo llegó el historial
  lastMoveAt: 0,   // cuándo se movió el precio por última vez
  lastBar: null,
  lot: null,       // último lotaje guardado
  daily: null,     // resultados de los últimos 7 días
  signals: [],     // posibles trades de todas las temporalidades
  positions: [],   // posiciones de XAUUSD abiertas fuera del bot (celular, web...)
  telegram: null,  // agente de Telegram: { agent: {status, message, channels, enabled}, items }
  zonesAgent: null,  // agente OB/FVG: { enabled, ready, days, timeframes, entry_timeframes, count, counts, min_checks }
  watch: null,       // qué esperan los agentes en el símbolo de la gráfica: { symbol, items } (watch.py)
  watchLines: [],    // sus líneas en la gráfica (renderWatch)
  autoAgent: null,   // «Ejecutar solas»: { enabled, min_probability (null: sin mínimo), min_samples, gate }
  backtest: null,    // backtest con Monte Carlo: { ready, require, symbols: { símbolo: [resultado] }, telegram: [...] }
  chartZones: null,  // OB/FVG de la temporalidad de la gráfica: { timeframe, days, zones }
  levels: null,      // soportes, resistencias y Fibonacci del símbolo: { symbol, timeframes: { M1: { sr, fib }, ... } }
  firstBarTime: null,
  older: { loading: false, end: false, maxBars: null, retryAt: 0 },  // velas anteriores (ver loadOlder)
  selected: null,  // id del trade elegido en la lista: la gráfica muestra solo ese (null = todos)
};

const amount = new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const signedAmount = new Intl.NumberFormat(undefined, {
  minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: "exceptZero",
});

// ---------- Gráfica ----------

const chart = LWC.createChart($("chart"), {
  autoSize: true,
  crosshair: { mode: LWC.CrosshairMode.Normal },
  timeScale: { timeVisible: true, secondsVisible: false, rightOffset: 5 },
  layout: { fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif' },
});

const candles = chart.addSeries(LWC.CandlestickSeries, { borderVisible: false });

function applyTheme() {
  chart.applyOptions({
    layout: {
      background: { type: LWC.ColorType.Solid, color: cssVar("--surface-1") },
      textColor: cssVar("--text-secondary"),
    },
    grid: {
      vertLines: { color: cssVar("--grid") },
      horzLines: { color: cssVar("--grid") },
    },
    rightPriceScale: { borderColor: cssVar("--axis") },
    timeScale: { borderColor: cssVar("--axis") },
  });
  candles.applyOptions({
    upColor: cssVar("--up"),
    downColor: cssVar("--down"),
    wickUpColor: cssVar("--up"),
    wickDownColor: cssVar("--down"),
  });
  // Las posiciones dibujadas toman los colores del tema al crearse: se redibujan.
  clearDrawings();
  renderSignals();
  zonesLayer.setColors();
  renderWatch();
  fibLayer.setColors();
  renderLevels();
}

function setDigits(digits) {
  state.digits = digits;
  candles.applyOptions({
    priceFormat: { type: "price", precision: digits, minMove: 1 / 10 ** digits },
  });
}

const fmtPrice = (value) => value.toFixed(state.digits);

// Con el cursor sobre un Order Block o FVG, también su tipo y sus precios.
function renderLegend(bar, zonesHere = []) {
  const legend = $("legend");
  legend.replaceChildren();
  const title = document.createElement("strong");
  title.textContent = `${state.symbol} · ${state.timeframe}`;
  legend.append(title);
  for (const zone of zonesHere.slice(0, 2)) {
    const span = el("span", "legend-zone");
    span.dataset.kind = zone.kind;
    span.append(`${ZONE_LABELS[zone.kind]} ${zone.tf} ${zone.side === "long" ? "alcista" : "bajista"} `,
      el("b", null, `${fmtPrice(zone.bottom)} – ${fmtPrice(zone.top)}`));
    legend.append(span);
  }
  if (!bar) return;
  const change = bar.close - bar.open;
  const items = [
    ["O", fmtPrice(bar.open)],
    ["H", fmtPrice(bar.high)],
    ["L", fmtPrice(bar.low)],
    ["C", fmtPrice(bar.close)],
    ["Δ", `${change >= 0 ? "+" : ""}${change.toFixed(state.digits)}`],
  ];
  for (const [label, value] of items) {
    const span = document.createElement("span");
    const b = document.createElement("b");
    b.textContent = value;
    span.append(`${label} `, b);
    legend.append(span);
  }
}

// Lo que hay bajo el cursor se mantiene en la leyenda aunque lleguen ticks; fuera de la
// gráfica (o sobre la vela en formación) muestra la última vela en vivo.
let hover = null;  // { bar, zones } o null

function refreshLegend() {
  const bar = hover?.bar && hover.bar.time !== state.lastBar?.time ? hover.bar : state.lastBar;
  renderLegend(bar, hover?.zones ?? []);
}

chart.subscribeCrosshairMove((param) => {
  const price = param.time && param.point ? candles.coordinateToPrice(param.point.y) : null;
  hover = param.time && param.point
    ? { bar: param.seriesData.get(candles) ?? null, zones: price === null ? [] : zonesAt(param.time, price) }
    : null;
  refreshLegend();
});

// ---------- Velas anteriores: se piden por bloques al alejar o desplazar la gráfica ----------

const OLDER_CHUNK = 3000;
const startDate = new Intl.DateTimeFormat("es", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

function resetOlder() {
  state.older = { loading: false, end: false, maxBars: null, retryAt: 0 };
  renderChartNote();
}

// Pide más cuando por la izquierda queda menos de una pantalla (y nunca menos de 750 velas).
function maybeLoadOlder() {
  const older = state.older;
  const range = chart.timeScale().getVisibleLogicalRange();
  renderChartNote(range);
  if (!range || older.loading || older.end || state.firstBarTime === null || Date.now() < older.retryAt) return;
  if (range.from > Math.max(750, range.to - range.from)) return;
  loadOlder();
}

async function loadOlder() {
  const older = state.older;
  older.loading = true;
  renderChartNote();
  try {
    const params = new URLSearchParams({ timeframe: state.timeframe, before: state.firstBarTime, count: OLDER_CHUNK });
    if (state.symbolKey) params.set("symbol", state.symbolKey);
    const response = await fetch(`/api/bars?${params}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    if (older !== state.older) return;  // cambió la temporalidad o se reconectó mientras tanto
    const bars = data.bars.filter((bar) => bar.time < state.firstBarTime);
    if (bars.length) {
      candles.setData(bars.concat(candles.data()));
      barTimes = bars.map((bar) => bar.time).concat(barTimes);
      state.firstBarTime = bars[0].time;
    }
    if (data.end || !bars.length) {
      older.end = true;
      older.maxBars = data.max_bars ?? null;
    }
  } catch {
    older.retryAt = Date.now() + 5000;  // p. ej. el servidor se está reiniciando
    setTimeout(maybeLoadOlder, 5000);
  } finally {
    older.loading = false;
  }
  if (older === state.older) maybeLoadOlder();
}

// Solo se ve cuando el borde izquierdo de los datos está en pantalla.
function renderChartNote(range = chart.timeScale().getVisibleLogicalRange()) {
  const note = $("chart-note");
  const older = state.older;
  let text = "";
  if (range && range.from < 1 && state.firstBarTime !== null) {
    if (older.loading) {
      text = "Cargando velas anteriores…";
    } else if (older.end) {
      const count = barTimes.length;
      text = older.maxBars && count >= older.maxBars * 0.95
        ? `Límite de MetaTrader: ${count.toLocaleString("es")} velas por temporalidad. Para ver más, sube el máximo` +
          " de barras en Herramientas › Opciones › Gráficos y reinicia MetaTrader."
        : `Inicio del historial de ${state.timeframe} en Vantage: ${startDate.format(new Date(state.firstBarTime * 1000))}`;
    }
  }
  note.textContent = text;
  note.hidden = !text;
}

chart.timeScale().subscribeVisibleLogicalRangeChange(maybeLoadOlder);

// ---------- Centrar y volver a cargar la gráfica ----------

// Las últimas velas con el zoom inicial y el precio ajustado solo (aunque hayas movido el eje).
function centerChart() {
  chart.priceScale("right").applyOptions({ autoScale: true });
  const n = barTimes.length;
  if (n) chart.timeScale().setVisibleLogicalRange({ from: n - VISIBLE_BARS, to: n + 5 });
}

// Pide de nuevo la gráfica al servidor (velas, zonas y trades); el botón gira hasta que llega.
let reloadTimer = null;
function setReloading(on) {
  const button = $("chart-reload");
  button.disabled = on;
  button.classList.toggle("spinning", on);
  clearTimeout(reloadTimer);
  if (on) reloadTimer = setTimeout(() => setReloading(false), 10_000);  // sin respuesta: se puede reintentar
}

// Los botones van pegados a los ejes, que cambian de ancho (p. ej. EURUSD lleva 5 decimales).
// Arriba, la tendencia y el conteo van igual de pegados al eje de precios, y la leyenda (arriba a la izquierda) no llega
// hasta ellos.
function placeChartTools() {
  const tools = $("chart-tools");
  const right = 12 + chart.priceScale("right").width() + 8;
  tools.style.right = `${right}px`;
  tools.style.bottom = `${12 + chart.timeScale().height() + 8}px`;
  const status = $("chart-status");
  status.style.right = `${right}px`;
  const card = status.parentElement;
  tools.style.maxWidth = `${card.clientWidth - right - 12}px`;  // en el celular no caben en una fila: pasan a dos
  const overlay = card.querySelector(".chart-overlay");
  const free = card.clientWidth - 20 - (right + status.offsetWidth + 12);
  const below = free < 200;  // celular: la leyenda y el resumen van debajo de la tendencia
  overlay.style.top = below ? `${16 + status.offsetHeight + 6}px` : "";
  overlay.style.maxWidth = `${below ? card.clientWidth - 20 - right : free}px`;
}

$("chart-center").addEventListener("click", centerChart);
$("chart-reload").addEventListener("click", () => {
  setReloading(true);
  connect();
});
chart.timeScale().subscribeSizeChange(() => requestAnimationFrame(placeChartTools));
chart.timeScale().subscribeVisibleLogicalRangeChange(() => requestAnimationFrame(placeChartTools));

// ---------- Capital ----------

function renderAccount(account) {
  state.accountDemo = account.demo;
  $("equity").textContent = `${amount.format(account.equity)} ${account.currency}`;
  $("balance").textContent = `Balance ${amount.format(account.balance)} ${account.currency}`;
}

// ---------- Lotaje ----------

const lotHint = () => `Se usará en las operaciones de ${state.symbolKey ?? "este símbolo"}`;
let lotHintTimer = null;

// kind: "info" (se queda), "saved" (vuelve al texto normal a los 3 s) o "error".
function setLotHint(text, kind = "info") {
  clearTimeout(lotHintTimer);
  const hint = $("lot-hint");
  hint.textContent = text;
  hint.classList.toggle("warn", kind === "error");
  if (kind === "saved") lotHintTimer = setTimeout(() => setLotHint(lotHint()), 3000);
}

// Muestra el lotaje con los decimales del paso del broker (0.01 -> "0.30").
function formatLot(config) {
  const decimals = (String(config.step).split(".")[1] || "").length;
  return config.lot.toFixed(decimals);
}

// Lotaje de un símbolo; se ignora si ya estás viendo otro.
function applyLot(config) {
  if (config.symbol && state.symbolKey && config.symbol !== state.symbolKey) return;
  $("lot-label").textContent = config.symbol ? `Lotaje · ${config.symbol}` : "Lotaje";
  const input = $("lot");
  input.min = config.min;
  input.max = config.max;
  input.step = config.step;
  state.lot = formatLot(config);
  input.value = state.lot;
  $("lot-save").disabled = true;
}

// Hay cambios si lo escrito es distinto del último lotaje guardado.
function lotIsDirty() {
  const input = $("lot");
  return input.value === "" || Number(input.value) !== Number(state.lot);
}

function onLotInput() {
  const dirty = lotIsDirty();
  $("lot-save").disabled = !dirty;
  setLotHint(dirty ? "Cambios sin guardar" : lotHint());
}

async function loadLot() {
  try {
    const res = await fetch(`/api/lot${symbolQuery()}`);
    if (!res.ok) throw new Error(res.statusText);
    applyLot(await res.json());
  } catch {
    setLotHint("No se pudo leer el lotaje guardado", "error");
  }
}

async function saveLot(event) {
  event.preventDefault();
  const input = $("lot");
  const button = $("lot-save");
  const value = Number(input.value);
  if (input.value === "" || !Number.isFinite(value)) {
    setLotHint("Escribe un número, p. ej. 0.10", "error");
    return;
  }
  button.disabled = true;
  try {
    const res = await fetch(`/api/lot${symbolQuery()}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lot: value }),
    });
    const body = await res.json();
    if (!res.ok) {
      setLotHint(typeof body.detail === "string" ? body.detail : "Valor no válido", "error");
      button.disabled = false;
      return;
    }
    if (body.symbol && body.symbol !== state.symbolKey) return;  // cambiaste de símbolo mientras tanto
    applyLot(body);
    setLotHint(`Guardado: ${state.lot} lotes`, "saved");
  } catch {
    setLotHint("No se pudo guardar: el servidor no responde", "error");
    button.disabled = false;
  }
}

$("lot").addEventListener("input", onLotInput);
$("lot-form").addEventListener("submit", saveLot);

// ---------- Resultados diarios ----------

const SVG_NS = "http://www.w3.org/2000/svg";
const dayShort = new Intl.DateTimeFormat("es", { weekday: "short", day: "numeric", timeZone: "UTC" });
const dayLong = new Intl.DateTimeFormat("es", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
const toDate = (iso) => new Date(`${iso}T00:00:00Z`);

function svgEl(tag, attrs, text) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
  if (text != null) el.textContent = text;
  return el;
}

// Barra con la punta redondeada (r) y la base recta sobre la línea del cero.
function barPath(x, width, y0, y1, r) {
  r = Math.min(r, width / 2, Math.abs(y1 - y0));
  const dir = y1 < y0 ? 1 : -1; // 1 = hacia arriba
  return `M${x},${y0} V${y1 + dir * r} Q${x},${y1} ${x + r},${y1} `
    + `H${x + width - r} Q${x + width},${y1} ${x + width},${y1 + dir * r} V${y0} Z`;
}

function drawDailyChart(days, currency) {
  const box = $("daily-chart");
  const width = box.clientWidth;
  const height = box.clientHeight;
  if (!width || !height) return;

  const top = 16;
  const bottom = 34; // espacio para la etiqueta de valor negativo y el día
  const values = days.map((d) => d.profit);
  let max = Math.max(0, ...values);
  let min = Math.min(0, ...values);
  if (max === min) { max = 1; min = -1; }
  const y = (v) => top + ((max - v) / (max - min)) * (height - top - bottom);
  const y0 = y(0);
  const band = width / days.length;
  const barWidth = Math.min(40, band * 0.5);

  const root = svgEl("svg", { width, height, viewBox: `0 0 ${width} ${height}` });
  root.append(svgEl("line", { x1: 0, x2: width, y1: y0, y2: y0, class: "baseline" }));

  days.forEach((d, i) => {
    const cx = band * i + band / 2;
    const isToday = i === days.length - 1;
    const group = svgEl("g", { class: "day" });
    const trades = d.trades === 1 ? "1 operación cerrada" : `${d.trades} operaciones cerradas`;
    const detail = d.trades || d.profit ? `${signedAmount.format(d.profit)} ${currency} · ${trades}` : "sin operaciones";
    group.append(svgEl("title", {}, `${dayLong.format(toDate(d.date))}: ${detail}`));
    group.append(svgEl("rect", { x: band * i, y: 0, width: band, height, class: "hit" }));

    if (d.profit !== 0) {
      let y1 = y(d.profit);
      if (Math.abs(y1 - y0) < 2) y1 = y0 + (d.profit > 0 ? -2 : 2); // que se vea aunque sea pequeño
      group.append(svgEl("path", {
        d: barPath(cx - barWidth / 2, barWidth, y0, y1, 4),
        class: `bar ${d.profit > 0 ? "gain" : "loss"}`,
      }));
    }
    if (d.trades || d.profit) {
      const labelY = d.profit >= 0 ? y(d.profit) - 5 : y(d.profit) + 13;
      group.append(svgEl("text", { x: cx, y: labelY, class: "value" }, signedAmount.format(d.profit)));
    }
    group.append(svgEl("text", { x: cx, y: height - 4, class: `day-label${isToday ? " today" : ""}` },
      isToday ? "Hoy" : dayShort.format(toDate(d.date))));
    root.append(group);
  });
  box.replaceChildren(root);
}

// "all" = historial real de la cuenta en MetaTrader; "operated" = señales aceptadas,
// valoradas como si se hubieran ejecutado; "mobile" / "telegram" = del historial real, solo
// las posiciones que se abrieron desde el celular o por el agente (no importa quién las cerró).
const DAILY_VIEW_KEY = "dashboard.dailyView";
const DAILY_SOURCE = {
  all: "Historial real de tu cuenta en MetaTrader 5",
  operated: "Señales aceptadas, como si se hubieran ejecutado",
  mobile: "Operaciones abiertas desde el celular, sin importar dónde se cerraron · resultado real",
  telegram: "Operaciones abiertas por el agente de Telegram, sin importar dónde se cerraron · resultado real",
};
state.dailyView = localStorage.getItem(DAILY_VIEW_KEY) in DAILY_SOURCE ? localStorage.getItem(DAILY_VIEW_KEY) : "all";

function renderDaily(daily = state.daily) {
  // Un servidor sin reiniciar aún no manda Celular ni Telegram: se muestra Todas.
  const view = !daily?.all || daily[state.dailyView]?.days ? state.dailyView : "all";
  for (const button of $("daily-view").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.view === view));
  }
  if (!daily?.all?.days || !daily?.operated?.days) return; // formato de otra versión del servidor
  state.daily = daily;
  const { days, currency } = daily[view];
  const total = days.reduce((sum, d) => sum + d.profit, 0);
  const totalEl = $("week-total");
  totalEl.textContent = `Total ${signedAmount.format(total)} ${currency}`;
  totalEl.classList.toggle("gain", total > 0);
  totalEl.classList.toggle("loss", total < 0);
  // Fuente de los datos; si un Excel no se pudo guardar, el aviso tiene prioridad.
  const source = $("excel-status");
  source.textContent = !daily.excel.ok ? daily.excel.message
    : view === "operated" ? `${DAILY_SOURCE.operated} · ${daily.excel.message}`
      : DAILY_SOURCE[view];
  source.classList.toggle("warn", !daily.excel.ok);
  drawDailyChart(days, currency);
}

$("daily-view").addEventListener("click", (event) => {
  const view = event.target.closest("button")?.dataset.view;
  if (!view || view === state.dailyView) return;
  state.dailyView = view;
  localStorage.setItem(DAILY_VIEW_KEY, view);
  renderDaily();
});

// ↻: pide al servidor que relea el historial de MetaTrader al momento.
$("daily-refresh").addEventListener("click", async () => {
  const button = $("daily-refresh");
  button.disabled = true;
  button.classList.add("spinning");
  try {
    const res = await fetch("/api/daily/refresh", { method: "POST" });
    if (!res.ok) throw new Error(res.status === 404 ? "old-server" : res.statusText);
    renderDaily(await res.json());
  } catch (error) {
    const source = $("excel-status");
    source.textContent = error.message === "old-server"
      ? "No se pudo actualizar: reinicia el programa para activar esta función."
      : "No se pudo actualizar: el servidor no responde.";
    source.classList.add("warn");
  } finally {
    button.disabled = false;
    button.classList.remove("spinning");
  }
});

new ResizeObserver(() => {
  const view = state.daily?.[state.dailyView];
  if (view?.days) drawDailyChart(view.days, view.currency);
}).observe($("daily-chart"));

// ---------- Posibles trades ----------

// Resultado de mercado de cada señal, según la aceptaste o ya no se podía entrar.
const OUTCOME_TEXT = {
  accepted: {
    none: "En curso",
    won: "✓ TP alcanzado",
    lost: "✗ SL alcanzado",
    no_result: "Sin TP ni SL en 40 velas",
    closed: "Cerrada manualmente",
  },
  missed: {
    none: "En seguimiento",
    won: "✓ Habría llegado al TP",
    lost: "✗ Habría tocado el SL",
    no_result: "Sin TP ni SL en 40 velas",
  },
};
// Se redibuja si cambia el resultado o los niveles (p. ej. al ejecutarse o si mueves el SL/TP).
const drawKey = (s) => [s.outcome, s.outcome_time, s.entry, s.sl, s.tp, s.open_time, s.stage, s.close_at].join(":");
const STRATEGY_NAMES = { pullback: "Pullback", rsi: "RSI", breakout: "Ruptura" };
// La vela de confirmación de Pullback, RSI y Ruptura (la v58 la quitó y la v60 la devolvió)
const CONFIRM_SHORT = { "envolvente alcista": "envolvente", "envolvente bajista": "envolvente", martillo: "martillo",
  "estrella fugaz": "estrella fugaz" };
// Nombre de cada agente, el de su casilla en «Agentes activos» («Ejecutar solas», en la cabecera de «Posibles trades»;
// index.html): el mismo en toda la página (lista, Historial, Análisis, avisos y sus ventanas).
const AGENT_NAMES = { patterns: "Pullback · RSI · Ruptura", telegram: "Telegram · FX Kings", zones: "Order Blocks + FVG",
  auto: "Ejecutar solas" };
const barTimeFormat = {
  intraday: new Intl.DateTimeFormat("es", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" }),
  daily: new Intl.DateTimeFormat("es", { day: "numeric", month: "short", timeZone: "UTC" }),
};
const drawings = new Map(); // id de señal -> { key, primitive, lines }

function hexToRgba(hex, alpha) {
  const n = parseInt(hex.replace("#", ""), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

// Cada trade es un recuadro que empieza en su vela y dura lo que suele durar una operación de su tipo. Las del bot
// (day trading, desde la v60): 12 velas de su temporalidad (3 h en M15, 6 h en M30, 12 h en H1; en el backtest con el
// historial real duraron de media unas 3.6, 7 y 13-20 h). Las de Telegram y las abiertas fuera del bot (scalping):
// 30 minutos. Sin líneas horizontales. Sus bordes se pueden arrastrar (ver «Ajustar los recuadros»).
const TRADE_WINDOW_SECONDS = 30 * 60;
const TRADE_WINDOW_BARS = 12;
const tradeWindow = (signal) => (PATTERN_TFS.includes(signal.timeframe) || ZONE_ENTRY_TFS.includes(signal.timeframe)
  ? TRADE_WINDOW_BARS * TIMEFRAME_SECONDS[signal.timeframe] : TRADE_WINDOW_SECONDS);
const MIN_BOX_PX = 8;
let barTimes = [];  // hora de cada vela cargada (índice = posición lógica en la gráfica)

// Posición lógica (fraccionaria) de una hora cualquiera: entre velas se interpola y, antes
// de la primera o después de la última, se sigue al paso de la temporalidad.
function timeToLogical(time) {
  const n = barTimes.length;
  if (!n) return null;
  const step = TIMEFRAME_SECONDS[state.timeframe];
  if (time <= barTimes[0]) return (time - barTimes[0]) / step;
  if (time >= barTimes[n - 1]) return n - 1 + (time - barTimes[n - 1]) / step;
  let hi = n - 1;
  for (let lo = 0; lo < hi;) {  // primera vela que no es anterior a `time`
    const mid = (lo + hi) >> 1;
    if (barTimes[mid] < time) lo = mid + 1; else hi = mid;
  }
  return hi - 1 + (time - barTimes[hi - 1]) / (barTimes[hi] - barTimes[hi - 1]);
}

function logicalToTime(logical) {  // `logical` entero
  const n = barTimes.length;
  const step = TIMEFRAME_SECONDS[state.timeframe];
  if (logical < 0) return barTimes[0] + logical * step;
  if (logical >= n - 1) return barTimes[n - 1] + (logical - (n - 1)) * step;
  return barTimes[logical];
}

// La escala de tiempo es lineal: x = x0 + posición lógica × separación entre velas.
// (logicalToCoordinate solo acepta posiciones enteras.)
function logicalScale() {
  const timeScale = chart.timeScale();
  const x0 = timeScale.logicalToCoordinate(0);
  const x1 = timeScale.logicalToCoordinate(1);
  return x0 === null || x1 === null ? null : { x0, spacing: x1 - x0 };
}

// Dibuja las zonas de beneficio (entrada→TP) y riesgo (entrada→SL) y la entrada, solo dentro
// del recuadro. Va por debajo de las velas.
class PositionPrimitive {
  constructor(signal) {
    this.signal = signal;
    this.colors = {
      profit: hexToRgba(cssVar("--up"), 0.16), risk: hexToRgba(cssVar("--down"), 0.16), entry: cssVar("--text-secondary"),
    };
    this.coords = null;
    const view = {
      zOrder: () => "bottom",
      renderer: () => ({ draw: (target) => this.draw(target) }),
      update: () => this.update(),
    };
    this.views = [view];
  }

  attached({ chart, series, requestUpdate }) {
    this.chart = chart;
    this.series = series;
    this.requestUpdate = requestUpdate;
    requestUpdate();
  }

  detached() {
    this.chart = this.series = this.requestUpdate = null;
  }

  paneViews() {
    return this.views;
  }

  updateAllViews() {
    this.update();
  }

  update() {
    const { chart, series, signal } = this;
    this.coords = null;
    if (!chart) return;
    const scale = logicalScale();
    const span = boxSpan(signal);
    const from = timeToLogical(span.start);
    if (!scale || from === null) return;
    // Del borde izquierdo de la vela de inicio al de la vela de fin (puede caer en el futuro).
    const x1 = scale.x0 + (from - 0.5) * scale.spacing;
    const x2 = scale.x0 + (timeToLogical(span.end) - 0.5) * scale.spacing;
    this.coords = {
      x1,
      x2: Math.max(x2, x1 + MIN_BOX_PX),
      entry: series.priceToCoordinate(signal.entry),
      tp: signal.tp ? series.priceToCoordinate(signal.tp) : null,  // 0 = sin TP
      sl: signal.sl ? series.priceToCoordinate(signal.sl) : null,  // 0 = sin SL
    };
  }

  draw(target) {
    const c = this.coords;
    if (!c || c.entry === null) return;
    target.useBitmapCoordinateSpace(({ context, horizontalPixelRatio, verticalPixelRatio }) => {
      const left = Math.round(c.x1 * horizontalPixelRatio);
      const width = Math.max(2, Math.round(c.x2 * horizontalPixelRatio) - left);
      const zone = (from, to, color) => {
        const top = Math.round(Math.min(from, to) * verticalPixelRatio);
        const height = Math.round(Math.abs(to - from) * verticalPixelRatio);
        context.fillStyle = color;
        context.fillRect(left, top, width, height);
      };
      if (c.tp !== null) zone(c.entry, c.tp, this.colors.profit);
      if (c.sl !== null) zone(c.entry, c.sl, this.colors.risk);
      // La entrada, solo a lo ancho del recuadro (sin SL ni TP sería lo único visible).
      context.fillStyle = this.colors.entry;
      context.fillRect(left, Math.round(c.entry * verticalPixelRatio) - Math.floor(verticalPixelRatio / 2),
        width, Math.max(1, Math.round(verticalPixelRatio)));
      // Bordes izquierdo y derecho: se pueden arrastrar; el que está bajo el ratón se resalta.
      const ys = [c.entry, c.tp, c.sl].filter((y) => y !== null);
      const top = Math.round(Math.min(...ys) * verticalPixelRatio);
      const height = Math.max(Math.round((Math.max(...ys) - Math.min(...ys)) * verticalPixelRatio), 1);
      const grab = boxDrag.active ?? boxDrag.hover;
      for (const [edge, x] of [["start", left], ["end", left + width]]) {
        const hot = grab?.id === this.signal.id && grab.edge === edge;
        const lineWidth = Math.max(1, Math.round((hot ? 2 : 1) * horizontalPixelRatio));
        context.globalAlpha = hot ? 1 : 0.35;
        context.fillRect(edge === "start" ? x : x - lineWidth, top, lineWidth, height);
      }
      context.globalAlpha = 1;
    });
  }
}

// ---------- Order Blocks y FVG ----------
// Cada temporalidad dibuja sus propias zonas vigentes (M1 de los últimos 3 días, M15 de 10 y M30
// de 15) que pasaron al menos 2 filtros de liquidez y volumen (zones.py): desde la vela donde
// empiezan hasta el borde derecho (con `end`, hasta esa hora y más tenues). OB morados con borde
// continuo, FVG blancos (grises en tema claro) con borde discontinuo; por debajo de velas y trades.
// Los botones OB y FVG de arriba muestran u ocultan cada tipo (solo en la gráfica: el agente
// sigue usándolos).
const ZONE_LABELS = { ob: "OB", fvg: "FVG" };
const ZONE_NAMES = { ob: "Order Blocks", fvg: "FVG" };
const ZONE_KINDS_KEY = "dashboard.zoneKinds";
const shownZoneKinds = (() => {
  try {
    const saved = JSON.parse(localStorage.getItem(ZONE_KINDS_KEY));
    if (Array.isArray(saved)) return new Set(saved.filter((kind) => kind in ZONE_LABELS));
  } catch { /* valor dañado: se muestran los dos */ }
  return new Set(Object.keys(ZONE_LABELS));
})();
const visibleZones = () => (state.chartZones?.zones ?? []).filter((zone) => shownZoneKinds.has(zone.kind));

class ZonesPrimitive {
  constructor() {
    this.zones = [];
    this.rects = [];
    this.colors = {};
    this.views = [{
      zOrder: () => "bottom",
      renderer: () => ({ draw: (target) => this.draw(target) }),
      update: () => this.update(),
    }];
  }

  setColors() {
    this.colors = { ob: cssVar("--zone-ob"), fvg: cssVar("--zone-fvg"), text: cssVar("--text-secondary") };
    this.requestUpdate?.();
  }

  setZones(zones) {
    this.zones = zones;
    this.requestUpdate?.();
  }

  attached({ series, requestUpdate }) {
    this.series = series;
    this.requestUpdate = requestUpdate;
    requestUpdate();
  }

  detached() {
    this.series = this.requestUpdate = null;
  }

  paneViews() {
    return this.views;
  }

  updateAllViews() {
    this.update();
  }

  update() {
    this.rects = [];
    const scale = logicalScale();
    if (!this.series || !scale || !barTimes.length) return;
    const right = chart.timeScale().width();
    const x = (time) => scale.x0 + (timeToLogical(time) - 0.5) * scale.spacing;
    for (const zone of this.zones) {
      const x1 = x(zone.start);
      const x2 = zone.end ? Math.max(x(zone.end), x1 + 2) : right;
      const top = this.series.priceToCoordinate(zone.top);
      const bottom = this.series.priceToCoordinate(zone.bottom);
      if (x2 < 0 || x1 > right || top === null || bottom === null) continue;
      this.rects.push({ zone, x1, x2, y1: Math.min(top, bottom), y2: Math.max(top, bottom) });
    }
  }

  draw(target) {
    if (!this.rects.length) return;
    target.useBitmapCoordinateSpace(({ context, horizontalPixelRatio: h, verticalPixelRatio: v }) => {
      for (const { zone, x1, x2, y1, y2 } of this.rects) {
        const left = Math.round(x1 * h);
        const top = Math.round(y1 * v);
        const width = Math.max(1, Math.round(x2 * h) - left);
        const height = Math.max(1, Math.round(y2 * v) - top);
        const color = this.colors[zone.kind];
        context.fillStyle = hexToRgba(color, zone.end ? 0.05 : zone.kind === "ob" ? 0.16 : 0.09);
        context.fillRect(left, top, width, height);
        if (zone.end) continue;
        const line = Math.max(1, Math.round(h));
        context.lineWidth = line;
        context.strokeStyle = hexToRgba(color, zone.kind === "ob" ? 0.75 : 0.6);
        context.setLineDash(zone.kind === "fvg" ? [4 * h, 3 * h] : []);
        context.strokeRect(left + line / 2, top + line / 2, Math.max(0, width - line), Math.max(0, height - line));
      }
      context.setLineDash([]);
    });
    // «OB ▲» / «FVG ▼» (alcista / bajista) arriba a la izquierda de la zona; si empieza fuera de la pantalla, a la
    // derecha (así no choca con la leyenda). Una etiqueta que pisaría a otra no se dibuja.
    target.useMediaCoordinateSpace(({ context }) => {
      context.font = '600 10px system-ui, -apple-system, "Segoe UI", sans-serif';
      context.textBaseline = "top";
      context.fillStyle = this.colors.text;
      const legend = $("legend").getBoundingClientRect();
      const pane = $("chart").getBoundingClientRect();
      const placed = [{ left: legend.left - pane.left, right: legend.right - pane.left, top: legend.top - pane.top, bottom: legend.bottom - pane.top }];
      for (const { zone, x1, x2, y1, y2 } of [...this.rects].reverse()) {  // las más recientes primero
        const text = `${ZONE_LABELS[zone.kind]} ${zone.side === "long" ? "▲" : "▼"}`;
        const width = context.measureText(text).width;
        const left = x1 >= 0 ? x1 + 4 : x2 - width - 6;
        const top = Math.max(y1, 0) + 2;
        if (zone.end || Math.min(y2, top + 12) - top < 11 || left < x1 || left + width > x2 - 2) continue;
        const box = { left: left - 3, right: left + width + 3, top: top - 1, bottom: top + 12 };
        if (placed.some((b) => b.left < box.right && box.left < b.right && b.top < box.bottom && box.top < b.bottom)) continue;
        placed.push(box);
        context.fillText(text, left, top);
      }
    });
  }
}

const zonesLayer = new ZonesPrimitive();
zonesLayer.setColors();
candles.attachPrimitive(zonesLayer);  // antes que los trades: queda por debajo de ellos

// Zonas bajo el cursor (la vela que empieza en `time`, al precio `price`).
function zonesAt(time, price) {
  const end = time + TIMEFRAME_SECONDS[state.timeframe];
  return visibleZones().filter((z) => z.start < end && (!z.end || z.end > time)
    && price >= z.bottom && price <= z.top).reverse();  // las más recientes primero
}

function renderZoneToggles() {
  const days = state.chartZones?.days;
  const scope = days ? ` (${state.timeframe}: últimos ${days} días)` : "";
  for (const button of $("zone-toggles").querySelectorAll("button")) {
    const kind = button.dataset.kind;
    const shown = shownZoneKinds.has(kind);
    button.setAttribute("aria-pressed", String(shown));
    button.title = `${shown ? "Ocultar" : "Mostrar"} los ${ZONE_NAMES[kind]} de la gráfica${scope}`;
  }
}

$("zone-toggles").addEventListener("click", (event) => {
  const kind = event.target.closest("button")?.dataset.kind;
  if (!kind) return;
  if (!shownZoneKinds.delete(kind)) shownZoneKinds.add(kind);
  localStorage.setItem(ZONE_KINDS_KEY, JSON.stringify([...shownZoneKinds]));
  renderZoneToggles();
  zonesLayer.setZones(visibleZones());
  if (hover) hover.zones = hover.zones.filter((zone) => shownZoneKinds.has(zone.kind));
  refreshLegend();
});

renderZoneToggles();

// ---------- Qué esperan los agentes (watch.py) ----------
// Líneas discontinuas en los precios que vigilan Pullback, RSI y Ruptura (M15, M30 y H1) para dar una
// compra (azul, el color alcista) o una venta (roja) al cierre de la vela que se forma, y arriba a la izquierda, en pocas palabras, qué
// esperan en la temporalidad de la gráfica (el texto completo, al pasar el ratón y en la ventana de cada agente).
// El botón «Niveles» los muestra u oculta (solo en la gráfica).
const WATCH_KEY = "dashboard.watch";
let watchShown = (() => {
  try { return localStorage.getItem(WATCH_KEY) !== "0"; } catch { return true; }
})();
const SIDE_ARROW = { long: "▲", short: "▼" };
const SIDE_WORD = { long: "Compras", short: "Ventas" };
const WATCH_AGENTS = { patterns: "Pullback · RSI · Ruptura" };

function watchItems(timeframe = null) {
  const items = state.watch?.symbol === state.symbolKey ? state.watch.items : [];
  return timeframe ? items.filter((it) => it.tf === timeframe || it.tf === "*") : items;
}

// «Pullback · RSI · Ruptura» apagado: sus patrones no dan señales, así que no espera nada.
const watchAgentOff = (it) => it.agent === "patterns" && state.patternsAgent?.enabled === false;

function watchRow(side, name, text, title, muted) {
  const row = el("div", `watch-row${muted ? " muted" : ""}`);
  row.dataset.side = side;
  row.title = title;
  row.append(el("span", "watch-arrow", SIDE_ARROW[side]), el("b", null, name), ` ${text}`);
  return row;
}

function renderWatch() {
  state.watchLines.forEach((line) => candles.removePriceLine(line));
  state.watchLines = [];
  const panel = $("watch-panel");
  const button = $("watch-toggle");
  const items = watchItems(state.timeframe);
  button.setAttribute("aria-pressed", String(watchShown));
  button.title = `${watchShown ? "Ocultar" : "Mostrar"} los niveles que esperan los agentes para entrar`
    + ` (Pullback, RSI y Ruptura en ${andList(patternTfs())})`;
  panel.replaceChildren();
  panel.hidden = !watchShown || !items.length;
  if (panel.hidden) return;
  for (const it of items) {
    if (!it.wait || it.level === null || watchAgentOff(it)) continue;
    state.watchLines.push(candles.createPriceLine({
      price: it.level, color: cssVar(it.side === "long" ? "--up" : "--down"), lineWidth: 1,
      lineStyle: LWC.LineStyle.Dashed, lineVisible: true, axisLabelVisible: true,
      title: `${it.name} ${SIDE_ARROW[it.side]}`,
    }));
  }
  panel.append(el("div", "watch-head", `Qué esperan para entrar · ${state.timeframe}`));
  const live = items.filter((it) => !watchAgentOff(it));
  if (!live.length) {
    panel.append(el("div", "watch-row muted", `«${WATCH_AGENTS.patterns}» está apagado: no da señales.`));
    return;
  }
  for (const side of ["long", "short"]) {
    const mine = live.filter((it) => it.side === side);
    const waiting = mine.filter((it) => it.wait);
    const not = mine.filter((it) => !it.wait);
    for (const it of waiting) panel.append(watchRow(side, it.name, it.short, it.text, false));
    // Los que no esperan, una fila por motivo («Pullback y Ruptura no: H4 alcista»); si ninguno espera y es el mismo
    // motivo para todos, «Ventas no: H4 alcista».
    const byReason = new Map();
    for (const it of not) byReason.set(it.short, [...(byReason.get(it.short) ?? []), it]);
    for (const [reason, group] of byReason) {
      const who = !waiting.length && byReason.size === 1 ? SIDE_WORD[side] : andList(group.map((it) => it.name));
      panel.append(watchRow(side, who, `no: ${reason}`, group.map((it) => `${it.name}: ${it.text}`).join("\n"), true));
    }
  }
}

// Para la ventana de un agente: qué espera ahora en el símbolo de la gráfica, por temporalidad.
function watchInfoLines(agent) {
  const items = watchItems().filter((it) => it.agent === agent);
  if (!state.watch) return ["Calculando… (se ve al cerrar la próxima vela de cada temporalidad)."];
  if (agent === "patterns" && state.patternsAgent?.enabled === false) return ["Está apagado: no espera nada."];
  if (!items.length) return ["Aún no hay datos de este símbolo."];
  return items.map((it) => it.tf === "*" ? `${SIDE_ARROW[it.side]} ${it.text}` : `${it.tf} ${SIDE_ARROW[it.side]} ${it.name}: ${it.text}`);
}

$("watch-toggle").addEventListener("click", () => {
  watchShown = !watchShown;
  try { localStorage.setItem(WATCH_KEY, watchShown ? "1" : "0"); } catch { /* sin almacenamiento: solo esta vez */ }
  renderWatch();
});

// ---------- Soportes, resistencias y Fibonacci (levels.py, v59) ----------
// Botones «S/R» y «Fibo», apagados al empezar (se recuerdan). No son de ningún agente: solo se dibujan. Llegan del
// servidor para las tres temporalidades del símbolo al cerrar cada vela (Market.levels_view).
//   S/R   líneas continuas donde el precio giró al menos 2 veces en las últimas 500 velas de la temporalidad: azules
//         los soportes (por debajo del precio) y rojas las resistencias, con cuántos giros («S ×3»).
//   Fibo  el último impulso (de A a B; el zigzag marca un giro cuando el precio se da la vuelta al menos 3 ATR): una
//         línea discontinua de A a B, su retroceso (23.6 a 78.6 %, con la zona de 50 a 61.8 % sombreada) y su
//         extensión (127.2 y 161.8 %, discontinuas), desde A hasta el borde derecho.
const LEVELS_KEY = "dashboard.levels";
const LEVEL_NAMES = { sr: "los soportes y resistencias", fib: "el Fibonacci del último impulso" };
const shownLevels = (() => {
  try {
    const saved = JSON.parse(localStorage.getItem(LEVELS_KEY));
    if (Array.isArray(saved)) return new Set(saved.filter((kind) => kind in LEVEL_NAMES));
  } catch { /* valor dañado: apagados */ }
  return new Set();
})();
const fibPct = (ratio) => `${+(ratio * 100).toFixed(1)} %`;  // 0.618 -> «61.8 %», 0.5 -> «50 %»
const FIB_LABEL_ORDER = [0, 1, 0.618, 0.5, 0.382, 1.272, 1.618, 0.236, 0.786];  // si no caben todas, estas primero
let srLines = [];

// La leyenda y el panel de «Niveles» (arriba a la izquierda): las etiquetas de la gráfica no se dibujan encima.
function overlayBoxes() {
  const pane = $("chart").getBoundingClientRect();
  return [$("legend"), $("watch-panel")].filter((node) => !node.hidden).map((node) => {
    const r = node.getBoundingClientRect();
    return { left: r.left - pane.left, right: r.right - pane.left, top: r.top - pane.top, bottom: r.bottom - pane.top };
  });
}

// El dibujo de un Fibonacci (levels.fibonacci) en una gráfica: `xOf(time)` da la x del centro de la vela de esa hora
// (o null), `format` escribe un precio y `avoid()` dice dónde no poner etiquetas. Las líneas van por debajo de las velas
// y las etiquetas, por encima (si no, las velas las tapan).
class FibPrimitive {
  constructor(xOf, format, avoid = () => []) {
    this.xOf = xOf;
    this.format = format;
    this.avoid = avoid;
    this.fib = null;
    this.coords = null;
    this.colors = {};
    this.views = [
      { zOrder: () => "bottom", renderer: () => ({ draw: (target) => this.drawLines(target) }) },
      { zOrder: () => "top", renderer: () => ({ draw: (target) => this.drawLabels(target) }) },
    ];
  }

  setColors() {
    this.colors = { fib: cssVar("--fib"), text: cssVar("--text-secondary"), surface: cssVar("--surface-1") };
    this.requestUpdate?.();
  }

  setFib(fib) {
    this.fib = fib;
    this.requestUpdate?.();
  }

  attached({ chart, series, requestUpdate }) {
    this.chart = chart;
    this.series = series;
    this.requestUpdate = requestUpdate;
    requestUpdate();
  }

  detached() {
    this.chart = this.series = this.requestUpdate = null;
  }

  paneViews() {
    return this.views;
  }

  updateAllViews() {
    this.update();
  }

  update() {
    this.coords = null;
    const { fib, series, chart } = this;
    if (!fib || !series) return;
    const xa = this.xOf(fib.a.time);
    const xb = this.xOf(fib.b.time);
    const ya = series.priceToCoordinate(fib.a.price);
    const yb = series.priceToCoordinate(fib.b.price);
    if (xa === null || xb === null || ya === null || yb === null) return;
    const lines = fib.levels.map((level) => ({ ...level, y: series.priceToCoordinate(level.price) }))
      .filter((line) => line.y !== null);
    this.coords = { xa, xb, ya, yb, right: chart.timeScale().width(), lines };
  }

  drawLines(target) {
    const c = this.coords;
    if (!c || c.xa > c.right) return;
    const left = Math.max(c.xa, 0);
    const color = this.colors.fib;
    target.useBitmapCoordinateSpace(({ context, horizontalPixelRatio: h, verticalPixelRatio: v }) => {
      const x1 = Math.round(left * h);
      const x2 = Math.round(c.right * h);
      // La zona de 50 a 61.8 %, la que más se mira para entrar
      const pocket = c.lines.filter((line) => line.ratio === 0.5 || line.ratio === 0.618).map((line) => Math.round(line.y * v));
      if (pocket.length === 2) {
        context.fillStyle = hexToRgba(color, 0.1);
        context.fillRect(x1, Math.min(...pocket), x2 - x1, Math.abs(pocket[1] - pocket[0]));
      }
      const width = Math.max(1, Math.round(h));
      context.lineWidth = width;
      for (const line of c.lines) {
        const y = Math.round(line.y * v) + (width % 2 ? 0.5 : 0);
        context.strokeStyle = hexToRgba(color, line.kind === "edge" ? 0.95 : 0.75);
        context.setLineDash(line.kind === "extension" ? [5 * h, 4 * h] : []);
        context.beginPath();
        context.moveTo(x1, y);
        context.lineTo(x2, y);
        context.stroke();
      }
      context.strokeStyle = hexToRgba(color, 0.7);  // el impulso, de A a B
      context.setLineDash([3 * h, 3 * h]);
      context.beginPath();
      context.moveTo(c.xa * h, c.ya * v);
      context.lineTo(c.xb * h, c.yb * v);
      context.stroke();
      context.setLineDash([]);
    });
  }

  // «61.8 %  4019.75» encima de cada línea, al empezar (en A o en el borde izquierdo), sobre un fondo del color de la
  // gráfica, y A y B junto a sus puntas. Una etiqueta que pisaría a otra (o a la leyenda) no se dibuja: primero los
  // bordes, 61.8, 50 y 38.2 %.
  drawLabels(target) {
    const c = this.coords;
    if (!c || c.xa > c.right) return;
    const left = Math.max(c.xa, 0);
    target.useMediaCoordinateSpace(({ context }) => {
      const placed = this.avoid();
      const free = (box) => !placed.some((b) => b.left < box.right && box.left < b.right && b.top < box.bottom && box.top < b.bottom);
      context.font = '600 10px system-ui, -apple-system, "Segoe UI", sans-serif';
      context.textBaseline = "bottom";
      for (const ratio of FIB_LABEL_ORDER) {
        const line = c.lines.find((l) => l.ratio === ratio);
        if (!line) continue;
        const text = `${fibPct(ratio)}  ${this.format(line.price)}`;
        const x = left + 4;
        const box = { left: x - 2, right: x + context.measureText(text).width + 2, top: line.y - 13, bottom: line.y - 1 };
        if (box.top < 0 || box.right > c.right || !free(box)) continue;
        placed.push(box);
        context.fillStyle = hexToRgba(this.colors.surface, 0.8);
        context.fillRect(box.left, box.top, box.right - box.left, box.bottom - box.top);
        context.fillStyle = this.colors.text;
        context.fillText(text, x, line.y - 2);
      }
      context.fillStyle = this.colors.text;
      context.font = '700 11px system-ui, -apple-system, "Segoe UI", sans-serif';
      context.textBaseline = "middle";
      context.textAlign = "center";
      const up = this.fib.dir > 0;
      for (const [name, x, y, below] of [["A", c.xa, c.ya, up], ["B", c.xb, c.yb, !up]]) {
        if (x >= 0 && x <= c.right) context.fillText(name, x, y + (below ? 11 : -11));
      }
      context.textAlign = "start";
    });
  }
}

const fibLayer = new FibPrimitive((time) => {
  const scale = logicalScale();
  const logical = timeToLogical(time);
  return scale && logical !== null ? scale.x0 + logical * scale.spacing : null;
}, (price) => fmtPrice(price), overlayBoxes);
fibLayer.setColors();
candles.attachPrimitive(fibLayer);  // encima de los OB/FVG y debajo de los trades

// Los de la temporalidad y el símbolo de la gráfica (null si aún no han llegado).
function chartLevels() {
  return state.levels?.symbol === state.symbolKey ? state.levels.timeframes?.[state.timeframe] ?? null : null;
}

function renderLevels() {
  srLines.forEach((line) => candles.removePriceLine(line));
  srLines = [];
  const now = chartLevels();
  if (shownLevels.has("sr")) {
    for (const level of now?.sr ?? []) {
      const support = level.role === "support";
      srLines.push(candles.createPriceLine({
        price: level.price, color: cssVar(support ? "--up" : "--down"), lineWidth: 1, lineStyle: LWC.LineStyle.Solid,
        lineVisible: true, axisLabelVisible: true, title: `${support ? "S" : "R"} ×${level.touches}`,
      }));
    }
  }
  fibLayer.setFib(shownLevels.has("fib") ? now?.fib ?? null : null);
  const tf = state.timeframe;
  const detail = {
    sr: `: donde el precio giró al menos 2 veces en las últimas 500 velas de ${tf} (×3: tres giros). Azules los soportes,`
      + " por debajo del precio; rojas las resistencias. No son de ningún agente."
      + (now && !now.sr.length ? " Ahora no hay ninguno." : ""),
    fib: ` de ${tf}: su retroceso (23.6 a 78.6 %) y su extensión (127.2 y 161.8 %). El impulso va de A a B; el zigzag`
      + " marca un giro cuando el precio se da la vuelta al menos 3 ATR. No es de ningún agente."
      + (now && !now.fib ? " Aún no hay ningún impulso." : ""),
  };
  for (const button of $("level-toggles").querySelectorAll("button")) {
    const kind = button.dataset.level;
    const shown = shownLevels.has(kind);
    button.setAttribute("aria-pressed", String(shown));
    button.title = `${shown ? "Ocultar" : "Mostrar"} ${LEVEL_NAMES[kind]}${detail[kind]}`;
  }
}

$("level-toggles").addEventListener("click", (event) => {
  const kind = event.target.closest("button")?.dataset.level;
  if (!kind) return;
  if (!shownLevels.delete(kind)) shownLevels.add(kind);
  try { localStorage.setItem(LEVELS_KEY, JSON.stringify([...shownLevels])); } catch { /* solo esta vez */ }
  renderLevels();
});

// ---------- Tendencia y cierre de la vela (arriba a la derecha de la gráfica) ----------
// La tendencia es la que siguen Pullback, RSI y Ruptura en la temporalidad y el símbolo de la gráfica (watch.trend:
// EMA20 y EMA50 de las velas cerradas), así que cambia al cerrar una vela. El conteo usa el reloj de esta computadora:
// las velas abren en múltiplos exactos de su duración en la hora del broker, que va a horas enteras de la UTC (en H4
// hace falta cuántas: state.utcOffset, del servidor).
const TREND_ARROW = { 1: "▲", [-1]: "▼", 0: "↔" };
const TREND_LABEL = { 1: "Alcista", [-1]: "Bajista", 0: "Sin tendencia" };
const TREND_DIR = { 1: "up", [-1]: "down", 0: "flat" };

function renderTrend() {
  const box = $("chart-trend");
  const tf = state.timeframe;
  const watch = state.watch?.symbol === state.symbolKey ? state.watch : null;
  const info = watch?.trends?.[tf] ?? null;
  box.dataset.dir = info ? TREND_DIR[info.dir] : "";
  box.querySelector(".chart-trend-arrow").textContent = info ? TREND_ARROW[info.dir] : "";
  $("chart-trend-text").textContent = info ? `${TREND_LABEL[info.dir]} en ${tf}` : `Tendencia de ${tf}…`;
  box.title = info ? info.text
    : watch ? `Aún no hay velas suficientes de ${tf} para la tendencia (EMA20 y EMA50).`
      : `La tendencia de ${tf} se ve al cerrar la próxima vela.`;
  requestAnimationFrame(placeChartTools);  // el recuadro cambia de ancho
}

// "3:07" (o "1:02:05" en temporalidades de una hora o más)
function clockText(seconds) {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = String(seconds % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
}

function renderCountdown() {
  const box = $("chart-countdown");
  const step = TIMEFRAME_SECONDS[state.timeframe];
  const now = Date.now();
  const idle = !state.socketOpen || state.terminalLost || !state.brokerConnected
    || (state.historyAt && now - (state.lastMoveAt || state.historyAt) >= IDLE_AFTER_MS);
  const value = box.querySelector("b");
  if (idle) {
    box.firstChild.textContent = "Vela: ";
    value.textContent = "sin precios";
    box.title = "Sin movimiento en el último minuto (¿mercado cerrado?): la vela cierra con el primer precio que llegue"
      + " después de su hora.";
    return;
  }
  const left = step - (Math.floor(now / 1000) + (state.utcOffset ?? 0) * 3600) % step;
  box.firstChild.textContent = "Cierra en ";
  value.textContent = clockText(left);
  box.title = `La vela de ${state.timeframe} cierra en ${clockText(left)} (con el reloj de esta computadora).`;
}

// Cada segundo y, por si el navegador frena los temporizadores (pestaña en segundo plano), también con cada precio que
// llega (renderStatus) y al volver a la pestaña.
function tickCountdown() {
  renderCountdown();
  setTimeout(tickCountdown, 1000 - (Date.now() % 1000) + 20);  // justo después de cada segundo
}
document.addEventListener("visibilitychange", renderCountdown);

// ---------- Ajustar los recuadros: arrastra su borde izquierdo o derecho ----------
// El ajuste se guarda como horas de inicio y fin (vale en todas las temporalidades y al
// recargar); doble clic en el recuadro lo devuelve a su duración de siempre (tradeWindow).

const BOXES_KEY = "dashboard.boxes";
const EDGE_GRAB_PX = 6;
const boxSpans = (() => {  // id del trade -> { start, end, at }
  try {
    const cutoff = Date.now() - 7 * 86400_000;  // los ajustes de más de una semana se olvidan
    return new Map(Object.entries(JSON.parse(localStorage.getItem(BOXES_KEY) || "{}")).filter(([, s]) => s.at > cutoff));
  } catch {
    return new Map();
  }
})();
const boxDrag = { hover: null, active: null };  // { id, edge: "start" | "end" }

function boxSpan(signal) {
  const saved = boxSpans.get(signal.id);
  if (saved) return saved;
  const start = signal.open_time ?? signal.bar_time;  // ejecutada: desde la vela en que se abrió
  return { start, end: start + tradeWindow(signal) };
}

const saveBoxSpans = () => localStorage.setItem(BOXES_KEY, JSON.stringify(Object.fromEntries(boxSpans)));
const redrawBox = (id) => drawings.get(id)?.primitive.requestUpdate?.();

function chartPoint(event) {
  const rect = $("chart").getBoundingClientRect();
  return { x: event.clientX - rect.left, y: event.clientY - rect.top };
}

// Borde de recuadro más cercano al puntero (dentro de su altura), o null.
function edgeAt({ x, y }) {
  if (x > chart.timeScale().width()) return null;  // encima del eje de precios
  let best = null;
  for (const [id, drawing] of drawings) {
    const c = drawing.primitive.coords;
    if (!c || c.entry === null) continue;
    const ys = [c.entry, c.tp, c.sl].filter((v) => v !== null);
    if (y < Math.min(...ys) - EDGE_GRAB_PX || y > Math.max(...ys) + EDGE_GRAB_PX) continue;
    for (const [edge, edgeX] of [["start", c.x1], ["end", c.x2]]) {
      const distance = Math.abs(x - edgeX);
      if (distance <= EDGE_GRAB_PX && (!best || distance < best.distance)) best = { id, edge, distance };
    }
  }
  return best;
}

function setHover(target) {
  const previous = boxDrag.hover;
  if (previous?.id === target?.id && previous?.edge === target?.edge) return;
  boxDrag.hover = target;
  $("chart").classList.toggle("box-edge", Boolean(target));
  if (previous) redrawBox(previous.id);
  if (target) redrawBox(target.id);
}

function dragEdge(point) {
  const { id, edge } = boxDrag.active;
  const drawing = drawings.get(id);
  const scale = logicalScale();
  if (!drawing || !scale || !barTimes.length) return;
  const span = { ...boxSpan(drawing.primitive.signal) };
  // Se ajusta a velas enteras: el borde cae entre dos velas.
  let logical = Math.round((point.x - scale.x0) / scale.spacing + 0.5);
  if (edge === "start") {
    logical = Math.min(logical, Math.ceil(timeToLogical(span.end)) - 1);
    span.start = logicalToTime(logical);
  } else {
    logical = Math.max(logical, Math.floor(timeToLogical(span.start)) + 1);
    span.end = logicalToTime(logical);
  }
  boxSpans.set(id, { ...span, at: Date.now() });
  redrawBox(id);
}

function endDrag() {
  if (!boxDrag.active) return;
  boxDrag.active = null;
  chart.applyOptions({ handleScroll: true, handleScale: true });
  saveBoxSpans();
}

// En fase de captura, antes que la gráfica: si se agarra un borde, la gráfica no se desplaza.
const chartBox = $("chart");
chartBox.addEventListener("pointermove", (event) => {
  if (boxDrag.active) dragEdge(chartPoint(event));
  else if (!event.buttons) setHover(edgeAt(chartPoint(event)));  // no mientras desplazas la gráfica
}, true);
chartBox.addEventListener("pointerdown", (event) => {
  const target = event.button === 0 ? edgeAt(chartPoint(event)) : null;
  if (!target) return;
  event.stopPropagation();
  event.preventDefault();
  boxDrag.active = { id: target.id, edge: target.edge };
  chart.applyOptions({ handleScroll: false, handleScale: false });
  chartBox.setPointerCapture(event.pointerId);
}, true);
chartBox.addEventListener("mousedown", (event) => {
  if (boxDrag.active) { event.stopPropagation(); event.preventDefault(); }
}, true);
for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) chartBox.addEventListener(type, endDrag, true);
chartBox.addEventListener("pointerleave", () => { if (!boxDrag.active) setHover(null); });
chartBox.addEventListener("dblclick", (event) => {
  const { x, y } = chartPoint(event);
  for (const [id, drawing] of drawings) {
    const c = drawing.primitive.coords;
    const ys = c ? [c.entry, c.tp, c.sl].filter((v) => v !== null) : [];
    if (c && boxSpans.has(id) && x >= c.x1 - EDGE_GRAB_PX && x <= c.x2 + EDGE_GRAB_PX
        && y >= Math.min(...ys) - EDGE_GRAB_PX && y <= Math.max(...ys) + EDGE_GRAB_PX) {
      boxSpans.delete(id);
      saveBoxSpans();
      redrawBox(id);
      event.stopPropagation();
      return;
    }
  }
}, true);

function addDrawing(signal) {
  const primitive = new PositionPrimitive(signal);
  candles.attachPrimitive(primitive);
  // Solo la etiqueta del precio en el eje de la derecha, sin la línea horizontal.
  const line = (price, color, title) => candles.createPriceLine({
    price, color, lineVisible: false, axisLabelVisible: true, title,
  });
  const lines = [line(signal.entry, cssVar("--text-primary"), signal.side === "long" ? "Largo" : "Corto")];
  // Escalera (exits.py, todas las del bot): también TP1 y TP2 mientras no se toquen; el TP es TP3.
  // Con «Cerrar todo en TPn», el TP de la posición es ese y los de después no cuentan.
  const ladder = signal.kind === undefined && signal.tps?.length > 1 ? signal.tps : null;
  const last = signal.close_at ?? ladder?.length;
  ladder?.slice(0, last - 1).forEach((price, i) => {
    if (i >= (signal.stage ?? 0)) lines.push(line(price, cssVar("--up"), `TP${i + 1}`));
  });
  if (signal.tp) lines.push(line(signal.tp, cssVar("--up"), ladder ? `TP${last}` : "TP"));
  if (signal.sl) lines.push(line(signal.sl, cssVar("--down"), "SL"));
  drawings.set(signal.id, { key: drawKey(signal), primitive, lines });
}

function removeDrawing(id) {
  const drawing = drawings.get(id);
  candles.detachPrimitive(drawing.primitive);
  drawing.lines.forEach((line) => candles.removePriceLine(line));
  drawings.delete(id);
}

function syncDrawings(onChart) {
  const wanted = new Map(onChart.map((s) => [s.id, s]));
  for (const [id, drawing] of drawings) {
    const signal = wanted.get(id);
    if (!signal || drawing.key !== drawKey(signal)) removeDrawing(id);
  }
  for (const signal of onChart) if (!drawings.has(signal.id)) addDrawing(signal);
}

function clearDrawings() {
  for (const id of [...drawings.keys()]) removeDrawing(id);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

// La barra se redibuja a menudo (p. ej. la ganancia en vivo cada 2 s), así que el estado de
// cada tarjeta se guarda aparte: qué botón espera confirmación, cuál está enviando y errores.
const CONFIRM_MS = 5000;
// `reveal`: la señal a la que llevó un aviso de otro símbolo (se marca un momento en la lista).
const ui = { armed: null, armedUntil: 0, busy: new Set(), errors: new Map(), details: new Set(), reveal: null, closeAllBusy: false };
// Un error solo se muestra mientras la señal siga como estaba cuando ocurrió.
const errorKey = (s) => `${s.status}:${s.ticket}:${s.outcome}`;

async function signalAction(signal, action) {
  ui.busy.add(signal.id);
  ui.errors.delete(signal.id);
  ui.armed = null;
  renderSignals();
  const url = signal.kind === "position" ? `/api/positions/${signal.ticket}/${action}${symbolQuery()}`
    : signal.kind === "telegram" ? `/api/telegram/${encodeURIComponent(signal.key)}/${action}`
    : `/api/signals/${encodeURIComponent(signal.id)}/${action}${symbolQuery()}`;
  const symbol = state.symbolKey;
  try {
    const res = await fetch(url, { method: "POST" });
    const body = await res.json();
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "No se pudo completar");
    if (symbol === state.symbolKey) {  // si cambiaste de símbolo, las listas llegan por el stream
      if (body.signals) state.signals = body.signals;
      if (body.positions) state.positions = body.positions.map(asPositionItem);
    }
    if (body.telegram) renderTelegramAgent(state.telegram = body.telegram);
  } catch (error) {
    const message = error.message === "Failed to fetch" ? "El servidor no responde" : error.message;
    ui.errors.set(signal.id, { message, key: errorKey(signal) });
  } finally {
    ui.busy.delete(signal.id);
    renderSignals();
  }
}

function actionButton(label, signal, action, primary = false) {
  const button = el("button", primary ? "primary" : null, label);
  button.type = "button";
  button.disabled = ui.busy.has(signal.id);
  button.addEventListener("click", () => signalAction(signal, action));
  return button;
}

// Botones que operan en MetaTrader: el primer clic pide confirmación (5 s), el segundo envía.
function confirmButton(signal, action, { idle, confirm, busy, title, primary = false }) {
  const key = `${signal.id}:${action}`;
  const isArmed = () => ui.armed === key && Date.now() < ui.armedUntil;
  const armed = isArmed();
  const label = ui.busy.has(signal.id) ? busy : armed ? confirm : idle;
  const button = el("button", [primary && "primary", armed && "armed"].filter(Boolean).join(" ") || null, label);
  button.type = "button";
  button.disabled = ui.busy.has(signal.id);
  button.title = title;
  button.addEventListener("click", () => {
    if (isArmed()) {
      signalAction(signal, action);
      return;
    }
    ui.armed = key;
    ui.armedUntil = Date.now() + CONFIRM_MS;
    renderSignals();
    setTimeout(() => { if (ui.armed === key && Date.now() >= ui.armedUntil) { ui.armed = null; renderSignals(); } },
      CONFIRM_MS + 50);
  });
  return button;
}

// Aceptar abre una operación real con el lotaje guardado y el SL/TP de la señal.
function acceptButton(signal) {
  const verb = signal.side === "long" ? "compra" : "venta";
  const real = state.accountDemo === false ? " · REAL" : "";
  // «Confirmar» a secas para que quepa en la fila; la operación, el lotaje y si es real, en el tooltip.
  return confirmButton(signal, "accept", {
    idle: "Aceptar",
    confirm: "Confirmar",
    busy: "Enviando…",
    title: `Abre una ${verb} de ${state.lot ?? "—"} lotes${real} en MetaTrader con el SL y el TP de la señal`,
    primary: true,
  });
}

// «Cerrar todo en»: TP1, TP2 o TP3 (uno o ninguno; se desactiva pulsando el elegido). El programa pone el TP de
// la posición en ese nivel y MetaTrader la cierra entera al llegar. Los TP ya tocados no se pueden elegir.
function closeAtControl(item) {
  const tps = item.tps ?? [];
  if (tps.length < 2) return null;
  const wrap = el("div", "close-at");
  wrap.append(el("span", null, "Cerrar todo en"));
  const group = el("div", "segmented");
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", "Cerrar la posición entera al llegar a un TP");
  for (let n = 1; n <= Math.min(3, tps.length); n++) {
    const on = item.close_at === n;
    const button = el("button", null, `TP${n}`);
    button.type = "button";
    button.setAttribute("aria-pressed", String(on));
    button.disabled = ui.busy.has(item.id) || (!on && n <= (item.stage ?? 0));
    button.title = on ? `Desactivar: la posición vuelve a cerrarse en TP${tps.length}`
      : `Cerrar la posición entera al llegar a TP${n} (${fmtPrice(tps[n - 1])})`;
    button.addEventListener("click", () => setCloseAt(item, on ? null : n));
    group.append(button);
  }
  wrap.append(group);
  return wrap;
}

async function setCloseAt(item, tp) {
  ui.busy.add(item.id);
  ui.errors.delete(item.id);
  renderSignals();
  const url = item.kind === "telegram" ? `/api/telegram/${encodeURIComponent(item.key)}/close-at`
    : `/api/signals/${encodeURIComponent(item.id)}/close-at${symbolQuery()}`;
  const symbol = state.symbolKey;
  try {
    const res = await fetch(url, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tp }) });
    const body = await res.json();
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "No se pudo cambiar");
    if (body.signals && symbol === state.symbolKey) state.signals = body.signals;
    if (body.telegram) renderTelegramAgent(state.telegram = body.telegram);
  } catch (error) {
    const message = error.message === "Failed to fetch" ? "El servidor no responde" : error.message;
    ui.errors.set(item.id, { message, key: errorKey(item) });
  } finally {
    ui.busy.delete(item.id);
    renderSignals();
  }
}

// Cerrar liquida a mercado la posición abierta, sin esperar a su SL o TP.
function closeButton(signal) {
  return confirmButton(signal, "close", {
    idle: "Cerrar",
    confirm: "Confirmar cierre",
    busy: "Cerrando…",
    title: "Cierra ahora la posición en MetaTrader al precio de mercado",
  });
}

// ---------- Tarjetas: lo esencial a la vista; el resto, en «Detalles» ----------

const OUTCOME_SHORT = { none: "En seguimiento", won: "Habría ganado", lost: "Habría perdido", no_result: "Sin resultado" };
const serverTime = (seconds) => historyTime.format(new Date(seconds * 1000));  // hora del servidor del broker

// Cabecera: ▲ LARGO · origen ............ dato clave (ganancia, probabilidad o estado).
function cardHead(item, source, figure) {
  const head = el("div", "signal-head");
  const side = el("span", "side");
  side.append(el("span", `arrow ${item.side}`, item.side === "long" ? "▲" : "▼"), item.side === "long" ? "Largo" : "Corto");
  head.append(side, el("span", "strategy", source), figure);
  return head;
}

function pnlFigure(value) {
  const amount = value ?? 0;
  const figure = el("strong", `signal-figure ${amount > 0 ? "gain" : amount < 0 ? "loss" : ""}`, signedAmount.format(amount));
  figure.title = "Ganancia o pérdida en vivo";
  return figure;
}

function statusFigure(text, outcome, title) {
  const figure = el("span", "signal-figure signal-status");
  figure.dataset.outcome = outcome;
  figure.append(el("span", "dot"), text);
  if (title) figure.title = title;
  return figure;
}

// Fila de botones, con «Detalles» a la izquierda (se recuerda abierto aunque la lista se redibuje).
function cardActions(id, ...buttons) {
  const toggle = el("button", "details-toggle", "Detalles");
  toggle.append(el("span", "chevron", "▾"));  // gira al abrir; el texto no cambia para que no salten los botones
  toggle.type = "button";
  toggle.setAttribute("aria-expanded", String(ui.details.has(id)));
  toggle.addEventListener("click", () => {
    if (!ui.details.delete(id)) ui.details.add(id);
    renderSignals();
  });
  const actions = el("div", "signal-actions");
  actions.append(toggle, ...buttons);
  return actions;
}

// Todo lo demás, solo con «Detalles» abierto. Los datos vacíos no se muestran.
function cardDetails(card, id, rows) {
  if (!ui.details.has(id)) return;
  const list = el("dl", "details");
  for (const [label, value] of rows) {
    if (value === null || value === undefined || value === "") continue;
    list.append(el("dt", null, label), el("dd", null, value));
  }
  card.append(list);
}

// Los errores se ven siempre, con o sin detalles.
function cardErrors(card, item, notes = []) {
  for (const note of notes) if (note) card.append(el("p", "signal-error", note));
  const error = ui.errors.get(item.id);
  if (error && error.key === errorKey(item)) card.append(el("p", "signal-error", error.message));
  else ui.errors.delete(item.id);
}

// Probabilidad de éxito de un trade abierto (trade_odds.py), que se actualiza con el precio: llegar al siguiente TP
// antes que al SL que tenga. Antes de TP1 es «no perder» (en TP1 el SL pasa a la entrada).
const ODDS_BASIS = {
  estrategia: "parte de lo que acertó su estrategia en el historial (llegar a TP1 antes que al SL) y se ajusta con la"
    + " distancia del precio al TP y al SL",
  telegram: "parte de lo que acertaron las señales de Telegram del historial frente a entradas al azar con las mismas"
    + " distancias, y se ajusta con la distancia del precio al TP y al SL",
  distancias: "solo por la distancia del precio al TP y al SL (no hay estrategia detrás)",
};

function oddsLine(item, basis) {
  if (item.prob_live === null || item.prob_live === undefined) return null;
  const target = item.prob_target ? `TP${item.prob_target}` : "TP";
  const line = el("p", "signal-odds");
  line.append(`Prob. de ${target} `, el("strong", null, pctText(item.prob_live)));
  const opened = item.prob_open;
  if (opened !== null && opened !== undefined && item.prob_target === 1) {
    const diff = Math.round((item.prob_live - opened) * 100);
    line.append(` · al abrir ${pctText(opened)}`);
    if (Math.abs(diff) >= 1) line.append(el("span", `odds-trend ${diff > 0 ? "up" : "down"}`, ` ${diff > 0 ? "▲" : "▼"} ${Math.abs(diff)}`));
  } else if (item.prob_target > 1) {
    line.append(" · SL ya en la entrada o mejor");
  }
  const after = item.prob_target > 1 ? " Tras TP1 cuentan solo las distancias." : "";
  line.title = `Probabilidad de llegar a ${target} antes que al SL, con el precio de ahora: ${ODDS_BASIS[basis]}.${after}`
    + " Es una estimación, no una garantía.";
  return line;
}

// Cómo sale una señal con escalera: la de Telegram, o entera en el TP de «Cerrar todo en» (abierta) o del botón
// TP1/TP2/TP3 de su símbolo (pendiente: así se abrirá).
function exitText(signal) {
  const pending = signal.status !== "accepted";
  const closeAt = pending ? state.closeAtAll?.[signal.symbol] ?? null : signal.close_at;
  const button = pending && closeAt ? ` (botón TP${closeAt} de ${signal.symbol})` : "";
  if (closeAt === 1) return `Entera en TP1${button}`;
  if (closeAt === 2) return `Parcial y SL a break even en TP1, trailing; entera en TP2${button}`;
  return `Escalera: parciales en TP1 y TP2, SL a break even en TP1 y a TP1 en TP2, trailing desde TP1${button}`;
}

// «RSI · M15 · martillo», «OB H1 · M15»...: la lista mezcla todas las temporalidades, así que siempre lleva la suya.
function signalSource(signal) {
  const name = signal.zone ? `${ZONE_LABELS[signal.zone.kind]} ${signal.zone.tf}` : STRATEGY_NAMES[signal.setup] || signal.setup_name;
  const confirm = CONFIRM_SHORT[signal.confirm] ? ` · ${CONFIRM_SHORT[signal.confirm]}` : "";
  return `${name} · ${signal.timeframe}${confirm}`;
}

// Con la orden en duda no se puede aceptar (se abriría dos veces) ni rechazar; su nota lo explica.
function pendingButtons(signal) {
  const buttons = [acceptButton(signal), actionButton("Rechazar", signal, "reject")];
  if (signal.in_doubt) for (const button of buttons) button.disabled = true;
  return buttons;
}

function signalCard(signal) {
  const card = el("article", `signal ${signal.status}`);
  card.dataset.id = signal.id;
  const outcome = signal.outcome || "none";
  const isOpen = signal.status === "accepted" && signal.ticket && !signal.outcome;
  const pct = signal.probability === null ? null : Math.round(signal.probability * 100);
  let figure;
  const ladder = signal.tps?.length > 1;  // salida escalonada (exits.py)
  if (signal.status === "pending") {
    figure = el("strong", "signal-figure", pct === null ? "—" : `${pct}%`);
    figure.title = pct === null ? "Sin historial para calcular la probabilidad"
      : ladder ? `Probabilidad: en el historial llegó a TP1 antes que al SL en el ${pct}% de ${signal.samples} casos`
        + " (al llegar, el SL pasa a break even)"
      : `Probabilidad: en el historial llegó al TP antes que al SL en el ${pct}% de ${signal.samples} casos`;
  } else if (isOpen) {
    figure = pnlFigure(signal.live_pnl);
  } else if (signal.status === "accepted") {
    figure = statusFigure(OUTCOME_TEXT.accepted[outcome], outcome);
  } else {
    figure = statusFigure(OUTCOME_SHORT[outcome], outcome, OUTCOME_TEXT.missed[outcome]);
  }
  card.append(cardHead(signal, signalSource(signal), figure));
  if (isOpen) {
    const odds = oddsLine(signal, "estrategia");
    if (odds) card.append(odds);
  }

  // accepted abierta -> Cerrar; accepted cerrada -> Quitar; missed -> Declinar (ya no se puede entrar)
  const buttons = signal.status === "pending" ? pendingButtons(signal)
    : isOpen ? [closeButton(signal)]
    : [signal.status === "accepted" ? actionButton("Quitar", signal, "dismiss") : actionButton("Declinar", signal, "decline")];
  card.append(cardActions(signal.id, ...buttons));
  if (isOpen) {
    const closeAt = closeAtControl(signal);
    if (closeAt) card.append(closeAt);
  }

  const format = signal.timeframe === "D1" ? barTimeFormat.daily : barTimeFormat.intraday;
  const pnl = signal.outcome ? signal.pnl : null;
  const zone = signal.zone;
  cardDetails(card, signal.id, [
    ["Ticket", signal.ticket ? `MT5 #${signal.ticket}` : null],
    ["Abierta por", AGENT_NAMES[signal.agent] ?? null],
    ["Estrategia", zone ? `${signal.setup_name} · confirmación en ${signal.timeframe}` : `${signal.setup_name} · ${signal.timeframe}`],
    ["Zona", zone ? `${signal.side === "short" ? "Bajista" : "Alcista"} ${fmtPrice(zone.bottom)} – ${fmtPrice(zone.top)}` : null],
    ["Confirmación", signal.confirm ? `Vela ${signal.confirm}` : null],
    ["Vela", format.format(new Date(signal.bar_time * 1000))],
    ["Probabilidad", pct === null ? "sin historial"
      : `${pct}%${ladder ? " de llegar a TP1" : ""} (${signal.samples} casos${signal.samples < 20 ? ", pocos datos" : ""})`],
    ["Entrada", fmtPrice(signal.entry)],
    ["SL", fmtPrice(signal.sl)],
    // TPs alcanzados con ✓ (cada uno cierra una parte y sube el SL); el TP de la posición es el último.
    ladder ? ["TPs", signal.tps.map((value, i) =>
      `TP${i + 1} ${fmtPrice(value)}${signal.status === "accepted" && i < (signal.stage ?? 0) ? " ✓" : ""}`).join(" · ")]
      : ["TP", fmtPrice(signal.tp)],
    ["Salida", ladder ? exitText(signal) : null],
    ["Gestión", ladder && signal.status === "accepted" ? signal.note : null],
    ["Monte Carlo", signal.status === "pending" ? mcSummary(mcResult(signal.symbol, signal.setup, signal.timeframe)) : null],
    ["Lotes", signal.ticket && signal.lot ? Number(signal.lot).toFixed(2) : null],
    ["Estado", signal.status === "pending" ? null : OUTCOME_TEXT[signal.status][outcome]],
    ["Resultado", pnl === null || pnl === undefined ? null : signedAmount.format(pnl)],
  ]);
  cardErrors(card, signal, [signal.status === "pending" || signal.in_doubt ? signal.note : null]);
  return card;
}

// Posición abierta fuera del bot, con la forma de una señal para reutilizar tarjeta y dibujo.
const ORIGIN_NAMES = { mobile: "Celular", web: "Web", desktop: "Escritorio", expert: "Otro programa", other: "Otro" };
const asPositionItem = (p) => ({ ...p, kind: "position", id: `pos-${p.ticket}`, outcome: null, outcome_time: null });

function positionCard(position) {
  const card = el("article", "signal accepted external");
  card.dataset.id = position.id;
  card.append(cardHead(position, ORIGIN_NAMES[position.origin] || ORIGIN_NAMES.other, pnlFigure(position.profit)));
  const odds = oddsLine(position, "distancias");
  if (odds) card.append(odds);
  card.append(cardActions(position.id, closeButton(position)));
  const price = (value) => (value ? fmtPrice(value) : "—");
  cardDetails(card, position.id, [
    ["Ticket", `MT5 #${position.ticket}`],
    ["Lotes", position.volume.toFixed(2)],
    ["Abierta", position.time ? serverTime(position.time) : null],
    ["Entrada", price(position.entry)],
    ["SL", price(position.sl)],
    ["TP", price(position.tp)],
  ]);
  cardErrors(card, position);
  return card;
}

// ---------- Agente de Telegram ----------

const TELEGRAM_STATUS = {
  starting: "Conectando…",
  connected: (agent) => `Conectado · ${agent.channels.length} canal${agent.channels.length === 1 ? "" : "es"}`,
  no_session: "Falta iniciar sesión",
  unconfigured: "Falta configurar en .env",
  error: "Error · reintentando",
};
const localTime = new Intl.DateTimeFormat("es", { hour: "2-digit", minute: "2-digit" });  // hora de tu PC
const channelShort = (name) => name.replace(/^FX KINGS\s*-\s*/i, "").replace(/[^\p{L}\p{N}\s-]/gu, "").trim();
const asTelegramItem = (item, step) => ({
  ...item, kind: "telegram", key: item.id, id: `tg-${item.id}`, outcome: null, outcome_time: null,
  sl: item.cur_sl ?? item.sl, tp: item.cur_tp, signalSl: item.sl,
  open_time: item.open_time ? item.open_time - (item.open_time % step) : null,
});

function renderTelegramAgent(telegram) {
  const box = $("agent-telegram");
  const status = $("agent-telegram-status");
  if (!telegram) return;
  const { agent } = telegram;
  box.disabled = false;
  box.checked = agent.enabled;
  const paused = agent.status === "connected" && !agent.enabled;
  status.dataset.status = paused ? "paused" : agent.status;
  const label = TELEGRAM_STATUS[agent.status] ?? agent.message;  // corto; el mensaje completo en el tooltip
  status.textContent = paused ? `Desactivado · ${agent.channels.length} canales`
    : typeof label === "function" ? label(agent) : label;
  status.title = [agent.message, ...agent.channels, ...telegramProfileLines(telegram.profile)].join("\n");
}

// "Del lado del VWAP" -> "del lado del VWAP" (sin tocar siglas como OB/FVG o M15).
const lowerFirst = (text) => {
  const word = text.split(" ")[0];
  return word.length > 1 && word === word.toUpperCase() ? text : text.charAt(0).toLowerCase() + text.slice(1);
};

// En qué parecen basarse sus señales (telegram_profile.py), para el tooltip del agente.
function telegramProfileLines(profile) {
  if (!profile?.tp1_rate) return [];
  const pct = (x) => `${Math.round(x * 100)}%`;
  const style = profile.style.map((s) => `${lowerFirst(s.name)} ${pct(s.telegram)} (al azar ${pct(s.random)})`);
  return [
    "",
    `Sus señales (${profile.matched}): TP1 antes que el SL ${pct(profile.tp1_rate)}; entrando al azar con las mismas distancias, ${pct(profile.random_tp1_rate)}.`,
    style.length ? `Su estilo: ${style.join(" · ")}.` : "Su estilo: nada que las distinga del azar todavía.",
  ];
}

// Casillas de «Agentes activos» y la de «Ejecutar solas» (en «Posibles trades»). En una cuenta real se pide confirmación
// antes de activarlas.
const AGENT_WARNINGS = {
  telegram: `«${AGENT_NAMES.telegram}» abrirá operaciones REALES con las señales de los canales. ¿Activarlo?`,
  zones: `«${AGENT_NAMES.zones}» abrirá operaciones REALES él solo con sus señales en el oro. ¿Activarlo?`,
  auto: `«${AGENT_NAMES.auto}» abrirá operaciones REALES solas con cada señal nueva del oro que el`
    + " backtest con Monte Carlo no dé por perdedora. ¿Activarlo?",
};

async function toggleAgent(name, box) {
  const enabled = box.checked;
  if (enabled && state.accountDemo === false && AGENT_WARNINGS[name] && !confirm(AGENT_WARNINGS[name])) {
    box.checked = false;
    return;
  }
  box.disabled = true;
  try {
    const res = await fetch(`/api/agents/${name}`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled }),
    });
    if (!res.ok) throw new Error();
    const body = await res.json();
    state.telegram = body.telegram ?? state.telegram;
    state.zonesAgent = body.zones_agent ?? state.zonesAgent;
    state.autoAgent = body.auto_agent ?? state.autoAgent;
    state.patternsAgent = body.patterns_agent ?? state.patternsAgent;
  } catch {
    box.checked = !enabled;
  } finally {
    box.disabled = false;
    renderTelegramAgent(state.telegram);
    renderZonesAgent(state.zonesAgent);
    renderAutoAgent(state.autoAgent);
    renderPatternsAgent(state.patternsAgent);
    renderSignals();
  }
}

$("agent-patterns").addEventListener("change", (event) => toggleAgent("patterns", event.target));
$("agent-telegram").addEventListener("change", (event) => toggleAgent("telegram", event.target));
$("agent-zones").addEventListener("change", (event) => toggleAgent("zones", event.target));
$("agent-auto").addEventListener("change", (event) => toggleAgent("auto", event.target));

// «Ejecutar solas» (desde la v55 en la cabecera de «Posibles trades»): abre los posibles trades de los tres símbolos
// (v60; de la v55 a la v59 solo había del oro). Su estado va en el punto de color y en la primera línea del tooltip.
function renderAutoAgent(view = state.autoAgent) {
  const toggle = $("auto-toggle");
  if (!view) return;
  const box = $("agent-auto");
  box.disabled = false;
  box.checked = view.enabled;
  toggle.dataset.status = view.enabled ? "connected" : "paused";
  toggle.title = [
    `${view.enabled ? "Activo" : "Desactivado"}${view.min_samples ? ` · ${view.min_samples}+ casos` : ""}.`,
    `Abre sola cada señal nueva de ${botSymbols()}, de cualquier estrategia y temporalidad${autoRuleText(view)}.`,
    "Todas las que lo cumplan, aunque ya haya otras abiertas. Pulsa «Ejecutar solas» para ver qué hace.",
  ].join("\n");
}

const minSamplesText = (view) => (view.min_samples ? ` calculada con al menos ${view.min_samples} casos` : "");
// Qué abre «Ejecutar solas»: lo que deja pasar el backtest con Monte Carlo (server.AGENT_GATE) y, si se configuró, una
// probabilidad mínima (server.AUTO_MIN_PROBABILITY; antes 50 %, que no filtraba nada).
function autoRuleText(view) {
  const parts = [];
  if (view.gate === "no_perdedora") parts.push("cuya estrategia no pierda en ese símbolo y temporalidad según el backtest con Monte Carlo");
  else if (view.gate === "rentable") parts.push("cuya estrategia sea rentable en ese símbolo y temporalidad según el backtest con Monte Carlo");
  if (view.min_probability !== null && view.min_probability !== undefined) {
    parts.push(`con probabilidad mayor del ${Math.round(view.min_probability * 100)} %${minSamplesText(view)}`);
  }
  return parts.length ? ` ${parts.join(" y ")}` : "";
}
const PATTERN_SETUPS = ["pullback", "rsi", "breakout"];  // signals.PATTERNS (las de RSI de antes siguen contando)
// Los símbolos que operan los agentes del bot: todos los de la cuenta (v60; de la v52 a la v59, solo el oro).
function botSymbols() {
  return state.symbols.length ? andList(state.symbols.map((s) => s.key)) : "XAUUSD, EURUSD y BTCUSD";
}
const ZONE_SETUPS = ["ob", "fvg"];  // zones.SETUPS

// «Pullback · RSI · Ruptura»: el primer agente. Su casilla no abre nada; decide si salen sus posibles trades.
function renderPatternsAgent(view) {
  const box = $("agent-patterns");
  const status = $("agent-patterns-status");
  if (!view) return;
  box.disabled = false;
  box.checked = view.enabled;
  status.dataset.status = view.enabled ? "connected" : "paused";
  status.textContent = view.enabled ? `Activo · ${view.timeframes.join(", ")}` : "Desactivado · no salen";
  status.title = view.enabled
    ? `Pullback, ${view.rsi_on ? "Reversión RSI y " : ""}Ruptura a favor de la tendencia de su temporalidad, con vela de`
      + ` confirmación, en ${botSymbols()}. Sus posibles trades salen en la lista de cada símbolo: los abres tú o «Ejecutar solas».`
    : "No salen posibles trades de Pullback, RSI ni Ruptura (se quitaron los que nadie abrió), así que «Ejecutar solas»"
      + " tampoco los abre. Las operaciones que ya estaban abiertas siguen igual.";
}

// ---------- Qué hace cada agente (al pulsar su nombre o su estado) ----------

const EXIT_DEFAULT = { sl_atr: 2, tp_atr: [2, 4, 10], tp_count: 3, trail_atr: 3, trail_from: 1 };
const num = (x) => String(Math.round(x * 100) / 100);

// ---------- Backtest con Monte Carlo (backtest.py) ----------

const MC_ICONS = { rentable: "✅", "sin confirmar": "⚠️", "no rentable": "❌" };
const pctText = (x) => (x === null || x === undefined ? "—" : `${Math.round(x * 100)}%`);
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

function mcResult(symbol, setup, timeframe) {
  return (state.backtest?.symbols?.[symbol] ?? []).find((r) => r.setup === setup && r.tf === timeframe) ?? null;
}

// Corto, para la tarjeta de una señal.
function mcSummary(r) {
  if (!state.backtest) return null;
  if (!r) return "calculando…";
  if (!r.trades) return `${MC_ICONS[r.verdict]} sin trades en el historial`;
  return `${MC_ICONS[r.verdict]} ${r.verdict} · ${plural(r.trades, "trade")}, ${signedAmount.format(r.total)}`
    + ` · gana en el ${pctText(r.p_profit)} de los remuestreos · el azar iguala o supera en el ${pctText(r.p_random)}`;
}

// Una línea completa: quién, veredicto, trades, resultado, las dos pruebas, las dos mitades y la peor caída.
function mcLine(label, r) {
  if (!r.trades) return `${label}: ${MC_ICONS[r.verdict]} sin trades en ${plural(r.days, "día")} de historial`;
  const [a, b] = r.halves ?? [0, 0];
  return `${label}: ${MC_ICONS[r.verdict]} ${r.verdict} · ${plural(r.trades, "trade")} en ${plural(r.days, "día")}, ${signedAmount.format(r.total)}`
    + `${r.tp1 !== null && r.tp1 !== undefined ? ` (${pctText(r.tp1)} llegó a TP1)` : ""}`
    + ` · gana en el ${pctText(r.p_profit)} de los remuestreos · el azar iguala o supera en el ${pctText(r.p_random)}`
    + ` · mitades ${signedAmount.format(a)} / ${signedAmount.format(b)} · caída al 95%: ${signedAmount.format(-r.dd95)}`;
}

function mcLines(name) {
  const view = state.backtest;
  if (!view) return ["Calculando… (tarda unos segundos al arrancar y se repite cada 3 horas)."];
  const method = [
    `Cada estrategia se simula sobre el historial de MetaTrader con las mismas reglas que en vivo y el spread, en dólares`
      + ` con el lotaje de su símbolo. Luego, dos pruebas de Monte Carlo: ${view.bootstrap} remuestreos de sus trades`
      + ` (¿en cuántos gana?) y ${view.random_runs} estrategias que entran al azar a la misma hora y con la misma salida`
      + ` (¿la supera el azar?).`,
    `Rentable = al menos ${view.min_trades} trades, gana en el ${pctText(view.confidence)} de los remuestreos, el azar no`
      + ` la iguala en más del ${pctText(1 - view.confidence)} y gana en las dos mitades del historial.`
      + (name === "telegram"
        ? (view.require_telegram ? " Solo opera los canales rentables; las señales de los demás quedan como «No se operó»."
          : " Solo informa: opera todas las señales de todos los canales, sea cual sea su veredicto.")
        : name === "patterns" ? " Este agente no abre nada: el veredicto de cada señal se ve en su «Detalles»."
          : gateText(view.gate)),
  ];
  const mainRows = Object.entries(view.symbols);  // los agentes del bot operan los tres símbolos (v60)
  const symbolRows = (setups, tfs) => mainRows.flatMap(([symbol, rows]) =>
    rows.filter((r) => setups.includes(r.setup) && tfs.includes(r.tf)).map((r) => mcLine(`${symbol} · ${r.name} ${r.tf}`, r)));
  let rows = [];
  if (name === "telegram") rows = view.telegram.map((r) => mcLine(r.name, r));
  else if (name === "patterns") rows = symbolRows(PATTERN_SETUPS, patternTfs());
  else if (name === "zones") rows = symbolRows(ZONE_SETUPS, state.zonesAgent?.entry_timeframes ?? ZONE_ENTRY_TFS);
  else {
    const all = mainRows.flatMap(([symbol, list]) => list.map((r) => [symbol, r]));
    const passes = (r) => view.gate === "rentable" ? r.verdict === "rentable" : view.gate !== "no_perdedora" || r.verdict !== "no rentable";
    const good = all.filter(([, r]) => passes(r));
    rows = good.length ? good.map(([symbol, r]) => mcLine(`${symbol} · ${r.name} ${r.tf}`, r))
      : ["Ahora mismo no abriría ninguna estrategia."];
    rows.push(`No las abre (${all.length - good.length} de ${all.length}): ${all.filter(([, r]) => !passes(r)).map(([symbol, r]) => `${symbol} ${r.name} ${r.tf}`).join(", ") || "ninguna"}.`);
  }
  return [...method, ...(rows.length ? rows : ["Sin datos todavía."])];
}

// Qué deja abrir solos a los agentes del bot el veredicto del backtest (server.AGENT_GATE).
function gateText(gate) {
  if (gate === "no_perdedora") return " No abre solo lo que sale «no rentable» (pierde en promedio) en ese símbolo y temporalidad;"
    + " eso queda en la lista con el motivo, para que decidas tú.";
  if (gate === "rentable") return " Solo abre solo lo rentable; lo demás queda en la lista con el motivo.";
  return " Es solo informativo: el agente abre también lo que no sale rentable (el veredicto se ve en «Detalles»).";
}

// La escalera de exits.py con su trailing stop, en palabras.
function ladderLines(exit = EXIT_DEFAULT, timeframe = "de la temporalidad de la señal") {
  const ex = { ...EXIT_DEFAULT, ...(exit ?? {}) };
  const tpAtr = ex.tp_atr ?? EXIT_DEFAULT.tp_atr;
  const rs = tpAtr.map((atr) => `${num(atr / ex.sl_atr)}R`);
  const trail = ex.trail_atr;
  return [
    `SL a ${num(ex.sl_atr)} ATR ${timeframe} de la entrada (ATR: lo que se mueve una vela de media): es el riesgo, 1R.`
      + ` TP1, TP2 y TP3 a ${tpAtr.map(num).join(", ")} ATR: ${rs.join(", ")}.`,
    "En TP1 y TP2 cierra una parte (si el lotaje lo permite) y sube el SL: a la entrada (break even) en TP1 y a TP1 en TP2.",
    `Trailing stop: desde TP1, al cerrar cada vela el SL sigue al mejor cierre desde la entrada a ${num(trail)} ATR`
      + " (nunca retrocede). Así lo que va bien se deja correr y la salida la da el trailing; TP3, a"
      + ` ${rs.at(-1)}, es el TP de la posición en MetaTrader, solo un tope de seguridad.`,
    "Las partes dependen del lotaje: con 0.01 no se puede partir (una sola posición con el SL escalonado y el trailing);"
      + " con 0.02, la mitad en TP1; con 0.03 o más, tercios.",
    "Por qué: con el TP3 a 3R se cortaban los mejores trades. Con el trailing, en 17 meses de historial del oro casi todos"
      + " los Pullback y Ruptura mejoraron. Desde la v60 (day trading) el ATR es el de M15, M30 o H1: el SL queda más lejos"
      + " que en M1 o M5 y, con el mismo lotaje, cada operación arriesga más dinero.",
  ];
}

function agentInfo(name) {
  const zonesView = state.zonesAgent ?? {};
  const autoView = state.autoAgent ?? { min_probability: null, min_samples: 0, gate: "no_perdedora" };
  const channels = state.telegram?.agent?.channels ?? [];
  const symbols = botSymbols();  // los agentes del bot operan los tres símbolos (v60)
  const gate = state.backtest?.gate ?? "no_perdedora";  // qué deja abrir solo el backtest (server.AGENT_GATE)
  const gateTelegram = state.backtest?.require_telegram ?? false;  // desde la v50 opera todas (REQUIRE_PROFITABLE_TELEGRAM)
  const chosen = Object.entries(state.closeAtAll ?? {}).map(([symbol, n]) => `${symbol} en TP${n}`);
  const tp1Line = chosen.length ? [`Botones TP de Posibles trades: se cierran enteras ${chosen.join(", ")}.`] : [];
  const patternsView = state.patternsAgent ?? { timeframes: PATTERN_TFS, rsi_on: true, max_spread_atr: 0.1 };
  const spreadText = pctText(patternsView.max_spread_atr ?? 0.1);
  const spreadLine = `Coste, como en todas las señales del bot: no entra si el spread pasa del ${spreadText} del ATR de la`
    + " vela (en EURUSD, en M15 y M30 casi siempre lo pasa: el spread se comería el TP).";
  const oneLine = "Una posición a la vez por estrategia y temporalidad en cada símbolo: si ya hay una abierta de la misma"
    + " (la abriera un agente o tú), los agentes no abren otra; la señal queda en la lista con el motivo.";
  const gateLine = gate === "no_perdedora"
    ? "Con la casilla marcada la abre él solo a mercado al momento, salvo que el backtest con Monte Carlo dé esa estrategia por"
      + " perdedora («no rentable») en ese símbolo y temporalidad; entonces, o sin marcar, tienes 3 velas para aceptarla tú."
    : gate === "rentable"
      ? "Con la casilla marcada la abre él solo a mercado al momento, si el backtest con Monte Carlo la da por rentable en ese"
        + " símbolo y temporalidad; si no, tienes 3 velas para aceptarla tú."
      : "Con la casilla marcada la abre él solo a mercado al momento; sin marcar, tienes 3 velas para aceptarla tú.";
  const info = {
    patterns: {
      title: AGENT_NAMES.patterns,
      what: [
        `El primer agente, como al principio (Pullback, RSI y Ruptura): busca sus patrones al cerrar cada vela de`
          + ` ${andList(patternsView.timeframes)} en ${symbols}, en tres pasos y todo en la misma temporalidad.`,
        "1. Tendencia de esa temporalidad: alcista con la EMA 20 sobre la EMA 50 y la 50 subiendo (bajista, al revés). Solo"
          + " compra con la tendencia alcista y solo vende con la bajista; sin tendencia, no opera.",
        "2. El patrón, a favor de esa tendencia. Pullback en tendencia: el precio toca la EMA 20. Reversión RSI: el RSI(14)"
          + " baja de 40 (sube de 60 en ventas); con la tendencia a favor casi nunca llega a 30/70. Ruptura de rango: la vela"
          + " cierra por encima del máximo (o por debajo del mínimo) de las 20 anteriores.",
        "3. Vela de confirmación, en esa vela o en las 2 siguientes, con la tendencia aún a favor y el precio del lado bueno"
          + " (sobre la EMA 20, más allá del nivel roto o con el RSI de vuelta sobre 40): una envolvente (su cuerpo envuelve el"
          + " de la vela anterior, de color contrario) o un martillo (una estrella fugaz en ventas: mecha de al menos 2 veces"
          + " el cuerpo y cierre en el tercio a favor). Entra al cierre de esa vela.",
        spreadLine,
      ],
      how: [
        "Cada señal sale en «Posibles trades» con su probabilidad: cuántas veces llegó a TP1 antes que al SL en el"
          + " historial de esa temporalidad. La abres tú con Aceptar, o «Ejecutar solas».",
        "La casilla no abre nada: decide si salen. Apagada, no salen sus posibles trades y se quitan los que nadie abrió,"
          + " así que «Ejecutar solas» tampoco los abre. Las operaciones ya abiertas siguen igual.",
        "Cada tarjeta dice qué vela la confirmó (envolvente, martillo o estrella fugaz). En la gráfica, las líneas"
          + " discontinuas marcan el precio que espera: primero el patrón (la EMA 20, el máximo de 20 velas o el cierre que"
          + " llevaría el RSI bajo 40) y, ya con el patrón, el cierre de la vela de confirmación.",
        "Desde la v60 es de day trading: M15, M30 y H1 en los tres símbolos (hasta la v59, M1, M5 y M15 y solo en el oro)."
          + " El backtest de cada símbolo dice qué puede abrir «Ejecutar solas»: en EURUSD casi todo sale «no rentable».",
        "Desde la v48 ya no usa la tendencia de H4 ni el filtro de zonas OB/FVG: la tendencia es la de su temporalidad. La"
          + " v58 quitó la vela de confirmación y la v60 la devolvió: con el historial real ganaba más por trade.",
        oneLine,
      ],
      exit: [...ladderLines(patternsView.exit ?? EXIT_DEFAULT), ...tp1Line],
    },
    telegram: {
      title: AGENT_NAMES.telegram,
      what: [`Lee los canales de Telegram configurados${channels.length ? ` (${channels.map(channelShort).join(", ")})` : ""}`
        + " y opera las señales de oro (XAUUSD) que publican."],
      how: [
        "Cuando un canal publica una señal (compra o venta, zona, SL y TPs), la interpreta. Si los niveles son coherentes,"
          + " abre a mercado con tu lotaje del oro, el SL de la señal y su último TP"
          + (gateTelegram ? ", si el backtest con Monte Carlo da a su canal por rentable."
            : ". Todas las señales de todos los canales, sea cual sea su probabilidad o el veredicto del backtest de su canal."),
        "No entra si el precio ya pasó el SL o el TP1 de la señal. Cada señal sale en la lista con el nombre de su canal.",
      ],
      exit: [
        "Los de la señal: al tocar TP1 sube el SL a la entrada (break even) y al tocar cada TP siguiente, al TP anterior.",
        "Cómo los ponen los canales (no es Fibonacci, es una escalera fija): GOLD SCALPER - IA, zona de ~1.35 ATR de M1, SL 2"
          + " zonas más allá y TPs cada 0.6 zonas; Londres y Nueva York, zona de $5 a $7, SL $5 más allá y TPs cada $5;"
          + " Pulse, zona de $2, SL $1 más allá y TPs a $2, 3, 4, 5, 7, 10 y 15. Todos piden parciales y break even en TP1.",
      ],
    },
    zones: {
      title: AGENT_NAMES.zones,
      what: [`Busca Order Blocks y FVG de ${andList(zonesView.timeframes ?? ["H1", "H4"])} de los últimos`
        + ` ${zonesView.days ?? 10} días en ${symbols}, solo los que pasan al menos ${zonesView.min_checks ?? 2} filtros de liquidez`
        + " y volumen (barrido de liquidez, participación, nodo de alto volumen y, en los FVG, volumen dentro del hueco y big trades).",
        "Como al principio (entonces con zonas de M15 y M30 y confirmación en M1 y M15), pasado a day trading en la v60:"
          + " zonas de H1 y H4 que confirman en M15 y M30 (hasta la v59, de M5 y M15 en M1 y M5, que perdían). De la ronda 2"
          + " a la v47 fue un filtro de las demás señales; ya no lo es."],
      how: [
        `Cuando el precio vuelve por primera vez a una zona, espera la confirmación en ${andList(zonesView.entry_timeframes ?? ZONE_ENTRY_TFS)}`
          + " (como mucho 2 horas en M15 y 3 en M30): una vela que cierra a favor de la zona y rompe el máximo (o el mínimo)"
          + " de las 3 velas anteriores. Si antes una vela cierra al otro lado de la zona, la zona no aguantó y no entra.",
        "Si el precio no se alejó demasiado de la zona, la señal sale en «Posibles trades» con su probabilidad: cuántas"
          + " veces llegó a TP1 antes que al SL en el historial de esa temporalidad.",
        `Coste, como en todas las señales del bot: no entra si el spread pasa del ${pctText(zonesView.max_spread_atr ?? 0.1)}`
          + " del ATR de la vela de confirmación (espera otra).",
        gateLine,
        oneLine,
      ],
      exit: [...ladderLines(zonesView.exit ?? EXIT_DEFAULT), ...tp1Line],
    },
    auto: {
      title: AGENT_NAMES.auto,
      what: [`Abre sola cualquier señal nueva de «Posibles trades» de ${symbols} (de cualquier estrategia y temporalidad)`
        + `${autoRuleText(autoView)}.`,
        "Su casilla está en la cabecera de «Posibles trades» y vale para los tres símbolos (desde la v60; antes solo había"
          + " posibles trades del oro). Lo que el backtest de un símbolo da por perdedor no lo abre: en EURUSD, casi nada."],
      how: [
        "Revisa la lista cada 2 segundos. Cada señal nueva que lo cumpla se abre a mercado como si pulsaras Aceptar, con"
          + " el lotaje de su símbolo. Cada señal se intenta una sola vez; las que no abre quedan en la lista con el motivo.",
        oneLine + " Abre también las que otro agente no abrió: las de Pullback, RSI y Ruptura (ese agente no abre nada)"
          + " y las de OB/FVG con su casilla sin marcar.",
        "Solo las que aparecen con la casilla marcada: al marcarla o al reiniciar el servidor no abre las que ya estaban.",
        "Antes abría las de probabilidad mayor del 50 %, pero eso no filtraba nada: con el TP1 cerca y el SL lejos casi todo"
          + " pasaba del 50 % (hasta entrar al azar). Ahora decide el backtest con Monte Carlo de cada estrategia en su símbolo"
          + " y temporalidad, que mide si gana dinero.",
      ],
      exit: ["Los de cada señal: todas las del bot (Pullback, RSI, Ruptura y OB/FVG) llevan la escalera de 1R / 2R / 5R, con"
        + " el SL a break even en TP1 y a TP1 en TP2 y el trailing stop desde TP1.", ...tp1Line],
    },
  }[name];
  // "Ahora": su estado y las cifras en vivo de su tooltip. «Ejecutar solas» no tiene recuadro de estado: el suyo es la
  // primera línea del tooltip de su casilla (las demás solo repiten qué hace).
  if (name === "auto") {
    info.now = [($("auto-toggle").title || "").split("\n")[0] || "Conectando…"];
  } else {
    const status = $(`agent-${name}-status`);
    info.now = [status.textContent, ...(status.title || "").split("\n").filter((line) => line.trim())];
  }
  return info;
}

function openAgentInfo(name) {
  const info = agentInfo(name);
  const body = $("agent-info-body");
  $("agent-info-title").textContent = info.title;
  body.replaceChildren();
  const section = (title, lines, className) => {
    if (!lines?.length) return;
    body.append(el("h3", null, title));
    if (lines.length === 1) body.append(el("p", className, lines[0]));
    else {
      const list = el("ul", className);
      for (const line of lines) list.append(el("li", null, line));
      body.append(list);
    }
  };
  section("Qué hace", info.what);
  section("Cómo manda la señal de trade", info.how);
  section("SL y TP", info.exit);
  section("¿Es rentable? Backtest con Monte Carlo", mcLines(name));
  if (name === "patterns") {
    section(`Qué espera ahora para entrar en ${state.symbolKey ?? ""}`.trim(), watchInfoLines(name), "agent-info-watch");
  }
  section("Ahora", info.now, "agent-info-now");
  $("agent-info").showModal();
}

for (const button of document.querySelectorAll(".agent-name, .agents-card .agent-status")) {
  button.addEventListener("click", () => openAgentInfo(button.dataset.agent));
}

$("agent-info-close").addEventListener("click", () => $("agent-info").close());
$("agent-info").addEventListener("click", (event) => {  // clic fuera del recuadro: cerrar
  if (event.target === event.currentTarget) event.currentTarget.close();
});

// ---------- Agente de Order Blocks + FVG ----------

// Casilla: abre él solo sus posibles trades (que salen siempre); el estado dice cuántas zonas vigentes vigila.
function renderZonesAgent(view) {
  const box = $("agent-zones");
  const status = $("agent-zones-status");
  if (!view) return;
  box.disabled = false;
  box.checked = view.enabled;
  const count = view.count;
  status.dataset.status = !view.ready ? "starting" : view.enabled ? "connected" : "paused";
  status.textContent = !view.ready ? "Buscando zonas…"
    : `${view.enabled ? "Activo" : "Desactivado"} · ${count} zona${count === 1 ? "" : "s"}`;
  status.title = [
    `${count} Order Blocks y FVG vigentes de ${andList(view.timeframes)} de los últimos ${view.days} días: en ellos busca entradas.`,
    Object.entries(view.counts ?? {}).map(([symbol, n]) => `${symbol}: ${n}`).join(" · "),
    `Entradas confirmadas en ${andList(view.entry_timeframes ?? [])}, en «Posibles trades».`,
    view.enabled ? "Las abre él solo en MetaTrader." : "Márcalo para que las abra él solo; si no, acéptalas tú.",
  ].join("\n");
}

function telegramCard(item) {
  const card = el("article", `signal ${item.status === "open" ? "accepted" : item.status === "skipped" ? "missed" : "pending"} telegram`);
  card.dataset.id = item.id;
  const figure = item.status === "open" ? pnlFigure(item.live_pnl)
    : item.status === "skipped" ? statusFigure("No se operó", "skipped", item.reason)
    : statusFigure(item.status === "executing" ? "Enviando orden…" : "Esperando niveles…", "none");
  card.append(cardHead(item, channelShort(item.channel), figure));
  if (item.status === "open") {
    const odds = oddsLine(item, "telegram");
    if (odds) card.append(odds);
  }
  card.append(cardActions(item.id, ...(item.status === "open" ? [closeButton(item)] : [])));
  if (item.status === "open") {
    const closeAt = closeAtControl(item);
    if (closeAt) card.append(closeAt);
  }

  // Se entra a mercado: antes de ejecutarse no hay precio de entrada (queda la zona de la señal).
  const hasLevels = item.tps.length > 0;
  const tp = item.tp ?? item.tps.at(-1);
  const movedSl = item.signalSl && item.sl !== item.signalSl ? ` (señal ${fmtPrice(item.signalSl)})` : "";
  cardDetails(card, item.id, [
    ["Ticket", item.ticket ? `MT5 #${item.ticket}` : null],
    ["Señal", item.setup_no ? `nº ${item.setup_no}` : null],
    ["Recibida", localTime.format(new Date(item.posted * 1000))],
    ["Lotes", item.status === "open" ? Number(item.lot).toFixed(2) : null],
    ["Entrada", item.entry ? fmtPrice(item.entry) : hasLevels ? "A mercado" : null],
    ["SL", hasLevels ? fmtPrice(item.sl) + movedSl : null],
    ["TP", hasLevels && tp ? fmtPrice(tp) : null],
    ["Zona", !item.zone ? null : item.zone[0] === item.zone[1] ? fmtPrice(item.zone[0])  // un solo precio de entrada
      : `${fmtPrice(item.zone[0])} – ${fmtPrice(item.zone[1])}`],
    // Escalera de TPs: los alcanzados con ✓ (cada uno sube el SL); el TP de la posición es el último.
    ["TPs", hasLevels ? item.tps.map((value, i) =>
      `TP${i + 1} ${fmtPrice(value)}${item.status === "open" && i < item.stage ? " ✓" : ""}`).join(" · ") : null],
    ["Motivo", item.reason],
    ["Corregido", item.fixes],
  ]);
  cardErrors(card, item, [item.note]);
  return card;
}

// La lista se redibuja cada 1-2 s (ganancia en vivo). Si eso pasa justo mientras pulsas un
// botón, el botón se reemplaza y el clic se pierde: mientras el ratón esté pulsado sobre la
// lista se espera a soltarlo, y se redibuja después del clic.
const pointer = { down: false, pending: false };
$("signals-list").addEventListener("pointerdown", () => { pointer.down = true; });
for (const type of ["pointerup", "pointercancel"]) {
  window.addEventListener(type, () => {
    pointer.down = false;
    if (pointer.pending) {
      pointer.pending = false;
      setTimeout(renderSignals, 0);
    }
  });
}

function renderSignals() {
  if (pointer.down) {
    pointer.pending = true;
    return;
  }
  // Las de todas las temporalidades del símbolo (en cualquiera salen las de M15, M30 y H1), de la más reciente
  // a la más antigua según el cierre de su vela.
  const closeTime = (s) => s.bar_time + (TIMEFRAME_SECONDS[s.timeframe] ?? 60);
  const mine = [...state.signals].sort((a, b) => closeTime(b) - closeTime(a));
  const byStatus = (status) => mine.filter((s) => s.status === status);
  // Las aceptadas (trades en curso) se ven en todas las temporalidades, como las demás posiciones:
  // así no se pierde de vista una que abrió el agente de OB/FVG en M15 mientras miras M1.
  const accepted = state.signals.filter((s) => s.status === "accepted");
  const pending = byStatus("pending");
  const missed = byStatus("missed");
  const list = $("signals-list");
  // La lista se reconstruye: si tenías una tarjeta enfocada con el teclado, se vuelve a enfocar.
  const focusedId = document.activeElement?.matches?.(".signal") ? document.activeElement.dataset.id : null;
  list.replaceChildren();
  // Se muestran en todas las temporalidades; su área empieza en la vela en que se abrieron.
  const step = TIMEFRAME_SECONDS[state.timeframe];
  // Las del agente de Telegram son de oro: solo se ven en el símbolo principal.
  const telegram = state.symbolKey === state.mainSymbol ? (state.telegram?.items ?? []).map((item) => asTelegramItem(item, step)) : [];
  if (telegram.length) {
    list.append(el("h3", "signals-section", "Telegram"));
    telegram.forEach((item) => list.append(telegramCard(item)));
  }
  const outside = state.positions.map((p) => ({ ...p, open_time: p.time - (p.time % step) }));
  if (outside.length) {
    list.append(el("h3", "signals-section", "Abiertas fuera del bot"));
    outside.forEach((p) => list.append(positionCard(p)));
  }
  for (const id of ui.errors.keys()) {  // errores de posiciones que ya no están
    if (id.startsWith("pos-") && !outside.some((p) => p.id === id)) ui.errors.delete(id);
  }
  if (accepted.length) {
    list.append(el("h3", "signals-section", "Aceptadas"));
    accepted.forEach((s) => list.append(signalCard(s)));
  }
  list.append(el("h3", "signals-section", "Pendientes"));
  if (!pending.length) {
    list.append(el("p", "signals-empty",
      `Sin señales ahora. Se buscan al cerrar cada vela de ${andList(patternTfs())} (OB/FVG, al confirmar en`
        + ` ${andList(state.zonesAgent?.entry_timeframes ?? ZONE_ENTRY_TFS)}).`
        + (state.patternsAgent?.enabled === false ? " «Pullback · RSI · Ruptura» está apagado: solo salen las de los demás agentes." : "")));
  }
  pending.forEach((s) => list.append(signalCard(s)));
  if (missed.length) {
    list.append(el("h3", "signals-section", "Ya no se puede entrar"));
    missed.forEach((s) => list.append(signalCard(s)));
  }
  // Trades en curso: se dibujan todos, o solo el que elegiste en la lista (uno a la vez).
  const trades = [...accepted, ...outside, ...telegram.filter((item) => item.status === "open")];
  if (state.selected && !trades.some((t) => t.id === state.selected)) state.selected = null;  // ya se cerró
  const tradeIds = new Set(trades.map((t) => t.id));
  for (const card of list.querySelectorAll(".signal")) {
    if (!tradeIds.has(card.dataset.id)) continue;
    const selected = card.dataset.id === state.selected;
    card.classList.add("selectable");
    card.classList.toggle("selected", selected);
    card.tabIndex = 0;
    card.setAttribute("aria-pressed", String(selected));
    card.title = selected ? "Clic para volver a ver todos los trades en la gráfica" : "Clic para ver solo este trade en la gráfica";
  }
  if (focusedId) list.querySelector(`.signal[data-id="${CSS.escape(focusedId)}"]`)?.focus({ preventScroll: true });
  markRevealed(list);
  syncDrawings(state.selected ? trades.filter((t) => t.id === state.selected) : trades);
  renderCloseTrades();  // cuántas cierra «Cerrar ▾» y cuánto van
}

// Al venir de un aviso: la tarjeta de esa señal se desplaza a la vista y se marca 2.5 s. Si ya no está
// (p. ej. se quitó sola), se deja de buscar a los 10 s.
function markRevealed(list) {
  const reveal = ui.reveal;
  if (!reveal) return;
  const now = Date.now();
  const card = list.querySelector(`.signal[data-id="${CSS.escape(reveal.id)}"]`);
  if (card && !reveal.flashUntil) {
    reveal.flashUntil = now + 2500;
    card.scrollIntoView({ block: "nearest" });
    setTimeout(renderSignals, 2600);
  }
  if (now >= (reveal.flashUntil ?? reveal.until)) ui.reveal = null;
  else card?.classList.add("revealed");
}

// ---------- TP1 / TP2 / TP3 de cada símbolo ----------
// Elegido uno, todas las operaciones del bot del símbolo que ves (no las de Telegram) se cierran enteras en ese TP:
// las abiertas que aún no llegaron a él y las que se abran. Cada símbolo tiene el suyo (XAUUSD en TP1 y BTCUSD en
// TP3, p. ej.). Pulsando el elegido se apaga: las que puso él vuelven a su último TP.
const closeAtAllNow = () => state.closeAtAll?.[state.symbolKey] ?? null;

function renderCloseAtAll() {
  const current = closeAtAllNow();
  const symbol = state.symbolKey ?? "este símbolo";
  $("close-at-all-label").textContent = `Cerrar las de ${symbol} en`;
  for (const button of $("close-at-all").querySelectorAll("button")) {
    const n = Number(button.dataset.tp);
    const on = current === n;
    button.setAttribute("aria-pressed", String(on));
    button.disabled = state.closeAtAll === undefined || ui.closeAllBusy;
    button.title = on
      ? `Elegido: las operaciones del bot de ${symbol} se cierran enteras en TP${n}. Clic para apagarlo (vuelven a cerrarse en el último TP)`
      : `Cerrar enteras en TP${n} todas las operaciones del bot de ${symbol} (no las de Telegram): las abiertas y las que se abran`;
  }
}

function showCloseAtAllError(message) {
  const note = $("close-at-all-error");
  note.hidden = !message;
  note.textContent = message ?? "";
}

async function setCloseAtAll(tp) {
  ui.closeAllBusy = true;
  renderCloseAtAll();
  showCloseAtAllError(null);
  try {
    const res = await fetch(`/api/close-at-all${symbolQuery()}`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tp }),
    });
    const body = await res.json();
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "No se pudo cambiar");
    state.closeAtAll = body.close_at_all;
    if (body.errors?.length) showCloseAtAllError(`No se pudo cambiar el TP de: ${body.errors.join("; ")}`);
  } catch (error) {
    showCloseAtAllError(error.message === "Failed to fetch" ? "El servidor no responde" : error.message);
  } finally {
    ui.closeAllBusy = false;
    renderCloseAtAll();
    renderSignals();
  }
}

$("close-at-all").addEventListener("click", (event) => {
  const n = Number(event.target.closest("button")?.dataset.tp);
  if (n) setCloseAtAll(closeAtAllNow() === n ? null : n);
});

// Desplegables (<details>): se cierran al hacer clic fuera o con Esc (el foco vuelve a su botón). `onClose` se llama
// en el momento (el evento «toggle» llega después y podría llegar tarde).
function dismissable(menu, onClose = () => {}) {
  document.addEventListener("click", (event) => {
    if (!menu.open || menu.contains(event.target)) return;
    menu.open = false;
    onClose();
  });
  menu.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !menu.open) return;
    menu.open = false;
    onClose();
    menu.querySelector("summary").focus();
    event.stopPropagation();
  });
}

// ---------- «Cerrar ▾»: todas, las rentables o las no rentables del símbolo ----------
// Cierra ya a mercado las operaciones abiertas que ves en la lista (del bot, de Telegram y de fuera del bot).
// Rentable = su cifra va en positivo. El primer clic pide confirmación (5 s) con cuántas son y cuánto van; el
// servidor vuelve a mirar cuáles son justo antes de cerrar.
const CLOSE_GROUPS = {
  all: { name: "Todas", what: "todas las operaciones" },
  profit: { name: "Rentables", what: "las operaciones rentables (van en positivo)" },
  loss: { name: "No rentables", what: "las operaciones no rentables (en negativo o en 0)" },
};
// Un doble clic no cierra: el clic que confirma tiene que llegar al menos 400 ms después del que pidió confirmación.
const CLOSE_CONFIRM_MIN_MS = 400;
const closeTrades = { busy: null, noteTimer: 0, armedAt: 0 };
// La confirmación es de ese símbolo y de ese desplegable abierto: si cambias de símbolo o lo cierras, hay que
// volver a pedirla.
const closeTradesKey = (which) => `close-trades:${which}:${state.symbolKey}`;
const closeTradesArmed = (which) => $("close-trades").open && ui.armed === closeTradesKey(which) && Date.now() < ui.armedUntil;

function disarmCloseTrades() {
  if (!ui.armed?.startsWith("close-trades:")) return;
  ui.armed = null;
  renderSignals();
}

// La ganancia de cada operación abierta de la lista, la que muestra su tarjeta.
function openTradeProfits() {
  const bot = state.signals.filter((s) => s.status === "accepted" && s.ticket && !s.outcome).map((s) => s.live_pnl);
  const outside = state.positions.map((p) => p.profit);
  const telegram = state.symbolKey === state.mainSymbol
    ? (state.telegram?.items ?? []).filter((item) => item.status === "open").map((item) => item.live_pnl) : [];
  return [...bot, ...outside, ...telegram].map((value) => value ?? 0);
}

function closeGroup(which) {
  const values = openTradeProfits().filter((value) => which === "all" || (value > 0) === (which === "profit"));
  return { count: values.length, pnl: values.reduce((sum, value) => sum + value, 0) };
}

function renderCloseTrades() {
  const symbol = state.symbolKey ?? "este símbolo";
  $("close-trades-title").textContent = `Cerrar a mercado las de ${symbol}`;
  for (const button of $("close-trades").querySelectorAll("button[data-which]")) {
    const which = button.dataset.which;
    const { count, pnl } = closeGroup(which);
    const busy = closeTrades.busy === which;
    const armed = !busy && count > 0 && closeTradesArmed(which);
    button.classList.toggle("armed", armed);
    button.classList.toggle("busy", busy);
    button.disabled = closeTrades.busy !== null || !count;
    button.querySelector(".close-name").textContent = busy ? "Cerrando…" : armed ? "Confirmar cierre" : CLOSE_GROUPS[which].name;
    const figure = button.querySelector(".close-figure");
    figure.textContent = count ? `${count} · ${signedAmount.format(pnl)}` : "ninguna";
    figure.className = `close-figure${count && pnl > 0 ? " gain" : count && pnl < 0 ? " loss" : ""}`;
    const amount = count ? `: ${count} (${signedAmount.format(pnl)})` : ": no hay ninguna";
    button.title = armed ? `Clic otra vez para cerrar ya ${CLOSE_GROUPS[which].what} de ${symbol}${amount}`
      : `Cerrar ya a mercado ${CLOSE_GROUPS[which].what} de ${symbol}${amount}`;
  }
}

function showCloseTradesNote(message, error = false) {
  const note = $("close-trades-note");
  clearTimeout(closeTrades.noteTimer);
  note.hidden = !message;
  note.textContent = message ?? "";
  note.classList.toggle("error", error);
  if (message && !error) closeTrades.noteTimer = setTimeout(() => showCloseTradesNote(null), 12000);
}

function closeTradesSummary(body, which, symbol) {
  const parts = [];
  if (body.closed) {
    parts.push(body.closed === 1 ? `Se cerró 1 operación de ${symbol}: ${signedAmount.format(body.pnl)}.`
      : `Se cerraron ${body.closed} operaciones de ${symbol}: ${signedAmount.format(body.pnl)}.`);
  } else if (!body.errors.length && !body.gone) {
    parts.push(`No había ${which === "all" ? "operaciones abiertas" : `operaciones ${CLOSE_GROUPS[which].name.toLowerCase()}`} en ${symbol}.`);
  }
  if (body.gone) parts.push(body.gone === 1 ? "1 ya se había cerrado (tocó su SL o TP)." : `${body.gone} ya se habían cerrado (tocaron su SL o TP).`);
  for (const { tickets, message } of body.errors) {
    parts.push(`No se ${tickets.length === 1 ? "pudo" : "pudieron"} cerrar ${tickets.map((t) => `#${t}`).join(", ")}: ${message}`);
  }
  return parts.join(" ");
}

async function runCloseTrades(which) {
  ui.armed = null;
  closeTrades.busy = which;
  showCloseTradesNote(null);
  renderCloseTrades();
  const symbol = state.symbolKey;
  try {
    const res = await fetch(`/api/close-trades${symbolQuery()}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ which }),
    });
    const body = await res.json().catch(() => ({}));
    if (res.status === 404 && body.detail === "Not Found") {
      throw new Error("Reinicia el programa para usar «Cerrar» (el servidor es de una versión anterior).");
    }
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "No se pudieron cerrar");
    if (symbol === state.symbolKey) {  // si cambiaste de símbolo, las listas llegan por el stream
      state.signals = body.signals;
      state.positions = body.positions.map(asPositionItem);
    }
    if (body.telegram) renderTelegramAgent(state.telegram = body.telegram);
    $("close-trades").open = false;
    showCloseTradesNote(closeTradesSummary(body, which, symbol), body.errors.length > 0);
  } catch (error) {
    showCloseTradesNote(error.message === "Failed to fetch" ? "El servidor no responde" : error.message, true);
  } finally {
    closeTrades.busy = null;
    renderSignals();
  }
}

$("close-trades").addEventListener("click", (event) => {
  if (event.target.closest("summary")) {  // abrir o cerrar el desplegable: empieza siempre sin confirmación
    disarmCloseTrades();
    return;
  }
  const button = event.target.closest("button[data-which]");
  if (!button || button.disabled) return;
  const which = button.dataset.which;
  if (closeTradesArmed(which)) {
    if (Date.now() - closeTrades.armedAt >= CLOSE_CONFIRM_MIN_MS) runCloseTrades(which);
    return;
  }
  const key = closeTradesKey(which);
  ui.armed = key;
  ui.armedUntil = Date.now() + CONFIRM_MS;
  closeTrades.armedAt = Date.now();
  renderSignals();
  setTimeout(() => { if (ui.armed === key && Date.now() >= ui.armedUntil) { ui.armed = null; renderSignals(); } },
    CONFIRM_MS + 50);
});
// Por si se cierra de otra forma (p. ej. al terminar de cerrar): se olvida la confirmación pendiente.
$("close-trades").addEventListener("toggle", () => {
  if (!$("close-trades").open) disarmCloseTrades();
});
dismissable($("close-trades"), disarmCloseTrades);

function toggleSelected(id) {
  state.selected = state.selected === id ? null : id;
  renderSignals();
  if (state.selected) revealTrade(state.selected);
}

// Si el trade elegido no está en pantalla, desplaza la gráfica hasta su vela de inicio.
function revealTrade(id) {
  const signal = drawings.get(id)?.primitive.signal;
  const range = chart.timeScale().getVisibleLogicalRange();
  if (!signal || !range || !barTimes.length) return;
  const span = boxSpan(signal);
  const index = Math.max(0, Math.round(timeToLogical(span.start)));
  const bars = Math.max(1, timeToLogical(span.end) - timeToLogical(span.start));
  if (index >= range.from && index + bars <= range.to) return;  // ya se ve entero
  const width = range.to - range.from;
  if (index > barTimes.length - width * 0.7) {
    chart.timeScale().scrollToRealTime();
  } else {
    chart.timeScale().setVisibleLogicalRange({ from: index - width * 0.3, to: index + width * 0.7 });
  }
}

$("signals-list").addEventListener("click", (event) => {
  if (event.target.closest("button")) return;
  const card = event.target.closest(".signal.selectable");
  if (card) toggleSelected(card.dataset.id);
});
$("signals-list").addEventListener("keydown", (event) => {
  if ((event.key === "Enter" || event.key === " ") && event.target.matches(".signal.selectable")) {
    event.preventDefault();
    toggleSelected(event.target.dataset.id);
  }
});

// ---------- Menú y historial de la cuenta ----------

const VIEW_KEY = "dashboard.view";
const HISTORY_REFRESH_MS = 10000;
// Hora del servidor del broker, como en MetaTrader; el año solo si no es el actual.
const historyFormats = {
  thisYear: new Intl.DateTimeFormat("es", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }),
  other: new Intl.DateTimeFormat("es", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }),
};
const historyTime = {
  format: (date) => (date.getUTCFullYear() === new Date().getUTCFullYear() ? historyFormats.thisYear : historyFormats.other).format(date),
};
// Opción «Hora: Local (CDMX)» del historial: la hora real de la operación (la calcula el servidor) en Ciudad de México.
const CDMX_TZ = "America/Mexico_City";
const cdmxFormats = {
  thisYear: new Intl.DateTimeFormat("es", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: CDMX_TZ }),
  other: new Intl.DateTimeFormat("es", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: CDMX_TZ }),
  year: new Intl.DateTimeFormat("es", { year: "numeric", timeZone: CDMX_TZ }),
};
const cdmxTime = (date) => (cdmxFormats.year.format(date) === cdmxFormats.year.format(new Date())
  ? cdmxFormats.thisYear : cdmxFormats.other).format(date);

// Apertura o cierre en la hora elegida: la del servidor (como en MetaTrader) o la local de Ciudad de México.
function historyClockText(serverSeconds, utcSeconds) {
  if (!serverSeconds) return "—";
  if (historyFilters.clock === "local" && utcSeconds) return cdmxTime(new Date(utcSeconds * 1000));
  return historyTime.format(new Date(serverSeconds * 1000));
}
const OPENED_BY = {
  ...AGENT_NAMES,  // «Pullback · RSI · Ruptura», solo en el filtro (ver isPatternsTrade)
  app: "Aplicación",
  mobile: "Manual · celular",
  desktop: "Manual · MetaTrader escritorio",
  web: "Manual · web",
  program: "Otro programa",
};
const CLOSED_BY = {
  tp: "TP alcanzado", sl: "SL alcanzado", stopout: "Stop out (margen)", app: "Aplicación (Cerrar)",
  telegram: AGENT_NAMES.telegram, mobile: "Manual · celular", desktop: "Manual · MetaTrader escritorio",
  web: "Manual · web", program: "Otro programa",
};
// «Pullback · RSI · Ruptura» no abre nada por sí mismo: sus operaciones son las de sus tres patrones, las abrieras tú
// (Aplicación) o «Ejecutar solas». Las de «Order Blocks + FVG» son las que abrió él y las de OB/FVG que abrió «Ejecutar
// solas». En el filtro «Abierta por» del historial y en Análisis se juntan así.
const isPatternsTrade = (r) => PATTERN_SETUPS.includes(r.strategy) && (r.opened_by === "app" || r.opened_by === "auto");
const isZonesTrade = (r) => r.opened_by === "zones" || (r.opened_by === "auto" && ZONE_SETUPS.includes(r.strategy));
// Los agentes salen siempre en «Abierta por» (aunque aún no tengan operaciones); los demás orígenes, si hay.
const HISTORY_AGENTS = ["patterns", "telegram", "zones", "auto"];
const openedMatches = (r, opened) => (opened === "patterns" ? isPatternsTrade(r) : opened === "zones" ? isZonesTrade(r)
  : r.opened_by === opened);
let historyTimer = null;

function setView(view) {
  document.body.dataset.view = view;
  localStorage.setItem(VIEW_KEY, view);
  for (const button of $("views").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.view === view));
  }
  clearInterval(historyTimer);
  if (view === "history") {
    loadHistory();
    historyTimer = setInterval(loadHistory, HISTORY_REFRESH_MS);
  }
  if (view === "analysis") {
    loadAnalysis();
    historyTimer = setInterval(loadAnalysis, HISTORY_REFRESH_MS);
  }
}

$("views").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-view]");
  if (button) setView(button.dataset.view);
});
$("history-refresh").addEventListener("click", () => loadHistory());

async function loadHistory() {
  const button = $("history-refresh");
  button.disabled = true;
  button.classList.add("spinning");
  try {
    const res = await fetch("/api/history");
    const body = await res.json();
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "No se pudo leer el historial");
    renderHistory(body);
  } catch (error) {
    $("history-note").textContent = error.message === "Failed to fetch" ? "El servidor no responde" : error.message;
  } finally {
    button.disabled = false;
    button.classList.remove("spinning");
  }
}

function whoCell(label, detail) {
  const cell = el("td", "who", label);
  if (detail) cell.append(el("small", null, detail));
  return cell;
}

// Filtros: periodo (por la hora de cierre; las abiertas salen siempre), quién la abrió, quién la cerró e
// instrumento. Se recuerdan en el navegador. Se filtra aquí: el servidor manda el historial entero.
const HISTORY_FILTERS_KEY = "dashboard.historyFilters";
const PERIOD_SECONDS = { day: 86400, week: 7 * 86400 };
const PERIOD_TEXT = { day: " de las últimas 24 horas", week: " de los últimos 7 días", all: "" };
const historyFilters = (() => {
  const defaults = { period: "all", opened: "", closed: "", symbol: "", clock: "server" };
  try {
    const saved = JSON.parse(localStorage.getItem(HISTORY_FILTERS_KEY) || "{}");
    return { ...defaults, ...saved, period: saved.period in PERIOD_TEXT ? saved.period : "all",
      clock: saved.clock === "local" ? "local" : "server" };
  } catch {
    return defaults;
  }
})();
let historyData = null;  // la última respuesta de /api/history

function setHistoryFilter(key, value) {
  historyFilters[key] = value;
  localStorage.setItem(HISTORY_FILTERS_KEY, JSON.stringify(historyFilters));
  if (historyData) renderHistoryRows();
}

// Opciones con lo que hay en el historial; solo se rehacen si cambian (así no se cierra un desplegable abierto
// cada vez que se actualiza). Si lo elegido ya no está, vuelve a «cualquiera».
function fillFilter(select, anyLabel, options, key) {
  const entries = [...options.entries()].sort((a, b) => a[1].localeCompare(b[1], "es"));
  if (historyFilters[key] && !options.has(historyFilters[key])) historyFilters[key] = "";
  const signature = entries.map(([value, label]) => `${value}=${label}`).join("|");
  if (select.dataset.options !== signature) {
    select.dataset.options = signature;
    select.replaceChildren(new Option(anyLabel, ""), ...entries.map(([value, label]) => new Option(label, value)));
  }
  select.value = historyFilters[key];
}

function renderHistoryFilters() {
  const { rows, symbols } = historyData;
  const opened = new Map([...HISTORY_AGENTS.map((key) => [key, OPENED_BY[key]]),
    ...rows.map((r) => [r.opened_by, OPENED_BY[r.opened_by] ?? r.opened_by])]);
  const closed = new Map(rows.filter((r) => !r.open && r.closed_by).map((r) => [r.closed_by, CLOSED_BY[r.closed_by] ?? r.closed_by]));
  if (rows.some((r) => r.open)) closed.set("open", "Sigue abierta");
  fillFilter($("history-opened"), "Cualquiera", opened, "opened");
  fillFilter($("history-closed"), "Cualquiera", closed, "closed");
  fillFilter($("history-symbol"), "Todos", new Map(rows.map((r) => [r.symbol, symbols?.[r.symbol] ?? r.symbol])), "symbol");
  for (const button of $("history-period").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.period === historyFilters.period));
  }
  for (const button of $("history-clock").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.clock === historyFilters.clock));
  }
}

function filteredHistory() {
  const { rows, now = Math.floor(Date.now() / 1000) } = historyData;
  const span = PERIOD_SECONDS[historyFilters.period];
  const f = historyFilters;
  return rows.filter((r) => (!span || r.open || r.close_time >= now - span)
    && (!f.opened || openedMatches(r, f.opened))
    && (!f.closed || (f.closed === "open" ? r.open : !r.open && r.closed_by === f.closed))
    && (!f.symbol || r.symbol === f.symbol));
}

$("history-period").addEventListener("click", (event) => {
  const period = event.target.closest("button")?.dataset.period;
  if (period) setHistoryFilter("period", period);
});
$("history-clock").addEventListener("click", (event) => {
  const clock = event.target.closest("button")?.dataset.clock;
  if (clock) setHistoryFilter("clock", clock);
});
for (const [id, key] of [["history-opened", "opened"], ["history-closed", "closed"], ["history-symbol", "symbol"]]) {
  $(id).addEventListener("change", (event) => setHistoryFilter(key, event.target.value));
}

function renderHistory(data) {
  historyData = data;
  renderHistoryRows();
}

// «Columnas»: las que desmarques dejan de verse (cabecera y celdas, por su clase col-…). Se recuerda en el
// navegador. Siempre queda al menos una aparte de Símbolo (que además solo sale con varios instrumentos).
const HISTORY_COLUMNS = [  // en el orden de la tabla
  ["open", "Apertura"], ["symbol", "Símbolo"], ["side", "Tipo"], ["volume", "Lotes"], ["entry", "Entrada"],
  ["sl", "SL"], ["tp", "TP"], ["close", "Cierre"], ["exit", "Precio cierre"], ["profit", "Resultado"],
  ["prob", "Prob."], ["opened", "Abierta por"], ["closed", "Cerrada por"],
];
const HISTORY_COLUMNS_KEY = "dashboard.historyColumns";
const hiddenColumns = (() => {
  try {
    const saved = JSON.parse(localStorage.getItem(HISTORY_COLUMNS_KEY));
    if (Array.isArray(saved)) return new Set(saved.filter((key) => HISTORY_COLUMNS.some(([k]) => k === key)));
  } catch { /* sin almacenamiento o valor dañado: se ven todas */ }
  return new Set();
})();

function applyHistoryColumns() {
  $("history-columns-style").textContent = [...hiddenColumns].map((key) => `.history-table .col-${key} { display: none; }`).join("\n");
  const boxes = [...$("history-columns-list").querySelectorAll("input")];
  for (const box of boxes) box.checked = !hiddenColumns.has(box.dataset.col);
  const shown = boxes.filter((box) => box.checked && box.dataset.col !== "symbol");
  for (const box of boxes) {
    box.disabled = shown.length === 1 && box === shown[0];
    box.parentElement.title = box.disabled ? "Debe verse al menos una columna" : "";
  }
  const count = hiddenColumns.size;
  $("history-columns-count").textContent = count ? `· ${count} oculta${count > 1 ? "s" : ""}` : "";
  $("history-columns-all").disabled = !count;
}

function saveHistoryColumns() {
  try {
    localStorage.setItem(HISTORY_COLUMNS_KEY, JSON.stringify([...hiddenColumns]));
  } catch { /* sin almacenamiento: vale hasta recargar */ }
  applyHistoryColumns();
}

$("history-columns-list").append(...HISTORY_COLUMNS.map(([key, label]) => {
  const item = el("label");
  const box = el("input");
  box.type = "checkbox";
  box.dataset.col = key;
  item.append(box, label);
  if (key === "symbol") item.append(el("small", null, "solo con varios instrumentos"));
  return item;
}));
$("history-columns-list").addEventListener("change", (event) => {
  const key = event.target.dataset.col;
  if (!key) return;
  if (event.target.checked) hiddenColumns.delete(key); else hiddenColumns.add(key);
  saveHistoryColumns();
});
$("history-columns-all").addEventListener("click", () => {
  hiddenColumns.clear();
  saveHistoryColumns();
});
dismissable($("history-columns"));
applyHistoryColumns();

function renderHistoryRows() {
  renderHistoryFilters();
  const { currency, digits } = historyData;
  const all = historyData.rows;
  const rows = filteredHistory();
  const price = (value, symbol) => !value ? "—" : digits?.[symbol] !== undefined ? value.toFixed(digits[symbol]) : String(+value.toFixed(5));
  const money = (value) => `${signedAmount.format(value)} ${currency}`;
  const symbols = new Set(rows.map((r) => r.symbol));
  document.querySelector(".history-table").classList.toggle("multi-symbol", symbols.size > 1);

  const body = $("history-body");
  // Se rehace cada 10 s: si tenías una fila con el foco (teclado), se le devuelve.
  const focused = document.activeElement?.closest?.("#history-body tr")?.dataset.position;
  body.replaceChildren();
  for (const row of rows) {
    const tr = el("tr", row.open ? "open" : null);
    // Clic (o Enter) en la fila: la operación se ve a la derecha, en la gráfica (showTrade).
    tr.dataset.position = row.position;
    tr.tabIndex = 0;
    if (String(row.position) === String(trade.key)) {
      tr.classList.add("selected");
      tr.setAttribute("aria-current", "true");
    }
    const isBuy = row.side === "buy";
    const side = el("td");
    side.append(el("span", `arrow ${isBuy ? "long" : "short"}`, isBuy ? "▲ " : "▼ "), isBuy ? "Compra" : "Venta");
    const levels = [row.sl, row.tp].map((value) => {
      const cell = el("td", "num", price(value, row.symbol));
      if (value && row.sl_tp_from === "open") cell.title = "SL/TP con los que se abrió (MetaTrader no da los del cierre)";
      return cell;
    });
    const opened = OPENED_BY[row.opened_by] ?? row.opened_by;
    const openedDetail = row.detail ?? (row.opened_by === "program" ? `magic ${row.magic}${row.comment ? ` · ${row.comment}` : ""}` : null);
    const closed = row.open ? el("td") : whoCell(CLOSED_BY[row.closed_by] ?? row.closed_by ?? "—");
    if (row.open) closed.append(el("span", "badge-open", "Abierta"));
    tr.append(
      el("td", null, historyClockText(row.open_time, row.open_utc)),
      el("td", "col-symbol", row.symbol),
      side,
      el("td", "num", row.volume.toFixed(2)),
      el("td", "num", price(row.entry, row.symbol)),
      ...levels,
      el("td", row.open ? "muted" : null, historyClockText(row.close_time, row.close_utc)),
      el("td", "num", price(row.exit, row.symbol)),
      el("td", `num ${row.profit > 0 ? "gain" : row.profit < 0 ? "loss" : ""}`, money(row.profit)),
      oddsCell(row),
      whoCell(opened, openedDetail),
      closed,
    );
    // Cada celda lleva la clase de su columna (col-sl, col-prob…): así se ocultan las que elijas en «Columnas».
    [...tr.children].forEach((cell, i) => cell.classList.add(`col-${HISTORY_COLUMNS[i][0]}`));
    body.append(tr);
  }
  if (focused) body.querySelector(`tr[data-position="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
  refreshTrade();

  const closedRows = rows.filter((r) => !r.open);
  const won = closedRows.filter((r) => r.profit > 0).length;
  const total = closedRows.reduce((sum, r) => sum + r.profit, 0);
  const openCount = rows.length - closedRows.length;
  $("history-summary").textContent = closedRows.length
    ? `${closedRows.length} ${closedRows.length === 1 ? "operación" : "operaciones"} · ${plural(won, "ganada")}`
      + ` · ${plural(closedRows.length - won, "perdida")} · ${money(total)}`
    : "";
  $("history-summary").className = `history-summary ${total > 0 ? "gain" : total < 0 ? "loss" : ""}`;
  const filtered = rows.length !== all.length;
  const what = filtered ? `${rows.length} ${rows.length === 1 ? "operación" : "operaciones"} de ${all.length}`
    + PERIOD_TEXT[historyFilters.period] : "Todas las operaciones de la cuenta";
  $("history-note").textContent = !all.length ? "Tu cuenta aún no tiene operaciones."
    : !rows.length ? "Ninguna operación con estos filtros."
    : `${what}${openCount ? `, incluidas ${openCount} abierta${openCount > 1 ? "s" : ""}` : ""}. `
      + oddsSummary(closedRows)
      + (historyFilters.clock === "local" ? "Horas de Ciudad de México (hora local). " : "Horas del servidor de Vantage. ")
      + "El resultado incluye comisión y swap. Se actualiza cada 10 s. Haz clic en una operación para verla en la gráfica.";
}

// Probabilidad de éxito al abrir (y, en las abiertas, la de ahora). Ver trade_odds.py.
const ODDS_HISTORY_BASIS = {
  estrategia: "según lo que acertó su estrategia en el historial",
  telegram: "según lo que acertaron las señales de Telegram",
  distancias: "solo por la distancia al SL y al TP",
};

function oddsCell(row) {
  const cell = el("td", "num", pctText(row.prob_open));
  const parts = [];
  if (row.prob_open !== null && row.prob_open !== undefined) {
    parts.push(`Al abrir: ${pctText(row.prob_open)} de llegar a TP1 antes que al SL, ${ODDS_HISTORY_BASIS[row.prob_basis] ?? ""}.`);
  }
  if (row.open && row.prob_live !== null && row.prob_live !== undefined) {
    const target = row.prob_target ? `TP${row.prob_target}` : "TP";
    cell.append(el("small", null, `ahora ${pctText(row.prob_live)}`));
    parts.push(`Ahora: ${pctText(row.prob_live)} de llegar a ${target} antes que al SL.`);
  }
  cell.title = parts.join("\n") || "Sin probabilidad: se abrió sin SL o TP, o antes de que se apuntara";
  return cell;
}

// ¿Acierta la probabilidad? La media al abrir frente a cuántas ganaron, en las cerradas que la tienen.
function oddsSummary(closedRows) {
  const withOdds = closedRows.filter((r) => r.prob_open !== null && r.prob_open !== undefined);
  if (!withOdds.length) return "";
  const average = withOdds.reduce((sum, r) => sum + r.prob_open, 0) / withOdds.length;
  const won = withOdds.filter((r) => r.profit > 0).length / withOdds.length;
  return `Probabilidad media al abrir: ${pctText(average)}; ganaron el ${pctText(won)}`
    + ` (${withOdds.length} cerrada${withOdds.length === 1 ? "" : "s"} con probabilidad). `;
}

// ---------- Gráfica de una operación del historial ----------
// Clic (o Enter) en una fila: a la derecha, sus velas desde un poco antes de abrirla hasta un poco después de
// cerrarla, con la posición dibujada como en la gráfica principal: zona de beneficio (entrada→TP) y de riesgo
// (entrada→SL) desde que se abrió hasta que se cerró, y una línea punteada de la entrada al cierre. El recuadro usa
// el SL/TP con los que se abrió; si luego se movieron, los finales van en línea discontinua. Las velas llegan de
// /api/trade-bars en la temporalidad que le quede según lo que duró (o la que elijas arriba de la gráfica).
const TRADE_TIMEFRAMES = ["M1", "M5", "M15", "M30", "H1", "H4"];
const TRADE_TF_SECONDS = { M1: 60, M5: 300, M15: 900, M30: 1800, H1: 3600, H4: 14400 };
const TRADE_CACHE_SIZE = 50;
const trade = {
  key: null,        // número de posición de la operación elegida (null = ninguna)
  row: null,        // su fila de /api/history (se actualiza con el historial)
  offset: null,     // segundos que el servidor va por delante de UTC en esa operación (hora local de CDMX)
  tf: null,         // temporalidad elegida a mano (null = la elige el servidor)
  data: null,       // lo dibujado: respuesta de /api/trade-bars
  view: null,       // niveles y horas que se dibujan (buildTradeView)
  levels: [],       // precios que deben verse siempre (la escala de precios se amplía para que quepan)
  drawn: null,      // operación y temporalidad dibujadas: mientras no cambien, no se reencuadra
  clock: null,      // hora con la que se dibujó el eje (servidor / local)
  request: 0,       // número de la última petición: las respuestas viejas se descartan
  cache: new Map(), // las cerradas no cambian: sus velas se guardan
  chart: null, candles: null, layer: null, lines: [],
};

const tradeDigits = (row) => historyData?.digits?.[row.symbol];
const tradeSymbol = (row) => historyData?.symbols?.[row.symbol] ?? row.symbol;
function tradePrice(value, row = trade.row) {
  const digits = tradeDigits(row);
  return digits !== undefined ? Number(value).toFixed(digits) : String(+Number(value).toFixed(5));
}

function tradeDuration(seconds) {
  const minutes = Math.max(0, Math.round(seconds / 60));
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ${minutes % 60} min`;
  return `${Math.floor(hours / 24)} d ${hours % 24} h`;
}

// Hora del eje y de la cruz: la del servidor (como MetaTrader) o la de Ciudad de México, según «Hora» del historial.
const tradeTimeFormats = Object.fromEntries([["server", "UTC"], ["local", CDMX_TZ]].map(([key, timeZone]) => [key, {
  time: new Intl.DateTimeFormat("es", { hour: "2-digit", minute: "2-digit", timeZone }),
  day: new Intl.DateTimeFormat("es", { day: "numeric", month: "short", timeZone }),
  month: new Intl.DateTimeFormat("es", { month: "short", year: "numeric", timeZone }),
  full: new Intl.DateTimeFormat("es", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone }),
}]));
const tradeLocalClock = () => historyFilters.clock === "local" && trade.offset !== null;

function tradeClock(time) {  // `time`: hora del servidor (la de las velas)
  const local = tradeLocalClock();
  return { date: new Date((local ? time - trade.offset : time) * 1000), formats: tradeTimeFormats[local ? "local" : "server"] };
}

function tradeTickMark(time, type) {  // type: 0 año, 1 mes, 2 día, 3 hora
  const { date, formats } = tradeClock(time);
  return type <= 1 ? formats.month.format(date) : type === 2 ? formats.day.format(date) : formats.time.format(date);
}

function tradeCrosshairTime(time) {
  const { date, formats } = tradeClock(time);
  return formats.full.format(date);
}

// Posición lógica (fraccionaria) de una hora en las velas cargadas: dentro de una vela, la parte que ya pasó.
function tradeLogical(time) {
  const bars = trade.data.bars;
  const n = bars.length;
  const step = TRADE_TF_SECONDS[trade.data.timeframe];
  if (time <= bars[0].time) return (time - bars[0].time) / step;
  if (time >= bars[n - 1].time) return n - 1 + (time - bars[n - 1].time) / step;
  let lo = 0;
  let hi = n - 1;
  while (lo < hi) {  // última vela que no empieza después de `time`
    const mid = (lo + hi + 1) >> 1;
    if (bars[mid].time <= time) lo = mid; else hi = mid - 1;
  }
  return lo + Math.min((time - bars[lo].time) / step, 1);
}

// La posición: zonas de beneficio y riesgo por debajo de las velas; la línea de la entrada al cierre y sus dos
// puntos, por encima.
class TradeLayer {
  constructor() {
    this.view = null;
    this.coords = null;
    this.colors = {};
    const make = (zOrder, draw) => ({ zOrder: () => zOrder, renderer: () => ({ draw }), update: () => this.update() });
    this.views = [make("bottom", (target) => this.drawZones(target)), make("top", (target) => this.drawPath(target))];
  }

  setColors() {
    this.colors = {
      profit: hexToRgba(cssVar("--up"), 0.16), risk: hexToRgba(cssVar("--down"), 0.16),
      up: cssVar("--up"), down: cssVar("--down"), entry: cssVar("--text-secondary"),
      path: cssVar("--text-primary"), even: cssVar("--text-secondary"), surface: cssVar("--surface-1"),
    };
    this.requestUpdate?.();
  }

  set(view) {
    this.view = view;
    this.requestUpdate?.();
  }

  attached({ chart, series, requestUpdate }) {
    this.chart = chart;
    this.series = series;
    this.requestUpdate = requestUpdate;
    requestUpdate();
  }

  detached() {
    this.chart = this.series = this.requestUpdate = null;
  }

  paneViews() {
    return this.views;
  }

  updateAllViews() {
    this.update();
  }

  update() {
    this.coords = null;
    const v = this.view;
    if (!this.chart || !v || !trade.data?.bars.length) return;
    const timeScale = this.chart.timeScale();
    const x0 = timeScale.logicalToCoordinate(0);
    const x1 = timeScale.logicalToCoordinate(1);
    if (x0 === null || x1 === null) return;
    const x = (time) => x0 + (tradeLogical(time) - 0.5) * (x1 - x0);
    const y = (price) => (price ? this.series.priceToCoordinate(price) : null);
    const start = x(v.open);
    this.coords = {
      x1: start, x2: Math.max(x(v.close), start + 2), entry: y(v.entry), exit: y(v.exit),
      sl: y(v.boxSl), tp: y(v.boxTp), finalSl: y(v.finalSl), finalTp: y(v.finalTp), tps: v.tps.map((tp) => y(tp.price)),
    };
  }

  drawZones(target) {
    const c = this.coords;
    if (!c || c.entry === null) return;
    target.useBitmapCoordinateSpace(({ context, horizontalPixelRatio: h, verticalPixelRatio: v }) => {
      const left = Math.round(c.x1 * h);
      const width = Math.max(2, Math.round(c.x2 * h) - left);
      const zone = (to, color) => {
        if (to === null) return;
        const top = Math.round(Math.min(c.entry, to) * v);
        context.fillStyle = color;
        context.fillRect(left, top, width, Math.max(1, Math.round(Math.abs(to - c.entry) * v)));
      };
      zone(c.tp, this.colors.profit);
      zone(c.sl, this.colors.risk);
      const line = (y, color, dashed) => {
        if (y === null) return;
        const thickness = Math.max(1, Math.round(v));
        const top = Math.round(y * v) - Math.floor(thickness / 2);
        context.fillStyle = color;
        if (!dashed) {
          context.fillRect(left, top, width, thickness);
          return;
        }
        const dash = Math.round(4 * h);
        for (let x = left; x < left + width; x += dash * 2) context.fillRect(x, top, Math.min(dash, left + width - x), thickness);
      };
      line(c.entry, this.colors.entry, false);
      for (const y of c.tps) line(y, this.colors.up, true);  // TP1, TP2 de la escalera
      line(c.finalTp, this.colors.up, true);                 // SL/TP movidos después de abrir
      line(c.finalSl, this.colors.down, true);
    });
  }

  drawPath(target) {
    const c = this.coords;
    const v = this.view;
    if (!c || c.entry === null) return;
    target.useMediaCoordinateSpace(({ context }) => {
      if (c.exit !== null) {
        context.save();
        context.globalAlpha = 0.7;
        context.strokeStyle = this.colors.path;
        context.lineWidth = 1.5;
        context.setLineDash([5, 4]);
        context.beginPath();
        context.moveTo(c.x1, c.entry);
        context.lineTo(c.x2, c.exit);
        context.stroke();
        context.restore();
      }
      // Punto de 4 px con un aro del color del fondo (se distingue sobre las velas). El del cierre lleva el color del
      // resultado; si sigue abierta, es un aro (el precio de ahora).
      const dot = (x, y, color, hollow) => {
        context.beginPath();
        context.arc(x, y, 6, 0, 2 * Math.PI);
        context.fillStyle = this.colors.surface;
        context.fill();
        context.beginPath();
        context.arc(x, y, hollow ? 3.25 : 4, 0, 2 * Math.PI);
        if (hollow) {
          context.lineWidth = 1.5;
          context.strokeStyle = color;
          context.stroke();
        } else {
          context.fillStyle = color;
          context.fill();
        }
      };
      dot(c.x1, c.entry, this.colors.path, false);
      if (c.exit !== null) {
        const color = v.isOpen ? this.colors.path : v.result > 0 ? this.colors.up : v.result < 0 ? this.colors.down : this.colors.even;
        dot(c.x2, c.exit, color, v.isOpen);
      }
    });
  }
}

// Niveles y horas de la operación para dibujarla. Con `data` (las velas): si sigue abierta, hasta la última vela.
function buildTradeView(row, data) {
  const eps = 10 ** -(tradeDigits(row) ?? 5) / 2;
  const same = (a, b) => Boolean(a && b) && Math.abs(a - b) < eps;
  const boxSl = row.sl_open || row.sl || 0;
  const boxTp = row.tp_open || row.tp || 0;
  const ladder = (row.tps ?? []).map((price, i) => ({ price, n: i + 1 }));
  const last = data?.bars.at(-1);
  const step = data ? TRADE_TF_SECONDS[data.timeframe] : 0;
  return {
    eps,
    open: row.open_time,
    close: row.open ? (last ? Math.min(data.now ?? last.time + step, last.time + step) : row.open_time) : row.close_time,
    entry: row.entry,
    exit: row.open ? (last?.close ?? null) : row.exit,
    isOpen: row.open,
    result: row.profit,
    boxSl,
    boxTp,
    boxTpN: ladder.find((tp) => same(tp.price, boxTp))?.n ?? null,
    tps: ladder.filter((tp) => !same(tp.price, boxTp)),
    finalSl: row.sl && !same(row.sl, boxSl) ? row.sl : 0,
    finalTp: row.tp && !same(row.tp, boxTp) && !ladder.some((tp) => same(tp.price, row.tp)) ? row.tp : 0,
  };
}

function ensureTradeChart() {
  if (trade.chart) return;
  trade.chart = LWC.createChart($("trade-chart"), {
    autoSize: true,
    crosshair: { mode: LWC.CrosshairMode.Normal },
    // Al cambiar el tamaño (ventana, pantalla estrecha) se sigue viendo la operación entera.
    timeScale: { timeVisible: true, secondsVisible: false, rightOffset: 3, lockVisibleTimeRangeOnResize: true,
                 tickMarkFormatter: tradeTickMark },
    localization: { timeFormatter: tradeCrosshairTime },
    layout: { fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif' },
  });
  trade.candles = trade.chart.addSeries(LWC.CandlestickSeries, {
    borderVisible: false,
    priceLineVisible: false,
    lastValueVisible: false,
    // La escala de precios también abarca la entrada, el SL, el TP y el cierre aunque las velas no lleguen.
    autoscaleInfoProvider: (original) => {
      const range = original();
      if (!range || !trade.levels.length) return range;
      return { ...range, priceRange: {
        minValue: Math.min(range.priceRange.minValue, ...trade.levels),
        maxValue: Math.max(range.priceRange.maxValue, ...trade.levels),
      } };
    },
  });
  trade.layer = new TradeLayer();
  trade.candles.attachPrimitive(trade.layer);
  trade.chart.subscribeCrosshairMove((param) => renderTradeLegend(param.time ? param.seriesData.get(trade.candles) : null));
  applyTradeTheme();
}

function applyTradeTheme() {
  if (!trade.chart) return;
  trade.chart.applyOptions({
    layout: { background: { type: LWC.ColorType.Solid, color: cssVar("--surface-1") }, textColor: cssVar("--text-secondary") },
    grid: { vertLines: { color: cssVar("--grid") }, horzLines: { color: cssVar("--grid") } },
    rightPriceScale: { borderColor: cssVar("--axis") },
    timeScale: { borderColor: cssVar("--axis") },
  });
  trade.candles.applyOptions({
    upColor: cssVar("--up"), downColor: cssVar("--down"), wickUpColor: cssVar("--up"), wickDownColor: cssVar("--down"),
  });
  trade.layer.setColors();
  drawTradeLines();
}

window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTradeTheme);

// Etiquetas en el eje de precios (sin línea: el recuadro ya la marca). Las que caen en el mismo precio van juntas
// («SL final · Cierre»).
function drawTradeLines() {
  for (const line of trade.lines) trade.candles.removePriceLine(line);
  trade.lines = [];
  const v = trade.view;
  if (!v || !trade.data?.bars.length) return;
  const items = [];
  const add = (price, color, title) => { if (price) items.push({ price, color, title }); };
  const up = cssVar("--up");
  const down = cssVar("--down");
  const ink = cssVar("--text-primary");
  add(v.entry, ink, "Entrada");
  add(v.boxTp, up, v.boxTpN ? `TP${v.boxTpN}` : "TP");
  for (const tp of v.tps) add(tp.price, up, `TP${tp.n}`);
  add(v.finalTp, up, "TP final");
  add(v.boxSl, down, "SL");
  add(v.finalSl, down, "SL final");
  if (!v.isOpen) add(v.exit, ink, "Cierre");
  const merged = [];
  for (const item of items) {
    const same = merged.find((m) => Math.abs(m.price - item.price) < v.eps);
    if (same) same.title += ` · ${item.title}`;
    else merged.push({ ...item });
  }
  trade.lines = merged.map((m) => trade.candles.createPriceLine({
    price: m.price, color: m.color, lineVisible: false, axisLabelVisible: true, title: m.title,
  }));
}

function renderTradeLegend(bar) {
  const legend = $("trade-legend");
  legend.replaceChildren();
  if (!trade.row || !trade.data?.timeframe) return;
  legend.append(el("strong", null, `${tradeSymbol(trade.row)} · ${trade.data.timeframe}`));
  if (!bar) return;
  legend.append(el("span", null, tradeCrosshairTime(bar.time)));
  for (const [label, value] of [["O", bar.open], ["H", bar.high], ["L", bar.low], ["C", bar.close]]) {
    const span = el("span", null, `${label} `);
    span.append(el("b", null, tradePrice(value)));
    legend.append(span);
  }
}

function setTradeStatus(text) {
  const status = $("trade-status");
  status.hidden = !text;
  status.textContent = text ?? "";
}

// Encabezado, temporalidades y el detalle de debajo (también es la versión en texto de la gráfica).
function renderTradePanel() {
  const row = trade.row;
  // Con una operación elegida, la tabla deja sitio a la gráfica; sin ninguna, ocupa todo el ancho.
  document.querySelector(".history-split").classList.toggle("has-trade", Boolean(row));
  if (!row) return;
  const isBuy = row.side === "buy";
  $("trade-title").replaceChildren(el("span", `arrow ${isBuy ? "long" : "short"}`, isBuy ? "▲ " : "▼ "),
    `${isBuy ? "Compra" : "Venta"} · ${tradeSymbol(row)}`);
  const result = $("trade-result");
  result.textContent = `${signedAmount.format(row.profit)} ${historyData?.currency ?? ""}`.trim();
  result.className = `trade-result ${row.profit > 0 ? "gain" : row.profit < 0 ? "loss" : ""}`;
  result.title = row.open ? "Resultado en vivo: sigue abierta" : "Resultado con comisión y swap";
  const opened = OPENED_BY[row.opened_by] ?? row.opened_by;
  $("trade-sub").textContent = [`#${row.position}`, `${row.volume.toFixed(2)} lotes`,
    row.detail ? `${opened} · ${row.detail}` : opened].join(" · ");
  renderTradeToolbar();
  renderTradeLevels();
}

function renderTradeToolbar() {
  const box = $("trade-tf");
  if (!box.childElementCount) {
    for (const tf of TRADE_TIMEFRAMES) {
      const button = el("button", null, tf);
      button.type = "button";
      button.dataset.tf = tf;
      box.append(button);
    }
  }
  const data = trade.data;
  for (const button of box.querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.tf === data?.timeframe));
  }
  const clock = tradeLocalClock() ? "hora de Ciudad de México" : "hora del servidor";
  $("trade-note").textContent = !data ? ""
    : data.wanted && data.timeframe && data.timeframe !== data.wanted
      ? `MetaTrader ya no tiene velas de ${data.wanted} de esa fecha: se ve en ${data.timeframe}.`
    : data.partial ? "MetaTrader no tiene velas desde la apertura: sube «Máx. barras» en Herramientas › Opciones › Gráficos."
    : `${data.requested ? "Temporalidad elegida" : "Temporalidad según lo que duró"} · ${clock}`;
}

function renderTradeLevels() {
  const row = trade.row;
  const v = trade.view ?? buildTradeView(row, null);
  const items = [];
  const add = (label, value, detail) => items.push([label, value, detail]);
  const distance = (price) => {
    const d = row.side === "buy" ? price - row.entry : row.entry - price;
    return `${d >= 0 ? "+" : "−"}${tradePrice(Math.abs(d))}`;
  };
  add("Entrada", tradePrice(row.entry), historyClockText(row.open_time, row.open_utc));
  if (row.open) {
    add("Cierre", "Sigue abierta", v.exit ? `ahora ${tradePrice(v.exit)}` : null);
  } else {
    add("Cierre", row.exit ? tradePrice(row.exit) : "—",
      `${historyClockText(row.close_time, row.close_utc)} · ${CLOSED_BY[row.closed_by] ?? row.closed_by ?? "—"}`);
  }
  add("Stop loss", v.boxSl ? `${tradePrice(v.boxSl)} (${distance(v.boxSl)})` : "Sin SL",
    v.finalSl ? `movido a ${tradePrice(v.finalSl)}` : null);
  const ladder = v.tps.map((tp) => `TP${tp.n} ${tradePrice(tp.price)}`);
  if (v.finalTp) ladder.push(`movido a ${tradePrice(v.finalTp)}`);
  add(v.boxTpN ? `Take profit (TP${v.boxTpN})` : "Take profit", v.boxTp ? `${tradePrice(v.boxTp)} (${distance(v.boxTp)})` : "Sin TP",
    ladder.join(" · ") || null);
  if (v.boxSl && v.boxTp) {
    const ratio = Math.abs(v.boxTp - row.entry) / Math.abs(row.entry - v.boxSl);
    if (Number.isFinite(ratio)) add("Riesgo : beneficio", `1 : ${ratio.toFixed(2)}`, null);
  }
  const end = row.open ? historyData?.now : row.close_time;
  if (end) add("Duración", tradeDuration(end - row.open_time), row.open ? "hasta ahora" : null);
  if (row.prob_open !== null && row.prob_open !== undefined) add("Prob. al abrir", pctText(row.prob_open), "de llegar a TP1 antes que al SL");

  $("trade-levels").replaceChildren(...items.map(([label, value, detail]) => {
    const item = el("div");
    const dd = el("dd", null, value);
    if (detail) dd.append(el("small", null, detail));
    item.append(el("dt", null, label), dd);
    return item;
  }));
  const closeText = row.open ? "sigue abierta" : `cierre ${row.exit ? tradePrice(row.exit) : "—"} (${historyClockText(row.close_time, row.close_utc)}, ${CLOSED_BY[row.closed_by] ?? row.closed_by ?? ""})`;
  $("trade-chart").setAttribute("aria-label", `${row.side === "buy" ? "Compra" : "Venta"} de ${tradeSymbol(row)}: entrada `
    + `${tradePrice(row.entry)} (${historyClockText(row.open_time, row.open_utc)}), ${closeText}; `
    + `SL ${v.boxSl ? tradePrice(v.boxSl) : "ninguno"}; TP ${v.boxTp ? tradePrice(v.boxTp) : "ninguno"}. El detalle está debajo de la gráfica.`);
}

function markSelectedRow() {
  for (const tr of $("history-body").querySelectorAll("tr")) {
    const on = tr.dataset.position === String(trade.key);
    tr.classList.toggle("selected", on);
    if (on) tr.setAttribute("aria-current", "true");
    else tr.removeAttribute("aria-current");
  }
}

function showTrade(position, { reveal = false } = {}) {
  const row = historyData?.rows.find((r) => String(r.position) === String(position));
  if (!row) return;
  const changed = String(trade.key) !== String(row.position);
  trade.key = row.position;
  trade.row = row;
  trade.offset = row.open_utc ? row.open_time - row.open_utc : null;
  markSelectedRow();
  if (changed) {
    trade.tf = null;
    trade.data = null;
    trade.view = null;
    trade.levels = [];
    trade.drawn = null;
  }
  renderTradePanel();
  ensureTradeChart();  // después de mostrar el panel: la gráfica toma su tamaño
  if (changed) {
    trade.candles.setData([]);
    trade.layer.set(null);
    drawTradeLines();
    renderTradeLegend(null);
  }
  loadTradeBars();
  // Pantalla estrecha: la gráfica queda debajo del historial; se lleva a la vista.
  if (reveal && window.matchMedia("(max-width: 1100px)").matches) {
    $("trade-panel").scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function closeTrade() {
  const position = trade.key;
  Object.assign(trade, { key: null, row: null, data: null, view: null, levels: [], drawn: null, tf: null });
  trade.request++;
  markSelectedRow();
  renderTradePanel();
  if (position !== null) $("history-body").querySelector(`tr[data-position="${CSS.escape(String(position))}"]`)?.focus();
}

// Con cada actualización del historial (10 s): la fila nueva de la operación elegida; si sigue abierta (o se acaba
// de cerrar), sus velas otra vez.
function refreshTrade() {
  if (trade.key === null || !historyData) return;
  const row = historyData.rows.find((r) => String(r.position) === String(trade.key));
  if (!row) return;  // ya no está en el historial: se queda lo que se ve
  const wasOpen = trade.row?.open;
  trade.row = row;
  if (trade.chart && trade.clock !== historyFilters.clock) {  // cambió «Hora»: se rehace el eje de tiempo
    trade.clock = historyFilters.clock;
    trade.chart.applyOptions({
      timeScale: { tickMarkFormatter: (time, type) => tradeTickMark(time, type) },
      localization: { timeFormatter: (time) => tradeCrosshairTime(time) },
    });
  }
  renderTradePanel();
  renderTradeLegend(null);
  if (row.open || wasOpen) loadTradeBars();
}

async function loadTradeBars() {
  const row = trade.row;
  if (!row) return;
  const request = ++trade.request;
  const key = `${row.position}:${trade.tf ?? "auto"}`;
  if (!row.open && trade.cache.has(key)) {
    drawTrade(trade.cache.get(key));
    return;
  }
  if (!trade.data) setTradeStatus("Cargando velas…");
  const query = new URLSearchParams({ symbol: row.symbol, start: row.open_time });
  if (row.close_time) query.set("end", row.close_time);
  if (trade.tf) query.set("timeframe", trade.tf);
  try {
    const res = await fetch(`/api/trade-bars?${query}`);
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(res.status === 404 ? "old-server" : typeof body.detail === "string" ? body.detail : "No se pudieron leer las velas");
    }
    if (request !== trade.request) return;
    if (!row.open) {
      trade.cache.set(key, body);
      if (trade.cache.size > TRADE_CACHE_SIZE) trade.cache.delete(trade.cache.keys().next().value);
    }
    drawTrade(body);
  } catch (error) {
    if (request !== trade.request) return;
    setTradeStatus(error.message === "old-server" ? "Reinicia el programa para ver las operaciones en la gráfica."
      : error.message === "Failed to fetch" ? "El servidor no responde." : error.message);
  }
}

function drawTrade(data) {
  const row = trade.row;
  ensureTradeChart();
  trade.data = data;
  trade.clock = historyFilters.clock;
  const digits = tradeDigits(row) ?? 5;
  trade.candles.applyOptions({ priceFormat: { type: "price", precision: digits, minMove: 1 / 10 ** digits } });
  const v = buildTradeView(row, data);
  trade.view = v;
  trade.levels = [v.entry, v.exit, v.boxSl, v.boxTp, v.finalSl, v.finalTp, ...v.tps.map((tp) => tp.price)].filter(Boolean);
  trade.candles.setData(data.bars);
  trade.layer.set(v);
  drawTradeLines();
  const drawn = `${row.position}:${data.timeframe}`;
  if (trade.drawn !== drawn && data.bars.length) {
    trade.drawn = drawn;
    const fit = () => { if (trade.drawn === drawn) trade.chart.timeScale().fitContent(); };
    fit();
    // Si el panel se acaba de abrir, la gráfica toma su tamaño en el cuadro siguiente: se vuelve a encuadrar.
    requestAnimationFrame(() => requestAnimationFrame(fit));
  }
  renderTradeToolbar();
  renderTradeLevels();
  renderTradeLegend(null);
  setTradeStatus(data.bars.length ? null
    : "MetaTrader no tiene velas de esa fecha en ninguna temporalidad (sube «Máx. barras» en Herramientas › Opciones › Gráficos).");
}

$("history-body").addEventListener("click", (event) => {
  const tr = event.target.closest("tr[data-position]");
  if (tr) showTrade(tr.dataset.position, { reveal: true });
});
// Teclado: Enter o espacio la abre; ↑ ↓ pasan a la de arriba o abajo; Esc cierra la gráfica.
$("history-body").addEventListener("keydown", (event) => {
  const tr = event.target.closest("tr[data-position]");
  if (!tr) return;
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    showTrade(tr.dataset.position);
  } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    const next = event.key === "ArrowDown" ? tr.nextElementSibling : tr.previousElementSibling;
    if (!next) return;
    event.preventDefault();
    next.focus();
    showTrade(next.dataset.position);
  } else if (event.key === "Escape" && trade.key !== null) {
    closeTrade();
  }
});
$("trade-close").addEventListener("click", closeTrade);
$("trade-tf").addEventListener("click", (event) => {
  const tf = event.target.closest("button")?.dataset.tf;
  if (!tf || !trade.row || tf === trade.data?.timeframe) return;
  trade.tf = tf;
  loadTradeBars();
});

// ---------- Análisis por agente ----------
// Un tablero por agente con el resultado real de sus operaciones en MetaTrader (el mismo /api/history del Historial,
// que trae la estrategia o el canal de cada una). Cuentan las cerradas; las abiertas solo se mencionan, porque su
// resultado aún cambia. «Éxito» = cerró con ganancia, como en el Historial. Los filtros mandan sobre todo lo de abajo.
const ANALYSIS_KEY = "dashboard.analysis";
// `match`: qué operaciones son suyas (sin él, las que abrió con su número mágico). «Ejecutar solas» no tiene tablero
// (v55): lo que abre cuenta en el agente de su estrategia (isPatternsTrade, isZonesTrade).
const ANALYSIS_AGENTS = {
  patterns: { name: AGENT_NAMES.patterns, groupBy: "strategy", strategyLabel: "Estrategia", timeframes: true, match: isPatternsTrade },
  zones: { name: AGENT_NAMES.zones, groupBy: "strategy", strategyLabel: "Estrategia", timeframes: true, match: isZonesTrade },
  telegram: { name: AGENT_NAMES.telegram, groupBy: "strategy", strategyLabel: "Canal", timeframes: false },
};
// Probabilidad de éxito al abrir, por el porcentaje que se ve en pantalla (redondeado): rangos y mínimos.
const PROB_RANGES = [
  ["r0", "Menos de 50 %", 0, 50], ["r50", "50–59 %", 50, 60], ["r60", "60–69 %", 60, 70],
  ["r70", "70–79 %", 70, 80], ["r80", "80–89 %", 80, 90], ["r90", "90 % o más", 90, 101],
];
const PROB_MINIMUMS = [50, 60, 70, 80, 90];
const NO_STRATEGY = "__none";
const CDMX_OFFSET = -6 * 3600;  // Ciudad de México: UTC-6 todo el año (sin horario de verano desde 2022)

const FIB_ANALYSIS = "fibonacci";  // v59: no es un agente (ver «Análisis › Fibonacci»)
const analysis = (() => {
  const defaults = { agent: "patterns", period: "all", strategy: "", tf: "", prob: "", symbol: "", fibTf: "M15" };
  try {
    const saved = JSON.parse(localStorage.getItem(ANALYSIS_KEY) || "{}");
    delete saved.opener;  // el filtro «Abierta por» de Análisis se quitó en la v55
    return { ...defaults, ...saved,
      agent: saved.agent in ANALYSIS_AGENTS || saved.agent === FIB_ANALYSIS ? saved.agent : "patterns",
      period: saved.period in PERIOD_TEXT ? saved.period : "all",
      fibTf: PATTERN_TFS.includes(saved.fibTf) ? saved.fibTf : "M15" };
  } catch {
    return defaults;
  }
})();
let analysisData = null;  // la última respuesta de /api/history
let analysisPoints = [];  // puntos de la gráfica de resultado acumulado
let analysisDrawn = "";   // lo que muestra la gráfica: si no cambia, la actualización de cada 10 s no la redibuja
let analysisActive = null;  // punto marcado con el ratón o el teclado (se conserva al redibujar)

const hasProb = (row) => row.prob_open !== null && row.prob_open !== undefined;
const probPct = (row) => Math.round(row.prob_open * 100);
const tfText = (tf) => (tf ? tf.replace(">", " → ") : "");
const strategyKey = (row) => row.strategy ?? NO_STRATEGY;
const strategyText = (row, withTf) => `${row.strategy_name ?? "Sin identificar"}${withTf && row.timeframe ? ` · ${tfText(row.timeframe)}` : ""}`;
const tfMinutes = (tf) => { const m = /([MHD])(\d+)/.exec(tf || ""); return m ? Number(m[2]) * { M: 1, H: 60, D: 1440 }[m[1]] : 0; };

function probMatches(row, value) {
  if (!value) return true;
  if (value === "none") return !hasProb(row);
  if (!hasProb(row)) return false;
  if (value.startsWith("min")) return probPct(row) >= Number(value.slice(3));
  const range = PROB_RANGES.find(([key]) => key === value);
  return !range || (probPct(row) >= range[2] && probPct(row) < range[3]);
}

function setAnalysis(key, value) {
  analysis[key] = value;
  if (key === "agent") Object.assign(analysis, { strategy: "", tf: "", symbol: "" });  // cada agente, las suyas
  if (key === "strategy") analysis.tf = "";
  try {
    localStorage.setItem(ANALYSIS_KEY, JSON.stringify(analysis));
  } catch { /* sin almacenamiento: los filtros duran hasta recargar */ }
  if (key === "agent" || key === "fibTf") {
    renderAnalysisMode();
    if (analysis.agent === FIB_ANALYSIS || !analysisData) return loadAnalysis();
  }
  if (analysisData && analysis.agent !== FIB_ANALYSIS) renderAnalysis();
}

// Un agente (filtros y su tablero) o Fibonacci (su apartado): qué se ve.
function renderAnalysisMode() {
  const fib = analysis.agent === FIB_ANALYSIS;
  for (const button of $("analysis-agents").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.agent === analysis.agent));
  }
  $("analysis-title").textContent = fib ? "Análisis · Fibonacci en el oro" : "Análisis por agente · resultado real en MetaTrader";
  $("analysis-filters").hidden = fib;
  $("analysis-note").hidden = fib;
  if (fib) $("analysis-body").hidden = true;
  $("fib-view").hidden = !fib;
  for (const button of $("fib-tf").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.tf === analysis.fibTf));
  }
}

async function loadAnalysis() {
  renderAnalysisMode();
  if (analysis.agent === FIB_ANALYSIS) return loadFibonacci();
  const button = $("analysis-refresh");
  button.disabled = true;
  button.classList.add("spinning");
  try {
    const res = await fetch("/api/history");
    const body = await res.json();
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "No se pudo leer el historial");
    analysisData = body;
    renderAnalysis();
  } catch (error) {
    $("analysis-note").textContent = error.message === "Failed to fetch" ? "El servidor no responde" : error.message;
  } finally {
    button.disabled = false;
    button.classList.remove("spinning");
  }
}

// Un desplegable con lo que hay en las operaciones del agente; solo se rehace si cambian las opciones (así no se
// cierra uno abierto al actualizar). Si lo elegido ya no está, vuelve a «todas». Con una sola opción se oculta.
function fillAnalysisSelect(select, wrapper, anyLabel, options, key) {
  if (analysis[key] && !options.has(analysis[key])) analysis[key] = "";
  const signature = [...options].map(([value, label]) => `${value}=${label}`).join("|");
  if (select.dataset.options !== signature) {
    select.dataset.options = signature;
    select.replaceChildren(new Option(anyLabel, ""), ...[...options].map(([value, label]) => new Option(label, value)));
  }
  select.value = analysis[key];
  wrapper.hidden = options.size <= 1 && !analysis[key];
}

function fillProbSelect() {
  const select = $("analysis-prob");
  if (!select.options.length) {
    const minimums = el("optgroup");
    minimums.label = "Desde";
    minimums.append(...PROB_MINIMUMS.map((p) => new Option(`${p} % o más`, `min${p}`)));
    const ranges = el("optgroup");
    ranges.label = "Rango";
    ranges.append(...PROB_RANGES.map(([value, label]) => new Option(label, value)));
    select.append(new Option("Todas", ""), minimums, ranges, new Option("Sin probabilidad", "none"));
  }
  if (![...select.options].some((o) => o.value === analysis.prob)) analysis.prob = "";
  select.value = analysis.prob;
}

function renderAnalysisFilters(agentRows) {
  const cfg = ANALYSIS_AGENTS[analysis.agent];
  for (const button of $("analysis-agents").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.agent === analysis.agent));
  }
  for (const button of $("analysis-period").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.period === analysis.period));
  }
  const byName = (a, b) => a[1].localeCompare(b[1], "es");
  const strategies = new Map([...new Map(agentRows.map((r) => [strategyKey(r), r.strategy_name ?? "Sin identificar"]))].sort(byName));
  $("analysis-strategy-label").textContent = cfg.strategyLabel;
  fillAnalysisSelect($("analysis-strategy"), $("analysis-strategy").closest("label"),
    cfg.strategyLabel === "Canal" ? "Todos" : "Todas", strategies, "strategy");
  const tfRows = agentRows.filter((r) => r.timeframe && (!analysis.strategy || strategyKey(r) === analysis.strategy));
  const tfs = new Map([...new Set(tfRows.map((r) => r.timeframe))]
    .sort((a, b) => tfMinutes(a) - tfMinutes(b) || tfMinutes(a.split(">")[1]) - tfMinutes(b.split(">")[1]))
    .map((tf) => [tf, tfText(tf)]));
  fillAnalysisSelect($("analysis-tf"), $("analysis-tf-filter"), "Todas", cfg.timeframes ? tfs : new Map(), "tf");
  const symbols = new Map([...new Map(agentRows.map((r) => [r.symbol, analysisData.symbols?.[r.symbol] ?? r.symbol]))].sort(byName));
  fillAnalysisSelect($("analysis-symbol"), $("analysis-symbol-filter"), "Todos", symbols, "symbol");
  fillProbSelect();
}

// «En cero»: cerró en 0.00, casi siempre porque tocó TP1, el SL pasó a la entrada y el precio volvió (con 0.01
// lotes no se puede cerrar una parte en TP1). No ganó ni perdió; se cuenta aparte.
const isEven = (row) => Math.abs(row.profit) < 0.005;

function analysisStats(rows) {
  const won = rows.filter((r) => r.profit > 0 && !isEven(r));
  const lost = rows.filter((r) => r.profit < 0 && !isEven(r));
  const withProb = rows.filter(hasProb);
  const sum = (list) => list.reduce((total, r) => total + r.profit, 0);
  return {
    count: rows.length, won: won.length, even: rows.filter(isEven).length, lost: lost.length, total: sum(rows),
    winRate: rows.length ? won.length / rows.length : null,
    probAvg: withProb.length ? withProb.reduce((total, r) => total + r.prob_open, 0) / withProb.length : null,
    probCount: withProb.length,
    probWon: withProb.filter((r) => r.profit > 0 && !isEven(r)).length,
    probEven: withProb.filter(isEven).length,
    avgWin: won.length ? sum(won) / won.length : null, avgLoss: lost.length ? sum(lost) / lost.length : null,
  };
}

const operations = (n) => `${n} ${n === 1 ? "operación cerrada" : "operaciones cerradas"}`;
const signClass = (value) => (value > 0 ? "gain" : value < 0 ? "loss" : "");

function renderAnalysis() {
  const cfg = ANALYSIS_AGENTS[analysis.agent];
  const { rows: allRows, currency, now = Math.floor(Date.now() / 1000) } = analysisData;
  const money = (value) => `${signedAmount.format(value)} ${currency}`;
  const agentRows = allRows.filter(cfg.match ?? ((r) => r.opened_by === analysis.agent));
  renderAnalysisFilters(agentRows);
  const span = PERIOD_SECONDS[analysis.period];
  const matches = (r) => (!analysis.strategy || strategyKey(r) === analysis.strategy)
    && (!analysis.tf || r.timeframe === analysis.tf)
    && (!analysis.symbol || r.symbol === analysis.symbol)
    && probMatches(r, analysis.prob);
  const rows = agentRows.filter(matches);
  const closed = rows.filter((r) => !r.open && (!span || r.close_time >= now - span))
    .sort((a, b) => a.close_time - b.close_time);
  const open = rows.filter((r) => r.open);
  const agentClosed = agentRows.filter((r) => !r.open).length;

  const filtered = rows.length !== agentRows.length || analysis.period !== "all";
  $("analysis-body").hidden = !closed.length;
  $("analysis-note").textContent = !agentRows.length
    ? `«${cfg.name}» aún no ha abierto ninguna operación. Aquí verás su resultado en cuanto cierre la primera.`
    : !closed.length
      ? `Ninguna operación cerrada${filtered ? " con estos filtros" : ""}${open.length ? ` (${open.length} abierta${open.length > 1 ? "s" : ""})` : ""}.`
      : `${cfg.name}: ${operations(closed.length)}${PERIOD_TEXT[analysis.period]}`
        + `${rows.length !== agentRows.length ? " con estos filtros" : ""}${filtered ? ` (${agentClosed} en total)` : ""}. `
        + "El resultado es el real de MetaTrader, con comisión y swap. "
        + (historyFilters.clock === "local" ? "Horas de Ciudad de México. " : "Horas del servidor de Vantage. ")
        + "Se actualiza cada 10 s.";
  if (!closed.length) {
    analysisPoints = [];
    analysisDrawn = "";
    return;
  }

  // Cifras
  const s = analysisStats(closed);
  const result = $("analysis-result");
  result.textContent = money(s.total);
  result.className = `analysis-hero-value ${signClass(s.total)}`;
  const floating = open.reduce((total, r) => total + r.profit, 0);
  $("analysis-result-sub").textContent = `en ${operations(s.count)}`
    + (open.length ? ` · ${open.length} abierta${open.length > 1 ? "s" : ""} ahora (${money(floating)} sin cerrar)` : "");
  $("analysis-winrate").textContent = pctText(s.winRate);
  $("analysis-winrate-sub").textContent = [plural(s.won, "ganada"), s.even && `${s.even} en cero`, plural(s.lost, "perdida")]
    .filter(Boolean).join(" · ");
  $("analysis-prob-avg").textContent = pctText(s.probAvg);
  if (s.probAvg === null) {
    $("analysis-prob-avg-sub").textContent = "Sin probabilidad registrada";
  } else {
    // La probabilidad es la de llegar a TP1 antes que al SL: las que quedaron en cero también llegaron.
    const real = s.probWon / s.probCount;
    const reached = (s.probWon + s.probEven) / s.probCount;
    const diff = Math.round(reached * 100) - Math.round(s.probAvg * 100);
    $("analysis-prob-avg-sub").textContent = `${s.probCount < s.count ? `en ${s.probCount} de ${s.count}; ` : ""}ganaron el ${pctText(real)}`
      + (s.probEven ? `; con las que quedaron en cero, el ${pctText(reached)}` : "")
      + (diff ? ` (${Math.abs(diff)} puntos ${diff > 0 ? "más" : "menos"})` : " (igual)");
  }
  const average = $("analysis-average");
  average.textContent = money(s.total / s.count);
  average.className = `kpi-value ${signClass(s.total / s.count)}`;
  $("analysis-average-sub").textContent = [s.avgWin !== null && `ganadas ${money(s.avgWin)}`,
    s.avgLoss !== null && `perdidas ${money(s.avgLoss)}`].filter(Boolean).join(" · ") + " en promedio";

  // Gráfica: resultado acumulado, desde 0 al abrirse la primera
  const clockLocal = historyFilters.clock === "local";
  const display = (server, utc) => (clockLocal && utc ? utc + CDMX_OFFSET : server);
  let running = 0;
  analysisPoints = [{ d: display(closed[0].open_time, closed[0].open_utc), value: 0, row: null }];
  for (const row of closed) {
    running += row.profit;
    analysisPoints.push({ d: display(row.close_time, row.close_utc), value: running, row });
  }
  if (chartSignature() !== analysisDrawn) {
    analysisActive = null;  // otros puntos: el marcado ya no corresponde
    drawAnalysisChart();
  }

  // Desgloses
  const groupBySymbol = cfg.groupBy === "symbol";
  const groupTitle = groupBySymbol ? "Instrumento" : cfg.strategyLabel;
  $("analysis-groups-title").textContent = `Por ${groupTitle.toLowerCase()}`;
  $("analysis-groups-head").textContent = groupTitle;
  const groups = new Map();
  for (const row of closed) {
    const key = groupBySymbol ? row.symbol : `${strategyKey(row)}|${cfg.timeframes ? row.timeframe ?? "" : ""}`;
    if (!groups.has(key)) {
      groups.set(key, {
        label: groupBySymbol ? analysisData.symbols?.[row.symbol] ?? row.symbol : strategyText(row, cfg.timeframes),
        rows: [],
        pick: groupBySymbol ? { symbol: row.symbol } : { strategy: strategyKey(row), tf: cfg.timeframes ? row.timeframe ?? "" : "" },
      });
    }
    groups.get(key).rows.push(row);
  }
  const groupList = [...groups.values()].map((g) => ({ ...g, stats: analysisStats(g.rows) }))
    .sort((a, b) => b.stats.total - a.stats.total);
  const isPicked = (pick) => Object.entries(pick).every(([key, value]) => analysis[key] === value);
  renderBreakdown($("analysis-groups"), groupList, money, isPicked, (pick) => {
    if (isPicked(pick)) {
      for (const key of Object.keys(pick)) setAnalysis(key, "");
    } else {
      for (const [key, value] of Object.entries(pick)) setAnalysis(key, value);
    }
  });
  $("analysis-groups-hint").textContent = groupList.some((g) => isPicked(g.pick))
    ? "Clic en la fila otra vez para ver todas." : "Clic en una fila para ver solo esa.";

  const buckets = [...PROB_RANGES.map(([value, label, from, to]) => ({
    label, pick: value, rows: closed.filter((r) => hasProb(r) && probPct(r) >= from && probPct(r) < to),
  })), { label: "Sin probabilidad", pick: "none", rows: closed.filter((r) => !hasProb(r)) }]
    .filter((b) => b.rows.length).map((b) => ({ ...b, stats: analysisStats(b.rows) }));
  renderBreakdown($("analysis-buckets"), buckets, money, (pick) => analysis.prob === pick,
    (pick) => setAnalysis("prob", analysis.prob === pick ? "" : pick));

  // Operaciones (la tabla de la gráfica), de la más reciente a la más antigua
  $("analysis-trades-title").textContent = `Operaciones (${closed.length})`;
  $("analysis-trades-strategy").textContent = cfg.strategyLabel;
  const table = $("analysis-trades").closest("table");
  table.classList.toggle("multi-symbol", new Set(closed.map((r) => r.symbol)).size > 1);
  const body = $("analysis-trades");
  body.replaceChildren();
  analysisPoints.slice(1).reverse().forEach(({ row, value }) => {
    const tr = el("tr");
    tr.append(
      el("td", null, historyClockText(row.close_time, row.close_utc)),
      el("td", "col-symbol", analysisData.symbols?.[row.symbol] ?? row.symbol),
      el("td", null, strategyText(row, true)),
      el("td", "num", pctText(row.prob_open)),
      el("td", `num ${signClass(row.profit)}`, money(row.profit)),
      el("td", "num", money(value)),
    );
    body.append(tr);
  });
}

// Tabla de desglose: operaciones, éxito real, probabilidad media y resultado, con una barra que crece desde el cero
// (azul a la derecha si ganó, rojo a la izquierda si perdió). Clic o Intro en una fila: filtrar por ella.
function renderBreakdown(body, groups, money, isPicked, onPick) {
  const max = Math.max(...groups.map((g) => Math.abs(g.stats.total)), 0);
  // Se rehace cada 10 s: la fila que tenía el foco del teclado lo recupera.
  const focused = body.contains(document.activeElement) ? document.activeElement.textContent : null;
  body.replaceChildren();
  for (const group of groups) {
    const { stats } = group;
    const picked = isPicked(group.pick);
    const tr = el("tr", `pick${picked ? " picked" : ""}`);
    const name = el("td");
    const button = el("button", "pick-button", group.label);
    button.type = "button";
    button.setAttribute("aria-pressed", String(picked));
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      onPick(group.pick);
    });
    name.append(button);
    tr.addEventListener("click", () => onPick(group.pick));
    const bar = el("td", "bar-col");
    bar.title = `${group.label}: ${money(stats.total)}`;
    const track = el("div", "dbar");
    if (stats.total && max) {
      const fill = el("span", `dbar-fill ${stats.total > 0 ? "gain" : "loss"}`);
      fill.style.width = `${Math.max(1, (Math.abs(stats.total) / max) * 50)}%`;
      track.append(fill);
    }
    bar.append(track);
    tr.append(
      name,
      el("td", "num", String(stats.count)),
      el("td", "num", pctText(stats.winRate)),
      el("td", "num", pctText(stats.probAvg)),
      el("td", `num ${signClass(stats.total)}`, money(stats.total)),
      bar,
    );
    body.append(tr);
    if (focused === group.label) button.focus();
  }
}

// Resultado acumulado (SVG): línea de 2 px azul por encima del cero y roja por debajo, con un velo del 10 %, el
// valor al final y una línea vertical que sigue al ratón (o a ← → con el teclado) y dice cada operación.
const chartFormats = {
  hours: new Intl.DateTimeFormat("es", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }),
  days: new Intl.DateTimeFormat("es", { day: "numeric", month: "short", timeZone: "UTC" }),
};

function niceStep(span, count) {
  const raw = span / count;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((step) => span / step <= count) ?? raw;
}

const chartSignature = () => `${analysisData?.currency}|${analysisPoints.map((p) => `${p.d}:${p.value.toFixed(2)}`).join(",")}`;

function drawAnalysisChart() {
  const box = $("analysis-chart");
  const width = box.clientWidth;
  const height = box.clientHeight;
  const points = analysisPoints;
  if (!width || !height || points.length < 2) return;
  const currency = analysisData.currency;
  const money = (value) => `${signedAmount.format(value)} ${currency}`;

  const values = points.map((p) => p.value);
  let low = Math.min(0, ...values);
  let high = Math.max(0, ...values);
  if (low === high) high = 1;
  const yStep = niceStep(high - low, 4);
  low = Math.floor(low / yStep - 1e-9) * yStep;
  high = Math.ceil(high / yStep + 1e-9) * yStep;
  const yTicks = [];
  for (let v = low; v <= high + yStep / 2; v += yStep) yTicks.push(Math.abs(v) < yStep / 1e6 ? 0 : v);
  const tickText = (v) => amount.format(v).replace(/[.,]00$/, "");

  const pad = { top: 12, right: 96, bottom: 26, left: 12 + Math.max(...yTicks.map((v) => tickText(v).length)) * 7 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const t0 = points[0].d;
  const t1 = Math.max(points.at(-1).d, t0 + 60);
  const x = (d) => pad.left + ((d - t0) / (t1 - t0)) * plotW;
  const y = (v) => pad.top + ((high - v) / (high - low)) * plotH;
  const y0 = y(0);

  const root = svgEl("svg", { width, height, viewBox: `0 0 ${width} ${height}`, "aria-hidden": "true" });
  const above = svgEl("clipPath", { id: "analysis-above" });  // por encima del cero: azul; por debajo: rojo
  above.append(svgEl("rect", { x: 0, y: 0, width, height: y0 }));
  const below = svgEl("clipPath", { id: "analysis-below" });
  below.append(svgEl("rect", { x: 0, y: y0, width, height: height - y0 }));
  const defs = svgEl("defs", {});
  defs.append(above, below);
  root.append(defs);

  for (const v of yTicks) {
    root.append(svgEl("line", { x1: pad.left, x2: pad.left + plotW, y1: y(v), y2: y(v), class: v === 0 ? "baseline" : "grid" }));
    root.append(svgEl("text", { x: pad.left - 8, y: y(v) + 4, class: "tick y" }, tickText(v)));
  }
  // Marcas de tiempo: horas si son menos de 3 días; si no, días.
  const span = t1 - t0;
  const steps = [3600, 2 * 3600, 3 * 3600, 6 * 3600, 12 * 3600, 86400, 2 * 86400, 7 * 86400, 14 * 86400, 30 * 86400];
  const maxTicks = Math.max(2, Math.floor(plotW / 120));
  const tStep = steps.find((step) => span / step <= maxTicks) ?? steps.at(-1);
  const format = tStep < 86400 ? chartFormats.hours : chartFormats.days;
  for (let d = Math.ceil(t0 / tStep) * tStep; d <= t1; d += tStep) {
    root.append(svgEl("text", { x: x(d), y: height - 6, class: "tick x" }, format.format(new Date(d * 1000))));
  }

  const coords = points.map((p) => [x(p.d), y(p.value)]);
  const line = coords.map(([cx, cy], i) => `${i ? "L" : "M"}${cx.toFixed(1)},${cy.toFixed(1)}`).join(" ");
  const area = `${line} L${coords.at(-1)[0].toFixed(1)},${y0.toFixed(1)} L${coords[0][0].toFixed(1)},${y0.toFixed(1)} Z`;
  for (const [side, clip] of [["gain", "analysis-above"], ["loss", "analysis-below"]]) {
    root.append(svgEl("path", { d: area, class: `wash ${side}`, "clip-path": `url(#${clip})` }));
    root.append(svgEl("path", { d: line, class: `line ${side}`, "clip-path": `url(#${clip})` }));
  }
  const [endX, endY] = coords.at(-1);
  const last = points.at(-1).value;
  root.append(svgEl("circle", { cx: endX, cy: endY, r: 4, class: `dot ${last >= 0 ? "gain" : "loss"}` }));
  root.append(svgEl("text", { x: endX + 10, y: endY + 4, class: "end-label" }, money(last)));

  const cross = svgEl("g", { class: "cross", visibility: "hidden" });
  const crossLine = svgEl("line", { y1: pad.top, y2: pad.top + plotH, class: "cross-line" });
  const crossDot = svgEl("circle", { r: 4, class: "dot" });
  cross.append(crossLine, crossDot);
  root.append(cross);

  const tip = el("div", "chart-tip");
  tip.hidden = true;
  const show = (index) => {
    analysisActive = Math.max(0, Math.min(points.length - 1, index));
    const point = points[analysisActive];
    const [cx, cy] = coords[analysisActive];
    crossLine.setAttribute("x1", cx);
    crossLine.setAttribute("x2", cx);
    crossDot.setAttribute("cx", cx);
    crossDot.setAttribute("cy", cy);
    crossDot.setAttribute("class", `dot ${point.value >= 0 ? "gain" : "loss"}`);
    cross.setAttribute("visibility", "visible");
    const lines = point.row
      ? [historyClockText(point.row.close_time, point.row.close_utc),
        `${strategyText(point.row, true)} · ${analysisData.symbols?.[point.row.symbol] ?? point.row.symbol}`,
        `Esta operación: ${money(point.row.profit)}`]
      : ["Antes de la primera operación"];
    tip.replaceChildren(el("strong", null, `Acumulado ${money(point.value)}`), ...lines.map((text) => el("span", null, text)));
    tip.hidden = false;
    const left = cx + 14 + tip.offsetWidth > width ? cx - 14 - tip.offsetWidth : cx + 14;
    tip.style.left = `${Math.max(0, left)}px`;
    tip.style.top = `${Math.max(0, Math.min(cy - tip.offsetHeight / 2, height - tip.offsetHeight))}px`;
  };
  const hide = () => {
    analysisActive = null;
    cross.setAttribute("visibility", "hidden");
    tip.hidden = true;
  };
  const nearest = (px) => {
    let best = 0;
    for (let i = 1; i < coords.length; i++) if (Math.abs(coords[i][0] - px) < Math.abs(coords[best][0] - px)) best = i;
    return best;
  };
  const hit = svgEl("rect", { x: pad.left, y: 0, width: plotW, height, class: "hit" });
  root.append(hit);
  hit.addEventListener("pointermove", (event) => show(nearest(event.clientX - root.getBoundingClientRect().left)));
  hit.addEventListener("pointerleave", hide);

  box.tabIndex = 0;
  box.setAttribute("role", "img");
  box.setAttribute("aria-label", `Resultado acumulado: ${money(last)} en ${operations(points.length - 1)}. `
    + "Con las flechas izquierda y derecha se recorren las operaciones; están también en la tabla «Operaciones».");
  box.onkeydown = (event) => {
    const moves = { ArrowLeft: -1, ArrowRight: 1, Home: -Infinity, End: Infinity };
    if (event.key === "Escape") return hide();
    if (!(event.key in moves)) return;
    event.preventDefault();
    const from = analysisActive ?? points.length - 1;
    show(Number.isFinite(moves[event.key]) ? from + moves[event.key] : moves[event.key] < 0 ? 0 : points.length - 1);
  };
  box.onfocus = () => { if (analysisActive === null) show(points.length - 1); };
  box.onblur = hide;
  box.replaceChildren(root, tip);
  analysisDrawn = chartSignature();
  if (analysisActive !== null) show(analysisActive);  // redibujada (p. ej. otro tamaño): el mismo punto sigue marcado
}

new ResizeObserver(() => drawAnalysisChart()).observe($("analysis-chart"));

// ---------- Análisis › Fibonacci (v59; levels.py) ----------
// El impulso de ahora del oro en la temporalidad elegida (el mismo que dibuja «Fibo» en la gráfica), cómo podrían usarse
// su retroceso y su extensión, y qué habría pasado en el historial (levels.study, con el backtest cada 3 h). No es un
// agente: ninguno opera con Fibonacci.
const fibView = { chart: null, candles: null, layer: null, data: null, fitted: "" };
const rText = (value) => `${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(2)}R`;
const thousandsText = (n) => n.toLocaleString("es");
// Horas de las velas: las del servidor de Vantage, como en la gráfica
const fibClock = new Intl.DateTimeFormat("es", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
const fibTime = (time) => fibClock.format(new Date(time * 1000));
// En un impulso de tamaño 1: entrar en el retroceso `r` con SL en A arriesga 1 − r; el TP `t` (0 = B) gana r o r + t − 1.
const fibReward = (r, t) => (t === 0 ? r : r + t - 1) / (1 - r);

function ensureFibChart() {
  if (fibView.chart) return;
  fibView.chart = LWC.createChart($("fib-chart"), {
    autoSize: true,
    crosshair: { mode: LWC.CrosshairMode.Normal },
    // Al cambiar el tamaño (ventana, celular) se sigue viendo el impulso entero.
    timeScale: { timeVisible: true, secondsVisible: false, rightOffset: 4, lockVisibleTimeRangeOnResize: true },
    layout: { fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif' },
  });
  fibView.candles = fibView.chart.addSeries(LWC.CandlestickSeries, {
    borderVisible: false,
    priceLineVisible: false,
    // La escala abarca todos los niveles, también la extensión aunque el precio no llegue.
    autoscaleInfoProvider: (original) => {
      const range = original();
      const prices = fibView.data?.fib?.levels.map((level) => level.price) ?? [];
      if (!range || !prices.length) return range;
      return { ...range, priceRange: {
        minValue: Math.min(range.priceRange.minValue, ...prices), maxValue: Math.max(range.priceRange.maxValue, ...prices),
      } };
    },
  });
  fibView.layer = new FibPrimitive((time) => fibView.chart.timeScale().timeToCoordinate(time),
    (price) => price.toFixed(fibView.data?.digits ?? 2));
  fibView.candles.attachPrimitive(fibView.layer);
  applyFibTheme();
}

function applyFibTheme() {
  if (!fibView.chart) return;
  fibView.chart.applyOptions({
    layout: { background: { type: LWC.ColorType.Solid, color: cssVar("--surface-1") }, textColor: cssVar("--text-secondary") },
    grid: { vertLines: { color: cssVar("--grid") }, horzLines: { color: cssVar("--grid") } },
    rightPriceScale: { borderColor: cssVar("--axis") },
    timeScale: { borderColor: cssVar("--axis") },
  });
  fibView.candles.applyOptions({
    upColor: cssVar("--up"), downColor: cssVar("--down"), wickUpColor: cssVar("--up"), wickDownColor: cssVar("--down"),
  });
  fibView.layer.setColors();
}

window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyFibTheme);

async function loadFibonacci() {
  const button = $("analysis-refresh");
  const tf = analysis.fibTf;
  button.disabled = true;
  button.classList.add("spinning");
  try {
    const res = await fetch(`/api/fibonacci?timeframe=${tf}`);
    const body = await res.json();
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "No se pudo leer el Fibonacci");
    if (tf !== analysis.fibTf || analysis.agent !== FIB_ANALYSIS) return;  // cambió mientras tanto
    fibView.data = body;
    renderFibonacci();
  } catch (error) {
    $("fib-note").textContent = error.message === "Failed to fetch" ? "El servidor no responde" : error.message;
  } finally {
    button.disabled = false;
    button.classList.remove("spinning");
  }
}

function renderFibonacci() {
  const data = fibView.data;
  const { fib, digits, timeframe: tf } = data;
  const price = (value) => value.toFixed(digits);
  const at = (level) => fib.levels.find((l) => l.ratio === level)?.price;
  $("fib-note").textContent = `${data.symbol} · ${tf}. No es un agente: ninguno opera con Fibonacci. Es para ver cómo`
    + " podría usarse; el impulso es el mismo que dibuja el botón «Fibo» de la gráfica. Se actualiza cada 10 s.";

  // La gráfica: las velas desde un poco antes de A, con el impulso y sus niveles
  ensureFibChart();
  fibView.candles.setData(data.bars);
  fibView.layer.setFib(fib);
  const fitted = `${tf} ${fib?.a.time ?? ""}`;
  if (fibView.fitted !== fitted && data.bars.length) {
    fibView.fitted = fitted;
    const start = fib ? Math.max(0, data.bars.findIndex((bar) => bar.time >= fib.a.time) - 12) : 0;
    fibView.chart.timeScale().setVisibleLogicalRange({ from: start, to: data.bars.length + 3 });
  }

  // El impulso de ahora y qué haría quien lo usara
  const how = [
    ["Retroceso para entrar. ", "Tras un impulso, el precio suele corregir antes de seguir. Los retrocesos de 38.2, 50 y"
      + " 61.8 % son donde muchos traders esperan que acabe la corrección: ahí se podría poner una orden limitada a favor"
      + " del impulso (una compra si es alcista, una venta si es bajista), con el SL en A (100 %): si el precio pasa de A,"
      + " el impulso ya no vale. Así se mide en el estudio de abajo."],
    ["Extensión para salir. ", "Si el precio supera B, la extensión de 127.2 % y la de 161.8 % son objetivos para los TP."
      + " B (0 %) es el más cercano: sirve para un primer TP o para subir el SL a la entrada."],
  ];
  let nowText;
  if (!fib) {
    nowText = `Aún no hay ningún impulso en ${tf}: hacen falta más velas cerradas.`;
    how.push(["Con el impulso de ahora: ", "aún no hay ninguno."]);
  } else {
    const up = fib.dir > 0;
    const size = Math.abs(fib.b.price - fib.a.price);
    const atrText = fib.atr ? ` (${(size / fib.atr).toFixed(1)} ATR)` : "";
    const where = fib.now < 0 ? `ya superó B: va por el ${fibPct(1 - fib.now)} de la extensión`
      : fib.now > 1 ? "pasó de A: el impulso ya no vale"
        : `está en el ${fibPct(fib.now)} del retroceso`;
    nowText = `Impulso ${up ? "alcista" : "bajista"} en ${tf}: de A (${price(fib.a.price)}, ${fibTime(fib.a.time)}) a B`
      + ` (${price(fib.b.price)}, ${fibTime(fib.b.time)}), ${price(size)}${atrText}. El último cierre ${where}.`
      + (fib.b_confirmed ? "" : ` B aún no está confirmado: si el precio sigue ${up ? "subiendo" : "bajando"}, B se mueve con él.`);
    const entry = [0.618, 0.786].find((r) => fib.now < r);
    let plan;
    if (fib.now < 0) {
      plan = `el precio ya superó B, así que el retroceso de este impulso ya no da entrada; la extensión marca hasta dónde`
        + ` podría llegar: 127.2 % en ${price(at(1.272))} y 161.8 % en ${price(at(1.618))}.`;
    } else if (entry === undefined) {
      plan = "el precio ya pasó del 78.6 %: este impulso está casi roto; mejor esperar al siguiente.";
    } else {
      const risk = size * (1 - entry);
      plan = `${up ? "una compra" : "una venta"} limitada en el ${fibPct(entry)} (${price(at(entry))}) con el SL en A`
        + ` (${price(fib.a.price)}) arriesgaría ${price(risk)}${fib.atr ? ` (${(risk / fib.atr).toFixed(1)} ATR)` : ""}.`
        + ` Con el TP en B (${price(fib.b.price)}) ganaría ${fibReward(entry, 0).toFixed(1)}R; en 127.2 %`
        + ` (${price(at(1.272))}), ${fibReward(entry, 1.272).toFixed(1)}R, y en 161.8 % (${price(at(1.618))}),`
        + ` ${fibReward(entry, 1.618).toFixed(1)}R.`;
    }
    how.push(["Con el impulso de ahora: ", plan]);
  }
  how.push(["Mejor con algo más. ", "Un nivel de Fibonacci que coincide con un soporte o una resistencia (el botón «S/R» de"
    + " la gráfica), un Order Block o un FVG pesa más que uno solo."]);
  how.push(["Mira el historial (abajo). ", "Entrar más hondo acierta menos, pero gana más cuando acierta: lo que cuenta es"
    + " el R medio después del spread, no solo el % de aciertos."]);
  $("fib-now").textContent = nowText;
  $("fib-how").replaceChildren(...how.map(([title, text]) => {
    const li = el("li");
    li.append(el("b", null, title), text);
    return li;
  }));
  renderFibStudy(data);
}

function renderFibStudy(data) {
  const study = data.study;
  const body = $("fib-study");
  body.replaceChildren();
  const table = body.closest("table");
  if (!study) {
    table.hidden = true;
    $("fib-study-note").textContent = "Se calcula con el backtest (al arrancar el servidor y cada 3 h). Aún no está:"
      + " vuelve en unos minutos.";
    $("fib-study-after").textContent = "";
    return;
  }
  table.hidden = false;
  const dates = `${startDate.format(new Date(study.from * 1000))} – ${startDate.format(new Date(study.to * 1000))}`;
  $("fib-study-note").textContent = `${data.symbol} ${study.tf}: ${thousandsText(study.bars)} velas (${dates}),`
    + ` ${thousandsText(study.impulses)} impulsos con alguna entrada. Vela a vela, sin mirar el futuro: con el impulso de`
    + " cada momento, una orden limitada la primera vez que el precio toca el nivel, SL en A (100 %) y cada TP por"
    + " separado, con el spread de cada vela. Si una vela toca el SL y el TP, cuenta el SL. Lo que sigue abierto tras"
    + ` ${thousandsText(data.params.max_bars[study.tf])} velas se cierra a mercado. «% · R»: cuántas llegaron al TP y`
    + " lo ganado por operación, en R (lo arriesgado).";
  for (const row of study.rows) {
    const tr = el("tr", row.fib ? null : "control");
    const name = el("td", null);
    name.append(el("b", null, fibPct(row.ratio)), row.fib ? "" : " · control");
    if (!row.fib) name.title = "No es de Fibonacci: está para comparar";
    tr.append(name, el("td", "num", thousandsText(row.trades)));
    for (const target of row.targets) {
      const cell = el("td", "num");
      if (target.hit === null) {
        cell.textContent = "—";
      } else {
        cell.append(`${pctText(target.hit)} · `, el("span", signClass(target.avg_r), rText(target.avg_r)));
        cell.title = `Llegaron al TP el ${pctText(target.hit)}. Para no perder (sin el spread) haría falta el`
          + ` ${pctText(target.break_even)}: el TP está a ${fibReward(row.ratio, target.ratio).toFixed(1)}R.`;
      }
      tr.append(cell);
    }
    body.append(tr);
  }
  // La mejor combinación (con al menos 30 entradas) y si los niveles de control dan lo mismo
  const best = study.rows.filter((row) => row.trades >= 30).flatMap((row) => row.targets.filter((t) => t.avg_r !== null)
    .map((t) => ({ row, t }))).sort((a, b) => b.t.avg_r - a.t.avg_r)[0];
  const target = (t) => (t.ratio === 0 ? "B" : fibPct(t.ratio));
  let after = "";
  if (best) {
    after = `La mejor: entrar en el ${fibPct(best.row.ratio)}${best.row.fib ? "" : " (control)"} con el TP en`
      + ` ${target(best.t)}, ${rText(best.t.avg_r)} por operación en ${thousandsText(best.row.trades)} entradas.`
      + (best.t.avg_r <= 0 ? " Ninguna combinación gana después del spread: en este historial, Fibonacci solo no basta." : "");
  }
  after += " Con 18 combinaciones, alguna sale bien por suerte: fíjate en si se repite en M15, M30 y H1. Los niveles de 45"
    + " y 70 % no son de Fibonacci: están para comparar. Si dan lo mismo que los de Fibonacci, en el oro esos niveles no"
    + " tienen nada especial. Es el pasado: no asegura lo que vendrá.";
  $("fib-study-after").textContent = after.trim();
}

$("fib-tf").addEventListener("click", (event) => {
  const tf = event.target.closest("button")?.dataset.tf;
  if (tf && tf !== analysis.fibTf) setAnalysis("fibTf", tf);
});
$("analysis-agents").addEventListener("click", (event) => {
  const agent = event.target.closest("button")?.dataset.agent;
  if (agent && agent !== analysis.agent) setAnalysis("agent", agent);
});
$("analysis-period").addEventListener("click", (event) => {
  const period = event.target.closest("button")?.dataset.period;
  if (period) setAnalysis("period", period);
});
for (const [id, key] of [["analysis-strategy", "strategy"], ["analysis-tf", "tf"], ["analysis-prob", "prob"], ["analysis-symbol", "symbol"]]) {
  $(id).addEventListener("change", (event) => setAnalysis(key, event.target.value));
}
$("analysis-refresh").addEventListener("click", () => loadAnalysis());

setView(["history", "analysis", "learning"].includes(localStorage.getItem(VIEW_KEY)) ? localStorage.getItem(VIEW_KEY) : "panel");

// ---------- Estado de conexión ----------

function renderStatus() {
  const now = Date.now();
  let stateName;
  let text;
  if (!state.socketOpen) {
    [stateName, text] = ["offline", "Sin conexión con el servidor local · reintentando…"];
  } else if (state.terminalLost) {
    [stateName, text] = ["offline", "MetaTrader 5 cerrado o no responde · reintentando…"];
  } else if (!state.brokerConnected) {
    [stateName, text] = ["offline", "El terminal no está conectado al servidor de Vantage"];
  } else if (state.lastMoveAt && now - state.lastMoveAt < IDLE_AFTER_MS) {
    [stateName, text] = ["live", "En vivo"];
  } else if (state.historyAt && now - (state.lastMoveAt || state.historyAt) >= IDLE_AFTER_MS) {
    [stateName, text] = ["idle", "Sin movimiento en el último minuto (¿mercado cerrado?)"];
  } else {
    [stateName, text] = ["connecting", "Esperando precios…"];
  }
  $("status").dataset.state = stateName;
  $("status-text").textContent = text;
  renderCountdown();  // depende de lo mismo (sin precios, no cuenta)
}

setInterval(renderStatus, 5000);

// ---------- Avisos de otros símbolos ----------
// Un posible trade nuevo en otro símbolo (p. ej. en BTCUSD mientras miras XAUUSD) o, si no miras el principal, una
// señal nueva de Telegram: aviso arriba al centro, como mucho 3 (el más nuevo arriba). Dura lo que la señal en la
// lista (1 minuto) o 20 s si ya la abrió un agente; la línea de abajo marca el tiempo y se para con el ratón
// encima. Clic: cambia a ese símbolo y marca la señal en la lista.
const MAX_ALERTS = 3;
const alerted = new Set();

function alertText(alert) {
  const price = (value) => Number(value).toFixed(alert.digits);
  if (alert.kind === "telegram") {
    const detail = alert.status === "open" ? `Abierta${alert.entry ? ` a ${price(alert.entry)}` : ""}`
      : alert.status === "executing" ? "Enviando la orden…" : "Esperando niveles…";
    return { source: `Telegram ${channelShort(alert.channel)}`, detail, figure: null };
  }
  const source = signalSource(alert);
  if (alert.status === "accepted") {
    return { source, detail: `La abrió ${AGENT_NAMES[alert.agent] ? `«${AGENT_NAMES[alert.agent]}»` : "un agente"} · entrada ${price(alert.entry)}`, figure: "Abierta" };
  }
  const tp1 = alert.tps?.[0] ?? alert.tp;
  return {
    source,
    detail: `Entrada ${price(alert.entry)} · SL ${price(alert.sl)} · TP1 ${price(tp1)}`,
    figure: alert.probability === null ? null : `${Math.round(alert.probability * 100)}%`,
  };
}

function showAlert(alert) {
  const key = `${alert.kind}:${alert.symbol}:${alert.id}`;
  if (alert.symbol === state.symbolKey || alerted.has(key)) return;  // ese símbolo ya lo estás viendo
  alerted.add(key);
  const { source, detail, figure } = alertText(alert);
  const toast = el("div", "alert");
  toast.dataset.symbol = alert.symbol;
  toast.dataset.id = alert.id;
  const open = el("button", "alert-open");
  open.type = "button";
  open.title = `Ver en ${alert.symbol}`;
  const head = el("span", "alert-head");
  const side = el("span", "side");
  side.append(el("span", `arrow ${alert.side}`, alert.side === "long" ? "▲" : "▼"), alert.side === "long" ? "Largo" : "Corto");
  head.append(side, el("strong", "alert-symbol", alert.symbol), el("span", "alert-source", source));
  if (figure) head.append(el("strong", "alert-figure", figure));
  open.append(head, el("span", "alert-detail", detail));
  open.addEventListener("click", () => {
    dismissAlert(toast);
    goToSignal(alert);
  });
  const close = el("button", "icon-button alert-close", "×");
  close.type = "button";
  close.title = "Cerrar aviso";
  close.setAttribute("aria-label", "Cerrar aviso");
  close.addEventListener("click", () => dismissAlert(toast));
  const timer = el("span", "alert-time");  // solo se ve: el tiempo lo lleva alertTimer
  timer.style.animationDuration = `${alert.ttl}s`;
  toast.append(open, close, timer);
  const box = $("alerts");
  box.prepend(toast);
  [...box.querySelectorAll(".alert:not(.leaving)")].slice(MAX_ALERTS).forEach((old) => old.remove());
  alertTimer(toast, alert.ttl * 1000);
}

// Con el ratón o el foco encima se para (la línea también, por CSS). Con setTimeout y no con el fin de la
// animación: con la pestaña en segundo plano las animaciones no avisan y el aviso se quedaría.
function alertTimer(toast, ms) {
  let left = ms;
  let started = Date.now();
  let handle = setTimeout(() => dismissAlert(toast), left);
  const pause = () => {
    if (handle === null) return;
    clearTimeout(handle);
    handle = null;
    left -= Date.now() - started;
  };
  const resume = () => {
    if (handle !== null || toast.matches(":hover, :focus-within")) return;
    started = Date.now();
    handle = setTimeout(() => dismissAlert(toast), left);
  };
  toast.addEventListener("pointerenter", pause);
  toast.addEventListener("focusin", pause);
  toast.addEventListener("pointerleave", resume);
  toast.addEventListener("focusout", () => setTimeout(resume, 0));  // el foco puede pasar a la ×
}

function dismissAlert(toast) {
  if (toast.classList.contains("leaving")) return;
  if (document.hidden) {  // en segundo plano no se ve la salida (y los timers van con retraso)
    toast.remove();
    return;
  }
  toast.classList.add("leaving");
  setTimeout(() => toast.remove(), 180);
}

const dropAlertsFor = (symbol) => $("alerts").querySelectorAll(".alert").forEach((toast) => {
  if (toast.dataset.symbol === symbol) dismissAlert(toast);
});

function goToSignal(alert) {
  if (document.body.dataset.view === "history") setView("panel");
  ui.reveal = { id: alert.kind === "telegram" ? `tg-${alert.id}` : alert.id, until: Date.now() + 10000 };
  if (alert.symbol === state.symbolKey) renderSignals();
  else switchSymbol(alert.symbol);
}

// ---------- WebSocket ----------

// Versiones distintas. Si el servidor es más nuevo, la vieja es esta página (quedó en la caché del navegador): se
// recarga sola, una vez por versión para no entrar en un bucle. Si el viejo es el servidor, hay que reiniciarlo.
function checkVersion(version) {
  const pageOld = version > DASHBOARD_VERSION;
  if (pageOld) {
    try {
      if (sessionStorage.getItem("dashboard.reloadedFor") !== String(version)) {
        sessionStorage.setItem("dashboard.reloadedFor", String(version));
        location.reload();
        return;
      }
    } catch { /* sin almacenamiento: no se recarga sola; queda el aviso */ }
  }
  $("version-banner").hidden = version === DASHBOARD_VERSION;
  $("version-server-old").hidden = pageOld;
  $("version-page-old").hidden = !pageOld;
}

// Siempre a la vista: si las órdenes se simulan o se envían a MetaTrader.
function showMode(mode) {
  const badge = $("mode");
  badge.dataset.mode = mode;
  badge.textContent = mode === "simulado" ? "Modo simulado" : "Modo operar";
  badge.title = mode === "simulado" ? "Las órdenes se simulan: no llega ninguna a MetaTrader"
    : "Las órdenes se envían a MetaTrader";
}

function handleMessage(msg) {
  if (msg.type === "history") {
    checkVersion(msg.version);
    showMode(msg.mode);
    state.terminalLost = false;
    state.historyAt = Date.now();
    state.symbol = msg.symbol;
    $("symbol").textContent = msg.symbol;
    const symbolChanged = state.loadedSymbol !== msg.symbol_key;
    state.symbolKey = state.loadedSymbol = msg.symbol_key;
    state.mainSymbol = msg.main_symbol;
    state.utcOffset = msg.utc_offset ?? null;
    state.symbols = msg.symbols;
    localStorage.setItem(SYMBOL_KEY, msg.symbol_key);
    renderSymbols();
    if (symbolChanged) {  // las listas de este símbolo llegan enseguida
      state.signals = [];
      state.positions = [];
      state.watch = null;
      state.levels = null;
      state.selected = null;
      dropAlertsFor(msg.symbol_key);  // sus avisos sobran: ya se ven en la lista
    }
    if (msg.lot && (symbolChanged || !lotIsDirty())) {
      applyLot(msg.lot);
      setLotHint(lotHint());
    }
    document.title = `${msg.symbol} en vivo · MetaTrader 5`;
    setDigits(msg.digits);
    chart.applyOptions({ timeScale: { timeVisible: msg.timeframe !== "D1" } });
    candles.setData(msg.bars);
    barTimes = msg.bars.map((bar) => bar.time);
    state.lastBar = msg.bars.at(-1) || null;
    state.firstBarTime = msg.bars.length ? msg.bars[0].time : null;
    resetOlder();
    renderSignals();
    centerChart();
    setReloading(false);
    requestAnimationFrame(placeChartTools);
    maybeLoadOlder();
    hover = null;  // otra temporalidad: lo que había bajo el cursor ya no aplica
    if (state.chartZones?.timeframe !== msg.timeframe || state.chartZones?.symbol !== msg.symbol_key) {  // las nuevas llegan enseguida
      state.chartZones = null;
      zonesLayer.setZones([]);
      renderZoneToggles();
    }
    refreshLegend();
    renderWatch();  // los niveles de esta temporalidad
    renderLevels();
    renderTrend();
  } else if (msg.type === "update") {
    state.terminalLost = false;
    if ("broker_connected" in msg) state.brokerConnected = msg.broker_connected;
    if (msg.bars) {
      for (const bar of msg.bars) {
        candles.update(bar);
        if (!barTimes.length || bar.time > barTimes.at(-1)) barTimes.push(bar.time);
      }
      state.lastBar = msg.bars.at(-1);
      state.lastMoveAt = Date.now();
      refreshLegend();
    }
    if (msg.account) renderAccount(msg.account);
    if (msg.daily) renderDaily(msg.daily);
    if (msg.signals) state.signals = msg.signals;
    if (msg.positions) state.positions = msg.positions.map(asPositionItem);
    if (msg.telegram) renderTelegramAgent(state.telegram = msg.telegram);
    if (msg.zones_agent) renderZonesAgent(state.zonesAgent = msg.zones_agent);
    if (msg.backtest) {
      state.backtest = msg.backtest;
      renderSignals();
    }
    if (msg.auto_agent) renderAutoAgent(state.autoAgent = msg.auto_agent);
    if (msg.patterns_agent) {
      renderPatternsAgent(state.patternsAgent = msg.patterns_agent);
      renderSignals();  // el texto de la lista vacía depende de él
      renderWatch();    // apagado, no espera nada
    }
    if (msg.watch?.symbol === state.symbolKey) {
      state.watch = msg.watch;
      renderWatch();
      renderTrend();
    }
    if (msg.levels?.symbol === state.symbolKey) {
      state.levels = msg.levels;
      renderLevels();
    }
    if (msg.zones?.timeframe === state.timeframe && msg.zones.symbol === state.symbolKey) {
      state.chartZones = msg.zones;
      zonesLayer.setZones(visibleZones());
      renderZoneToggles();
    }
    if ("close_at_all" in msg) {
      state.closeAtAll = msg.close_at_all;
      renderCloseAtAll();
    }
    if (msg.signals || msg.positions || msg.telegram || "close_at_all" in msg) renderSignals();
    msg.alerts?.forEach(showAlert);
  } else if (msg.type === "status") {
    state.terminalLost = true;
  }
  renderStatus();
}

function connect() {
  clearTimeout(state.reconnectTimer);
  if (state.socket) {
    state.socket.onclose = null;
    state.socket.close();
  }
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${protocol}://${location.host}/ws?timeframe=${state.timeframe}${symbolQuery("&")}`);
  state.socket = socket;
  socket.onopen = () => { state.socketOpen = true; renderStatus(); };
  socket.onmessage = (event) => handleMessage(JSON.parse(event.data));
  socket.onclose = () => {
    state.socketOpen = false;
    renderStatus();
    state.reconnectTimer = setTimeout(connect, 2000);
  };
}

// "?symbol=EURUSD" para las peticiones del símbolo que estás viendo (vacío si aún no se sabe).
function symbolQuery(prefix = "?") {
  return state.symbolKey ? `${prefix}symbol=${encodeURIComponent(state.symbolKey)}` : "";
}

// Botones de símbolo (solo si la cuenta tiene más de uno).
function renderSymbols() {
  const nav = $("symbols");
  nav.hidden = state.symbols.length < 2;
  const keys = state.symbols.map((s) => s.key).join();
  if (nav.dataset.keys !== keys) {
    nav.dataset.keys = keys;
    nav.replaceChildren(...state.symbols.map((s) => {
      const button = el("button", null, s.key);
      button.type = "button";
      button.dataset.symbol = s.key;
      button.title = s.name === s.key ? s.key : `${s.key} (en Vantage: ${s.name})`;
      return button;
    }));
  }
  for (const button of nav.querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.symbol === state.symbolKey));
  }
  showCloseAtAllError(null);
  renderCloseAtAll();  // los TP1/TP2/TP3 son de cada símbolo
  renderAutoAgent();   // «Ejecutar solas» solo se ve con la gráfica del oro
}

$("symbols").addEventListener("click", (event) => {
  const symbol = event.target.closest("button")?.dataset.symbol;
  if (symbol && symbol !== state.symbolKey) switchSymbol(symbol);
});

function switchSymbol(symbol) {
  state.symbolKey = symbol;
  localStorage.setItem(SYMBOL_KEY, symbol);
  state.signals = [];
  state.positions = [];
  state.watch = null;
  renderWatch();
  renderTrend();
  state.levels = null;
  renderLevels();
  state.selected = null;
  renderSymbols();
  renderSignals();
  connect();
}

function selectTimeframe(tf) {
  state.timeframe = tf;
  localStorage.setItem(TIMEFRAME_KEY, tf);
  for (const button of $("timeframes").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.tf === tf));
  }
  renderTrend();      // la del símbolo ya está para las tres temporalidades
  renderCountdown();
}

$("timeframes").addEventListener("click", (event) => {
  const tf = event.target.closest("button")?.dataset.tf;
  if (!tf || tf === state.timeframe) return;
  selectTimeframe(tf);
  connect();
});

window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);

selectTimeframe(state.timeframe);
renderAutoAgent();
renderDaily();
applyTheme();
renderLegend(null);
renderStatus();
tickCountdown();
loadLot();
connect();
