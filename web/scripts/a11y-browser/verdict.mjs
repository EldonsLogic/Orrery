// QA-014: the judgements of the pass that need no browser.

/** A screen that was not the page asked for must never count as "0 findings". `state` is what qa014.screen() saw. */
export function screenFindings({ main, text, screen, thrown }, { expectNotFound = false } = {}) {
  const found = thrown.map((error) => `crashed: ${error}`);
  if (screen === 'error') found.push('crashed: it shows the error screen');
  if (screen === 'not-found' && !expectNotFound) found.push('not found: it shows the "page not found" screen, so the page was not checked');
  if (!main) found.push('empty page: there is no main area');
  else if (!text) found.push('empty page: the main area has no text');
  return found;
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
