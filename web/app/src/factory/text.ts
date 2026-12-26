/**
 * Untrusted text is shown as plain text only. React escapes markup, so a script tag is displayed, not run; this file
 * handles what escaping does not: control and bidirectional characters (a right-to-left override can reorder text
 * around it and fake a different value) are replaced by a visible marker, and very long text is cut.
 */
const MAX = 2000;

/** By Unicode's own lists: control characters, line and paragraph separators, and everything drawn as nothing
 *  (Default_Ignorable_Code_Point, which also holds every mark that turns the reading direction), plus the interlinear
 *  marks, which are in none of them. Tab and newline are fine. */
const HOSTILE = /(?![\t\n])[\p{Cc}\p{Zl}\p{Zp}\p{Default_Ignorable_Code_Point}\uFFF9-\uFFFB]/u;

/** Any value to a safe display string. Non-strings are never trusted to have a useful toString. */
export function plainText(value: unknown, max: number = MAX): string {
  let s: string;
  if (typeof value === 'string') s = value;
  else if (typeof value === 'number' || typeof value === 'boolean') s = String(value);
  else if (value === null || value === undefined) s = '';
  else {
    try {
      s = JSON.stringify(value) ?? '';
    } catch {
      s = '';
    }
  }
  let out = '';
  let n = 0;
  for (const ch of s) {
    if (n++ >= max) return `${out}…`;
    out += HOSTILE.test(ch) ? `<U+${(ch.codePointAt(0) ?? 0).toString(16).toUpperCase().padStart(4, '0')}>` : ch;
  }
  return out;
}

export const asList = <T,>(v: ReadonlyArray<T> | null | undefined): ReadonlyArray<T> => (Array.isArray(v) ? v : []);

/** `key: value` lines of an event detail, as text. Nothing nested is expanded beyond JSON text. */
export function detailLines(detail: unknown, called: (key: string) => string | undefined = () => undefined): string[] {
  if (!detail || typeof detail !== 'object' || Array.isArray(detail)) return [];
  return Object.entries(detail as Record<string, unknown>)
    .slice(0, 12)
    .map(([k, v]) => `${called(k) ?? plainText(k, 40)}: ${plainText(v, 200)}`);
}
