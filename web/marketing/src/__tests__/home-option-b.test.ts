import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import homeAr from '../../content/home/ar.json';
import homeEn from '../../content/home/en.json';
import msgAr from '../../messages/ar.json';
import msgEn from '../../messages/en.json';
import { CONTACT_EMAIL } from '../site/config';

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

  it('uses the hero call to action as the first slide primary button', () => {
    const carousel = src('components/home/HeroCarousel.tsx');
    expect(carousel).toContain("t('hero.cta')");
    expect(carousel).not.toContain('hero.line2');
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

  it('describes the demo and offers a mailto to the one public address, in both languages', () => {
    expect(CONTACT_EMAIL).toBe('hello@seshna.com');
    for (const m of [msgEn, msgAr]) {
      const c = m.contactPage;
      expect(c.seeTitle && c.next && c.sample && c.cta && c.subject).toBeTruthy();
      expect(c.sees).toHaveLength(3);
      expect(all(c).join('\n')).not.toMatch(/being written/i);
    }
    const page = src('components/site/ContactPage.tsx');
    expect(page).toContain('mailto:${CONTACT_EMAIL}');
    expect(src('app/[locale]/[...slug]/page.tsx')).toContain("page.path === 'contact'");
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
