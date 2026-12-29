import type { ExitParameters, WatchItem } from "@/shared/api/contract";
import { andList, percent } from "@/shared/lib/format";
import type { LiveState } from "@/shared/live/state";
import {
  AGENT_NAMES,
  type AgentName,
  SIDE_ARROW,
  YOUTUBE_AGENTS,
  type YoutubeAgent,
  channelShort,
} from "@/shared/trading/names";
import { PATTERN_TIMEFRAMES, ZONE_ENTRY_TIMEFRAMES } from "@/shared/trading/timeframes";
import {
  type AgentStatus,
  autoRuleText,
  autoStatus,
  ictStatus,
  patternsStatus,
  sessionText,
  telegramStatus,
  zonesStatus,
} from "./agentStatus";
import { backtestLines } from "./backtestInfo";
import { youtubeDescription, youtubeStatus, youtubeWarning } from "./youtubeInfo";

export interface InfoSection {
  title: string;
  lines: readonly string[];
  isMuted?: boolean;
}

/** Los parámetros de salida, hasta que el servidor diga los suyos. */
const DEFAULT_EXIT: ExitParameters = { sl_atr: 2, tp_atr: [2, 4, 10], tp_count: 3, trail_atr: 3, trail_from: 1 };
const DEFAULT_MAX_SPREAD = 0.1;

/** Los símbolos que operan los agentes del bot: todos los de la cuenta. */
const botSymbols = (state: LiveState): string =>
  andList(state.instrument?.symbols.map((symbol) => symbol.key) ?? ["XAUUSD", "EURUSD", "BTCUSD"]);

export function statusOf(agent: AgentName, state: LiveState): AgentStatus {
  switch (agent) {
    case "patterns":
      return patternsStatus(state.patternsAgent, botSymbols(state));
    case "telegram":
      return telegramStatus(state.telegram);
    case "zones":
      return zonesStatus(state.zonesAgent);
    case "ict":
      return ictStatus(state.ictAgent);
    case "auto":
      return autoStatus(state.autoAgent, botSymbols(state));
    default:
      return youtubeStatus(state, agent);
  }
}

/** Todo lo que explica la ventana de un agente: qué hace, cómo manda las señales, sus salidas y cómo está ahora. */
export function agentInfo(agent: AgentName, state: LiveState): InfoSection[] {
  const { what, how, exit } = descriptions[agent](state);
  const status = statusOf(agent, state);
  const timeframes = {
    patterns: state.patternsAgent?.timeframes ?? PATTERN_TIMEFRAMES,
    zones: state.zonesAgent?.entry_timeframes ?? ZONE_ENTRY_TIMEFRAMES,
  };
  const watched = `Qué espera ahora para entrar en ${state.symbolKey ?? ""}`.trim();
  return [
    { title: "Qué hace", lines: what },
    { title: "Cómo manda la señal de trade", lines: how },
    { title: "SL y TP", lines: exit },
    {
      title: "¿Es rentable? Backtest con Monte Carlo",
      lines: backtestLines(agent, state.backtest, timeframes),
    },
    ...(agent === "patterns" ? [{ title: watched, lines: watchLines(state) }] : []),
    { title: "Ahora", lines: agent === "auto" ? [status.text] : [status.text, ...status.details], isMuted: true },
  ];
}

function watchLines({ watch, patternsAgent }: LiveState): string[] {
  if (!watch) return ["Calculando… (se ve al cerrar la próxima vela de cada temporalidad)."];
  if (patternsAgent?.enabled === false) return ["Está apagado: no espera nada."];
  const items = watch.items.filter((item) => item.agent === "patterns");
  if (!items.length) return ["Aún no hay datos de este símbolo."];
  const line = ({ tf, side, name, text }: WatchItem) =>
    tf === "*" ? `${SIDE_ARROW[side]} ${text}` : `${tf} ${SIDE_ARROW[side]} ${name}: ${text}`;
  return items.map(line);
}

// ---------- Textos que comparten varios agentes ----------

const ONE_AT_A_TIME =
  "Una posición a la vez por estrategia y temporalidad en cada símbolo: si ya hay una abierta de la misma (la abriera " +
  "un agente o tú), los agentes no abren otra; la señal queda en la lista con el motivo.";

/** Los botones TP1, TP2 y TP3 que estén elegidos. */
function chosenTargets({ closeAtAll }: LiveState): string[] {
  const chosen = Object.entries(closeAtAll ?? {}).map(([symbol, target]) => `${symbol} en TP${target}`);
  return chosen.length ? [`Botones TP de Posibles trades: se cierran enteras ${chosen.join(", ")}.`] : [];
}

const number = (value: number): string => String(Math.round(value * 100) / 100);

/** La escalera de salidas con su trailing stop, en palabras. */
function ladderLines(exit: ExitParameters): string[] {
  const multiples = exit.tp_atr.map((atr) => `${number(atr / exit.sl_atr)}R`);
  return [
    `SL a ${number(exit.sl_atr)} ATR (de la temporalidad de la señal) de la entrada. ATR: lo que se mueve una vela de ` +
      `media. Es el riesgo, 1R. TP1, TP2 y TP3 a ${exit.tp_atr.map(number).join(", ")} ATR: ${multiples.join(", ")}.`,
    "En TP1 y TP2 cierra una parte (si el lotaje lo permite) y sube el SL: a la entrada (break even) en TP1 y a TP1 en TP2.",
    `Trailing stop: desde TP1, al cerrar cada vela el SL sigue al mejor cierre desde la entrada a ${number(exit.trail_atr)} ` +
      "ATR (nunca retrocede). Así lo que va bien se deja correr y la salida la da el trailing; TP3, a " +
      `${multiples.at(-1)}, es el TP de la posición en MetaTrader, solo un tope de seguridad.`,
    "Las partes dependen del lotaje: con 0.01 no se puede partir (una sola posición con el SL escalonado y el trailing); " +
      "con 0.02, la mitad en TP1; con 0.03 o más, tercios.",
    "Por qué: con el TP3 a 3R se cortaban los mejores trades. Con el trailing, en 17 meses de historial del oro casi " +
      "todos los Pullback y Ruptura mejoraron. Es day trading: el ATR es el de M15, M30 o H1, así que el SL queda más " +
      "lejos que en M1 o M5 y, con el mismo lotaje, cada operación arriesga más dinero.",
  ];
}

// ---------- Cada agente ----------

interface Description {
  what: readonly string[];
  how: readonly string[];
  exit: readonly string[];
}

const descriptions: Readonly<Record<AgentName, (state: LiveState) => Description>> = {
  patterns: (state) => {
    const agent = state.patternsAgent;
    return {
      what: [
        "El primer agente (Pullback, RSI y Ruptura): busca sus patrones al cerrar cada vela de " +
          `${andList(agent?.timeframes ?? PATTERN_TIMEFRAMES)} en ${botSymbols(state)}, en tres pasos y todo en la ` +
          "misma temporalidad.",
        "1. Tendencia de esa temporalidad: alcista con la EMA 20 sobre la EMA 50 y la 50 subiendo (bajista, al revés). " +
          "Solo compra con la tendencia alcista y solo vende con la bajista; sin tendencia, no opera.",
        "2. El patrón, a favor de esa tendencia. Pullback en tendencia: el precio toca la EMA 20. Reversión RSI: el " +
          "RSI(14) baja de 40 (sube de 60 en ventas); con la tendencia a favor casi nunca llega a 30/70. Ruptura de " +
          "rango: la vela cierra por encima del máximo (o por debajo del mínimo) de las 20 anteriores.",
        "3. Vela de confirmación, en esa vela o en las 2 siguientes, con la tendencia aún a favor y el precio del lado " +
          "bueno (sobre la EMA 20, más allá del nivel roto o con el RSI de vuelta sobre 40): una envolvente (su cuerpo " +
          "envuelve el de la vela anterior, de color contrario) o un martillo (una estrella fugaz en ventas: mecha de " +
          "al menos 2 veces el cuerpo y cierre en el tercio a favor). Entra al cierre de esa vela.",
        "Coste, como en todas las señales del bot: no entra si el spread pasa del " +
          `${percent(agent?.max_spread_atr ?? DEFAULT_MAX_SPREAD)} del ATR de la vela (en EURUSD, en M15 y M30 casi ` +
          "siempre lo pasa: el spread se comería el TP).",
      ],
      how: [
        "Cada señal sale en «Posibles trades» con su probabilidad: cuántas veces llegó a TP1 antes que al SL en el " +
          "historial de esa temporalidad. La abres tú con Aceptar, o «Ejecutar solas».",
        "La casilla no abre nada: decide si salen. Apagada, no salen sus posibles trades y se quitan los que nadie " +
          "abrió, así que «Ejecutar solas» tampoco los abre. Las operaciones ya abiertas siguen igual.",
        "Cada tarjeta dice qué vela la confirmó (envolvente, martillo o estrella fugaz). En la gráfica, las líneas " +
          "discontinuas marcan el precio que espera: primero el patrón (la EMA 20, el máximo de 20 velas o el cierre " +
          "que llevaría el RSI bajo 40) y, ya con el patrón, el cierre de la vela de confirmación.",
        "El backtest de cada símbolo dice qué puede abrir «Ejecutar solas»: en EURUSD casi todo sale «no rentable».",
        ONE_AT_A_TIME,
      ],
      exit: [...ladderLines(agent?.exit ?? DEFAULT_EXIT), ...chosenTargets(state)],
    };
  },

  telegram: (state) => {
    const channels = (state.telegram?.agent.channels ?? []).map(channelShort).join(", ");
    return {
      what: [
        `Lee los canales de Telegram configurados${channels && ` (${channels})`} y opera las señales de oro (XAUUSD) ` +
          "que publican.",
      ],
      how: [
        "Cuando un canal publica una señal (compra o venta, zona, SL y TPs), la interpreta. Si los niveles son " +
          "coherentes, abre a mercado con tu lotaje del oro, el SL de la señal y su último TP" +
          (state.backtest?.require_telegram
            ? ", si el backtest con Monte Carlo da a su canal por rentable."
            : ". Todas las señales de todos los canales, sea cual sea su probabilidad o el veredicto del backtest de su canal."),
        "No entra si el precio ya pasó el SL o el TP1 de la señal. Cada señal sale en la lista con el nombre de su canal.",
      ],
      exit: [
        "Los de la señal: al tocar TP1 sube el SL a la entrada (break even) y al tocar cada TP siguiente, al TP anterior.",
        "Cómo los ponen los canales (no es Fibonacci, es una escalera fija): GOLD SCALPER - IA, zona de ~1.35 ATR de M1, " +
          "SL 2 zonas más allá y TPs cada 0.6 zonas; Londres y Nueva York, zona de $5 a $7, SL $5 más allá y TPs cada " +
          "$5; Pulse, zona de $2, SL $1 más allá y TPs a $2, 3, 4, 5, 7, 10 y 15. Todos piden parciales y break even en TP1.",
      ],
    };
  },

  zones: (state) => {
    const agent = state.zonesAgent;
    return {
      what: [
        `Busca Order Blocks y FVG de ${andList(agent?.timeframes ?? ["H1", "H4"])} de los últimos ${agent?.days ?? 10} ` +
          `días en ${botSymbols(state)}, solo los que pasan al menos ${agent?.min_checks ?? 2} filtros de liquidez y ` +
          "volumen (barrido de liquidez, participación, nodo de alto volumen y, en los FVG, volumen dentro del hueco y " +
          "big trades).",
      ],
      how: [
        "Cuando el precio vuelve por primera vez a una zona, espera la confirmación en " +
          `${andList(agent?.entry_timeframes ?? ZONE_ENTRY_TIMEFRAMES)} (como mucho 2 horas en M15 y 3 en M30): una ` +
          "vela que cierra a favor de la zona y rompe el máximo (o el mínimo) de las 3 velas anteriores. Si antes una " +
          "vela cierra al otro lado de la zona, la zona no aguantó y no entra.",
        "Si el precio no se alejó demasiado de la zona, la señal sale en «Posibles trades» con su probabilidad: cuántas " +
          "veces llegó a TP1 antes que al SL en el historial de esa temporalidad.",
        "Coste, como en todas las señales del bot: no entra si el spread pasa del " +
          `${percent(agent?.max_spread_atr ?? DEFAULT_MAX_SPREAD)} del ATR de la vela de confirmación (espera otra).`,
        zonesGateText(state),
        ONE_AT_A_TIME,
      ],
      exit: [...ladderLines(agent?.exit ?? DEFAULT_EXIT), ...chosenTargets(state)],
    };
  },

  ict: (state) => {
    const agent = state.ictAgent;
    const session = sessionText(agent?.session ?? [20, 22]);
    const gold = andList(agent?.symbols.length ? agent.symbols : ["XAUUSD"]);
    return {
      what: [
        `La estrategia ICT del video de Alex Ruiz («La Mejor Estrategia De Trading Con ICT En El Oro»), solo en ${gold} ` +
          `y una operación al día, ${session} hora de Nueva York. La lección «ICT» de Aprendizaje la explica paso a paso.`,
        "1. Antes de las 20:00 marca el último máximo y el último mínimo de M15 (con 2 velas más bajas, o más altas, a " +
          "cada lado).",
        "2. Cuando una vela de M1 rompe uno de los dos, ICT lo lee como una manipulación para tomar liquidez y busca la " +
          "dirección contraria: romper el máximo da una venta y romper el mínimo, una compra.",
        "3. Espera el cambio de estructura en M1: un cierre más allá del último máximo (o mínimo) anterior al extremo de " +
          "la ruptura. Su order block es la última vela contraria antes de ese extremo.",
        "Solo la primera ruptura y el primer cambio de estructura de cada sesión: si no da la entrada, ese día no opera.",
      ],
      how: [
        "Entra cuando el precio vuelve a la apertura del order block, antes de las 22:00, a mercado al cierre de esa vela " +
          "de M1 (el bot no deja órdenes pendientes). Si antes el precio pierde el extremo de la ruptura, no entra.",
        "La señal sale en «Posibles trades» y, con la casilla marcada, la abre él solo con el lotaje del oro, salvo que " +
          "el backtest con Monte Carlo la dé por perdedora («no rentable»).",
        ONE_AT_A_TIME,
      ],
      exit: [
        "SL en el extremo de la ruptura: el riesgo, 1R. TP a " +
          `${number(agent?.target_r ?? 2)}R y el SL a la entrada (break even) al llegar a ` +
          `${number(agent?.break_even_r ?? 1)}R, sin parciales ni trailing, como en el video. Por eso su tarjeta tiene ` +
          "dos TP: TP1 solo mueve el SL y TP2 lo cierra todo.",
        ...chosenTargets(state),
      ],
    };
  },

  caja: (state) => youtubeDescription(state, "caja"),
  apertura935: (state) => youtubeDescription(state, "apertura935"),
  rsi_soporte: (state) => youtubeDescription(state, "rsi_soporte"),
  ema_pullback: (state) => youtubeDescription(state, "ema_pullback"),
  ema_pivotes: (state) => youtubeDescription(state, "ema_pivotes"),

  auto: (state) => {
    const rules = autoRuleText(state.autoAgent ?? { gate: "no_perdedora", min_probability: null, min_samples: 0 });
    return {
      what: [
        `Abre sola cualquier señal nueva de «Posibles trades» de ${botSymbols(state)} (de cualquier estrategia y ` +
          `temporalidad)${rules}.`,
        "Su casilla está en la cabecera de «Posibles trades» y vale para todos los símbolos. Lo que el backtest de un " +
          "símbolo da por perdedor no lo abre: en EURUSD, casi nada.",
      ],
      how: [
        "Revisa la lista cada 2 segundos. Cada señal nueva que lo cumpla se abre a mercado como si pulsaras Aceptar, " +
          "con el lotaje de su símbolo. Cada señal se intenta una sola vez; las que no abre quedan en la lista con el motivo.",
        `${ONE_AT_A_TIME} Abre también las que otro agente no abrió: las de Pullback, RSI y Ruptura (ese agente no abre ` +
          "nada) y las de OB/FVG con su casilla sin marcar.",
        "Solo las que aparecen con la casilla marcada: al marcarla o al reiniciar el servidor no abre las que ya estaban.",
        "Decide el backtest con Monte Carlo de cada estrategia en su símbolo y temporalidad, que mide si gana dinero. " +
          "Una probabilidad mayor del 50 % no basta: con el TP1 cerca y el SL lejos casi todo lo pasa, hasta entrar al azar.",
      ],
      exit: [
        "Los de cada señal: todas las del bot (Pullback, RSI, Ruptura y OB/FVG) llevan la escalera de 1R / 2R / 5R, con " +
          "el SL a break even en TP1 y a TP1 en TP2 y el trailing stop desde TP1.",
        ...chosenTargets(state),
      ],
    };
  },
};

/** Qué señales de zonas abre el agente solo, según lo que exija del backtest. */
function zonesGateText({ backtest }: LiveState): string {
  const start = "Con la casilla marcada la abre él solo a mercado al momento";
  switch (backtest ? backtest.gate : "no_perdedora") {
    case "no_perdedora":
      return (
        `${start}, salvo que el backtest con Monte Carlo dé esa estrategia por perdedora («no rentable») en ese símbolo ` +
        "y temporalidad; entonces, o sin marcar, tienes 3 velas para aceptarla tú."
      );
    case "rentable":
      return (
        `${start}, si el backtest con Monte Carlo la da por rentable en ese símbolo y temporalidad; si no, tienes 3 velas ` +
        "para aceptarla tú."
      );
    default:
      return `${start}; sin marcar, tienes 3 velas para aceptarla tú.`;
  }
}

/** Lo que se pregunta antes de activar un agente que abre operaciones en una cuenta real. Null si no abre ninguna. */
export function realAccountWarning(agent: AgentName, state: LiveState): string | null {
  const what: Readonly<Record<AgentName, string | null>> = {
    patterns: null,
    telegram: "abrirá operaciones REALES con las señales de los canales",
    zones: `abrirá operaciones REALES él solo con sus señales en ${botSymbols(state)}`,
    ict: "abrirá operaciones REALES él solo con sus señales en el oro",
    ...(Object.fromEntries(YOUTUBE_AGENTS.map((name) => [name, youtubeWarning(state, name)])) as Record<
      YoutubeAgent,
      string
    >),
    auto:
      `abrirá operaciones REALES solas con cada señal nueva de ${botSymbols(state)} que el backtest con Monte Carlo no ` +
      "dé por perdedora",
  };
  return what[agent] && `«${AGENT_NAMES[agent]}» ${what[agent]}. ¿Activarlo?`;
}
