import type { Period } from "@/shared/trading/history";
import { FilterSelect, SelectField } from "@/shared/ui/FilterSelect";
import { type Option, Segmented } from "@/shared/ui/Segmented";
import type { AgentBoard } from "../lib/board";
import { ANALYZED_AGENTS, type AgentFilters as Filters } from "../lib/choice";
import { NO_PROBABILITY, PROBABILITY_MINIMUMS, PROBABILITY_RANGES } from "../lib/probability";

const PERIODS: readonly Option<Period>[] = [
  { value: "day", label: "24 h", title: "Cerradas en las últimas 24 horas" },
  { value: "week", label: "Semana", title: "Cerradas en los últimos 7 días" },
  { value: "all", label: "Todas" },
];

interface Props {
  board: AgentBoard;
  onChange: (change: Partial<Filters>) => void;
}

/** Los filtros del agente elegido; mandan sobre todo lo de abajo. Con una sola opción, el desplegable no se ve. */
export function AgentFilters({ board: { agent, options, filters }, onChange }: Props) {
  const { sourceLabel } = ANALYZED_AGENTS[agent];
  const select = (key: "strategy" | "tf" | "symbol", label: string, anyLabel: string) =>
    (options[key].size > 1 || filters[key]) && (
      <FilterSelect
        label={label}
        anyLabel={anyLabel}
        options={options[key]}
        value={filters[key]}
        onChange={(value) => onChange({ [key]: value })}
      />
    );
  return (
    <div className="filters">
      <Segmented
        label="Periodo"
        options={PERIODS}
        value={filters.period}
        onChange={(period) => onChange({ period })}
      />
      {select("strategy", sourceLabel, sourceLabel === "Canal" ? "Todos" : "Todas")}
      {select("tf", "Temporalidad", "Todas")}
      <SelectField label="Probabilidad al abrir" value={filters.prob} onChange={(prob) => onChange({ prob })}>
        <option value="">Todas</option>
        <optgroup label="Desde">
          {PROBABILITY_MINIMUMS.map(({ key, label }) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </optgroup>
        <optgroup label="Rango">
          {PROBABILITY_RANGES.map(({ key, label }) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </optgroup>
        <option value={NO_PROBABILITY.key}>{NO_PROBABILITY.label}</option>
      </SelectField>
      {select("symbol", "Instrumento", "Todos")}
    </div>
  );
}
