/** Split text into matching and non-matching parts, ignoring case. */
export function splitMatches(text: string, query: string): { text: string; match: boolean }[] {
  if (!query) return [{ text, match: false }];
  const escaped = query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return text
    .split(new RegExp(`(${escaped})`, "gi"))
    .map((part, i) => ({ text: part, match: i % 2 === 1 }))
    .filter((part) => part.text);
}

/** Index of the last segment that has started, or -1 before the first one. */
export function segmentAt(segments: { start_seconds: number }[], seconds: number): number {
  let low = 0;
  let high = segments.length;
  while (low < high) {
    const mid = (low + high) >> 1;
    if (segments[mid].start_seconds <= seconds) low = mid + 1;
    else high = mid;
  }
  return low - 1;
}
