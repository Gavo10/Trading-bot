import type { HistoryMessage, UpdateMessage } from "@/shared/api/contract";
import { type LiveState, applyMessage, initialState, socketOpened } from "@/shared/live/state";
import { account, autoAgent, backtest, history, patternsAgent, telegramView, update, zonesAgent } from "./builders";

const agents = {
  patterns_agent: patternsAgent,
  zones_agent: zonesAgent,
  auto_agent: autoAgent,
  telegram: telegramView(),
  backtest,
  close_at_all: {},
  account: account(),
};

/** El estado con `history` y un primer `update`, como recién abierta la página. */
export function loadedState(
  changes: Omit<Partial<UpdateMessage>, "type"> = {},
  { now = 1000, ...instrument }: Partial<HistoryMessage> & { now?: number } = {},
): LiveState {
  const opened = socketOpened(initialState("XAUUSD", "M15"));
  return applyMessage(applyMessage(opened, history(instrument), now), update({ ...agents, ...changes }), now);
}
