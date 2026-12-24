// The single write path for the record screens. PLACEHOLDER: waiting for the tool API gateway (PLT-009).
// It returns a fixed result. It never stores, logs, sends or even reads `values`: nothing leaves the page.
// Exception (WEB-062): in the demo build, customer and sales order writes are kept in this tab (demoStore).
import { executable, type ActionModel } from './actions';
import { demoEntity, demoSave } from './demoStore';
import type { RowError } from './importModel';

export type SubmitRequest = {
  entityId: string;
  recordId?: string;
  action: ActionModel;
  /** The workspace the demo store keeps records under. */
  scope?: string;
  /** Typed for the future gateway call; read only by the demo store. */
  values: Readonly<Record<string, string>>;
  /** Bulk import (WEB-024): one value map per row; the gateway call will take them in one idempotent request. Unused here. */
  rows?: ReadonlyArray<Readonly<Record<string, string>>>;
};
export type SubmitResult =
  | { status: 'waiting_for_gateway' } | { status: 'refused' } | { status: 'saved_demo'; recordId: string }
  | { status: 'not_kept' } // this browser has no room left, or allows no storage: nothing was saved
  | { status: 'invalid'; errors: ReadonlyArray<Pick<RowError, 'fieldId' | 'code'>>; row?: number }; // the fields to correct, and of which of the `rows`
/** The write path of a screen, when it is not `submitAction`: the judge demo's own records (planData.ts). */
export type Save = (request: SubmitRequest) => Promise<SubmitResult>;

// TODO(PLT-009): replace the body with the gateway call (idempotency key, caller from the session, audit id).
export async function submitAction(request: SubmitRequest): Promise<SubmitResult> {
  if (!executable(request.action)) return { status: 'refused' }; // R3/R4 and non-agent-creatable: never run by the UI
  const { entityId, recordId, action, values, scope, rows } = request;
  if (scope && !rows && (action.kind === 'create' || action.kind === 'edit') && demoEntity(entityId)) {
    const saved = demoSave(scope, entityId, recordId, values);
    return saved ? { status: 'saved_demo', recordId: saved } : { status: 'refused' };
  }
  return { status: 'waiting_for_gateway' };
}
