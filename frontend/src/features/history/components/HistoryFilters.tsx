import { FilterSelect } from "@/shared/ui/FilterSelect";
import { type Option, Segmented } from "@/shared/ui/Segmented";
import type { Clock, Period } from "@/shared/trading/history";
import type { HiddenColumns } from "../hooks/useHiddenColumns";
import type { ChangeFilter } from "../hooks/useHistoryFilters";
import type { FilterOptions, HistoryFilters as Filters } from "../lib/filters";
import { ColumnsMenu } from "./ColumnsMenu";

const PERIODS: readonly Option<Period>[] = [
  { value: "day", label: "24 h", title: "Cerradas en las últimas 24 horas (y las abiertas)" },
  { value: "week", label: "Semana", title: "Cerradas en los últimos 7 días (y las abiertas)" },
  { value: "all", label: "Todas" },
];
const CLOCKS: readonly Option<Clock>[] = [
  { value: "server", label: "Servidor", title: "Hora del servidor de Vantage, como en MetaTrader" },
  { value: "local", label: "Local (CDMX)", title: "Hora local: Ciudad de México" },
];
const NO_OPTIONS: FilterOptions = { opened: new Map(), closed: new Map(), symbol: new Map() };

interface Props {
  filters: Filters;
  options: FilterOptions | null;
  onChange: ChangeFilter;
  columns: HiddenColumns;
}

export function HistoryFilters({ filters, options, onChange, columns }: Props) {
  const { opened, closed, symbol } = options ?? NO_OPTIONS;
  return (
    <div className="filters">
      <Segmented label="Periodo" options={PERIODS} value={filters.period} onChange={(value) => onChange("period", value)} />
      <FilterSelect
        label="Abierta por"
        anyLabel="Cualquiera"
        options={opened}
        value={filters.opened}
        onChange={(value) => onChange("opened", value)}
      />
      <FilterSelect
        label="Cerrada por"
        anyLabel="Cualquiera"
        options={closed}
        value={filters.closed}
        onChange={(value) => onChange("closed", value)}
      />
      <FilterSelect
        label="Instrumento"
        anyLabel="Todos"
        options={symbol}
        value={filters.symbol}
        onChange={(value) => onChange("symbol", value)}
      />
      <div className="history-clock">
        <span aria-hidden="true">Hora</span>
        <Segmented label="Hora" options={CLOCKS} value={filters.clock} onChange={(value) => onChange("clock", value)} />
      </div>
      <ColumnsMenu columns={columns} />
    </div>
  );
}
