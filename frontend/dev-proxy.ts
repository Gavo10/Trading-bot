import type { ProxyOptions } from "vite";

/**
 * El backend solo atiende a su propia página: exige su `Host` y su `Origin`. `changeOrigin` cambia el `Host`; el
 * `Origin` se cambia únicamente si es el de este servidor de desarrollo. Cualquier otro llega tal cual y el backend
 * responde 403: si se cambiara siempre, una web abierta en el navegador podría enviar órdenes a través del proxy.
 */
export function ownOrigin(origin: string | undefined, devOrigin: string, target: string): string | undefined {
  return origin === devOrigin ? target : origin;
}

export function backendProxy(target: string, devOrigin: string): Record<string, ProxyOptions> {
  const options: ProxyOptions = {
    target,
    changeOrigin: true,
    configure: (proxy) => {
      const rewrite = (
        outgoing: { setHeader: (name: string, value: string) => unknown },
        incoming: { headers: { origin?: string | undefined } },
      ) => {
        const origin = ownOrigin(incoming.headers.origin, devOrigin, target);
        if (origin !== undefined) outgoing.setHeader("origin", origin);
      };
      proxy.on("proxyReq", rewrite);
      proxy.on("proxyReqWs", rewrite);
    },
  };
  return { "/api": options, "/ws": { ...options, ws: true } };
}
