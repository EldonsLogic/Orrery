// QA-014: the pass split into parts that do not depend on each other, each with its own Chrome, run at the same time.
import { spawn } from 'node:child_process';

/** Part k of n (counted from 1): every n-th visit, so that slow and fast pages spread over the parts. */
export const part = (visits, k, n) => visits.filter((_, i) => i % n === k - 1);

/** Runs `node ...args --part k/n` n times; each part's output is shown whole when it ends. Red if any part is red. */
export async function runParts(n, args, print = (text) => process.stdout.write(text)) {
  const codes = await Promise.all(
    Array.from({ length: n }, (_, i) => new Promise((resolve) => {
      const child = spawn(process.execPath, [...args, '--part', `${i + 1}/${n}`], { stdio: ['ignore', 'pipe', 'pipe'] });
      let out = '';
      for (const stream of [child.stdout, child.stderr]) stream.on('data', (chunk) => (out += chunk));
      child.on('close', (code) => {
        print(`\n== part ${i + 1}/${n}: ${code === 0 ? 'passed' : 'FAILED'}\n${out}`);
        resolve(code);
      });
    })),
  );
  return codes.every((code) => code === 0) ? 0 : 1;
}
