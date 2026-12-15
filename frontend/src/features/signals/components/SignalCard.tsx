import { memo } from "react";
import type { SignalItem } from "@/shared/api/contract";
import { percent, serverTime, signedAmount } from "@/shared/lib/format";
import { useLive } from "@/shared/live/LiveProvider";
import { digitsOf, isRealAccount, isSimulated } from "@/shared/live/state";
import { formatLot } from "@/shared/trading/lot";
import { agentLabel, signalSource } from "@/shared/trading/names";
import { isOpenSignal } from "@/shared/trading/trades";
import { verdictSummary } from "@/shared/trading/verdict";
import { useSignalActions } from "../hooks/useSignalActions";
import {
  acceptTitle,
  exitText,
  hasLadder,
  outcomeText,
  probabilityText,
  probabilityTitle,
  targetsText,
  ticketText,
} from "../lib/signalText";
import { CloseAtControl } from "./CloseAtControl";
import { CloseButton } from "./CloseButton";
import { ConfirmButton } from "./ConfirmButton";
import { type DetailRow, type Selection, TradeCard } from "./TradeCard";
import { OddsLine, ProfitFigure, StatusFigure } from "./figures";

type SignalActions = ReturnType<typeof useSignalActions>;

/** Una señal del bot: pendiente, abierta, cerrada o a la que ya no se puede entrar. */
export const SignalCard = memo(function SignalCard({ signal, ...selection }: { signal: SignalItem } & Selection) {
  const { actions, decide, closeAt } = useSignalActions(signal);
  const isOpen = isOpenSignal(signal);
  return (
    <TradeCard
      {...selection}
      id={signal.id}
      side={signal.side}
      source={signalSource(signal)}
      figure={<SignalFigure signal={signal} />}
      status={signal.status}
      isOnChart={signal.status === "accepted"}
      odds={isOpen && <OddsLine odds={signal} basis="strategy" />}
      buttons={<SignalButtons signal={signal} actions={actions} decide={decide} />}
      closeAt={
        isOpen && (
          <CloseAtControl
            tps={signal.tps ?? []}
            closeAt={signal.close_at}
            reached={signal.stage}
            actions={actions}
            onChange={(tp) => void closeAt(tp)}
          />
        )
      }
      details={useSignalDetails(signal)}
      note={signal.status === "pending" || signal.in_doubt ? signal.note : null}
      actions={actions}
    />
  );
});

function SignalFigure({ signal }: { signal: SignalItem }) {
  if (signal.status === "pending") {
    return (
      <strong className="signal-figure" title={probabilityTitle(signal)}>
        {percent(signal.probability)}
      </strong>
    );
  }
  if (isOpenSignal(signal)) return <ProfitFigure value={signal.live_pnl} />;
  const text = outcomeText(signal);
  return <StatusFigure text={text?.short ?? ""} title={text?.long} outcome={signal.outcome ?? "none"} />;
}

function SignalButtons({ signal, actions, decide }: { signal: SignalItem } & Pick<SignalActions, "actions" | "decide">) {
  if (signal.status === "pending") return <PendingButtons signal={signal} actions={actions} decide={decide} />;
  if (isOpenSignal(signal)) return <CloseButton actions={actions} onClose={() => void decide("close")} />;
  const isFinished = signal.status === "accepted";
  const action = isFinished ? "dismiss" : "decline";
  return (
    <button type="button" disabled={!actions.canSend(action)} onClick={() => void decide(action)}>
      {isFinished ? "Quitar" : "Declinar"}
    </button>
  );
}

/** Con la orden en duda, aceptar la abriría dos veces; la nota de la tarjeta lo explica. */
function PendingButtons({ signal, actions, decide }: { signal: SignalItem } & Pick<SignalActions, "actions" | "decide">) {
  const lot = useLive((state) => (state.lot ? formatLot(state.lot) : "—"));
  const simulated = useLive(isSimulated);
  const isReal = useLive(isRealAccount);
  return (
    <>
      <ConfirmButton
        label="Aceptar"
        confirmLabel="Confirmar"
        busyLabel="Enviando…"
        title={acceptTitle(signal.side, lot, { isSimulated: simulated, isReal })}
        isBusy={actions.isBusy}
        isDisabled={signal.in_doubt || !actions.canSend("accept")}
        isPrimary
        onConfirm={() => void decide("accept")}
      />
      <button type="button" disabled={signal.in_doubt || !actions.canSend("reject")} onClick={() => void decide("reject")}>
        Rechazar
      </button>
    </>
  );
}

function useSignalDetails(signal: SignalItem): DetailRow[] {
  const digits = useLive(digitsOf);
  const simulated = useLive(isSimulated);
  const backtest = useLive((state) => state.backtest);
  const closeAtAll = useLive((state) => state.closeAtAll);
  const { zone, tps, pnl } = signal;
  const price = (value: number) => value.toFixed(digits);
  const isLadder = hasLadder(signal);
  const isPending = signal.status === "pending";
  const isAccepted = signal.status === "accepted";
  return [
    ["Ticket", signal.ticket !== null && ticketText(signal.ticket, simulated)],
    ["Abierta por", agentLabel(signal.agent)],
    ["Estrategia", `${signal.setup_name} · ${zone ? "confirmación en " : ""}${signal.timeframe}`],
    ["Zona", zone && `${signal.side === "short" ? "Bajista" : "Alcista"} ${price(zone.bottom)} – ${price(zone.top)}`],
    ["Confirmación", signal.confirm && `Vela ${signal.confirm}`],
    ["Vela", serverTime(signal.bar_time)],
    ["Probabilidad", probabilityText(signal)],
    ["Entrada", price(signal.entry)],
    ["SL", price(signal.sl)],
    isLadder && tps ? ["TPs", targetsText(tps, isAccepted ? signal.stage : 0, digits)] : ["TP", price(signal.tp)],
    ["Salida", isLadder && exitText(signal, closeAtAll)],
    ["Gestión", isLadder && isAccepted && signal.note],
    ["Monte Carlo", isPending && verdictSummary(backtest, signal)],
    ["Lotes", signal.ticket !== null && signal.lot !== null && signal.lot.toFixed(2)],
    ["Estado", outcomeText(signal)?.long],
    ["Resultado", signal.outcome !== null && pnl !== null && signedAmount(pnl)],
  ];
}
