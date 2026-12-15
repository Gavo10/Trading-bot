import { exactPercent } from "../lib/figures";
import type { Lesson } from "../lib/lesson";
import { type Bar, RIGHT, type Scene, type SceneChart, at } from "../lib/scene";

/**
 * Retroceso y extensión, que no usa ningún agente. Con estas velas, y 20 previas que no se dibujan, el bot da el impulso
 * de A a B; el precio toca el 38.2 % en la vela 20, el 50 % en la 22 y el 61.8 % en la 24, y no llega al 161.8 %.
 */
export function fibonacciLessons(): readonly Lesson[] {
  const BARS: readonly Bar[] = [
    [110.6, 111.05, 108.75, 109.2], [109.2, 109.65, 106.35, 106.8], [106.8, 107.25, 103.65, 104.1],
    [104.1, 104.55, 101.15, 101.6], [101.6, 102.05, 100, 100.9], [100.9, 103.65, 100.45, 103.2],
    [103.2, 106.35, 102.75, 105.9], [105.9, 106.35, 104.65, 105.1], [105.1, 108.85, 104.65, 108.4],
    [108.4, 111.65, 107.95, 111.2], [111.2, 111.65, 109.95, 110.4], [110.4, 114.05, 109.95, 113.6],
    [113.6, 116.55, 113.15, 116.1], [116.1, 116.55, 114.75, 115.2], [115.2, 118.25, 114.75, 117.8],
    [117.8, 119.55, 117.35, 119.1], [119.1, 120, 117.95, 118.4], [118.4, 118.85, 115.75, 116.2],
    [116.2, 116.65, 113.55, 114], [114, 115.35, 113.55, 114.9], [114.9, 115.35, 112.15, 112.6],
    [112.6, 113.85, 112.15, 113.4], [113.4, 113.85, 109.8, 110.6], [110.6, 111.85, 110.15, 111.4],
    [111.4, 111.85, 107.3, 108.4], [108.4, 111.35, 107.95, 110.9], [110.9, 113.15, 110.45, 112.7],
    [112.7, 113.15, 111.55, 112], [112, 115.05, 111.55, 114.6], [114.6, 116.85, 114.15, 116.4],
    [116.4, 116.85, 115.15, 115.6], [115.6, 120.4, 115.15, 119.3], [119.3, 121.85, 118.85, 121.4],
    [121.4, 121.85, 120.15, 120.6], [120.6, 123.35, 120.15, 122.9], [122.9, 124.75, 122.45, 124.3],
    [124.3, 125.8, 123.85, 124.9], [124.9, 125.35, 123.15, 123.6], [123.6, 124.05, 121.95, 122.4],
    [122.4, 123.55, 121.95, 123.1],
  ];
  const A = { i: 4, price: 100 };
  const B = { i: 16, price: 120 };
  const C = 24;       // la vela que toca el 61.8 %: la entrada
  const BACK = 31;    // vuelve a B
  const EXT = 36;     // toca el 127.2 %
  const SIZE = B.price - A.price;
  const ret = (r: number) => B.price - r * SIZE;   // retroceso: desde B hacia A
  const ext = (r: number) => A.price + r * SIZE;   // extensión: desde A, más allá de B
  const ENTRY = ret(0.618);
  const RISK = ENTRY - A.price;
  const rr = (price: number) => ((price - ENTRY) / RISK).toFixed(1);
  const SWITCH = at(BARS, C)[2] + SIZE;  // por encima, el tramo desde C sería más grande que el impulso
  const fmt = (price: number) => price.toFixed(2);
  const side = RIGHT + 6;
  const NOTE = "Velas inventadas para explicar, no datos reales, y sin spread. A, B y los niveles son los que les calcula"
    + " el propio bot, igual que en la gráfica.";

  // A, B y el impulso (paso 1); B y la línea salen con la vela `order`
  function drawImpulse(scene: Scene, c: SceneChart, order: number) {
    scene.add("line", { x1: c.x(A.i), y1: c.y(A.price), x2: c.x(B.i), y2: c.y(B.price), className: "fib-leg" }, "1-", order);
    c.dot(c.x(A.i), c.y(A.price), "1-", 0);
    scene.label(c.x(A.i), c.y(A.price) + 24, "A", "1-", 0, "middle", "strong");
    c.dot(c.x(B.i), c.y(B.price), "1-", order);
    scene.label(c.x(B.i), c.y(B.price) - 12, "B", "1-", order, "middle", "strong");
  }

  const retracement: Lesson = {
    id: "fib-retracement", group: "Fibonacci", name: "Retroceso", title: "Retroceso de Fibonacci",
    intro: "Cómo podría usarse el retroceso de Fibonacci para entrar, con una compra de ejemplo paso a paso. Ningún agente"
      + " del bot lo usa: es para ti (el botón «Fibo» de la gráfica y Análisis › Fibonacci). En ventas, al revés: el"
      + " impulso baja y se vende en el rebote.",
    note: NOTE,
    stagger: { 1: 90, 3: 300, 5: 300 },
    steps: [
      { title: "El impulso",
        text: "El precio sube con fuerza de A, un mínimo, a B, un máximo. El bot los marca con un zigzag: un máximo o un"
          + " mínimo cuenta cuando el precio se da la vuelta al menos 3 ATR desde él. De los 3 últimos tramos del"
          + " zigzag, el impulso es el más grande." },
      { title: "Los niveles de retroceso",
        text: "Miden cuánto devuelve el precio del impulso: el 23.6, 38.2, 50, 61.8 y 78.6 % de su tamaño, contados desde"
          + " B hacia A (en uno alcista, B − r × (B − A)). B es el 0 % y A, el 100 %.",
        after: "Salen de la sucesión de Fibonacci (61.8 % es la proporción áurea) y los miran tantos traders que a veces se"
          + " cumplen solos. Pero no son magia: en Análisis › Fibonacci puedes ver si en el oro funcionan mejor que"
          + " otros niveles cualquiera." },
      { title: "La corrección",
        text: "Tras el impulso, el precio corrige: pasa por el 23.6, el 38.2 y el 50 % y toca el 61.8 %. La zona entre el"
          + " 50 y el 61.8 % (sombreada) es la que más se mira para entrar." },
      { title: "Cómo podría usarse para entrar",
        text: "A favor del impulso, con una orden limitada puesta de antemano:",
        list: [
          `Compra limitada en el 61.8 % (${fmt(ENTRY)}): se llena cuando el precio lo toca.`,
          `SL en A, el 100 % (${fmt(A.price)}): si el precio pasa de ahí, el impulso ya no vale. Arriesga ${fmt(RISK)}: 1R.`,
          `TP en B, el 0 % (${fmt(B.price)}): que el precio vuelva al final del impulso. Gana`
            + ` ${fmt(B.price - ENTRY)}: ${rr(B.price)}R.`,
        ],
        after: "Entrar más hondo (78.6 %) arriesga menos y gana más si sale, pero el precio llega menos veces; más arriba"
          + " (38.2 %), al revés." },
      { title: "Vuelve a B",
        text: `El precio rebota y vuelve a B: el TP, +${rr(B.price)}R. Si hubiera roto A, habría sido −1R. No siempre sale`
          + " así: en Análisis › Fibonacci verás cuántas veces habría salido en el historial del oro, nivel por nivel y"
          + " con el spread.",
        after: "Lo que puede pasar después de B es la extensión (la lección siguiente)." },
    ],
    draw: (scene) => {
      const bars = BARS.slice(0, BACK + 1);
      const c = scene.chart(bars, { min: 98.6, max: 122.4 }, 12, 372);
      const xa = c.x(A.i);
      // La operación (paso 4) y la zona de 50 a 61.8 % (paso 3), detrás de todo
      c.box(c.x(C), RIGHT, B.price, ENTRY, "reward", "4-", 0);
      c.box(c.x(C), RIGHT, ENTRY, A.price, "risk", "4-", 0);
      c.box(xa, RIGHT, ret(0.5), ret(0.618), "fib-pocket", "3-", 0);
      // 2 · Los niveles, desde A; a la derecha, su nombre (en el paso 4, los de la operación)
      [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1].forEach((r, k) => {
        const edge = r === 0 || r === 1;
        c.hline(xa, RIGHT, ret(r), edge ? "fib edge" : "fib", "2-", k);
        scene.label(side, c.y(ret(r)) + 4, `${exactPercent(r)} ${fmt(ret(r))}`, [0, 0.618, 1].includes(r) ? "2-3" : "2-", k);
      });
      bars.forEach((_, i) => c.candle(i, `${i <= B.i ? 1 : i <= C ? 3 : 5}-`, i <= B.i ? i : i <= C ? i - B.i - 1 : i - C - 1));
      drawImpulse(scene, c, B.i);
      scene.label(c.x(11), c.y(106), `Impulso: ${fmt(SIZE)}`, "1-2", B.i);
      // 3 · Toca el 38.2 % (vela 20), el 50 % (22) y el 61.8 % (24)
      c.dot(c.x(20), c.y(ret(0.382)), "3", 20 - B.i - 1);
      c.dot(c.x(22), c.y(ret(0.5)), "3", 22 - B.i - 1);
      c.ring(C, "3-4", C - B.i - 1);
      scene.label(c.x(C), c.y(at(BARS, C)[2]) + 24, "Toca el 61.8 %", "3", C - B.i - 1, "middle", "strong");
      // 4 · Entrada, SL y TP
      c.hline(c.x(C), RIGHT, ENTRY, "entry", "4-", 0);
      c.hline(c.x(C), RIGHT, A.price, "sl", "4-", 1);
      c.hline(c.x(C), RIGHT, B.price, "tp", "4-", 2);
      scene.label(side, c.y(ENTRY) + 4, "Entrada", "4-", 0, "start", "strong");
      scene.label(side, c.y(A.price) + 4, "SL · −1R", "4-", 1);
      scene.label(side, c.y(B.price) + 4, `TP · +${rr(B.price)}R`, "4-", 2);
      // 5 · Vuelve a B
      c.ring(BACK, "5", BACK - C - 1);
      scene.label(c.x(BACK) - 12, c.y(at(BARS, BACK)[1]) + 4, `+${rr(B.price)}R`, "5", BACK - C - 1, "end", "strong");
    },
  };

  const extension: Lesson = {
    id: "fib-extension", group: "Fibonacci", name: "Extensión", title: "Extensión de Fibonacci",
    intro: "Cómo podría usarse la extensión de Fibonacci para poner los TP, con la misma compra de ejemplo. Ningún agente"
      + " del bot la usa. En ventas, al revés: la extensión queda por debajo del impulso.",
    note: NOTE,
    stagger: { 1: 40, 4: 300, 5: 300 },
    steps: [
      { title: "El impulso y su corrección",
        text: "El mismo ejemplo: el impulso de A a B y una corrección que acaba en C, en el 61.8 %, donde entraría la compra"
          + " limitada de la lección anterior." },
      { title: "Los niveles de extensión",
        text: "Prolongan el impulso más allá de B: el 127.2 y el 161.8 % de su tamaño, contados desde A (A + r × (B − A))."
          + " Marcan hasta dónde podría llegar el precio si supera B." },
      { title: "Cómo podría usarse para salir",
        text: `Con la entrada en el 61.8 % y el SL en A (1R = ${fmt(RISK)}), cada nivel puede ser un TP:`,
        list: [
          `TP1 en B, el 0 % (${fmt(B.price)}): +${rr(B.price)}R.`,
          `TP2 en la extensión de 127.2 % (${fmt(ext(1.272))}): +${rr(ext(1.272))}R.`,
          `TP3 en la de 161.8 % (${fmt(ext(1.618))}): +${rr(ext(1.618))}R.`,
        ],
        after: "Con varios TP se cierra por partes y, al tocar TP1, se puede subir el SL a la entrada: ya no puede perder." },
      { title: "Supera B y llega al 127.2 %",
        text: `① El precio vuelve a B (TP1) y sigue: ② toca el 127.2 % (TP2). El 161.8 % esta vez no llega: quedaba a`
          + ` ${rr(ext(1.618))}R y el precio se para antes.` },
      { title: "Cuándo cambia el impulso",
        text: `Si el precio hubiera seguido subiendo, por encima de ${fmt(SWITCH)} (C más el tamaño del impulso) el tramo`
          + " nuevo, desde C, sería más grande que el impulso y pasaría a serlo: el botón «Fibo» de la gráfica siempre"
          + " dibuja el último impulso, así que sus niveles cambiarían.",
        after: "Los TP ya puestos no cambian. En Análisis › Fibonacci verás qué habría pasado en el historial del oro con"
          + " cada TP: B, 127.2 % y 161.8 %." },
    ],
    draw: (scene) => {
      const c = scene.chart(BARS, { min: 98.6, max: 134.2 }, 12, 372);
      const xa = c.x(A.i);
      // La operación (paso 3), detrás de todo
      c.box(c.x(C), RIGHT, ext(1.618), ENTRY, "reward", "3-", 0);
      c.box(c.x(C), RIGHT, ENTRY, A.price, "risk", "3-", 0);
      // 1 · El retroceso (tenue: ya se vio) con sus bordes y el 61.8 %; 2 · la extensión
      [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1].forEach((r) => {
        const main = [0, 0.618, 1].includes(r);
        c.hline(xa, RIGHT, ret(r), r === 0 || r === 1 ? "fib edge" : main ? "fib" : "fib faint", "1-", 0);
        if (main) scene.label(side, c.y(ret(r)) + 4, `${exactPercent(r)} ${fmt(ret(r))}`, "1-2", 0);
      });
      [1.272, 1.618].forEach((r, k) => {
        c.hline(xa, RIGHT, ext(r), "fib ext", "2-", k);
        scene.label(side, c.y(ext(r)) + 4, `${exactPercent(r)} ${fmt(ext(r))}`, "2", k);
      });
      BARS.forEach((_, i) => c.candle(i, `${i <= C ? 1 : i <= EXT ? 4 : 5}-`, i <= C ? i : i <= EXT ? i - C - 1 : i - EXT - 1));
      drawImpulse(scene, c, B.i);
      c.ring(C, "1-3", C);
      scene.label(c.x(C), c.y(at(BARS, C)[2]) + 24, "C · 61.8 %", "1-", C, "middle", "strong");
      // 3 · Entrada, SL y los tres TP
      c.hline(c.x(C), RIGHT, ENTRY, "entry", "3-", 0);
      c.hline(c.x(C), RIGHT, A.price, "sl", "3-", 1);
      [B.price, ext(1.272), ext(1.618)].forEach((price, k) => {
        c.hline(c.x(C), RIGHT, price, "tp", "3-", 2 + k);
        scene.label(side, c.y(price) + 4, `TP${k + 1} · +${rr(price)}R`, "3-", 2 + k);
      });
      scene.label(side, c.y(ENTRY) + 4, "Entrada", "3-", 0, "start", "strong");
      scene.label(side, c.y(A.price) + 4, "SL · −1R", "3-", 1);
      // 4 · ① vuelve a B, ② toca el 127.2 %
      c.marker(c.x(BACK), c.y(at(BARS, BACK)[1]) - 18, "1", "4", BACK - C - 1);  // en el paso 5 tapaban su línea
      c.marker(c.x(EXT), c.y(at(BARS, EXT)[1]) - 18, "2", "4", EXT - C - 1);
      // 5 · Por encima de aquí, el tramo desde C sería el impulso
      c.hline(xa, RIGHT, SWITCH, "level", "5", 0);
      scene.label(xa + 4, c.y(SWITCH) - 8, "Por encima, el impulso sería el tramo desde C", "5", 0);
    },
  };
  return [retracement, extension];
}
