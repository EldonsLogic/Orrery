'use client';

import { useState } from 'react';
import { useTranslations } from 'next-intl';
import { messages } from '../../i18n';
import { documents, type Documents } from '../../samples/samples';
import { Alert, Card, Select } from '../../ui';
import practice from '../practice/Practice.module.css';
import styles from './Samples.module.css';

const KINDS = ['saudi', 'uae', 'receipt'] as const;
const QR = ['seller', 'vatNumber', 'time', 'total', 'vat'] as const;
// Each document says twice that it is an example, on screen and in print: at the top of its page and again at its QR code,
// or at its total where there is none, so a picture cut to the invoice still says so. Added here, never by the renderer.
// Both languages, whatever the page's language; start-aligned, where a narrow screen opens; black, so it holds in greyscale.
const band = (size: string) =>
  `<div class="sample-band${size}" role="note"><p lang="ar" dir="rtl">${messages.ar.demoDocuments.band}</p><p lang="en" dir="ltr">${messages.en.demoDocuments.band}</p></div>`;
const BAND_CSS =
  '.sample-band{display:flex;flex-direction:column;align-items:flex-start;margin:0 0 4mm;padding:2mm 4mm;border:1mm solid;font-size:13pt;font-weight:700}.sample-band p{margin:0}.sample-band.short{margin:1.5mm 0 0;padding:1mm 2mm;border-width:.6mm;font-size:9pt}';
// The documents give their margins to the printer only; on screen 8 mm goes above and below.
const onScreen = (html: string) => {
  const page = html
    .replace('</head>', `<style>${BAND_CSS}@media screen{body{padding-block:8mm}}</style></head>`)
    .replace(/<div class="document-page"[^>]*>/, (tag) => tag + band(''));
  return page.includes('<div class="qr-caption')
    ? page.replace('<div class="qr-caption', (caption) => band(' short') + caption)
    : page.replace(/<table class="totals-table">[\s\S]*?<\/table>/, (total) => total + band(' short'));
};

/** The document at its own size in a frame that runs nothing: styles cannot cross it. A narrow screen scrolls it sideways. */
function Sheet({ html, title }: { html: string; title: string }) {
  return (
    <div dir="rtl" role="region" aria-label={title} tabIndex={0} className={styles.paper}>
      <iframe sandbox="" srcDoc={onScreen(html)} title={title} className={styles.sheet} />
    </div>
  );
}

/** Tax invoice and receipt as the product's document code draws them (WEB-062): made-up parties, the datasets' amounts. */
export function DocumentSamples({ data = documents }: { data?: Documents | null }) {
  const t = useTranslations('demoDocuments');
  const [kind, setKind] = useState<(typeof KINDS)[number]>('saudi');
  const paper = data?.[kind];
  const shown = KINDS.filter((k) => data?.[k]);
  return (
    <div className={practice.page}>
      <header className={practice.head}>
        <h1 className={practice.title}>{t('title')}</h1>
        <p className={practice.intro}>{t('intro')}</p>
      </header>
      {paper ? (
        <>
          <Select label={t('choose')} className={styles.choose} value={kind} onChange={(e) => setKind(e.target.value as (typeof KINDS)[number])}>
            {shown.map((k) => (
              <option key={k} value={k}>
                {t(k)}
              </option>
            ))}
          </Select>
          <p className={practice.note}>{t('note')}</p>
          <div className={styles.withQr}>
            <Sheet key={kind} html={paper.html} title={t('frame', { name: t(kind) })} />
            {paper.qr ? (
              <Card as="section" className={practice.stack} aria-labelledby="qr-title">
                <h2 id="qr-title" className={practice.subheading}>
                  {t('qrTitle')}
                </h2>
                <dl className={styles.pairs}>
                  {QR.map((k) => (
                    <div key={k}>
                      <dt>{t(k)}</dt>
                      <dd>
                        <bdi>{paper.qr![k]}</bdi>
                      </dd>
                    </div>
                  ))}
                </dl>
                <p className={practice.quiet}>{t('qrNote')}</p>
              </Card>
            ) : null}
          </div>
        </>
      ) : (
        <Alert tone="warning" title={t('unreadable')} />
      )}
    </div>
  );
}
