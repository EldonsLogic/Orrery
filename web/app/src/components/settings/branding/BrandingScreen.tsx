'use client';

import { useEffect, useId, useMemo, useSyncExternalStore, type CSSProperties } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Badge, Button, Card, Icon, TextField, VisuallyHidden } from '../../../ui';
import { canEditBranding } from '../../../settings/branding/access';
import { DEFAULT_PRIMARY, derive, normHex, rawPairs, type Pair, type Theme } from '../../../settings/branding/colour';
import { createBrandingController } from '../../../settings/branding/controller';
import { createFakeBrandingPort, type BrandingPort, type BrandingSettings } from '../../../settings/branding/port';
import { FAVICON_WARNING_KEY, faviconPlan } from '../../../settings/branding/favicon';
import { fixtureBlueprint } from '../../../blueprint/fixture';
import { pick } from '../../../blueprint/format';
import { plainText } from '../../../factory/text';
import { cx } from '../../../ui/cx';
import button from '../../../ui/Button.module.css';
import { onlineDemo } from '../../../lib/live';
import { callerOf } from '../../../lib/session';
import { useSession } from '../../shell/SessionProvider';
import styles from './BrandingScreen.module.css';

type Translate = (key: string, values?: Record<string, string | number>) => string;

/** The tab icon tile reads only the light primary and its label (one icon for both themes). */
const tileVars = (theme: Theme) =>
  ({ '--color-primary': theme.vars['--color-primary'], '--color-primary-label': theme.vars['--color-primary-label'] }) as CSSProperties;

/** Settings > Branding (WEB-007). The session decides who may edit; the data comes from a fake port until the gateway exists. */
export function BrandingScreen({ portFor }: { portFor?: (tenantId: string) => BrandingPort }) {
  const { session } = useSession();
  const t = useTranslations('branding');
  const locale = useLocale();
  const tenantId = session.status === 'ready' ? session.claims.tenantId : null;
  // One port per workspace: nothing loaded or saved for one tenant can reach another.
  const port = useMemo(() => (tenantId === null ? null : (portFor ?? (() => createFakeBrandingPort()))(tenantId)), [tenantId, portFor]);
  if (session.status !== 'ready' || !port || tenantId === null) return null;
  if (!canEditBranding(fixtureBlueprint, callerOf(session.claims))) {
    return (
      <section aria-labelledby="branding-title" className={styles.page}>
        <h1 id="branding-title" className={styles.title}>{t('title')}</h1>
        <Alert tone="info" title={t('noAccess.title')}>
          <span hidden data-page-state="error" />
          {t('noAccess.body')}
        </Alert>
      </section>
    );
  }
  // The key throws the editor's state away on a workspace switch.
  // The tab icon letter comes from the workspace name, never the person's name. The online demo shows a sample company.
  const workspaceName = onlineDemo() ? pick(fixtureBlueprint.company.tradeName, locale, '') : (session.memberships.find((m) => m.tenantId === tenantId)?.name ?? '');
  return <BrandingEditor key={tenantId} port={port} initial={null} workspaceName={workspaceName} />;
}

export function BrandingEditor({ port, initial, workspaceName = '' }: { port: BrandingPort; initial: BrandingSettings | null; workspaceName?: string }) {
  const t = useTranslations('branding');
  const tg = useTranslations('shell.group');
  const saved = onlineDemo() ? tg('notSaved') : t('saved'); // the online judge demo keeps nothing of it (WEB-062)
  const tr = t as unknown as Translate;
  const locale = useLocale();
  const nf = useMemo(() => new Intl.NumberFormat(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 }), [locale]);
  const ctrl = useMemo(() => createBrandingController(port, initial), [port, initial]);
  useEffect(() => ctrl.attach(), [ctrl]);
  const { text, logo, logoError, status, loaded } = useSyncExternalStore(ctrl.subscribe, ctrl.get, ctrl.get);
  const logoId = useId();
  const editable = loaded === 'ready';
  const icon = useMemo(() => faviconPlan({ displayName: workspaceName, logo }), [workspaceName, logo]);

  const result = useMemo(() => derive(text), [text]);
  const raw = useMemo(() => rawPairs(text), [text]);
  const valid = result.status === 'ok';
  const picked = normHex(text);

  const onSave = () => {
    if (picked && valid) void ctrl.save(picked);
  };
  const onLogo = (file: File | undefined) => {
    if (file) void ctrl.uploadLogo({ fileName: file.name, mediaType: file.type, sizeBytes: file.size });
  };

  const pairLabel = (id: string) => {
    const [key, surface] = id.split('/');
    return tr(`pairs.${key}`, { surface: surface ? tr(`surfaces.${surface}`) : '' });
  };
  const panel = (mode: 'light' | 'dark', theme: Theme, adjusted: boolean) => {
    const style = { ...theme.vars } as CSSProperties;
    // A miniature of the app in this theme: a top bar with the mark colour, a card with a link, a status and the primary button.
    return (
      <div key={mode} className={styles.panel} style={style} role="group" aria-label={t(`preview.${mode}`)}>
        <div className={styles.panelBar}>
          <span className={styles.panelDot} aria-hidden="true" />
          <strong className={styles.panelName}>{t(`preview.${mode}`)}</strong>
        </div>
        <div className={styles.panelCard}>
          <span className={styles.panelCardTitle}>{t('preview.card')}</span>
          <span className={styles.pLink}>{t('preview.link')}</span>
          <span className={styles.pBtn}>{t('preview.button')}</span>
        </div>
        <span className={styles.panelHex}>
          <span className={styles.swatch} style={{ background: theme.primary }} aria-hidden="true" /> <bdi dir="ltr">{theme.primary}</bdi>
        </span>
        {adjusted ? <small className={styles.panelNote}>{tr('preview.adjusted', { colour: theme.primary })}</small> : null}
      </div>
    );
  };
  // A valid hex that was refused: show the pairs it fails as picked, with the ratio and the minimum.
  const failedList = (r: NonNullable<typeof raw>) => {
    const failed = (['light', 'dark'] as const).flatMap((mode) => r[mode].filter((p) => !p.ok).map((p) => ({ mode, p })));
    if (failed.length === 0) return null;
    return (
      <section aria-labelledby="branding-failed">
        <h2 id="branding-failed" className={styles.settingTitle}>{t('result.failedTitle')}</h2>
        <ul className={styles.failed}>
          {failed.map(({ mode, p }) => (
            <li key={`${mode}/${p.id}`}>
              {tr('result.failedPair', {
                pair: pairLabel(p.id),
                theme: t(`themeName.${mode}`),
                fg: p.fg,
                bg: p.bg,
                ratio: tr('result.ratioValue', { value: nf.format(p.ratio) }),
                min: tr('result.ratioValue', { value: nf.format(p.min) }),
              })}
            </li>
          ))}
        </ul>
      </section>
    );
  };
  // Each theme's pairs fold under a one-line summary: the verdict is up front, the evidence one click away.
  const table = (mode: 'light' | 'dark', pairs: ReadonlyArray<Pair>, rawPairsOfMode: ReadonlyArray<Pair> | undefined) => (
    <details key={mode} className={styles.fold}>
      <summary className={styles.foldSummary}>
        <Icon name="chevronDown" className={styles.foldIcon} />
        {tr('result.summary', { pass: pairs.filter((p) => p.ok).length, total: pairs.length, theme: t(`themeName.${mode}`) })}
      </summary>
    <div className={styles.pairsScroll}>
    <table className={styles.pairs}>
      {rawPairsOfMode ? (
        <caption className={styles.pairsCaption}>{tr('result.rawSummary', { pass: rawPairsOfMode.filter((p) => p.ok).length, total: rawPairsOfMode.length })}</caption>
      ) : null}
      <thead>
        <tr>
          <th scope="col">{t('result.pair')}</th>
          <th scope="col">{t('result.ratio')}</th>
          <th scope="col">{t('result.min')}</th>
          <th scope="col">{t('result.result')}</th>
        </tr>
      </thead>
      <tbody>
        {pairs.map((p) => (
          <tr key={p.id}>
            <th scope="row">{pairLabel(p.id)}</th>
            <td className={styles.num}>{tr('result.ratioValue', { value: nf.format(p.ratio) })}</td>
            <td className={styles.num}>{tr('result.ratioValue', { value: nf.format(p.min) })}</td>
            <td><Badge tone={p.ok ? 'success' : 'danger'} icon={<Icon name={p.ok ? 'statusDone' : 'statusStopped'} />}>{p.ok ? t('result.pass') : t('result.fail')}</Badge></td>
          </tr>
        ))}
      </tbody>
    </table>
    </div>
    </details>
  );

  return (
    <section aria-labelledby="branding-title" className={styles.page}>
      <header className={styles.head}>
        <h1 id="branding-title" className={styles.title}>{t('title')}</h1>
        <p className={styles.intro}>{t('intro')}</p>
      </header>
      <div className={styles.layout}>
        <div className={styles.main}>
          <Card as="section" aria-label={t('settings')} className={styles.form}>
            <div className={styles.setting}>
              <div className={styles.settingText}>
                <h2 className={styles.settingTitle}>{t('colour.label')}</h2>
                <p className={styles.settingBody}>{t('colour.body')}</p>
              </div>
              <div className={styles.row}>
                <input
                  type="color"
                  className={styles.picker}
                  aria-label={t('colour.picker')}
                  value={(picked ?? DEFAULT_PRIMARY).toLowerCase()}
                  onChange={(e) => ctrl.setText(e.target.value.toUpperCase())}
                  disabled={!editable}
                />
                <TextField
                  className={styles.hex}
                  label={t('colour.label')}
                  labelHidden
                  hint={t('colour.hint')}
                  value={text}
                  onChange={(e) => ctrl.setText(e.target.value)}
                  disabled={!editable}
                  dir="ltr"
                  pattern="#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})"
                  spellCheck={false}
                  autoComplete="off"
                  error={result.status === 'rejected' ? t(`reject.${result.code}`) : undefined}
                />
              </div>
            </div>
            <div className={styles.setting}>
              <div className={styles.settingText}>
                <h2 className={styles.settingTitle}>{t('logo.label')}</h2>
                <p className={styles.settingBody}>{t('logo.body')}</p>
              </div>
              <div className={styles.control}>
                {/* A styled, translated file button: the real input covers it, so clicks and keys reach the browser picker,
                    and no browser-language "Choose file" text shows. */}
                <div className={styles.fileRow}>
                  <label className={cx(button.root, button.secondary, button.md, styles.fileButton)} data-file-button="true" data-disabled={editable ? undefined : 'true'}>
                    <Icon name="upload" />
                    {t('logo.choose')}
                    <input
                      id={logoId}
                      type="file"
                      accept="image/png,image/jpeg"
                      className={styles.fileInput}
                      aria-describedby={logoError ? `${logoId}-hint ${logoId}-error` : `${logoId}-hint`}
                      aria-invalid={logoError ? true : undefined}
                      onChange={(e) => onLogo(e.target.files?.[0])}
                      disabled={!editable}
                    />
                  </label>
                  <span className={styles.fileName}>{logo ? <bdi>{plainText(logo.fileName, 80)}</bdi> : t('logo.none')}</span>
                </div>
                <p id={`${logoId}-hint`} className={styles.settingBody}>{t('logo.hint')}</p>
                {logoError ? <p id={`${logoId}-error`} role="alert" className={styles.fileError}>{t(`logo.${logoError}`)}</p> : null}
                {logo ? <Alert tone="info">{onlineDemo() ? tg('notSent', { name: plainText(logo.fileName, 80) }) : t('logo.pending', { name: plainText(logo.fileName, 80) })}</Alert> : null}
              </div>
            </div>
            {loaded === 'loading' ? <Alert tone="info"><span hidden data-page-state="loading" />{t('loading')}</Alert> : null}
            {loaded === 'failed' ? <Alert tone="danger"><span hidden data-page-state="error" />{t('loadFailed')}</Alert> : null}
            <div className={styles.actions}>
              {loaded === 'ready' && !valid ? <span className={styles.note}>{t('fixBeforeSave')}</span> : null}
              <Button onClick={onSave} loading={status === 'saving'} disabled={!valid || !editable}>
                {status === 'saving' ? t('saving') : t('save')}
              </Button>
            </div>
            <div aria-live="polite">
              {status === 'saved' ? <Alert tone={onlineDemo() ? 'info' : 'success'}>{saved}</Alert> : null}
              {status === 'forbidden' ? <Alert tone="danger">{t('errForbidden')}</Alert> : null}
              {status === 'invalid' ? <Alert tone="danger">{t('errInvalid')}</Alert> : null}
              {status === 'failed' ? <Alert tone="danger">{t('errFailed')}</Alert> : null}
            </div>
          </Card>
          {result.status === 'ok' ? (
            <Card as="section" aria-labelledby="branding-contrast" className={styles.form}>
              <div className={styles.settingText}>
                <h2 id="branding-contrast" className={styles.settingTitle}>{t('result.title')}</h2>
                <p className={styles.settingBody}>{tr('result.ok', { adjusted: result.adjusted.light ? 'yes' : 'no' })} {t('result.note')}</p>
              </div>
              <div className={styles.tables}>
                {table('light', result.light.pairs, raw?.light)}
                {table('dark', result.dark.pairs, raw?.dark)}
              </div>
            </Card>
          ) : null}
        </div>
        <aside id="branding-preview" className={styles.side} aria-labelledby="branding-preview-title">
          <Card className={styles.form}>
            <h2 id="branding-preview-title" className={styles.settingTitle}>{t('preview.title')}</h2>
            {result.status === 'ok' ? (
              <div className={styles.panels}>
                {panel('light', result.light, result.adjusted.light)}
                {panel('dark', result.dark, result.adjusted.dark)}
              </div>
            ) : (
              <Alert tone="warning" role="presentation" title={t('result.rejected')}>
                {t(`reject.${result.code}`)}
              </Alert>
            )}
            {result.status === 'rejected' && raw ? failedList(raw) : null}
            {result.status === 'ok' ? (
              // BRD-008: what the browser tab icon will show. Text only: the uploaded file is never rendered here.
              <section className={styles.favicon} aria-labelledby="branding-favicon-title">
                <h3 id="branding-favicon-title" className={styles.faviconTitle}>{t('favicon.title')}</h3>
                <div className={styles.faviconRow}>
                  {icon.source === 'monogram' ? (
                    <span className={styles.faviconTile} data-favicon-tile="true" aria-hidden="true" style={tileVars(result.light)}>{icon.letter}</span>
                  ) : null}
                  <p className={styles.settingBody}>{icon.source === 'mark'
                      ? t('favicon.mark')
                      : icon.letter === '?'
                        ? t('favicon.noLetter')
                        : t.rich('favicon.letter', { letter: icon.letter, l: (c) => <bdi>{c}</bdi> })}</p>
                </div>
                {icon.warnings.length > 0 ? (
                  <ul className={styles.faviconNotes}>
                    {icon.warnings.map((w) => (
                      <li key={w}>{tr(FAVICON_WARNING_KEY[w].replace(/^branding\./, ''))}</li>
                    ))}
                  </ul>
                ) : null}
              </section>
            ) : null}
          </Card>
        </aside>
      </div>
      <VisuallyHidden role="status">
        {result.status === 'ok' ? t('result.statusOk') : t(`reject.${result.code}`)}
      </VisuallyHidden>
    </section>
  );
}
