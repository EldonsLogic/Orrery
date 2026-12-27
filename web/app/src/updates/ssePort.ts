import { SseParser } from '../chat/sse';
import type { EndReason, UpdatesPort } from './client';

/**
 * `UpdatesPort` over HTTP POST + SSE to the notification stream (OPR-027, ADR-0097). Transport only: frames are
 * handed on raw and `parseFrame` checks them. The body carries the surfaces and the opaque cursor, nothing else.
 * No bearer token in JS (Q-270 item 5): the browser sends the gateway's HttpOnly session cookie, and the gateway
 * forwards auth upstream (Q-301 a, PROPOSED, UNVERIFIED until the partner confirms). So the URL must be a same-origin path: the cookie never goes to another host.
 * Not wired to a live host until that cookie session exists; the mounted view uses the fixture port until then.
 */
export const UPDATES_PATH = '/v1/agent/updates';

export type SsePortOptions = {
  /** Same-origin path; an absolute or protocol-relative URL is refused. */
  url?: string;
  locale?: () => string;
  fetch?: typeof fetch;
  /**
   * No bytes for this long ends the stream as failed. A quiet stream sends a ping with each poll, every 2 s. A poll can
   * take much longer when a service is slow; then a comment line comes after every 10 s without bytes (ADR-0097 item 9).
   */
  idleTimeoutMs?: number;
};

const SAME_ORIGIN_PATH = /^\/(?![/\\])[A-Za-z0-9/_\-.]*$/;

function endFor(status: number, sentCursor: boolean): EndReason {
  if (status === 401 || status === 403) return 'denied';
  if (status === 400 && sentCursor) return 'cursor_refused';
  return 'failed';
}

export function createSsePort(opts: SsePortOptions = {}): UpdatesPort {
  const url = opts.url ?? UPDATES_PATH;
  if (!SAME_ORIGIN_PATH.test(url)) throw new Error('updates url must be a same-origin path');
  const doFetch = opts.fetch ?? ((...a: Parameters<typeof fetch>) => globalThis.fetch(...a));
  const idleMs = opts.idleTimeoutMs ?? 30_000;

  return {
    open(request, on) {
      const abort = new AbortController();
      let over = false; // set by close or by the end: nothing is reported after it
      let idle: ReturnType<typeof setTimeout> | undefined;
      const arm = () => {
        if (idle) clearTimeout(idle);
        idle = setTimeout(() => abort.abort(), idleMs);
      };
      const end = (reason: EndReason) => {
        if (idle) clearTimeout(idle);
        if (over) return;
        over = true;
        on.end(reason);
      };
      const body = JSON.stringify(request.cursor === undefined ? { surfaces: request.surfaces } : { surfaces: request.surfaces, cursor: request.cursor });

      void (async () => {
        try {
          arm();
          const res = await doFetch(url, {
            method: 'POST',
            headers: { 'content-type': 'application/json', accept: 'text/event-stream', 'accept-language': opts.locale?.() ?? 'en' },
            body,
            signal: abort.signal,
            cache: 'no-store',
            credentials: 'same-origin',
            redirect: 'error',
          });
          const type = (res.headers.get('content-type') ?? '').toLowerCase();
          if (!res.ok || !type.startsWith('text/event-stream') || !res.body) {
            await res.body?.cancel().catch(() => undefined);
            return end(res.ok ? 'failed' : endFor(res.status, request.cursor !== undefined));
          }
          const parser = new SseParser();
          const decoder = new TextDecoder('utf-8');
          const reader = res.body.getReader();
          let finished = false;
          try {
            for (;;) {
              arm();
              const { done, value } = await reader.read();
              const datas = done ? parser.push(decoder.decode(), true) : parser.push(decoder.decode(value, { stream: true }));
              for (const data of datas) {
                if (over) return;
                let parsed: unknown;
                try {
                  parsed = JSON.parse(data);
                } catch {
                  continue; // malformed frame: dropped
                }
                if (typeof parsed === 'object' && parsed !== null && (parsed as { type?: unknown }).type === 'RUN_FINISHED') finished = true;
                on.frame(parsed);
              }
              if (done) break;
            }
          } finally {
            await reader.cancel().catch(() => undefined);
          }
          end(finished ? 'finished' : 'failed'); // closed without RUN_FINISHED: never shown as a normal end
        } catch {
          end('failed'); // network error, timeout or an oversized frame (SseError); a no-op after close
        }
      })();

      return () => {
        over = true;
        if (idle) clearTimeout(idle);
        abort.abort();
      };
    },
  };
}
