/**
 * Segundos que faltan para que cierre la vela. Las velas abren en múltiplos exactos de su duración en la hora del broker,
 * que va `utcOffset` horas enteras por delante de la UTC.
 */
export const secondsToClose = (now: number, step: number, utcOffset: number): number =>
  step - ((Math.floor(now / 1000) + utcOffset * 3600) % step);
