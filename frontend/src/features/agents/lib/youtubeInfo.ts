import type { StrategyAgent } from "@/shared/api/contract";
import { andList } from "@/shared/lib/format";
import type { LiveState } from "@/shared/live/state";
import type { YoutubeAgent } from "@/shared/trading/names";
import type { AgentStatus } from "./agentStatus";

/** Lo que explica la ventana de un agente de YouTube: qué hace, cómo entra y cómo sale. */
interface YoutubeText {
  symbols: readonly string[];
  timeframe: string;
  what: readonly string[];
  entry: string;
  exit: string;
}

const TEXTS: Readonly<Record<YoutubeAgent, YoutubeText>> = {
  caja: {
    symbols: ["XAUUSD"],
    timeframe: "M5",
    what: [
      "1. La vela de M15 de las 9:30 de Nueva York (de 9:30 a 9:45) es la caja: de la mecha de arriba a la de abajo.",
      "2. De 9:45 a 12:00, en M5, espera que una vela cierre fuera: por arriba busca compras y por abajo, ventas.",
      "3. Después espera que el precio vuelva a tocar la caja y una vela envolvente a favor (envuelve la anterior, " +
        "contraria, y es más grande). Si antes cierra fuera por el otro lado, ese día no opera.",
    ],
    entry: "Entra a mercado al cierre de la envolvente. Una sola operación al día.",
    exit: "SL en la mitad de la caja y TP a la distancia del tamaño de la caja.",
  },
  apertura935: {
    symbols: ["XAUUSD"],
    timeframe: "M5",
    what: [
      "1. Marca el máximo y el mínimo de la vela de M5 de las 9:30 de Nueva York.",
      "2. Hasta las 12:00 espera que una vela de M5 cierre fuera de ese rango: por arriba, compras; por abajo, ventas.",
      "3. Espera el retesteo: una vela que vuelve a tocar el nivel roto y cierra fuera. Si antes cierra al otro lado " +
        "de la mitad del rango, ese día no opera.",
    ],
    entry: "Entra a mercado al cierre del retesteo. Una sola operación al día.",
    exit: "SL en la mitad del rango y TP a 2R (dos veces el riesgo).",
  },
  rsi_soporte: {
    symbols: ["XAUUSD"],
    timeframe: "H1",
    what: [
      "En H1, tres cosas a la vez. En compras: el RSI(14) bajo 30 (sobreventa), el precio en un soporte (a menos del " +
        "15 % del recorrido de las últimas 14 velas de un mínimo de las últimas 150) y una vela alcista que cierra " +
        "sobre el máximo de la anterior.",
      "En ventas, al revés: RSI sobre 70, una resistencia y una vela bajista que cierra bajo el mínimo de la anterior.",
    ],
    entry: "Entra a mercado al cierre de la vela de giro.",
    exit: "SL más allá del extremo de las últimas 4 velas y TP a 2R.",
  },
  ema_pullback: {
    symbols: ["XAUUSD"],
    timeframe: "M5",
    what: [
      "1. La tendencia la da la EMA 50 de H1: si la última vela de H1 cerró sobre ella, solo compras; debajo, ventas.",
      "2. En M5, el precio va a favor de su EMA 50 y vuelve a tocarla (el pullback).",
      "3. Una vela que toca la EMA 50 con la mecha y cierra del lado de la tendencia, a favor. Como mucho una entrada " +
        "cada hora.",
    ],
    entry: "Entra a mercado al cierre de esa vela de M5.",
    exit: "SL más allá del extremo de las últimas 6 velas y TP a 2R.",
  },
  ema_pivotes: {
    symbols: ["BTCUSD"],
    timeframe: "H1",
    what: [
      "1. En H1, una vela que cruza la EMA 50: cerrar encima tras cerrar debajo es compra; al revés, venta.",
      "2. Los puntos pivote del día anterior de Nueva York (pivote, R1 y S1): si hay uno entre la entrada y 1R, no " +
        "entra, porque el precio suele frenar ahí.",
    ],
    entry: "Entra a mercado al cierre de la vela del cruce.",
    exit: "SL más allá del extremo de las últimas 11 velas y TP a 1,5R (el video sale con la EMA; el TP fijo funcionó mejor).",
  },
};

export const youtubeAgent = (state: LiveState, agent: YoutubeAgent): StrategyAgent | null =>
  state.strategyAgents?.find((item) => item.agent === agent) ?? null;

/** Los símbolos que opera: los de la cuenta que sirven o, hasta saberlo, los del estudio. */
export const youtubeSymbols = (state: LiveState, agent: YoutubeAgent): readonly string[] =>
  youtubeAgent(state, agent)?.symbols ?? TEXTS[agent].symbols;

export function youtubeStatus(state: LiveState, agent: YoutubeAgent): AgentStatus {
  const item = youtubeAgent(state, agent);
  if (!item) return { kind: "starting", text: "Conectando…", details: [] };
  const symbols = andList(item.symbols);
  if (!item.symbols.length) {
    const wanted = andList(TEXTS[agent].symbols);
    return { kind: "paused", text: `Sin ${wanted} en la cuenta`, details: [`Solo opera ${wanted}.`] };
  }
  return {
    kind: item.enabled ? "connected" : "paused",
    text: `${item.enabled ? "Activo" : "Desactivado"} · ${symbols} ${item.timeframe}`,
    details: [
      `Busca sus entradas en ${symbols}, en ${item.timeframe}. Sus señales salen en «Posibles trades».`,
      item.enabled ? "Las abre él solo en MetaTrader." : "Márcalo para que las abra él solo; si no, acéptalas tú.",
    ],
  };
}

export function youtubeDescription(state: LiveState, agent: YoutubeAgent) {
  const text = TEXTS[agent];
  const item = youtubeAgent(state, agent);
  const symbols = andList(youtubeSymbols(state, agent));
  const [link = "", author = ""] = (item?.video ?? "").split(" (");
  const close = item?.close_hour ?? null;
  return {
    what: [
      `La estrategia «${item?.name ?? agent}» de ${author.replace(")", "") || "YouTube"}${link ? ` (${link})` : ""}, ` +
        `solo en ${symbols}: es donde pasó el backtest del estudio. La lección del grupo «Estrategias de YouTube» de ` +
        "Aprendizaje la explica paso a paso.",
      ...text.what,
    ],
    how: [
      text.entry,
      "La señal sale en «Posibles trades» y, con la casilla marcada, la abre él solo con el lotaje de su símbolo, " +
        "salvo que el backtest con Monte Carlo la dé por perdedora («no rentable»).",
      "Puede tener varias abiertas a la vez: sus reglas ya dan una entrada por ocasión y así salió rentable en el estudio.",
    ],
    exit: [
      `${text.exit} Sin parciales ni trailing: un solo TP, que cierra toda la posición.`,
      ...(close === null ? [] : [`Lo que siga abierto a las ${close}:00 de Nueva York lo cierra a mercado.`]),
    ],
  };
}

export const youtubeWarning = (state: LiveState, agent: YoutubeAgent): string =>
  `abrirá operaciones REALES él solo con sus señales en ${andList(youtubeSymbols(state, agent))}`;
