// QA-014: a second build of web/app with the online-demo and login-preview switches on, into app/out-demo, so that the
// pages which are "not found" or blank without them are checked for real. app/out is left as it was.
import { execSync } from 'node:child_process';
import { existsSync, renameSync, rmSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const app = fileURLToPath(new URL('../../app/', import.meta.url));
const [out, kept, demo] = ['out', 'out-kept', 'out-demo'].map((folder) => app + folder);
rmSync(demo, { recursive: true, force: true });
if (existsSync(out)) renameSync(out, kept);
try {
  execSync('pnpm exec next build', { cwd: app, stdio: 'inherit', env: { ...process.env, NEXT_PUBLIC_DEMO_ONLINE: '1', NEXT_PUBLIC_LOGIN_PREVIEW: '1' } });
  renameSync(out, demo);
} finally {
  if (existsSync(kept)) {
    rmSync(out, { recursive: true, force: true });
    renameSync(kept, out);
  }
}
