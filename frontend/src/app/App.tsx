import { type ComponentType, useState } from "react";
import { Alerts } from "@/features/alerts";
import { AnalysisSection } from "@/features/analysis";
import { HistorySection } from "@/features/history";
import { LearningSection } from "@/features/learning";
import type { RevealTarget } from "@/features/signals";
import { STORAGE_KEYS, writeText } from "@/shared/lib/storage";
import { useConnection } from "@/shared/live/LiveProvider";
import { Panel } from "./Panel";
import { Topbar } from "./Topbar";
import { OldDataNotice, VersionBanner } from "./notices";
import { type SectionKey, savedSection } from "./sections";
import "./base.css";
import "./layout.css";

const OTHER_SECTIONS: readonly [SectionKey, ComponentType<{ isActive: boolean }>][] = [
  ["history", HistorySection],
  ["analysis", AnalysisSection],
  ["learning", LearningSection],
];

/**
 * Al cambiar de sección, la anterior se oculta pero sigue montada: conserva lo elegido y, en el Panel, las velas y qué
 * órdenes no se pueden repetir. Las demás se montan la primera vez que se abren.
 */
export function App() {
  const connection = useConnection();
  const [section, setSection] = useState(savedSection);
  const [opened, setOpened] = useState<ReadonlySet<SectionKey>>(() => new Set([section]));
  const [reveal, setReveal] = useState<RevealTarget | null>(null);

  const open = (next: SectionKey) => {
    writeText(STORAGE_KEYS.view, next);
    setSection(next);
    setOpened((before) => new Set([...before, next]));
  };
  const openAlert = (symbol: string, cardId: string) => {
    open("panel");
    setReveal({ id: cardId, at: Date.now() });
    if (symbol !== connection.store.get().symbolKey) connection.selectSymbol(symbol);
  };

  return (
    <>
      <Alerts onOpen={openAlert} />
      <VersionBanner />
      <Topbar section={section} onSection={open} />
      <OldDataNotice />
      <main>
        <Panel isActive={section === "panel"} reveal={reveal} />
        {OTHER_SECTIONS.map(
          ([key, Section]) => opened.has(key) && <Section key={key} isActive={section === key} />,
        )}
      </main>
    </>
  );
}
