// @vitest-environment jsdom
// WEB-062: a key that is held down repeats, and each repeat presses whatever has the focus. So no press may both open a question
// and answer it: after "Approve", "Publish", "Save" or "Start again" the focus is never on the button that goes ahead.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, useState, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { DemoNotice } from '../demo/DemoArea';
import { actionState } from '../factory/model';
import { fixtureRequests } from '../factory/fixture';
import { fixtureDrafts } from '../packpublish/fixture';
import { publishState } from '../packpublish/model';
import { ReviewActions } from './factory/ReviewActions';
import { PackDetail } from './packpublish/PackDetail';
import { accessFor } from './payroll/access';
import { RunRecord } from './payroll/PayrollViews';
import { ConfirmWrite } from './records/ConfirmWrite';

vi.mock('next/navigation', () => ({ usePathname: () => '/home/', useSearchParams: () => new URLSearchParams(), useRouter: () => ({ push: () => undefined }) }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const t = messages.en;
let root: Root | null = null;
let host: HTMLElement;
beforeEach(() => vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', ''));
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});
async function mount(node: ReactNode) {
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale="en" messages={t} timeZone="UTC">{node}</NextIntlClientProvider>));
}
/** Enter goes down on the button named `name` and stays down: each repeat clicks what has the focus, as a browser does. */
async function hold(name: string) {
  const first = [...host.querySelectorAll('button')].find((b) => b.textContent === name && !b.disabled)!;
  first.focus();
  await act(async () => first.click());
  const on = document.activeElement as HTMLElement;
  if (on.matches('button, a')) await act(async () => on.click());
}

describe('a held Enter opens a question and does not answer it', () => {
  it('approve a payroll run', async () => {
    await mount(<RunRecord access={accessFor(() => true, ['owner'])} id="qa-2026-12" />);
    await hold(t.payroll.approval.approve);
    expect(host.textContent).not.toContain(t.payroll.approval.approvedNow);
    expect(host.textContent).toContain(t.payroll.approval.confirmApprove);
    expect(document.activeElement!.textContent).toContain('Approve the'); // the question itself is read out
  });
  it('save a record', async () => {
    const write = vi.fn();
    const Save = () => {
      const [open, setOpen] = useState(false);
      return <><button onClick={() => setOpen(true)}>Save</button>{open ? <ConfirmWrite actionLabel="Save" entityLabel="Customer" risk="R2" sensitive={false} changes={[]} busy={false} onConfirm={write} onCancel={() => setOpen(false)} /> : null}</>;
    };
    await mount(<Save />);
    await hold('Save');
    expect(write).not.toHaveBeenCalled();
    expect(document.activeElement!.id).toBe('confirm-title');
  });
  it('approve a component request', async () => {
    const reviewer = { staffId: 'staff-reviewer-9', roles: ['owner'] as const };
    const act_ = vi.fn(async () => ({ ok: true as const }));
    const record = fixtureRequests.find((r) => actionState(r, reviewer, 'reject', 1).enabled)!;
    await mount(<ReviewActions record={record} reviewer={reviewer} minTenants={1} port={{ act: act_ } as never} onDone={() => undefined} />);
    await hold(t.console.factory.actions.reject);
    expect(act_).not.toHaveBeenCalled();
    expect(host.querySelector('[data-testid="step-up"]')).not.toBeNull();
  });
  it('publish a pack', async () => {
    const act_ = vi.fn(async () => ({ ok: true as const }));
    const draft = fixtureDrafts.find((d) => d.status === 'draft' && d.signOffs.length === 2)!;
    const me = { staffId: draft.signOffs[0]!.signerId, roles: ['founder'] as const };
    expect(publishState(draft, me)).toEqual({ enabled: true });
    await mount(<PackDetail draft={draft} me={me} port={new Proxy({}, { get: () => act_ }) as never} locale="en" onDone={() => undefined} />);
    await hold(t.console.packs.publish);
    expect(act_).not.toHaveBeenCalled();
    expect(host.querySelector('[data-testid="confirm"]')).not.toBeNull();
  });
  it.each(['restart', 'signOut'] as const)('%s in the online demo', async (what) => {
    const fetched = vi.fn(async () => new Response('{}'));
    vi.stubGlobal('fetch', fetched);
    await mount(<DemoNotice />);
    await hold(t.demo[what].open);
    expect(fetched).not.toHaveBeenCalledWith(expect.stringMatching(/restart|sign-out/), expect.anything());
    expect(document.activeElement!.textContent).not.toBe(t.demo[what].yes);
  });
});
