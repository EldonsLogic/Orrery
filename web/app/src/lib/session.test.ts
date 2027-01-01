import { describe, expect, it } from 'vitest';
import { callerOf, fixtureSession, placeholderSwitchWorkspace } from './session';

describe('session placeholder', () => {
  it('mirrors one tenant token and refuses a suspended workspace', async () => {
    if (fixtureSession.status !== 'ready') throw new Error('fixture');
    const ok = await placeholderSwitchWorkspace(fixtureSession.claims, 'tenant-fixture-b');
    expect(ok.ok && ok.claims.tenantId).toBe('tenant-fixture-b');
    expect(callerOf(fixtureSession.claims).roleIds).toEqual(['owner']);
    expect((await placeholderSwitchWorkspace(fixtureSession.claims, 'tenant-fixture-c')).ok).toBe(false);
    expect((await placeholderSwitchWorkspace(fixtureSession.claims, 'unknown')).ok).toBe(false);
  });
});
