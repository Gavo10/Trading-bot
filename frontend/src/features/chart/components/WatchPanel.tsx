import { useLive } from "@/shared/live/LiveProvider";
import { AGENT_NAMES, SIDE_ARROW } from "@/shared/trading/names";
import { watchRows, watchedIn } from "../lib/watch";

/** Qué esperan los agentes para entrar en la temporalidad de la gráfica. El texto completo, al pasar el ratón. */
export function WatchPanel() {
  const watch = useLive((state) => state.watch);
  const timeframe = useLive((state) => state.timeframe);
  const isOff = useLive((state) => state.patternsAgent?.enabled === false);
  const items = watchedIn(watch?.items ?? [], timeframe);
  if (!items.length) return null;
  return (
    <section className="watch-panel" aria-label="Qué esperan los agentes para entrar">
      <div className="watch-head">Qué esperan para entrar · {timeframe}</div>
      {isOff ? (
        <div className="watch-row muted">«{AGENT_NAMES.patterns}» está apagado: no da señales.</div>
      ) : (
        watchRows(items).map((row) => (
          <div
            key={`${row.side} ${row.name}`}
            className={row.isWaiting ? "watch-row" : "watch-row muted"}
            data-side={row.side}
            title={row.title}
          >
            <span className="watch-arrow">{SIDE_ARROW[row.side]}</span>
            <b>{row.name}</b> {row.text}
          </div>
        ))
      )}
    </section>
  );
}
