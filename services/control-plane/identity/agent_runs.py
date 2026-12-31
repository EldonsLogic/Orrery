"""Who may write grants, schedules and runs of agents, and the second check of a run (PLT-056, Q-853, Q-936; Proposed
ADR-0120 item 7).

Every method takes the caller's raw token and verifies it now; the company and the person come from that verified side or
from a stored row. The runtime's service account starts runs, and nothing else. Before a run exists it is compared with
what identity reads itself: for a scheduled run the schedule its owner confirmed here with their own session, for a chat
run the person's live session and the thread. The runtime also names whom and what it means to run; a difference refuses.
So a runtime that was broken into can start a due slot of a confirmed schedule, or a run in the open thread of a person
whose token passes through it, and nothing for anybody else (the risk named in Q-936).

No route calls this module, and it needs the host for what it cannot do: keep the store's file from every other account
of the machine, and carry the calls between processes. Every decision is audited; a token is never in it."""

import hashlib
import json
import secrets
from contextlib import contextmanager
from typing import Callable, Optional

from .agent_store import STOPPED, AgentStore, ConfirmedSchedule
from .agent_tokens import DATA_CLASSES, AgentGrant, AgentRunConfig, _check_principal, _current_grant
from .errors import IdentityError
from .models import PrincipalKind, Realm
from .policy import is_company_owner_or_admin
from .run_registry import AgentRun, RunStatus
from .service import IdentityService
from .tokens import _is_int, _is_str

MAX_ID = 200
SLOT_SLACK = 60  # seconds a slot may still start after the next one is due
HOW = {"completed": RunStatus.FINISHED, "failed": RunStatus.FINISHED, "cancelled": RunStatus.CANCELLED,
       "killed": RunStatus.CANCELLED, "revoked": RunStatus.CANCELLED}


def grant_digest(grant: AgentGrant) -> str:
    """What an approval is bound to: every field, the next version included, so it fits one change once (TC-14)."""
    return hashlib.sha256(json.dumps(sorted(vars(grant).items()), ensure_ascii=True).encode()).hexdigest()


def new_grant_id() -> str:
    """Made when a new grant is proposed, so that its approval can name it."""
    return "gr_" + secrets.token_urlsafe(16)


def _ids(*values) -> None:
    if not all(_is_str(v) and len(v) <= MAX_ID for v in values):
        raise IdentityError("IDN-051")


def _show(value) -> str:
    return value[:40] if _is_str(value) else "-"


class AgentRunDesk:
    """`approved(tenant, person, digest) is True` says that exactly this grant passed its approval (AP-PERM-01, OPR-007);
    without it nobody writes a grant. It gives each yes once. `max_grant_s` is the longest lifetime of a grant, the founders' decision D-3:
    without it nobody does either. `thread_of(tenant, thread)` gives (person, agent) of a chat thread from a store that the
    runtime cannot write; without it no chat run starts."""

    def __init__(self, identity: IdentityService, cfg: AgentRunConfig, store: AgentStore, *,
                 max_grant_s: Optional[int] = None, approved: Optional[Callable] = None,
                 thread_of: Optional[Callable] = None):
        if not (isinstance(identity, IdentityService) and isinstance(cfg, AgentRunConfig) and isinstance(store, AgentStore)):
            raise IdentityError("IDN-051")
        self.identity, self.cfg, self.store = identity, cfg, store
        self.max_grant_s, self.approved, self.thread_of = max_grant_s, approved, thread_of

    # -- who asks -----------------------------------------------------------------------------------------------------
    def _service(self, ctx, token, allowed) -> str:
        caller = self.identity.verify_service_token(token)
        ctx["subject"] = caller.subject
        if caller.kind is not PrincipalKind.SERVICE or not caller.subject or caller.subject not in allowed:
            raise IdentityError("IDN-070", "service_not_allowed")
        return caller.subject

    def _person(self, ctx, token, tenant):
        claims = self.identity.verify_customer_token(token, tenant)
        if claims.kind is not PrincipalKind.HUMAN:
            raise IdentityError("IDN-070")
        ctx["subject"] = claims.subject
        return claims

    def _may_stop(self, ctx, tenant, owner_of, person_token, service_token) -> None:
        """Its owner, an owner or admin of the whole company, or the control plane."""
        if (person_token is None) == (service_token is None):
            raise IdentityError("IDN-051")
        if service_token is not None:
            self._service(ctx, service_token, self.cfg.control_staff_ids)
            return
        claims = self._person(ctx, person_token, tenant)
        row = owner_of()
        if (row is None or row.owner_id != claims.subject) and not is_company_owner_or_admin(
                self.identity.caller_roles(claims, tenant)):
            raise IdentityError("IDN-080")

    # -- grants ---------------------------------------------------------------------------------------------------------
    def write_grant(self, person_token, tenant, *, grant_id, agent_id, max_data_class, expires_at) -> AgentGrant:
        """New when the id was never used; else a change, a renewal or the way back from a stop. The caller becomes or
        is its owner. Any open run of the grant ends, so none goes on with other rights than it started with (Q-935)."""
        with self.identity.decision("agent_grant.write", Realm.CUSTOMER, None, None,
                                    f"grant={_show(grant_id)} agent={_show(agent_id)}") as ctx:
            who, now = self._person(ctx, person_token, tenant), self.identity.now()
            ctx["tenant"] = tenant
            _ids(grant_id, agent_id)
            if (not _is_int(self.max_grant_s) or not _is_int(expires_at) or max_data_class not in DATA_CLASSES
                    or not now < expires_at <= now + self.max_grant_s):
                raise IdentityError("IDN-051")
            old = self.store.get_grant(tenant, grant_id)
            if old is not None and (old.owner_id != who.subject or old.agent_id != agent_id):
                raise IdentityError("IDN-077", "grant_unknown")
            new = AgentGrant(tenant, agent_id, grant_id, old.version + 1 if old else 1, True, max_data_class,
                             who.subject, expires_at)
            try:
                yes = self.approved(tenant, who.subject, grant_digest(new)) is True
            except Exception:
                yes = False
            if not yes:
                raise IdentityError("IDN-077", "not_approved")
            self.store.put_grant(new)
            ctx["detail"] = f"grant={new.grant_id} gver={new.version} agent={_show(agent_id)} exp={expires_at}"
            return new

    def stop_grant(self, tenant, grant_id, state, *, person_token=None, service_token=None) -> None:
        """Returns once the stop is on the disk, with a new version and the grant's open runs ended (ALP-022)."""
        with self.identity.decision("agent_grant.stop", Realm.STAFF if person_token is None else Realm.CUSTOMER, None,
                                    None, f"grant={_show(grant_id)} state={_show(state)}") as ctx:
            self._may_stop(ctx, tenant, lambda: self.store.get_grant(tenant, grant_id), person_token, service_token)
            ctx["tenant"] = tenant
            _ids(tenant, grant_id)
            if state not in STOPPED:
                raise IdentityError("IDN-051")
            self.store.stop_grant(tenant, grant_id, state)

    # -- schedules -------------------------------------------------------------------------------------------------------
    def confirm_schedule(self, person_token, tenant, *, schedule_id, version, agent_id, start_at, cadence_s) -> None:
        """The owner's own yes to a schedule, from their live session, on their own active grant. The runtime has no such
        token of its own, so it cannot make a schedule to run."""
        with self.identity.decision("agent_schedule.confirm", Realm.CUSTOMER, None, None,
                                    f"schedule={_show(schedule_id)} agent={_show(agent_id)}") as ctx:
            who, now = self._person(ctx, person_token, tenant), self.identity.now()
            ctx["tenant"] = tenant
            _ids(schedule_id, agent_id)
            if not all(_is_int(v) for v in (version, start_at, cadence_s)) or version < 1 or cadence_s < 1:
                raise IdentityError("IDN-051")
            grant = self._grant_for(tenant, agent_id, now)
            if grant.owner_id != who.subject:
                raise IdentityError("IDN-077", "owner_mismatch")
            self.store.put_schedule(ConfirmedSchedule(tenant, schedule_id, who.subject, agent_id, grant.grant_id, version,
                                                      start_at, cadence_s))

    def stop_schedule(self, tenant, schedule_id, *, person_token=None, service_token=None) -> None:
        with self.identity.decision("agent_schedule.stop", Realm.STAFF if person_token is None else Realm.CUSTOMER, None,
                                    None, f"schedule={_show(schedule_id)}") as ctx:
            self._may_stop(ctx, tenant, lambda: self.store.schedule(tenant, schedule_id), person_token, service_token)
            ctx["tenant"] = tenant
            _ids(tenant, schedule_id)
            self.store.stop_schedule(tenant, schedule_id)

    def _grant_for(self, tenant, agent_id, now) -> AgentGrant:
        grant = self.store.grant_of_agent(tenant, agent_id)
        if grant is None:
            raise IdentityError("IDN-077", "grant_unknown")
        return _current_grant(self.store, tenant, agent_id, grant.grant_id, grant.version, now)

    # -- runs -------------------------------------------------------------------------------------------------------------
    def start_scheduled(self, runtime_token, *, tenant, schedule_id, version, slot, agent_id, on_behalf_of) -> AgentRun:
        """The row is on the disk when this returns: the runtime makes its first model or tool call after that. `version`
        is the scheduler's own, which may have moved on since the owner confirmed (a pause, a reset); the id has it."""
        with self._starting(runtime_token, tenant, agent_id, on_behalf_of, f"schedule={_show(schedule_id)}") as (ctx, me, now):
            _ids(tenant, schedule_id, agent_id, on_behalf_of)
            if not _is_int(version) or not _is_int(slot) or version < 1:
                raise IdentityError("IDN-051")
            sch = self.store.schedule(tenant, schedule_id)
            if sch is None:
                raise IdentityError("IDN-079", "schedule_unknown")
            if not sch.active:
                raise IdentityError("IDN-079", "schedule_off")
            if sch.agent_id != agent_id or sch.owner_id != on_behalf_of or version < sch.version:
                raise IdentityError("IDN-079", "run_mismatch")
            if slot < 0 or not 0 <= now - sch.start_at - slot * sch.cadence_s < sch.cadence_s + SLOT_SLACK:
                raise IdentityError("IDN-079", "slot_not_due")
            grant = self._grant_for(tenant, agent_id, now)
            if grant.grant_id != sch.grant_id or grant.owner_id != sch.owner_id:
                raise IdentityError("IDN-077", "owner_mismatch")
            member = self.identity.active_membership(sch.owner_id, tenant)
            return self._write(ctx, AgentRun(tenant, f"srun_{schedule_id}_v{version}_{slot}", me, agent_id, grant.grant_id,
                                             grant.version, sch.owner_id, member.session_version, None, now,
                                             schedule_id=schedule_id), now, sch)

    def start_chat(self, runtime_token, person_token, *, tenant, thread_id, agent_id, on_behalf_of) -> AgentRun:
        """`person_token` is the raw access token of the person who asked, verified here and now: person, session and
        session version come from it (Q-853)."""
        with self._starting(runtime_token, tenant, agent_id, on_behalf_of, f"thread={_show(thread_id)}") as (ctx, me, now):
            _ids(tenant, thread_id, agent_id, on_behalf_of)
            who = self.identity.verify_customer_token(person_token, tenant)
            if who.kind is not PrincipalKind.HUMAN:
                raise IdentityError("IDN-070")
            try:
                thread = self.thread_of(tenant, thread_id)
            except Exception:
                raise IdentityError("IDN-078", "thread_lookup") from None
            if who.subject != on_behalf_of or thread != (who.subject, agent_id):
                raise IdentityError("IDN-079", "run_mismatch")
            grant = self._grant_for(tenant, agent_id, now)
            return self._write(ctx, AgentRun(tenant, "crun_" + secrets.token_urlsafe(16), me, agent_id, grant.grant_id,
                                             grant.version, who.subject, who.session_version, thread_id, now,
                                             session_id=who.session_id), now)

    def end(self, service_token, tenant, run_id, how) -> bool:
        """Returns once the end is on the disk; only then is it reported. False: it had ended before, and that stands."""
        with self.identity.decision("agent_run.end", Realm.STAFF, None, None,
                                    f"run={_show(run_id)} how={_show(how)}") as ctx:
            me = self._service(ctx, service_token, self.cfg.control_staff_ids | {self.cfg.runtime_staff_id})
            _ids(tenant, run_id)
            ctx["tenant"] = tenant
            if not isinstance(how, str) or how not in HOW:
                raise IdentityError("IDN-051")
            return self.store.end_run(tenant, run_id, HOW[how], how,
                                      runtime_id=None if me in self.cfg.control_staff_ids else me)

    def sweep(self, service_token) -> tuple:
        """Ends the runs whose process is gone. One record for each, in its company's log."""
        with self.identity.decision("agent_run.sweep", Realm.STAFF, None, None) as ctx:
            me = self._service(ctx, service_token, self.cfg.control_staff_ids | {self.cfg.runtime_staff_id})
            gone = self.store.sweep(self.identity.now())
            for run in gone:
                self.identity.audit.record(at=self.identity.now(), action="agent_run.swept", decision="allow", code="OK",
                                           realm=Realm.STAFF.value, subject=me, tenant=run.tenant_id,
                                           detail=f"run={_show(run.run_id)}")
            ctx["detail"] = f"ended={len(gone)}"
            return gone

    @contextmanager
    def _starting(self, runtime_token, tenant, agent_id, on_behalf_of, what):
        """The runtime is verified before anything about a company is read."""
        with self.identity.decision("agent_run.start", Realm.STAFF, None, None,
                                    f"agent={_show(agent_id)} obo={_show(on_behalf_of)} {what}") as ctx:
            me = self._service(ctx, runtime_token, {self.cfg.runtime_staff_id})
            ctx["tenant"] = tenant if _is_str(tenant) else None
            yield ctx, me, self.identity.now()

    def _write(self, ctx, run: AgentRun, now: int, schedule=None) -> AgentRun:
        _check_principal(self.identity.repo, run.tenant_id, run.on_behalf_of, run.obo_session_version)
        self.store.start_run(run, now, schedule)
        ctx["detail"] = f"run={_show(run.run_id)} grant={_show(run.grant_id)} obo={_show(run.on_behalf_of)}"
        return run
