// WEB-037: synthetic email data shaped by the BPL-066 contract (Blueprint 0.9.0 and later: contracts/blueprint.schema.json
// `$defs/email*`, contracts/blueprint-modules.md "Email"). The `monthly_offer` template, saved header, sender, send window
// and subject test mirror contracts/examples/blueprint-modules-minimal.json (a test checks it). Invented data only.
import { messages } from '../../i18n';
import type { Labels } from '../marketing/fixture';

export type Lang = 'ar' | 'en';
export type Tone = 'primary' | 'accent' | 'text' | 'surface' | 'background';
export type TextStyle = 'display' | 'h1' | 'h2' | 'body' | 'caption';
export type Asset = { assetId: string; mediaType: 'image/png' | 'image/jpeg' | 'image/svg+xml'; bytes: number; sha256: string; sanitised: true };

export type Block =
  | { id: string; type: 'text'; text: string; textStyle?: TextStyle; tone?: Tone }
  | { id: string; type: 'image'; asset: Asset; alt: string; href?: string }
  | { id: string; type: 'button'; label: string; href: string; tone?: Tone }
  | { id: string; type: 'product'; entity: string; fields: string[]; tone?: Tone }
  | { id: string; type: 'divider'; tone?: Tone }
  | { id: string; type: 'saved'; ref: string };
export type BlockType = Exclude<Block['type'], 'saved'>;

export type FixedBlock = { textStyle?: 'body' | 'caption'; tone?: 'text' };
export type Variant = {
  locale: Lang;
  direction: 'rtl' | 'ltr';
  subject: string;
  preheader?: string;
  blocks: Block[];
  plainText: string;
  unsubscribe: FixedBlock;
  footer: FixedBlock;
};
export type Template = { id: string; labels: Labels; category: 'marketing'; variants: Variant[] };

export const toneList: readonly Tone[] = ['text', 'primary', 'accent', 'surface', 'background'];
export const textStyleList: readonly TextStyle[] = ['display', 'h1', 'h2', 'body', 'caption'];
export const blockTypes: readonly BlockType[] = ['text', 'image', 'button', 'product', 'divider'];
export const MAX_BLOCKS = 40;

export const savedBlocks: ReadonlyArray<{ id: string; labels: Labels; locale: Lang; block: Block }> = [
  {
    id: 'brand_header', labels: { ar: 'ترويسة', en: 'Header' }, locale: 'ar',
    block: { id: 'header_text', type: 'text', text: 'أهلاً من شركة المثال', textStyle: 'h1', tone: 'primary' },
  },
];

export const sender = {
  fromName: { ar: 'شركة المثال', en: 'Example Services' },
  fromLocalPart: 'news',
  fromDomain: 'news.example.com',
  postalAddress: { ar: 'ص.ب. 0000، الرياض، المملكة العربية السعودية', en: 'PO Box 0000, Riyadh, Saudi Arabia' },
};

export const sendWindows = [{ country: 'SA' as const, from: '10:00', to: '20:00' }];

export const subjectTest = {
  templateId: 'monthly_offer', testAudiencePercent: 20, variants: 2, metric: 'clicks' as const, decideAfterHours: 24,
  subjects: [{ ar: 'عرض هذا الشهر', en: "This month's offer" }, { ar: 'خصم لك وحدك', en: 'A discount just for you' }] as Labels[],
};

/** Sample catalogue record for the product block: a person picks the real one on the campaign draft. */
export const sampleProduct: Labels = { ar: 'باقة الصيانة الشهرية', en: 'Monthly maintenance package' };

const sampleAsset: Asset = { assetId: 'sample-storefront', mediaType: 'image/png', bytes: 48200, sha256: 'a'.repeat(64), sanitised: true };

export const templates: readonly Template[] = [
  {
    id: 'monthly_offer',
    labels: { ar: 'عرض الشهر', en: 'Monthly offer' },
    category: 'marketing',
    variants: [
      {
        locale: 'ar', direction: 'rtl', subject: 'عرض هذا الشهر', preheader: 'خصم لعملائنا',
        blocks: [
          { id: 'header', type: 'saved', ref: 'brand_header' },
          { id: 'body', type: 'text', text: 'نقدم لكم عرض هذا الشهر.', textStyle: 'body', tone: 'text' },
          { id: 'featured', type: 'product', entity: 'item', fields: ['item_name'] },
          { id: 'rule', type: 'divider' },
          { id: 'cta', type: 'button', label: 'اطلب الآن', href: 'https://example.com/offer', tone: 'accent' },
        ],
        plainText: 'نقدم لكم عرض هذا الشهر. اطلب الآن: https://example.com/offer',
        unsubscribe: { textStyle: 'caption', tone: 'text' },
        footer: { textStyle: 'caption', tone: 'text' },
      },
      {
        locale: 'en', direction: 'ltr', subject: "This month's offer",
        blocks: [
          { id: 'body', type: 'text', text: "Here is this month's offer.", textStyle: 'body' },
          { id: 'featured', type: 'product', entity: 'item', fields: ['item_name'] },
          { id: 'cta', type: 'button', label: 'Order now', href: 'https://example.com/offer', tone: 'accent' },
        ],
        plainText: "Here is this month's offer. Order now: https://example.com/offer",
        unsubscribe: {},
        footer: {},
      },
    ],
  },
  {
    id: 'welcome',
    labels: { ar: 'ترحيب بعميل جديد', en: 'Welcome a new customer' },
    category: 'marketing',
    variants: [
      {
        locale: 'ar', direction: 'rtl', subject: 'أهلاً بكم معنا', preheader: 'كل ما تحتاجونه في البداية',
        blocks: [
          { id: 'hero', type: 'image', asset: sampleAsset, alt: 'واجهة متجر شركة المثال' },
          { id: 'title', type: 'text', text: 'سعداء بانضمامكم', textStyle: 'h1' },
          { id: 'body', type: 'text', text: 'فريقنا جاهز للرد على أسئلتكم طوال أيام العمل.', textStyle: 'body' },
          { id: 'cta', type: 'button', label: 'تواصلوا معنا', href: 'https://example.com/contact', tone: 'primary' },
        ],
        plainText: 'سعداء بانضمامكم. تواصلوا معنا: https://example.com/contact',
        unsubscribe: {}, footer: {},
      },
      {
        locale: 'en', direction: 'ltr', subject: 'Welcome aboard', preheader: 'What you need to get started',
        blocks: [
          { id: 'hero', type: 'image', asset: sampleAsset, alt: 'The Example Services shopfront' },
          { id: 'title', type: 'text', text: 'Good to have you with us', textStyle: 'h1' },
          { id: 'body', type: 'text', text: 'Our team answers questions every working day.', textStyle: 'body' },
          { id: 'cta', type: 'button', label: 'Contact us', href: 'https://example.com/contact', tone: 'primary' },
        ],
        plainText: 'Good to have you with us. Contact us: https://example.com/contact',
        unsubscribe: {}, footer: {},
      },
    ],
  },
];

/** A saved block reference shows the library block of the same language; an unknown one shows nothing. */
export const resolveBlock = (b: Block, locale: Lang): Block | undefined =>
  b.type === 'saved' ? savedBlocks.find((s) => s.id === b.ref && s.locale === locale)?.block : b;

export function newBlock(type: BlockType, blocks: readonly Block[], locale: Lang): Block {
  let n = 1;
  while (blocks.some((b) => b.id === `${type}_${n}`)) n += 1;
  const id = `${type}_${n}`;
  const words = messages[locale].emailBuilder.newBlock;
  switch (type) {
    case 'text': return { id, type, text: words.text, textStyle: 'body', tone: 'text' };
    case 'image': return { id, type, asset: sampleAsset, alt: words.alt };
    case 'button': return { id, type, label: words.button, href: 'https://example.com/offer', tone: 'primary' };
    case 'product': return { id, type, entity: 'item', fields: ['item_name'] };
    case 'divider': return { id, type };
  }
}

/** Moves the item at `from` so it ends up at `to`; out-of-range moves change nothing. */
export function moveItem<T>(list: readonly T[], from: number, to: number): T[] {
  const out = [...list];
  if (from < 0 || from >= out.length || to < 0 || to >= out.length) return out;
  out.splice(to, 0, ...out.splice(from, 1));
  return out;
}

/** Puts a copy of the block at `at` (fresh id, own data) right after it; at the limit or out of range nothing changes. */
export function duplicateBlock(list: readonly Block[], at: number): Block[] {
  const src = list[at];
  if (!src || list.length >= MAX_BLOCKS) return [...list];
  const prefix = src.type;
  let n = 1;
  while (list.some((b) => b.id === `${prefix}_${n}`)) n += 1;
  const copy = { ...structuredClone(src), id: `${prefix}_${n}` } as Block;
  return [...list.slice(0, at + 1), copy, ...list.slice(at + 1)];
}

// The schema's own patterns (`headerText`, `httpsLink`); a test compares them with contracts/blueprint.schema.json.
export const controlChars = '[\\u0000-\\u001f\\u007f-\\u009f\\u2028\\u2029]';
export const hiddenChars = '[\\u00ad\\u200b\\u202a-\\u202e\\u2060-\\u2064\\u2066-\\u206f\\ufeff]';
export const visibleChar = '[^\\s\\u200c-\\u200f\\u061c]';
export const httpsPattern =
  "^https://[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)*(:[0-9]{1,5})?([/?#][A-Za-z0-9._~!$&'()*+,;=:@%/?#{}\\[\\]-]*)?$";

export const headerOk = (s: string): boolean =>
  !new RegExp(controlChars).test(s) && !new RegExp(hiddenChars).test(s) && new RegExp(visibleChar).test(s);
/** The schema's `maxLength` values; a test compares them with contracts/blueprint.schema.json. */
export const limits = { text: 2000, alt: 200, label: 60, link: 2000, subject: 150, preheader: 150, plainText: 20000 };

export const linkOk = (s: string): boolean => s.length <= limits.link && !new RegExp(controlChars).test(s) && new RegExp(httpsPattern).test(s);

export type Issue = {
  code: 'subject' | 'preheader' | 'plainText' | 'blocks' | 'text' | 'label' | 'link' | 'alt';
  locale: Lang;
  blockId?: string;
};

const within = (s: string, max: number) => s.trim().length > 0 && s.length <= max;

/** What stops a variant from being sent. The server validator (BP-MOD-008) stays the authority. */
export function issuesOf(v: Variant): Issue[] {
  const out: Issue[] = [];
  const add = (code: Issue['code'], blockId?: string) => out.push({ code, locale: v.locale, blockId });
  if (!headerOk(v.subject) || v.subject.length > limits.subject) add('subject');
  if (v.preheader && (!headerOk(v.preheader) || v.preheader.length > limits.preheader)) add('preheader');
  if (!within(v.plainText, limits.plainText)) add('plainText');
  if (v.blocks.length < 1 || v.blocks.length > MAX_BLOCKS) add('blocks');
  for (const b of v.blocks) {
    if (b.type === 'text' && !within(b.text, limits.text)) add('text', b.id);
    if (b.type === 'button' && !within(b.label, limits.label)) add('label', b.id);
    if (b.type === 'button' && !linkOk(b.href)) add('link', b.id);
    if (b.type === 'image' && !within(b.alt, limits.alt)) add('alt', b.id);
    if (b.type === 'image' && b.href !== undefined && !linkOk(b.href)) add('link', b.id);
  }
  return out;
}

export type SendPlan = { segmentId: string; country: 'SA'; date: string; time: string };
export const timeInWindow = (p: SendPlan): boolean => {
  const w = sendWindows.find((x) => x.country === p.country);
  return Boolean(w) && p.time >= w!.from && p.time <= w!.to;
};

/** Friday and Saturday. PLACEHOLDER: the weekend comes from the company locale or country pack. */
export const saudiWeekend: ReadonlyArray<number> = [5, 6];

/** Today and the clock in Saudi Arabia, as the date and time fields write them. */
export function saudiNow(at: Date = new Date()): { date: string; time: string } {
  const [date, time] = new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Asia/Riyadh', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
  }).format(at).split(' ');
  return { date: date!, time: time! };
}

export function dateProblem(p: SendPlan, now: { date: string; time: string }): 'date' | 'past' | 'weekend' | undefined {
  if (!p.date) return 'date';
  if (p.date < now.date || (p.date === now.date && p.time !== '' && p.time <= now.time)) return 'past';
  return saudiWeekend.includes(new Date(`${p.date}T00:00:00Z`).getUTCDay()) ? 'weekend' : undefined;
}

/** The gap a pointer is over: the number of rows whose middle is above it (0 is before the first row). */
export const gapAt = (middles: ReadonlyArray<number>, y: number): number => middles.filter((m) => m < y).length;

/** Moves the item at `from` into the gap `gap` of the list as it was before the move. */
export const moveToGap = <T>(list: readonly T[], from: number, gap: number): T[] => moveItem(list, from, gap > from ? gap - 1 : gap);
