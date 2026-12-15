import { MONTE_CARLO } from "../data/monteCarlo";
import { cumulative, dollars, exactPercent, money, roundPercent, thousands } from "../lib/figures";
import type { Lesson } from "../lib/lesson";
import { LEFT, type Steps, WIDTH, at } from "../lib/scene";

/** La peor caída desde un máximo: de dónde a dónde, y en qué trades. */
function deepestFall(curve: readonly number[]): { peak: number; peakAt: number; low: number; lowAt: number } {
  let deepest = { peak: 0, peakAt: 0, low: 0, lowAt: 0 };
  let best = { value: 0, at: 0 };
  curve.forEach((value, index) => {
    if (value > best.value) best = { value, at: index };
    if (best.value - value > deepest.peak - deepest.low) {
      deepest = { peak: best.value, peakAt: best.at, low: value, lowAt: index };
    }
  });
  return deepest;
}

/** Cómo decide el bot si una estrategia es rentable. */
export function monteCarloLesson(): Lesson {
  const d = MONTE_CARLO;
  const n = d.trades.length;
  const [half1, half2] = d.halves;
  const losers = d.trades.filter((v) => v < 0).length;
  const tradesOf = (resample: number) => at(d.idx, resample).map((k) => at(d.trades, k));
  const counts = d.trades.map((_, k) => at(d.idx, 0).filter((j) => j === k).length);
  const resample1 = cumulative(tradesOf(0));
  const resample1Total = at(resample1, n);
  return {
    id: "montecarlo", group: "Backtest y probabilidad", name: "Monte Carlo", title: "Backtest con Monte Carlo: ¿es rentable?",
    intro: "Cómo decide el bot si una estrategia gana dinero, paso a paso con 60 trades de ejemplo. Lo"
      + " hace cada 3 horas, y al arrancar, con cada estrategia de cada símbolo en M15, M30 y H1 y con cada canal de Telegram.",
    note: "Trades inventados para explicar, no datos reales (con 0.01 lotes: 1R = $10). El remuestreo, el histograma, la"
      + " caída y la prueba contra el azar son los que les calcula el propio bot.",
    stagger: { 1: 60, 2: 60, 3: 90, 4: 300, 5: 90, 6: 400, 7: 450 },
    steps: [
      { title: "El backtest",
        text: "El bot repasa el historial de MetaTrader vela a vela, con las mismas reglas que en vivo y sin mirar el"
          + " futuro: dónde habría entrado la estrategia, con el spread de cada vela, la escalera de TPs con el trailing,"
          + " tu lotaje y una posición a la vez. Abajo, cada barra es un trade en dólares; arriba, lo que se lleva ganado.",
        after: `Aquí, 60 trades: ${losers} pierden 1R ($10) y el resto llega a TP1 y sale en break even, en TP1 o con el`
          + ` trailing. En total ${money(d.total)}, ${money(d.total / n, 2)} por trade de media`
          + " (con 0.01 lotes no se puede cerrar por partes)." },
      { title: "Un remuestreo",
        text: `El orden en que llegaron fue uno de muchos posibles. Se sacan al azar ${n} trades de esos ${n}, con`
          + " repetición: unos salen 2, 3 o 4 veces (los puntos de debajo) y otros ninguna (los atenuados). Su suma es"
          + ` otro resultado posible de la misma estrategia: aquí ${money(resample1Total)}.` },
      { title: "2 000 remuestreos",
        text: `Se repite ${thousands(d.runs)} veces (en la gráfica, 24). A la derecha, dónde acaba cada una:`
          + ` gana en el ${roundPercent(d.pProfit)} de ellas. Es la probabilidad de que la estrategia gane si el futuro se`
          + " parece al historial.",
        after: `Del 5\u00a0% al 95\u00a0% de los remuestreos, el resultado va de ${money(d.p5)} a ${money(d.p95)}: el rango que`
          + " se puede esperar." },
      { title: "La peor caída",
        text: "En cada remuestreo se mide la peor caída desde un máximo. En el 95\u00a0% de ellos no pasa de"
          + ` ${dollars(d.dd95)}; en 1 de cada 20, es peor: es la «caída al 95\u00a0%». Resaltado, un remuestreo con esa`
          + ` caída: empieza perdiendo ${dollars(d.dd95)} y aun así acaba ganando.`,
        after: "Sirve para saber cuánto puede llegar a bajar la cuenta en una mala racha sin que la estrategia haya"
          + " dejado de funcionar." },
      { title: "Contra el azar",
        text: `¿Gana por sus entradas o por la salida? ${thousands(d.runs)} estrategias entran en momentos`
          + " al azar del mismo historial, a la misma hora y en la misma dirección que los trades y con la misma salida."
          + ` Si el azar iguala o supera los ${money(d.total)} en más del 5\u00a0% de los casos, las entradas no aportan`
          + ` nada. Aquí, ${d.beat} de ${thousands(d.runs)}: el ${exactPercent(d.pRandom)}.`,
        after: `Con la misma salida, el azar pierde de media lo que cuesta el spread (aquí ${money(d.randomAvg)} en`
          + " 60 trades): lo que gana la estrategia sale de dónde entra." },
      { title: "Las dos mitades",
        text: `El historial se parte en dos: los ${n / 2} trades más antiguos y los ${n / 2} más recientes. Tiene que`
          + ` ganar en las dos: aquí ${money(half1)} y ${money(half2)}. Una estrategia que solo ganó en una racha no es`
          + " fiable.",
        after: "Con tantas estrategias, símbolos y temporalidades, alguna puede salir bien por suerte (con el 95\u00a0%, 1 de"
          + " cada 20 que no lo son): por eso se piden también las dos mitades." },
      { title: "El veredicto",
        text: "«Rentable» si cumple las cuatro:",
        list: [
          `Al menos 30 trades (aquí ${n}).`,
          `Gana en al menos el 95\u00a0% de los remuestreos (aquí el ${roundPercent(d.pProfit)}).`,
          `El azar la iguala o supera como mucho en el 5\u00a0% (aquí el ${exactPercent(d.pRandom)}).`,
          `Gana en las dos mitades del historial (${money(half1)} y ${money(half2)}).`,
        ],
        after: "«No rentable» si pierde en total y «sin confirmar» el resto. «Ejecutar solas» y el agente de Order Blocks"
          + " + FVG no abren solas lo que sale «no rentable» en ese símbolo y temporalidad. El veredicto de cada una sale"
          + " al pulsar el nombre de su agente (en «Agentes activos») y en «Detalles» de cada posible trade; en la"
          + " ventana, los % van sin decimales." },
    ],
    draw: (scene) => {
      const X0 = LEFT;
      const X1 = 470;
      const TOP = 14;
      const BOTTOM = 250;
      const HX = 478;
      const HW = 90;  // el histograma, de lado, con la misma escala de dólares
      const COL = 574;          // a la derecha, sus textos
      const bins = d.hist.boot.length;
      const lo = d.hist.from;
      const hi = lo + d.hist.width * bins;
      const xT = (k: number) => X0 + (k * (X1 - X0)) / n;
      const yV = (v: number) => BOTTOM - ((v - lo) / (hi - lo)) * (BOTTOM - TOP);
      const curve = cumulative(d.trades);
      const pts = (c: readonly number[]) => c.map((v, k) => `${xT(k).toFixed(1)},${yV(v).toFixed(1)}`).join(" ");
      const segments = (c: readonly number[], className: string, steps: Steps) => c.forEach((v, k) => {
        if (k > 0) scene.add("line", { x1: xT(k - 1), x2: xT(k), y1: yV(at(c, k - 1)), y2: yV(v), className }, steps, k - 1);
      });
      // Una fila de trades (barras de 0.8 px por dólar) con su cero en `zero`
      const strip = (values: readonly number[], zero: number, steps: Steps) => values.forEach((v, k) => {
        const h = Math.max(1.5, Math.abs(v) * 0.8);
        scene.add("rect", { x: xT(k + 0.5) - 2.5, y: v > 0 ? zero - h : v < 0 ? zero : zero - 0.75, width: 5, height: h,
          className: `bar ${v > 0 ? "win" : v < 0 ? "loss" : "flat"}` }, steps, k);
      });
      const key = (y: number, className: string, steps: Steps) => scene.add("line", { x1: HX, x2: HX + 14, y1: y - 4.5, y2: y - 4.5, className }, steps);
      const histogram = (bars: readonly number[], toneOf: (bin: number) => string, steps: Steps) => {
        const top = Math.max(...bars);
        bars.forEach((count, b) => {
          if (!count) return;
          const y1 = yV(lo + (b + 1) * d.hist.width);
          scene.add("rect", { x: HX, y: y1 + 0.5, width: Math.max(1.5, (count / top) * HW), height: yV(lo + b * d.hist.width) - y1 - 1,
            className: `hist ${toneOf(b)}` }, steps, b);
        });
      };

      // El cero de la gráfica y de las filas de trades
      scene.add("line", { x1: X0, x2: HX + HW, y1: yV(0), y2: yV(0), className: "axis-zero" }, "1-6", 0);
      scene.add("line", { x1: X0, x2: X1, y1: 300, y2: 300, className: "axis-zero" }, "1-", 0);

      // 1 · Los trades del backtest y lo que se lleva ganado
      strip(d.trades, 300, "1-");
      segments(curve, "curve", "1-6");
      scene.label(X1 + 6, yV(d.total) + 4, money(d.total), "1-2", n, "start", "strong");
      key(288, "curve", "1-");
      scene.label(HX + 20, 288, "Backtest", "1-", 0, "start", "strong");
      scene.label(HX + 20, 316, `${n} trades`, "1-", 0);

      // 2 · El remuestreo 1: los que no salen, atenuados; debajo, un punto por cada vez que sale
      d.trades.forEach((_, k) => {
        const times = at(counts, k);
        if (!times) {
          scene.add("rect", { x: xT(k + 0.5) - 3.5, y: 258, width: 7, height: 52, className: "veil" }, "2", 0);
          return;
        }
        for (let j = 0; j < times; j += 1) {
          scene.add("circle", { cx: xT(k + 0.5), cy: 314 + 4.5 * j, r: 1.6, className: "count" }, "2", 0);
        }
      });
      scene.add("line", { x1: X0, x2: X1, y1: 372, y2: 372, className: "axis-zero" }, "2", 0);
      strip(tradesOf(0), 372, "2");
      segments(resample1, "path hl", "2");
      key(358, "path hl", "2");
      scene.label(HX + 20, 358, "Remuestreo 1", "2", 0, "start", "strong");
      scene.label(HX + 20, 386, money(resample1Total), "2", 0);

      // 3 · 24 de los 2 000 remuestreos y, a la derecha, dónde acaban los 2 000 (verde: ganan)
      d.idx.forEach((_, r) => scene.add("polyline", { points: pts(cumulative(tradesOf(r))), className: "path boot" },
        "3-4", r));
      histogram(d.hist.boot, (b) => (lo + b * d.hist.width > 0 ? "win" : "loss"), "3-4");
      for (const p of [d.p95, d.p5]) {
        scene.add("line", { x1: HX, x2: HX + HW, y1: yV(p), y2: yV(p), className: "level" }, "3", 30);
        scene.label(COL, yV(p) + 4, `${p === d.p95 ? "95\u00a0%" : "5\u00a0%"}: ${money(p)}`, "3", 30);
      }
      scene.bigLabel(COL, yV(d.p95) + 46, roundPercent(d.pProfit), " gana", "3", 30);
      scene.label(COL, yV(-120) + 4, `${roundPercent(1 - d.pProfit)} pierde`, "3", 30);

      // 4 · La caída del remuestreo resaltado: del máximo anterior al mínimo
      const worst = cumulative(tradesOf(d.hl));
      const { peak, peakAt, low, lowAt } = deepestFall(worst);
      scene.add("polyline", { points: pts(worst), className: "path hl" }, "4", 0);
      scene.add("line", { x1: xT(peakAt), x2: xT(lowAt) + 10, y1: yV(peak), y2: yV(peak), className: "leader" }, "4", 1);
      scene.add("line", { x1: xT(lowAt) + 10, x2: xT(lowAt) + 10, y1: yV(peak), y2: yV(low), className: "dd" }, "4", 1);
      for (const [px, py] of [[xT(peakAt), yV(peak)], [xT(lowAt), yV(low)]] as const) {
        scene.add("circle", { cx: px, cy: py, r: 4, className: "dot" }, "4", 1);
      }
      scene.label(xT(lowAt) + 18, (yV(peak) + yV(low)) / 2 + 4, `Caída: ${money(low - peak)}`, "4", 2, "start", "strong halo");

      // 5 · 24 de las 2 000 estrategias al azar, el histograma de las 2 000 y la línea de la estrategia
      d.random.forEach((row, r) => scene.add("polyline", { points: pts(cumulative(row)), className: "path rnd" }, "5", r));
      histogram(d.hist.random, (b) => (lo + b * d.hist.width > d.total - 1 ? "beat" : "rnd"), "5");
      scene.add("line", { x1: X0, x2: HX + HW, y1: yV(d.total), y2: yV(d.total), className: "level" }, "5", 0);
      scene.bigLabel(COL, yV(d.total) - 40, exactPercent(d.pRandom), "", "5", 30);
      scene.label(COL, yV(d.total) - 8, "al azar", "5", 30);
      scene.label(COL, yV(d.total) + 22, money(d.total), "5", 0, "start", "strong");
      scene.label(COL, yV(d.total) + 51, "estrategia", "5", 0);

      // 6 · Las dos mitades
      scene.add("line", { x1: xT(n / 2), x2: xT(n / 2), y1: TOP, y2: 312, className: "leader" }, "6", 0);
      scene.label(xT(n / 4), TOP + 26, `1.ª mitad: ${money(half1)}`, "6", 1, "middle", "strong");
      scene.label(xT((3 * n) / 4), TOP + 26, `2.ª mitad: ${money(half2)}`, "6", 2, "middle", "strong");

      // 7 · El veredicto
      scene.add("rect", { x: X0, y: TOP, width: WIDTH - X0 - 14, height: BOTTOM - TOP, rx: 6, className: "legend-box" }, "7", 0);
      [
        `${n} trades (hacen falta al menos 30)`,
        `Gana en el ${roundPercent(d.pProfit)} de los remuestreos (mínimo 95\u00a0%)`,
        `El azar la iguala en el ${exactPercent(d.pRandom)} (máximo 5\u00a0%)`,
        `Gana en las dos mitades: ${money(half1)} y ${money(half2)}`,
      ].forEach((text, k) => {
        scene.label(X0 + 22, TOP + 44 + k * 42, "✓", "7", k + 1, "start", "ok");
        scene.label(X0 + 48, TOP + 44 + k * 42, text, "7", k + 1);
      });
      scene.label(X0 + 22, TOP + 214, "Veredicto: rentable", "7", 5, "start", "strong");
    },
  };
}
