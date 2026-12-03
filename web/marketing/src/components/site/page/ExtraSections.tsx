import Link from 'next/link';
import type { Locale } from '../../../i18n';
import type { IconItem, ProductCopy } from '../../../site/content';
import { pageById } from '../../../site/pages';
import { pathFor } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { ContentIcon } from '../ContentIcon';
import { Icon } from '../Icon';
import { Reveal } from '../Reveal';
import { Rich } from './Rich';
import { SectionHead } from './Sections';

/** Icon tiles in a responsive grid (3 / 2 / 1 columns), revealed in a stagger. Used for module features and country "run here". */
export function IconGrid({ id, title, items, band }: { id: string; title: string; items: IconItem[]; band?: boolean }) {
  return (
    <section className={band ? 's-section s-section-band' : 's-section'} aria-labelledby={id}>
      <div className="s-container">
        <SectionHead id={id} title={title} />
        <ul className="s-tiles">
          {items.map((it, i) => (
            <Reveal as="li" key={it.title} className="s-tile" delay={(i % 3) * 80}>
              <span className="s-tile-icon"><ContentIcon name={it.icon} /></span>
              <h3 className="s-h3"><Rich text={it.title} /></h3>
              <p><Rich text={it.body} /></p>
            </Reveal>
          ))}
        </ul>
      </div>
    </section>
  );
}

export function Features({ locale, items }: { locale: Locale; items: IconItem[] }) {
  return <IconGrid id="s-features" title={getT(locale, 'pageKit')('featuresTitle')} items={items} />;
}

/** Horizontal step flow (vertical on phones): numbered nodes, a connecting line and an arrow between steps. Each step reveals in sequence. */
export function Connects({ locale, data }: { locale: Locale; data: { title: string; steps: string[] } }) {
  const kit = getT(locale, 'pageKit');
  return (
    <section className="s-section" aria-labelledby="s-connects">
      <div className="s-container">
        <SectionHead id="s-connects" title={kit('connectsTitle')} lede={data.title} />
        <ol className="s-flow">
          {data.steps.map((s, i) => (
            <Reveal as="li" key={s} className="s-flow-step" delay={i * 140}>
              <span className="s-flow-node">{i + 1}</span>
              {i < data.steps.length - 1 && <span className="s-flow-line" aria-hidden="true"><Icon name="arrow" className="s-flow-arrow" /></span>}
              <p className="s-flow-text"><Rich text={s} /></p>
            </Reveal>
          ))}
        </ol>
      </div>
    </section>
  );
}

/** Solution pages: the modules a Blueprint does not list, as linked chips. */
export function AlsoUses({ locale, slugs }: { locale: Locale; slugs: string[] }) {
  const kit = getT(locale, 'pageKit');
  const pages = getT(locale, 'pages');
  return (
    <section className="s-section" aria-labelledby="s-also">
      <div className="s-container">
        <SectionHead id="s-also" title={kit('restTitle')} />
        <ul className="s-chips">
          {slugs.flatMap((slug, i) => {
            const p = pageById(`modules-${slug}`);
            return p ? [(
              <Reveal as="li" key={slug} delay={i * 50}>
                <Link className="s-mod-chip" href={pathFor(locale, p.path)}>
                  <Icon name={p.icon} />{pages(`${p.id}.title`)}
                </Link>
              </Reveal>
            )] : [];
          })}
        </ul>
      </div>
    </section>
  );
}

/** Platform page: the modules in four groups, each card with icon, name and a one-line headline. */
export function Showcase({ locale, groups }: { locale: Locale; groups: NonNullable<ProductCopy['showcase']> }) {
  const kit = getT(locale, 'pageKit');
  const pages = getT(locale, 'pages');
  return (
    <section className="s-section s-section-band" aria-labelledby="s-mods">
      <div className="s-container">
        <SectionHead id="s-mods" title={kit('modulesTitle')} lede={kit('modulesLede')} />
        <div className="s-groups">
          {groups.map((g) => (
            <div key={g.group} className="s-group">
              <h3 className="s-h3 s-group-title">{g.title}</h3>
              <ul className="s-cards">
                {g.modules.flatMap((m, i) => {
                  const p = pageById(`modules-${m.slug}`);
                  return p ? [(
                    <Reveal as="li" key={m.slug} delay={i * 50}>
                      <Link className="s-link-card" href={pathFor(locale, p.path)}>
                        <span className="s-link-card-icon"><Icon name={p.icon} /></span>
                        <span className="s-link-card-title">{pages(`${p.id}.title`)}</span>
                        <span className="s-link-card-desc"><Rich text={m.headline} /></span>
                      </Link>
                    </Reveal>
                  )] : [];
                })}
              </ul>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
