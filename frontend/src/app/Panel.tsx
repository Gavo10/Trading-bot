import { useCallback, useState } from "react";
import { AccountCard, DailyCard } from "@/features/account";
import { AgentsCard, AutoToggle } from "@/features/agents";
import { ChartCard } from "@/features/chart";
import { type RevealTarget, SignalsPanel } from "@/features/signals";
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
      </div>
      <div className="layout">
        <SignalsPanel autoToggle={<AutoToggle />} selected={selected} onSelect={toggleSelected} reveal={reveal} />
        <ChartCard selectedTrade={selected} />
      </div>
    </div>
  );
}
