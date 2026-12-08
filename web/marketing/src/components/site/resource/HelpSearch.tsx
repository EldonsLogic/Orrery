'use client';
// Help centre articles with a search filter. Every article is in the server-rendered HTML (works without
// JavaScript); typing hides the ones that do not match. Matching folds Arabic letter variants (site/help-search).
import Link from 'next/link';
import { Search, X } from 'lucide-react';
import { useId, useMemo, useState } from 'react';
import { matchesQuery } from '../../../site/help-search';
import { stripRich } from '../../../site/rich';
import { Icon } from '../Icon';
import { Rich } from '../page/Rich';

export interface HelpArticle { q: string; a: string; link?: { href: string; label: string } }
export interface HelpTopic { id: string; title: string; articles: HelpArticle[] }
export interface HelpLabels { searchLabel: string; searchPlaceholder: string; clear: string; results: string; noResults: string }

export function HelpSearch({ topics, labels }: { topics: HelpTopic[]; labels: HelpLabels }) {
  const [query, setQuery] = useState('');
  const inputId = useId();
  const shown = useMemo(
    () => topics.map((t) => ({ ...t, articles: t.articles.filter((a) => matchesQuery(`${t.title} ${a.q} ${a.a}`, query)) }))
      .filter((t) => t.articles.length > 0),
    [topics, query],
  );
  const count = shown.reduce((n, t) => n + t.articles.length, 0);
  const searching = query.trim() !== '';
  return (
    <>
      <div className="s-help-search" role="search">
        <label htmlFor={inputId} className="s-sr">{labels.searchLabel}</label>
        <Search className="s-help-search-icon" aria-hidden="true" focusable="false" strokeWidth={1.75} />
        <input
          id={inputId} type="search" className="s-help-input" value={query} autoComplete="off" spellCheck={false}
          placeholder={labels.searchPlaceholder} onChange={(e) => setQuery(e.target.value)}
        />
        {searching && (
          <button type="button" className="s-help-clear" onClick={() => setQuery('')} aria-label={labels.clear}>
            <X aria-hidden="true" focusable="false" strokeWidth={1.75} />
          </button>
        )}
      </div>
      <p className="s-help-count" aria-live="polite">{searching ? `${labels.results}: ${count}` : ''}</p>
      {count === 0 && <p className="s-note s-help-empty">{labels.noResults}</p>}
      {shown.map((t) => (
        <section key={t.id} className="s-help-topic" aria-labelledby={`help-${t.id}`}>
          <h2 className="s-h3" id={`help-${t.id}`}>{t.title}</h2>
          <div className="s-faq">
            {t.articles.map((a) => (
              <details key={stripRich(a.q)} className="s-faq-item" open={searching || undefined}>
                <summary><span><Rich text={a.q} /></span><Icon name="chevron" className="s-faq-chev" /></summary>
                <p>
                  <Rich text={a.a} />
                  {a.link && <><br /><Link className="s-help-link" href={a.link.href}>{a.link.label}<Icon name="arrow" className="s-help-arrow s-flip" /></Link></>}
                </p>
              </details>
            ))}
          </div>
        </section>
      ))}
    </>
  );
}
