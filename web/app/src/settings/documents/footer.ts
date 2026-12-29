import { plainText } from '../../factory/text';

/** One visible line of plain text, the rule the server applies to a footer (services/operate/doctemplates/settings.py);
 *  both run the cases of contracts/document-templates-conformance.json. */
export const FOOTER_MAX = 200; // characters (code points), as the contract's maxLength and the server count them

// Control, formatting, private and unassigned characters, line breaks, and everything Unicode draws as nothing: they can
// hide or turn the text around them.
const HIDDEN = /[\p{C}\p{Zl}\p{Zp}\p{Default_Ignorable_Code_Point}]/u;
// Two of them are part of ordinary text: the sign that draws a symbol as emoji or as text, directly behind a symbol, and
// the joiner that keeps two Arabic vowel marks in order.
const NEEDED = /(?<=\p{So})[\uFE0E\uFE0F]|(?<=[\u064B-\u065F\u0670])\u034F(?=[\u064B-\u065F\u0670])/gu;

export const isFooterLine = (v: unknown): v is string =>
  typeof v === 'string' && v.trim() !== '' && [...v].length <= FOOTER_MAX && !HIDDEN.test(v.replace(NEEDED, ''));

/** The footer as the preview draws it: as typed when the rule lets it through, else with hidden characters marked. */
export const shownFooter = (v: string): string => (isFooterLine(v) ? v : plainText(v, FOOTER_MAX));
