import { fireEvent, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AnalysisSection } from "@/features/analysis";
import { HistorySection } from "@/features/history";
import { STORAGE_KEYS, writeText } from "@/shared/lib/storage";
import { renderConnected } from "./harness";
import analysis from "./references/analysis.json";
import { optionsOf, tableRows, textOf } from "./references/describe";
import history from "./references/history.json";
import { ANALYSIS_CHOICES, CHART_SIZE, FIBONACCI_RESPONSES, HISTORY, HISTORY_FILTERS, NOW, TRADE_VIEWS } from "./references/inputs";
import { YOUTUBE_AGENTS } from "@/shared/trading/names";

// Las gráficas de velas se comprueban en el navegador.
vi.mock("@/features/history/hooks/useTradeChart", () => ({ useTradeChart: () => null }));
vi.mock("@/features/analysis/hooks/useImpulseChart", () => ({ useImpulseChart: () => {} }));

const find = (selector: string) => document.querySelector<HTMLElement>(selector);
const texts = (selector: string, parent: ParentNode = document) => [...parent.querySelectorAll(selector)].map(textOf);
const select = (label: string | RegExp) => optionsOf(screen.queryByLabelText<HTMLSelectElement>(label));

/** Los agentes de ICT y de YouTube no existían en la página original. */
const NEW_AGENTS = ["ict", ...YOUTUBE_AGENTS];
const withoutNewAgents = (options: ReturnType<typeof optionsOf>) =>
  options && {
    ...options,
    options: options.options.filter((option) => !NEW_AGENTS.includes(option.split("=")[0] ?? "")),
  };

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW * 1000 });
  return () => vi.useRealTimers();
});

async function openHistory(filters: object) {
  writeText(STORAGE_KEYS.historyFilters, JSON.stringify(filters));
  const { server } = renderConnected(<HistorySection isActive />);
  await server.reply({ body: HISTORY }, "/api/history");
  return server;
}

describe("Historial como el de la página original", () => {
  it.each(HISTORY_FILTERS.map((filters, index) => [JSON.stringify(filters), filters, history.views[index]] as const))(
    "%s",
    async (_, filters, expected) => {
      await openHistory(filters);
      expect({
        summary: textOf(find(".history-summary")),
        note: textOf(find(".history-card > [role=status]")),
        opened: withoutNewAgents(select("Abierta por")),
        closed: select("Cerrada por"),
        symbol: select("Instrumento"),
        rows: tableRows(find(".history-table tbody")),
      }).toEqual(expected);
    },
  );

  it.each(TRADE_VIEWS.map((view, index) => [view.position, view, history.trades[index]] as const))(
    "la operación %i en la gráfica",
    async (position, { clock, response }, expected) => {
      const server = await openHistory({ clock });
      fireEvent.click(find(`tr[data-position="${position}"]`) as HTMLElement);
      await server.reply({ body: response }, "/api/trade-bars");
      const result = find(".trade-result");
      const status = find(".trade-status");
      expect({
        title: textOf(find("#trade-title")),
        result: `${textOf(result)} | ${result?.title}`,
        subtitle: textOf(find(".trade-head + .kpi-sub")),
        note: textOf(find(".trade-toolbar [role=status]")),
        status: status?.hidden ? "" : textOf(status),
        timeframe: textOf(find(".trade-toolbar [aria-pressed=true]")),
        levels: [...document.querySelectorAll(".trade-levels > div")].map((item) => texts("dt, dd", item)),
        label: find(".trade-chart")?.getAttribute("aria-label"),
      }).toEqual({ ...expected, label: expected?.label.replace(", )", ", —)") }); // sin saber quién la cerró, la original no ponía nada
    },
  );
});

describe("Análisis como el de la página original", () => {
  beforeEach(() => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(CHART_SIZE.width);
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(CHART_SIZE.height);
  });

  async function openAnalysis(choice: object, body: object, url: string) {
    writeText(STORAGE_KEYS.analysis, JSON.stringify(choice));
    const { server } = renderConnected(<AnalysisSection isActive />);
    await server.reply({ body }, url);
  }

  it.each(ANALYSIS_CHOICES.map((choice, index) => [JSON.stringify(choice), choice, analysis.boards[index]] as const))(
    "%s",
    async (_, { clock, ...choice }, expected) => {
      writeText(STORAGE_KEYS.historyFilters, JSON.stringify({ clock }));
      await openAnalysis(choice, HISTORY, "/api/history");
      const board = {
        note: textOf(find(".analysis-card > [role=status]")),
        strategy: select(/^(Estrategia|Canal)/),
        tf: select("Temporalidad"),
        symbol: select("Instrumento"),
        probability: select("Probabilidad al abrir"),
      };
      if (!find(".analysis-body")) {
        expect(board).toEqual(expected);
        return;
      }
      const [result, success, odds, average] = [...(find(".analysis-figures")?.children ?? [])].map((item) =>
        [...item.children].slice(1).map(textOf),
      );
      const [groups, buckets] = document.querySelectorAll(".analysis-tables tbody");
      expect({
        ...board,
        result,
        success,
        odds,
        average,
        line: find(".analysis-chart path.line")?.getAttribute("d"),
        ticks: texts(".analysis-chart text"),
        groups: tableRows(groups),
        groupsHint: textOf(find(".analysis-tables .kpi-sub")),
        buckets: tableRows(buckets),
        trades: tableRows(find(".analysis-trades tbody")),
      }).toEqual(expected);
    },
  );

  it.each(FIBONACCI_RESPONSES.map((response, index) => [index, response, analysis.fibonacci[index]] as const))(
    "Fibonacci, impulso %i",
    async (_, response, expected) => {
      await openAnalysis({ agent: "fibonacci" }, response, "/api/fibonacci");
      const [studyNote, conclusion = ""] = texts("[aria-labelledby=fib-study-title] > p");
      expect({
        note: textOf(find(".fib-toolbar [role=status]")),
        now: textOf(find("#fib-now")),
        how: texts(".fib-list > li"),
        studyNote,
        study: tableRows(find(".fib-table tbody")),
        conclusion,
      }).toEqual(expected);
    },
  );
});
