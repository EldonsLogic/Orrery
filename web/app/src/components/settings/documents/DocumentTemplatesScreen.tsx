'use client';

import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Button, Card, Checkbox, Select, Stack, TextField, VisuallyHidden } from '../../../ui';
import { canEditDocumentTemplates } from '../../../settings/documents/access';
import { createDocumentTemplatesController } from '../../../settings/documents/controller';
import { shownFooter } from '../../../settings/documents/footer';
import { createHttpDocumentTemplatesPort } from '../../../settings/documents/httpPort';
import {
  FOOTER_LOCALES,
  FOOTER_MAX,
  LOCKED_REGIONS,
  LOGO_PLACEMENTS,
  SAVE_REFUSALS,
  TEMPLATE_KINDS,
  createLatestBuyerVatCheck,
  footerLocaleOk,
  createFakeDocumentTemplatesPort,
  isPrintable,
  type BuyerVatCode,
  type DocumentTemplatesPort,
  type SavedTemplates,
  type LogoPlacement,
  type TemplateKind,
} from '../../../settings/documents/port';
import { fixtureBlueprint } from '../../../blueprint/fixture';
import { onlineDemo } from '../../../lib/live';
import { identityOf, liveDataEnabled } from '../../../lib/liveData';
import { callerOf, type SessionClaims } from '../../../lib/session';
import { useSession } from '../../shell/SessionProvider';
import styles from './DocumentTemplatesScreen.module.css';

type PortFor = (claims: SessionClaims) => DocumentTemplatesPort;
/** Made-up settings unless the build turns live data on (contracts/document-templates.md). */
const defaultPort: PortFor = (claims) =>
  liveDataEnabled() ? createHttpDocumentTemplatesPort() : createFakeDocumentTemplatesPort(undefined, canEditDocumentTemplates(fixtureBlueprint, callerOf(claims)));

/** Settings > Document templates (WEB-009). Every member of the company sees them; the port says who may change them. */
export function DocumentTemplatesScreen({ portFor = defaultPort }: { portFor?: PortFor }) {
  const { session } = useSession();
  // The key throws the port and the editor's state away when the workspace, the person or the roles change.
  return session.status === 'ready' ? <Page key={identityOf(session.claims)} claims={session.claims} portFor={portFor} /> : null;
}

function Page({ claims, portFor }: { claims: SessionClaims; portFor: PortFor }) {
  const [port] = useState(() => portFor(claims));
  return <DocumentTemplatesEditor port={port} initial={null} />;
}

export function DocumentTemplatesEditor({ port, initial, initialKind = 'tax_invoice' }: { port: DocumentTemplatesPort; initial: SavedTemplates | null; initialKind?: TemplateKind }) {
  const t = useTranslations('documents');
  const tg = useTranslations('shell.group');
  const demo = onlineDemo(); // the online judge demo keeps nothing and checks no invoice (WEB-062)
  const saved = demo ? tg('notSaved') : t('saved');
  const locale = useLocale();
  const [kind, setKind] = useState<TemplateKind>(initialKind);
  const [invoiceId, setInvoiceId] = useState<string>(port.samples?.[0] ?? '');
  const [verdict, setVerdict] = useState<{ invoiceId: string; code: BuyerVatCode } | null>(null);
  const [checking, setChecking] = useState(false);
  const latestCheck = useMemo(() => createLatestBuyerVatCheck(port), [port]);
  const runCheck = async () => {
    const asked = invoiceId;
    // The old verdict goes as soon as a new check starts; an answer that is not from the latest check is dropped.
    setVerdict(null);
    setChecking(true);
    const code = await latestCheck(asked.trim());
    if (code === null) return;
    setVerdict({ invoiceId: asked, code });
    setChecking(false);
  };
  // A verdict belongs to the invoice it was run for.
  const shown = verdict && verdict.invoiceId === invoiceId ? verdict.code : null;
  const ctrl = useMemo(() => createDocumentTemplatesController(port, initial), [port, initial]);
  useEffect(() => ctrl.attach(), [ctrl]);
  const { settings: cur, status, loaded, mayChange } = useSyncExternalStore(ctrl.subscribe, ctrl.get, ctrl.get);
  const editable = loaded === 'ready' && mayChange;
  const refusal = SAVE_REFUSALS.find((code) => code === status);
  // Two buttons go away when they are used: the focus goes on from there, not to the page (WCAG 2.4.3).
  const title = useRef<HTMLHeadingElement>(null);
  const logoSwitch = useRef<HTMLInputElement>(null);
  const filled = FOOTER_LOCALES.filter((l) => cur.footerText[l] !== '').length;
  const footerMixed = filled === 1;
  const regions = LOCKED_REGIONS[kind];
  const tenantFooter = shownFooter(cur.footerText[locale === 'ar' ? 'ar' : 'en']);

  return (
    <section aria-labelledby="documents-title" className={styles.page}>
      <header className={styles.title}>
        <h1 id="documents-title" ref={title} tabIndex={-1} className={styles.heading}>{t('title')}</h1>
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
              <Checkbox ref={logoSwitch} label={t('logo.show')} checked={cur.showLogo} disabled={!editable} onChange={(e) => ctrl.edit({ showLogo: e.target.checked })} />
              {cur.logoAssetId !== null && editable ? (
                <div>
                  <p className={styles.muted}>{t('logo.own')}</p>
                  <Button variant="secondary" size="sm" onClick={() => { logoSwitch.current?.focus(); ctrl.edit({ logoAssetId: null }); }}>
                    {t('logo.useBranding')}
                  </Button>
                </div>
              ) : null}
              <Select label={t('logo.label')} value={cur.logoPosition} disabled={!editable || !cur.showLogo} onChange={(e) => ctrl.edit({ logoPosition: e.target.value as LogoPlacement })}>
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
                  onChange={(e) => ctrl.edit({ footerText: { ...cur.footerText, [l]: e.target.value } })}
                  error={!editable ? undefined : !footerLocaleOk(cur.footerText[l]) ? t('footer.invalid') : footerMixed && cur.footerText[l] === '' ? t('footer.both') : undefined}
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
                <p className={styles.muted}>{t(demo ? 'buyerVat.demoNote' : 'buyerVat.note')}</p>
                {port.samples ? (
                  <Select label={t('buyerVat.sample')} value={invoiceId} onChange={(e) => setInvoiceId(e.target.value)}>
                    {port.samples.map((s) => (
                      <option key={s} value={s}>
                        {t(`buyerVat.samples.${s}`)}
                      </option>
                    ))}
                  </Select>
                ) : (
                  <TextField label={t('buyerVat.invoice')} hint={t('buyerVat.invoiceHint')} dir="ltr" maxLength={140} value={invoiceId} onChange={(e) => setInvoiceId(e.target.value)} />
                )}
                <div>
                  <Button onClick={() => void runCheck()} loading={checking} disabled={invoiceId.trim() === ''}>
                    {t('buyerVat.run')}
                  </Button>
                </div>
                {/* One live region: the Alert carries its own role (status when passed, alert when failed). */}
                {shown ? (
                  <Alert tone={demo ? 'info' : isPrintable(shown) ? 'success' : 'danger'} title={t(demo ? 'buyerVat.demoAnswer' : isPrintable(shown) ? 'buyerVat.passed' : 'buyerVat.failed')}>
                    {t(`buyerVat.result.${shown}`)}
                  </Alert>
                ) : null}
              </Stack>
            </Card>
          ) : null}
          <VisuallyHidden role="status">{status === 'saved' ? saved : ''}</VisuallyHidden>
          {loaded === 'loading' ? <Alert tone="info"><span hidden data-page-state="loading" />{t('loading')}</Alert> : null}
          {loaded === 'failed' ? <Alert tone="danger"><span hidden data-page-state="error" />{t('loadFailed')}</Alert> : null}
          {loaded === 'session' ? <Alert tone="danger"><span hidden data-page-state="signed-out" />{t('errors.session')}</Alert> : null}
          {loaded === 'ready' && !mayChange ? (
            <Alert tone="info" title={t('readOnly.title')}>
              {t('readOnly.body')}
            </Alert>
          ) : (
            <div className={styles.actions}>
              <Button onClick={() => void ctrl.save()} loading={status === 'saving'} disabled={!editable || !ctrl.valid()}>
                {status === 'saving' ? t('saving') : t('save')}
              </Button>
            </div>
          )}
          <div aria-live="polite">
            {status === 'saved' ? <Alert tone={demo ? 'info' : 'success'}>{saved}</Alert> : null}
            {refusal ? <Alert tone="danger">{t(`errors.${refusal}`)}</Alert> : null}
          </div>
          {status === 'conflict' ? (
            <div>
              <Button variant="secondary" onClick={() => { title.current?.focus(); ctrl.reload(); }}>{t('loadNewest')}</Button>
            </div>
          ) : null}
        </div>
        {/* Focusable because it scrolls on short screens (WCAG 2.1.1). */}
        <section aria-labelledby="documents-preview" className={styles.preview} tabIndex={0}>
          <h2 id="documents-preview" className={styles.subTitle}>{t('preview.title')}</h2>
          <p className={styles.muted}>{t('preview.note')}</p>
          <div className={styles.paper} data-accent={cur.accentOnDocuments && kind !== 'tax_invoice' ? 'on' : 'off'} role="group" aria-label={t(`kinds.${kind}`)}>
            {regions.map((r) => (
              <div key={r} data-locked-region={r} className={r === 'header' ? styles.header : r === 'lines' ? styles.lines : styles.region}>
                {r === 'header' && cur.showLogo ? (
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
