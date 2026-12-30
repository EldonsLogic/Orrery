import { Alert } from '../../ui/Alert';
import { Card } from '../../ui/Card';
import type { TemplateRow } from './fixture';
import styles from './Screen.module.css';

/** Translator injected by the host (keys come from ./messages/{ar,en}.json). Keeps the template free of a message library. */
export type Translate = (key: string) => string;

export type TemplateScreenProps = {
  t: Translate;
  /** Result of the permission check made by the host. The screen never decides access itself. */
  allowed: boolean;
  /** Required on purpose: pass your module's rows (the demo and tests pass `templateRows` from ./fixture) so sample records never show up in a copied module by accident. */
  rows: readonly TemplateRow[];
};

/** Skeleton list screen: empty, denied and filled states on fixtures (add a loading state when the module reads from a live source, as the reports screens do). Copy it, rename it, replace the fixture. */
export function TemplateScreen({ t, allowed, rows }: TemplateScreenProps) {
  if (!allowed) return <Alert tone="warning"><span hidden data-page-state="error" />{t('denied')}</Alert>;
  return (
    <Card as="section" aria-labelledby="tpl-title">
      <h1 id="tpl-title">{t('title')}</h1>
      <p className={styles.muted}>{t('subtitle')}</p>
      {rows.length === 0 ? (
        <p>{t('empty')}</p>
      ) : (
        <table className={styles.table}>
          <thead>
            <tr>
              <th scope="col">{t('columns.reference')}</th>
              <th scope="col">{t('columns.name')}</th>
              <th scope="col">{t('columns.status')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{r.id}</td>
                <td><bdi>{r.name}</bdi></td>
                <td>{t(`status.${r.status}`)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}
