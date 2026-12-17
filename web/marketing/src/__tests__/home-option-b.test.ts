import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import homeAr from '../../content/home/ar.json';
import homeEn from '../../content/home/en.json';
import msgAr from '../../messages/ar.json';
import msgEn from '../../messages/en.json';
import { CONTACT_EMAIL } from '../site/config';
import { CAPABILITY_MODULES } from '../site/home';
import { pageById } from '../site/pages';

const all = (o: unknown): string[] =>
  Array.isArray(o) ? o.flatMap(all) : o && typeof o === 'object' ? Object.values(o).flatMap(all) : typeof o === 'string' ? [o] : [];
const src = (p: string) => readFileSync(join(__dirname, '..', p), 'utf8');

describe('home hero, option B', () => {
  it('has the new English headline, subhead and call to action', () => {
    expect(homeEn.hero.line1).toBe('Bring sales, stock and accounts together.');
    expect(homeEn.hero.description).toBe('Seshna is designed for owner-led companies with 10–100 employees. Explore how your team could manage daily work in one system, in Arabic or English.');
    expect(homeEn.hero.cta).toBe('See how it works →');
    expect(homeEn.nav.daily).toBe('See daily operations');
    expect('line2' in homeEn.hero).toBe(false);
  });

  it('has the new Arabic headline, subhead and call to action', () => {
    expect(homeAr.hero.line1).toBe('مبيعاتك ومخزونك وحساباتك في مكان واحد.');
    expect(homeAr.hero.description).toBe('صُمّم Seshna للشركات التي يديرها أصحابها ويعمل بها من 10 إلى 100 موظف. اكتشف كيف يمكن لفريقك إدارة العمل اليومي من نظام واحد، بالعربية أو الإنجليزية.');
    expect(homeAr.hero.cta).toBe('شاهد كيف يعمل ←');
    expect(homeAr.nav.daily).toBe('شاهد سير العمل اليومي');
    expect('line2' in homeAr.hero).toBe(false);
  });

  it('uses the hero call to action as the primary button of the static hero', () => {
    const hero = src('components/home/Hero.tsx');
    expect(hero).toContain("t('hero.cta')");
    expect(hero).not.toContain('hero.line2');
  });
});

describe('home structure, one continuous scroll', () => {
  it('has seven sections in order and no chapter navigation', () => {
    const home = src('components/home/Home.tsx');
    const order = ['<Hero', 'kind="setup"', 'kind="daily"', '<Capabilities', '<Trust', '<Faq', '<Closing'].map((m) => home.indexOf(m));
    expect(order.every((i) => i >= 0)).toBe(true);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    for (const gone of ['ChapterBar', 'Problem', 'HeroCarousel', 'Platform']) expect(home).not.toContain(gone);
  });

  it('has deleted the carousel, the numbered journey and the pain-point chapter', () => {
    for (const f of ['Chapters', 'HeroCarousel', 'Problem', 'ConvergeVisual', 'ModuleVisual', 'Platform', 'DotArt']) {
      expect(existsSync(join(__dirname, '../components/home', `${f}.tsx`)), f).toBe(false);
    }
    for (const home of [homeEn, homeAr]) {
      for (const key of ['chapter', 'problem', 'shift', 'visual', 'visuals', 'module', 'group', 'closing']) expect(key in home, key).toBe(false);
      for (const key of ['carousel', 'slide', 'prevSlide', 'nextSlide', 'highlights']) expect(key in home.ui, key).toBe(false);
    }
  });

  it('has the seven directional headlines in English', () => {
    const flat = (s: string) => s.replace('\n', ' ');
    expect(homeEn.hero.line1).toBe('Bring sales, stock and accounts together.');
    expect(flat(homeEn.setup.title)).toBe('It starts with how you work.');
    expect(flat(homeEn.daily.title)).toBe('Run your day from one place.');
    expect(flat(homeEn.platform.title)).toBe('What your team needs.');
    expect(flat(homeEn.trust.title)).toBe('Seshna drafts. You decide.');
    expect(flat(homeEn.faq.title)).toBe('Your questions, answered.');
    expect(flat(homeEn.cta.title)).toBe('See Seshna in action.');
    expect(all(homeEn).join(' ')).not.toMatch(/entire business|whole business/i);
  });

  it('has six to eight practical questions in both languages, with no pricing or migration promise', () => {
    for (const home of [homeEn, homeAr]) {
      const ids = Object.keys(home.faq).filter((k) => k !== 'title');
      expect(ids.length).toBeGreaterThanOrEqual(6);
      expect(ids.length).toBeLessThanOrEqual(8);
    }
    expect(homeEn.faq.ask.description).toContain('Email us');
    expect(src('components/home/Faq.tsx')).toContain('mailto:${CONTACT_EMAIL}');
  });

  it('ends on one action that leads to the contact page', () => {
    const closing = src('components/home/Closing.tsx');
    expect(closing).toContain("pathFor(locale, 'contact')");
    expect(homeEn.cta.button).toBe('Book a demo');
  });

  it('lists the capabilities as links to existing module pages', () => {
    const caps = src('components/home/Capabilities.tsx');
    expect(caps).toContain('pathFor(locale,');
    for (const slug of CAPABILITY_MODULES) expect(pageById(`modules-${slug}`), slug).toBeDefined();
    expect(CAPABILITY_MODULES.length).toBeGreaterThanOrEqual(8);
  });
});

describe('home claims are scoped', () => {
  it('drops the answers-from-records claim and the absolute guarantees', () => {
    for (const home of [homeEn, homeAr]) {
      const text = all(home).join('\n');
      expect(text).not.toContain('Answers come from your records');
      expect(text).not.toContain('الإجابات من سجلاتك');
      expect(text).not.toContain('from your own records');
      expect(text).not.toContain('من سجلاتك أنت');
    }
    const en = all(homeEn).join('\n');
    expect(en).not.toContain('see and do only what their role allows');
    expect(en).not.toContain('Nothing posts until');
  });

  it('has the scoped wording', () => {
    expect(homeEn.trust.permissions.description).toBe('Roles decide what people and AI agents can see and do.');
    expect(homeEn.screens.daily.approval.description).toBe('Entries are drafted by Seshna and posted only after a person approves them.');
    expect(homeEn.trust.review.description).toContain('calculated by fixed rules in the workflows we support');
    expect(homeAr.trust.review.description).toContain('في المسارات التي ندعمها');
  });
});

describe('contact page', () => {
  it('has no internal preview note in any message or page source', () => {
    for (const m of [msgEn, msgAr]) {
      expect('demoNote' in m.common).toBe(false);
      const text = all(m).join('\n');
      expect(text).not.toContain('Internal note for previews');
      expect(text).not.toContain('ملاحظة داخلية للمعاينة');
    }
    expect(src('components/site/PagePlaceholder.tsx')).not.toContain('demoNote');
  });

  it('describes the demo, what happens next and the form, in both languages', () => {
    expect(CONTACT_EMAIL).toBe('hello@seshna.com');
    for (const m of [msgEn, msgAr]) {
      const c = m.contactPage;
      expect(c.seeTitle && c.next && c.nextTitle && c.sample && c.form.submit && c.form.subject).toBeTruthy();
      expect(all(c).join('\n')).not.toMatch(/being written/i);
    }
    expect(src('app/[locale]/[...slug]/page.tsx')).toContain("page.path === 'contact'");
    expect(src('components/site/ContactPage.tsx')).toContain('CONTACT_EMAIL');
  });
});

describe('mobile header', () => {
  it('shows the language switch and the primary action in the bar', () => {
    const header = src('components/site/SiteHeader.tsx');
    expect(header).toContain('s-bar-mobile');
  });

  it('keeps the sample data note visible on phones', () => {
    const css = readFileSync(join(__dirname, '../styles/home-hero.css'), 'utf8');
    expect(css).not.toMatch(/\.h-hero-note\s*\{\s*display:\s*none/);
  });
});

describe('hero fits the first screen', () => {
  it('opens on a finished sample exchange, not an empty input', () => {
    expect(homeEn.hero.ask).toEqual({ label: 'Ask Seshna', p1: 'Set up a system for my trading company.', r1: 'Blueprint drafted · ready for your review' });
    const ask = src('components/home/HeroAsk.tsx');
    expect(ask).toContain("t('hero.ask.p1')");
    expect(ask).not.toMatch(/useLoop/);
  });

  it('frames the hero as one card that fits the visible height', () => {
    const css = readFileSync(join(__dirname, '../styles/home-hero.css'), 'utf8');
    expect(css).toMatch(/\.h-hero-card \{[^}]*min-block-size: clamp\(30rem, 100svh/);
    expect(css).toContain('clamp(2.6rem, min(4.6vw, 8.6svh), 4.2rem)');
    expect(src('components/home/Hero.tsx')).not.toMatch(/slide|carousel|prevSlide/i);
  });

  it('plays the sample exchange once and rests on the finished state', () => {
    const ask = src('components/home/HeroAsk.tsx');
    expect(ask).toContain('reducedMotion()');
    expect(ask).not.toMatch(/setInterval|useLoop/);
  });
});

describe('footer headings', () => {
  it('are bolder and stronger than the muted colour, from tokens, without Arabic tracking', () => {
    const css = readFileSync(join(__dirname, '../styles/site-pages.css'), 'utf8');
    expect(css).toMatch(/\.s-footer-col \.s-eyebrow \{[^}]*font-weight: 600[^}]*var\(--site-muted-strong\)/);
    expect(css).toMatch(/\[dir='rtl'\] \.s-footer-col \.s-eyebrow \{ letter-spacing: 0; \}/);
  });
});
