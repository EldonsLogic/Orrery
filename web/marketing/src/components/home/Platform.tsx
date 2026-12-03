'use client';

import { useState, type CSSProperties } from 'react';
import { Boxes, ChevronRight, Globe2, Layers3 } from 'lucide-react';
import { MODULE_GROUPS } from '../../site/home';
import { ChapterBridge } from './Chapters';
import { GenHeading } from './Gen';
import { useT } from './HomeContext';
import { ModuleVisual } from './ModuleVisual';

const ICONS = [Boxes, Layers3, Globe2];

/**
 * Module catalogue: choose any module and Seshna composes a sample view of it. Every module's name and description is in
 * the server HTML (the groups not shown are `hidden`). Wide screens keep one module's view beside the list; phones and
 * tablets open it under the tapped module like an accordion, switched by CSS only (both views are in the DOM).
 */
export function Platform() {
  const t = useT();
  const [selected, setSelected] = useState<string>('core');
  const group = MODULE_GROUPS.find((g) => g.id === selected)!;
  const [open, setOpen] = useState<string | null>(group.modules[0]);
  const current = open && (group.modules as readonly string[]).includes(open) ? open : group.modules[0];
  const chooseGroup = (id: string) => { setSelected(id); setOpen(MODULE_GROUPS.find((g) => g.id === id)!.modules[0]); };
  const choose = (id: string, entry: HTMLElement) => {
    const inline = matchMedia('(max-width: 960px)').matches;
    if (!inline) { setOpen(id); return; }
    const closing = open === id;
    setOpen(closing ? null : id);
    // Bring the opened module to the top so its view and the next module both fit on screen.
    if (!closing) requestAnimationFrame(() => entry.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }));
  };
  return (
    <section id="platform" className="h-section h-platform">
      <div className="s-container">
        <GenHeading title={t('platform.title')} description={t('platform.description')} chapter="platform" lead={t('chapter.platform.lead')} />
        <div className="h-module-tabs" role="group" aria-label={t('platform.title').replace('\n', ' ')}>
          {MODULE_GROUPS.map((g, index) => { const Icon = ICONS[index]; return <button key={g.id} aria-pressed={selected === g.id} onClick={() => chooseGroup(g.id)}><Icon size={17} />{t(`group.${g.id}.title`)}</button>; })}
        </div>
        <p className="h-category">{t(`group.${group.id}.description`)}</p>
        <div className="h-platform-body">
          <div className="h-visual-slot"><ModuleVisual id={current} /></div>
          {MODULE_GROUPS.map((g) => (
            <div className="h-module-list" key={g.id} hidden={g.id !== selected} role="group" aria-label={t(`group.${g.id}.title`)}>
              {g.modules.map((id, i) => {
                const active = id === open;
                return (
                  <div key={id} className={`h-module-entry ${active ? 'selected' : ''}`} style={{ '--n': i } as CSSProperties}>
                    <button className="h-module-item" aria-expanded={active} data-module={id} onClick={(event) => choose(id, event.currentTarget.parentElement!)}>
                      <span className="h-module-heading"><span className="h-module-title">{t(`module.${id}.title`)}</span><ChevronRight className="h-module-arrow" size={16} /></span>
                      <span className="h-module-text">{t(`module.${id}.description`)}</span>
                    </button>
                    {active && <div className="h-module-inline"><ModuleVisual id={id} /></div>}
                  </div>
                );
              })}
            </div>
          ))}
        </div>
        <ChapterBridge id="platform" />
      </div>
    </section>
  );
}
