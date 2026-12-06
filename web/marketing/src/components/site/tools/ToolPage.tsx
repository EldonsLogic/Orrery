import Link from 'next/link';
import type { Locale } from '../../../i18n';
import { pageById, type SitePage } from '../../../site/pages';
import { breadcrumbLd, pathFor } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { CHECKED_ON, EINVOICE, EOSB, VAT, ZAKAT, type Source } from '../../../site/tools/rules';
import { TOOL_KEYS, TOOL_PATHS, toolsCopy, type CommonCopy, type ToolKey, type ToolsCopy } from '../../../site/tools/copy';
import { Breadcrumbs } from '../Breadcrumbs';
import { Icon } from '../Icon';
import { JsonLd } from '../JsonLd';
import { Reveal } from '../Reveal';
import { CtaBand, Faq, faqLd, SectionHead } from '../page/Sections';
import { EosbWidget, ReadinessWidget, VatWidget, ZakatWidget } from './ToolWidgets';

interface RuleRow { label: string; value: string; source: Source }
const pct = (bp: number) => `${bp / 100}%`;

function rulesFor(key: ToolKey, c: ToolsCopy): RuleRow[] {
  switch (key) {
    case 'vat':
      return [
        { label: c.vat.ruleRows.SA, value: pct(VAT.SA.rateBp), source: VAT.SA.source },
        { label: c.vat.ruleRows.AE, value: pct(VAT.AE.rateBp), source: VAT.AE.source },
        { label: c.vat.ruleRows.rounding, value: c.vat.ruleRows.roundingValue, source: { ref: '', url: '', confidence: 'assumption', checkedOn: CHECKED_ON } },
      ];
    case 'eosb': {
      const r = c.eosb.ruleRows;
      const assumption: Source = { ref: '', url: '', confidence: 'assumption', checkedOn: CHECKED_ON };
      return [
        { label: r.AE1, value: r.values.AE1, source: EOSB.AE.source }, { label: r.AE2, value: r.values.AE2, source: EOSB.AE.source },
        { label: r.AE3, value: r.values.AE3, source: EOSB.AE.source }, { label: r.AE4, value: r.values.AE4, source: EOSB.AE.source },
        { label: r.daily, value: r.dailyValue, source: EOSB.AE.dailySource }, { label: r.partial, value: r.partialValue, source: assumption },
        { label: r.SA1, value: r.values.SA1, source: EOSB.SA.source }, { label: r.SA2, value: r.values.SA2, source: EOSB.SA.source },
      ];
    }
    case 'zakat': {
      const r = c.zakat.ruleRows;
      return [
        { label: r.rate, value: r.rateValue, source: ZAKAT.source }, { label: r.owners, value: r.ownersValue, source: ZAKAT.source },
        { label: r.layout, value: r.layoutValue, source: ZAKAT.baseModel },
      ];
    }
    case 'readiness': {
      const r = c.readiness.ruleRows;
      return [
        { label: r.SA1, value: r.values.SA1, source: EINVOICE.SA.source }, { label: r.SA2, value: r.values.SA2, source: EINVOICE.SA.source },
        { label: r.AE1, value: r.values.AE1, source: EINVOICE.AE.source }, { label: r.AE2, value: r.values.AE2, source: EINVOICE.AE.source },
        { label: r.EG, value: r.values.EG, source: EINVOICE.EG.source }, { label: r.QA, value: r.values.QA, source: EINVOICE.QA.source },
      ];
    }
  }
}

export function SignOff({ common }: { common: CommonCopy }) {
  return (
    <aside className="t-signoff" aria-labelledby="t-signoff-title">
      <Icon name="rules" className="t-signoff-icon" />
      <div>
        <h2 className="t-signoff-title" id="t-signoff-title">{common.signoffTitle}</h2>
        <p>{common.signoffBody}</p>
      </div>
    </aside>
  );
}

function RulesTable({ rows, common, locale }: { rows: RuleRow[]; common: CommonCopy; locale: Locale }) {
  const date = new Intl.DateTimeFormat(locale === 'ar' ? 'ar-u-nu-latn-ca-gregory' : 'en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
  return (
    <section className="s-section" aria-labelledby="t-rules">
      <div className="s-container">
        <SectionHead id="t-rules" title={common.rulesTitle} lede={common.rulesLede} />
        <div className="t-scroll" role="region" aria-labelledby="t-rules" tabIndex={0}>
          <table className="s-table t-rules">
            <thead><tr><th scope="col">{common.ruleCol}</th><th scope="col">{common.valueCol}</th><th scope="col">{common.sourceCol}</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.label}>
                  <th scope="row">{r.label}</th>
                  <td>{r.value}</td>
                  <td>
                    {r.source.url ? <a href={r.source.url} rel="noopener noreferrer" lang="en" dir="ltr">{r.source.ref}</a> : null}
                    <span className="t-conf" data-level={r.source.confidence}>{common.confidence[r.source.confidence]}</span>
                    <span className="t-checked">{common.checkedOn} <span>{date.format(new Date(`${r.source.checkedOn}T00:00:00Z`))}</span></span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}

function Widget({ k, c, locale }: { k: ToolKey; c: ToolsCopy; locale: Locale }) {
  if (k === 'vat') return <VatWidget copy={c.vat} common={c.common} />;
  if (k === 'eosb') return <EosbWidget copy={c.eosb} common={c.common} />;
  if (k === 'zakat') return <ZakatWidget copy={c.zakat} common={c.common} />;
  return <ReadinessWidget copy={c.readiness} common={c.common} locale={locale} />;
}

const toolPath = (k: ToolKey) => Object.entries(TOOL_PATHS).find(([, v]) => v === k)![0];

export function ToolPage({ locale, page }: { locale: Locale; page: SitePage }) {
  const c = toolsCopy(locale);
  const k = TOOL_PATHS[page.path];
  const copy = c[k];
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <JsonLd data={faqLd(copy.faq)} />
      <section className="s-hero">
        <div className="s-container">
          <Breadcrumbs locale={locale} page={page} />
          <Reveal className="s-hero-body">
            <span className="s-hero-icon"><Icon name={page.icon} /></span>
            <p className="s-eyebrow">{c.common.eyebrow}</p>
            <h1 className="s-h1">{copy.h1}</h1>
            <p className="s-lede">{copy.answer}</p>
          </Reveal>
        </div>
      </section>
      <section className="s-section">
        <div className="s-container t-stack">
          <SignOff common={c.common} />
          <Widget k={k} c={c} locale={locale} />
          <p className="t-hint">{c.common.privacy}</p>
        </div>
      </section>
      <section className="s-section s-section-band" aria-labelledby="t-notmodelled">
        <div className="s-container s-narrow">
          <SectionHead id="t-notmodelled" title={c.common.notModelledTitle} />
          <ul className="t-list">{copy.notModelled.map((n) => <li key={n}>{n}</li>)}</ul>
        </div>
      </section>
      <RulesTable rows={rulesFor(k, c)} common={c.common} locale={locale} />
      <Faq locale={locale} items={copy.faq} />
      <section className="s-section" aria-labelledby="t-more">
        <div className="s-container">
          <SectionHead id="t-more" title={c.common.moreTools} />
          <ToolCards locale={locale} c={c} except={k} />
        </div>
      </section>
      <CtaBand locale={locale} />
    </main>
  );
}

export function ToolCards({ locale, c, except }: { locale: Locale; c: ToolsCopy; except?: ToolKey }) {
  const pages = getT(locale, 'pages');
  return (
    <ul className="s-cards t-cards">
      {TOOL_KEYS.filter((k) => k !== except).map((k) => {
        const p = pageById(toolPath(k).replaceAll('/', '-'))!;
        return (
          <li key={k}>
            <Link className="s-link-card" href={pathFor(locale, p.path)}>
              <span className="s-link-card-icon"><Icon name={p.icon} /></span>
              <span className="s-link-card-title">{pages(`${p.id}.title`)}</span>
              <span className="s-link-card-desc">{pages(`${p.id}.description`)}</span>
              <span className="t-open">{c.common.openTool}<Icon name="arrow" className="t-arrow" /></span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

export function ToolsHub({ locale, page }: { locale: Locale; page: SitePage }) {
  const c = toolsCopy(locale);
  const pages = getT(locale, 'pages');
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <section className="s-hero">
        <div className="s-container">
          <Breadcrumbs locale={locale} page={page} />
          <Reveal className="s-hero-body">
            <span className="s-hero-icon"><Icon name={page.icon} /></span>
            <h1 className="s-h1">{pages(`${page.id}.title`)}</h1>
            <p className="s-lede">{c.hub.lede}</p>
          </Reveal>
        </div>
      </section>
      <section className="s-section">
        <div className="s-container t-stack">
          <SignOff common={c.common} />
          <SectionHead id="t-list" title={c.hub.listTitle} />
          <ToolCards locale={locale} c={c} />
          <p className="t-hint">{c.common.askSesh}</p>
        </div>
      </section>
      <CtaBand locale={locale} />
    </main>
  );
}
