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

vi.mock('../../../blueprint/fixture', async (original) => {
  const real = await original<typeof import('../../../blueprint/fixture')>();
  const template = (await import('../../../../../../services/discovery/templates/trading-distribution/blueprint.template.json')).default;
  const roles = (await import('../../../../../../services/discovery/templates/trading-distribution/parts/roles.json')).default;
  const workflows = (await import('../../../../../../services/discovery/templates/trading-distribution/parts/workflows.json')).default;
  const entities = [...(await import('../../../../../../services/discovery/templates/trading-distribution/parts/entities-1.json')).default, ...(await import('../../../../../../services/discovery/templates/trading-distribution/parts/entities-2.json')).default];
  return { ...real, fixtureBlueprint: { ...real.fixtureBlueprint, entities, roles, workflows, approvals: template.approvals, locations: template.locations } };
});

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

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
    expect(document.querySelector('#role-accountant [data-group="alone"]')!.textContent).toContain('Can approve. Only for someone else’s request.');
    await act(async () => root.unmount());
  });
});
