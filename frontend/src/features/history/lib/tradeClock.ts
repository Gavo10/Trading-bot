import type { HistoryItem } from "@/shared/api/contract";
import { type Clock, LOCAL_TIME_ZONE } from "@/shared/trading/history";

const formatsIn = (timeZone: string) => ({
  time: new Intl.DateTimeFormat("es", { hour: "2-digit", minute: "2-digit", timeZone }),
  day: new Intl.DateTimeFormat("es", { day: "numeric", month: "short", timeZone }),
  month: new Intl.DateTimeFormat("es", { month: "short", year: "numeric", timeZone }),
  full: new Intl.DateTimeFormat("es", {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone,
  }),
});
const FORMATS: Readonly<Record<Clock, ReturnType<typeof formatsIn>>> = {
  server: formatsIn("UTC"),
  local: formatsIn(LOCAL_TIME_ZONE),
};

/** Las horas del eje de la gráfica. Las velas traen la del servidor. */
export interface TradeClock {
  clock: Clock;
  /** Segundos que el servidor va por delante de UTC. */
  offset: number;
}

/** Sin la hora real de la operación, la del servidor. */
export function tradeClock(clock: Clock, row: Pick<HistoryItem, "open_time" | "open_utc">): TradeClock {
  return clock === "local" && row.open_utc
    ? { clock, offset: row.open_time - row.open_utc }
    : { clock: "server", offset: 0 };
}

const dateOf = (time: number, { offset }: TradeClock) => new Date((time - offset) * 1000);

/** `type`: 0 año, 1 mes, 2 día y, desde 3, hora (como `TickMarkType` de la librería). */
export function tickText(time: number, type: number, clock: TradeClock): string {
  const formats = FORMATS[clock.clock];
  return (type <= 1 ? formats.month : type === 2 ? formats.day : formats.time).format(dateOf(time, clock));
}

export const crosshairText = (time: number, clock: TradeClock): string => FORMATS[clock.clock].full.format(dateOf(time, clock));
