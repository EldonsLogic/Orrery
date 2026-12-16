'use client';

// The email as the recipient would see it. Language and direction come from the variant, never from the screen's
// language. Tenant text is only ever rendered as text. The unsubscribe and footer blocks are the platform's: their
// wording comes from our messages in the email's language and they always sit after the last block.
import { createTranslator } from 'next-intl';
import { messages } from '../../i18n';
import { cx } from '../../ui/cx';
import { Icon } from '../../ui';
import { resolveBlock, sampleProduct, sender, type Block, type Variant } from './fixture';
import styles from './EmailBuilder.module.css';

export const platformText = (locale: 'ar' | 'en') =>
  createTranslator({ locale, messages: { emailBuilder: messages[locale].emailBuilder }, namespace: 'emailBuilder.platform' });

function BlockView({ block, locale }: { block: Block; locale: 'ar' | 'en' }) {
  const b = resolveBlock(block, locale);
  if (!b || b.type === 'saved') return null;
  switch (b.type) {
    case 'text':
      return <p dir="auto" className={cx(styles.text, styles[`ts_${b.textStyle ?? 'body'}`], styles[`tone_${b.tone ?? 'text'}`])}>{b.text}</p>;
    case 'image':
      // No remote file is loaded: the fixture has no asset store, so the frame carries the description.
      return (
        <div className={styles.image} role="img" aria-label={b.alt}>
          <Icon name="sheet" size="md" />
          <span>{b.alt}</span>
        </div>
      );
    case 'button':
      return <span className={cx(styles.cta, styles[`fill_${b.tone ?? 'primary'}`])}>{b.label}</span>;
    case 'product':
      return (
        <div className={styles.product}>
          <span className={styles.productMark}><Icon name="package" size="md" /></span>
          <bdi className={styles[`tone_${b.tone ?? 'text'}`]}>{sampleProduct[locale]}</bdi>
        </div>
      );
    case 'divider':
      return <hr className={cx(styles.divider, styles[`line_${b.tone ?? 'text'}`])} />;
  }
}

export function EmailPreview({
  variant, device, selected, onSelect, label,
}: {
  variant: Variant;
  device: 'desktop' | 'phone';
  selected?: string;
  onSelect?: (id: string) => void;
  label: string;
}) {
  const p = platformText(variant.locale);
  const fixed = (style?: 'body' | 'caption') => cx(styles.fixed, styles[`ts_${style ?? 'caption'}`]);
  return (
    <section className={styles.canvas} aria-label={label}>
      <div className={cx(styles.mail, device === 'phone' && styles.phone)} data-device={device} dir={variant.direction} lang={variant.locale}>
        <div className={styles.inbox}>
          <span className={styles.from}>
            <bdi>{sender.fromName[variant.locale]}</bdi>{' '}
            <bdi dir="ltr" className={styles.address}>{`${sender.fromLocalPart}@${sender.fromDomain}`}</bdi>
          </span>
          <strong dir="auto">{variant.subject}</strong>
          {variant.preheader ? <span dir="auto" className={styles.pre}>{variant.preheader}</span> : null}
        </div>
        <div className={styles.paper}>
          {variant.blocks.map((b) => (
            // Selecting by click is a shortcut; the block list is the keyboard way to the same thing.
            <div key={b.id} className={cx(styles.slot, selected === b.id && styles.slotOn)} data-block={b.id} onClick={() => onSelect?.(b.id)}>
              <BlockView block={b} locale={variant.locale} />
            </div>
          ))}
          <div className={styles.legal}>
            <p className={fixed(variant.unsubscribe.textStyle)} data-fixed="unsubscribe">
              {p('unsubscribeLead')} <span className={styles.fakeLink}>{p('unsubscribe')}</span>
            </p>
            <p className={fixed(variant.footer.textStyle)} data-fixed="footer">
              <bdi>{sender.fromName[variant.locale]}</bdi> · <bdi>{sender.postalAddress[variant.locale]}</bdi>
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
