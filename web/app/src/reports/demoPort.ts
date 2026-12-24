import { demoToken, type LiveServices } from '../lib/live';
import { practiceFetch, type Figures } from '../home/practice';
import { createHttpReportsPort } from './httpPort';
import type { ReportsPort } from './types';

/**
 * WEB-006 in the local demo: the live adapter pointed at the loopback demo host with its synthetic token and no cookie.
 * Without an address or token nothing is sent and the screen shows its error.
 */
export const createDemoReportsPort = (live: LiveServices): ReportsPort =>
  createHttpReportsPort({
    fetch: async (path, init) =>
      fetch(`${live.url}${path as string}`, {
        ...init,
        headers: { ...(init?.headers as Record<string, string>), authorization: `Bearer ${await demoToken(live)}` },
        credentials: 'omit',
      }),
  });

/** The online demo's practice company (WEB-062): the same adapter, answered from figures already read. */
export const createPracticeReportsPort = (data: Figures, onFresh?: (data: Figures) => void): ReportsPort =>
  createHttpReportsPort({ fetch: practiceFetch(data, onFresh) });
