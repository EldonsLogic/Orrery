'use client';

import { useEffect, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import { documents, type Documents } from '../../samples/samples';
import { Alert, Card, Select } from '../../ui';
import practice from '../practice/Practice.module.css';
import styles from './Samples.module.css';

const KINDS = ['saudi', 'uae', 'receipt'] as const;
const QR = ['seller', 'vatNumber', 'time', 'total', 'vat'] as const;
// The paper in CSS pixels: an A4 sheet's width, and the height these one-line examples need.
const WIDTH = 794;
const HEIGHT = 960;

/** The document in a frame that runs nothing: its styles cannot reach this page, and this page's cannot reach it. */
function Sheet({ html, title }: { html: string; title: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(1);
  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const watch = new ResizeObserver(() => setScale(Math.min(1, el.clientWidth / WIDTH || 1)));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  return (
    <div ref={box} dir="ltr" className={styles.paper} style={{ blockSize: HEIGHT * scale }}>
      <iframe sandbox="" srcDoc={html} title={title} className={styles.sheet} style={{ blockSize: HEIGHT, transform: `scale(${scale})` }} />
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
