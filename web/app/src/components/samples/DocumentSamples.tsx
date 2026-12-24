'use client';

import { useEffect, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import { documents, type Documents } from '../../samples/samples';
import { Alert, Button, Card, Select } from '../../ui';
import practice from '../practice/Practice.module.css';
import styles from './Samples.module.css';

const KINDS = ['saudi', 'uae', 'receipt'] as const;
const QR = ['seller', 'vatNumber', 'time', 'total', 'vat'] as const;
// The documents give their margins to the printer only; on screen the same 14 mm goes above and below.
const onScreen = (html: string) => html.replace('</head>', '<style>@media screen{body{padding-block:14mm}}</style></head>');

const WIDTH = 720; // the least width of `.sheet`, where its text still has room
const HEIGHT = 960; // the height of `.sheet`

/** The document in a frame that runs nothing: styles cannot cross it. A narrow screen shows the whole page smaller, and at full size on request. */
function Sheet({ html, title }: { html: string; title: string }) {
  const t = useTranslations('demoDocuments');
  const place = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState(WIDTH);
  const [full, setFull] = useState(false);
  useEffect(() => {
    if (!place.current || typeof ResizeObserver === 'undefined') return;
    const watch = new ResizeObserver(([entry]) => setRoom(entry!.contentRect.width));
    watch.observe(place.current);
    return () => watch.disconnect();
  }, []);
  const narrow = room > 0 && room < WIDTH;
  const scale = narrow && !full ? room / WIDTH : null;
  return (
    <div ref={place} className={styles.fit}>
      {narrow ? (
        <div className={styles.size}>
          <Button variant="secondary" onClick={() => setFull(!full)}>{t(full ? 'fit' : 'fullSize')}</Button>
          {full ? <p className={practice.quiet}>{t('sideways')}</p> : null}
        </div>
      ) : null}
      <div dir="rtl" role="region" aria-label={title} tabIndex={0} className={styles.paper} style={scale ? { blockSize: `${HEIGHT * scale}px`, overflow: 'hidden' } : undefined}>
        <iframe sandbox="" srcDoc={onScreen(html)} title={title} className={styles.sheet} style={scale ? { transform: `scale(${scale})` } : undefined} />
      </div>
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
