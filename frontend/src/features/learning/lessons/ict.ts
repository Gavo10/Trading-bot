import type { Lesson } from "../lib/lesson";
import { type Bar, RIGHT, at } from "../lib/scene";

/** [apertura, máximo, mínimo, cierre] y el paso en el que aparece. */
type IctBar = readonly [...Bar, step: number];

/**
 * ICT (Inner Circle Trader): barrida de liquidez, cambio de estructura y vuelta al FVG, con las reglas exactas con las
 * que se probó en el backtest. No es un agente: el backtest no la dio por rentable.
 */
export function ictLesson(): Lesson {
  const ATR = 2;
  const BARS: readonly IctBar[] = [
    [72, 72.6, 69.8, 70.2, 1], [70.2, 70.8, 67.6, 68, 1], [68, 68.4, 64.6, 65, 1], [65, 65.6, 63, 63.6, 1],
    [63.6, 66.4, 63.4, 66, 1], [66, 67.4, 65.2, 66.8, 1], [66.8, 67.2, 65, 65.4, 1], [65.4, 66, 64.2, 64.6, 1],
    [64.6, 65.2, 63.6, 64, 1], [64, 64.6, 63.3, 63.8, 1],
    [63.8, 64, 62, 63.6, 2],                                     // 10: barre el mínimo de la 3
    [63.6, 65.8, 63.4, 65.6, 3], [65.8, 69.4, 65.4, 69, 3],      // 12: desplazamiento y MSS
    [69, 70.4, 68.4, 69.8, 5], [69.8, 70, 67.2, 67.6, 5], [67.6, 67.9, 65, 65.4, 5],  // 15: toca el FVG, bajista
    [65.4, 67.4, 64.6, 67, 5],                                   // 16: toca y cierra alcista: entrada
  ];
  const LIQUIDITY = { i: 3, price: 63 };  // el mínimo de las 20 velas anteriores
  const SWEEP = 10;
  const LEG = { from: 5, to: 9, price: 67.4 };  // máximo de las 5 velas que bajaron a barrer
  const MSS = 12;
  const FVG = { bottom: at(BARS, SWEEP)[1], top: at(BARS, MSS)[2] };  // máximo de la 10 y mínimo de la 12
  const TOUCH = 15;
  const ENTRY_BAR = 16;
  const ENTRY = at(BARS, ENTRY_BAR)[3];
  const SL = at(BARS, SWEEP)[2] - 0.2 * ATR;
  const RISK = ENTRY - SL;
  const TPS = [ENTRY + RISK, ENTRY + 2 * RISK, ENTRY + 5 * RISK] as const;
  return {
    id: "ict", group: "ICT", name: "ICT", title: "ICT: barrida, cambio de estructura y FVG",
    intro: "Una compra de ejemplo con el modelo de ICT, paso a paso, con las reglas exactas con las que se probó en el"
      + " backtest. En ventas es lo mismo al revés: barre un máximo, rompe a la baja y entra en el FVG bajista.",
    note: "Velas inventadas para explicar, no datos reales. ICT es una forma de leer el mercado con muchas variantes;"
      + " esta es una versión concreta que se puede probar con números. No es un agente del bot porque el backtest no"
      + " la dio por rentable (último paso).",
    stagger: { 1: 120, 5: 300 },
    steps: [
      { title: "Dónde está la liquidez",
        text: "ICT parte de que el precio busca liquidez: las órdenes pendientes y los stops que se acumulan bajo los"
          + " mínimos y sobre los máximos que todo el mundo ve. Aquí, el mínimo de las 20 velas anteriores: bajo él están"
          + " los stops de los que compraron." },
      { title: "Barrida de liquidez",
        text: "Una vela pasa por debajo de ese mínimo, salta esos stops y vuelve a subir. Para ICT es la señal de que el"
          + " movimiento de bajada era para recoger liquidez, no una tendencia que sigue." },
      { title: "Cambio de estructura (MSS) con desplazamiento",
        text: "En las 6 velas siguientes, una cierra por encima del máximo del tramo que bajó a barrer (las 5 velas antes"
          + " de la barrida). Tiene que ser un impulso fuerte, un desplazamiento: si vuelve a perforar la barrida antes,"
          + " la idea no vale." },
      { title: "El FVG del desplazamiento",
        text: "El impulso es tan rápido que deja un hueco: el mínimo de la vela del cambio de estructura queda por encima"
          + " del máximo de la de dos velas antes. Ese Fair Value Gap es donde ICT espera que vuelva el precio antes de"
          + " seguir subiendo." },
      { title: "Vuelta al FVG y entrada",
        text: "En las 8 velas siguientes el precio vuelve al FVG. La primera vela que lo toca y cierra alcista, sin cerrar"
          + " por debajo del hueco, es la entrada, al cierre de esa vela. Una vela que toca pero cierra bajista no vale"
          + " todavía. Si el precio cierra por debajo del FVG o vuelve bajo la barrida, se descarta." },
      { title: "SL y TPs",
        text: "SL justo por debajo de la barrida (0.2 ATR más abajo): si el precio vuelve ahí, la idea de ICT está mal."
          + " Esa distancia es el riesgo, 1R; si es menor de 0.5 ATR o mayor de 4 ATR no se entra. TP1, TP2 y TP3 a 1R,"
          + " 2R y 5R, en la misma proporción que las demás señales del bot." },
      { title: "Kill zones",
        text: "ICT recomienda operar solo en las horas de más actividad: la apertura de Londres (7 a 10 UTC) y la de Nueva"
          + " York (12 a 15 UTC). En el backtest se probó con y sin este filtro." },
      { title: "¿Es rentable? Lo que dio el backtest",
        text: "Backtest con Monte Carlo con las velas reales de MetaTrader (unos 16 meses de oro y EURUSD y 11 de BTCUSD),"
          + " con el spread de cada vela y la misma gestión que el bot (lotaje 0,01):",
        list: [
          "XAUUSD: M15 −90,64 $ en 81 trades (no rentable); M30 +77,96 $ en 31, sin confirmar (solo gana en el 59 % de los"
            + " remuestreos y perdió en la segunda mitad); H1 −441,30 $ en 13.",
          "BTCUSD: M15 +49,43 $ en 52 y M30 +52,36 $ en 30, sin confirmar (ganan en el 70 % y el 76 % de los remuestreos;"
            + " hace falta el 95 %, y entrando al azar se gana igual o más en el 17 % y el 27 % de los casos); H1 −42,59 $ en 13.",
          "En temporalidades bajas tampoco: XAUUSD M5 +299,18 $ en 223 trades, sin confirmar (77 % de los remuestreos y"
            + " perdió en la segunda mitad); BTCUSD M5 −82,29 $; XAUUSD M1 −65,55 $ en 81 (solo hay 104 días de M1).",
          "EURUSD: casi ningún trade: el spread pasa del 10 % del ATR.",
          "Solo en kill zones: menos trades y casi siempre peor (oro M15: −108,92 $ en 28). La excepción es XAUUSD M1:"
            + " +72,70 $ en 29 trades, ganó en las dos mitades, pero en solo 104 días y sin llegar a los 30 trades.",
          "Con el SL a 2 ATR del bot en vez de bajo la barrida, la barrida casi nunca quedaba dentro: menos de 20 trades.",
          "La versión del video de Alex Ruiz (oro, de 20 a 22 hora de Nueva York, ruptura del máximo o mínimo de M15,"
            + " cambio de estructura en M1, TP 2R y break even en 1R) es la mejor: gana en todas las pruebas y en las dos"
            + " mitades, pero sin confirmar. Con entrada en M5 a mercado: +593,01 $ en 190 trades, gana en el 94 % de los"
            + " remuestreos y el azar iguala en el 9 %.",
        ],
        after: "Ninguna combinación es «rentable»: por eso no se añadió a los agentes. Lo más prometedor es BTCUSD en M15 y"
          + " M30 y XAUUSD M1 en kill zones: ganaron en las dos mitades, pero con muy pocos datos para saber si es real o"
          + " suerte." },
    ],
    draw: (scene) => {
      const PRICE = { min: 60, max: 81 };  // TP3 (5R) queda más arriba: se marca en el borde con una flecha
      const PLOT = { top: 12, bottom: 380 };
      const c = scene.chart(BARS.map(([open, high, low, close]) => [open, high, low, close]), PRICE, PLOT.top, PLOT.bottom);
      const { x, y, stepX } = c;

      // Zona y recorrido primero (quedan detrás de las velas).
      c.box(x(SWEEP) - stepX / 2, RIGHT, FVG.top, FVG.bottom, "zone fvg", "4-", 0);
      c.box(x(ENTRY_BAR), RIGHT, ENTRY, SL, "risk", "6-", 0);
      c.box(x(ENTRY_BAR), RIGHT, PRICE.max, ENTRY, "reward", "6-", 0);

      const firstOfStep: Record<number, number> = {};
      BARS.forEach(([, , , , s], i) => c.candle(i, `${s}-`, i - (firstOfStep[s] ??= i)));

      // 1 · Liquidez bajo el mínimo de las 20 velas
      c.hline(x(LIQUIDITY.i) - stepX / 2, x(SWEEP) + stepX / 2, LIQUIDITY.price, "level", "1-", 10);
      scene.label(x(LIQUIDITY.i), y(LIQUIDITY.price) + 18, "Mínimo de las 20 velas: stops debajo", "1-2", 10);

      // 2 · Barrida
      c.ring(SWEEP, "2-3", 0);
      scene.label(x(SWEEP), PLOT.bottom + 13, "Barrida", "2-", 0, "middle", "strong");

      // 3 · Tramo que bajó a barrer y su máximo; la vela que cierra por encima
      c.window(LEG.from, LEG.to, "5 velas", "3", 0);
      c.hline(x(LEG.from) - stepX / 2, x(MSS) + stepX / 2, LEG.price, "level", "3-4", 0);
      scene.label(x(LEG.from), y(LEG.price) - 6, "Máximo del tramo", "3", 0);
      c.ring(MSS, "3-4", 2);
      scene.label(x(MSS) + 8, y(70.6), "MSS", "3-", 2, "start", "strong");

      // 4 · FVG entre la vela de la barrida y la del MSS
      c.ring(SWEEP, "4", 0);
      scene.label(x(MSS) + 12, y((FVG.top + FVG.bottom) / 2) + 4, "FVG", "4-", 1, "start", "strong");

      // 5 · Toque bajista (aún no) y toque alcista: entrada
      scene.label(x(TOUCH), PLOT.bottom + 13, "Aún no", "5", 3, "middle");
      c.ring(ENTRY_BAR, "5", 4);
      c.dot(x(ENTRY_BAR), y(ENTRY), "5-", 4);
      scene.label(x(ENTRY_BAR) + 12, y(ENTRY) + 4, "Entrada", "5", 4, "start", "strong");

      // 6 · Entrada, SL y TPs
      c.hline(x(ENTRY_BAR), RIGHT, ENTRY, "entry", "6-", 0);
      c.hline(x(ENTRY_BAR), RIGHT, SL, "sl", "6-", 1);
      const tpY = (price: number) => (price > PRICE.max ? PLOT.top + 2 : y(price));
      TPS.forEach((tp, k) => scene.add("line", { x1: x(ENTRY_BAR), x2: RIGHT, y1: tpY(tp), y2: tpY(tp), className: "tp" }, "6-", 2 + k));
      const side = RIGHT + 6;
      scene.label(side, y(ENTRY) + 4, "Entrada", "6-", 0, "start", "strong");
      scene.label(side, y(SL) + 4, "SL · −1R", "6-", 1);
      ["TP1 · 1R", "TP2 · 2R", "TP3 · 5R ↑"].forEach((text, k) => scene.label(side, tpY(at(TPS, k)) + 4, text, "6-", 2 + k));
    },
  };
}
