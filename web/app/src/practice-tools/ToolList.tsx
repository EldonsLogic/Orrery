'use client';

import { useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { inLocale } from '../components/practice/words';
import practice from '../components/practice/Practice.module.css';
import { Badge, Icon, Select } from '../ui';
import { PlanPage } from './PlanPage';
import { LEVELS, readTools, type Action, type ToolRows } from './port';
import styles from './PlanTools.module.css';

function ActionRow({ action, roles }: { action: Action; roles: string[] }) {
  const t = useTranslations('demoTools');
  const locale = useLocale();
  const people = (at: number[]) => at.map((i) => roles[i]).join(locale === 'ar' ? '، ' : ', ');
  return (
    <details className={styles.fold}>
      <summary>
        <Icon name="chevronDown" className={styles.sign} />
        <span className={styles.name}>{inLocale(action.label, locale)}</span>
        <Badge>{t('levelOf', { level: action.level })}</Badge>
      </summary>
      <div className={styles.inside}>
        <p className={practice.quiet}>{t(`level.${action.level}`)}</p>
        <p>{t(action.notAsked ? 'says.asksNotAsked' : `says.${action.assistant}`)}</p>
        <dl className={practice.facts}>
          <dt>{t(action.moves.length ? 'someRoles' : 'roles')}</dt>
          <dd>{people(action.roles)}</dd>
          {action.approvers.length ? (
            <>
              <dt>{t('approvers')}</dt>
              <dd>
                {people(action.approvers)}
                {action.conditional ? `${locale === 'ar' ? '، ' : ', '}${t('conditional')}` : null}
              </dd>
            </>
          ) : null}
          {action.moves.length ? (
            <>
              <dt>{t('moves')}</dt>
              {action.moves.map((m, i) => (
                <dd key={i}>
                  {inLocale(m.label, locale)}
                  {m.person && action.assistant !== 'never' ? ` (${t('person')})` : null}
                </dd>
              ))}
            </>
          ) : null}
        </dl>
      </div>
    </details>
  );
}

function Tools({ data }: { data: ToolRows }) {
  const t = useTranslations('demoTools');
  const locale = useLocale();
  const [show, setShow] = useState('people');
  const people = data.total - data.assistant;
  const roles = data.roles.map((r) => inLocale(r, locale));
  const asks = data.types.reduce((n, type) => n + type.actions.filter((a) => a.assistant === 'asks').length, 0);
  const reads = data.types.reduce((n, type) => n + type.actions.filter((a) => a.assistant === 'reads').length, 0);
  const shown = data.types
    .map((type) => ({ ...type, actions: type.actions.filter((a) => (show === 'people' ? a.assistant === 'never' : show === 'all' || a.level === Number(show))) }))
    .filter((type) => type.actions.length);
  return (
    <>
      <div className={styles.about}>
        <dl className={practice.totals}>
          {([['total', data.total], ['assistant', data.assistant], ['people', people]] as const).map(([key, value]) => (
            <div key={key} className={practice.total}>
              <dt>{t(key)}</dt>
              <dd className={practice.figure}>{value}</dd>
            </div>
          ))}
        </dl>
        <p className={practice.quiet}>{t('needYes', { assistant: data.assistant, reads, asks })}</p>
        {/* No step asks for that yes yet: the call service refuses every such call of the assistant (services/operate/toolapi/calls.py). */}
        {asks ? <p className={practice.quiet}>{t('notAsked')}</p> : null}
        <p className={practice.note}>{t('list')}</p>
      </div>
      <section className={practice.section} aria-labelledby="tool-levels">
        <h2 id="tool-levels" className={practice.heading}>{t('levels')}</h2>
        <ul className={practice.steps}>
          {LEVELS.map((n) => (
            <li key={n} className={practice.step}>
              <span className={practice.number}>{n}</span>
              <span className={practice.stepName}>{t(`level.${n}`)}</span>
              <span className={practice.stepCount}>{data.levels[n]}</span>
            </li>
          ))}
        </ul>
      </section>
      <section className={practice.section} aria-labelledby="tool-actions">
        <h2 id="tool-actions" className={practice.heading}>{t('actions')}</h2>
        <Select label={t('show')} value={show} onChange={(e) => setShow(e.target.value)} className={styles.choice}>
          <option value="people">{t('showPeople', { count: people })}</option>
          <option value="all">{t('showAll', { count: data.total })}</option>
          {LEVELS.map((n) => (
            <option key={n} value={n}>{t('showLevel', { level: n, count: data.levels[n]! })}</option>
          ))}
        </Select>
        <p role="status" className={practice.quiet}>{t('shown', { count: shown.reduce((n, type) => n + type.actions.length, 0) })}</p>
        <ul className={styles.groups}>
          {shown.map((type) => (
            <li key={type.label.en} className={styles.group}>
              <h3 className={practice.subheading}>{inLocale(type.label, locale)}</h3>
              {type.actions.map((a) => (
                <ActionRow key={a.label.en} action={a} roles={roles} />
              ))}
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

/** What the assistant may do in the judge's company: every action of the approved plan, with its risk level and its people. */
export function ToolList() {
  const t = useTranslations('demoTools');
  const locale = useLocale();
  return (
    <PlanPage title={t('title')} intro={(d) => t('intro', { company: inLocale(d.company, locale) })} read={readTools}>
      {(data) => <Tools data={data} />}
    </PlanPage>
  );
}
