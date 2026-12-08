// DSC-007: server-render the viewer in both languages (same approach as shell.test.tsx; no jsdom).
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { renderToString } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import type { ReactElement } from 'react';
import { messages } from '../../i18n';
import { buildBlueprintView } from '../../blueprint/summary';
import { fixtureBlueprint, fixturePending } from '../../blueprint/fixture';
import { fixtureProposal } from '../../blueprint/fixture/proposal';
import { buildProposalView } from '../../blueprint/proposal';
import { fixtureSession } from '../../lib/session';
import { Providers } from '../Providers';
import { AppShell } from '../shell/AppShell';
import { SessionProvider } from '../shell/SessionProvider';
import { BlueprintDocument, BlueprintView } from './BlueprintView';
import { canDecideBlueprint } from '../../blueprint/access';

const ENGINE = new RegExp(['fra' + 'ppe', 'ERP' + 'Next'].join('|'), 'i');
const doc = (roles: string[], locale: 'ar' | 'en', decide = roles.includes('owner')) =>
  renderToString(
    <div dir={locale === 'ar' ? 'rtl' : 'ltr'}>
      <NextIntlClientProvider locale={locale} messages={messages[locale]}>
        <BlueprintDocument
          view={buildBlueprintView(fixtureBlueprint, { roleIds: roles }, locale, fixturePending)}
          proposal={buildProposalView(fixtureProposal, locale)}
          canDecide={decide}
          locale={locale}
        />
      </NextIntlClientProvider>
    </div>,
  );
const shell = (node: ReactElement) =>
  renderToString(
    <Providers>
      <SessionProvider initial={fixtureSession}>
        <AppShell>{node}</AppShell>
      </SessionProvider>
    </Providers>,
  );

describe('blueprint viewer', () => {
  it('renders every section for the owner, with badges, a table of contents and one h1', () => {
    const out = doc(['owner'], 'ar');
    const t = messages.ar.blueprint;
    expect(out.match(/<h1/g)).toHaveLength(1);
    expect(out).not.toContain('<main');
    for (const id of ['profile', 'places', 'roles', 'flows', 'items', 'numbering', 'settings', 'assistants', 'pending']) {
      expect(out).toContain(`id="bp-${id}"`);
      expect(out).toContain(`href="#bp-${id}"`);
    }
    expect(out).toContain(messages.ar.marks.status.drafted);
    expect(out).toContain('data-status="drafted"');
    expect(out).toContain(`aria-label="${messages.ar.marks.progress.title}"`);
    expect(out.match(/aria-current="step"/g)).toHaveLength(1);
    expect(out).toContain(t.badge.unverified);
    expect(out).toContain(t.sections.flows.title);
    expect(out).toContain('<svg');
  });
  it('renders the flow list as the text equivalent of the diagram', () => {
    const out = doc(['owner'], 'en');
    expect(out).toContain('Send for approval: Draft to Pending approval');
    expect(out).toContain('aria-hidden="true"');
  });
  it('mirrors the diagram for right-to-left', () => {
    const x = (html: string) => Number(/<rect x="([\d.]+)"/.exec(html)?.[1]);
    expect(x(doc(['owner'], 'ar'))).toBeGreaterThan(x(doc(['owner'], 'en')));
  });
  it('shows a department view note and no profile to a sales rep', () => {
    const out = doc(['sales_rep'], 'en');
    expect(out).toContain(messages.en.blueprint.scopeNote.title);
    expect(out).not.toContain('id="bp-profile"');
    expect(out).not.toContain('id="bp-pending"');
  });
  it('denies by default', () => {
    const out = doc(['nobody'], 'en');
    expect(out).toContain(messages.en.blueprint.noAccess.title);
    expect(out).not.toContain('id="bp-roles"');
  });
  it('never names the engine in visible text', () => {
    for (const l of ['ar', 'en'] as const) expect(doc(['owner'], l)).not.toMatch(ENGINE);
  });
  it.each(['ar', 'en'] as const)('presents modules with status marks, flagged gaps, a draft price and the two decisions (%s)', (l) => {
    const out = doc(['owner'], l);
    const p = messages[l].blueprint.proposal;
    for (const id of ['modules', 'gaps', 'price', 'decision']) expect(out).toContain(`id="bp-${id}"`);
    for (const m of fixtureProposal.modules) expect(out).toContain(m.labels[l]);
    expect(out).toContain('data-status="approved"');
    for (const g of fixtureProposal.gaps) expect(out).toContain(g.labels[l]);
    expect(out).toContain(p.gaps.status.uncovered);
    expect(out).toContain(p.price.notBinding);
    expect(out).toContain('12,075.00');
    expect(out).toContain(p.decision.approve);
    expect(out).toContain(p.decision.askChanges);
    expect(out).toMatch(/href="\/chat\/?"/);
    expect(out).toContain(p.decision.notLive);
  });
  it('never shows internal ids, component refs or tool names to the owner', () => {
    for (const l of ['ar', 'en'] as const) {
      const text = doc(['owner'], l).replace(/<[^>]+>/g, ' ');
      for (const m of fixtureProposal.modules) expect(text).not.toContain(m.id);
      for (const g of fixtureProposal.gaps) expect(text).not.toContain(g.id);
      expect(text).not.toMatch(/\b[a-z]+_[a-z_]+\b/);
      expect(text).not.toMatch(/\b[a-z_]+\.(list|create|update|delete|transition)\b/);
      expect(text).not.toContain('UNVERIFIED');
      for (const op of fixturePending) if (!op.labels) expect(text).not.toContain(`: ${op.subject.id}`); // an unlabelled change names its kind only
    }
  });
  it('gives a sales rep no price and no decision', () => {
    const out = doc(['sales_rep'], 'en');
    expect(out).not.toContain('id="bp-price"');
    expect(out).not.toContain('id="bp-decision"');
  });
  it('shows the decision card to the owner only: a general manager sees the proposal but cannot approve', () => {
    expect(doc(['owner'], 'en')).toContain('id="bp-decision"');
    const gm = doc(['general_manager'], 'en');
    expect(gm).toContain('id="bp-price"');
    expect(gm).not.toContain('id="bp-decision"');
    expect(canDecideBlueprint(fixtureBlueprint, { roleIds: ['general_manager'] })).toBe(false);
    expect(canDecideBlueprint(fixtureBlueprint, { roleIds: ['sales_rep', 'owner'] })).toBe(true);
    expect(canDecideBlueprint(fixtureBlueprint, { roleIds: ['nobody'] })).toBe(false);
  });
  it('sits inside the app shell with one main landmark and a nav item', () => {
    const out = shell(<BlueprintView />);
    expect(out.match(/<main/g)).toHaveLength(1);
    expect(out).toContain('href="/blueprint"'); // a sales rep has a role the Blueprint knows, so the department view is linked
  });
});

describe('decision panel review fixes (WEB-029)', () => {
  const src = readFileSync(join(__dirname, 'Proposal.tsx'), 'utf8');
  it('a failed approval returns to the confirm step with a plain message in both languages', () => {
    expect(src).toMatch(/port\.approve\(\)\.then\(\(\) => setMode\('not_recorded'\), \(\) => \{[^}]*setMode\('confirm'\)/);
    for (const l of ['en', 'ar'] as const) {
      const msg = messages[l].blueprint.proposal.decision.failed;
      expect(msg.length).toBeGreaterThan(10);
      expect(msg).not.toMatch(/error|exception|[A-Z]{3,}_/i);
    }
  });
  it('moves focus into the confirm step and back to Approve on cancel', () => {
    expect(src).toMatch(/<legend[^>]*tabIndex=\{-1\}/);
    expect(src).toContain('legendRef.current?.focus()');
    expect(src).toContain('approveRef.current?.focus()');
  });
  it('keeps focus after the result, stops Cancel while sending and keeps the way back to the chat', () => {
    expect(src).toContain('resultRef.current?.focus()');
    expect(src).toMatch(/<div ref=\{resultRef\} tabIndex=\{-1\} aria-live="polite"/);
    expect(src).toContain("disabled={mode === 'sending'} onClick={() => { setFailed(false); setMode('idle'); }}");
  });
  it('Cancel clears a failed approval, so reopening the confirm step shows no stale error', () => {
    expect(src).toMatch(/onClick=\{\(\) => \{ setFailed\(false\); setMode\('idle'\); \}\}/);
  });
  it('the cover warning badge carries its icon, and Seshna is isolated with <bdi>, not invisible marks', () => {
    const view = readFileSync(join(__dirname, 'BlueprintView.tsx'), 'utf8');
    expect(view).not.toMatch(/<Badge tone="warning">/);
    for (const l of ['en', 'ar'] as const) {
      const p = messages[l].blueprint.proposal;
      for (const s of [p.eyebrow, p.decision.askHint]) {
        expect(s).toContain('<brand>Seshna</brand>');
        expect(s).not.toMatch(/[\u2066-\u2069]/);
      }
      expect(doc(['owner'], l)).toContain('<bdi>Seshna</bdi>');
    }
  });
  it('uses the shell bar offset, not the stale top bar token', () => {
    expect(readFileSync(join(__dirname, 'Blueprint.module.css'), 'utf8')).not.toContain('--topbar-height');
    expect(readFileSync(join(__dirname, '../onboarding/Onboarding.module.css'), 'utf8')).not.toContain('--topbar-height');
  });
});
