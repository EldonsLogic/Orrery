import { textLang } from '../chat/text';

/**
 * A data value of unknown language (a record cell, an imported file) with `lang` set from its script, so a screen reader
 * reads Arabic inside an English page, and the reverse, with the right voice (WCAG 3.1.2). Mixed text and bare figures inherit.
 */
export function LangText({ text }: { text: string }) {
  const lang = textLang(text);
  return lang ? <bdi lang={lang}>{text}</bdi> : <>{text}</>;
}
