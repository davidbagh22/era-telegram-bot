/** Event titles often come from Telegram posts with decorative emoji: show the words only. */
export function plainTitle(value: string): string {
  const text = value
    .replace(/(?:\p{Extended_Pictographic}|\p{Regional_Indicator}|[\u{1F3FB}-\u{1F3FF}\u200D\uFE0F\u20E3])+/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
  return text || value;
}
