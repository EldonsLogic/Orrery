import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createLimits, createShares, network, visitorKeys } from './limits.mjs';

test('every store always gets its own part, and the total is never passed', () => {
  const shares = createShares({ stores: 4, visitor: 50, store: 60, total: 80 });
  const fill = (slug) => {
    let n = 0;
    while (!shares.take(slug, `v${n}`)) n += 1;
    return n;
  };
  assert.deepEqual(['a', 'b', 'c', 'd'].map(fill), [50, 10, 10, 10]); // 10 each, and 40 for the first who asks
  shares.free('a', 'v0'); // one of the shared places
  assert.equal(shares.take('b', 'late'), null);
  assert.equal(shares.take('a', 'late'), 'store');
  for (let i = 1; i < 50; i += 1) shares.free('a', `v${i}`);
  assert.deepEqual([fill('c'), fill('a')], [39, 10]); // everything given back can be used again
});

test('a refused request counts for nobody', () => {
  const shares = createShares({ stores: 1, visitor: 1, store: 3, total: 4 });
  assert.equal(shares.take('a', 'x'), null);
  for (let i = 0; i < 10; i += 1) assert.equal(shares.take('a', 'x'), 'visitor');
  assert.equal(shares.take('a', 'y'), null);
  assert.equal(shares.take('a', 'z'), null);
  assert.equal(shares.take('a', 'w'), 'store');
});

test('one visitor in many stores gets twice one store\'s part, and no store loses its own', () => {
  const stores = Array.from({ length: 100 }, (_, i) => `store-${i}`);
  const shares = createShares({ stores: 100, visitor: 30, store: 300, total: 1000 });
  const taken = stores.map((slug) => {
    let n = 0;
    while (!shares.take(slug, 'greedy')) n += 1;
    return n;
  });
  assert.deepEqual(taken.slice(0, 3), [30, 30, 0]); // one store alone, even a hanging one, leaves room in another
  assert.equal(taken.reduce((a, b) => a + b), 60);
  assert.equal(shares.take('store-99', 'greedy'), 'visitor');
  for (let i = 0; i < 100; i += 1) assert.equal(shares.take('store-99', `someone-${i}`), null);
  shares.free('store-0', 'greedy');
  assert.equal(shares.take('store-50', 'greedy'), null); // given back in one store, free in every store
  assert.equal(shares.take('store-50', 'greedy'), 'visitor');
});

test('limits that cannot give every store a part stop the service at the start', () => {
  for (const wrong of [{ stores: 100, total: 100 }, { stores: 0 }, { visitor: 0 }, { visitor: 40 }, { store: 100 }, { store: NaN }, { total: undefined }]) {
    assert.throws(() => createShares({ stores: 2, visitor: 6, store: 40, total: 100, ...wrong }), /limits/, JSON.stringify(wrong));
  }
});

test('reading and acting are counted apart, each per minute; a place is free once it is given back', () => {
  const clock = { t: 0 };
  const rule = { visitor: 1, store: 2, total: 4 };
  const limits = createLimits(1, { read: rule, act: rule, open: { visitor: 2, store: 3, total: 4 } }, () => clock.t);
  assert.equal(typeof limits.enter('read', 'a', 'x').free, 'function');
  assert.deepEqual(limits.enter('read', 'a', 'x'), { reached: 'visitor', retryAfter: 60 });
  const act = limits.enter('act', 'a', 'x');
  clock.t += 60000;
  assert.deepEqual(limits.enter('act', 'a', 'x'), { reached: 'visitor', retryAfter: 1 }); // two are still running
  act.free();
  clock.t += 60000;
  assert.equal(typeof limits.enter('act', 'a', 'x').free, 'function');
});

test('one visitor is one IPv4 address or one IPv6 /64, and the key hides the address', () => {
  for (const [address, expected] of [
    ['203.0.113.7', '203.0.113.7'], ['::ffff:203.0.113.7', '203.0.113.7'], ['::ffff:cb00:7107', '203.0.113.7'],
    ['2001:db8:1:2:3:4:5:6', '2001:db8:1:2::/64'], ['2001:DB8:1:2::9', '2001:db8:1:2::/64'], ['2001:0db8:0001:0002:0:0:0:1', '2001:db8:1:2::/64'],
    ['2001:db8::1', '2001:db8:0:0::/64'], ['::1', '0:0:0:0::/64'], ['fe80::1%en0', 'fe80:0:0:0::/64'],
    ['', 'unknown'], [undefined, 'unknown'], ['203.0.113.999', 'unknown'], ['shop.test', 'unknown'],
  ]) assert.equal(network(address), expected, String(address));
  const [one, two] = [visitorKeys(), visitorKeys()];
  assert.equal(one('203.0.113.7'), one('::ffff:203.0.113.7'));
  assert.notEqual(one('203.0.113.7'), one('203.0.113.8'));
  assert.notEqual(one('203.0.113.7'), two('203.0.113.7')); // each process has a key of its own
  assert.equal(one('203.0.113.7').includes('203'), false);
});
