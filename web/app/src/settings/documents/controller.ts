/**
 * Editor state for the document templates screen (WEB-009), outside React so the stale-result rules are testable
 * without a DOM (same pattern as the branding controller). One controller belongs to one tenant; `attach()`'s
 * cleanup makes every late result a no-op. Until `load()` succeeds nothing is editable, and a person who may not
 * change the settings cannot edit them at all.
 */
import { DEFAULT_TEMPLATES, LoadRefused, checkTemplate, type DocumentTemplatesPort, type DocumentTemplatesSettings, type SavedTemplates, type SaveRefusal } from './port';

export type SaveStatus = 'idle' | 'saving' | 'saved' | SaveRefusal;
export type DocumentTemplatesState = {
  settings: DocumentTemplatesSettings;
  /** The saved version the settings on screen were made from. */
  version: number;
  mayChange: boolean;
  status: SaveStatus;
  loaded: 'loading' | 'ready' | 'failed' | 'session';
};

export function createDocumentTemplatesController(port: DocumentTemplatesPort, initial: SavedTemplates | null) {
  let state: DocumentTemplatesState = { settings: DEFAULT_TEMPLATES, version: 0, mayChange: false, ...initial, status: 'idle', loaded: initial ? 'ready' : 'loading' };
  const subs = new Set<() => void>();
  let attached = false;
  let generation = 0;
  const set = (patch: Partial<DocumentTemplatesState>) => {
    state = { ...state, ...patch };
    subs.forEach((f) => f());
  };
  const editable = () => state.loaded === 'ready' && state.mayChange;
  const load = () => {
    const mine = ++generation;
    void port.load().then(
      (s) => attached && mine === generation && set({ ...s, loaded: 'ready' }),
      (e: unknown) => attached && mine === generation && set({ loaded: e instanceof LoadRefused ? e.code : 'failed' }),
    );
  };

  return {
    get: () => state,
    subscribe: (f: () => void) => {
      subs.add(f);
      return () => void subs.delete(f);
    },
    attach: () => {
      attached = true;
      if (state.loaded === 'loading') load();
      return () => {
        attached = false;
        generation++;
      };
    },
    /** Replaces what is on screen with the newest saved version. */
    reload() {
      set({ loaded: 'loading', status: 'idle' });
      load();
    },
    edit(patch: Partial<DocumentTemplatesSettings>) {
      if (editable()) set({ settings: { ...state.settings, ...patch }, status: state.status === 'saving' ? 'saving' : 'idle' });
    },
    /** True when the settings pass the same check the server runs. */
    valid: () => checkTemplate(state.settings),
    async save() {
      if (!editable() || state.status === 'saving' || !checkTemplate(state.settings)) return;
      const mine = generation;
      const sent = state.settings;
      set({ status: 'saving' });
      const r = await port.save(sent, state.version).catch(() => ({ ok: false as const, code: 'failed' as const }));
      if (!attached || mine !== generation) return;
      // What was typed while the save was on its way stays on screen, unsaved.
      if (r.ok) set(state.settings === sent ? { ...r.saved, status: 'saved' } : { version: r.saved.version, status: 'idle' });
      else set({ status: r.code });
    },
  };
}
export type DocumentTemplatesController = ReturnType<typeof createDocumentTemplatesController>;
