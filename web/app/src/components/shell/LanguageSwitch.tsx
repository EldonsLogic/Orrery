'use client';

import { useTranslations } from 'next-intl';
import { locales } from '../../i18n';
import { useSettings } from '../Providers';
import styles from './Shell.module.css';

/** Visible language switch (عربي / English): flips locale and direction live; Providers remembers the choice per viewer. Arabic stays the default. */
export function LanguageSwitch({ always = false }: { /** Keep the segmented switch on phones (screens without an account menu). */ always?: boolean }) {
  const t = useTranslations('shell.language');
  const { locale, setLocale } = useSettings();
  const other = locales.find((l) => l !== locale) ?? locale;
  return (
    <>
      <div role="group" aria-label={t('label')} className={always ? `${styles.lang} ${styles.langAlways}` : styles.lang}>
        {locales.map((l) => (
          <button
            key={l}
            type="button"
            lang={l}
            dir={l === 'ar' ? 'rtl' : 'ltr'}
            className={styles.langButton}
            aria-pressed={locale === l}
            onClick={() => setLocale(l)}
          >
            {t(l)}
          </button>
        ))}
      </div>
      {/* Phones show this instead (CSS, 48rem): one button that never unmounts, plus a non-interactive current label. */}
      <div role="group" aria-label={t('label')} className={styles.langPhone}>
        <span lang={locale} dir={locale === 'ar' ? 'rtl' : 'ltr'} className={styles.langCurrent}>
          {t(locale)}
        </span>
        <button
          type="button"
          lang={other}
          dir={other === 'ar' ? 'rtl' : 'ltr'}
          className={styles.langSwitchOne}
          onClick={() => setLocale(other)}
        >
          {t(other)}
        </button>
      </div>
    </>
  );
}
