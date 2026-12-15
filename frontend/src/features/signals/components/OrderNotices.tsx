import type { TradeActions } from "../hooks/useOrderDesk";

/** Los fallos. Si no se sabe si la orden entró, su botón sigue apagado hasta que el usuario dice que lo comprobó. */
export function OrderNotices({ actions }: { actions: TradeActions }) {
  return actions.notices.map((notice) => (
    <div key={notice.action} className="signal-error" role="alert">
      {notice.message}{" "}
      {notice.isUncertain && (
        <button type="button" className="link-button" onClick={() => actions.acknowledge(notice)}>
          Ya lo comprobé
        </button>
      )}
    </div>
  ));
}
