import { moduleVisuals } from './moduleVisuals';
import { describe, expect, it } from 'vitest';
import { faqs, messages, moduleGroups, t, trustItems } from './content';
import { dailyScenes, setupScenes } from './screens';

describe('bilingual marketing content', () => {
  it('provides complete, nonempty paired English and Arabic copy', () => {
    expect(Object.keys(messages.ar).sort()).toEqual(Object.keys(messages.en).sort());
    for (const locale of ['en', 'ar'] as const) {
      for (const value of Object.values(messages[locale])) expect(value.trim().length).toBeGreaterThan(0);
    }
  });

  it('gives every real-screen story a distinct request in both languages', () => {
    const scenes = [...setupScenes, ...dailyScenes];
    expect(setupScenes.map((item) => item.id)).toEqual(['talk', 'blueprint', 'flows', 'approve']);
    expect(dailyScenes.map((item) => item.id)).toEqual(['overview', 'answer', 'approval', 'change']);
    for (const scene of scenes) for (const locale of ['en', 'ar'] as const) {
      const copy = scene.copy[locale];
      for (const value of [copy.label, copy.prompt, copy.description]) expect(value.trim().length, scene.id).toBeGreaterThan(0);
      expect(scene.regions.length).toBeGreaterThan(0);
    }
    const prompts = scenes.map((scene) => scene.copy.en.prompt);
    expect(new Set(prompts).size).toBe(prompts.length);
    for (const scene of scenes) expect(JSON.stringify(scene.copy.ar)).not.toMatch(/سيشنا|سشنا/);
  });

  it('resolves every module, group, FAQ, and trust item translation key', () => {
    const items = [...moduleGroups, ...moduleGroups.flatMap((group) => group.items), ...faqs, ...trustItems];
    for (const item of items) {
      expect(messages.en[item.titleKey], item.titleKey).toBeTruthy();
      expect(messages.ar[item.descriptionKey], item.descriptionKey).toBeTruthy();
    }
    expect(faqs.map((item) => item.id)).toEqual(['setup', 'team', 'language', 'control']);
    expect(trustItems.map((item) => item.id)).toEqual(['review', 'permissions', 'language']);
  });

  it('gives every module a sample visual in both languages, with no roadmap label on the site', () => {
    const modules = moduleGroups.flatMap((group) => group.items);
    expect(new Set(modules.map((item) => item.id)).size).toBe(modules.length);
    for (const item of modules) {
      const spec = moduleVisuals[item.id];
      expect(spec, item.id).toBeTruthy();
      expect(spec.prompt[0] && spec.prompt[1], item.id).toBeTruthy();
      expect(spec.blocks.length, item.id).toBeGreaterThan(0);
    }
    expect(Object.keys(moduleVisuals).sort()).toEqual(modules.map((item) => item.id).sort());
    const text = JSON.stringify(moduleVisuals);
    expect(text).not.toMatch(/سيشنا|سشنا/);
    expect(text).not.toMatch(/coming soon|قريبًا/i);
    expect(messages.en['ui.roadmap']).toBeUndefined();
  });

  it('uses the approved hero, keeps Seshna Latin, and removes old narration keys', () => {
    expect(t('en', 'hero.line1')).toBe('Your whole business.');
    expect(t('en', 'hero.line2')).toBe('One intelligent system.');
    expect(t('ar', 'hero.description')).toContain('Seshna');
    expect(Object.keys(messages.en).some((key) => key.startsWith('narration.'))).toBe(false);
    expect(t('en', 'unknown.key')).toBe('unknown.key');
  });

  it('uses the approved tagline and drops the old one', () => {
    expect([t('en', 'closing.l1'), t('en', 'closing.l2')].join(' ')).toBe('Crafted by us. Commanded by you.');
    expect(Object.values(messages.en).join(' ')).not.toMatch(/Understand it|Build it\.|Run it\./);
    expect(Object.keys(messages.en)).not.toContain('closing.l3');
  });
});
