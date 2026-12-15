import type { PositionItem, SignalItem } from "@/shared/api/contract";
import { percent } from "@/shared/lib/format";

export type OutcomeKey = "none" | NonNullable<SignalItem["outcome"]>;

const ACCEPTED_OUTCOME: Readonly<Record<OutcomeKey, string>> = {
  none: "En curso",
  won: "✓ TP alcanzado",
  lost: "✗ SL alcanzado",
  no_result: "Sin TP ni SL en 40 velas",
  closed: "Cerrada manualmente",
};
const MISSED_OUTCOME: Readonly<Record<OutcomeKey, { short: string; long: string }>> = {
  none: { short: "En seguimiento", long: "En seguimiento" },
  won: { short: "Habría ganado", long: "✓ Habría llegado al TP" },
  lost: { short: "Habría perdido", long: "✗ Habría tocado el SL" },
  no_result: { short: "Sin resultado", long: "Sin TP ni SL en 40 velas" },
  closed: { short: "Cerrada", long: "Cerrada" },
};

/** Cómo acabó, según se aceptara o ya no se pudiera entrar. Null si está pendiente. */
export function outcomeText({ status, outcome }: Pick<SignalItem, "status" | "outcome">) {
  const key: OutcomeKey = outcome ?? "none";
  if (status === "accepted") return { short: ACCEPTED_OUTCOME[key], long: ACCEPTED_OUTCOME[key] };
  return status === "missed" ? MISSED_OUTCOME[key] : null;
}

export const hasLadder = (signal: Pick<SignalItem, "tps">): boolean => (signal.tps?.length ?? 0) > 1;

/** «75% de llegar a TP1 (110 casos)» */
export function probabilityText(signal: SignalItem): string {
  if (signal.probability === null) return "sin historial";
  const samples = signal.samples ?? 0;
  const target = hasLadder(signal) ? " de llegar a TP1" : "";
  return `${percent(signal.probability)}${target} (${samples} casos${samples < 20 ? ", pocos datos" : ""})`;
}

export function probabilityTitle(signal: SignalItem): string {
  if (signal.probability === null) return "Sin historial para calcular la probabilidad";
  const cases = `${percent(signal.probability)} de ${signal.samples} casos`;
  return hasLadder(signal)
    ? `Probabilidad: en el historial llegó a TP1 antes que al SL en el ${cases} (al llegar, el SL pasa a break even)`
    : `Probabilidad: en el historial llegó al TP antes que al SL en el ${cases}`;
}

/** Cómo sale una señal con escalera. `closeAtAll`: el botón TP1, TP2 o TP3 de su símbolo, con el que se abrirá. */
export function exitText(
  signal: Pick<SignalItem, "status" | "symbol" | "close_at">,
  closeAtAll: Readonly<Record<string, number>> | null,
): string {
  const isOpen = signal.status === "accepted";
  const closeAt = isOpen ? signal.close_at : (closeAtAll?.[signal.symbol] ?? null);
  const button = !isOpen && closeAt ? ` (botón TP${closeAt} de ${signal.symbol})` : "";
  if (closeAt === 1) return `Entera en TP1${button}`;
  if (closeAt === 2) return `Parcial y SL a break even en TP1, trailing; entera en TP2${button}`;
  return `Escalera: parciales en TP1 y TP2, SL a break even en TP1 y a TP1 en TP2, trailing desde TP1${button}`;
}

/** «TP1 4010.00 ✓ · TP2 4020.00» */
export const targetsText = (tps: readonly number[], reached: number, digits: number): string =>
  tps.map((price, index) => `TP${index + 1} ${price.toFixed(digits)}${index < reached ? " ✓" : ""}`).join(" · ");

// ---------- Probabilidad de una operación abierta ----------

export type OddsBasis = "strategy" | "telegram" | "distances";

const ODDS_BASIS: Readonly<Record<OddsBasis, string>> = {
  strategy:
    "parte de lo que acertó su estrategia en el historial (llegar a TP1 antes que al SL) y se ajusta con la distancia " +
    "del precio al TP y al SL",
  telegram:
    "parte de lo que acertaron las señales de Telegram del historial frente a entradas al azar con las mismas " +
    "distancias, y se ajusta con la distancia del precio al TP y al SL",
  distances: "solo por la distancia del precio al TP y al SL (no hay estrategia detrás)",
};

export interface OpenOdds {
  prob_live: number | null;
  prob_open?: number | null;
  prob_target?: number | null;
}

/** `change`: puntos que ha subido o bajado desde que se abrió. Null si no se puede calcular la probabilidad. */
export function oddsText(odds: OpenOdds, basis: OddsBasis) {
  const { prob_live: live, prob_open: opened = null, prob_target: target = null } = odds;
  if (live === null) return null;
  const isPastFirst = target !== null && target > 1;
  const name = target ? `TP${target}` : "TP";
  const isComparable = opened !== null && target === 1;
  return {
    target: name,
    value: percent(live),
    note: isComparable ? ` · al abrir ${percent(opened)}` : isPastFirst ? " · SL ya en la entrada o mejor" : "",
    change: isComparable ? Math.round((live - opened) * 100) : 0,
    title:
      `Probabilidad de llegar a ${name} antes que al SL, con el precio de ahora: ${ODDS_BASIS[basis]}.` +
      `${isPastFirst ? " Tras TP1 cuentan solo las distancias." : ""} Es una estimación, no una garantía.`,
  };
}

// ---------- Simulado u operar ----------

export const ticketText = (ticket: number, isSimulated: boolean): string =>
  `${isSimulated ? "Simulada" : "MT5"} #${ticket}`;

export const closeTitle = (isSimulated: boolean): string =>
  isSimulated
    ? "Cierra ahora la operación simulada al precio de mercado"
    : "Cierra ahora la posición en MetaTrader al precio de mercado";

export function acceptTitle(
  side: SignalItem["side"],
  lot: string,
  { isSimulated, isReal }: { isSimulated: boolean; isReal: boolean },
): string {
  const verb = side === "long" ? "compra" : "venta";
  return isSimulated
    ? `Abre una ${verb} simulada de ${lot} lotes con el SL y el TP de la señal`
    : `Abre una ${verb} de ${lot} lotes${isReal ? " · REAL" : ""} en MetaTrader con el SL y el TP de la señal`;
}

const ORIGIN_NAMES: Readonly<Record<PositionItem["origin"], string>> = {
  mobile: "Celular",
  web: "Web",
  desktop: "Escritorio",
  expert: "Otro programa",
  other: "Otro",
};
export const originText = (origin: PositionItem["origin"]): string => ORIGIN_NAMES[origin];
