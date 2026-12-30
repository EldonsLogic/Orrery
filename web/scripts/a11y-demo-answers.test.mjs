// QA-014: the answers the browser pass gives in place of the demo's server. A question it has no answer for must be heard of.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { demoAnswers, demoServer } from './a11y-browser/demo-answers.mjs';

const src = fileURLToPath(new URL('../app/src', import.meta.url));
const ask = (path) => [path, new Request(`http://demo.test${path}`)];

test('a question without an answer is kept, once, and named; a file is no question', () => {
  const demo = demoServer((path) => (path === '/v1/demo/tools' ? Response.json({}) : undefined), () => new Response('file'));
  for (const path of ['/v1/demo/tools', '/v1/demo/company', '/tools/']) demo.handle(...ask(path));
  const said = demo.unanswered();
  assert.equal(said.length, 1);
  assert.match(said[0], /^no answer: .*\/v1\/demo\/company/);
  assert.deepEqual(demo.unanswered(), []);
});
test('the company and the next steps have an answer', async () => {
  const answer = demoAnswers(src);
  assert.ok((await answer(...ask('/v1/demo/company')).json()).company.en);
  assert.deepEqual(await answer(...ask('/v1/demo/next')).json(), { next: [] });
});
