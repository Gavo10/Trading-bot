import type { LessonStep } from "./lesson";

/** El último paso de las lecciones con salida escalonada. `r`: lo que sale al final, en R. */
export const manageStep = (r: string): LessonStep => ({
  title: "Break even y trailing stop",
  text: "Cada número marca un momento de la salida (si el lotaje lo permite, cierra por partes):",
  list: [
    "① TP1: cierra una parte y sube el SL a la entrada (break even): ya no puede perder.",
    "② TP2: cierra otra parte y sube el SL a TP1.",
    "③ Trailing stop: desde TP1, al cerrar cada vela el SL sigue al mejor cierre a 3 ATR y nunca retrocede.",
    `④ El precio toca el SL: sale lo que quedaba, aquí a +${r}R.`,
  ],
  after: "TP3 (5R) es solo un tope de seguridad: casi siempre la salida la da el trailing, como aquí. Con 0.03 lotes:"
    + ` un tercio a +1R, otro a +2R y el último a +${r}R.` });
