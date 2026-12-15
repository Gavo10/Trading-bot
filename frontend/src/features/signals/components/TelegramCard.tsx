import { memo } from "react";
import type { TelegramItem } from "@/shared/api/contract";
import { localTime } from "@/shared/lib/format";
import { useLive } from "@/shared/live/LiveProvider";
import { digitsOf, isSimulated } from "@/shared/live/state";
import { channelShort } from "@/shared/trading/names";
import { telegramId } from "@/shared/trading/trades";
import { useTelegramActions } from "../hooks/useSignalActions";
import { targetsText, ticketText } from "../lib/signalText";
import { CloseAtControl } from "./CloseAtControl";
import { CloseButton } from "./CloseButton";
import { type DetailRow, type Selection, TradeCard } from "./TradeCard";
import { OddsLine, ProfitFigure, StatusFigure } from "./figures";

/** Una señal de un canal de Telegram: esperando, abierta o que no se operó. */
export const TelegramCard = memo(function TelegramCard({ item, ...selection }: { item: TelegramItem } & Selection) {
  const digits = useLive(digitsOf);
  const simulated = useLive(isSimulated);
  const { actions, close, closeAt } = useTelegramActions(item);
  const isOpen = item.status === "open";
  return (
    <TradeCard
      {...selection}
      id={telegramId(item)}
      side={item.side}
      source={channelShort(item.channel)}
      figure={<TelegramFigure item={item} />}
      status={isOpen ? "accepted" : item.status === "skipped" ? "missed" : "pending"}
      isOnChart={isOpen}
      odds={isOpen && <OddsLine odds={item} basis="telegram" />}
      buttons={isOpen && <CloseButton actions={actions} onClose={() => void close()} />}
      closeAt={
        isOpen && (
          <CloseAtControl
            tps={item.tps}
            closeAt={item.close_at}
            reached={item.stage}
            actions={actions}
            onChange={(tp) => void closeAt(tp)}
          />
        )
      }
      details={telegramDetails(item, digits, simulated)}
      note={item.note}
      actions={actions}
    />
  );
});

function TelegramFigure({ item }: { item: TelegramItem }) {
  if (item.status === "open") return <ProfitFigure value={item.live_pnl} />;
  if (item.status === "skipped") {
    return <StatusFigure text="No se operó" outcome="skipped" title={item.reason ?? undefined} />;
  }
  const text = item.status === "executing" ? "Enviando orden…" : "Esperando niveles…";
  return <StatusFigure text={text} outcome="none" />;
}

/** Se entra a mercado: antes de abrirse no hay precio de entrada, solo la zona de la señal. */
function telegramDetails(item: TelegramItem, digits: number, simulated: boolean): DetailRow[] {
  const price = (value: number) => value.toFixed(digits);
  const isOpen = item.status === "open";
  const hasLevels = item.tps.length > 0;
  const sl = item.cur_sl ?? item.sl;
  const tp = item.cur_tp ?? item.tps.at(-1);
  const moved = item.sl !== null && sl !== item.sl ? ` (señal ${price(item.sl)})` : "";
  return [
    ["Ticket", item.ticket !== null && ticketText(item.ticket, simulated)],
    ["Señal", item.setup_no !== null && `nº ${item.setup_no}`],
    ["Recibida", localTime(item.posted * 1000)],
    ["Lotes", isOpen && item.lot !== null && item.lot.toFixed(2)],
    ["Entrada", item.entry === null ? hasLevels && "A mercado" : price(item.entry)],
    ["SL", hasLevels && sl !== null && price(sl) + moved],
    ["TP", hasLevels && tp !== undefined && price(tp)],
    ["Zona", item.zone && [...new Set(item.zone)].map(price).join(" – ")],
    ["TPs", hasLevels && targetsText(item.tps, isOpen ? item.stage : 0, digits)],
    ["Motivo", item.reason],
    ["Corregido", item.fixes],
  ];
}
