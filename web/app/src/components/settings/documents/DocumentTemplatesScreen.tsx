'use client';

import { useEffect, useMemo, useState, useSyncExternalStore } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Button, Card, Checkbox, Select, Stack, TextField, VisuallyHidden } from '../../../ui';
import { canEditDocumentTemplates } from '../../../settings/documents/access';
import { createDocumentTemplatesController } from '../../../settings/documents/controller';
import {
  BUYER_SAMPLES,
  FOOTER_LOCALES,
  FOOTER_MAX,
  LOCKED_REGIONS,
  LOGO_PLACEMENTS,
  TEMPLATE_KINDS,
  createLatestBuyerVatCheck,
  footerLocaleOk,
  createFakeDocumentTemplatesPort,
  type BuyerSample,
  type BuyerVatCode,
  type DocumentTemplatesPort,
  type DocumentTemplatesSettings,
  type LogoPlacement,
  type TemplateKind,
} from '../../../settings/documents/port';
import { fixtureBlueprint } from '../../../blueprint/fixture';
import { plainText } from '../../../factory/text';
import { onlineDemo } from '../../../lib/live';
import { callerOf } from '../../../lib/session';
import { useSession } from '../../shell/SessionProvider';
import styles from './DocumentTemplatesScreen.module.css';

/** Settings > Document templates (WEB-009). The session decides who may edit; data comes from a fake port until the gateway exists. */
export function DocumentTemplatesScreen({ portFor }: { portFor?: (tenantId: string) => DocumentTemplatesPort }) {
  const { session } = useSession();
  const t = useTranslations('documents');
  const tenantId = session.status === 'ready' ? session.claims.tenantId : null;
  const allowed = session.status === 'ready' && canEditDocumentTemplates(fixtureBlueprint, callerOf(session.claims));
  // One port per workspace, and only for an administrator: a denied caller never gets a port to load or save with.
  const port = useMemo(() => (tenantId === null || !allowed ? null : (portFor ?? (() => createFakeDocumentTemplatesPort()))(tenantId)), [tenantId, allowed, portFor]);
  if (session.status !== 'ready' || tenantId === null) return null;
  if (!allowed || !port) {
    return (
      <section aria-labelledby="documents-title">
        <h1 id="documents-title">{t('title')}</h1>
        <Alert tone="info" title={t('noAccess.title')}>
          {t('noAccess.body')}
        </Alert>
      </section>
    );
  }
  // The key throws the editor's state away on a workspace switch.
  return <DocumentTemplatesEditor key={tenantId} port={port} initial={null} />;
}

export function DocumentTemplatesEditor({ port, initial, initialKind = 'tax_invoice' }: { port: DocumentTemplatesPort; initial: DocumentTemplatesSettings | null; initialKind?: TemplateKind }) {
  const t = useTranslations('documents');
  const tg = useTranslations('shell.group');
  const saved = onlineDemo() ? tg('notSaved') : t('saved'); // the online judge demo keeps nothing of it (WEB-062)
  const locale = useLocale();
  const [kind, setKind] = useState<TemplateKind>(initialKind);
  const [sample, setSample] = useState<BuyerSample>('valid');
  const [verdict, setVerdict] = useState<{ sample: BuyerSample; code: BuyerVatCode } | null>(null);
  const [checking, setChecking] = useState(false);
  // Timeout (TODO for the real adapter): a port call that never settles must end as `unavailable`; this fixture port always settles.
  const latestCheck = useMemo(() => createLatestBuyerVatCheck(port), [port]);
  const runCheck = async () => {
    const asked = sample;
    // The old verdict goes as soon as a new check starts; an answer that is not from the latest check is dropped.
    setVerdict(null);
    setChecking(true);
    const code = await latestCheck(asked);
    if (code === null) return;
    setVerdict({ sample: asked, code });
    setChecking(false);
  };
  // A verdict belongs to the buyer it was run for.
  const shown = verdict && verdict.sample === sample ? verdict.code : null;
  const ctrl = useMemo(() => createDocumentTemplatesController(port, initial), [port, initial]);
  useEffect(() => ctrl.attach(), [ctrl]);
  const { settings: cur, status, loaded } = useSyncExternalStore(ctrl.subscribe, ctrl.get, ctrl.get);
  const editable = loaded === 'ready';
  const filled = FOOTER_LOCALES.filter((l) => cur.footerText[l] !== '').length;
  const footerMixed = filled === 1;
  const regions = LOCKED_REGIONS[kind];
  const tenantFooter = plainText(cur.footerText[locale === 'ar' ? 'ar' : 'en'], FOOTER_MAX);

  return (
    <section aria-labelledby="documents-title" className={styles.page}>
      <header className={styles.title}>
        <h1 id="documents-title" className={styles.heading}>{t('title')}</h1>
        <p className={styles.muted}>{t('intro')}</p>
      </header>
      <nav aria-label={t('list')}>
        <ul className={styles.kinds}>
          {TEMPLATE_KINDS.map((k) => (
            <li key={k}>
              <button type="button" className={styles.kind} aria-current={k === kind ? 'true' : undefined} onClick={() => setKind(k)}>
                {t(`kinds.${k}`)}
              </button>
            </li>
          ))}
        </ul>
      </nav>
      <div className={styles.layout}>
        <div className={styles.controls}>
          <Card as="section" aria-label={t('settings')}>
            <Stack>
              <Select label={t('logo.label')} value={cur.logoPosition} disabled={!editable} onChange={(e) => ctrl.edit({ logoPosition: e.target.value as LogoPlacement })}>
                {LOGO_PLACEMENTS.map((p) => (
                  <option key={p} value={p}>
                    {t(`logo.${p}`)}
                  </option>
                ))}
              </Select>
              <Checkbox label={t('accent.label')} hint={t('accent.hint')} checked={cur.accentOnDocuments} disabled={!editable} onChange={(e) => ctrl.edit({ accentOnDocuments: e.target.checked })} />
              {FOOTER_LOCALES.map((l) => (
                <TextField
                  key={l}
                  label={t(`footer.label.${l}`)}
                  hint={t('footer.hint', { max: FOOTER_MAX })}
                  value={cur.footerText[l]}
                  dir={l === 'ar' ? 'rtl' : 'ltr'}
                  disabled={!editable}
                  maxLength={FOOTER_MAX}
                  onChange={(e) => ctrl.edit({ footerText: { ...cur.footerText, [l]: e.target.value } })}
                  error={footerLocaleOk(cur.footerText[l]) ? (footerMixed && cur.footerText[l] === '' ? t('footer.both') : undefined) : t('footer.invalid')}
                />
              ))}
            </Stack>
          </Card>
          <Card as="section" aria-labelledby="documents-locked">
            <Stack>
              <h2 id="documents-locked" className={styles.subTitle}>{t('locked.title')}</h2>
              <p className={styles.muted}>{t('locked.note')}</p>
              <ul className={styles.locked}>
                {regions.map((r) => (
                  <li key={r} data-locked-region={r}>
                    {t(`regions.${r}`)} <span className={styles.lock}>{t('locked.badge')}</span>
                  </li>
                ))}
              </ul>
            </Stack>
          </Card>
          {kind === 'tax_invoice' ? (
            <Card as="section" aria-labelledby="documents-buyer-vat">
              <Stack>
                <h2 id="documents-buyer-vat" className={styles.subTitle}>{t('buyerVat.title')}</h2>
                <p className={styles.muted}>{t(onlineDemo() ? 'buyerVat.demoNote' : 'buyerVat.note')}</p>
                <Select label={t('buyerVat.sample')} value={sample} onChange={(e) => setSample(e.target.value as BuyerSample)}>
                  {BUYER_SAMPLES.map((s) => (
                    <option key={s} value={s}>
                      {t(`buyerVat.samples.${s}`)}
                    </option>
                  ))}
                </Select>
                <div>
                  <Button onClick={() => void runCheck()} loading={checking}>
                    {t('buyerVat.run')}
                  </Button>
                </div>
                {/* One live region: the Alert carries its own role (status when passed, alert when failed). */}
                {shown ? (
                  <Alert tone={shown === 'ok' ? 'success' : 'danger'} title={shown === 'ok' ? t('buyerVat.passed') : t('buyerVat.failed')}>
                    {t(`buyerVat.result.${shown}`)}
                  </Alert>
                ) : null}
              </Stack>
            </Card>
          ) : null}
          <VisuallyHidden role="status">{status === 'saved' ? saved : ''}</VisuallyHidden>
          {loaded === 'loading' ? <Alert tone="info">{t('loading')}</Alert> : null}
          {loaded === 'failed' ? <Alert tone="danger"><span hidden data-page-state="error" />{t('loadFailed')}</Alert> : null}
          <div className={styles.actions}>
            <Button onClick={() => void ctrl.save()} loading={status === 'saving'} disabled={!editable || !ctrl.valid()}>
              {status === 'saving' ? t('saving') : t('save')}
            </Button>
          </div>
          <div aria-live="polite">
            {status === 'saved' ? <Alert tone={onlineDemo() ? 'info' : 'success'}>{saved}</Alert> : null}
            {status === 'forbidden' ? <Alert tone="danger">{t('errForbidden')}</Alert> : null}
            {status === 'invalid' ? <Alert tone="danger">{t('errInvalid')}</Alert> : null}
            {status === 'failed' ? <Alert tone="danger">{t('errFailed')}</Alert> : null}
          </div>
        </div>
        {/* Focusable because it scrolls on short screens (WCAG 2.1.1). */}
        <section aria-labelledby="documents-preview" className={styles.preview} tabIndex={0}>
          <h2 id="documents-preview" className={styles.subTitle}>{t('preview.title')}</h2>
          <p className={styles.muted}>{t('preview.note')}</p>
          <div className={styles.paper} data-accent={cur.accentOnDocuments && kind !== 'tax_invoice' ? 'on' : 'off'} role="group" aria-label={t(`kinds.${kind}`)}>
            {regions.map((r) => (
              <div key={r} data-locked-region={r} className={r === 'header' ? styles.header : r === 'lines' ? styles.lines : styles.region}>
                {r === 'header' ? (
                  <div className={styles.logoRow} data-placement={cur.logoPosition}>
                    <span className={styles.logo}>{t('preview.logo')}</span>
                  </div>
                ) : null}
                <strong className={styles.regionName}>{t(`regions.${r}`)}</strong>
                <span>{t(`preview.sample.${r}`)}</span>
                {r === 'footer' && tenantFooter ? <span className={styles.footerText}>{tenantFooter}</span> : null}
              </div>
            ))}
          </div>
          {cur.accentOnDocuments && kind === 'tax_invoice' ? <p className={styles.muted}>{t('preview.accentLocked')}</p> : null}
        </section>
      </div>
    </section>
  );
}
