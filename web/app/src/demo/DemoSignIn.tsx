'use client';

import { useEffect, useRef, useState, type FormEvent, type MouseEvent, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { AuthShell } from '../components/auth/AuthShell';
import auth from '../components/auth/Auth.module.css';
import { onlineDemo } from '../lib/live';
import { forgetVisit } from '../records/planData';
import { Alert, Button, Stack, TextField } from '../ui';
import { demoSession, demoSignIn, type SignInError } from './api';
import { BusyLine } from './BusyLine';
import { DemoNotice } from './DemoNotice';
import { tellOtherTabs } from './visit';

/** The judges' sign-in page (ADR-0141). Renders nothing in every other build. */
export function DemoSignIn({ brand }: { brand: ReactNode }) {
  const t = useTranslations('demo');
  const enabled = onlineDemo();
  const [ready, setReady] = useState(false); // until then the form cannot be sent, so never natively
  const field = useRef<HTMLInputElement>(null);
  const wanted = useRef(false); // the way to the passcode was taken while the field was still off
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<SignInError | null>(null);
  useEffect(() => {
    if (!enabled) return;
    const abort = new AbortController();
    void demoSession(abort.signal).then((s) => {
      if (abort.signal.aborted) return;
      if (!s || s === 'busy') setError(s ?? 'generic');
      else if (s.signedIn) return window.location.replace('/chat/');
      else if (s.ended) return setError('ended');
      setReady(true);
    });
    return () => abort.abort();
  }, [enabled]);
  useEffect(() => {
    if (error !== 'ended') return;
    forgetVisit();
    const title = document.getElementById('auth-title'); // the page is another one now: a screen reader and the keyboard start at its title
    if (title) title.tabIndex = -1;
    title?.focus();
  }, [error]);
  useEffect(() => {
    if (ready && wanted.current) field.current?.focus({ preventScroll: true });
  }, [ready]);
  if (!enabled) return null;
  if (error === 'ended') {
    return (
      <AuthShell title={t('signIn.ended.title')} brand={brand} switchFirst>
        <p className={auth.intro} role="status">
          {t.rich('signIn.ended.text', { mail: (c) => <a href="mailto:hello@seshna.com" dir="ltr">{c}</a> })}
        </p>
      </AuthShell>
    );
  }

  // On a phone the notice fills the first screen; the field stands under it (ADR-0141 item 11).
  function toPasscode(e: MouseEvent) {
    e.preventDefault();
    field.current?.scrollIntoView({ block: 'center' });
    field.current?.focus({ preventScroll: true });
    wanted.current = !ready;
  }

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const passcode = String(new FormData(e.currentTarget).get('passcode') ?? '');
    setBusy(true);
    setError(null);
    const failed = await demoSignIn(passcode);
    if (!failed || failed === 'generic') {
      // Another visit begins, or may have begun when the answer was lost: what somebody left in this tab, or in another one
      // after a session that ran out, is not for the next person.
      forgetVisit();
      tellOtherTabs();
    }
    if (!failed) return window.location.replace('/chat/'); // so Back never shows this page with the passcode in it
    setError(failed);
    setBusy(false);
  }

  return (
    <AuthShell title={t('signIn.title')} brand={brand} switchFirst>
      <p className={auth.intro}>{t('signIn.intro')}</p>
      <p className={auth.intro}>
        <a href="#demo-passcode" onClick={toPasscode}>{t('signIn.toPasscode')}</a>
      </p>
      <BusyLine />
      <form className={auth.form} method="post" action="/demo/" onSubmit={(e) => void submit(e)}>
        <Stack gap={2}>
          <DemoNotice agree />
          <p className={auth.intro}>{t.rich('help', { mail: (c) => <a href="mailto:hello@seshna.com" dir="ltr">{c}</a> })}</p>
          {error ? (
            <Alert tone="danger" title={t('signIn.errorTitle')}>
              <span hidden data-page-state="error" />
              {t(`signIn.error.${error}`)}
            </Alert>
          ) : null}
          <TextField ref={field} id="demo-passcode" name="passcode" type="password" label={t('signIn.passcode')} hint={t('signIn.passcodeHint')} autoComplete="current-password" required disabled={!ready} dir="ltr" />
          <Button type="submit" size="lg" loading={busy} disabled={!ready}>
            {busy ? t('signIn.submitting') : t('signIn.submit')}
          </Button>
        </Stack>
      </form>
    </AuthShell>
  );
}
