'use client';

import { useState } from 'react';
import { useTranslations } from 'next-intl';
import { documents, type Documents } from '../../samples/samples';
import { Alert, Card, Select } from '../../ui';
import practice from '../practice/Practice.module.css';
import styles from './Samples.module.css';

const KINDS = ['saudi', 'uae', 'receipt'] as const;
const QR = ['seller', 'vatNumber', 'time', 'total', 'vat'] as const;
// The documents give their margins to the printer only; on screen the same 14 mm goes above and below.
const onScreen = (html: string) => html.replace('</head>', '<style>@media screen{body{padding-block:14mm}}</style></head>');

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
  return (
    <div className={practice.page}>
      <header className={practice.head}>
        <h1 className={practice.title}>{t('title')}</h1>
        <p className={practice.intro}>{t('intro')}</p>
      </header>
      {paper ? (
        <>
          <Select label={t('choose')} className={styles.choose} value={kind} onChange={(e) => setKind(e.target.value as (typeof KINDS)[number])}>
            {KINDS.map((k) => (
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
