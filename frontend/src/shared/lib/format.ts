const twoDecimals = { minimumFractionDigits: 2, maximumFractionDigits: 2 } as const;
const amountFormat = new Intl.NumberFormat(undefined, twoDecimals);
const signedFormat = new Intl.NumberFormat(undefined, { ...twoDecimals, signDisplay: "exceptZero" });

export const amount = (value: number): string => amountFormat.format(value);
export const signedAmount = (value: number): string => signedFormat.format(value);

/** 0.618 -> «62%» */
export const percent = (ratio: number | null | undefined): string =>
  ratio === null || ratio === undefined ? "—" : `${Math.round(ratio * 100)}%`;

/** 0.618 -> «61.8 %» */
export const exactPercent = (ratio: number): string => `${Number((ratio * 100).toFixed(1))} %`;

export const plural = (count: number, word: string): string => `${count} ${word}${count === 1 ? "" : "s"}`;

/** ["M15", "M30", "H1"] -> «M15, M30 y H1» */
export const andList = (items: readonly string[]): string =>
  items.length <= 1 ? items.join("") : `${items.slice(0, -1).join(", ")} y ${items.at(-1)}`;

export const signClass = (value: number): "gain" | "loss" | "" => (value > 0 ? "gain" : value < 0 ? "loss" : "");

/** «3:07», o «1:02:05» desde una hora. */
export function clockText(seconds: number): string {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const rest = String(seconds % 60).padStart(2, "0");
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${minutes}:${rest}`;
}

// Las horas de las velas y de las operaciones son las del servidor del broker, escritas como si fueran UTC.
const serverFormats = {
  time: new Intl.DateTimeFormat("es", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" }),
  date: new Intl.DateTimeFormat("es", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }),
  moment: new Intl.DateTimeFormat("es", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
  }),
  momentWithYear: new Intl.DateTimeFormat("es", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
  }),
};
const localTimeFormat = new Intl.DateTimeFormat("es", { hour: "2-digit", minute: "2-digit" });

export const serverTime = (seconds: number): string => serverFormats.time.format(seconds * 1000);
export const serverDate = (seconds: number): string => serverFormats.date.format(seconds * 1000);

/** Día y hora; el año, solo si no es el actual. */
export function serverMoment(seconds: number): string {
  const isThisYear = new Date(seconds * 1000).getUTCFullYear() === new Date().getUTCFullYear();
  return (isThisYear ? serverFormats.moment : serverFormats.momentWithYear).format(seconds * 1000);
}

/** Hora de este equipo. */
export const localTime = (milliseconds: number): string => localTimeFormat.format(milliseconds);
