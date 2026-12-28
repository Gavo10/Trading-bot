import { useCallback, useState } from "react";
import { AccountCard, DailyCard } from "@/features/account";
import { AgentsCard, AutoToggle } from "@/features/agents";
import { ChartCard } from "@/features/chart";
import { ManualOrderCard } from "@/features/orders";
import { OrderDeskProvider, type RevealTarget, SignalsPanel, useMoveLevel } from "@/features/signals";
import { useLive } from "@/shared/live/LiveProvider";
import { isShowingOldData } from "@/shared/live/state";

/** La vista principal. */
export function Panel({ isActive, reveal }: { isActive: boolean; reveal: RevealTarget | null }) {
  const isOld = useLive(isShowingOldData);
  const [selected, setSelected] = useState<string | null>(null);
  const toggleSelected = useCallback((id: string) => setSelected((current) => (current === id ? null : id)), []);

  return (
    <div className={isOld ? "old-data" : undefined} hidden={!isActive}>
      <div className="summary">
        <AccountCard />
        <AgentsCard />
        <DailyCard />
        <ManualOrderCard />
      </div>
      <OrderDeskProvider>
        <div className="layout">
          <SignalsPanel autoToggle={<AutoToggle />} selected={selected} onSelect={toggleSelected} reveal={reveal} />
          <TradesChart selected={selected} />
        </div>
      </OrderDeskProvider>
    </div>
  );
}

/** La gráfica, que mueve el SL y el TP por el mismo sitio que las tarjetas. */
function TradesChart({ selected }: { selected: string | null }) {
  const moveLevel = useMoveLevel();
  return <ChartCard selectedTrade={selected} onMoveLevel={moveLevel} />;
}
