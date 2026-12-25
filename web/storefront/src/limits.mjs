// Limits of the HTTP surface: per visitor, per store and in total (WEB-046). Counts live in the memory
// of one process. Half of the total is split evenly between the stores, so each store always has a part
// that no other store can take; the other half goes to whoever comes first. One visitor gets the visitor
// limit in one store and twice that in all stores together, so nobody takes the shared half alone.
import { createHmac, randomBytes } from 'node:crypto';
import { isIPv4, isIPv6 } from 'node:net';
import { URL } from 'node:url';

// First guesses, to be measured before the service is public. `read` answers from memory; `act` changes
// something or calls out. Both are per minute; `open` is how many requests may run at the same time.
export const LIMITS = Object.freeze({
  read: { visitor: 120, store: 1200, total: 4000 },
  act: { visitor: 30, store: 300, total: 1000 },
  open: { visitor: 6, store: 40, total: 100 },
});

function add(counts, who, n) {
  const next = (counts.get(who) ?? 0) + n;
  if (next > 0) counts.set(who, next);
  else counts.delete(who); // nobody is remembered once everything is given back
}

export function createShares({ stores, visitor, store, total }) {
  const own = Math.floor(total / 2 / stores);
  const sound = [stores, visitor, store, total, own].every((n) => Number.isSafeInteger(n) && n > 0);
  if (!sound || visitor >= store || store >= total) throw new Error('storefront limits do not fit the number of stores');
  const shared = total - own * stores;
  const used = new Map(); // slug -> { count, visitors }
  const everywhere = new Map(); // visitor -> count in all stores together
  let extra = 0; // taken above the stores' own parts

  return {
    /** Counts one request and returns null, or counts nothing and returns whose limit is reached. */
    take(slug, who) {
      const mine = used.get(slug) ?? { count: 0, visitors: new Map() };
      const here = mine.visitors.get(who) ?? 0;
      if (here >= visitor || (everywhere.get(who) ?? 0) >= 2 * visitor) return 'visitor';
      if (mine.count >= store || (mine.count >= own && extra >= shared)) return 'store';
      if (mine.count >= own) extra += 1;
      mine.count += 1;
      add(mine.visitors, who, 1);
      add(everywhere, who, 1);
      used.set(slug, mine);
      return null;
    },
    free(slug, who) {
      const mine = used.get(slug);
      mine.count -= 1;
      if (mine.count >= own) extra -= 1;
      add(mine.visitors, who, -1);
      add(everywhere, who, -1);
    },
  };
}

export function createLimits(stores, limits, now) {
  const minute = (rule) => {
    let id = null;
    let shares = createShares({ stores, ...rule });
    return (slug, who) => {
      const current = Math.floor(now() / 60000);
      if (current !== id) {
        id = current;
        shares = createShares({ stores, ...rule });
      }
      return shares.take(slug, who);
    };
  };
  const rates = { read: minute(limits.read), act: minute(limits.act) };
  const open = createShares({ stores, ...limits.open });
  return {
    /** kind is 'read' or 'act'. Returns { free } once admitted, else { reached: 'visitor' | 'store', retryAfter }. */
    enter(kind, slug, who) {
      const rate = rates[kind](slug, who);
      if (rate) return { reached: rate, retryAfter: 60 - (Math.floor(now() / 1000) % 60) };
      const place = open.take(slug, who);
      return place ? { reached: place, retryAfter: 1 } : { free: () => open.free(slug, who) };
    },
  };
}

/** One visitor is one IPv4 address or one IPv6 /64 (whoever has one address there has them all). */
export function network(address) {
  if (isIPv4(address)) return address;
  const bare = String(address).split('%')[0];
  if (!isIPv6(bare)) return 'unknown'; // all of these share one visitor's limits
  const text = new URL(`http://[${bare}]`).hostname.slice(1, -1); // one spelling per address
  const mapped = /^::ffff:([0-9a-f]+):([0-9a-f]+)$/.exec(text);
  if (mapped) return mapped.slice(1).map((h) => parseInt(h, 16)).flatMap((n) => [n >> 8, n & 255]).join('.');
  const [head, tail = ''] = text.split('::').map((half) => (half ? half.split(':') : []));
  const groups = text.includes('::') ? [...head, ...Array(8 - head.length - tail.length).fill('0'), ...tail] : head;
  return `${groups.slice(0, 4).join(':')}::/64`;
}

/** Turns an address into a key that cannot be turned back once this process has ended. */
export function visitorKeys() {
  const secret = randomBytes(32);
  return (address) => createHmac('sha256', secret).update(network(address)).digest('base64url');
}
