import { type ReactNode, useRef, useState } from "react";
import type { SignalItem } from "@/shared/api/contract";
import { andList } from "@/shared/lib/format";
import { useLive } from "@/shared/live/LiveProvider";
import { AGENT_NAMES } from "@/shared/trading/names";
import { PATTERN_TIMEFRAMES, ZONE_ENTRY_TIMEFRAMES, timeframeSeconds } from "@/shared/trading/timeframes";
import { positionId, telegramId, visibleTelegram } from "@/shared/trading/trades";
import { useCloseGroup } from "../hooks/useCloseGroup";
import { DeskContext } from "../hooks/useOrderDesk";
import { type RevealTarget, useReveal } from "../hooks/useReveal";
import { OrderDesk } from "../lib/orderDesk";
import { CloseAtAll } from "./CloseAtAll";
import { CloseMenu } from "./CloseMenu";
import { OrderNotices } from "./OrderNotices";
import { PositionCard } from "./PositionCard";
import { SignalCard } from "./SignalCard";
import { TelegramCard } from "./TelegramCard";
import "./signals.css";

interface ListProps {
  selected: string | null;
  onSelect: (id: string) => void;
  reveal: RevealTarget | null;
}

/**
 * Por donde pasan las peticiones sobre operaciones, de las tarjetas y de la gráfica. Vive por encima de las dos para
 * que una orden en duda bloquee lo mismo desde cualquiera.
 */
export function OrderDeskProvider({ children }: { children: ReactNode }) {
  const [desk] = useState(() => new OrderDesk());
  return <DeskContext value={desk}>{children}</DeskContext>;
}

/** `autoToggle`: la casilla «Ejecutar solas», que es de los agentes pero va en esta cabecera. */
export function SignalsPanel({ autoToggle, ...list }: ListProps & { autoToggle: ReactNode }) {
  const symbol = useLive((state) => state.symbolKey);
  return (
    <aside className="card signals" aria-labelledby="signals-title">
      {symbol && <SymbolControls symbol={symbol} autoToggle={autoToggle} />}
      <SignalsList {...list} />
    </aside>
  );
}

function SymbolControls({ symbol, autoToggle }: { symbol: string; autoToggle: ReactNode }) {
  const group = useCloseGroup(symbol);
  return (
    <>
      <div className="signals-head">
        <h2 id="signals-title">Posibles trades</h2>
        {autoToggle}
        <CloseMenu key={symbol} symbol={symbol} group={group} />
      </div>
      {group.result && (
        <p className={group.result.isError ? "close-trades-note error" : "close-trades-note"} role="status">
          {group.result.text}
        </p>
      )}
      <OrderNotices actions={group.actions} />
      <CloseAtAll key={symbol} symbol={symbol} />
    </>
  );
}

const closeTime = (signal: SignalItem) => signal.bar_time + timeframeSeconds(signal.timeframe);

function SignalsList({ selected, onSelect, reveal }: ListProps) {
  const list = useRef<HTMLDivElement>(null);
  const signals = useLive((state) => state.signals);
  const positions = useLive((state) => state.positions);
  const telegram = useLive(visibleTelegram);
  const revealed = useReveal(list, reveal, signals.length + telegram.length);

  const newestFirst = signals.toSorted((a, b) => closeTime(b) - closeTime(a));
  const pending = newestFirst.filter((signal) => signal.status === "pending");
  const selection = (id: string) => ({ isSelected: selected === id, isRevealed: revealed === id, onSelect });
  const cards = (items: readonly SignalItem[]) =>
    items.map((signal) => <SignalCard key={signal.id} signal={signal} {...selection(signal.id)} />);

  return (
    <div className="signals-list" ref={list}>
      <Section title="Telegram">
        {telegram.map((item) => (
          <TelegramCard key={item.id} item={item} {...selection(telegramId(item))} />
        ))}
      </Section>
      <Section title="Abiertas fuera del bot">
        {positions.map((position) => (
          <PositionCard key={position.ticket} position={position} {...selection(positionId(position))} />
        ))}
      </Section>
      <Section title="Aceptadas">{cards(signals.filter((signal) => signal.status === "accepted"))}</Section>
      <Section title="Pendientes">{pending.length ? cards(pending) : [<NoSignals key="none" />]}</Section>
      <Section title="Ya no se puede entrar">
        {cards(newestFirst.filter((signal) => signal.status === "missed"))}
      </Section>
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode[] }) {
  if (!children.length) return null;
  return (
    <>
      <h3 className="signals-section">{title}</h3>
      {children}
    </>
  );
}

function NoSignals() {
  const patterns = useLive((state) => state.patternsAgent?.timeframes ?? PATTERN_TIMEFRAMES);
  const zones = useLive((state) => state.zonesAgent?.entry_timeframes ?? ZONE_ENTRY_TIMEFRAMES);
  const isOff = useLive((state) => state.patternsAgent?.enabled === false);
  return (
    <p className="signals-empty">
      Sin señales ahora. Se buscan al cerrar cada vela de {andList(patterns)} (OB/FVG, al confirmar en {andList(zones)}).
      {isOff && ` «${AGENT_NAMES.patterns}» está apagado: solo salen las de los demás agentes.`}
    </p>
  );
}
