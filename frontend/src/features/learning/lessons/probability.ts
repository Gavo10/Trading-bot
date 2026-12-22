import { type CaseKind, PROBABILITY, type ProbabilityCase } from "../data/probability";
import { roundPercent } from "../lib/figures";
import type { Lesson } from "../lib/lesson";
import { LEFT, RIGHT, type Steps, WIDTH, at, candleShapes } from "../lib/scene";

/** De dónde sale la probabilidad de cada posible trade y cómo cambia con la operación abierta. */
export function probabilityLesson(): Lesson {
  const d = PROBABILITY;
  const ENTRY = 100;
  const SL = 98;
  const TPS = [102, 104] as const;
  const losses = d.total - d.wins;
  const probe = (index: number) => at(d.trade.probes, index);
  const [A, B, C, D] = [probe(0), probe(1), probe(2), probe(3)] as const;
  return {
    id: "probability", group: "Backtest y probabilidad", name: "Probabilidad", title: "Probabilidad de éxito",
    intro: "De dónde sale el % de cada posible trade y cómo se mueve cuando la operación ya está abierta"
      + ", con una compra de ejemplo.",
    note: "Casos y velas inventados para explicar. Cada acierto y fallo, y cada %, son los que calcula el propio bot"
      + " con esas velas.",
    stagger: { 1: 110, 2: 450, 3: 220, 4: 350, 5: 140, 6: 300 },
    steps: [
      { title: "Un caso del historial",
        text: "Para la probabilidad de un posible trade, el bot busca en las últimas 5 000 velas de su temporalidad todas"
          + " las veces que salió la misma señal: el mismo patrón en la misma dirección. Cada una es un caso: entra al"
          + " cierre de la vela de confirmación con su SL y su TP1 (los dos a 1R) y se miran las 40 velas siguientes.",
        after: "Este llegó a TP1 antes que al SL: es un acierto. Lo que pasara después (TP2, TP3) no cuenta." },
      { title: "Cuándo es un fallo",
        text: "Cuenta como fallo:",
        list: [
          "Toca el SL antes que TP1.",
          "Toca los dos en la misma vela: no se sabe cuál fue primero, así que es un fallo.",
          "Pasan 40 velas sin tocar ninguno.",
        ],
        after: "Y si aún no pasaron 40 velas y no tocó ninguno, todavía no cuenta: se sabrá más adelante." },
      { title: "Todos los casos",
        text: `Aquí, ${d.cases.length} casos de un Pullback en compras en el mismo historial: ${d.wins} aciertos,`
          + ` ${losses} fallos y 1 demasiado reciente. Se hace por separado para cada patrón, dirección y temporalidad`
          + " (un Pullback en ventas en M30 tiene su propia cuenta) y se recalcula al cerrar cada vela." },
      { title: "La probabilidad",
        text: `Aciertos entre los casos que cuentan: ${d.wins} de ${d.total} = ${roundPercent(d.probability)}. Es lo que sale`
          + ` en «Posibles trades» (${roundPercent(d.probability)}); al pasar el ratón: «en el historial llegó a TP1 antes que`
          + ` al SL en el ${roundPercent(d.probability)} de ${d.total} casos».`,
        after: "Con el SL y TP1 a la misma distancia, al azar saldría cerca del 50\u00a0%: cuenta cuánto lo supera. Y mide si"
          + " llega a TP1, no si gana dinero: eso lo dice el backtest con Monte Carlo, que cuenta cuánto se gana en cada"
          + " TP. Sin casos en el historial sale «—»." },
      { title: "Abierta: las distancias",
        text: "Con la operación abierta, la probabilidad se recalcula con el precio. Sin ventaja, un precio que se mueve al"
          + " azar llega antes al TP que al SL en proporción a las distancias: distancia al SL ÷ (distancia al SL +"
          + " distancia al TP1).",
        list: [
          `A · al abrir: 1R hasta el SL y 1R hasta TP1 → 1 ÷ 2 = ${roundPercent(A.geo)}.`,
          `B · baja medio R: 0.5 ÷ (0.5 + 1.5) = ${roundPercent(B.geo)}.`,
          `C · sube medio R: 1.5 ÷ (1.5 + 0.5) = ${roundPercent(C.geo)}.`,
        ] },
      { title: "Más la ventaja de la estrategia",
        text: `Al abrir vale la de su señal, ${roundPercent(d.trade.open)}: más que el ${roundPercent(A.geo)} de las`
          + " distancias. Esa ventaja se conserva mientras el precio se mueve (se suma en escala logit, ln(p ÷ (1 − p)),"
          + " para que nunca pase de 0 ni de 100\u00a0%):",
        list: [
          `A · al abrir: ${roundPercent(A.live)}.`,
          `B · ${roundPercent(B.geo)} por las distancias, con la ventaja ${roundPercent(B.live)}.`,
          `C · ${roundPercent(C.geo)} por las distancias, con la ventaja ${roundPercent(C.live)}. La tarjeta dice`
            + ` «Prob. de TP1 ${roundPercent(C.live).replace("\u00a0", "")} · al abrir`
            + ` ${roundPercent(d.trade.open).replace("\u00a0", "")} ▲ ${Math.round((C.live - d.trade.open) * 100)}».`,
          `D · tras TP1 el SL pasa a la entrada y cuenta TP2, solo con las distancias (el historial mide TP1): 1R ÷ (1R +`
            + ` 1R) = ${roundPercent(D.live)}.`,
        ],
        after: "Las de Telegram parten de lo que acertaron sus canales frente a entradas al azar; las abiertas a mano, solo"
          + " de las distancias. La de cada operación al abrir se guarda y sale en el Historial (columna Prob.)." },
    ],
    draw: (scene) => {
      const price = { min: 97.3, max: 102.7 };
      /** Un caso en un recuadro: 41 huecos, el de la vela de la entrada y los de las 40 siguientes. */
      const panel = (
        { left, top, width, height }: { left: number; top: number; width: number; height: number },
        { kind, bars }: ProbabilityCase,
        steps: Steps,
        order: number,
        hasCandles: boolean,
      ) => {
        const slot = (width - 16) / 41;
        const inside = { top: top + (hasCandles ? 34 : 30), bottom: top + height - 10 };
        const x = (i: number) => left + 8 + (i + 0.5) * slot;
        const y = (p: number) =>
          inside.bottom - ((p - price.min) / (price.max - price.min)) * (inside.bottom - inside.top);
        const line = (p: number, className: string) =>
          scene.add("line", { x1: left + 8, x2: left + width - 8, y1: y(p), y2: y(p), className }, steps, order);
        scene.add("rect", { x: left, y: top, width, height, rx: 6, className: "panel" }, steps, order);
        line(TPS[0], "tp");
        line(SL, "sl");
        line(ENTRY, "level");
        const last = bars.length - 1;
        if (hasCandles) {
          bars.forEach((bar, i) => {
            const candle = candleShapes(x(i), y, bar, { width: Math.max(2, slot * 0.6), minHeight: 1.2 });
            scene.group(candle.className, candle.shapes, steps, order);
          });
        } else {
          // Los cierres y, en la última vela, hasta lo que tocó: el máximo en TP1, el mínimo en el SL.
          const closes = bars.map((bar, i) => [x(i), y(bar[3])] as const);
          const points = [
            ...closes,
            ...(kind === "won" ? [[x(last), y(TPS[0])] as const] : []),
            ...(kind === "lost" ? [[x(last), y(SL)] as const] : []),
          ].map((point) => point.map((value) => value.toFixed(1)).join(","));
          scene.add("polyline", { points: points.join(" "), className: "trace" }, steps, order);
          if (kind === "both") {
            const [, high, low] = at(bars, last);
            scene.add("line", { x1: x(last), x2: x(last), y1: y(high), y2: y(low), className: "trace" }, steps, order);
          }
        }
        const touched = { won: [TPS[0]], lost: [SL], both: [TPS[0], SL], timeout: [], recent: [] }[kind];
        for (const level of touched) {
          scene.add("circle", { cx: x(last), cy: y(level), r: 3.5, className: "dot" }, steps, order);
        }
        if (kind === "recent") {
          const start = x(bars.length) - slot / 2;
          const size = { width: x(40) + slot / 2 - start, height: inside.bottom - inside.top };
          scene.add("rect", { x: start, y: inside.top, ...size, className: "window" }, steps, order);
        }
        return { x, y };
      };

      // 1 · Un caso con sus velas: entrada, SL, TP1 y las 40 velas siguientes
      const first = at(d.cases, 0);
      const c = scene.chart(Array.from({ length: 41 }, () => at(first.bars, 0)), price, 20, 380);  // la escala: 41 huecos
      const hit = first.bars.length - 1;
      scene.add("rect", { x: c.x(1) - c.stepX / 2, y: c.top, width: 40 * c.stepX, height: c.bottom - c.top, className: "window" },
        "1", 0);
      scene.label((c.x(1) + c.x(40)) / 2, c.bottom - 10, "Las 40 velas siguientes", "1", 0, "middle");
      first.bars.forEach((bar, i) => {
        const candle = candleShapes(c.x(i), c.y, bar, { width: 9, minHeight: 1.5, rx: 1.5 });
        scene.group(candle.className, candle.shapes, "1", i);
      });
      c.hline(c.x(0), RIGHT, ENTRY, "entry", "1", 0);
      c.hline(c.x(0), RIGHT, SL, "sl", "1", 0);
      c.hline(c.x(0), RIGHT, TPS[0], "tp", "1", 0);
      c.dot(c.x(0), c.y(ENTRY), "1", 0);
      scene.label(RIGHT + 6, c.y(TPS[0]) + 4, "TP1 · 1R", "1", 0);
      scene.label(RIGHT + 6, c.y(ENTRY) + 4, "Entrada", "1", 0, "start", "strong");
      scene.label(RIGHT + 6, c.y(SL) + 4, "SL · −1R", "1", 0);
      c.dot(c.x(hit), c.y(TPS[0]), "1", hit);
      scene.label(c.x(hit) + 12, c.y(TPS[0]) - 8, "Toca TP1: acierto", "1", hit, "start", "strong halo");

      // 2 · Los fallos (y el que aún no cuenta), con sus velas
      const others: readonly [CaseKind, string][] = [
        ["lost", "✗ Toca antes el SL"],
        ["both", "✗ Los dos en una vela"],
        ["timeout", "✗ 40 velas sin tocar"],
        ["recent", "Aún no cuenta"],
      ];
      others.forEach(([kind, title], k) => {
        const example = d.cases.find((item) => item.kind === kind);
        if (!example) return;
        const box = { left: LEFT + (k % 2) * 294, top: 14 + Math.floor(k / 2) * 190, width: 282, height: 180 };
        const { x, y } = panel(box, example, "2", k, true);
        scene.label(box.left + 10, box.top + 22, title, "2", k, "start", "strong");
        if (kind === "recent") {
          const { length } = example.bars;
          scene.label((x(length) + x(40)) / 2, y(99) + 5, `faltan ${41 - length}`, "2", k, "middle");
        }
      });

      // 3 · Todos los casos y 4 · la cuenta
      d.cases.forEach((example, k) => {
        const box = { left: LEFT + (k % 5) * 109, top: 14 + Math.floor(k / 5) * 128, width: 103, height: 120 };
        panel(box, example, "3-4", k, false);
        const isRecent = example.kind === "recent";
        const isHit = example.kind === "won";
        const mark = isHit ? "✓" : isRecent ? "aún no" : "✗";
        scene.label(box.left + 8, box.top + 20, mark, "3-4", k, "start", isHit ? "ok" : isRecent ? "" : "ko");
        if (isRecent) {
          const { left: x, top: y, width, height } = box;
          scene.add("rect", { x, y, width, height, rx: 6, className: "veil" }, "4");
        }
      });
      const TX = 566;
      scene.label(TX, 50, `${d.wins} aciertos`, "4", 1, "start", "strong");
      scene.label(TX, 76, `${losses} fallos`, "4", 1);
      scene.label(TX, 102, "1 no cuenta", "4", 1);
      scene.add("line", { x1: TX, x2: WIDTH - 10, y1: 122, y2: 122, className: "axis-zero" }, "4", 2);
      scene.bigLabel(TX, 168, roundPercent(d.probability), "", "4", 2);
      scene.label(TX, 204, `${d.wins} de ${d.total}`, "4", 2);

      // 5 y 6 · La operación abierta: la probabilidad en A, B, C (y D, tras TP1)
      const t = d.trade;
      const tc = scene.chart(t.bars, { min: 97.4, max: 104.6 }, 20, 326);
      t.bars.forEach((_, i) => tc.candle(i, i < t.tp1 ? "5-" : "6", i < t.tp1 ? i : i - t.tp1));
      tc.hline(tc.x(0), RIGHT, ENTRY, "entry", "5-", 0);
      tc.hline(tc.x(0), RIGHT, TPS[0], "tp", "5-", 0);
      tc.hline(tc.x(0), RIGHT, TPS[1], "tp", "5-", 0);
      tc.hline(tc.x(0), RIGHT, SL, "sl", "5", 0);
      // tras TP1 (vela t.tp1), el SL sube a la entrada desde la vela siguiente
      const edgeX = tc.x(t.tp1) + tc.stepX / 2;
      tc.hline(tc.x(0), edgeX, SL, "sl", "6", 0);
      scene.add("line", { x1: edgeX, x2: edgeX, y1: tc.y(SL), y2: tc.y(ENTRY), className: "sl" }, "6", 2);
      tc.hline(edgeX, RIGHT, ENTRY, "sl", "6", 2);
      scene.label(RIGHT + 6, tc.y(TPS[1]) + 4, "TP2 · 2R", "5-", 0);
      scene.label(RIGHT + 6, tc.y(TPS[0]) + 4, "TP1 · 1R", "5-", 0);
      scene.label(RIGHT + 6, tc.y(ENTRY) + 4, "Entrada", "5-", 0, "start", "strong");
      scene.label(RIGHT + 6, tc.y(SL) + 4, "SL · −1R", "5-", 0);
      for (const p of t.probes) {
        const steps = p.stage ? "6" : "5-";
        const order = p.stage ? 4 : p.bar;
        const px = tc.x(p.bar);
        const close = tc.bar(p.bar)[3];
        const stop = p.stage ? ENTRY : SL;
        scene.add("line", { x1: px + 10, x2: px + 10, y1: tc.y(close), y2: tc.y(TPS[p.stage]), className: "dist up" }, steps, order);
        scene.add("line", { x1: px + 10, x2: px + 10, y1: tc.y(close), y2: tc.y(stop), className: "dist down" }, steps, order);
        tc.marker(px, 348, p.name, steps, order);
        const name = p.target > 1 ? `TP${p.target} ` : "";
        if (!p.stage) scene.label(px, 384, roundPercent(p.geo), "5", order, "middle", "strong");
        scene.label(px, 384, `${name}${roundPercent(p.live)}`, "6", order, "middle", "strong");
      }
    },
  };
}
