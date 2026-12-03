// Page copy may wrap brand words in <bdi> (Arabic text). Nothing else is markup: every other character is escaped
// by React because it is rendered as text. These helpers are pure so client components can use them too.
export interface RichPart { text: string; bdi: boolean }

export function richParts(input: string): RichPart[] {
  const parts: RichPart[] = [];
  const re = /<bdi>([\s\S]*?)<\/bdi>/g;
  let last = 0;
  for (let m = re.exec(input); m; m = re.exec(input)) {
    if (m.index > last) parts.push({ text: input.slice(last, m.index), bdi: false });
    parts.push({ text: m[1], bdi: true });
    last = m.index + m[0].length;
  }
  if (last < input.length) parts.push({ text: input.slice(last), bdi: false });
  return parts;
}

/** Plain text for metadata, JSON-LD and typing effects. */
export const stripRich = (input: string) => input.replaceAll(/<\/?bdi>/g, '');
