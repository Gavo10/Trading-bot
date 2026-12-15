import { memo } from "react";
import type { PositionItem } from "@/shared/api/contract";
import { serverMoment } from "@/shared/lib/format";
import { useLive } from "@/shared/live/LiveProvider";
import { digitsOf, isSimulated } from "@/shared/live/state";
import { positionId } from "@/shared/trading/trades";
import { usePositionActions } from "../hooks/useSignalActions";
import { originText, ticketText } from "../lib/signalText";
import { CloseButton } from "./CloseButton";
import { type Selection, TradeCard } from "./TradeCard";
import { OddsLine, ProfitFigure } from "./figures";

/** Una operación del símbolo que no abrió el programa. */
export const PositionCard = memo(function PositionCard({
  position,
  ...selection
}: { position: PositionItem } & Selection) {
  const symbol = useLive((state) => state.symbolKey);
  const digits = useLive(digitsOf);
  const simulated = useLive(isSimulated);
  const { actions, close } = usePositionActions(position, symbol);
  const price = (value: number) => (value ? value.toFixed(digits) : "—");
  return (
    <TradeCard
      {...selection}
      id={positionId(position)}
      side={position.side}
      source={originText(position.origin)}
      figure={<ProfitFigure value={position.profit} />}
      status="accepted"
      isOnChart
      odds={<OddsLine odds={position} basis="distances" />}
      buttons={<CloseButton actions={actions} onClose={() => void close()} />}
      details={[
        ["Ticket", ticketText(position.ticket, simulated)],
        ["Lotes", position.volume.toFixed(2)],
        ["Abierta", position.time > 0 && serverMoment(position.time)],
        ["Entrada", price(position.entry)],
        ["SL", price(position.sl)],
        ["TP", price(position.tp)],
      ]}
      actions={actions}
    />
  );
});
