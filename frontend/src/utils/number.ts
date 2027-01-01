/** 1000 -> "1\u00a0000": one format for points everywhere in the app. */
export function formatNumber(value: number): string {
  return new Intl.NumberFormat("ru-RU").format(value);
}
