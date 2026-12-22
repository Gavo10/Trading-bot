import type { HistoryItem, HistoryResponse } from "@/shared/api/contract";
import { type Clock, closedWithin, sortedOptions } from "@/shared/trading/history";
import { timeframeSeconds } from "@/shared/trading/timeframes";
import { ANALYZED_AGENTS, type AgentFilters, type AnalyzedAgent } from "./choice";
import { NO_PROBABILITY, PROBABILITY_RANGES, isProbabilityFilter, matchesProbability } from "./probability";
import { type Stats, statsOf } from "./stats";

const UNKNOWN_STRATEGY = "__none";

const strategyKey = (row: HistoryItem): string => row.strategy ?? UNKNOWN_STRATEGY;
const strategyName = (row: HistoryItem): string => row.strategy_name ?? "Sin identificar";
/** Las de zonas llevan dos temporalidades: «H1>M15», la de la zona y la de la entrada. */
const timeframeText = (timeframe: string): string => timeframe.replace(">", " → ");
export const sourceText = (row: HistoryItem): string =>
  row.timeframe ? `${strategyName(row)} · ${timeframeText(row.timeframe)}` : strategyName(row);

export interface AgentOptions {
  strategy: ReadonlyMap<string, string>;
  tf: ReadonlyMap<string, string>;
  symbol: ReadonlyMap<string, string>;
}

export interface Group {
  label: string;
  /** El filtro que deja solo este grupo. */
  pick: Partial<AgentFilters>;
  stats: Stats;
}

export interface AgentBoard {
  agent: AnalyzedAgent;
  options: AgentOptions;
  /** Los filtros, sin lo que ya no está en las operaciones. */
  filters: AgentFilters;
  /** Todas las del agente, sin filtrar, y cuántas están cerradas. */
  total: number;
  totalClosed: number;
  /** Algún filtro, además del periodo, deja fuera operaciones. */
  isNarrowed: boolean;
  /** Las que pasan los filtros; las cerradas, por orden de cierre. */
  closed: readonly HistoryItem[];
  open: readonly HistoryItem[];
  stats: Stats;
  bySource: readonly Group[];
  byProbability: readonly Group[];
}

function optionsOf(
  rows: readonly HistoryItem[],
  strategy: string,
  hasTimeframes: boolean,
  symbols: HistoryResponse["symbols"],
): AgentOptions {
  const strategies = sortedOptions(rows.map((row) => [strategyKey(row), strategyName(row)]));
  const chosen = strategies.has(strategy) ? strategy : "";
  const timeframes = hasTimeframes
    ? rows.flatMap((row) => (row.timeframe && (!chosen || strategyKey(row) === chosen) ? row.timeframe : []))
    : [];
  return {
    strategy: strategies,
    tf: new Map([...new Set(timeframes)].toSorted(byLength).map((timeframe) => [timeframe, timeframeText(timeframe)])),
    symbol: sortedOptions(rows.map((row) => [row.symbol, symbols[row.symbol] ?? row.symbol])),
  };
}

function byLength(a: string, b: string): number {
  const [firstA = "", secondA] = a.split(">");
  const [firstB = "", secondB] = b.split(">");
  const seconds = (timeframe: string | undefined) => (timeframe ? timeframeSeconds(timeframe) : 0);
  return seconds(firstA) - seconds(firstB) || seconds(secondA) - seconds(secondB);
}

function validFilters(filters: AgentFilters, options: AgentOptions): AgentFilters {
  const keep = (value: string, known: ReadonlyMap<string, string>) => (known.has(value) ? value : "");
  return {
    period: filters.period,
    strategy: keep(filters.strategy, options.strategy),
    tf: keep(filters.tf, options.tf),
    symbol: keep(filters.symbol, options.symbol),
    prob: isProbabilityFilter(filters.prob) ? filters.prob : "",
  };
}

/** Cuentan las cerradas; las abiertas solo se mencionan, porque su resultado aún cambia. */
export function agentBoard(data: HistoryResponse, agent: AnalyzedAgent, chosen: AgentFilters): AgentBoard {
  const { owns, hasTimeframes } = ANALYZED_AGENTS[agent];
  const own = data.rows.filter(owns);
  const options = optionsOf(own, chosen.strategy, hasTimeframes, data.symbols);
  const filters = validFilters(chosen, options);
  const matching = own.filter(
    (row) =>
      (!filters.strategy || strategyKey(row) === filters.strategy) &&
      (!filters.tf || row.timeframe === filters.tf) &&
      (!filters.symbol || row.symbol === filters.symbol) &&
      matchesProbability(row, filters.prob),
  );
  const closed = matching
    .filter((row) => !row.open && closedWithin(row, filters.period, data.now))
    .toSorted((a, b) => (a.close_time ?? 0) - (b.close_time ?? 0));
  return {
    agent,
    options,
    filters,
    total: own.length,
    totalClosed: own.filter((row) => !row.open).length,
    isNarrowed: matching.length !== own.length,
    closed,
    open: matching.filter((row) => row.open),
    stats: statsOf(closed),
    bySource: groupBySource(closed, hasTimeframes),
    byProbability: groupByProbability(closed),
  };
}

/** Por estrategia y temporalidad, o por canal: de la que más ganó a la que más perdió. */
function groupBySource(rows: readonly HistoryItem[], hasTimeframes: boolean): Group[] {
  const timeframeOf = (row: HistoryItem) => (hasTimeframes ? (row.timeframe ?? "") : "");
  const groups = Map.groupBy(rows, (row) => `${strategyKey(row)}|${timeframeOf(row)}`);
  return [...groups.values()]
    .flatMap((group) => {
      const [first] = group;
      if (!first) return [];
      return {
        label: hasTimeframes ? sourceText(first) : strategyName(first),
        pick: { strategy: strategyKey(first), tf: timeframeOf(first) },
        stats: statsOf(group),
      };
    })
    .toSorted((a, b) => b.stats.total - a.stats.total);
}

const groupByProbability = (rows: readonly HistoryItem[]): Group[] =>
  [...PROBABILITY_RANGES, NO_PROBABILITY]
    .map(({ key, label }) => ({
      label,
      pick: { prob: key },
      stats: statsOf(rows.filter((row) => matchesProbability(row, key))),
    }))
    .filter((group) => group.stats.count > 0);

export const isPicked = (filters: AgentFilters, pick: Group["pick"]): boolean =>
  Object.entries(pick).every(([key, value]) => filters[key as keyof AgentFilters] === value);

/** Elegir otra vez el mismo grupo quita su filtro. */
export const togglePick = (filters: AgentFilters, pick: Group["pick"]): Group["pick"] =>
  isPicked(filters, pick) ? Object.fromEntries(Object.keys(pick).map((key) => [key, ""])) : pick;

/** Un punto del resultado acumulado. `row`: la operación que lo cambió; null en el primero, antes de todas. */
export interface Point {
  time: number;
  value: number;
  row: HistoryItem | null;
}

const LOCAL_OFFSET = -6 * 3600; // Ciudad de México va a UTC-6 todo el año

/** Desde cero, al abrirse la primera. Las horas, como si fueran UTC. */
export function cumulativePoints(closed: readonly HistoryItem[], clock: Clock): Point[] {
  const [first] = closed;
  if (!first) return [];
  const display = (server: number | null, utc: number | null) =>
    clock === "local" && utc ? utc + LOCAL_OFFSET : (server ?? 0);
  let value = 0;
  return [
    { time: display(first.open_time, first.open_utc), value, row: null },
    ...closed.map((row) => {
      value += row.profit;
      return { time: display(row.close_time, row.close_utc), value, row };
    }),
  ];
}
