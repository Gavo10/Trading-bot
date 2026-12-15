import type { BacktestView, StrategyResult } from "../api/contract";
import { percent, plural, signedAmount } from "../lib/format";

export const VERDICT_ICONS = { rentable: "✅", "sin confirmar": "⚠️", "no rentable": "❌" } as const;

/** El resultado de Monte Carlo de una estrategia, corto. Null si aún no hay ningún backtest. */
export function verdictSummary(
  backtest: BacktestView | null,
  { symbol, setup, timeframe }: { symbol: string; setup: string; timeframe: string },
): string | null {
  if (!backtest) return null;
  const result: StrategyResult | undefined = backtest.symbols[symbol]?.find(
    (row) => row.setup === setup && row.tf === timeframe,
  );
  if (!result) return "calculando…";
  const icon = VERDICT_ICONS[result.verdict];
  if (!result.trades) return `${icon} sin trades en el historial`;
  return (
    `${icon} ${result.verdict} · ${plural(result.trades, "trade")}, ${signedAmount(result.total)}` +
    ` · gana en el ${percent(result.p_profit)} de los remuestreos · el azar iguala o supera en el ${percent(result.p_random)}`
  );
}
