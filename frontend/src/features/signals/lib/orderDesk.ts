import { ApiError } from "@/shared/api/client";
import { createStore } from "@/shared/lib/store";

/** `levels`: el SL o el TP arrastrado en la gráfica. */
export type OrderAction = "accept" | "close" | "close-at" | "levels";
export type TradeAction = OrderAction | "reject" | "decline" | "dismiss";

/** Lo que pasó con una petición que falló. `stateKey`: cómo estaba la operación; si cambia, deja de valer. */
export interface Notice {
  id: string;
  action: TradeAction;
  stateKey: string;
  message: string;
  /** Se envió una orden y no se sabe si entró: no se ofrece repetirla hasta que el usuario diga que lo comprobó. */
  isUncertain: boolean;
}

interface DeskState {
  busy: ReadonlySet<string>;
  notices: readonly Notice[];
}

const ORDER_ACTIONS: ReadonlySet<TradeAction> = new Set<OrderAction>(["accept", "close", "close-at", "levels"]);

/**
 * Por aquí pasan todas las peticiones sobre operaciones. Una operación solo tiene una en marcha, ninguna se repite sola
 * y, si no se sabe cómo acabó una orden, no se puede volver a enviar. Vive fuera de las tarjetas para que siga valiendo
 * aunque se cambie de símbolo.
 */
export class OrderDesk {
  readonly store = createStore<DeskState>({ busy: new Set(), notices: [] });

  /** Null si no se envió porque ya había una en marcha o en duda, o si falló: entonces queda un aviso. */
  async send<T>(
    { id, action, stateKey }: Pick<Notice, "id" | "action" | "stateKey">,
    request: () => Promise<T>,
  ): Promise<T | null> {
    const { busy, notices: current } = this.store.get();
    if (busy.has(id) || this.isBlocked(id, stateKey)) return null;
    this.store.set({
      busy: new Set([...busy, id]),
      notices: current.filter((notice) => notice.id !== id || notice.isUncertain),
    });
    try {
      return await request();
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      const isUncertain = ORDER_ACTIONS.has(action) && error.isOutcomeUnknown;
      const advice = " No se sabe si la orden se envió: compruébalo antes de repetirla.";
      const message = isUncertain && error.status === null ? error.message + advice : error.message;
      this.#update((notices) => [...notices, { id, action, stateKey, message, isUncertain }]);
      return null;
    } finally {
      const state = this.store.get();
      this.store.set({ ...state, busy: new Set([...state.busy].filter((other) => other !== id)) });
    }
  }

  /** Con una orden en duda tampoco se puede rechazar la señal: la operación podría estar abierta. */
  isBlocked(id: string, stateKey: string): boolean {
    return this.store
      .get()
      .notices.some((notice) => notice.isUncertain && notice.id === id && notice.stateKey === stateKey);
  }

  /** El usuario ya miró si la orden entró. */
  acknowledge(notice: Notice): void {
    this.#update((notices) => notices.filter((other) => other !== notice));
  }

  #update(change: (notices: readonly Notice[]) => readonly Notice[]): void {
    const state = this.store.get();
    this.store.set({ ...state, notices: change(state.notices) });
  }
}
