import { useCallback, useState } from "react";
import { AccountCard, DailyCard } from "@/features/account";
import { AgentsCard, AutoToggle } from "@/features/agents";
import { Alerts } from "@/features/alerts";
import { ChartCard } from "@/features/chart";
import { type RevealTarget, SignalsPanel } from "@/features/signals";
import { useConnection, useLive } from "@/shared/live/LiveProvider";
import { isShowingOldData } from "@/shared/live/state";
import { Topbar } from "./Topbar";
import { OldDataNotice, VersionBanner } from "./notices";
import "./base.css";
import "./layout.css";

/** El Panel: la vista principal. */
export function App() {
  const connection = useConnection();
  const isOld = useLive(isShowingOldData);
  const [selected, setSelected] = useState<string | null>(null);
  const [reveal, setReveal] = useState<RevealTarget | null>(null);

  const toggleSelected = useCallback((id: string) => setSelected((current) => (current === id ? null : id)), []);
  const openAlert = (symbol: string, cardId: string) => {
    setReveal({ id: cardId, at: Date.now() });
    if (symbol !== connection.store.get().symbolKey) connection.selectSymbol(symbol);
  };

  return (
    <>
      <Alerts onOpen={openAlert} />
      <VersionBanner />
      <Topbar />
      <OldDataNotice />
      <main className={isOld ? "panel old-data" : "panel"}>
        <div className="summary">
          <AccountCard />
          <AgentsCard />
          <DailyCard />
        </div>
        <div className="layout">
          <SignalsPanel autoToggle={<AutoToggle />} selected={selected} onSelect={toggleSelected} reveal={reveal} />
          <ChartCard selectedTrade={selected} />
        </div>
      </main>
    </>
  );
}
