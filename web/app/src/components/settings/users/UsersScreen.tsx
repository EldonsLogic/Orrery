'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Badge, Button, Card, Select } from '../../../ui';
import { fixtureBlueprint as bp } from '../../../blueprint/fixture';
import { joinList, numberText, pick } from '../../../blueprint/format';
import type { BpGuard, BpRole } from '../../../blueprint/types';
import { identityOf } from '../../../lib/liveData';
import { callerOf } from '../../../lib/session';
import { canManageUsers } from '../../../settings/users/access';
import { httpMembers, membersLive, type MembersPort } from '../../../settings/users/httpPort';
import { createFakeUsersPort, type Member, type UsersPort } from '../../../settings/users/port';
import { rightsOf } from '../../../settings/users/rights';
import { useSession } from '../../shell/SessionProvider';
import { LiveUsers } from './LiveUsers';
import styles from './UsersScreen.module.css';

/**
 * Settings > Users and roles (WEB-010). Read only. Sample data by default, and then the session decides who may see it;
 * with the real port the server decides, and no sample is read.
 */
export function UsersScreen({ portFor, live = membersLive() ? httpMembers : undefined }: { portFor?: (tenantId: string) => UsersPort; live?: MembersPort }) {
  const { session } = useSession();
  const t = useTranslations('settingsUsers');
  const tenantId = session.status === 'ready' ? session.claims.tenantId : null;
  const allowed = session.status === 'ready' && canManageUsers(bp, callerOf(session.claims)) && !live;
  // A denied caller never gets a port, so no name or count is ever read for them.
  const port = useMemo(() => (tenantId === null || !allowed ? null : (portFor ?? (() => createFakeUsersPort()))(tenantId)), [tenantId, allowed, portFor]);
  if (session.status !== 'ready') return null;
  return (
    <section aria-labelledby="users-title" className={styles.page}>
      <header className={styles.title}>
        <h1 id="users-title" className={styles.heading}>{t('title')}</h1>
        {port ? <p className={styles.muted}>{t('intro')}</p> : null}
      </header>
      {live ? (
        <LiveUsers key={identityOf(session.claims)} port={live} />
      ) : port ? (
        // The key drops one workspace's people before another's are read.
        <People key={tenantId} port={port} selfId={session.claims.personId} />
      ) : (
        <Alert tone="info" title={t('noAccess.title')}>
          <span hidden data-page-state="error" />
          {t('noAccess.body')}
        </Alert>
      )}
    </section>
  );
}

function People({ port, selfId }: { port: UsersPort; selfId: string }) {
  const t = useTranslations('settingsUsers');
  const [members, setMembers] = useState<ReadonlyArray<Member> | 'loading' | 'failed'>('loading');
  const [attempt, setAttempt] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);
  // The retry button goes away once used, so focus moves to what it loaded.
  const loaded = typeof members !== 'string';
  useEffect(() => {
    if (loaded && attempt) heading.current?.focus();
  }, [loaded, attempt]);
  useEffect(() => {
    let live = true;
    setMembers('loading');
    port.load().then(
      (m) => live && setMembers(m),
      () => live && setMembers('failed'),
    );
    return () => void (live = false);
  }, [port, attempt]);

  if (members === 'loading') return <Alert tone="info"><span hidden data-page-state="loading" />{t('loading')}</Alert>;
  if (members === 'failed') {
    return (
      <div className={styles.stack}>
        <Alert tone="danger"><span hidden data-page-state="error" />{t('failed')}</Alert>
        <div>
          <Button variant="secondary" onClick={() => setAttempt((n) => n + 1)}>{t('retry')}</Button>
        </div>
      </div>
    );
  }
  return (
    <>
      <Alert tone="info">{t('sample')}</Alert>
      <section aria-labelledby="users-people" className={styles.stack}>
        <h2 id="users-people" ref={heading} tabIndex={-1} className={styles.subTitle}>{t('people')}</h2>
        {members.length === 0 ? (
          <Alert tone="info" title={t('empty.title')}>{t('empty.body')}</Alert>
        ) : (
          <ul className={styles.people}>
            {members.map((m) => (
              <Person key={m.id} member={m} self={m.id === selfId} lastAdmin={isAdminMember(m) && !members.some((o) => o.id !== m.id && o.status === 'active' && isAdminMember(o))} />
            ))}
          </ul>
        )}
      </section>
      <section aria-labelledby="users-roles" className={styles.stack}>
        <h2 id="users-roles" className={styles.subTitle}>{t('roles')}</h2>
        <p className={styles.muted}>{t('rolesNote')}</p>
        <div className={styles.roles}>
          {bp.roles.map((r) => (
            <Role key={r.id} role={r} holders={members.filter((m) => m.roleIds.includes(r.id))} />
          ))}
        </div>
      </section>
    </>
  );
}

const isAdminMember = (m: Member) => bp.roles.some((r) => r.isAdmin === true && m.roleIds.includes(r.id));

/** Words the other screens already use for scopes, departments, actions and conditions (the `blueprint` catalogue). */
function useWords() {
  const t = useTranslations('blueprint');
  const locale = useLocale();
  const entity = (id: string) => bp.entities.find((e) => e.id === id);
  const field = (e: string, f: string) => pick(entity(e)?.fields.find((x) => x.id === f)?.labels, locale, f);
  const role = (id: string) => pick(bp.roles.find((r) => r.id === id)?.labels, locale, id);
  return {
    locale,
    role,
    roleList: (ids: ReadonlyArray<string>) => joinList(ids.map(role), locale),
    entity: (id: string) => pick(entity(id)?.pluralLabels, locale, id),
    fields: (e: string, ids: ReadonlyArray<string>) => joinList(ids.map((f) => field(e, f)), locale),
    actions: (ids: ReadonlyArray<string>) => joinList(ids.map((a) => t(`action.${a}`)), locale),
    step: (e: string, id: string) => pick(bp.workflows?.find((w) => w.entity === e)?.transitions.find((x) => x.id === id)?.actionLabels, locale, id),
    state: (e: string, id: string) => pick(bp.workflows?.find((w) => w.entity === e)?.states.find((x) => x.id === id)?.labels, locale, id),
    department: (r: BpRole) => t(`function.${r.function}`),
    scope: (r: BpRole) => t(`scope.${r.scope.type}`, { places: joinList((r.scope.values ?? []).map((v) => pick(bp.locations.find((l) => l.id === v)?.labels, locale, v)), locale) }),
    guards: (e: string, guards: ReadonlyArray<BpGuard>) =>
      guards
        .map((g) => {
          const money = entity(e)?.fields.find((f) => f.id === g.field)?.type === 'money';
          const { currency, numberSystem } = bp.company.locale;
          const figure = numberText(g.value, locale, numberSystem);
          // The currency before the figure in English, after it in Arabic.
          const value = !money ? figure : locale === 'ar' ? `${figure} ${currency}` : `${currency} ${figure}`;
          return t(`guard.${g.op}`, { field: field(e, g.field), value });
        })
        .join(' '),
  };
}

function Person({ member, self, lastAdmin }: { member: Member; self: boolean; lastAdmin: boolean }) {
  const t = useTranslations('settingsUsers');
  const w = useWords();
  const [open, setOpen] = useState(false);
  const [other, setOther] = useState('');
  const roles = bp.roles.filter((r) => member.roleIds.includes(r.id));
  const picked = bp.roles.find((r) => r.id === other);
  const name = pick(member.name, w.locale, member.id);
  // The owner is a person, not a department.
  const departments = roles.filter((r) => r.function !== 'owner');
  const now = w.roleList(roles.map((r) => r.id));
  const unknown = member.roleIds.filter((id) => !bp.roles.some((r) => r.id === id));
  return (
    <li className={styles.person}>
      <div className={styles.who}>
        <h3 className={styles.name}>{name}</h3>
        {self ? <Badge>{t('you')}</Badge> : null}
        <Badge tone={member.status === 'active' ? 'success' : 'warning'}>{t(`status.${member.status}`)}</Badge>
      </div>
      <dl className={styles.facts}>
        <dt>{t('role')}</dt>
        <dd>
          {roles.length ? now : unknown.length ? null : t('noRole')}
          {unknown.length ? <span className={styles.line}>{t('unknownRole', { ids: joinList(unknown, w.locale) })}</span> : null}
        </dd>
        {departments.length ? (
          <>
            <dt>{t('department')}</dt>
            <dd>{joinList(departments.map(w.department), w.locale)}</dd>
          </>
        ) : null}
        {roles.length ? (
          <>
            <dt>{t('where')}</dt>
            <dd>
              {roles.map((r) => (
                <span key={r.id} className={styles.line}>{roles.length > 1 ? t('asRole', { role: w.role(r.id), scope: w.scope(r) }) : w.scope(r)}</span>
              ))}
            </dd>
          </>
        ) : null}
      </dl>
      {roles.length > 1 ? <p className={styles.muted}>{t('twoRoles')}</p> : null}
      <div className={styles.change}>
        <Button variant="ghost" size="sm" aria-expanded={open} aria-controls={`change-${member.id}`} aria-label={t('change.openFor', { name })} onClick={() => setOpen(!open)}>
          {t('change.open')}
        </Button>
        <div id={`change-${member.id}`} className={styles.panel} hidden={!open}>
          {open ? (
            <>
              <p className={self ? styles.warn : styles.muted}>{t(self ? 'change.self' : 'change.second')}</p>
              <Select label={t('change.label')} hint={t('change.unsaved')} value={other} onChange={(e) => setOther(e.target.value)}>
                <option value="">{t('change.choose')}</option>
                {bp.roles.filter((r) => !member.roleIds.includes(r.id)).map((r) => (
                  <option key={r.id} value={r.id}>{w.role(r.id)}</option>
                ))}
              </Select>
              <div role="status">
                {picked && lastAdmin && picked.isAdmin !== true ? <p className={styles.warn}>{t('change.lastAdmin')}</p> : null}
                {picked ? (
                  <p className={styles.muted}>
                    {roles.length ? t('change.replaces', { role: w.role(picked.id), now, scope: w.scope(picked) }) : t('change.result', { role: w.role(picked.id), scope: w.scope(picked) })} <a href={`#role-${picked.id}`} className={styles.link}>{t('change.see')}</a>
                  </p>
                ) : null}
              </div>
            </>
          ) : null}
        </div>
      </div>
    </li>
  );
}

/** One entry of a role card; `id` and each part's first word are its React keys. */
type Line = { id: string; entity: string; parts: ReadonlyArray<readonly [string, string]> };

function Role({ role, holders }: { role: BpRole; holders: ReadonlyArray<Member> }) {
  const t = useTranslations('settingsUsers');
  const w = useWords();
  const r = rightsOf(bp, role.id);
  // What can be seen is one sentence; only an entity with a hidden or locked field gets its own entry.
  const seen = r.see.length ? joinList(r.see.map((s) => w.entity(s.entity)), w.locale) : '';
  const groups = [
    {
      id: 'see',
      lead: seen,
      lines: r.see
        .filter((s) => s.hidden.length || s.readOnly.length)
        .map((s): Line => ({
          id: s.entity,
          entity: w.entity(s.entity),
          parts: [
            ...(s.hidden.length ? [['hidden', t('hidden', { fields: w.fields(s.entity, s.hidden) })] as const] : []),
            ...(s.readOnly.length ? [['readOnly', t('readOnly', { fields: w.fields(s.entity, s.readOnly) })] as const] : []),
          ],
        })),
    },
    {
      id: 'alone',
      lines: r.alone.map((a): Line => {
        // Issuing what writes to the books gets its own line, out of the list of small words.
        const words = a.actions.filter((x) => !(a.posts && x === 'submit'));
        return {
          id: a.entity,
          entity: w.entity(a.entity),
          parts: [
            ...(words.length ? [['can', t('can', { actions: w.actions(words) })] as const] : []),
            ...(a.posts ? [['posts', t('posts')] as const, ['limit', t('aboveLimit')] as const] : []),
            ...(a.theirs.length ? [['theirs', `${t('can', { actions: w.actions(a.theirs) })} ${t('othersOnly')}`] as const] : []),
            ...a.steps.map((s) => [`step-${s.id}`, [t('step', { step: w.step(a.entity, s.id), from: w.state(a.entity, s.from) }), w.guards(a.entity, s.guards), s.othersOnly ? t('othersOnly') : ''].filter(Boolean).join(' ')] as const),
          ],
        };
      }),
    },
    {
      id: 'approval',
      lines: r.approval.map((a): Line => ({
        id: `${a.entity}-${a.step ? `step-${a.step}` : `action-${a.action}`}`,
        entity: w.entity(a.entity),
        parts: [
          ['what', [a.step ? t('step', { step: w.step(a.entity, a.step), from: w.state(a.entity, a.from!) }) : t('can', { actions: w.actions([a.action!]) }), w.guards(a.entity, a.guards)].filter(Boolean).join(' ')],
          ['who', a.maybe ? t('mayNeed') : [a.approvers.length ? t('mustApprove', { approvers: w.roleList(a.approvers) }) : t('secondPerson'), a.selfApproval ? '' : t('notOwn')].filter(Boolean).join(' ')],
        ],
      })),
    },
  ];
  return (
    <Card as="article" id={`role-${role.id}`} tabIndex={-1} className={styles.role} aria-labelledby={`role-${role.id}-name`}>
      <div className={styles.who}>
        <h3 id={`role-${role.id}-name`} className={styles.name}>{w.role(role.id)}</h3>
        {role.isAdmin ? <Badge>{t('admin')}</Badge> : null}
      </div>
      <p className={styles.muted}>{w.scope(role)}</p>
      <p className={styles.muted}>{holders.length ? t('holders', { names: joinList(holders.map((m) => pick(m.name, w.locale, m.id)), w.locale) }) : t('nobody')}</p>
      {groups.map((g) => (
        <div key={g.id} data-group={g.id} className={styles.group}>
          <h4 className={styles.groupTitle}>{t(`groups.${g.id}`)}</h4>
          {'lead' in g && g.lead ? <p className={styles.rights}>{g.lead}</p> : null}
          {g.lines.length ? (
            <ul className={styles.rights}>
              {g.lines.map(({ id, entity, parts }) => (
                <li key={id}>
                  <strong>{entity}</strong>
                  {parts.map(([key, text]) => (
                    <span key={key} className={styles.line}>{text}</span>
                  ))}
                </li>
              ))}
            </ul>
          ) : 'lead' in g && g.lead ? null : (
            <p className={styles.muted}>{t(`none.${g.id}`)}</p>
          )}
        </div>
      ))}
    </Card>
  );
}
