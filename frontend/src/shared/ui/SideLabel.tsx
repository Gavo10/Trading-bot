import { SIDE_ARROW } from "../trading/names";

export function SideLabel({ side }: { side: "long" | "short" }) {
  return (
    <span className="side">
      <span className={`arrow ${side}`} aria-hidden="true">
        {SIDE_ARROW[side]}
      </span>
      {side === "long" ? "Largo" : "Corto"}
    </span>
  );
}
