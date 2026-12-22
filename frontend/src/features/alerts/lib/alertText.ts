import type { UpdateMessage } from "@/shared/api/contract";
import { percent } from "@/shared/lib/format";
import { agentLabel, channelShort, signalSource } from "@/shared/trading/names";
import { telegramId } from "@/shared/trading/trades";

export type Alert = NonNullable<UpdateMessage["alerts"]>[number];

export const alertKey = (alert: Alert): string => `${alert.kind}:${alert.symbol}:${alert.id}`;

/** El id de su tarjeta en la lista. */
export const alertCardId = (alert: Alert): string => (alert.kind === "telegram" ? telegramId(alert) : alert.id);

export function alertText(alert: Alert): { source: string; detail: string; figure: string | null } {
  const price = (value: number) => value.toFixed(alert.digits);
  if (alert.kind === "telegram") {
    const opened = `Abierta${alert.entry ? ` a ${price(alert.entry)}` : ""}`;
    const waiting = alert.status === "executing" ? "Enviando la orden…" : "Esperando niveles…";
    return {
      source: `Telegram ${channelShort(alert.channel)}`,
      detail: alert.status === "open" ? opened : waiting,
      figure: null,
    };
  }
  const source = signalSource(alert);
  if (alert.status === "accepted") {
    const agent = agentLabel(alert.agent);
    return {
      source,
      detail: `La abrió ${agent ? `«${agent}»` : "un agente"} · entrada ${price(alert.entry)}`,
      figure: "Abierta",
    };
  }
  return {
    source,
    detail: `Entrada ${price(alert.entry)} · SL ${price(alert.sl)} · TP1 ${price(alert.tps?.[0] ?? alert.tp)}`,
    figure: alert.probability === null ? null : percent(alert.probability),
  };
}
