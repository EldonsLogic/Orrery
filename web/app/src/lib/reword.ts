/** Made-up records in other words: every string that `words` holds is replaced, at any depth; ids, figures and times stay. */
export function reword<T>(value: T, words: Readonly<Record<string, string>>): T {
  if (typeof value === 'string') return (Object.hasOwn(words, value) ? words[value] : value) as T;
  if (Array.isArray(value)) return value.map((v) => reword(v, words)) as T;
  if (value === null || typeof value !== 'object') return value;
  return Object.fromEntries(Object.entries(value).map(([key, v]) => [key, reword(v, words)])) as T;
}
