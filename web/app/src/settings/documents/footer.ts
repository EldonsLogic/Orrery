/** One visible line of plain text, the rule the server applies to a footer (services/operate/doctemplates/settings.py). */
export const FOOTER_MAX = 200;

// Control, formatting, private and unassigned characters and line breaks: they can hide or turn the text around them.
const HIDDEN = /[\p{C}\p{Zl}\p{Zp}]/u;

export const isFooterLine = (v: unknown): v is string => typeof v === 'string' && v.trim() !== '' && v.length <= FOOTER_MAX && !HIDDEN.test(v);
