import type { KeyboardEvent, ReactNode } from "react";
import type { HistoryItem, HistoryResponse } from "@/shared/api/contract";
import { percent, signClass } from "@/shared/lib/format";
import { type Clock, closedByLabel, momentText, money, openedByLabel } from "@/shared/trading/history";
import { COLUMNS, type ColumnKey } from "../lib/columns";
import { oddsTitle, openedDetail, priceOrDash } from "../lib/historyText";
import { TradeSide } from "./TradeSide";

interface CellContext {
  digits: number | undefined;
  currency: string;
  clock: Clock;
}

interface Cell {
  content: ReactNode;
  className?: string;
  title?: string;
}

const levelCell = (row: HistoryItem, value: number, digits: number | undefined): Cell => ({
  content: priceOrDash(value, digits),
  ...(value > 0 &&
    row.sl_tp_from === "open" && { title: "SL/TP con los que se abrió (MetaTrader no da los del cierre)" }),
});

const CELLS: Readonly<Record<ColumnKey, (row: HistoryItem, context: CellContext) => Cell>> = {
  open: (row, { clock }) => ({ content: momentText(clock, row.open_time, row.open_utc) }),
  symbol: (row) => ({ content: row.symbol }),
  side: (row) => ({ content: <TradeSide row={row} /> }),
  volume: (row) => ({ content: row.volume.toFixed(2) }),
  entry: (row, { digits }) => ({ content: priceOrDash(row.entry, digits) }),
  sl: (row, { digits }) => levelCell(row, row.sl, digits),
  tp: (row, { digits }) => levelCell(row, row.tp, digits),
  close: (row, { clock }) => ({
    content: momentText(clock, row.close_time, row.close_utc),
    ...(row.open && { className: "muted" }),
  }),
  exit: (row, { digits }) => ({ content: priceOrDash(row.exit, digits) }),
  profit: (row, { currency }) => ({ content: money(row.profit, currency), className: signClass(row.profit) }),
  prob: (row) => ({
    content: (
      <>
        {percent(row.prob_open)}
        {row.open && row.prob_live !== null && <small>ahora {percent(row.prob_live)}</small>}
      </>
    ),
    title: oddsTitle(row),
  }),
  opened: (row) => {
    const detail = openedDetail(row);
    return {
      content: (
        <>
          {openedByLabel(row.opened_by)}
          {detail && <small>{detail}</small>}
        </>
      ),
    };
  },
  closed: (row) => ({
    content: row.open ? <span className="badge-open">Abierta</span> : closedByLabel(row.closed_by),
  }),
};

interface Props {
  rows: readonly HistoryItem[];
  info: Pick<HistoryResponse, "currency" | "digits">;
  clock: Clock;
  hidden: ReadonlySet<ColumnKey>;
  selected: number | null;
  onSelect: (row: HistoryItem, isClick: boolean) => void;
  onDeselect: () => void;
}

/** Clic, Intro o espacio en una fila la enseña en la gráfica; ↑ y ↓ pasan a la de al lado y Esc cierra la gráfica. */
export function HistoryTable({ rows, info, clock, hidden, selected, onSelect, onDeselect }: Props) {
  const hasSymbols = new Set(rows.map((row) => row.symbol)).size > 1;
  const columns = COLUMNS.filter(({ key }) => !hidden.has(key) && (key !== "symbol" || hasSymbols));

  const onKeyDown = (event: KeyboardEvent<HTMLTableRowElement>, index: number) => {
    const row = rows[index];
    if (event.key === "Escape" && selected !== null) return onDeselect();
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      if (row) onSelect(row, false);
      return;
    }
    const isDown = event.key === "ArrowDown";
    if (!isDown && event.key !== "ArrowUp") return;
    const next = rows[isDown ? index + 1 : index - 1];
    const element = isDown ? event.currentTarget.nextElementSibling : event.currentTarget.previousElementSibling;
    if (!next || !(element instanceof HTMLElement)) return;
    event.preventDefault();
    element.focus();
    onSelect(next, false);
  };

  return (
    <table className="history-table">
      <thead>
        <tr>
          {columns.map((column) => (
            <th
              key={column.key}
              className={"isNumber" in column ? "num" : undefined}
              title={"title" in column ? column.title : undefined}
            >
              {column.label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, index) => {
          const isSelected = row.position === selected;
          const context = { digits: info.digits[row.symbol], currency: info.currency, clock };
          return (
            <tr
              key={row.position}
              data-position={row.position}
              tabIndex={0}
              className={isSelected ? "selected" : undefined}
              aria-current={isSelected || undefined}
              onClick={() => onSelect(row, true)}
              onKeyDown={(event) => onKeyDown(event, index)}
            >
              {columns.map((column) => {
                const { content, className = "", title } = CELLS[column.key](row, context);
                return (
                  <td key={column.key} className={`${"isNumber" in column ? "num " : ""}${className}`} title={title}>
                    {content}
                  </td>
                );
              })}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
