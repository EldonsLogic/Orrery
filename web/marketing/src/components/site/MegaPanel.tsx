import type { CSSProperties } from 'react';
import Link from 'next/link';
import type { MenuPanel } from '../../site/menu';
import { Icon } from './Icon';

export interface StepLabels { draft: string; compute: string; approve: string }

// One mega menu panel. Pure markup, rendered on the server even while closed, so every link is crawlable.
export function MegaPanel({ panel, steps }: { panel: MenuPanel; steps: StepLabels }) {
  const { card } = panel;
  return (
    <div id={`s-panel-${panel.id}`} className="s-panel">
      <div className="s-container s-panel-inner">
        <div className="s-panel-links" style={{ '--cols': panel.cols } as CSSProperties}>
          {panel.columns.map((col) => (
            <section key={col.id} className="s-col" data-full={col.full}>
              <p className="s-eyebrow" id={`s-col-${panel.id}-${col.id}`}>{col.heading}</p>
              <ul aria-labelledby={`s-col-${panel.id}-${col.id}`}>
                {col.links.map((l) => (
                  <li key={l.href}>
                    <Link className="s-mlink" href={l.href}>
                      <span className="s-mlink-icon"><Icon name={l.icon} /></span>
                      <span className="s-mlink-text">
                        <span className="s-mlink-title">{l.title}</span>
                        <span className="s-mlink-desc">{l.description}</span>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          ))}
          <Link className="s-seeall" href={panel.seeAll.href}>
            {panel.seeAll.label}
            <Icon name="arrow" className="s-flip" />
          </Link>
        </div>
        <Link className="s-card" href={card.href} data-panel={panel.id}>
          <span className="s-card-visual" aria-hidden="true">
            {panel.id === 'product' ? (
              <ol className="s-steps s-pause-offscreen">
                {[steps.draft, steps.compute, steps.approve].map((s, i) => (
                  <li key={s} style={{ '--i': i } as CSSProperties}><span>{i + 1}</span>{s}</li>
                ))}
              </ol>
            ) : (
              <span className="s-card-icon"><Icon name={card.icon} /></span>
            )}
          </span>
          <span className="s-card-title">{card.title}</span>
          <span className="s-card-body">{card.body}</span>
          <span className="s-card-cta">{card.cta}<Icon name="arrow" className="s-flip" /></span>
        </Link>
      </div>
    </div>
  );
}
