import { useEffect } from "react";
import { useLive } from "@/shared/live/LiveProvider";
import { isShowingOldData } from "@/shared/live/state";
import { localTime } from "@/shared/lib/format";

/** La versión de los mensajes de `/ws` que entiende esta página. */
const PAGE_VERSION = 60;
const RELOADED_KEY = "dashboard.nueva.reloadedFor";

/** La página es la vieja: quedó guardada en el navegador. Se recarga sola, una vez por versión. */
function reloadOnce(version: number): void {
  try {
    if (sessionStorage.getItem(RELOADED_KEY) === String(version)) return;
    sessionStorage.setItem(RELOADED_KEY, String(version));
  } catch {
    return; // sin almacenamiento podría recargarse sin parar: queda el aviso
  }
  location.reload();
}

export function VersionBanner() {
  const version = useLive((state) => state.instrument?.version ?? PAGE_VERSION);
  useEffect(() => {
    if (version > PAGE_VERSION) reloadOnce(version);
  }, [version]);

  if (version === PAGE_VERSION) return null;
  return (
    <div className="banner" role="alert">
      {version > PAGE_VERSION ? (
        <>
          Esta página es de una versión anterior a la del servidor (el navegador la tenía guardada). Recárgala con{" "}
          <kbd>Ctrl+F5</kbd>.
        </>
      ) : (
        <>
          El servidor que está corriendo es de una versión anterior a esta página, así que algunas partes no se
          actualizan. Reinícialo: <kbd>Ctrl+C</kbd> en su terminal, vuelve a ejecutar <code>python -m app.main</code> y
          recarga con <kbd>Ctrl+F5</kbd>.
        </>
      )}
    </div>
  );
}

/** Se cortó la conexión: lo que se ve es de antes y no se pueden enviar órdenes hasta que vuelva. */
export function OldDataNotice() {
  const lastMessageAt = useLive((state) => (isShowingOldData(state) ? state.lastMessageAt : null));
  if (lastMessageAt === null) return null;
  return (
    <div className="banner" role="alert">
      Sin conexión: los precios, la cuenta y las operaciones son de las {localTime(lastMessageAt)}, no los de ahora.
    </div>
  );
}
