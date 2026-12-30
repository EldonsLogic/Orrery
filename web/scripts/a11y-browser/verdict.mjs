// QA-014: the judgements of the pass that need no browser.

/**
 * A screen that was not the page asked for, with its real content, must never count as "0 findings": blank, not found,
 * crashed, loading, did not load, signed out, or somewhere else. `screen` is the state the page marked itself with.
 */
export function screenFindings({ main, text, screen, path, thrown, shows }, { expectNotFound = false, expectPath, shows: wanted } = {}) {
  const found = thrown.map((error) => `crashed: ${error}`);
  if (screen === 'error') found.push('error screen: it crashed or did not load, so the page was not checked');
  if (screen === 'loading') found.push('loading: it is still loading, so the page was not checked');
  if (screen === 'signed-out') found.push('signed out: it shows the signed-out screen, so the page was not checked');
  if (screen === 'not-found' && !expectNotFound) found.push('not found: it shows the "page not found" screen, so the page was not checked');
  if (expectPath && path && path !== expectPath) found.push(`redirected: asked for ${expectPath}, ended on ${path}`);
  if (wanted && !shows) found.push(`other content: nothing here matches ${wanted}, so this is not what the address asks for`);
  if (!main) found.push('empty page: there is no main area');
  else if (!text) found.push('empty page: the main area has no text');
  return found;
}

/** A page listed as not checked must still show exactly the error screen it was listed for. */
export function notCheckedFindings(found) {
  return found.length === 1 && found[0].startsWith('error screen:')
    ? []
    : [`listed as not checked in open.mjs, but it no longer just shows its error screen (${found.join('; ') || 'it shows content'}): remove the entry`];
}

/** A target that lost its pages must not pass by having nothing to look at. */
export function missingPages(name, pages, missingRoutes) {
  if (!pages.length) throw new Error(`${name} has no pages to check: is the build complete?`);
  if (missingRoutes.length) throw new Error(`${name} has no exported page for ${missingRoutes.join(', ')}.`);
}

/** A listed finding that no longer happens is removed from the list, or it would hide the next one. */
export function staleEntries(open, address, found) {
  return open
    .filter((o) => o.address.test(address) && !found.some((f) => o.finding.test(f)))
    .map((o) => `listed in open.mjs but no longer found, remove the entry: ${o.finding}`);
}

export function languageFindings({ lang, dir }, locale) {
  const wanted = locale === 'ar' ? 'rtl' : 'ltr';
  return lang === locale && (dir || 'ltr') === wanted ? [] : [`language: the page is ${lang} ${dir}, asked for ${locale}`];
}

/** Green only when nothing was found, every page showed its content, and there was something to look at. */
export const exitCode = ({ failures, unshown, pages, skipped }) => (failures || unshown || !(pages + skipped) ? 1 : 0);

/** The last lines of a run, or of one part of it: what was looked at, and beside it what was not. */
export const summary = ({ pages, failures, known, skipped, unshown, unsure }) => [
  `${pages} pages showed their content and were checked, ${failures} findings, ${known} lines listed as open in open.mjs.`,
  `${skipped} pages listed as NOT checked, ${unshown} did not show their content.`,
  `axe could not decide ${unsure} elements (text over pictures or gradients, mostly); a person looks at those.`,
].join('\n');
