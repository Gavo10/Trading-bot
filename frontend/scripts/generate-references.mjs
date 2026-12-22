// Guarda en tests/references/*.json lo que dice y dibuja la página original con las entradas de inputs.ts.
// Solo lee: `node scripts/generate-references.mjs <carpeta del proyecto original>`.
import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { runInContext } from "node:vm";
import { JSDOM } from "jsdom";
import { optionsOf, shapeText, tableRows, textOf } from "../tests/references/describe.ts";
import {
  ANALYSIS_CHOICES,
  BAR_TIMES,
  CHART_SIZE,
  FIBONACCI_RESPONSES,
  HISTORY,
  HISTORY_FILTERS,
  NOW,
  PANEL_CALLS,
  PANEL_STATE,
  TRADE_VIEWS,
} from "../tests/references/inputs.ts";

const COMMIT = "877c5ed";
const [project] = process.argv.slice(2);
if (!project) throw new Error("Falta la carpeta del proyecto original");

const read = (file) =>
  execFileSync("git", ["-C", project, "show", `${COMMIT}:static/${file}`], { encoding: "utf8", maxBuffer: 1 << 25 });
const save = (name, content) => {
  const path = fileURLToPath(new URL(`../tests/references/${name}.json`, import.meta.url));
  writeFileSync(path, `${JSON.stringify(content, null, 1)}\n`);
};

// ---------- La página original, sin servidor ni gráficas ----------

const html = read("index.html").replace(/<script[\s\S]*?<\/script>/g, "");
const dom = new JSDOM(html, { url: "http://localhost/", runScripts: "outside-only" });
const { window } = dom;
const { document } = window;
const context = dom.getInternalVMContext();
const run = (code) => runInContext(code, context);
/** Llama a una función de la página. `undefined` no cabe en JSON: las entradas usan null. */
const call = (name, args) => JSON.parse(run(`JSON.stringify(${name}(...${JSON.stringify(args)})) ?? "null"`));
const assign = (name, values) => run(`Object.assign(${name}, ${JSON.stringify(values)})`);

let reply = null;
window.fetch = async () => (reply ? { ok: true, json: async () => structuredClone(reply) } : new Promise(() => {}));
window.WebSocket = class extends window.EventTarget {};
window.ResizeObserver = class {
  observe() {}
};
window.matchMedia = () => Object.assign(new window.EventTarget(), { matches: false });
window.CSS = { escape: String };
window.requestAnimationFrame = () => 0;
window.Element.prototype.scrollIntoView = () => {};
Object.defineProperties(window.HTMLElement.prototype, {
  clientWidth: { get: () => CHART_SIZE.width },
  clientHeight: { get: () => CHART_SIZE.height },
});
run(`
  const anything = new Proxy(function () {}, {
    get: (target, key) => (key === Symbol.toPrimitive ? () => 0 : key === "then" ? undefined : anything),
    apply: () => anything,
    construct: () => anything,
  });
  var LightweightCharts = anything;
  // La hora y los números no dependen del equipo en el que se ejecuta.
  Date = class extends Date {
    constructor(...args) { super(...(args.length ? args : [${NOW * 1000}])); }
    static now() { return ${NOW * 1000}; }
  };
  Intl.NumberFormat = class extends Intl.NumberFormat {
    constructor(locale = "en-US", options) { super(locale, options); }
  };
`);
run(read("app.js"));
run(read("learning.js"));

const $ = (id) => document.getElementById(id);
const text = (id) => textOf($(id));
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

// ---------- Panel ----------

run(`barTimes = ${JSON.stringify(BAR_TIMES)}`);
save(
  "panel",
  Object.fromEntries(
    Object.entries(PANEL_CALLS).map(([name, calls]) => [
      name,
      calls.map(({ args, state }) => {
        assign("state", { ...PANEL_STATE, ...state });
        return call(name, args);
      }),
    ]),
  ),
);

// ---------- Historial ----------

const historyRows = () => {
  const rows = tableRows($("history-body"));
  const hasSymbols = document.querySelector(".history-table").classList.contains("multi-symbol");
  return hasSymbols ? rows : rows.map(([open, , ...rest]) => [open, ...rest]); // la columna está, pero no se ve
};
const views = HISTORY_FILTERS.map((filters) => {
  assign("historyFilters", filters);
  call("renderHistory", [HISTORY]);
  return {
    summary: text("history-summary"),
    note: text("history-note"),
    opened: optionsOf($("history-opened")),
    closed: optionsOf($("history-closed")),
    symbol: optionsOf($("history-symbol")),
    rows: historyRows(),
  };
});

const trades = [];
for (const { position, clock, response } of TRADE_VIEWS) {
  assign("historyFilters", { ...HISTORY_FILTERS[0], clock });
  call("renderHistory", [HISTORY]);
  reply = response;
  document.querySelector(`#history-body tr[data-position="${position}"]`).click();
  await settle();
  trades.push({
    title: text("trade-title"),
    result: `${text("trade-result")} | ${$("trade-result").title}`,
    subtitle: text("trade-sub"),
    note: text("trade-note"),
    status: $("trade-status").hidden ? "" : text("trade-status"),
    timeframe: textOf($("trade-tf").querySelector("[aria-pressed=true]")),
    levels: [...$("trade-levels").children].map((item) => [...item.children].map(textOf)),
    label: $("trade-chart").getAttribute("aria-label"),
  });
  run("closeTrade()");
}
reply = null;
save("history", { views, trades });

// ---------- Análisis ----------

run(`analysisData = ${JSON.stringify(HISTORY)}`);
const figure = (id, detail) => [text(id), text(detail)];
const shown = (select) => (select.closest("label").hidden ? null : optionsOf(select));
const boards = ANALYSIS_CHOICES.map(({ clock, ...choice }) => {
  assign("historyFilters", { clock });
  assign("analysis", choice);
  run("renderAnalysis()");
  const board = {
    note: text("analysis-note"),
    strategy: shown($("analysis-strategy")),
    tf: shown($("analysis-tf")),
    symbol: shown($("analysis-symbol")),
    probability: optionsOf($("analysis-prob")),
  };
  if ($("analysis-body").hidden) return board;
  const table = $("analysis-trades").closest("table");
  const rows = tableRows($("analysis-trades"));
  const chart = $("analysis-chart");
  return {
    ...board,
    result: figure("analysis-result", "analysis-result-sub"),
    success: figure("analysis-winrate", "analysis-winrate-sub"),
    odds: figure("analysis-prob-avg", "analysis-prob-avg-sub"),
    average: figure("analysis-average", "analysis-average-sub"),
    line: chart.querySelector("path.line").getAttribute("d"),
    ticks: [...chart.querySelectorAll("text")].map(textOf),
    groups: tableRows($("analysis-groups")),
    groupsHint: text("analysis-groups-hint"),
    buckets: tableRows($("analysis-buckets")),
    trades: table.classList.contains("multi-symbol") ? rows : rows.map(([close, , ...rest]) => [close, ...rest]),
  };
});
const fibonacci = FIBONACCI_RESPONSES.map((response) => {
  run(`fibView.data = ${JSON.stringify(response)}`);
  run("renderFibonacci()");
  return {
    note: text("fib-note"),
    now: text("fib-now"),
    how: [...$("fib-how").children].map(textOf),
    studyNote: text("fib-study-note"),
    study: tableRows($("fib-study")),
    conclusion: text("fib-study-after"),
  };
});
save("analysis", { boards, fibonacci });

// ---------- Aprendizaje ----------

const svg = $("lesson-svg");
const picks = [...document.querySelectorAll("#lesson-menu button")];
const lessons = [...picks.slice(1), picks[0]].map((pick) => {
  pick.click(); // empieza a reproducirse en el paso 1
  const pills = [...$("lesson-steps").children];
  const shapes = [...svg.children].map((node) => ({ shape: shapeText(node), steps: {} }));
  const steps = pills.map((pill, index) => {
    pill.click();
    [...svg.children].forEach((node, position) => {
      if (node.classList.contains("on")) shapes[position].steps[index + 1] = Number.parseFloat(node.style.transitionDelay);
    });
    return {
      label: pill.getAttribute("aria-label"),
      title: text("lesson-step-title"),
      text: text("lesson-step-text"),
      list: [...$("lesson-step-list").children].map(textOf),
      after: text("lesson-step-after"),
      milliseconds: Number.parseFloat(/width (\S+)ms/.exec($("lesson-progress-bar").style.transition)[1]),
    };
  });
  const group = textOf(pick.closest(".lesson-group").querySelector(".lesson-group-name"));
  return {
    id: pick.dataset.lesson,
    group,
    name: textOf(pick),
    title: text("lesson-name"),
    intro: text("lesson-intro"),
    note: text("lesson-note"),
    steps,
    all: [...$("lesson-all").children].map(textOf),
    /** Cada elemento y, en cada paso en el que se ve, lo que espera para salir. */
    shapes: shapes.map(({ shape, steps: delays }) => `${shape} @ ${JSON.stringify(delays).replace(/"/g, "")}`),
  };
});
save("learning", [...lessons.slice(-1), ...lessons.slice(0, -1)]);
window.close();
process.exit(); // quedan temporizadores de la página
