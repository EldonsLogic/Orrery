import { textLang } from '../chat/text';

/**
 * A data value of unknown language (a record cell, an imported file) with `lang` set from its script, so a screen reader
 * reads Arabic inside an English page, and the reverse, with the right voice (WCAG 3.1.2). Mixed text and bare figures inherit.
 * Every value is isolated, so that a direction mark inside one cannot reorder what stands around it.
 */
export function LangText({ text }: { text: string }) {
  return <bdi lang={textLang(text)}>{text}</bdi>;
}
