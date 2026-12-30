// QA-014: the pass split into parts that do not depend on each other, each with its own Chrome, run at the same time.
import { spawn } from 'node:child_process';

/** Part k of n (counted from 1): every n-th visit, so that slow and fast pages spread over the parts. */
export const part = (visits, k, n) => visits.filter((_, i) => i % n === k - 1);

/**
 * Runs `node ...args --part k/n` n times. Each line is shown as it comes, with its part in front, so that a job that is
 * stopped still says where it was. A part's findings for one page arrive together. Red if any part is red.
 */
export async function runParts(n, args, print = (text) => process.stdout.write(text)) {
  const codes = await Promise.all(
    Array.from({ length: n }, (_, i) => new Promise((resolve) => {
      const tag = `[${i + 1}/${n}] `;
      const child = spawn(process.execPath, [...args, '--part', `${i + 1}/${n}`], { stdio: ['ignore', 'pipe', 'pipe'] });
      for (const stream of [child.stdout, child.stderr]) {
        let rest = '';
        stream.setEncoding('utf8');
        stream.on('data', (chunk) => {
          const lines = (rest + chunk).split('\n');
          rest = lines.pop();
          if (lines.length) print(lines.map((line) => `${tag}${line}\n`).join(''));
        });
        stream.on('end', () => rest && print(`${tag}${rest}\n`));
      }
      child.on('close', (code) => {
        print(`${tag}${code === 0 ? 'passed' : 'FAILED'}\n`);
        resolve(code);
      });
    })),
  );
  return codes.every((code) => code === 0) ? 0 : 1;
}
