import type { Locale } from '../../../i18n';
import type { TrustCopy } from '../../../site/resources';
import type { SitePage } from '../../../site/pages';
import { breadcrumbLd } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { Icon } from '../Icon';
import { JsonLd } from '../JsonLd';
import { ContentIcon } from '../ContentIcon';
import { Reveal } from '../Reveal';
import { Rich } from '../page/Rich';
import { CtaBand, Faq, SectionHead, faqLd } from '../page/Sections';
import { StatusMark, type MarkState } from '../page/StatusMark';
import { ResHero } from './parts';

const MARK: Record<'designed' | 'building' | 'later', MarkState> = { designed: 'solid', building: 'half', later: 'outline' };

export function TrustView({ locale, page, copy }: { locale: Locale; page: SitePage; copy: TrustCopy }) {
  const r = getT(locale, 'resKit');
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <JsonLd data={faqLd(copy.faq)} />
      <ResHero locale={locale} page={page} h1={copy.h1} answer={copy.answer} reviewed={copy.reviewed} />
      <section className="s-section" aria-labelledby="tr-status">
        <div className="s-container s-res-col">
          <Reveal className="s-note">
            <h2 className="s-h3" id="tr-status">{copy.status.title}</h2>
            <p><Rich text={copy.status.body} /></p>
          </Reveal>
        </div>
      </section>
      <section className="s-section s-section-band" aria-labelledby="tr-controls">
        <div className="s-container">
          <SectionHead id="tr-controls" title={copy.controls.title} />
          <ul className="s-tiles">
            {copy.controls.items.map((c, i) => (
              <Reveal as="li" key={c.title} className="s-tile" delay={(i % 3) * 70}>
                <span className="s-tile-icon"><ContentIcon name={c.icon} /></span>
                <h3 className="s-h3">{c.title}</h3>
                <p><Rich text={c.body} /></p>
                <p className="s-res-state"><StatusMark state={MARK[c.state]} className="s-res-mark" /><span>{copy.stateLabels[c.state]}</span></p>
              </Reveal>
            ))}
          </ul>
          <p className="s-res-note">{r('stateKey')}</p>
        </div>
      </section>
      <section className="s-section" aria-labelledby="tr-ai">
        <div className="s-container s-res-col">
          <SectionHead id="tr-ai" title={copy.aiRules.title} />
          <ul className="s-controls">
            {copy.aiRules.items.map((x) => (
              <li key={x} className="s-control"><StatusMark state="solid" className="s-control-mark" /><p><Rich text={x} /></p></li>
            ))}
          </ul>
        </div>
      </section>
      <section className="s-section s-section-band" aria-labelledby="tr-not">
        <div className="s-container s-res-col">
          <SectionHead id="tr-not" title={copy.notClaimed.title} />
          <ul className="s-res-list">{copy.notClaimed.items.map((x) => <li key={x}><Rich text={x} /></li>)}</ul>
        </div>
      </section>
      <section className="s-section" aria-labelledby="tr-report">
        <div className="s-container s-res-col">
          <SectionHead id="tr-report" title={copy.report.title} />
          <p className="s-res-body"><Icon name="contact" className="s-res-inline-icon" /> <Rich text={copy.report.body} /></p>
        </div>
      </section>
      <Faq locale={locale} items={copy.faq} />
      <CtaBand locale={locale} />
    </main>
  );
}
