export const TIMEFRAMES = ["M1", "M15", "M30", "H1", "H4"] as const;
export type Timeframe = (typeof TIMEFRAMES)[number];

const SECONDS: Readonly<Record<string, number>> = { M1: 60, M5: 300, M15: 900, M30: 1800, H1: 3600, H4: 14_400 };

export const timeframeSeconds = (timeframe: string): number => SECONDS[timeframe] ?? 60;
export const isTimeframe = (value: string | null): value is Timeframe => TIMEFRAMES.some((known) => known === value);

/** Las de los agentes del bot, hasta que el servidor diga las suyas. */
export const PATTERN_TIMEFRAMES: readonly string[] = ["M15", "M30", "H1"];
export const ZONE_ENTRY_TIMEFRAMES: readonly string[] = ["M15", "M30"];
