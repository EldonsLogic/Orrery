// The AI assistant's name lives once, in content/names.json (BRD-015). Copy writes {assistant}; every loader of
// messages or content passes it through here. Pure, so client components can use it too.
import names from '../../content/names.json';

export const ASSISTANT_TOKEN = '{assistant}';
const fill = (_key: string, value: unknown) =>
  typeof value === 'string' ? value.replaceAll(ASSISTANT_TOKEN, names.assistant) : value;

/** Parses a copy file, filling in names. */
export const parseNamed = <T>(raw: string): T => JSON.parse(raw, fill) as T;
/** The same for copy that was imported as a module. */
export const named = <T>(copy: T): T => parseNamed<T>(JSON.stringify(copy));
