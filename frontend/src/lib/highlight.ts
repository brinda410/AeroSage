// Case, whitespace and curly-quote insensitive, because PDF extraction breaks lines mid-sentence.
export function findQuote(text: string, quote: string): [number, number] | null {
  const norm = (c: string) => (c === "’" || c === "‘" ? "'" : c === "“" || c === "”" ? '"' : c.toLowerCase());
  const target: string[] = [];
  for (const ch of quote.trim()) {
    if (/\s/.test(ch)) {
      if (target.length && target[target.length - 1] !== " ") target.push(" ");
    } else target.push(norm(ch));
  }
  if (!target.length) return null;

  const chars: string[] = [];
  const map: number[] = [];
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (/\s/.test(ch)) {
      if (chars.length && chars[chars.length - 1] !== " ") {
        chars.push(" ");
        map.push(i);
      }
    } else if (ch !== "­") {
      chars.push(norm(ch));
      map.push(i);
    }
  }
  const hay = chars.join("");
  const idx = hay.indexOf(target.join(""));
  if (idx < 0) return null;
  return [map[idx], map[idx + target.length - 1] + 1];
}
