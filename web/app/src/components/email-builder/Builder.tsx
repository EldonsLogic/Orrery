'use client';

// WEB-037: the email builder on fixtures. Everything stays in this page's memory: nothing is saved or sent, there is no
// send control, and a campaign send can only be asked for. The approval is bound to the recipients, the content and the
// time, so any later change withdraws the request (BPL-066, DSC-025 section 8).
import { useEffect, useRef, useState, type DragEvent } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Badge, Button, Card, Icon, Select, TextField, VisuallyHidden } from '../../ui';
import { onlineDemo } from '../../lib/live';
import { cx } from '../../ui/cx';
import control from '../../ui/control.module.css';
import { Field } from '../../ui/Field';
import { segmentsFor, type Labels } from '../marketing/fixture';
import { EmailPreview } from './EmailPreview';
import {
  blockTypes, dateProblem, duplicateBlock, gapAt, issuesOf, linkOk, MAX_BLOCKS, moveItem, moveToGap, newBlock, resolveBlock, saudiNow,
  savedBlocks, sendWindows, subjectTest, textStyleList, timeInWindow, toneList,
  type Block, type BlockType, type Lang, type Issue, type SendPlan, type Template, type TextStyle, type Tone, type Variant,
} from './fixture';
import styles from './EmailBuilder.module.css';

type Drag = { from: number } | { add: BlockType | 'saved' };

function Segmented<T extends string>({
  label, value, options, onChange,
}: { label: string; value: T; options: ReadonlyArray<{ id: T; text: string; lang?: string }>; onChange: (v: T) => void }) {
  return (
    <div role="group" aria-label={label} className={styles.segmented}>
      {options.map((o) => (
        <button key={o.id} lang={o.lang} type="button" className={styles.segment} aria-pressed={o.id === value} onClick={() => onChange(o.id)}>
          {o.text}
        </button>
      ))}
    </div>
  );
}

function TextArea({ field, label, value, onChange, error, hint, rows = 4 }: {
  field: Issue['code']; label: string; value: string; onChange: (v: string) => void; error?: string; hint?: string; rows?: number;
}) {
  return (
    <Field label={label} error={error} hint={hint}>
      {(wiring) => (
        <textarea {...wiring} data-field={field} dir="auto" rows={rows} className={cx(control.control, styles.area)} value={value} onChange={(e) => onChange(e.target.value)} />
      )}
    </Field>
  );
}

export function Builder({
  initial, userName, roleIds, initialStep = 'design',
}: { initial: Template; userName: string; roleIds: ReadonlyArray<string>; initialStep?: 'design' | 'send' }) {
  const t = useTranslations('emailBuilder');
  const tg = useTranslations('shell.group');
  const locale = useLocale() as Lang;
  const [template, setTemplate] = useState<Template>(initial);
  // Follows the screen until a person picks: the page is prerendered in Arabic and may switch to English after it loads.
  const [picked, setPicked] = useState<Lang | null>(null);
  const lang = picked ?? locale;
  const [device, setDevice] = useState<'desktop' | 'phone'>('desktop');
  const [step, setStep] = useState<'design' | 'send'>(initialStep);
  const [selected, setSelected] = useState<string | null>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [tested, setTested] = useState(false);
  const [plan, setPlan] = useState<SendPlan>({ segmentId: '', country: 'SA', date: '', time: '' });
  const [approval, setApproval] = useState<'none' | 'waiting' | 'withdrawn'>('none');
  const [gap, setGap] = useState<number | null>(null);
  const [announcement, setAnnouncement] = useState('');
  const again = useRef<ReturnType<typeof setTimeout>>(undefined);
  const [missed, setMissed] = useState(false);
  const work = useRef<HTMLDivElement>(null);
  const fieldFocus = useRef<Issue['code'] | null>(null);
  const rail = useRef<HTMLElement>(null);
  const refocus = useRef<{ id: string; control: 'up' | 'down' | 'name' } | null>(null);

  // A moved or removed row takes the keyboard focus with it, so put it back on the matching control.
  useEffect(() => {
    const want = refocus.current;
    if (!want) return;
    refocus.current = null;
    const row = rail.current?.querySelector(`li[data-row="${want.id}"]`);
    const button = (c: string) => row?.querySelector<HTMLButtonElement>(`button[data-control="${c}"]:not(:disabled)`);
    (button(want.control) ?? button(want.control === 'up' ? 'down' : 'up') ?? button('name'))?.focus();
  });

  // A fault picked on the send step: the design step is on screen now, so move to the field.
  useEffect(() => {
    const code = fieldFocus.current;
    if (!code) return;
    fieldFocus.current = null;
    const field = work.current?.querySelector<HTMLElement>(`[data-field="${code}"]`);
    // Centred, so the bar fixed at the bottom of a phone screen covers neither the field nor its error.
    field?.focus({ preventScroll: true });
    field?.scrollIntoView?.({ block: 'center' });
  });

  /** An approval covers exactly what was asked for, so any change withdraws it for good. */
  const withdraw = () => setApproval((a) => (a === 'waiting' ? 'withdrawn' : a));

  // A live region that is given the words it already holds stays silent, so it is emptied first and filled a moment later.
  const announce = (text: string) => {
    clearTimeout(again.current);
    if (text !== announcement) return setAnnouncement(text);
    setAnnouncement('');
    again.current = setTimeout(() => setAnnouncement(text), 100);
  };
  useEffect(() => () => clearTimeout(again.current), []);

  const variant = template.variants.find((v) => v.locale === lang) ?? template.variants[0]!;
  const blocks = variant.blocks;
  const issues = template.variants.flatMap(issuesOf);
  const block = blocks.find((b) => b.id === selected);

  const patchVariant = (patch: Partial<Variant>) => {
    setTested(false);
    setMissed(false);
    withdraw();
    setTemplate((tpl) => ({ ...tpl, variants: tpl.variants.map((v) => (v.locale === variant.locale ? { ...v, ...patch } : v)) }));
  };
  const setBlocks = (next: Block[]) => patchVariant({ blocks: next });
  const patchBlock = (patch: Partial<Block>) => setBlocks(blocks.map((b) => (b.id === selected ? ({ ...b, ...patch } as Block) : b)));

  const insert = (what: BlockType | 'saved', at = blocks.length) => {
    if (blocks.length >= MAX_BLOCKS) return;
    const saved = savedBlocks.find((s) => s.locale === variant.locale);
    let added: Block;
    if (what === 'saved') {
      if (!saved) return;
      let n = 1;
      while (blocks.some((b) => b.id === `saved_${n}`)) n += 1;
      added = { id: `saved_${n}`, type: 'saved', ref: saved.id };
    } else added = newBlock(what, blocks, variant.locale);
    setBlocks([...blocks.slice(0, at), added, ...blocks.slice(at)]);
    setSelected(added.id);
    const total = blocks.length + 1;
    // The chips go grey at the limit, so the keyboard moves to the new row.
    if (total >= MAX_BLOCKS) refocus.current = { id: added.id, control: 'name' };
    announce(t('blocks.added', { name: name(added), position: at + 1, total }));
  };

  const start = (d: Drag) => (e: DragEvent) => {
    // Firefox starts a drag only with data; a private type keeps text fields from taking it as typed words.
    e.dataTransfer.setData('application/x-email-block', '1');
    setMissed(false);
    setDrag(d);
  };
  const end = () => { setDrag(null); setGap(null); };
  const dragEnd = (e: DragEvent) => {
    // 'none' means nothing took the block: it was dropped outside the list, or the drag was cancelled with Escape.
    if (e.dataTransfer.dropEffect === 'none') {
      setMissed(true);
      announce(t('blocks.notDropped'));
    }
    end();
  };
  const gapOf = (e: DragEvent<HTMLElement>) =>
    gapAt([...e.currentTarget.querySelectorAll('li')].map((li) => {
      const r = li.getBoundingClientRect();
      return r.top + r.height / 2;
    }), e.clientY);
  const over = (e: DragEvent<HTMLElement>) => {
    if (!drag) return;
    e.preventDefault();
    setGap(gapOf(e));
  };
  const leave = (e: DragEvent<HTMLElement>) => {
    if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setGap(null);
  };
  const drop = (e: DragEvent<HTMLElement>) => {
    e.preventDefault();
    const at = gapOf(e);
    if (drag && 'from' in drag) {
      const next = moveToGap(blocks, drag.from, at);
      // Dropped back where it was: nothing changed, so a waiting approval stands.
      if (next.some((x, i) => x !== blocks[i])) {
        const b = blocks[drag.from]!;
        setBlocks(next);
        announce(t('blocks.moved', { name: name(b), position: next.indexOf(b) + 1, total: next.length }));
      }
    } else if (drag) insert(drag.add, at);
    end();
  };

  const detailOf = (b: Block): string =>
    b.type === 'saved' ? savedBlocks.find((s) => s.id === b.ref)?.labels[locale] ?? b.ref
      : b.type === 'text' ? b.text : b.type === 'button' ? b.label : b.type === 'image' ? b.alt : '';
  const name = (b: Block): string => [t(`type.${b.type}`), detailOf(b)].filter(Boolean).join(': ');
  const move = (from: number, to: number, control: 'up' | 'down') => {
    const b = blocks[from]!;
    refocus.current = { id: b.id, control };
    setBlocks(moveItem(blocks, from, to));
    announce(t('blocks.moved', { name: name(b), position: to + 1, total: blocks.length }));
  };
  const remove = (at: number) => {
    const b = blocks[at]!;
    const next = blocks[at + 1] ?? blocks[at - 1];
    if (next) refocus.current = { id: next.id, control: 'name' };
    setBlocks(blocks.filter((x) => x.id !== b.id));
    if (selected === b.id) setSelected(null);
    announce(t('blocks.removed', { name: name(b) }));
  };
  const duplicate = (at: number) => {
    if (blocks.length >= MAX_BLOCKS) return;
    const b = blocks[at]!;
    const next = duplicateBlock(blocks, at);
    const copy = next[at + 1]!;
    refocus.current = { id: copy.id, control: 'name' };
    setBlocks(next);
    setSelected(copy.id);
    announce(t('blocks.duplicated', { name: name(b), position: at + 2, total: next.length }));
  };
  const errorOf = (code: 'subject' | 'preheader' | 'plainText' | 'text' | 'label' | 'link' | 'alt', blockId?: string) =>
    issues.some((i) => i.code === code && i.locale === variant.locale && i.blockId === blockId) ? t(`error.${code}`) : undefined;

  const goTo = (i: Issue) => {
    setStep('design');
    setPicked(i.locale);
    setSelected(i.blockId ?? null);
    fieldFocus.current = i.code;
  };
  const faultText = (i: Issue): string => {
    const blocksThere = template.variants.find((v) => v.locale === i.locale)!.blocks;
    const at = blocksThere.findIndex((b) => b.id === i.blockId);
    const type = blocksThere[at]?.type;
    const field = i.code === 'link' ? t(type === 'image' ? 'inspector.imageLink' : 'inspector.link') : t(`inspector.${i.code as Exclude<Issue['code'], 'blocks' | 'link'>}`);
    // Isolated like the language list below.
    const language = `\u2068${t(`languages.${i.locale}`)}\u2069`;
    return type
      ? t('send.missing.inBlock', { language, position: at + 1, type: t(`type.${type}`), field })
      : t('send.missing.inMessage', { language, field });
  };
  // The count of blocks has no field to go to; the editor cannot leave the 1 to 40 range.
  const faults = template.variants.flatMap(issuesOf).filter((i) => i.code !== 'blocks');

  const waiting = approval === 'waiting';
  const segments = segmentsFor(roleIds);
  const segment = segments.find((s) => s.id === plan.segmentId);
  const now = saudiNow();
  const badDate = dateProblem(plan, now);
  const broken = [...new Set(issues.map((i) => t(`languages.${i.locale}`)))];
  const slot = sendWindows.find((w) => w.country === plan.country)!;
  // Isolated (FSI, PDI) so a Latin name never reorders the Arabic sentence around it.
  const brokenList = `\u2068${broken.join(' · ')}\u2069`;
  const missing = [
    !segment && t('send.missing.segment'),
    badDate && t(`send.missing.${badDate}`),
    !(plan.time && timeInWindow(plan)) && t('send.missing.time', { from: slot.from, to: slot.to }),
    broken.length > 0 && t('send.missing.content', { languages: brokenList }),
  ].filter((m): m is string => Boolean(m));
  const setPlanPatch = (patch: Partial<SendPlan>) => {
    withdraw();
    setPlan((p) => ({ ...p, ...patch }));
  };

  // Surface and background vanish on the email card. Accent text is under 4.5:1 in the light theme at reading sizes.
  const faint = (value: Tone): boolean => {
    if (!block || block.type === 'button') return false;
    if (value === 'surface' || value === 'background') return true;
    const small = block.type === 'product' || (block.type === 'text' && (block.textStyle ?? 'body') !== 'display' && block.textStyle !== 'h1' && block.textStyle !== 'h2');
    return value === 'accent' && small;
  };

  const tones = (value: Tone, onChange: (v: Tone) => void) => (
    <Select label={t('inspector.tone')} value={value} onChange={(e) => onChange(e.target.value as Tone)}
      hint={faint(value) ? t('inspector.faint') : undefined}>
      {toneList.map((x) => <option key={x} value={x}>{t(`tone.${x}`)}</option>)}
    </Select>
  );

  const inspector = block ? (
    <>
      <div className={styles.panelHead}>
        <h2 className={styles.panelTitle}>{t(`type.${block.type}`)}</h2>
        <Button variant="ghost" size="sm" onClick={() => setSelected(null)}>{t('inspector.message')}</Button>
      </div>
      {block.type === 'text' ? (
        <>
          <TextArea field="text" label={t('inspector.text')} value={block.text} onChange={(text) => patchBlock({ text })} error={errorOf('text', block.id)} />
          <Select label={t('inspector.style')} value={block.textStyle ?? 'body'} onChange={(e) => patchBlock({ textStyle: e.target.value as TextStyle })}>
            {textStyleList.map((x) => <option key={x} value={x}>{t(`textStyle.${x}`)}</option>)}
          </Select>
          {tones(block.tone ?? 'text', (tone) => patchBlock({ tone }))}
        </>
      ) : null}
      {block.type === 'button' ? (
        <>
          <TextField data-field="label" label={t('inspector.label')} value={block.label} onChange={(e) => patchBlock({ label: e.target.value })} error={errorOf('label', block.id)} />
          <TextField data-field="link" label={t('inspector.link')} dir="ltr" value={block.href} onChange={(e) => patchBlock({ href: e.target.value })} error={errorOf('link', block.id)} />
          {tones(block.tone ?? 'primary', (tone) => patchBlock({ tone }))}
        </>
      ) : null}
      {block.type === 'image' ? (
        <>
          <p className={styles.muted}>{t('inspector.imageNote')}</p>
          <TextField data-field="alt" label={t('inspector.alt')} value={block.alt} onChange={(e) => patchBlock({ alt: e.target.value })} error={errorOf('alt', block.id)} />
          <TextField data-field="link" label={t('inspector.imageLink')} dir="ltr" value={block.href ?? ''} onChange={(e) => patchBlock({ href: e.target.value || undefined })}
            error={block.href !== undefined && !linkOk(block.href) ? t('error.link') : undefined} />
        </>
      ) : null}
      {block.type === 'product' ? <><p className={styles.muted}>{t('inspector.productNote')}</p>{tones(block.tone ?? 'text', (tone) => patchBlock({ tone }))}</> : null}
      {block.type === 'divider' ? tones(block.tone ?? 'text', (tone) => patchBlock({ tone })) : null}
      {/* The row cuts a long name, so the panel shows it whole. */}
      {block.type === 'saved' ? <p className={styles.muted}><bdi>{detailOf(block)}</bdi></p> : null}
      {block.type === 'saved' ? (
        <p className={styles.muted} dir="auto">
          {t('inspector.savedNote')}
          {(() => { const b = resolveBlock(block, variant.locale); return b?.type === 'text' ? <bdi className={styles.quote}>{b.text}</bdi> : null; })()}
        </p>
      ) : null}
    </>
  ) : (
    <>
      <div className={styles.panelHead}><h2 className={styles.panelTitle}>{t('inspector.message')}</h2></div>
      <TextField data-field="subject" label={t('inspector.subject')} value={variant.subject} onChange={(e) => patchVariant({ subject: e.target.value })} error={errorOf('subject')} />
      <TextField data-field="preheader" label={t('inspector.preheader')} hint={t('inspector.preheaderHint')} value={variant.preheader ?? ''}
        onChange={(e) => patchVariant({ preheader: e.target.value || undefined })} error={errorOf('preheader')} />
      <TextArea field="plainText" label={t('inspector.plainText')} hint={t('inspector.plainTextHint')} value={variant.plainText}
        onChange={(plainText) => patchVariant({ plainText })} error={errorOf('plainText')} />
      <p className={styles.locked}><Icon name="lock" />{t('inspector.fixedNote')}</p>
    </>
  );

  const preview = <EmailPreview variant={variant} device={device} label={t('preview')} selected={step === 'design' ? selected ?? undefined : undefined}
    onSelect={step === 'design' ? setSelected : undefined} />;

  return (
    <div className={styles.builder}>
      <header className={styles.toolbar}>
        <div className={styles.titleRow}>
          <h1 className={styles.title}><bdi>{template.labels[locale]}</bdi></h1>
          {waiting ? <Badge tone="warning" icon={<Icon name="statusWaiting" />}>{t('status.waiting')}</Badge> : <Badge>{t('status.draft')}</Badge>}
        </div>
        <div className={styles.controls}>
          <Segmented label={t('step.label')} value={step} onChange={setStep}
            options={[{ id: 'design', text: t('step.design') }, { id: 'send', text: t('step.send') }]} />
          <Segmented label={t('language')} value={lang} onChange={(v) => { setPicked(v); setSelected(null); }}
            options={(['ar', 'en'] as const).map((id) => ({ id, text: t(`languages.${id}`), lang: id }))} />
          <Segmented label={t('device.label')} value={device} onChange={setDevice}
            options={[{ id: 'desktop', text: t('device.desktop') }, { id: 'phone', text: t('device.phone') }]} />
        </div>
      </header>

      {approval === 'withdrawn' ? <Alert tone="warning">{t('send.withdrawn')}</Alert> : null}

      {step === 'design' ? (
        <div ref={work} className={styles.work}>
          <aside ref={rail} className={styles.rail} aria-label={t('blocks.label')}>
            <h2 className={styles.panelTitle}>{t('blocks.label')}</h2>
            <ol className={cx(styles.list, gap === blocks.length && styles.dropEnd)} onDragOver={over} onDragLeave={leave} onDrop={drop}>
              {blocks.map((b, i) => (
                <li key={b.id} data-row={b.id} className={cx(styles.row, selected === b.id && styles.rowOn, gap === i && styles.dropBefore)}
                  draggable onDragStart={start({ from: i })} onDragEnd={dragEnd}>
                  <span className={styles.grip} aria-hidden="true">⠿</span>
                  <button type="button" data-control="name" className={styles.rowName} aria-pressed={selected === b.id} onClick={() => setSelected(b.id)}>
                    <span className={styles.rowKind}>{t(`type.${b.type}`)}</span>
                    <span dir="auto" className={styles.rowDetail}>{detailOf(b)}</span>
                  </button>
                  <span className={styles.rowTools}>
                    <button type="button" data-control="up" className={styles.tool} disabled={i === 0} aria-label={t('blocks.up', { name: name(b) })}
                      onClick={() => move(i, i - 1, 'up')}><Icon name="arrowUp" /></button>
                    <button type="button" data-control="down" className={styles.tool} disabled={i === blocks.length - 1}
                      aria-label={t('blocks.down', { name: name(b) })} onClick={() => move(i, i + 1, 'down')}><Icon name="arrowDown" /></button>
                    <button type="button" className={styles.tool} disabled={blocks.length >= MAX_BLOCKS}
                      aria-label={t('blocks.duplicate', { name: name(b) })} onClick={() => duplicate(i)}><Icon name="copy" /></button>
                    <button type="button" className={styles.tool} disabled={blocks.length === 1} aria-label={t('blocks.remove', { name: name(b) })}
                      onClick={() => remove(i)}><Icon name="close" /></button>
                  </span>
                </li>
              ))}
            </ol>
            <VisuallyHidden role="status">{announcement}</VisuallyHidden>
            <h3 className={styles.addTitle}>{t('blocks.add')}</h3>
            <p className={styles.muted}>{missed ? t('blocks.notDropped') : t('blocks.addHint')}</p>
            {blocks.length >= MAX_BLOCKS ? <p className={styles.muted}>{t('blocks.full', { max: MAX_BLOCKS })}</p> : null}
            <div className={styles.palette}>
              {[...blockTypes, ...(savedBlocks.some((s) => s.locale === variant.locale) ? (['saved'] as const) : [])].map((type) => (
                <button key={type} type="button" className={styles.chip} draggable disabled={blocks.length >= MAX_BLOCKS}
                  onDragStart={start({ add: type })} onDragEnd={dragEnd} onClick={() => insert(type)}>
                  <Icon name="plus" />
                  {t(`type.${type}`)}
                </button>
              ))}
            </div>
          </aside>
          {preview}
          <Card as="section" className={styles.inspector} aria-label={t('inspector.region')}>{inspector}</Card>
        </div>
      ) : (
        <div className={styles.review}>
          {preview}
          <div className={styles.sendColumn}>
            <Card as="section" className={styles.panel} aria-labelledby="test-title">
              <h2 id="test-title" className={styles.panelTitle}>{t('test.title')}</h2>
              <p className={styles.muted}>{userName ? t.rich('test.about', { name: () => <bdi>{userName}</bdi> }) : t('test.aboutYou')}</p>
              {broken.length > 0 ? <p className={styles.muted} id="test-blocked">{t('send.missing.content', { languages: brokenList })}</p> : null}
              <Button variant="secondary" disabled={issues.length > 0} aria-describedby={broken.length > 0 ? 'test-blocked' : undefined}
                onClick={() => setTested(true)}>{t('test.button')}</Button>
              {tested ? <Alert tone="info">{t('test.done')}</Alert> : null}
            </Card>

            <Card as="section" className={styles.panel} aria-labelledby="send-title">
              <h2 id="send-title" className={styles.panelTitle}>{t('send.title')}</h2>
              <p className={styles.muted}>{t('send.about')}</p>
              <Select label={t('send.segment')} value={plan.segmentId} disabled={waiting} onChange={(e) => setPlanPatch({ segmentId: e.target.value })}>
                <option value="">{t('send.choose')}</option>
                {segments.map((s) => <option key={s.id} value={s.id}>{(s.labels as Labels)[locale]}</option>)}
              </Select>
              <div className={styles.pair}>
                <TextField label={t('send.date')} type="date" dir="ltr" value={plan.date} min={now.date} disabled={waiting} onChange={(e) => setPlanPatch({ date: e.target.value })} />
                <TextField label={t('send.time')} type="time" dir="ltr" value={plan.time} disabled={waiting} min={slot.from} max={slot.to}
                  onChange={(e) => setPlanPatch({ time: e.target.value })} />
              </div>
              <ul className={styles.facts}>
                <li>{t('send.window', { from: slot.from, to: slot.to })}</li>
                <li>{t('send.consent')}</li>
                {template.id === subjectTest.templateId ? (
                  <li>
                    {t('send.abTest', { percent: subjectTest.testAudiencePercent, count: subjectTest.variants, hours: subjectTest.decideAfterHours })}{' '}
                    {t('send.abSubjects')}
                    <ul className={styles.subjects}>
                      {subjectTest.subjects.map((s) => (
                        <li key={s.en}>
                          {(['ar', 'en'] as const).map((l) => <span key={l} className={styles.subject}><bdi lang={l}>{s[l]}</bdi></span>)}
                        </li>
                      ))}
                    </ul>
                  </li>
                ) : null}
                <li>{t('send.approver')}</li>
              </ul>
              {waiting ? (
                <>
                  {onlineDemo() ? <Alert tone="info">{tg('notSaved')}</Alert> : <Alert tone="success">{t('send.requested')}</Alert>}
                  <Button variant="secondary" onClick={() => setApproval('none')}>{t('send.cancel')}</Button>
                </>
              ) : (
                <>
                  {missing.length > 0 ? (
                    <ul className={styles.missing} id="send-missing">
                      {missing.map((m) => <li key={m}>{m}</li>)}
                      {faults.map((i) => (
                        <li key={`${i.locale}-${i.blockId}-${i.code}`}>
                          <button type="button" className={styles.fix} onClick={() => goTo(i)}>{faultText(i)}</button>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  <Button disabled={missing.length > 0} aria-describedby={missing.length > 0 ? 'send-missing' : undefined}
                    onClick={() => setApproval('waiting')}>{t('send.request')}</Button>
                </>
              )}
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
