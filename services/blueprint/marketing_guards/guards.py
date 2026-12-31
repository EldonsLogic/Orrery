"""The guards of the marketing module (BPL-090, contracts/blueprint-modules.md). Each one refuses with `MarketingRefused`, and
any doubt or error is a refusal.

Who may see: the roles a person holds now, the tool definitions and the Blueprint of the applied revision. What a role may read
and which records lie in its places is the shared rule of the live feed (`services/operate/agui/rights.py`), used as it is."""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Iterable

# Appended, never inserted first, so these paths cannot shadow a module of the caller (Q-432). agui needs evstream.
for _p in (Path(__file__).resolve().parents[2] / "operate", Path(__file__).resolve().parents[1] / "events"):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))

from agui.ports import Principal  # noqa: E402
from agui.rights import Record, _inside, _readers, _reading  # noqa: E402
from toolapi.authorize import AppliedPlan  # noqa: E402
from validator.rules_module_cross import fixed_block_contrast_failures  # noqa: E402

from .placeholders import check, closed_list  # noqa: E402
from .refusals import MarketingRefused, closed  # noqa: E402


@dataclass(frozen=True)
class Campaign:
    """A campaign as its recipient list was frozen."""
    tenant_id: str
    segments: tuple  # the segments of the Blueprint it uses, whole, copied when the list was frozen
    recipients: tuple  # of `Record`: everybody on the frozen list, with the owner and the places they have now


class MarketingGuards:
    def __init__(self, plan: Callable[[str], Any], placeholders: Iterable[str] = ()):
        """`plan(tenant_id)`: `tenant_id`, `tools` and `blueprint` of the revision applied now, asked at every call.
        `placeholders`: the closed list of the marketing component, a constant in its code."""
        self._plan, self._known = plan, closed_list(placeholders)

    @closed("MKG-003")
    def members(self, person: Principal, segment_id: str, people: tuple | list) -> tuple:
        """Those of `people` (all members of the segment, found by code) that this person may see."""
        plan = self._applied(person)
        entity, scope = _view(plan, person, _segment(plan, segment_id))
        return _seen(plan, person, {entity: scope}, people)

    def member_count(self, person: Principal, segment_id: str, people: tuple | list) -> int:
        return len(self.members(person, segment_id, people))

    @closed("MKG-003")
    def recipients(self, person: Principal, campaign: Campaign) -> tuple:
        """Those on the frozen list that this person may see."""
        plan = self._applied(person)
        return _seen(plan, person, _views(plan, person, campaign), campaign.recipients)

    def reach(self, person: Principal, campaign: Campaign) -> int:
        return len(self.recipients(person, campaign))

    @closed("MKG-003")
    def check_approval(self, person: Principal, campaign: Campaign) -> None:
        """May this person approve this campaign, as frozen? Only a human (`_view`) with a role over the whole company for every
        segment: an approver sees everybody on the list, and the answer must not depend on who is on it. For the moment of the
        approval only; what a job checks when a planned send runs is condition 2 of the README."""
        plan = self._applied(person)
        try:
            views = _views(plan, person, campaign)
        except MarketingRefused:
            views = None
        if views is None or any(scope.type != "company" for scope in views.values()):
            raise MarketingRefused("MKG-002")
        if any(_rule(frozen) != _rule(_segment(plan, frozen["id"])) for frozen in campaign.segments):
            raise MarketingRefused("MKG-005")
        seen = _seen(plan, person, views, campaign.recipients)
        if not seen or len(seen) != len(campaign.recipients):  # empty, or somebody on it was deleted since
            raise MarketingRefused("MKG-004")

    @closed("MKG-007")
    def check_template(self, content: Any) -> None:
        """`content`: every text that goes out, as approved, before anything is filled in; saved blocks put in."""
        check(content, self._known)

    @closed("MKG-008")
    def check_email(self, content: Any, themes: dict) -> None:
        """`check_template`, and the contrast of the unsubscribe and footer blocks in the colours this email is drawn with:
        {"light", "dark"}, each with `text`, `surface` and `background`."""
        self.check_template(content)
        failures = fixed_block_contrast_failures(themes)
        if failures != []:
            raise MarketingRefused("MKG-008", where=", ".join(failures))

    def _applied(self, person: Principal) -> Any:
        """The plan of the person's company. Nobody is judged on roles that are malformed or that the company does not have."""
        if not isinstance(person, Principal) or not isinstance(person.role_ids, (tuple, list, set, frozenset)) \
                or not all(isinstance(t, str) and t for t in (person.tenant_id, person.subject, *person.role_ids)):
            raise MarketingRefused("MKG-003")
        plan = self._plan(person.tenant_id)
        known = [role["id"] for role in plan.blueprint["roles"]]
        if plan.tenant_id != person.tenant_id or any(known.count(role) != 1 for role in person.role_ids):
            raise MarketingRefused("MKG-003")
        return plan


def _segment(plan: Any, segment_id: str) -> dict:
    """The segment as it is now. One that is not there answers like one that is not for this person."""
    found = [s for s in plan.blueprint["modules"]["marketing"]["segments"] if s["id"] == segment_id]
    if len(found) != 1:
        raise MarketingRefused("MKG-001")
    return found[0]


def _view(plan: Any, person: Principal, *versions: dict) -> tuple:
    """(record type, the person's one scope on it) for a segment, given in one or two versions: frozen and now. One role has to
    hold all of it: named by every version, and a reader of the record type. If the person's roles that read it have different
    scopes, nothing is shown: scopes are never added up (RM-015). Only a verified human is a person here (Q-431, Q-672(a)): an
    agent, a service or a caller of no known kind sees nobody and approves nothing, whatever its roles are."""
    if person.kind != "human":
        raise MarketingRefused("MKG-001")
    named = [version.get("visibleToRoles") for version in versions]
    if not all(isinstance(roles, list) and all(isinstance(role, str) for role in roles) for roles in named):
        raise MarketingRefused("MKG-001")
    entity = plan.blueprint["modules"]["crm"]["entities"].get(versions[0].get("audience"))
    readers, held = _readers(_reading(list(plan.tools), entity)), frozenset(person.role_ids)
    scopes = {scope for role, scope in readers.items() if role in held}
    if not held.intersection(readers, *named) or len(scopes) != 1 or None in scopes:
        raise MarketingRefused("MKG-001")
    return entity, scopes.pop()


def _views(plan: Any, person: Principal, campaign: Campaign) -> dict:
    """Record type -> scope, for a person who may see every segment of the campaign, as it was frozen and as it is now."""
    if not isinstance(campaign, Campaign) or campaign.tenant_id != person.tenant_id \
            or not isinstance(campaign.segments, (tuple, list)) or not campaign.segments:
        raise MarketingRefused("MKG-001")
    return dict(_view(plan, person, frozen, _segment(plan, frozen["id"])) for frozen in campaign.segments)


def _rule(segment: dict) -> str:
    """What decides who is in a segment and who sees it: everything but its name. As text, so that 1 and true differ."""
    return json.dumps({key: value for key, value in segment.items() if key != "labels"}, sort_keys=True)


def _seen(plan: Any, person: Principal, views: dict, people: tuple | list) -> tuple:
    """The people inside the person's scope, without the title a caller may have left in: which fields the person may read is
    not known here. A list with a wrong, foreign or doubled entry is refused whole, also when the entry is out of the person's
    sight: dropping it would give a number that may be wrong, without a word."""
    if not isinstance(people, (tuple, list)) or not all(_sound(r, person.tenant_id, views) for r in people) \
            or len({(r.entity, r.id) for r in people}) != len(people):
        raise MarketingRefused("MKG-004")
    applied = AppliedPlan(plan.tenant_id, plan.tools, plan.blueprint["locations"])
    return tuple(replace(r, title="", title_field="") for r in people
                 if not r.deleted and _inside(applied, views[r.entity], r, person.subject))


def _sound(r: Any, tenant_id: str, views: dict) -> bool:
    return isinstance(r, Record) and r.tenant_id == tenant_id and r.entity in views and isinstance(r.id, str) and bool(r.id) \
        and isinstance(r.owner, str) and isinstance(r.places, tuple) and all(isinstance(p, str) for p in r.places) \
        and isinstance(r.deleted, bool)
