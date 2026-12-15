import type { Lesson } from "../lib/lesson";
import { manageStep } from "../lib/manageStep";
import { type Bar, LEFT, RIGHT, WIDTH, at } from "../lib/scene";

/** [apertura, máximo, mínimo, cierre], el volumen y el paso en el que aparece. */
type ZoneBar = readonly [...Bar, volume: number, step: number];

/** «Order Blocks + FVG»: sus velas, sus zonas y su salida, dibujadas a mano con las reglas del agente. */
export function zonesLesson(): Lesson {
  const ATR = 2;  // el de la vela de confirmación: SL a 2 ATR, TPs a 2, 4 y 10 ATR (1R, 2R, 5R)
  const BARS: readonly ZoneBar[] = [
    [70, 71, 66.5, 67, 9, 1], [67, 68, 63.5, 64, 10, 1], [64, 65, 61, 62.5, 11, 1], [62.5, 66, 62, 65.5, 9, 1],
    [65.5, 67.5, 64.5, 67, 8, 1], [67, 68.5, 65.5, 66, 8, 1], [66, 66.5, 63.5, 64, 9, 1], [64, 65, 62.5, 63, 9, 1],
    [63, 63.8, 61.6, 62.2, 10, 1], [62.2, 62.8, 59.2, 61.8, 13, 1],                       // 9: barre el mínimo de la 2
    [61.8, 63.2, 61.4, 62.9, 12, 2], [62.9, 69.5, 62.6, 67, 24, 2], [67, 70.6, 66.2, 70.2, 17, 2],  // 12: ruptura
    [70.2, 71.6, 69.3, 71.2, 11, 2], [71.2, 72.6, 70.4, 70.8, 9, 2],
    [70.8, 71.2, 69, 69.3, 9, 6], [69.3, 70.5, 67.6, 68, 8, 6], [68, 69.1, 66, 66.5, 9, 6],        // 17: primer toque
    [66.5, 67.7, 64.8, 65.4, 10, 6], [65.4, 66.6, 65, 65.9, 8, 6],
    [65.9, 69.8, 65.6, 69.4, 15, 7],                                                       // 20: confirmación
    [69.4, 71.6, 68.9, 71.2, 11, 9], [71.2, 73.8, 70.7, 73.1, 12, 9], [73.1, 75.2, 72.5, 74.8, 11, 9],
    [74.8, 77.9, 74.3, 77.5, 13, 9], [77.5, 79.7, 76.9, 79.3, 12, 9], [79.3, 81.6, 78.7, 81, 12, 9],
    [81, 81.7, 79.1, 79.5, 10, 9], [79.5, 80.1, 76.5, 76.9, 11, 9], [76.9, 77.3, 74.6, 75.1, 12, 9],
  ];
  const SWING_LOW = { i: 2, price: 61 };      // mínimo relevante (3 velas a cada lado que no lo perforan)
  const SWING_HIGH = { i: 5, price: 68.5 };   // último máximo relevante antes de la ruptura
  const SWEEP = 9;
  const IMPULSE = 11;
  const BREAK = 12;
  const TOUCH = 17;
  const CONFIRM = 20;
  const OB = { i: 9, bottom: 59.2, top: 62.8 };          // la vela del mínimo más bajo entre el máximo y la ruptura
  const FVG = { i: 11, bottom: 63.2, top: 66.2 };        // máximo de la 10 y mínimo de la 12
  const ENTRY = at(BARS, CONFIRM)[3];
  const SL = ENTRY - 2 * ATR;
  const TPS = [ENTRY + 2 * ATR, ENTRY + 4 * ATR, ENTRY + 10 * ATR] as const;
  const TRAIL = 75;  // mejor cierre (81) − 3 ATR, al cerrar la vela 26
  const EXIT_R = ((TRAIL - ENTRY) / (ENTRY - SL)).toFixed(1);
  return {
    id: "zones", group: "Order Blocks + FVG", name: "Order Blocks + FVG", title: "Order Blocks + FVG",
    intro: "Una compra de ejemplo, paso a paso, con las mismas reglas que usa el agente. En ventas es lo mismo al revés:"
      + " barre un máximo, rompe a la baja y entra en la zona bajista.",
    note: "Velas inventadas para explicar, no datos reales. Para simplificar, la zona y la confirmación van en la misma"
      + " gráfica: en vivo, las zonas son de H1 y H4 y la confirmación llega en M15 o M30.",
    stagger: { 1: 120, 2: 300, 5: 25, 6: 300, 9: 480 },
    steps: [
      { title: "Barrido de liquidez",
        text: "El precio baja y perfora un mínimo relevante de las últimas 50 velas, donde suelen estar los stops, pero la"
          + " vela vuelve a cerrar por encima: barrió la liquidez. Si pasa en las 10 velas antes del impulso, la zona suma"
          + " un filtro." },
      { title: "Impulso y ruptura de estructura",
        text: "Velas fuertes al alza y una cierra por encima del último máximo relevante (un máximo con 3 velas a cada"
          + " lado que no lo superan): ruptura de estructura. Abajo, el volumen: la vela más fuerte del impulso tiene al"
          + " menos 1.5 veces el volumen normal (la media de las 20 anteriores, la línea discontinua). Hubo participantes:"
          + " otro filtro." },
      { title: "El Order Block",
        text: "Entre ese máximo y la ruptura, la vela con el mínimo más bajo es de donde salió el impulso. Su rango, del"
          + " mínimo al máximo, es el Order Block alcista: donde se espera que el precio vuelva a encontrar compradores." },
      { title: "El Fair Value Gap (FVG)",
        text: "En tres velas seguidas, el mínimo de la tercera quedó por encima del máximo de la primera: la del medio"
          + " subió tan rápido que dejó un hueco sin negociar. Ese hueco es el FVG alcista. Los menores de 0.25 ATR se"
          + " ignoran (en temporalidades bajas hay muchos y no significan nada)." },
      { title: "Solo las zonas que pasan 2 filtros",
        text: "Una zona solo se marca si pasa al menos 2 de estos filtros de liquidez y volumen, al formarse:",
        list: [
          "✓ Barrido de liquidez antes del impulso (paso 1).",
          "✓ Participantes: la vela más fuerte del impulso con 1.5 veces el volumen normal (paso 2).",
          "✓ Nodo de alto volumen: en el perfil de volumen de las 50 velas hasta la zona (a la derecha), algún nivel de"
            + " la zona está entre el 30 % con más volumen (las barras resaltadas).",
          "Solo en los FVG: volumen dentro del hueco (no es un hueco vacío) y big trades (una vela fina con 2 veces el"
            + " volumen medio).",
        ],
        after: "El volumen es el de ticks de MetaTrader (Vantage no da el real). El agente usa zonas de H1 y H4 de hasta 10"
          + " días; una zona deja de valer cuando una vela de su temporalidad cierra al otro lado." },
      { title: "El precio vuelve a la zona",
        text: "El agente espera a que el precio vuelva por primera vez a una zona vigente (aquí, al FVG; con el OB es"
          + " igual). Si antes de confirmar una vela cerrara por debajo de la zona, no habría entrada: la zona no aguantó." },
      { title: "Vela de confirmación",
        text: "En M15 o M30 (hasta 8 velas en M15 y 6 en M30 tras el toque: 2 y 3 horas), una vela alcista cierra por encima"
          + " de los máximos de las 3 velas anteriores: rompe la estructura del retroceso. Entra al cierre de esa vela si el"
          + " spread no pasa del 10 % del ATR y si el precio no se alejó demasiado (hasta el extremo del retroceso, como"
          + " mucho 4 ATR)." },
      { title: "Entrada, SL y TPs",
        text: "SL a 2 ATR de la entrada: es el riesgo, 1R. TP1, TP2 y TP3 a 1R, 2R y 5R, como todas las señales del bot"
          + " (TP3 queda más arriba, fuera del dibujo). Con la casilla del agente marcada, la abre él solo a mercado,"
          + " salvo que el backtest con Monte Carlo dé la estrategia por perdedora; si no, queda en «Posibles trades» para"
          + " que la aceptes tú (o «Ejecutar solas»)." },
      manageStep(EXIT_R),
    ],
    draw: (scene) => {
      const PRICE = { min: 57.5, max: 84.5 };  // TP3 (5R) queda más arriba: se marca en el borde con una flecha
      const PLOT = { top: 12, bottom: 296 };
      const VOL = { top: 312, bottom: 392 };
      const c = scene.chart(BARS.map(([open, high, low, close]) => [open, high, low, close]), PRICE, PLOT.top, PLOT.bottom);
      const { x, y, stepX } = c;
      const VMAX = Math.max(...BARS.map((b) => b[4]));
      const vy = (v: number) => VOL.bottom - (v / VMAX) * (VOL.bottom - VOL.top - 16);

      // Zonas primero (quedan detrás de las velas).
      c.box(x(OB.i) - stepX / 2, RIGHT, OB.top, OB.bottom, "zone ob", "3-", 0);
      c.box(x(FVG.i) - stepX / 2, RIGHT, FVG.top, FVG.bottom, "zone fvg", "4-", 0);
      // Riesgo y recorrido hasta TP3 de la entrada (paso 8)
      c.box(x(CONFIRM), RIGHT, ENTRY, SL, "risk", "8", 0);
      c.box(x(CONFIRM), RIGHT, PRICE.max, ENTRY, "reward", "8-", 0);

      // Velas y su volumen; cada una sale en su paso, una tras otra.
      const firstOfStep: Record<number, number> = {};
      BARS.forEach(([, , , , v, s], i) => {
        const order = i - (firstOfStep[s] ??= i);
        c.candle(i, `${s}-`, order);
        scene.add("rect", { x: x(i) - 5.5, y: vy(v), width: 11, height: VOL.bottom - vy(v), rx: 1.5,
          className: `vol${i === IMPULSE ? " strong" : ""}` }, `${s}-`, order);
      });
      scene.label(LEFT, VOL.top + 11, "Volumen", "1-", 0);

      // 1 · Barrido de liquidez
      c.hline(x(SWING_LOW.i), x(SWEEP) + stepX / 2, SWING_LOW.price, "level", "1,5", 10);
      scene.label(x(0) - 4, y(SWING_LOW.price) + 18, "Mínimo relevante", "1", 10);
      c.ring(SWEEP, "1,5", 11);
      scene.label(x(SWEEP), PLOT.bottom + 13, "Barrido", "1,5", 11, "middle", "strong");

      // 2 · Impulso, ruptura y participantes
      c.hline(x(SWING_HIGH.i), x(BREAK) + stepX / 2, SWING_HIGH.price, "level", "2", 0);
      scene.label(x(SWING_HIGH.i), y(69.4), "Máximo relevante", "2", 0, "middle");
      c.ring(BREAK, "2", 3);
      scene.label(x(BREAK) + 6, y(71.6), "Ruptura", "2", 3, "end", "strong");
      const prev = BARS.slice(0, IMPULSE).map((b) => b[4]);
      const avg = prev.reduce((a, b) => a + b, 0) / prev.length;
      scene.add("line", { x1: x(0) - stepX / 2, x2: x(BREAK) + stepX / 2, y1: vy(avg), y2: vy(avg), className: "avg" }, "2,5", 1);
      scene.label(x(IMPULSE) + 10, VOL.top + 11, `${(at(BARS, IMPULSE)[4] / avg).toFixed(1)}× la media`, "2,5", 2, "start", "strong");

      // 3 · Order Block · 4 · FVG
      c.ring(OB.i, "3", 0);
      scene.label(x(13), y(60.4), "Order Block", "3-", 0, "start", "strong");
      c.ring(10, "4", 0);
      c.ring(12, "4", 0);
      scene.label(x(13), y(64.2), "FVG", "4-", 0, "start", "strong");

      // 5 · Perfil de volumen de las velas hasta la zona: el 30 % de niveles con más volumen, resaltados
      const bins: { p: number; v: number }[] = [];
      for (let p = Math.floor(PRICE.min); p < 73; p += 1) bins.push({ p, v: 0 });
      for (const [, h, l, , v] of BARS.slice(0, BREAK + 1)) {
        const span = Math.max(h - l, 0.01);
        for (const bin of bins) bin.v += (v * Math.max(0, Math.min(h, bin.p + 1) - Math.max(l, bin.p))) / span;
      }
      const ranked = bins.toSorted((a, b) => b.v - a.v);
      const hvn = at(ranked, Math.ceil(bins.length * 0.3) - 1).v;
      const binMax = at(ranked, 0).v;
      bins.forEach((bin, k) => {
        const top = y(bin.p + 1) + 1;
        scene.add("rect", { x: 600, y: top, width: Math.max(1, (bin.v / binMax) * 112), height: y(bin.p) - top - 1,
          className: `prof${bin.v >= hvn ? " hvn" : ""}` }, "5", k);
      });
      scene.label(WIDTH - 4, y(74.5), "Perfil de volumen", "5", 0, "end");

      // 6 · Vuelve a la zona: primer toque
      const touchY = y(at(BARS, TOUCH)[2]);
      scene.add("line", { x1: x(TOUCH), x2: x(TOUCH), y1: touchY + 6, y2: PLOT.bottom - 2, className: "leader" }, "6", 5);
      scene.add("circle", { cx: x(TOUCH), cy: touchY, r: 4, className: "dot" }, "6", 5);
      scene.label(x(TOUCH), PLOT.bottom + 12, "Primer toque", "6", 5, "middle", "strong");

      // 7 · Confirmación: cierra por encima del máximo de las 3 anteriores
      const structure = Math.max(...BARS.slice(CONFIRM - 3, CONFIRM).map((b) => b[1]));
      c.hline(x(CONFIRM - 3) - stepX / 2, x(CONFIRM) + stepX / 2, structure, "level", "7", 0);
      scene.label(x(CONFIRM) + 12, y(structure) - 5, "Máx. de las 3 anteriores", "7", 0);
      c.ring(CONFIRM, "7", 1);
      scene.add("circle", { cx: x(CONFIRM), cy: y(ENTRY), r: 4, className: "dot" }, "7-", 1);
      scene.label(x(CONFIRM) - 10, y(70.4), "Entrada", "7", 1, "end", "strong");

      // 8 · Entrada, SL y TPs (etiquetas a la derecha)
      c.hline(x(CONFIRM), RIGHT, ENTRY, "entry", "8-", 0);
      c.hline(x(CONFIRM), RIGHT, SL, "sl", "8", 1);
      const tpY = (price: number) => (price > PRICE.max ? PLOT.top + 2 : y(price));  // fuera de escala: en el borde de arriba
      TPS.forEach((tp, k) => scene.add("line", { x1: x(CONFIRM), x2: RIGHT, y1: tpY(tp), y2: tpY(tp), className: "tp" }, "8-", 2 + k));
      const side = RIGHT + 6;
      scene.label(side, y(ENTRY) + 4, "Entrada", "8-", 0, "start", "strong");
      scene.label(side, y(SL) + 4, "SL · −1R", "8", 1);
      ["TP1 · 1R", "TP2 · 2R", "TP3 · 5R ↑"].forEach((text, k) => scene.label(side, tpY(at(TPS, k)) + 4, text, "8-", 2 + k));

      // 9 · Gestión: el SL sube en TP1 (break even), en TP2 (a TP1) y con el trailing; sale al tocarlo
      const sl = (x1: number, x2: number, price: number, order: number) => c.hline(x1, x2, price, "sl", "9", order);
      const up = (px: number, from: number, to: number, order: number) => scene.add("line", { x1: px, x2: px, y1: y(from), y2: y(to), className: "sl" }, "9", order);
      sl(x(CONFIRM), x(22), SL, 0);
      up(x(22), SL, ENTRY, 1); sl(x(22), x(24), ENTRY, 1);
      up(x(24), ENTRY, TPS[0], 3); sl(x(24), x(26.5), TPS[0], 3);
      up(x(26.5), TPS[0], TRAIL, 5); sl(x(26.5), x(29), TRAIL, 5);
      c.marker(x(22), y(at(BARS, 22)[1]) - 16, "1", "9", 1);
      c.marker(x(24), y(at(BARS, 24)[1]) - 16, "2", "9", 3);
      c.marker(x(26.5), y(TRAIL) + 16, "3", "9", 5);
      c.marker(x(29), y(at(BARS, 29)[2]) + 18, "4", "9", 8);
    },
  };
}
