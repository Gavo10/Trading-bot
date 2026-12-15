import { type ReactNode, createContext, use, useEffect } from "react";
import { useStore } from "../lib/store";
import type { LiveConnection } from "./connection";
import type { LiveState } from "./state";

const LiveContext = createContext<LiveConnection | null>(null);

export function LiveProvider({ connection, children }: { connection: LiveConnection; children: ReactNode }) {
  useEffect(() => {
    connection.connect();
    return connection.disconnect;
  }, [connection]);
  return <LiveContext value={connection}>{children}</LiveContext>;
}

export function useConnection(): LiveConnection {
  const connection = use(LiveContext);
  if (!connection) throw new Error("Falta LiveProvider");
  return connection;
}

/** `select` debe devolver un valor simple o una parte del estado (ver `useStore`). */
export function useLive<T>(select: (state: LiveState) => T): T {
  return useStore(useConnection().store, select);
}
