// QA-014: Next writes its own 404 page, in English only and without the site around it. The English page of the site
// takes its place; vercel.json sends the Arabic one for addresses under /ar/.
import { copyFileSync } from 'node:fs';

for (const to of ['out/404.html', 'out/404/index.html']) copyFileSync('out/en/404/index.html', to);
