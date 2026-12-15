import type { HistoryItem } from "@/shared/api/contract";
import { SIDE_ARROW } from "@/shared/trading/names";
import { sideText } from "../lib/tradeText";

/** «▲ Compra» */
export function TradeSide({ row }: { row: HistoryItem }) {
  const side = row.side === "buy" ? "long" : "short";
  return (
    <>
      <span className={`trade-arrow ${side}`}>{SIDE_ARROW[side]} </span>
      {sideText(row)}
    </>
  );
}
