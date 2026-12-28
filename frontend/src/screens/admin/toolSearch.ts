type Entry = { label: string; description: string; group: string; keywords: string };

function normalize(value: string) {
  return value.toLowerCase().replace(/ё/g, "е");
}

export function indexTools<T extends Entry>(tools: readonly T[]) {
  return tools.map(item => ({
    item,
    text: normalize([item.label, item.description, item.group, item.keywords].join(" ")),
  }));
}

export function searchTools<T>(index: { item: T; text: string }[], query: string): T[] {
  const tokens = normalize(query.trim()).split(/\s+/);
  return index.filter(({ text }) => tokens.every(token => text.includes(token))).map(({ item }) => item);
}
