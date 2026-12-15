import { useEffect, useRef } from "react";
import { useLive } from "@/shared/live/LiveProvider";
import { AGENT_NAMES, type AgentName } from "@/shared/trading/names";
import { type InfoSection, agentInfo } from "../lib/agentInfo";

/** La ventana que explica un agente. Se cierra con su botón, con Esc o pulsando fuera. */
export function AgentInfoDialog({ agent, onClose }: { agent: AgentName; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const state = useLive((live) => live);

  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    const onClick = (event: MouseEvent) => {
      if (event.target === element) element?.close();
    };
    element?.addEventListener("click", onClick);
    return () => element?.removeEventListener("click", onClick);
  }, []);

  return (
    <dialog ref={dialog} className="agent-info" aria-labelledby="agent-info-title" onClose={onClose}>
      <div className="agent-info-head">
        <h2 id="agent-info-title">{AGENT_NAMES[agent]}</h2>
        <button type="button" className="icon-button" aria-label="Cerrar" onClick={() => dialog.current?.close()}>
          ×
        </button>
      </div>
      {agentInfo(agent, state).map((section) => (
        <Section key={section.title} {...section} />
      ))}
    </dialog>
  );
}

function Section({ title, lines, isMuted }: InfoSection) {
  const className = isMuted ? "agent-info-now" : undefined;
  return (
    <>
      <h3>{title}</h3>
      {lines.length === 1 ? (
        <p className={className}>{lines[0]}</p>
      ) : (
        <ul className={className}>
          {lines.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
    </>
  );
}
