import { useState, type CSSProperties } from 'react';
import { useMedia } from './useMedia';
import { Boxes, Check, ChevronDown, ChevronRight, Globe2, Layers3, ShieldCheck, Users } from 'lucide-react';
import { t, moduleGroups, trustItems, faqs } from './content';
import { usePreferences } from './preferences';
import { BODY_MS, Gen, GenTag, HEAD_MS, useGenerate, words } from './Generated';
import { ConvergeVisual, TrustPipeline } from './Visuals';
import { ModuleVisual } from './ModuleVisual';
import { Mark } from './Mark';

/** Heading block that streams once: tag, title, then description. */
function GenHeading({ titleKey, descriptionKey, index, className = 'section-heading', titleTag: Title = 'h2' }: { titleKey: string; descriptionKey: string; index?: number; className?: string; titleTag?: 'h2' | 'h3' }) {
  const locale = usePreferences(s => s.locale);
  const title = t(locale, titleKey), description = t(locale, descriptionKey);
  const gen = useGenerate<HTMLDivElement>(words(title) * HEAD_MS + words(description) * BODY_MS + 500);
  return <div ref={gen.ref} className={`${className} ${gen.className}`}><GenTag index={index}/><Title tabIndex={-1}><Gen text={title}/></Title><p><Gen text={description} base={words(title) * HEAD_MS}/></p></div>;
}

/** Problem story: text streams in, the pains write themselves in parallel, then tools converge into one. */
export function Problem() {
  const locale = usePreferences(s => s.locale);
  const title = t(locale, 'problem.title'), description = t(locale, 'problem.description');
  const descBase = words(title) * HEAD_MS, cardsBase = descBase + 300;
  const gen = useGenerate<HTMLDivElement>(cardsBase + 1600);
  const shift = useGenerate<HTMLDivElement>(1800);
  return <section className="problem-section"><div className="section-container"><div ref={gen.ref} className={gen.className}><div className="problem-intro"><div><GenTag index={1}/><h2><Gen text={title}/></h2></div><p><Gen text={description} base={descBase}/></p></div>
    <div className="pain-points">{[1, 2, 3].map((index, n) => { const base = cardsBase + n * 120, title = t(locale, `problem.pain${index}.title`); return <article key={index} className="gen-card" style={{ '--base': `${base}ms` } as CSSProperties}><span className="pain-rule"/><h3><Gen text={title} base={base}/></h3><p><Gen text={t(locale, `problem.pain${index}.description`)} base={base + words(title) * BODY_MS}/></p></article>; })}</div></div>
    <ConvergeVisual play={gen.className.includes('revealed')}/>
    <div ref={shift.ref} className={`shift-statement ${shift.className}`}><span className="shift-mark"><Mark size={30}/></span><h3><Gen text={t(locale, 'shift.title')}/></h3><p><Gen text={t(locale, 'shift.description')} base={words(t(locale, 'shift.title')) * BODY_MS}/></p></div>
  </div></section>;
}

/** Module catalogue: choose any module and Seshna composes a sample view of it. */
export function Platform() {
  const locale = usePreferences(s => s.locale);
  const [selected, setSelected] = useState('core');
  const group = moduleGroups.find(item => item.id === selected)!;
  // Desktop always shows one module's view beside the list. Phones and tablets open it under the
  // tapped module like an accordion: tap again to close it (null = all closed).
  const [moduleId, setModuleId] = useState<string | null>(group.items[0].id);
  const current = group.items.find(item => item.id === moduleId) ?? group.items[0];
  const inline = useMedia('(max-width: 960px)');
  const categoryIcons = [Boxes, Layers3, Globe2];
  const chooseGroup = (id: string) => { setSelected(id); setModuleId(moduleGroups.find(item => item.id === id)!.items[0].id); };
  const choose = (id: string, entry: HTMLElement) => {
    if (!inline) { setModuleId(id); return; }
    const closing = moduleId === id;
    setModuleId(closing ? null : id);
    // Bring the opened module to the top so its view and the next module both fit on screen.
    if (!closing) requestAnimationFrame(() => entry.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }));
  };
  return <section id="platform" className="platform-section"><div className="section-container"><GenHeading titleKey="platform.title" descriptionKey="platform.description" index={4}/><div className="module-tabs" role="group" aria-label={t(locale, 'platform.title').replace('\n', ' ')}>{moduleGroups.map((item, index) => { const Icon = categoryIcons[index]; return <button key={item.id} aria-pressed={selected === item.id} onClick={() => chooseGroup(item.id)}><Icon size={17}/>{t(locale, item.titleKey)}</button>; })}</div><p className="module-category-description">{t(locale, group.descriptionKey)}</p>
    <div className="platform-body">{!inline && <div className="module-visual-slot"><ModuleVisual item={current}/></div>}<div className="module-list" key={selected} role="group" aria-label={t(locale, group.titleKey)}>{group.items.map((item, i) => {
      const active = inline ? item.id === moduleId : item.id === current.id;
      const state = inline ? { 'aria-expanded': active } : { 'aria-pressed': active };
      return <div key={item.id} className={`module-entry ${active ? 'selected' : ''}`} style={{ '--n': i } as CSSProperties}><button className="module-item" {...state} data-module={item.id} onClick={event => choose(item.id, event.currentTarget.parentElement!)}><span className="module-item-heading"><span className="module-item-title">{t(locale, item.titleKey)}</span><ChevronRight className="module-item-arrow" size={16}/></span><span className="module-item-text">{t(locale, item.descriptionKey)}</span></button>{inline && active && <ModuleVisual item={item}/>}</div>;
    })}</div></div>
  </div></section>;
}

/** Human control and bilingual work are explained without unsupported certifications. */
export function Trust() {
  const locale = usePreferences(s => s.locale);
  const [open, setOpen] = useState<string | null>(null);
  const icons = [ShieldCheck, Users, Globe2];
  const cards = useGenerate<HTMLDivElement>(1600);
  const faq = useGenerate<HTMLHeadingElement>(900);
  return <section id="trust" className="trust-section"><div className="section-container"><GenHeading titleKey="trust.title" descriptionKey="trust.description" index={5}/><TrustPipeline/>
    <div ref={cards.ref} className={`trust-items ${cards.className}`}>{trustItems.map((item, index) => { const Icon = icons[index], base = index * 120, title = t(locale, item.titleKey); return <article key={item.id} className="gen-card" style={{ '--base': `${base}ms` } as CSSProperties}><Icon size={25}/><h3><Gen text={title} base={base}/></h3><p><Gen text={t(locale, item.descriptionKey)} base={base + words(title) * BODY_MS}/></p></article>; })}</div>
    <div className="faq-layout"><h3 ref={faq.ref} className={faq.className}><Gen text={t(locale, 'faq.title')}/></h3><div className="faq-list">{faqs.map(item => <div className="faq-item" key={item.id}><button aria-expanded={open === item.id} aria-controls={`faq-${item.id}`} onClick={() => setOpen(open === item.id ? null : item.id)}>{t(locale, item.titleKey)}<ChevronDown size={17}/></button><div id={`faq-${item.id}`} hidden={open !== item.id}><p>{t(locale, item.descriptionKey)}</p></div></div>)}</div></div>
  </div></section>;
}

/** Closing: the three-step promise writes itself, then the call to action. */
export function Closing() {
  const locale = usePreferences(s => s.locale);
  const gen = useGenerate<HTMLDivElement>(2400);
  const lines = [1, 2, 3].map(n => t(locale, `closing.l${n}`));
  return <section className="closing-section"><div ref={gen.ref} className={`section-container ${gen.className}`}><Mark size={42}/><GenTag/><p className="closing-lines">{lines.map((line, i) => <span key={i} style={{ '--n': i } as CSSProperties}><Gen text={line} base={i * 420} step={60}/></span>)}</p><h2><Gen text={t(locale, 'cta.title')} base={1300}/></h2><p><Gen text={t(locale, 'cta.description')} base={1700}/></p><a className="primary-button" href="#setup">{t(locale, 'ui.explore')}</a><div className="closing-note"><Check size={14}/>{t(locale, 'hero.benefit2')}</div></div></section>;
}
