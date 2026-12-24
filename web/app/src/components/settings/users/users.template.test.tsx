// @vitest-environment jsdom
// WEB-010: the role cards drawn from the trading template's roles, flows and rules, in place of the sample's.
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { describe, expect, it, vi } from 'vitest';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../../../i18n';
import { fixtureSession } from '../../../lib/session';
import { SessionProvider } from '../../shell/SessionProvider';
import { UsersScreen } from './UsersScreen';
import workflows from '../../../../../../services/discovery/templates/trading-distribution/parts/workflows.json';
import entities1 from '../../../../../../services/discovery/templates/trading-distribution/parts/entities-1.json';
import entities2 from '../../../../../../services/discovery/templates/trading-distribution/parts/entities-2.json';

vi.mock('../../../blueprint/fixture', async (original) => {
  const real = await original<typeof import('../../../blueprint/fixture')>();
  const template = (await import('../../../../../../services/discovery/templates/trading-distribution/blueprint.template.json')).default;
  const roles = (await import('../../../../../../services/discovery/templates/trading-distribution/parts/roles.json')).default;
  const workflows = (await import('../../../../../../services/discovery/templates/trading-distribution/parts/workflows.json')).default;
  const entities = [...(await import('../../../../../../services/discovery/templates/trading-distribution/parts/entities-1.json')).default, ...(await import('../../../../../../services/discovery/templates/trading-distribution/parts/entities-2.json')).default];
  return { ...real, fixtureBlueprint: { ...real.fixtureBlueprint, entities, roles, workflows, approvals: template.approvals, locations: template.locations } };
});

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const entities = [...entities1, ...entities2];

describe('the trading template on the screen', () => {
  it('names the status of a step and never lists a held cancellation as done alone', async () => {
    document.body.innerHTML = '<main></main>';
    const root = createRoot(document.querySelector('main')!);
    await act(async () => {
      root.render(
        <NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC">
          <SessionProvider initial={fixtureSession}>
            <UsersScreen />
          </SessionProvider>
        </NextIntlClientProvider>,
      );
    });
    const group = (id: string) => document.querySelector(`#role-owner [data-group="${id}"]`)!.textContent;
    expect(group('alone')).not.toMatch(/Approve large order|Approve discount|Approve purchase order|Cancel invoice/);
    expect(group('approval')).toContain('Step “Cancel invoice”, when the status is Submitted.');
    expect(group('approval')).toContain(messages.en.settingsUsers.mayNeed);
    // The accountant: what the tool set says nothing about is never shown as done alone.
    const accountant = (id: string) => document.querySelector(`#role-accountant [data-group="${id}"]`)!;
    const moves = (workflows as unknown as { transitions: { id: string; actionLabels: { en: string } }[] }[]).flatMap((f) => f.transitions);
    const submitInvoice = moves.find((x) => x.id === 'submit_invoice')!.actionLabels.en;
    const submit = messages.en.blueprint.action.submit;
    expect(accountant('alone').textContent).not.toContain(`“${submitInvoice}”`);
    expect(accountant('alone').textContent).not.toContain(submit);
    expect(accountant('approval').textContent).toContain(`Step “${submitInvoice}”`);
    for (const id of ['purchase_invoice', 'payment']) {
      const name = entities.find((e) => e.id === id)!.pluralLabels!.en;
      const lines = [...accountant('approval').querySelectorAll('li')].filter((l) => l.querySelector('strong')!.textContent === name);
      expect(lines.map((l) => l.textContent)).toContain(`${name}Can ${submit}.${messages.en.settingsUsers.mayNeed}`);
      expect(accountant('alone').textContent).not.toContain(name);
    }
    await act(async () => root.unmount());
  });
});
