import { PATTERNS } from "../data/patterns";
import type { Lesson, LessonStep } from "../lib/lesson";
import { manageStep } from "../lib/manageStep";
import { drawCandleTypes, drawSeries, drawTrade, drawTradeBack, drawTrend, phasesOf, priceRange } from "../lib/patternParts";
import { LEFT, RIGHT, at } from "../lib/scene";

const CANDLE_TYPES = [
  "Envolvente alcista: su cuerpo envuelve el de la vela anterior, que era bajista.",
  "Martillo: la mecha de abajo mide al menos 2 veces el cuerpo y cierra en el tercio de arriba de la vela.",
];
const TREND_STEP: LessonStep = {
  title: "Solo a favor de la tendencia",
  text: "La tendencia es la de la temporalidad de la señal (M15, M30 o H1). Es alcista si la EMA20 está por encima de la"
    + " EMA50 y la EMA50 está más arriba que 5 velas antes (los dos puntos). Entonces solo se buscan compras; con la"
    + " tendencia bajista, solo ventas, y sin tendencia, nada." };
const PATTERN_ENTRY_STEP: LessonStep = {
  title: "Entrada, SL y TPs",
  text: "Entra al cierre de la vela de confirmación (las compras, al Ask) si el spread no pasa del 10 % del ATR. SL a 2"
    + " ATR de la entrada: es el riesgo, 1R. TP1, TP2 y TP3 a 1R, 2R y 5R (TP3 queda más arriba, fuera del dibujo).",
  after: "Sale en «Posibles trades» con su probabilidad: el % de veces que el mismo patrón y dirección llegó a TP1 antes"
    + " que al SL en el historial de esa temporalidad. Este agente no abre nada solo: la aceptas tú, o la abre «Ejecutar"
    + " solas» si el backtest no da la estrategia por perdedora." };
const PATTERN_NOTE = "Velas inventadas para explicar, no datos reales. Las EMAs, el RSI, el ATR y cada movimiento del SL"
  + " son los que les calcula el propio bot.";

const GROUP_PATTERNS = "Pullback · RSI · Ruptura";
export const PATTERN_LESSONS: readonly Lesson[] = [
  {
    id: "pullback", group: GROUP_PATTERNS, name: "Pullback", title: "Pullback en tendencia",
    intro: "Una compra de ejemplo, paso a paso, con las reglas del agente «Pullback · RSI · Ruptura» (en M15, M30 y H1)."
      + " En ventas es lo"
      + " mismo al revés: la tendencia bajista y el máximo de una vela que sube hasta la EMA20.",
    note: PATTERN_NOTE,
    stagger: { 1: 110, 5: 480 },
    steps: [
      TREND_STEP,
      { title: "El retroceso toca la EMA20",
        text: "El precio retrocede y el mínimo de una vela llega a la EMA20 (en ventas, el máximo). Ese es el patrón: un"
          + " retroceso a la media dentro de la tendencia. Todavía no se entra: falta la confirmación." },
      { title: "Vela de confirmación",
        text: "Se entra con una vela alcista de confirmación: la del toque o una de las 2 siguientes, que cierre por encima"
          + " de la EMA20 con la tendencia aún alcista. Vale una de estas dos (a la derecha):",
        list: CANDLE_TYPES,
        after: "Aquí confirma la vela siguiente al toque, una envolvente. Si en esas 3 velas no hay confirmación, no hay"
          + " entrada. Cada patrón da como mucho una entrada." },
      PATTERN_ENTRY_STEP,
      manageStep(PATTERNS.pullback.exitR.toFixed(1)),
    ],
    draw: (scene) => {
      const d = PATTERNS.pullback;
      const n = d.bars.length - 1;
      const c = scene.chart(d.bars, priceRange(d), 12, 360);
      const ph = phasesOf([[0, d.pattern - 1, 1], [d.pattern, d.pattern, 2], [d.confirm, d.confirm, 3], [d.confirm + 1, n, 5]]);
      c.window(d.pattern, d.pattern + 2, "3 velas", "3");
      drawTradeBack(c, d, 4);
      drawSeries(scene, c, d, ph);
      drawTrend(scene, c, d, d.pattern - 1, d.pattern);
      // 2 · Toca la EMA20
      c.ring(d.pattern, "2", 0);
      c.dot(c.x(d.pattern), c.y(at(d.ema20, d.pattern)), "2", 0);
      scene.label(c.x(d.pattern), c.y(c.bar(d.pattern)[2]) + 24, "Toca la EMA20", "2", 0, "middle", "strong");
      // 3 · La envolvente
      c.ring(d.confirm, "3", 0);
      scene.label(c.x(d.confirm) + 12, c.y(c.bar(d.confirm)[3]) + 4, "Envolvente alcista", "3", 0, "start", "strong");
      drawCandleTypes(scene, "3", 1);
      drawTrade(scene, c, d, 4);
    },
  },
  {
    id: "rsi", group: GROUP_PATTERNS, name: "RSI", title: "Reversión RSI",
    intro: "Una compra de ejemplo, paso a paso, con las reglas del agente «Pullback · RSI · Ruptura» (en M15, M30 y H1)."
      + " En ventas es lo"
      + " mismo al revés: la tendencia bajista y el RSI por encima de 60.",
    note: PATTERN_NOTE,
    stagger: { 1: 140, 2: 360, 5: 480 },
    steps: [
      TREND_STEP,
      { title: "El RSI marca un retroceso fuerte",
        text: "Abajo, el RSI(14). Con la tendencia alcista suele moverse entre 40 y 80. Cuando una vela cierra con el RSI"
          + " por debajo de 40 (en ventas, por encima de 60), el retroceso es fuerte: ese es el patrón.",
        after: "No se espera a 30, la sobreventa clásica: con la tendencia a favor casi nunca llega (en 17 meses de M5 del"
          + " oro, una sola vez)." },
      { title: "Vela de confirmación",
        text: "Se entra con una vela alcista posterior (una de las 2 siguientes) con el RSI de vuelta en 40 o más y la"
          + " tendencia aún alcista. Vale una de estas dos (a la derecha):",
        list: CANDLE_TYPES,
        after: "Aquí el precio también tocó la EMA20, pero el Pullback no entra: la vela de confirmación cerró por debajo"
          + " de la EMA20. El RSI detecta los retrocesos más profundos." },
      PATTERN_ENTRY_STEP,
      manageStep(PATTERNS.rsi.exitR.toFixed(1)),
    ],
    draw: (scene) => {
      const d = PATTERNS.rsi;
      const n = d.bars.length - 1;
      const c = scene.chart(d.bars, priceRange(d), 12, 268);
      const ph = phasesOf([[0, 7, 1], [8, d.pattern, 2], [d.confirm, d.confirm, 3], [d.confirm + 1, n, 5]]);
      // El panel del RSI, de 20 a 90, con la zona por debajo de 40
      const P = { top: 288, bottom: 392, min: 20, max: 90 };
      const ry = (v: number) => P.bottom - ((v - P.min) / (P.max - P.min)) * (P.bottom - P.top);
      scene.add("rect", { x: LEFT, y: ry(40), width: RIGHT - LEFT, height: P.bottom - ry(40), className: "below" }, "2-", 0);
      c.window(d.confirm, d.confirm + 1, "2 velas", "3");
      drawTradeBack(c, d, 4);
      drawSeries(scene, c, d, ph);
      scene.add("line", { x1: LEFT, x2: RIGHT, y1: ry(40), y2: ry(40), className: "level" }, "2-", 0);
      scene.label(RIGHT + 6, ry(40) + 4, "40", "2-", 0);
      scene.label(RIGHT + 6, P.top + 14, "RSI(14)", "2-", 0);
      d.rsi.forEach((v, i) => {
        if (i === 0) return;
        const s = Math.max(2, at(ph.steps, i));
        scene.add("line", { x1: c.x(i - 1), x2: c.x(i), y1: ry(at(d.rsi, i - 1)), y2: ry(v), className: "rsi" }, `${s}-`,
          at(ph.steps, i) < 2 ? 0 : at(ph.orders, i));
      });
      drawTrend(scene, c, d, 7, 8);
      // 2 · El RSI baja de 40
      const p = d.pattern;
      c.ring(p, "2", p - 8);
      c.dot(c.x(p), ry(at(d.rsi, p)), "2", p - 8);
      scene.label(c.x(p) + 8, ry(at(d.rsi, p)) + 18, `RSI ${at(d.rsi, p).toFixed(1)}: bajo 40`, "2", p - 8, "start", "strong");
      // 3 · La envolvente, con el RSI de vuelta sobre 40
      c.ring(d.confirm, "3", 0);
      c.dot(c.x(d.confirm), ry(at(d.rsi, d.confirm)), "3", 0);
      scene.label(c.x(d.confirm) + 10, ry(at(d.rsi, d.confirm)) - 6, `RSI ${at(d.rsi, d.confirm).toFixed(1)}: vuelve sobre 40`, "3", 0,
        "start", "strong");
      scene.label(c.x(d.confirm) + 12, c.y(c.bar(d.confirm)[3]) + 4, "Envolvente alcista", "3", 0, "start", "strong");
      drawCandleTypes(scene, "3", 1);
      drawTrade(scene, c, d, 4);
    },
  },
  {
    id: "breakout", group: GROUP_PATTERNS, name: "Ruptura", title: "Ruptura de rango",
    intro: "Una compra de ejemplo, paso a paso, con las reglas del agente «Pullback · RSI · Ruptura» (en M15, M30 y H1)."
      + " En ventas es lo"
      + " mismo al revés: la tendencia bajista y un cierre por debajo del mínimo de las 20 velas anteriores.",
    note: PATTERN_NOTE,
    stagger: { 1: 100, 4: 500, 6: 480 },
    steps: [
      TREND_STEP,
      { title: "El máximo de las 20 velas anteriores",
        text: "Para cada vela se mira el máximo de las 20 anteriores (en ventas, el mínimo): el techo del rango en el que"
          + " se movía el precio." },
      { title: "La ruptura",
        text: "Una vela cierra por encima de ese máximo: el precio sale del rango a favor de la tendencia. Ese es el"
          + " patrón. Cuenta el cierre: una mecha que lo pasa y vuelve a bajar no es ruptura." },
      { title: "Vela de confirmación",
        text: "La de la ruptura o una de las 2 siguientes, alcista, con el cierre aún por encima del nivel roto y la"
          + " tendencia alcista. Vale una de estas dos (a la derecha):",
        list: CANDLE_TYPES,
        after: "Aquí la vela de la ruptura no confirma (la anterior también era alcista, así que no la envuelve) y confirma"
          + " la envolvente dos velas después. Se probó una «vela de fuerza» (cuerpo grande que cierra sobre el máximo"
          + " anterior) como confirmación y empeoraba la Ruptura: es perseguir el precio." },
      PATTERN_ENTRY_STEP,
      manageStep(PATTERNS.breakout.exitR.toFixed(1)),
    ],
    draw: (scene) => {
      const d = PATTERNS.breakout;
      const n = d.bars.length - 1;
      const p = d.pattern;
      const c = scene.chart(d.bars, priceRange(d), 12, 360);
      const ph = phasesOf([[0, p - 1, 1], [p, p, 3], [p + 1, d.confirm, 4], [d.confirm + 1, n, 6]]);
      c.window(p - 20, p - 1, "20 velas", "2");
      c.window(p, p + 2, "3 velas", "4");
      drawTradeBack(c, d, 5);
      drawSeries(scene, c, d, ph);
      drawTrend(scene, c, d, p - 1, p);
      // 2 · El máximo de las 20 anteriores (la vela que lo marca, resaltada)
      const top = d.bars.slice(p - 20, p).reduce((best, b, k) => (b[1] > c.bar(best)[1] ? p - 20 + k : best), p - 20);
      c.hline(c.x(p - 20) - c.stepX / 2, c.x(p) + c.stepX / 2, d.level, "level", "2-4", 0);
      c.ring(top, "2", 0);
      scene.label(c.x(top) + 12, c.y(d.level) - 8, "Máximo de las 20 anteriores", "2", 0, "start", "strong");
      // 3 · La ruptura
      c.ring(p, "3", 0);
      scene.label(c.x(p), c.y(c.bar(p)[1]) - 12, "Cierra por encima", "3", 0, "middle", "strong");
      // 4 · La envolvente
      c.ring(d.confirm, "4", 1);
      scene.label(c.x(d.confirm) + 12, c.y(c.bar(d.confirm)[3]) + 4, "Envolvente alcista", "4", 1, "start", "strong");
      drawCandleTypes(scene, "4", 2);
      drawTrade(scene, c, d, 5);
    },
  },
];
