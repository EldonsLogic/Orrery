import type { Locale } from './content';
import setupRegions from './data/setup-regions.json';

/**
 * Real product captures (web/app, WEB-029 design branches, synthetic fixture data) played as if
 * Seshna were composing them. Regions are percentages of the left-to-right capture; RTL mirrors x.
 */
export type Region = { x: number; y: number; w: number; h: number };
export type ScreenScene = {
  id: string;
  image: string;
  copy: Record<Locale, { label: string; prompt: string; description: string }>;
  regions: Region[];
  highlight: Region;
  /** Arabic layouts can sit at different heights; given in left-to-right terms, mirrored later. */
  ar?: { regions: Region[]; highlight: Region };
};

const r = (x1: number, y1: number, x2: number, y2: number): Region => ({ x: x1, y: y1, w: x2 - x1, h: y2 - y1 });

/** Persistent app chrome: top bar and side navigation stay visible while the content composes. */
export const CONTENT_AREA = r(17.8, 6.7, 100, 100);

export const dailyScenes: ScreenScene[] = [
  {
    id: 'overview', image: 'home',
    copy: {
      en: { label: 'See the month', prompt: 'How is the business doing this month?', description: 'Sales, money owed, cash and what waits for you, on one home screen.' },
      ar: { label: 'شوف الشهر', prompt: 'كيف حال الشركة هذا الشهر؟', description: 'المبيعات والذمم والنقد واللي ينتظرك، في شاشة رئيسية وحدة.' },
    },
    regions: [r(20.5, 11, 75.5, 41.5), r(20.5, 49.5, 97, 67.5), r(20.5, 71.5, 64.6, 100), r(65.5, 71.5, 97, 100)],
    highlight: r(20.5, 49.5, 97, 67.5),
    ar: { regions: [r(20.5, 11, 75.5, 44.5), r(20.5, 51.5, 97, 70.5), r(20.5, 74.5, 64.6, 100), r(65.5, 74.5, 97, 100)], highlight: r(20.5, 51.5, 97, 70.5) },
  },
  {
    id: 'answer', image: 'answer',
    copy: {
      en: { label: 'Ask a question', prompt: 'How are our open sales orders?', description: 'Answers come from your records, with the sources one tap away.' },
      ar: { label: 'اسأل سؤال', prompt: 'كيف حال أوامر البيع المفتوحة؟', description: 'الإجابات من سجلاتك، والمصادر على بعد ضغطة.' },
    },
    regions: [r(63.5, 10.5, 84.5, 17.5), r(33, 19.5, 84.5, 30.5), r(36.3, 30.5, 82, 35.5), r(36.3, 38, 51, 42)],
    highlight: r(36.3, 30.5, 82, 35.5),
    ar: { regions: [r(63.5, 10.5, 84.5, 17.5), r(33, 19.5, 84.5, 31.6), r(36.3, 31.6, 82, 37), r(36.3, 39.5, 51, 43.5)], highlight: r(36.3, 31.6, 82, 37) },
  },
  {
    id: 'approval', image: 'approval',
    copy: {
      en: { label: 'Review approvals', prompt: 'What is waiting for my approval?', description: 'Seshna drafts the work. Nothing posts until a person approves it.' },
      ar: { label: 'راجع الاعتمادات', prompt: 'ما الذي ينتظر اعتمادي؟', description: 'Seshna يجهّز الشغل، وما يترحّل شي إلا بعد اعتماد شخص.' },
    },
    regions: [r(55, 10.5, 84.5, 17.5), r(36.5, 20.3, 84.5, 45.6), r(36.5, 48.5, 63.5, 53)],
    highlight: r(36.5, 20.3, 84.5, 45.6),
  },
  {
    id: 'change', image: 'change',
    copy: {
      en: { label: 'Change a record', prompt: 'Move order SO-00006 to March 9 and make it 450.', description: 'See exactly what will change, before and after, then confirm.' },
      ar: { label: 'عدّل سجل', prompt: 'انقل أمر البيع SO-00006 إلى 9 مارس واجعل قيمته 450.', description: 'شوف وش بيتغيّر بالضبط، قبل وبعد، وبعدين أكّد.' },
    },
    regions: [r(54.5, 10.5, 84.5, 17.5), r(36.5, 20.5, 51, 24), r(36.8, 27.3, 84.2, 42.5), r(36.8, 42.5, 84.2, 67.8)],
    highlight: r(36.8, 27.3, 84.2, 67.8),
    ar: { regions: [r(54.5, 10.5, 84.5, 18), r(36.5, 21, 51, 25), r(36.8, 27.8, 84.2, 44), r(36.8, 44, 84.2, 70.8)], highlight: r(36.8, 27.8, 84.2, 70.8) },
  },
];

type Measured = { regions: Region[]; highlight: Region };
const measured = setupRegions as Record<string, Record<Locale, Measured>>;
/** Setup-stage scenes: regions are measured from the live app DOM by tools/capture-setup-screens.mjs. */
const setupScene = (id: string, copy: ScreenScene['copy']): ScreenScene => ({ id, image: `setup-${id}`, copy, ...measured[id].en, ar: measured[id].ar });

export const setupScenes: ScreenScene[] = [
  setupScene('talk', {
    en: { label: 'Talk', prompt: 'Set up a system for my trading company.', description: 'A short conversation about what you sell, how you buy, who approves and how you get paid.' },
    ar: { label: 'احكِ', prompt: 'جهّز نظامًا لشركتي التجارية.', description: 'محادثة قصيرة عن وش تبيع، وكيف تشتري، ومين يعتمد، وكيف تستلم فلوسك.' },
  }),
  setupScene('blueprint', {
    en: { label: 'Review the Blueprint', prompt: 'Show me the plan for my business.', description: 'Modules, roles and settings drafted from your answers, in plain words, before anything is built.' },
    ar: { label: 'راجع المخطط', prompt: 'ورّني مخطط نظام شركتي.', description: 'الوحدات والأدوار والإعدادات مكتوبة من إجاباتك بكلام واضح، قبل ما يُبنى أي شي.' },
  }),
  setupScene('flows', {
    en: { label: 'See how work flows', prompt: 'How will a sales order move through the company?', description: 'Every step, who moves it and which rules apply, drawn from how you said you work.' },
    ar: { label: 'شوف مسار الشغل', prompt: 'كيف بيمشي أمر البيع داخل الشركة؟', description: 'كل خطوة، ومين يحرّكها، وأي قاعدة تنطبق، مرسومة من طريقة شغلك.' },
  }),
  setupScene('approve', {
    en: { label: 'Close the gaps', prompt: 'What does the plan not cover yet?', description: 'Seshna names what is missing instead of guessing. Nothing goes live until you approve.' },
    ar: { label: 'سكّر الفجوات', prompt: 'وش اللي ما يغطيه المخطط للحين؟', description: 'Seshna يسمّي الناقص بدل ما يخمّن، وما يشتغل شي إلا بعد موافقتك.' },
  }),
];

export const screenSrc = (image: string, locale: Locale, theme: 'light' | 'dark') => `/screens/${image}-${locale}-${theme}.jpg`;

/** Mirror a left-to-right region for right-to-left captures. */
export const place = (region: Region, rtl: boolean): Region => (rtl ? { ...region, x: 100 - region.x - region.w } : region);
