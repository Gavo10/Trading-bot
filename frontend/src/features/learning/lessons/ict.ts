import type { Lesson } from "../lib/lesson";
import { type Bar, RIGHT, at } from "../lib/scene";

/** [apertura, máximo, mínimo, cierre] y el paso en el que aparece. */
type IctBar = readonly [...Bar, step: number];

/**
 * ICT del oro, como lo opera su agente: los pasos del video de Alex Ruiz con la entrada en el order block (la «forma 2»
 * del video). Las reglas exactas están en `backend/app/domain/ict.py`.
 */
export function ictLesson(): Lesson {
  const BARS: readonly IctBar[] = [
    [71, 72.5, 70.4, 72, 1], [72, 76, 71.6, 75.4, 1], [75.4, 75.8, 72.8, 73.2, 1], [73.2, 73.6, 69.4, 69.8, 1],
    [69.8, 70.2, 66, 66.6, 1], [66.6, 69.6, 66.4, 69.2, 1], [69.2, 71.4, 68.8, 71, 1], [71, 71.6, 69.6, 70, 1],
    [70, 70.4, 68.2, 68.6, 3], [68.6, 70, 68, 69.6, 3], [69.6, 71.4, 69.4, 71, 3], [71, 71.2, 68.4, 68.6, 3],
    [68.6, 69, 65.2, 65.6, 3],                                    // 12: rompe el mínimo de M15; última vela bajista
    [65.6, 66.4, 64.4, 66.2, 4], [66.2, 67.6, 66, 67.4, 4], [67.4, 71, 67.2, 70.8, 4],
    [70.8, 72.6, 70.6, 72.4, 4],                                  // 16: cierra sobre el máximo de la 10: cambio de estructura
    [72.4, 72.8, 71.2, 71.6, 6], [71.6, 71.8, 68.4, 69, 6],       // 18: vuelve al order block: entrada
  ];
  const SESSION = 8;  // primera vela de las 20:00
  const M15 = { high: { i: 1, price: 76 }, low: { i: 4, price: 66 } };
  const BREAK = 12;
  const EXTREME = 13;
  const SWING = { i: 10, price: at(BARS, 10)[1] };  // último máximo de M1 antes del extremo
  const MSS = 16;
  const BLOCK = 12;  // la última vela bajista antes del extremo
  const BLOCK_OPEN = at(BARS, BLOCK)[0];
  const ENTRY_BAR = 18;
  const ENTRY = at(BARS, ENTRY_BAR)[3];
  const SL = at(BARS, EXTREME)[2];
  const RISK = ENTRY - SL;
  const BREAK_EVEN = ENTRY + RISK;
  const TP = ENTRY + 2 * RISK;
  return {
    id: "ict", group: "ICT", name: "ICT", title: "ICT del oro: ruptura, cambio de estructura y order block",
    intro: "Una compra de ejemplo con los pasos del video de Alex Ruiz «La Mejor Estrategia De Trading Con ICT En El Oro»,"
      + " entrando en el order block, tal como la opera el agente «ICT del oro». En ventas es lo mismo al revés: rompe el"
      + " máximo, cambia la estructura a la baja y entra en el order block alcista.",
    note: "Velas inventadas para explicar, no datos reales. Por claridad, antes de las 20:00 son velas de M15 y en la"
      + " sesión, de M1. ICT parte de que las instituciones manipulan el precio para tomar liquidez; esta es una versión"
      + " concreta que se puede probar con números.",
    stagger: { 1: 120, 3: 200, 4: 200 },
    steps: [
      { title: "Solo oro, de 20:00 a 22:00 de Nueva York",
        text: "Se opera un solo instrumento, el oro, una sola vez al día y solo en esas dos horas. Si en ellas no se da la"
          + " entrada, ese día no se opera. El agente lo hace solo: pasa la hora del servidor a la de Nueva York, con su"
          + " horario de verano." },
      { title: "El máximo y el mínimo de M15 de antes",
        text: "Antes de que empiece la sesión se marcan el último máximo y el último mínimo del gráfico de M15: una vela"
          + " con las 2 de cada lado más bajas (o más altas). Fuera de ellos están los stops de los demás: la liquidez." },
      { title: "La ruptura: se toma la liquidez",
        text: "Ya en la sesión y en M1, una vela rompe uno de los dos. ICT lo lee como una manipulación, una falsa ruptura"
          + " para tomar esos stops, y busca entrar en la dirección contraria: si rompe el mínimo, compra; si rompe el"
          + " máximo, vende. Solo cuenta la primera ruptura de la sesión." },
      { title: "Cambio de estructura en M1",
        text: "Hasta que una vela no cierra por encima del último máximo de M1 anterior al extremo de la ruptura, no hay"
          + " cambio de estructura y no se hace nada. Cuando cierra por encima, el precio ha cambiado de dirección." },
      { title: "El order block",
        text: "El order block es la última vela bajista antes del extremo de la ruptura: donde ICT supone que entraron"
          + " las órdenes grandes. Se marca su apertura, que tiene que quedar por debajo del cierre del cambio de"
          + " estructura." },
      { title: "Entrada al volver al order block",
        text: "Es la «forma 2» del video: se espera a que el precio vuelva a la apertura del order block, antes de las"
          + " 22:00. El video deja una orden límite ahí; el bot no deja órdenes pendientes, así que entra a mercado al"
          + " cierre de la vela de M1 que lo toca. Si antes el precio vuelve al extremo de la ruptura, no hay operación." },
      { title: "SL, TP a 2R y break even en 1R",
        text: "SL en el extremo de la ruptura: si el precio vuelve ahí, la idea estaba mal. Esa distancia es el riesgo, 1R."
          + " TP a 2R y, al llegar a 1R, el SL pasa a la entrada (break even). Nada más: sin parciales ni trailing, como"
          + " en el video. Por eso la señal tiene dos TP: TP1 solo mueve el SL y TP2 lo cierra todo." },
      { title: "¿Es rentable? Lo que dio el backtest",
        text: "Backtest con Monte Carlo con las velas reales de MetaTrader, con el spread de cada vela y lotaje 0,01:",
        list: [
          "Como la opera el agente (entrada en el order block, en M1): +44,96 $ en 36 trades en 104 días (el terminal"
            + " solo da unos 104 días de M1). Gana en las dos mitades y el azar la iguala solo en el 0,6 % de los casos,"
            + " pero gana en el 91 % de los remuestreos y hace falta el 95 %: «sin confirmar».",
          "La «forma 1» del video (a mercado al cierre del cambio de estructura): +37,66 $ en 68 trades, gana en el 61 %"
            + " de los remuestreos. Con la entrada en M5 en vez de M1: +593,01 $ en 190 trades (94 %) y +84,43 $ en 70"
            + " con el order block (82 %).",
          "Otras versiones de ICT (barrida, cambio de estructura y FVG en M15, M30 y H1, con y sin kill zones, en oro,"
            + " EURUSD y BTCUSD) salieron peor: la mayoría pierde y ninguna llega a rentable.",
        ],
        after: "Es la versión de ICT que mejor salió y no pierde dinero, así que el filtro del bot («no perdedora») la deja"
          + " operar: es el agente «ICT del oro» de Agentes activos, apagado hasta que lo marques. El backtest se repite"
          + " cada 3 horas con el historial nuevo, y se ve en la ventana del agente." },
    ],
    draw: (scene) => {
      const PRICE = { min: 60, max: 82 };
      const PLOT = { top: 12, bottom: 380 };
      const c = scene.chart(BARS.map(([open, high, low, close]) => [open, high, low, close]), PRICE, PLOT.top, PLOT.bottom);
      const { x, y, stepX } = c;

      // Zonas primero (quedan detrás de las velas).
      c.window(SESSION, ENTRY_BAR, "Sesión: 20:00 a 22:00 de Nueva York (M1)", "1-", 0);
      c.box(x(BLOCK) - stepX / 2, RIGHT, BLOCK_OPEN, at(BARS, BLOCK)[3], "zone ob", "5-", 0);
      c.box(x(ENTRY_BAR), RIGHT, ENTRY, SL, "risk", "7-", 0);
      c.box(x(ENTRY_BAR), RIGHT, TP, ENTRY, "reward", "7-", 0);

      const firstOfStep: Record<number, number> = {};
      BARS.forEach(([, , , , s], i) => c.candle(i, `${s}-`, i - (firstOfStep[s] ??= i)));

      // 2 · Máximo y mínimo de M15
      c.hline(x(M15.high.i) - stepX / 2, RIGHT, M15.high.price, "level", "2-", 0);
      c.hline(x(M15.low.i) - stepX / 2, RIGHT, M15.low.price, "level", "2-", 1);
      scene.label(x(M15.high.i), y(M15.high.price) - 6, "Máximo de M15", "2-", 0);
      scene.label(x(M15.low.i), y(M15.low.price) + 16, "Mínimo de M15", "2-", 1);

      // 3 · Ruptura del mínimo
      c.ring(BREAK, "3", 5);
      scene.label(x(BREAK), PLOT.bottom + 13, "Ruptura", "3-", 5, "middle", "strong");

      // 4 · Último máximo de M1 y la vela que cierra por encima
      c.hline(x(SWING.i) - stepX / 2, x(MSS) + stepX / 2, SWING.price, "level", "4-", 0);
      c.ring(MSS, "4", 3);
      scene.label(x(MSS), y(at(BARS, MSS)[1]) - 10, "Cambio de estructura", "4-", 3, "middle", "strong");

      // 5 · Order block
      c.ring(BLOCK, "5", 0);
      scene.label(x(MSS) + 12, y(BLOCK_OPEN) + 20, "Order block", "5-", 1, "start", "strong");

      // 6 · Vuelta al order block: entrada
      c.ring(ENTRY_BAR, "6", 1);
      c.dot(x(ENTRY_BAR), y(ENTRY), "6-", 1);

      // 7 · Entrada, SL, break even y TP
      c.hline(x(ENTRY_BAR), RIGHT, ENTRY, "entry", "6-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, SL, "sl", "7-", 1);
      c.hline(x(ENTRY_BAR), RIGHT, BREAK_EVEN, "tp", "7-", 2);
      c.hline(x(ENTRY_BAR), RIGHT, TP, "tp", "7-", 3);
      const side = RIGHT + 6;
      scene.label(side, y(ENTRY) + 4, "Entrada", "6-", 1, "start", "strong");
      scene.label(side, y(SL) + 4, "SL · −1R", "7-", 1);
      scene.label(side, y(BREAK_EVEN) + 4, "TP1 · 1R: break even", "7-", 2);
      scene.label(side, y(TP) + 4, "TP2 · 2R", "7-", 3);
    },
  };
}
