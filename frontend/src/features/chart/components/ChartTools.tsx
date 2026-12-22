import { type Ref, useEffect, useState } from "react";
import { useConnection, useLive } from "@/shared/live/LiveProvider";
import { andList } from "@/shared/lib/format";
import { PATTERN_TIMEFRAMES } from "@/shared/trading/timeframes";
import { LEVEL_KINDS, type LayerToggles, ZONE_KINDS } from "../hooks/useLayerToggles";

const RELOAD_TIMEOUT_MS = 10_000;
const ZONE_BUTTONS = { ob: { label: "OB", name: "Order Blocks" }, fvg: { label: "FVG", name: "FVG" } } as const;
const LEVEL_BUTTONS = {
  sr: { label: "S/R", name: "los soportes y resistencias" },
  fib: { label: "Fibo", name: "el Fibonacci del último impulso" },
} as const;

const showHide = (isShown: boolean) => (isShown ? "Ocultar" : "Mostrar");

interface Props {
  ref: Ref<HTMLDivElement>;
  toggles: LayerToggles;
  onCenter: () => void;
}

/** Abajo a la derecha de la gráfica: qué capas se ven, centrar y volver a cargar. */
export function ChartTools({ ref, toggles, onCenter }: Props) {
  return (
    <div className="chart-tools" ref={ref}>
      <WatchToggle isShown={toggles.isWatchShown} onToggle={toggles.toggleWatch} />
      <LevelToggles toggles={toggles} />
      <ZoneToggles toggles={toggles} />
      <button
        type="button"
        className="icon-button"
        title="Centrar en las últimas velas"
        aria-label="Centrar la gráfica"
        onClick={onCenter}
      >
        <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
          <circle cx="8" cy="8" r="4.5" />
          <path d="M8 1v3M8 12v3M1 8h3M12 8h3" />
        </svg>
      </button>
      <ReloadButton />
    </div>
  );
}

function WatchToggle({ isShown, onToggle }: { isShown: boolean; onToggle: () => void }) {
  const timeframes = useLive((state) => state.patternsAgent?.timeframes ?? PATTERN_TIMEFRAMES);
  return (
    <div className="zone-toggles watch-toggles">
      <button
        type="button"
        aria-pressed={isShown}
        aria-label="Niveles"
        title={
          `${showHide(isShown)} los niveles que esperan los agentes para entrar ` +
          `(Pullback, RSI y Ruptura en ${andList(timeframes)})`
        }
        onClick={onToggle}
      >
        <span className="watch-label">Niveles</span>
      </button>
    </div>
  );
}

function LevelToggles({ toggles }: { toggles: LayerToggles }) {
  const timeframe = useLive((state) => state.timeframe);
  const levels = useLive((state) => state.levels?.timeframes[state.timeframe]);
  const details = {
    sr:
      `: donde el precio giró al menos 2 veces en las últimas 500 velas de ${timeframe} (×3: tres giros). Azules los ` +
      "soportes, por debajo del precio; rojas las resistencias. No son de ningún agente." +
      (levels?.sr.length === 0 ? " Ahora no hay ninguno." : ""),
    fib:
      ` de ${timeframe}: su retroceso (23.6 a 78.6 %) y su extensión (127.2 y 161.8 %). El impulso va de A a B; el ` +
      "zigzag marca un giro cuando el precio se da la vuelta al menos 3 ATR. No es de ningún agente." +
      (levels?.fib === null ? " Aún no hay ningún impulso." : ""),
  };
  return (
    <fieldset className="zone-toggles level-toggles" aria-label="Soportes, resistencias y Fibonacci en la gráfica">
      {LEVEL_KINDS.map((kind) => {
        const isShown = toggles.levelKinds.has(kind);
        return (
          <button
            key={kind}
            type="button"
            data-level={kind}
            aria-pressed={isShown}
            title={`${showHide(isShown)} ${LEVEL_BUTTONS[kind].name}${details[kind]}`}
            onClick={() => toggles.toggleLevelKind(kind)}
          >
            {LEVEL_BUTTONS[kind].label}
          </button>
        );
      })}
    </fieldset>
  );
}

function ZoneToggles({ toggles }: { toggles: LayerToggles }) {
  const timeframe = useLive((state) => state.timeframe);
  const days = useLive((state) => state.zones?.days);
  const scope = days === undefined ? "" : ` (${timeframe}: últimos ${days} días)`;
  return (
    <fieldset className="zone-toggles" aria-label="Order Blocks y FVG en la gráfica">
      {ZONE_KINDS.map((kind) => {
        const isShown = toggles.zoneKinds.has(kind);
        return (
          <button
            key={kind}
            type="button"
            data-kind={kind}
            aria-pressed={isShown}
            title={`${showHide(isShown)} los ${ZONE_BUTTONS[kind].name} de la gráfica${scope}`}
            onClick={() => toggles.toggleZoneKind(kind)}
          >
            {ZONE_BUTTONS[kind].label}
          </button>
        );
      })}
    </fieldset>
  );
}

/** Pide la gráfica de nuevo. Gira hasta que llega; si no llega, se puede volver a pulsar. */
function ReloadButton() {
  const connection = useConnection();
  const [isReloading, setReloading] = useState(false);

  useEffect(() => {
    if (!isReloading) return undefined;
    const finish = () => setReloading(false);
    const timer = setTimeout(finish, RELOAD_TIMEOUT_MS);
    const unsubscribe = connection.onMessage((message) => {
      if (message.type === "history") finish();
    });
    return () => {
      clearTimeout(timer);
      unsubscribe();
    };
  }, [connection, isReloading]);

  return (
    <button
      type="button"
      className={isReloading ? "icon-button spinning" : "icon-button"}
      title="Volver a cargar la gráfica"
      aria-label="Volver a cargar la gráfica"
      disabled={isReloading}
      onClick={() => {
        setReloading(true);
        connection.connect();
      }}
    >
      ↻
    </button>
  );
}
