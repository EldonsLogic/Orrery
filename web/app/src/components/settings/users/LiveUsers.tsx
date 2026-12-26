'use client';

import { useEffect, useRef, useState, type Ref } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import Link from 'next/link';
import { Alert, Badge, Button, Card } from '../../../ui';
import { joinList, pick } from '../../../blueprint/format';
import type { LiveRole, MembersAnswer, MembersPort } from '../../../settings/users/httpPort';
import styles from './UsersScreen.module.css';

/** The people, open invites and roles as the server answers them (ADR-0159). Nothing here comes from the sample data. */
export function LiveUsers({ port }: { port: MembersPort }) {
  const t = useTranslations('settingsUsers');
  const [answer, setAnswer] = useState<MembersAnswer | null>(null);
  const [attempt, setAttempt] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);
  // The retry button goes away once used, so focus moves to what it loaded.
  const loaded = answer?.ok === true;
  useEffect(() => {
    if (loaded && attempt) heading.current?.focus();
  }, [loaded, attempt]);
  useEffect(() => {
    let live = true;
    setAnswer(null);
    port.read().then(
      (a) => live && setAnswer(a),
      () => live && setAnswer({ ok: false, code: 'other' }),
    );
    return () => void (live = false);
  }, [port, attempt]);

  if (!answer) return <Alert tone="info">{t('loading')}</Alert>;
  if (!answer.ok && answer.code === 'MBR-001') return <Alert tone="info" title={t('noAccess.title')}>{t('noAccess.body')}</Alert>;
  if (!answer.ok && answer.code === 'denied') {
    return (
      <Alert tone="warning" title={t('live.signIn.title')}>
        <p>{t('live.signIn.body')}</p>
        <Link className={styles.link} href="/login/">{t('live.signIn.action')}</Link>
      </Alert>
    );
  }
  if (!answer.ok) {
    return (
      <div className={styles.stack}>
        <Alert tone="danger">{t(answer.code === 'rate_limited' ? 'live.tooMany' : 'failed')}</Alert>
        <div>
          <Button variant="secondary" onClick={() => setAttempt((n) => n + 1)}>{t('retry')}</Button>
        </div>
      </div>
    );
  }
  return <Loaded answer={answer} heading={heading} />;
}

function Loaded({ answer: { members, invites, roles }, heading }: { answer: Extract<MembersAnswer, { ok: true }>; heading: Ref<HTMLHeadingElement> }) {
  const t = useTranslations('settingsUsers');
  const b = useTranslations('blueprint');
  const locale = useLocale();
  const until = new Intl.DateTimeFormat(locale, { year: 'numeric', month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: 'UTC', timeZoneName: 'short', numberingSystem: 'latn', calendar: 'gregory' });
  const label = (r: LiveRole) => pick(r.labels, locale, r.id);
  const scope = (r: LiveRole) => b(`scope.${r.scope.type}`, { places: joinList(r.scope.places.map((p) => pick(p, locale, '')), locale) });
  const nameOf = (m: { name: string | null }) => m.name ?? t('live.noName');
  return (
    <>
      <p className={styles.muted}>{t('live.intro')} {t('live.noChange')}</p>
      <section aria-labelledby="users-people" className={styles.stack}>
        <h2 id="users-people" ref={heading} tabIndex={-1} className={styles.subTitle}>{t('people')}</h2>
        <p className={styles.muted}>{t('live.left')}</p>
        <ul className={styles.people}>
          {members.map((m) => {
            const held = roles.filter((r) => m.roleIds.includes(r.id));
            const unknown = m.roleIds.filter((id) => !roles.some((r) => r.id === id));
            return (
              <li key={m.ref} className={styles.person}>
                <div className={styles.who}>
                  <h3 className={styles.name}><bdi>{nameOf(m)}</bdi></h3>
                  {m.self ? <Badge>{t('you')}</Badge> : null}
                  <Badge tone={m.status === 'active' ? 'success' : 'warning'}>{m.status === 'closed' ? t('live.closed') : t(`status.${m.status}`)}</Badge>
                </div>
                <dl className={styles.facts}>
                  <dt>{t('role')}</dt>
                  <dd>
                    {held.map((r) => <span key={r.id} className={styles.line}>{t('asRole', { role: label(r), scope: scope(r) })}</span>)}
                    {unknown.length ? <span className={styles.line}>{t('unknownRole', { ids: joinList(unknown, locale) })}</span> : null}
                    {m.roleIds.length ? null : t('noRole')}
                  </dd>
                </dl>
              </li>
            );
          })}
        </ul>
      </section>
      <section aria-labelledby="users-invites" className={styles.stack}>
        <h2 id="users-invites" className={styles.subTitle}>{t('live.invites')}</h2>
        {invites.length === 0 ? <p className={styles.muted}>{t('live.noInvites')}</p> : (
          <>
            <p className={styles.muted}>{t('live.invitesNote')}</p>
            <ul className={styles.people}>
              {invites.map((i, n) => {
                const by = members.find((m) => m.ref === i.invitedBy);
                return (
                  <li key={n} className={styles.person}>
                    <h3 className={styles.name}>{i.address === null ? t('live.noAddress') : <bdi dir="ltr">{i.address}</bdi>}</h3>
                    <p className={styles.muted}>
                      {t(`live.${i.kind}`)}. {t('live.until', { when: until.format(i.expiresAt * 1000) })} {by ? t.rich('live.by', { name: nameOf(by), b: (c) => <bdi>{c}</bdi> }) : t('live.byLeft')}
                    </p>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </section>
      <section aria-labelledby="users-roles" className={styles.stack}>
        <h2 id="users-roles" className={styles.subTitle}>{t('live.roles')}</h2>
        <p className={styles.muted}>{t('live.rolesNote')}</p>
        <div className={styles.roles}>
          {roles.map((r) => {
            const holders = members.filter((m) => m.roleIds.includes(r.id)).map(nameOf);
            return (
              <Card as="article" key={r.id} className={styles.role} aria-labelledby={`role-${r.id}-name`}>
                <div className={styles.who}>
                  <h3 id={`role-${r.id}-name`} className={styles.name}>{label(r)}</h3>
                  {r.isAdmin ? <Badge>{t('admin')}</Badge> : null}
                </div>
                <p className={styles.muted}>{b(`function.${r.function}`)}. {scope(r)}</p>
                <p className={styles.muted}>{holders.length ? t('holders', { names: joinList(holders, locale) }) : t('nobody')}</p>
              </Card>
            );
          })}
        </div>
      </section>
    </>
  );
}
