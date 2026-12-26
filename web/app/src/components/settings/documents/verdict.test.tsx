// @vitest-environment jsdom
// WEB-009: the screen's own pass or fail display for the buyer VAT number check.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../../../i18n';
import { DEFAULT_TEMPLATES, LoadRefused, SAVE_REFUSALS, createFakeDocumentTemplatesPort, createLatestBuyerVatCheck, type BuyerVatCode, type DocumentTemplatesPort } from '../../../settings/documents/port';
import { DocumentTemplatesEditor } from './DocumentTemplatesScreen';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  vi.unstubAllEnvs();
});

const portWith = (check: (sample: string) => Promise<unknown>): DocumentTemplatesPort => ({ ...createFakeDocumentTemplatesPort(), checkBuyerVat: check as DocumentTemplatesPort['checkBuyerVat'] });
const mount = async (locale: 'ar' | 'en', port: DocumentTemplatesPort) => {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]}>
        <DocumentTemplatesEditor port={port} initial={null} />
      </NextIntlClientProvider>,
    );
  });
  const card = host.querySelector('section[aria-labelledby="documents-buyer-vat"]') as HTMLElement;
  return {
    card,
    button: () => card.querySelector('button') as HTMLButtonElement,
    select: card.querySelector('select') as HTMLSelectElement,
    alert: () => card.querySelector('[role="alert"], [role="status"]') as HTMLElement | null,
  };
};
const check = (b: HTMLButtonElement) => act(async () => b.click());
const choose = (s: HTMLSelectElement, v: string) =>
  act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')!.set!.call(s, v);
    s.dispatchEvent(new Event('change', { bubbles: true }));
  });
const deferred = () => {
  let resolve!: (v: unknown) => void;
  const promise = new Promise((r) => (resolve = r));
  return { promise, resolve };
};

describe.each(['en', 'ar'] as const)('buyer VAT verdict on the screen (%s)', (l) => {
  const t = messages[l].documents.buyerVat;
  const cases: Array<[string, () => Promise<unknown>, BuyerVatCode]> = [
    ['ok', async () => 'ok', 'ok'],
    ['missing', async () => 'missing', 'missing'],
    ['invalid', async () => 'invalid', 'invalid'],
    ['unavailable', async () => 'unavailable', 'unavailable'],
    ['not_needed', async () => 'not_needed', 'not_needed'],
    ['type_unknown', async () => 'type_unknown', 'type_unknown'],
    ['country_closed', async () => 'country_closed', 'country_closed'],
    ['not_found', async () => 'not_found', 'not_found'],
    ['an unknown code', async () => 'yes', 'unavailable'],
    ['no code', async () => undefined, 'unavailable'],
    ['a thrown error', async () => { throw new Error('down'); }, 'unavailable'],
  ];
  it.each(cases)('%s: only ok and not_needed show a pass, everything else shows a failure in a role=alert', async (_name, fn, shown) => {
    const v = await mount(l, portWith(fn));
    expect(v.alert()).toBeNull();
    await check(v.button());
    const a = v.alert()!;
    expect(a).not.toBeNull();
    expect(a.textContent).toContain(t.result[shown]);
    if (shown === 'ok' || shown === 'not_needed') {
      expect(a.getAttribute('role')).toBe('status');
      expect(a.textContent).toContain(t.passed);
      expect(a.textContent).not.toContain(t.failed);
    } else {
      expect(a.getAttribute('role')).toBe('alert');
      expect(a.textContent).toContain(t.failed);
      expect(a.textContent).not.toContain(t.passed);
    }
  });

  it('one live region only: the result is not wrapped in another live region', async () => {
    const v = await mount(l, portWith(async () => 'unavailable'));
    await check(v.button());
    expect(v.card.querySelectorAll('[aria-live]')).toHaveLength(0);
    expect(v.card.querySelectorAll('[role="alert"], [role="status"]')).toHaveLength(1);
  });

  it('a verdict is not kept for another buyer, and comes back only for the buyer it was run for', async () => {
    const v = await mount(l, portWith(async () => 'ok'));
    await check(v.button());
    expect(v.alert()?.textContent).toContain(t.passed);
    await choose(v.select, 'missing');
    expect(v.alert()).toBeNull();
  });

  it('the old verdict disappears as soon as a new check starts, and the button works before settings load', async () => {
    const d = deferred();
    let n = 0;
    const v = await mount(l, portWith(() => (n++ === 0 ? Promise.resolve('ok') : (d.promise as Promise<unknown>))));
    await check(v.button());
    expect(v.alert()?.textContent).toContain(t.passed);
    await check(v.button());
    expect(v.alert()).toBeNull();
    await act(async () => d.resolve('invalid'));
    expect(v.alert()?.textContent).toContain(t.result.invalid);
  });
});

describe.each(['en', 'ar'] as const)('the online judge demo and the normal page (%s)', (l) => {
  const { buyerVat: t, save, saved } = messages[l].documents;
  const { notSaved } = messages[l].shell.group;
  const open = async (online: '1' | '') => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', online);
    return mount(l, createFakeDocumentTemplatesPort());
  };
  const pressSave = () => check([...host!.querySelectorAll('button')].find((b) => b.textContent === save)!);
  /** The words of the save status: the hidden live region and the message on the page. */
  const status = () => [...host!.querySelectorAll('[role="status"], [role="alert"]')].map((e) => e.textContent).filter(Boolean);

  it('demo: the card says that nothing is checked or kept, and says it again on every answer', async () => {
    const v = await open('1');
    expect(v.card.textContent).toContain(t.demoNote);
    expect(v.card.textContent).not.toContain(t.note);
    for (const [sample, code] of [['valid', 'ok'], ['missing', 'missing'], ['invalid', 'invalid']] as const) {
      await choose(v.select, sample);
      await check(v.button());
      expect(v.alert()!.textContent).toBe(t.demoAnswer + t.result[code]);
      expect(v.alert()!.getAttribute('role')).toBe('status');
    }
  });
  it('demo: the save status says that nothing was saved', async () => {
    await open('1');
    await pressSave();
    expect(status()).toEqual([notSaved, notSaved]);
  });
  it('normal page: the card and the save status have their own words and none of the demo', async () => {
    const v = await open('');
    expect(v.card.textContent).toContain(t.note);
    await check(v.button());
    expect(v.alert()!.textContent).toBe(t.passed + t.result.ok);
    await choose(v.select, 'missing');
    await check(v.button());
    expect(v.alert()!.textContent).toBe(t.failed + t.result.missing);
    await pressSave();
    expect(status()).toEqual([t.failed + t.result.missing, saved, saved]);
    for (const words of [t.demoNote, t.demoAnswer, notSaved]) expect(host!.textContent).not.toContain(words);
  });
});

describe('the real port has no list of samples', () => {
  it('the person types an invoice number, and that number is asked for', async () => {
    const asked: string[] = [];
    const v = await mount('en', { ...portWith(async (id) => (asked.push(id), 'missing')), samples: undefined });
    expect(v.select).toBeNull();
    expect(v.button().disabled).toBe(true);
    const field = v.card.querySelector('input')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, ' INV-2026-0014 ');
      field.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await check(v.button());
    expect(asked).toEqual(['INV-2026-0014']);
    expect(v.alert()?.textContent).toContain(messages.en.documents.buyerVat.result.missing);
  });
});

describe('saving on the screen', () => {
  const saveWith = async (l: 'ar' | 'en', port: DocumentTemplatesPort) => {
    const v = await mount(l, port);
    const button = (text: string) => [...host!.querySelectorAll('button')].find((b) => b.textContent === text);
    await check(button(messages[l].documents.save)!);
    return { ...v, button };
  };
  it.each(SAVE_REFUSALS.flatMap((code) => [['en', code] as const, ['ar', code] as const]))('%s: a refused save (%s) says what happened', async (l, code) => {
    const v = await saveWith(l, { ...createFakeDocumentTemplatesPort(), save: async () => ({ ok: false, code }) });
    expect(host!.querySelector('[aria-live="polite"] [role="alert"]')?.textContent).toBe(messages[l].documents.errors[code]);
    expect(Boolean(v.button(messages[l].documents.loadNewest))).toBe(code === 'conflict');
  });
  it('a refused logo of its own can be given up', async () => {
    const t = messages.en.documents;
    const port = createFakeDocumentTemplatesPort({ ...DEFAULT_TEMPLATES, logoAssetId: 'logo-sample-0001' });
    const v = await saveWith('en', port);
    await check(v.button(t.logo.useBranding)!);
    expect(v.button(t.logo.useBranding)).toBeUndefined();
    await check(v.button(t.save)!);
    expect(port.saved.map((s) => s.logoAssetId)).toEqual(['logo-sample-0001', null]);
  });
  describe.each(['en', 'ar'] as const)('a stored footer the page finds wrong (%s)', (l) => {
    const t = messages[l].documents;
    const open = async (footerText: { ar: string; en: string }, mayChange = true) => {
      const port = createFakeDocumentTemplatesPort({ ...DEFAULT_TEMPLATES, footerText }, mayChange);
      await mount(l, port);
      const save = () => [...host!.querySelectorAll('button')].find((b) => b.textContent === t.save);
      return { port, save, field: host!.querySelectorAll<HTMLInputElement>('input[dir]')[1]! };
    };
    it('too long: the page opens, names the problem at the field, and the shortened text is saved', async () => {
      const { port, save, field } = await open({ ar: 'نص', en: 'x'.repeat(201) });
      expect(host!.textContent).not.toContain(t.loadFailed);
      expect(field.value).toHaveLength(201);
      expect(host!.textContent).toContain(t.footer.invalid);
      expect(save()!.disabled).toBe(true);
      await act(async () => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, 'x'.repeat(200));
        field.dispatchEvent(new Event('input', { bubbles: true }));
      });
      expect(host!.textContent).not.toContain(t.footer.invalid);
      await check(save()!);
      expect(port.saved[0]!.documentHeader.footerText!.en).toHaveLength(200);
    });
    it('200 emoji are 200 characters: nothing is marked, and the field has no other count of its own', async () => {
      const { save, field } = await open({ ar: '😀'.repeat(200), en: '😀'.repeat(200) });
      expect(host!.textContent).not.toContain(t.footer.invalid);
      expect(save()!.disabled).toBe(false);
      expect(field.maxLength).toBe(-1);
    });
    it('a person who may not change it sees the settings without a correction they cannot make', async () => {
      const { save } = await open({ ar: '', en: 'x'.repeat(201) }, false);
      expect(host!.textContent).toContain(t.readOnly.title);
      expect(host!.textContent).not.toContain(t.footer.invalid);
      expect(host!.textContent).not.toContain(t.footer.both);
      expect(save()).toBeUndefined();
    });
  });
  it('an ended sign-in is named when the settings cannot be read', async () => {
    await mount('en', { ...createFakeDocumentTemplatesPort(), load: () => Promise.reject(new LoadRefused('session')) });
    expect(host!.textContent).toContain(messages.en.documents.errors.session);
  });
});

describe('the check does not wait for the template settings', () => {
  it('the button is enabled while the settings are still loading', async () => {
    const never = new Promise<never>(() => {});
    const port = { ...portWith(async () => 'ok'), load: () => never } as DocumentTemplatesPort;
    const v = await mount('en', port);
    expect(v.button().disabled).toBe(false);
  });
});

describe('an answer from an older check never replaces the latest one', () => {
  it('a late older answer resolves to null, the newest one keeps its code', async () => {
    const first = deferred();
    const second = deferred();
    const pending = [first, second];
    const run = createLatestBuyerVatCheck(portWith(() => pending.shift()!.promise));
    const a = run('valid');
    const b = run('missing');
    second.resolve('invalid');
    expect(await b).toBe('invalid');
    first.resolve('ok');
    expect(await a).toBeNull();
  });
});
