import type { FibonacciResponse, Study } from "@/shared/api/contract";
import { exactPercent, percent, serverDate } from "@/shared/lib/format";

type Impulse = NonNullable<FibonacciResponse["fib"]>;
type StudyRow = Study["rows"][number];
type StudyTarget = StudyRow["targets"][number];

// Las velas llevan la hora del servidor, como en la gráfica del Panel.
const momentFormat = new Intl.DateTimeFormat("es", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
});
const momentOf = (time: number): string => momentFormat.format(time * 1000);
export const thousands = (count: number): string => count.toLocaleString("es");
export const rewardText = (value: number): string => `${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(2)}R`;

/**
 * Lo que se gana, en R, al entrar en el retroceso `entry` con el SL en A. `target`: 0 es B; si no, la extensión. En un
 * impulso de tamaño 1 se arriesga 1 − `entry`.
 */
const rewardOf = (entry: number, target: number): number =>
  (target === 0 ? entry : entry + target - 1) / (1 - entry);

export const fibonacciNote = ({ symbol, timeframe }: FibonacciResponse): string =>
  `${symbol} · ${timeframe}. No es un agente: ninguno opera con Fibonacci. Es para ver cómo podría usarse; el impulso es ` +
  "el mismo que dibuja el botón «Fibo» de la gráfica. Se actualiza cada 10 s.";

// ---------- El impulso de ahora ----------

const sizeOf = (fib: Impulse): number => Math.abs(fib.b.price - fib.a.price);

function positionText({ now }: Impulse): string {
  if (now < 0) return `ya superó B: va por el ${exactPercent(1 - now)} de la extensión`;
  if (now > 1) return "pasó de A: el impulso ya no vale";
  return `está en el ${exactPercent(now)} del retroceso`;
}

export function impulseText({ fib, timeframe, digits }: FibonacciResponse): string {
  if (!fib) return `Aún no hay ningún impulso en ${timeframe}: hacen falta más velas cerradas.`;
  const isUp = fib.dir > 0;
  const size = sizeOf(fib);
  const point = ({ price, time }: Impulse["a"]) => `(${price.toFixed(digits)}, ${momentOf(time)})`;
  return (
    `Impulso ${isUp ? "alcista" : "bajista"} en ${timeframe}: de A ${point(fib.a)} a B ${point(fib.b)}, ` +
    `${size.toFixed(digits)}${fib.atr ? ` (${(size / fib.atr).toFixed(1)} ATR)` : ""}. El último cierre ${positionText(fib)}.` +
    (fib.b_confirmed
      ? ""
      : ` B aún no está confirmado: si el precio sigue ${isUp ? "subiendo" : "bajando"}, B se mueve con él.`)
  );
}

/** Qué haría con el impulso de ahora quien lo usara. */
function planText({ fib, digits }: FibonacciResponse): string {
  if (!fib) return "aún no hay ninguno.";
  const price = (value: number) => value.toFixed(digits);
  const at = (ratio: number) => price(fib.levels.find((level) => level.ratio === ratio)?.price ?? Number.NaN);
  if (fib.now < 0) {
    return (
      "el precio ya superó B, así que el retroceso de este impulso ya no da entrada; la extensión marca hasta dónde " +
      `podría llegar: 127.2 % en ${at(1.272)} y 161.8 % en ${at(1.618)}.`
    );
  }
  const entry = [0.618, 0.786].find((ratio) => fib.now < ratio);
  if (entry === undefined) return "el precio ya pasó del 78.6 %: este impulso está casi roto; mejor esperar al siguiente.";
  const risk = sizeOf(fib) * (1 - entry);
  const reward = (target: number) => `${rewardOf(entry, target).toFixed(1)}R`;
  return (
    `${fib.dir > 0 ? "una compra" : "una venta"} limitada en el ${exactPercent(entry)} (${at(entry)}) con el SL en A ` +
    `(${price(fib.a.price)}) arriesgaría ${price(risk)}${fib.atr ? ` (${(risk / fib.atr).toFixed(1)} ATR)` : ""}. ` +
    `Con el TP en B (${price(fib.b.price)}) ganaría ${reward(0)}; en 127.2 % (${at(1.272)}), ${reward(1.272)}, y en ` +
    `161.8 % (${at(1.618)}), ${reward(1.618)}.`
  );
}

export const usageTips = (data: FibonacciResponse): { title: string; text: string }[] => [
  {
    title: "Retroceso para entrar.",
    text:
      "Tras un impulso, el precio suele corregir antes de seguir. Los retrocesos de 38.2, 50 y 61.8 % son donde muchos " +
      "traders esperan que acabe la corrección: ahí se podría poner una orden limitada a favor del impulso (una compra " +
      "si es alcista, una venta si es bajista), con el SL en A (100 %): si el precio pasa de A, el impulso ya no vale. " +
      "Así se mide en el estudio de abajo.",
  },
  {
    title: "Extensión para salir.",
    text:
      "Si el precio supera B, la extensión de 127.2 % y la de 161.8 % son objetivos para los TP. B (0 %) es el más " +
      "cercano: sirve para un primer TP o para subir el SL a la entrada.",
  },
  { title: "Con el impulso de ahora:", text: planText(data) },
  {
    title: "Mejor con algo más.",
    text:
      "Un nivel de Fibonacci que coincide con un soporte o una resistencia (el botón «S/R» de la gráfica), un Order " +
      "Block o un FVG pesa más que uno solo.",
  },
  {
    title: "Mira el historial (abajo).",
    text:
      "Entrar más hondo acierta menos, pero gana más cuando acierta: lo que cuenta es el R medio después del spread, no " +
      "solo el % de aciertos.",
  },
];

// ---------- El estudio del historial ----------

export const NO_STUDY_TEXT =
  "Se calcula con el backtest (al arrancar el servidor y cada 3 h). Aún no está: vuelve en unos minutos.";

export function studyNote(study: Study, { symbol, params }: FibonacciResponse): string {
  const dates = [study.from, study.to].map((time) => (time === null ? "—" : serverDate(time))).join(" – ");
  return (
    `${symbol} ${study.tf}: ${thousands(study.bars)} velas (${dates}), ${thousands(study.impulses)} impulsos con alguna ` +
    "entrada. Vela a vela, sin mirar el futuro: con el impulso de cada momento, una orden limitada la primera vez que el " +
    "precio toca el nivel, SL en A (100 %) y cada TP por separado, con el spread de cada vela. Si una vela toca el SL y " +
    `el TP, cuenta el SL. Lo que sigue abierto tras ${thousands(params.max_bars[study.tf] ?? 0)} velas se cierra a mercado. ` +
    "«% · R»: cuántas llegaron al TP y lo ganado por operación, en R (lo arriesgado)."
  );
}

export const targetTitle = (row: StudyRow, target: StudyTarget): string =>
  `Llegaron al TP el ${percent(target.hit)}. Para no perder (sin el spread) haría falta el ${percent(target.break_even)}: ` +
  `el TP está a ${rewardOf(row.ratio, target.ratio).toFixed(1)}R.`;

const MIN_TRADES = 30;

/** La mejor combinación y qué se puede concluir de ella. */
export function studyConclusion(study: Study): string {
  const combinations = study.rows
    .filter((row) => row.trades >= MIN_TRADES)
    .flatMap((row) => row.targets.flatMap(({ ratio, avg_r }) => (avg_r === null ? [] : { row, target: ratio, average: avg_r })))
    .toSorted((a, b) => b.average - a.average);
  const [best] = combinations;
  const bestText = best
    ? `La mejor: entrar en el ${exactPercent(best.row.ratio)}${best.row.fib ? "" : " (control)"} con el TP en ` +
      `${best.target === 0 ? "B" : exactPercent(best.target)}, ${rewardText(best.average)} por operación en ` +
      `${thousands(best.row.trades)} entradas. ` +
      (best.average <= 0
        ? "Ninguna combinación gana después del spread: en este historial, Fibonacci solo no basta. "
        : "")
    : "";
  return (
    `${bestText}Con 18 combinaciones, alguna sale bien por suerte: fíjate en si se repite en M15, M30 y H1. Los niveles de ` +
    "45 y 70 % no son de Fibonacci: están para comparar. Si dan lo mismo que los de Fibonacci, en el oro esos niveles no " +
    "tienen nada especial. Es el pasado: no asegura lo que vendrá."
  );
}
