import { useEffect } from "react";
import { useConnection, useLive } from "@/shared/live/LiveProvider";
import { connectionStatus, connectionText } from "@/shared/live/state";
import { useNow } from "@/shared/lib/useNow";
import { TIMEFRAMES } from "@/shared/trading/timeframes";
import { SECTIONS, type SectionKey } from "./sections";

const STATUS_REFRESH_MS = 5000;

interface Props {
  section: SectionKey;
  onSection: (section: SectionKey) => void;
}

/** El símbolo y la temporalidad solo son del Panel. */
export function Topbar({ section, onSection }: Props) {
  return (
    <header className="topbar">
      <Instrument />
      <nav className="views" aria-label="Secciones">
        {SECTIONS.map(({ key, label }) => (
          <button key={key} type="button" aria-current={key === section ? "page" : undefined} onClick={() => onSection(key)}>
            {label}
          </button>
        ))}
      </nav>
      {section === "panel" && (
        <>
          <SymbolPicker />
          <TimeframePicker />
        </>
      )}
    </header>
  );
}

/** Siempre a la vista, aunque se desplace la página: el símbolo, el modo y la conexión. */
function Instrument() {
  const symbol = useLive((state) => state.instrument?.symbol ?? state.symbolKey ?? "");
  useEffect(() => {
    if (symbol) document.title = `${symbol} en vivo · MetaTrader 5`;
  }, [symbol]);
  return (
    <div className="instrument">
      <h1>{symbol}</h1>
      <ModeBadge />
      <ConnectionLight />
    </div>
  );
}

function ModeBadge() {
  const mode = useLive((state) => state.instrument?.mode);
  const isReal = useLive((state) => state.account?.demo === false);
  if (mode === undefined) {
    return (
      <span className="mode" role="status">
        Comprobando el modo…
      </span>
    );
  }
  const isSimulated = mode === "simulado";
  return (
    <span
      className="mode"
      role="status"
      data-mode={mode}
      title={
        isSimulated ? "Las órdenes se simulan: no llega ninguna a MetaTrader" : "Las órdenes se envían a MetaTrader"
      }
    >
      {isSimulated ? "Modo simulado" : `Modo operar${isReal ? " · cuenta REAL" : ""}`}
    </span>
  );
}

function ConnectionLight() {
  const now = useNow(STATUS_REFRESH_MS);
  // Entre dos vueltas del reloj pueden llegar precios: su hora es posterior a `now` y cuentan como recientes.
  const status = useLive((state) => connectionStatus(state, now));
  const text = useLive((state) => connectionText(state, now));
  return (
    <span className="status" data-state={status} role="status">
      <span className="dot" aria-hidden="true" />
      {text}
    </span>
  );
}

/** Solo si la cuenta tiene más de un símbolo. */
function SymbolPicker() {
  const connection = useConnection();
  const symbols = useLive((state) => state.instrument?.symbols);
  const current = useLive((state) => state.symbolKey);
  if (!symbols || symbols.length < 2) return null;
  return (
    <nav className="symbols" aria-label="Símbolo">
      {symbols.map(({ key, name }) => (
        <button
          key={key}
          type="button"
          aria-pressed={key === current}
          title={name === key ? key : `${key} (en Vantage: ${name})`}
          onClick={() => {
            if (key !== current) connection.selectSymbol(key);
          }}
        >
          {key}
        </button>
      ))}
    </nav>
  );
}

function TimeframePicker() {
  const connection = useConnection();
  const current = useLive((state) => state.timeframe);
  return (
    <nav className="timeframes" aria-label="Temporalidad">
      {TIMEFRAMES.map((timeframe) => (
        <button
          key={timeframe}
          type="button"
          aria-pressed={timeframe === current}
          onClick={() => {
            if (timeframe !== current) connection.selectTimeframe(timeframe);
          }}
        >
          {timeframe}
        </button>
      ))}
    </nav>
  );
}
