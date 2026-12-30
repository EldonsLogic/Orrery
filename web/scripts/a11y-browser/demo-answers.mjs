// QA-014: what the demo's server would say, for the demo pages of the browser pass. No rule is worked out here: the answers
// are files that the tests of the web and of the service keep, most of them real output of the service.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

/**
 * A list, a record, a form and a form with lines: the demo has one page for all of them, `/records/`, which reads its address.
 * `shows` is on that view only: without it the page did not read its address, and is not counted.
 */
export const RECORD_PAGES = [
  { query: '?type=sales_order', shows: 'main table a[href="/records/?type=sales_order&id=SO-0001"]' },
  { query: '?type=sales_order&id=SO-0001', shows: 'main:has(a[href="/records/?type=sales_order"]) a[href="/records/?type=customer&id=CUST-001"]' },
  { query: '?type=customer&id=new', shows: 'main:has(a[href="/records/?type=customer"]) form input' },
  { query: '?type=sales_order&id=new', shows: 'main:has(a[href="/records/?type=sales_order"]) form input' },
];

/** `answer(path, request)` is the server's answer, or undefined for a path that is no question to the server. */
export function demoAnswers(src) {
  const sample = (file) => JSON.parse(readFileSync(join(src, file), 'utf8'));
  const company = sample('records/company.fixture.json');
  const plan = sample('practice-tools/answers.fixture.json');
  const review = sample('approval/fixture/review.json');
  const words = (en, ar) => ({ en, ar });
  const lines = {
    origins: [
      { id: 'q_sales_order_threshold', status: 'said', value: words('AED 75,000', '75,000 درهم'), quote: '75,000' },
      { id: 'q_sales_approver', status: 'assumed', value: words('Owner', 'المالك') },
      { id: 'q_po_threshold', status: 'missing', value: null },
    ],
    canCorrect: true,
    notCovered: { kind: 'person', words: 'Sample workshop' },
  };
  const answers = {
    '/v1/demo/practice': company.practice,
    '/v1/demo/records': company.records,
    '/v1/demo/figures': company.figures,
    '/v1/demo/company': { company: plan.tools.company },
    '/v1/demo/tools': plan.tools,
    '/v1/demo/accountant': plan.accountant,
    '/v1/demo/search': plan.search.owner,
    '/v1/demo/reminders': sample('components/practice/ReminderCard.fixture.json').drafts,
    '/v1/demo/conversation': { turns: [], older: false, thread: null },
    '/v1/demo/next': { next: [] },
    '/v1/discovery/draft': { status: 'draft', blueprint: sample('blueprint/fixture/blueprint.json'), ...lines },
  };
  const from = (request) => new URL(request.headers.get('referer') ?? request.url).pathname;
  return (path, request) => {
    // The sign-in page is for a visitor who is not signed in yet; every other page asks first whether somebody is.
    if (path === '/v1/demo/session') return Response.json({ signedIn: from(request) !== '/demo/' });
    // `/approval/` waits for the owner's decision; "Try your plan" answers for a plan that is approved.
    if (path === '/v1/discovery/review') {
      const view = from(request) === '/approval/try/' ? { ...review, state: { value: 'approved', labelKey: 'oa.state.approved' } } : review;
      return Response.json({ status: 'review', view, ...lines });
    }
    return answers[path] && Response.json(answers[path]);
  };
}

/** The demo as the pass serves it: its answers, else its files. A question that has no answer here is a finding of the page that asked. */
export function demoServer(answer, files) {
  const missed = [];
  return {
    handle: (path, request) => {
      const said = answer(path, request);
      if (!said && path.startsWith('/v1/')) missed.push(path);
      return said ?? files(path);
    },
    unanswered: () => [...new Set(missed.splice(0))].map((path) => `no answer: the page asked for ${path}, which demo-answers.mjs does not have`),
  };
}
