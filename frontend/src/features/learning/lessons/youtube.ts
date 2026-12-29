import type { Lesson } from "../lib/lesson";
import { type Bar, RIGHT, type Scene, type SceneChart, at } from "../lib/scene";

/** Las estrategias de los videos de El Sensei y Alex Ruiz que pasaron el backtest (más del 70 % de los remuestreos
 * con ganancia). Cada una es un agente. El estudio está en `docs/estudios/ESTRATEGIAS-YOUTUBE.md`. */
export const GROUP_YOUTUBE = "Estrategias de YouTube";

/** [apertura, máximo, mínimo, cierre] y el paso en el que aparece. */
type StepBar = readonly [...Bar, step: number];

const NOTE = "Velas inventadas para explicar, no datos reales. Las reglas salen del video; donde el video deja algo «a"
  + " ojo», el backtest lo fija con un número, como se explica en cada paso.";
const AGENT = "Ya es un agente: su casilla está en «Agentes activos», solo en los símbolos en los que pasa. Para la regla"
  + " del bot (95 % de los remuestreos y que el azar no la iguale) sale «sin confirmar», que no la frena: el agente solo"
  + " deja de abrir lo «no rentable».";

function candles(c: SceneChart, bars: readonly StepBar[]): void {
  const firstOfStep: Record<number, number> = {};
  bars.forEach(([, , , , s], i) => c.candle(i, `${s}-`, i - (firstOfStep[s] ??= i)));
}

const ohlc = (bars: readonly StepBar[]): Bar[] => bars.map(([open, high, low, close]) => [open, high, low, close]);

/** Una línea quebrada por los valores de cada vela, como la de una media móvil. */
function curve(scene: Scene, c: SceneChart, values: readonly number[], className: string, steps: string): void {
  values.forEach((value, i) => {
    if (i === 0) return;
    const shape = { x1: c.x(i - 1), x2: c.x(i), y1: c.y(at(values, i - 1)), y2: c.y(value), className };
    scene.add("line", shape, steps, i);
  });
}

function boxLesson(): Lesson {
  const BARS: readonly StepBar[] = [
    [70, 71, 69, 70.5, 1], [70.5, 71.5, 69.8, 71, 1], [71, 71.4, 70, 70.4, 1],
    [70.4, 74, 69, 73, 1],                                       // 3: la vela de las 9:30 en M15
    [73, 74.6, 72.6, 74.4, 2],                                   // 4: primer cierre fuera, por arriba
    [74.4, 75.6, 74, 75.2, 3], [75.2, 75.4, 73.6, 73.8, 3],      // 6: vuelve a tocar la caja
    [73.8, 76.2, 73.5, 76, 4],                                   // 7: envolvente alcista: entrada
    [76, 78, 75.6, 77.6, 5], [77.6, 80, 77.2, 79.6, 5], [79.6, 81.4, 79, 81.2, 5],
  ];
  const BOX = 3;
  const [, HIGH, LOW] = at(BARS, BOX);
  const MID = (HIGH + LOW) / 2;
  const ENTRY_BAR = 7;
  const ENTRY = at(BARS, ENTRY_BAR)[3];
  const TP = ENTRY + (HIGH - LOW);
  return {
    id: "caja-930", group: GROUP_YOUTUBE, name: "La Caja de las 9:30",
    title: "La Caja de las 9:30: ruptura, retesteo y vela envolvente",
    intro: "Una compra de ejemplo con los pasos del video de El Sensei «Esta Nueva Estrategia De Trading Está Creando Ricos"
      + " (La Caja)». En ventas es lo mismo al revés. Es la que mejor salió en el oro.",
    note: NOTE,
    stagger: { 1: 120, 5: 200 },
    steps: [
      { title: "La vela de las 9:30 de Nueva York, en M15",
        text: "Se opera de 8:00 a 12:00 de Nueva York. A las 9:30 abre la bolsa de Nueva York: esa vela de M15 (de 9:30 a"
          + " 9:45) se encierra en una caja, de la punta de la mecha de arriba a la de abajo. La caja decide si se compra o"
          + " se vende." },
      { title: "Primer cierre fuera de la caja, en M3",
        text: "Cuando cierra la vela de las 9:30 se baja a M3 y se espera a que una vela cierre fuera de la caja. Si cierra"
          + " por arriba se buscan compras; por abajo, ventas. Si antes de entrar cierra fuera por el otro lado, ese día no"
          + " se opera." },
      { title: "El precio vuelve a tocar la caja",
        text: "No se entra en la ruptura: se espera a que el precio vuelva y toque la caja (el retesteo). Si se va sin"
          + " volver, no hay operación." },
      { title: "Vela envolvente: entrada",
        text: "Después del toque, una vela en la dirección de la ruptura que envuelve por completo a la anterior: abre en"
          + " su cierre o más allá, cierra más allá de su apertura y es más grande. Se entra al cierre de esa vela. Si no"
          + " llega la envolvente, no se opera." },
      { title: "SL en la mitad de la caja y TP del tamaño de la caja",
        text: "El SL va en el 50 % de la caja. El TP, a la distancia del tamaño de la caja: se «copia» la caja encima de la"
          + " entrada. Si a las 16:00 sigue abierta, el agente la cierra a mercado (el video dice cerrarla si se queda"
          + " parada)." },
      { title: "¿Es rentable? Lo que dio el backtest",
        text: "Backtest con Monte Carlo con las velas reales de MetaTrader, con el spread de cada vela y lotaje 0,01:",
        list: [
          "XAUUSD con la confirmación en M5 (16 meses), como la opera el agente: +195,56 $ en 154 trades, el 46 %"
            + " ganadores. Gana en el 85 % de los remuestreos, pero casi todo en la primera mitad.",
          "XAUUSD con la confirmación en M3 (unos 104 días de velas): +137,65 $ en 42 trades y el 95 % de los"
            + " remuestreos. El agente usa M5 porque de M3 hay poco historial.",
          "Sin el cierre de las 16:00 baja al 65 %: por eso el agente cierra a esa hora. BTCUSD y EURUSD pierden.",
        ],
        after: `Pasa el 70 % en el oro con las dos temporalidades. ${AGENT}` },
    ],
    draw: (scene) => {
      const c = scene.chart(ohlc(BARS), { min: 66, max: 84 }, 12, 380);
      const { x, y, stepX } = c;
      c.window(BOX + 1, BARS.length - 1, "M3, hasta las 12:00", "2-", 0);
      c.box(x(BOX) - stepX / 2, RIGHT, HIGH, LOW, "zone ob", "1-", 1);
      c.box(x(ENTRY_BAR), RIGHT, ENTRY, MID, "risk", "5-", 0);
      c.box(x(ENTRY_BAR), RIGHT, TP, ENTRY, "reward", "5-", 0);
      candles(c, BARS);
      scene.label(x(BOX), y(HIGH) - 8, "Caja de las 9:30 (M15)", "1-", 2, "middle", "strong");
      c.ring(4, "2", 0);
      scene.label(x(4), 392, "Cierra fuera", "2-", 1, "middle", "strong");
      c.ring(6, "3", 1);
      scene.label(x(6), y(LOW) + 14, "Toca la caja", "3-", 1, "middle");
      c.ring(ENTRY_BAR, "4", 0);
      c.dot(x(ENTRY_BAR), y(ENTRY), "4-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, ENTRY, "entry", "4-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, MID, "sl", "5-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, TP, "tp", "5-", 2);
      scene.label(RIGHT + 6, y(ENTRY) + 4, "Entrada", "4-", 1, "start", "strong");
      scene.label(RIGHT + 6, y(MID) + 4, "SL · 50 %", "5-", 1);
      scene.label(RIGHT + 6, y(TP) + 4, "TP · caja", "5-", 2);
    },
  };
}

function scalpLesson(): Lesson {
  const BARS: readonly StepBar[] = [
    [69, 70, 68.4, 69.6, 1], [69.6, 70.4, 69, 69.4, 1],
    [69.4, 72, 68, 71.4, 1],                                     // 2: la vela de las 9:30 en M5
    [71.4, 73.2, 71.2, 73, 2],                                   // 3: cierra fuera
    [73, 73.4, 71.6, 72.8, 3],                                   // 4: vuelve al nivel y cierra fuera: entrada
    [72.8, 74.6, 72.6, 74.4, 4], [74.4, 76, 74, 75.8, 4], [75.8, 77, 75.2, 76.8, 4], [76.8, 78.8, 76.4, 78.6, 4],
  ];
  const RANGE = 2;
  const [, HIGH, LOW] = at(BARS, RANGE);
  const MID = (HIGH + LOW) / 2;
  const ENTRY_BAR = 4;
  const ENTRY = at(BARS, ENTRY_BAR)[3];
  const TP = ENTRY + 2 * (ENTRY - MID);
  return {
    id: "scalping-935", group: GROUP_YOUTUBE, name: "Scalping de las 9:35",
    title: "Scalping de las 9:35: ruptura del rango y retesteo",
    intro: "Una compra de ejemplo con los pasos del video de El Sensei «Estrategia de Scalping de 5 Minutos (Que"
      + " Realmente Funciona)». En ventas es lo mismo al revés.",
    note: NOTE,
    stagger: { 1: 150, 4: 200 },
    steps: [
      { title: "Máximo y mínimo de la vela de las 9:30, en M5",
        text: "A las 9:35 de Nueva York cierra la primera vela de 5 minutos de la bolsa. Se marcan su máximo y su mínimo:"
          + " los dos únicos niveles del día. Se opera hasta las 12:00." },
      { title: "Una vela de M5 cierra fuera del rango",
        text: "Se espera a que una vela de 5 minutos cierre por encima del máximo (compras) o por debajo del mínimo"
          + " (ventas). Todavía no se entra: el video insiste en no entrar por miedo a perder el movimiento." },
      { title: "Retesteo válido: entrada",
        text: "El precio vuelve a tocar el nivel roto, pero la vela cierra fuera, no dentro del rango. Eso es el retesteo"
          + " válido y se entra a su cierre. Si antes una vela cierra por debajo de la mitad del rango, se descarta." },
      { title: "SL en la mitad del rango y TP a 2R",
        text: "El SL va en el 50 % del rango (el video lo marca con Fibonacci). Por cada dólar de riesgo se buscan dos: TP"
          + " a 2R. Si a las 16:00 sigue abierta, el agente la cierra." },
      { title: "¿Es rentable? Lo que dio el backtest",
        text: "Backtest con Monte Carlo con las velas reales de MetaTrader, con el spread de cada vela y lotaje 0,01:",
        list: [
          "XAUUSD en M5 (16 meses): +270,63 $ en 224 trades, el 38 % ganadores. Gana en el 87 % de los remuestreos y el"
            + " azar la iguala solo en el 3 %, pero la segunda mitad pierde 50,98 $.",
          "EURUSD y BTCUSD pierden.",
        ],
        after: `Pasa el 70 % en el oro. ${AGENT}` },
    ],
    draw: (scene) => {
      const c = scene.chart(ohlc(BARS), { min: 64, max: 82 }, 12, 380);
      const { x, y, stepX } = c;
      c.box(x(ENTRY_BAR), RIGHT, ENTRY, MID, "risk", "4-", 0);
      c.box(x(ENTRY_BAR), RIGHT, TP, ENTRY, "reward", "4-", 0);
      candles(c, BARS);
      c.hline(x(RANGE) - stepX / 2, RIGHT, HIGH, "level", "1-", 1);
      c.hline(x(RANGE) - stepX / 2, RIGHT, LOW, "level", "1-", 2);
      scene.label(x(0) - stepX / 2, y(HIGH) - 8, "Máximo de la vela de las 9:30", "1-", 1);
      scene.label(x(0) - stepX / 2, y(LOW) + 16, "Mínimo", "1-", 2);
      c.ring(3, "2", 0);
      scene.label(x(3), 392, "Cierra fuera", "2-", 1, "middle", "strong");
      c.ring(ENTRY_BAR, "3", 0);
      c.dot(x(ENTRY_BAR), y(ENTRY), "3-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, ENTRY, "entry", "3-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, MID, "sl", "4-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, TP, "tp", "4-", 2);
      scene.label(RIGHT + 6, y(ENTRY) + 4, "Entrada", "3-", 1, "start", "strong");
      scene.label(RIGHT + 6, y(MID) + 4, "SL · 50 %", "4-", 1);
      scene.label(RIGHT + 6, y(TP) + 4, "TP · 2R", "4-", 2);
    },
  };
}

function rsiLesson(): Lesson {
  const BARS: readonly StepBar[] = [
    [70, 71, 68.8, 69.2, 1], [69.2, 69.6, 66.2, 66.8, 1], [66.8, 69.4, 66.6, 69, 1], [69, 72, 68.8, 71.6, 1],
    [71.6, 73.4, 71.2, 72.8, 1], [72.8, 73, 70.4, 70.8, 1], [70.8, 71, 68.4, 68.6, 1], [68.6, 68.8, 66.8, 67.2, 1],
    [67.2, 67.6, 66, 66.4, 2],                                   // 8: llega al soporte con el RSI bajo 30
    [66.4, 68.8, 66.2, 68.6, 3],                                 // 9: vela de giro: entrada
    [68.6, 70.6, 68.4, 70.4, 4], [70.4, 72.6, 70, 72.4, 4], [72.4, 74.2, 72, 74, 4],
  ];
  const RSI = [48, 34, 45, 58, 63, 50, 40, 31, 26, 38, 50, 58, 64];
  const SUPPORT = { i: 1, price: at(BARS, 1)[2] };
  const TOUCH = 8;
  const ENTRY_BAR = 9;
  const ENTRY = at(BARS, ENTRY_BAR)[3];
  const SL = Math.min(...BARS.slice(ENTRY_BAR - 3, ENTRY_BAR + 1).map(([, , low]) => low));
  const TP = ENTRY + 2 * (ENTRY - SL);
  return {
    id: "rsi-soporte", group: GROUP_YOUTUBE, name: "RSI con soporte",
    title: "RSI de Alex Ruiz: sobreventa, soporte y vela de giro",
    intro: "Una compra de ejemplo con los pasos del video de Alex Ruiz «El Trading Con RSI Nunca Ha Sido Tan Fácil». En"
      + " ventas es lo mismo al revés: sobrecompra (RSI sobre 70), resistencia y vela de giro bajista.",
    note: NOTE,
    stagger: { 1: 90 },
    steps: [
      { title: "Un soporte, en H1",
        text: "Se opera en H1. Un soporte es un mínimo anterior donde el precio ya se dio la vuelta. El backtest toma los"
          + " mínimos de swing de las últimas 150 velas (una vela con las 2 de cada lado más altas)." },
      { title: "El RSI en sobreventa, sobre el soporte",
        text: "El RSI(14) baja de 30 (sobreventa) justo cuando el precio llega al soporte: a menos del 15 % del recorrido de"
          + " las últimas 14 velas. Solo el RSI no basta: el video avisa que en tendencia se queda sobrevendido mucho"
          + " tiempo y salta un stop tras otro." },
      { title: "Vela de giro: entrada",
        text: "Hace falta la tercera señal: una vela alcista que cierra por encima del máximo de la anterior. Se entra a su"
          + " cierre. Sin las tres cosas (sobreventa, soporte y vela de giro) no se opera." },
      { title: "SL bajo los mínimos y TP a 2R",
        text: "El SL va bajo el mínimo de las últimas 4 velas y el TP, a 2R (rentabilidad-riesgo de 2 a 1), como en el"
          + " video." },
      { title: "¿Es rentable? Lo que dio el backtest",
        text: "Backtest con Monte Carlo con las velas reales de MetaTrader, con el spread de cada vela y lotaje 0,01:",
        list: [
          "XAUUSD en H1 (16 meses): +253,62 $ en 67 trades, el 36 % ganadores. Gana en el 75 % de los remuestreos y en las"
            + " dos mitades.",
          "EURUSD y BTCUSD pierden.",
        ],
        after: `Pasa el 70 % en el oro. Tu agente de patrones ya usa el RSI, pero a favor de la tendencia y sin soporte. ${AGENT}` },
    ],
    draw: (scene) => {
      const c = scene.chart(ohlc(BARS), { min: 62, max: 78 }, 12, 270);
      const { x, y, stepX } = c;
      const ry = (value: number) => 380 - (value / 100) * 90;
      c.box(x(ENTRY_BAR), RIGHT, ENTRY, SL, "risk", "4-", 0);
      c.box(x(ENTRY_BAR), RIGHT, TP, ENTRY, "reward", "4-", 0);
      candles(c, BARS);
      c.hline(x(SUPPORT.i) - stepX / 2, RIGHT, SUPPORT.price, "level", "1-", 1);
      scene.label(x(SUPPORT.i) + 8, y(SUPPORT.price) + 16, "Soporte", "1-", 1, "start", "strong");
      // RSI abajo, con las líneas de 30 y 70
      for (const level of [30, 70]) {
        scene.add("line", { x1: x(0) - stepX / 2, x2: RIGHT, y1: ry(level), y2: ry(level), className: "level" }, "1-", 2);
        scene.label(RIGHT + 6, ry(level) + 4, String(level), "1-", 2);
      }
      scene.label(x(0) - stepX / 2, 286, "RSI(14)", "1-", 2);
      RSI.forEach((value, i) => {
        if (i === 0) return;
        const step = at(BARS, i)[4];
        scene.add("line", { x1: x(i - 1), x2: x(i), y1: ry(at(RSI, i - 1)), y2: ry(value), className: "rsi" }, `${step}-`, i);
      });
      c.dot(x(TOUCH), ry(at(RSI, TOUCH)), "2-", 0);
      c.ring(TOUCH, "2", 0);
      scene.label(x(TOUCH) + 8, ry(at(RSI, TOUCH)) + 14, "RSI bajo 30", "2-", 1, "start", "strong");
      c.ring(ENTRY_BAR, "3", 0);
      c.dot(x(ENTRY_BAR), y(ENTRY), "3-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, ENTRY, "entry", "3-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, SL, "sl", "4-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, TP, "tp", "4-", 2);
      scene.label(RIGHT + 6, y(ENTRY) + 4, "Entrada", "3-", 1, "start", "strong");
      scene.label(RIGHT + 6, y(SL) + 12, "SL", "4-", 1);
      scene.label(RIGHT + 6, y(TP) + 4, "TP · 2R", "4-", 2);
    },
  };
}

function emaPullbackLesson(): Lesson {
  const BARS: readonly StepBar[] = [
    [66, 67.4, 65.6, 67, 1], [67, 69, 66.8, 68.6, 1], [68.6, 70.6, 68.4, 70.2, 1], [70.2, 71.4, 69.8, 71, 1],
    [71, 71.2, 69.2, 69.4, 2], [69.4, 69.6, 67.2, 67.4, 2],      // retroceso hacia la EMA 50
    [67.4, 68.6, 66.9, 68.4, 3],                                 // 6: toca la EMA y cierra encima, alcista: entrada
    [68.4, 69.6, 68.2, 69.4, 4], [69.4, 70.8, 69.2, 70.6, 4], [70.6, 71.8, 70.4, 71.6, 4], [71.6, 72.4, 71.2, 72.2, 4],
  ];
  const EMA = [64, 64.5, 65, 65.5, 66, 66.5, 67, 67.4, 67.8, 68.2, 68.6];
  const ENTRY_BAR = 6;
  const ENTRY = at(BARS, ENTRY_BAR)[3];
  const SL = Math.min(...BARS.slice(ENTRY_BAR - 5, ENTRY_BAR + 1).map(([, , low]) => low));
  const TP = ENTRY + 2 * (ENTRY - SL);
  return {
    id: "ema50-pullback", group: GROUP_YOUTUBE, name: "EMA 50 y pullback",
    title: "EMA 50 en H1 y pullback a la EMA 50 en M5",
    intro: "Una compra de ejemplo con la idea del video de Alex Ruiz «Estrategia De Trading Con Media Móvil De 50 Y"
      + " Fibonacci En 1 Minuto»: la EMA 50 en cada temporalidad, impulso, pullback y continuación. En ventas es al revés.",
    note: NOTE,
    stagger: { 1: 120 },
    steps: [
      { title: "La tendencia, en H1",
        text: "La EMA de 50 velas en H1 marca la dirección: si la última vela de H1 cerró por encima, solo compras; por"
          + " debajo, solo ventas. El video usa H1 para la dirección, M5 para la estructura y M1 para entrar; el backtest"
          + " entra en M5, porque el terminal solo da unos 100 días de M1." },
      { title: "En M5, el precio retrocede hacia su EMA 50",
        text: "En M5 el precio va por encima de su propia EMA 50 (impulso) y vuelve hacia ella (pullback)." },
      { title: "Toca la EMA y cierra encima: entrada",
        text: "Una vela que toca la EMA 50 con la mecha, cierra por encima y es alcista: ahí sigue la tendencia y se entra"
          + " a su cierre. Como mucho una entrada cada hora." },
      { title: "SL bajo los últimos mínimos y TP a 2R",
        text: "El SL va bajo el mínimo de las últimas 6 velas y el TP, a 2R. El video gestiona la salida con Fibonacci y la"
          + " EMA; el backtest usa un TP fijo para poder medirlo." },
      { title: "¿Es rentable? Lo que dio el backtest",
        text: "Backtest con Monte Carlo con las velas reales de MetaTrader, con el spread de cada vela y lotaje 0,01:",
        list: [
          "XAUUSD (16 meses): +552,63 $ en 1610 trades, el 32 % ganadores. Gana en el 82 % de los remuestreos y el azar la"
            + " iguala solo en el 0,2 %, pero la segunda mitad pierde 99,14 $.",
          "EURUSD y BTCUSD pierden.",
        ],
        after: `Pasa el 70 % en el oro. Se parece a tu Pullback, que usa la EMA 20 y la tendencia de la misma temporalidad. ${AGENT}` },
    ],
    draw: (scene) => {
      const c = scene.chart(ohlc(BARS), { min: 62, max: 76 }, 12, 380);
      const { x, y } = c;
      c.box(x(ENTRY_BAR), RIGHT, ENTRY, SL, "risk", "4-", 0);
      c.box(x(ENTRY_BAR), RIGHT, TP, ENTRY, "reward", "4-", 0);
      scene.label(x(0), 30, "H1: cierra sobre su EMA 50 → solo compras", "1-", 0, "start", "strong");
      curve(scene, c, EMA, "ema slow", "1-");
      scene.label(x(1), y(at(EMA, 1)) + 18, "EMA 50 (M5)", "1-", 1);
      candles(c, BARS);
      c.ring(ENTRY_BAR, "3", 0);
      c.dot(x(ENTRY_BAR), y(at(EMA, ENTRY_BAR)), "3-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, ENTRY, "entry", "3-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, SL, "sl", "4-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, TP, "tp", "4-", 2);
      scene.label(x(4), 392, "Pullback", "2-", 0, "middle", "strong");
      scene.label(RIGHT + 6, y(ENTRY) + 4, "Entrada", "3-", 1, "start", "strong");
      scene.label(RIGHT + 6, y(SL) + 12, "SL", "4-", 1);
      scene.label(RIGHT + 6, y(TP) + 4, "TP · 2R", "4-", 2);
    },
  };
}

function emaPivotsLesson(): Lesson {
  const BARS: readonly StepBar[] = [
    [71, 71.4, 69.8, 70.2, 1], [70.2, 70.8, 69.2, 69.6, 1], [69.6, 70.4, 68.8, 70, 1], [70, 70.8, 69.4, 70.6, 1],
    [70.6, 72.2, 70.4, 72, 2],                                   // 4: cruza la EMA 50 hacia arriba: compra
    [72, 73.6, 71.8, 73.4, 4], [73.4, 75, 73, 74.6, 4], [74.6, 76.4, 74.2, 76, 4], [76, 77, 75.4, 76.6, 4],
    [76.6, 78, 76.2, 77.6, 4], [77.6, 78, 75.6, 75.8, 4],
    [75.8, 76, 73.2, 73.6, 4],
  ];
  const EMA = [72, 71.8, 71.6, 71.4, 71.3, 71.4, 71.7, 72.1, 72.6, 73.1, 73.6, 74];
  const ENTRY_BAR = 4;
  const ENTRY = at(BARS, ENTRY_BAR)[3];
  const SL = Math.min(...BARS.slice(0, ENTRY_BAR + 1).map(([, , low]) => low));
  const ONE_R = ENTRY + (ENTRY - SL);
  const TP = ENTRY + 1.5 * (ENTRY - SL);
  const PIVOTS = [{ price: 66.4, name: "Pivote" }, { price: 79.4, name: "R1" }];
  const EXIT_BAR = 8; // llega al TP
  return {
    id: "ema50-pivotes", group: GROUP_YOUTUBE, name: "EMA 50 y pivotes",
    title: "Los 2 indicadores: EMA 50 y puntos pivote",
    intro: "Una compra de ejemplo con los dos indicadores del video de Alex Ruiz «Los ÚNICOS 2 Indicadores Que Uso Para"
      + " Ganar 74.92%»: la EMA 50 para entrar y los puntos pivote para saber cuándo no entrar.",
    note: NOTE,
    stagger: { 1: 120, 4: 160 },
    steps: [
      { title: "La EMA 50, en H1",
        text: "Por encima de la EMA de 50 velas la tendencia es alcista; por debajo, bajista. El backtest usa H1." },
      { title: "El precio cruza la EMA: entrada",
        text: "Cuando una vela cierra por encima de la EMA 50 y la anterior cerró por debajo, se compra al cierre. Si la"
          + " cruza hacia abajo, se vende." },
      { title: "Los puntos pivote: cuándo no entrar",
        text: "Los pivotes salen del máximo, el mínimo y el cierre del día anterior: el pivote, R1 encima y S1 debajo."
          + " Muchos sistemas los usan, así que el precio suele frenar ahí. Si hay uno entre la entrada y 1R, no se entra:"
          + " el video dice que saber cuándo no entrar importa tanto como saber cuándo entrar." },
      { title: "SL bajo los mínimos y TP a 1,5R",
        text: "El SL va bajo el mínimo de las últimas 11 velas y el TP, a 1,5 veces el riesgo. El video sale cuando una vela"
          + " cierra al otro lado de la EMA; el agente usa un TP fijo, que el bot sí sabe gestionar y que también pasó." },
      { title: "¿Es rentable? Lo que dio el backtest",
        text: "Backtest con Monte Carlo con las velas reales de MetaTrader, con el spread de cada vela y lotaje 0,01:",
        list: [
          "BTCUSD en H1 (11 meses), con el TP a 1,5R: +178,64 $ en 174 trades, el 44 % ganadores. Gana en el 84 % de los"
            + " remuestreos, el azar la iguala solo en el 2 % y gana en las dos mitades.",
          "Con la salida del video (cruzar la EMA): 85 % en BTCUSD. Con el TP a 2R o 3R pierde.",
          "XAUUSD gana 480,68 $ pero solo en el 67 % de los remuestreos; EURUSD pierde.",
        ],
        after: `Pasa el 70 % en BTCUSD. ${AGENT}` },
    ],
    draw: (scene) => {
      const c = scene.chart(ohlc(BARS), { min: 64, max: 82 }, 12, 380);
      const { x, y } = c;
      c.box(x(ENTRY_BAR), RIGHT, ENTRY, SL, "risk", "4-", 0);
      c.box(x(ENTRY_BAR), RIGHT, ONE_R, ENTRY, "reward", "3-", 1);
      curve(scene, c, EMA, "ema slow", "1-");
      scene.label(x(0), y(at(EMA, 0)) - 8, "EMA 50 (H1)", "1-", 1);
      candles(c, BARS);
      c.ring(ENTRY_BAR, "2", 0);
      c.dot(x(ENTRY_BAR), y(ENTRY), "2-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, ENTRY, "entry", "2-", 1);
      scene.label(RIGHT + 6, y(ENTRY) + 4, "Entrada", "2-", 1, "start", "strong");
      PIVOTS.forEach(({ price, name }, i) => {
        c.hline(x(0), RIGHT, price, "level", "3-", i + 2);
        scene.label(RIGHT + 6, y(price) + 4, name, "3-", i + 2);
      });
      scene.label(RIGHT + 6, y(ONE_R) + 4, "1R: sin pivotes", "3-", 4);
      c.box(x(ENTRY_BAR), RIGHT, TP, ONE_R, "reward", "4-", 0);
      c.hline(x(ENTRY_BAR), RIGHT, SL, "sl", "4-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, TP, "tp", "4-", 2);
      scene.label(RIGHT + 6, y(SL) + 12, "SL", "4-", 1);
      scene.label(RIGHT + 6, y(TP) + 4, "TP · 1,5R", "4-", 2);
      c.ring(EXIT_BAR, "4", 3);
      scene.label(x(EXIT_BAR), 392, "Llega al TP", "4-", 4, "middle", "strong");
    },
  };
}

export function youtubeLessons(): Lesson[] {
  return [boxLesson(), scalpLesson(), rsiLesson(), emaPullbackLesson(), emaPivotsLesson()];
}
