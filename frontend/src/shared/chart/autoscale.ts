import type { AutoscaleInfoProvider } from "lightweight-charts";

/** Que la escala de precios abarque también estos niveles, aunque las velas no lleguen a ellos. */
export const autoscaleWith =
  (levels: () => readonly number[]): AutoscaleInfoProvider =>
  (original) => {
    const info = original();
    const prices = levels();
    if (!info?.priceRange || !prices.length) return info;
    const { minValue, maxValue } = info.priceRange;
    return { ...info, priceRange: { minValue: Math.min(minValue, ...prices), maxValue: Math.max(maxValue, ...prices) } };
  };
