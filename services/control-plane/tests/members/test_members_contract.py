"""contracts/member-routes.json is what the browser, the gateway and this module agree on (ADR-0159). The web tests read
the same file (`web/app/src/settings/users/httpPort.test.ts`)."""
import json
from pathlib import Path

from members_support import A, ACCOUNTANT, SALES

from identity import Channel, Membership
from members import directory
from members.routes import STATUS

DOC = json.loads((Path(__file__).resolve().parents[4] / "contracts" / "member-routes.json").read_text(encoding="utf-8"))


def test_the_example_is_what_the_route_answers(w):
    w.held[(A, "p-sales")] = (SALES, ACCOUNTANT)
    w.repo.put_membership(Membership("p-gone", A))
    w.may[(A, "p-admin")] = frozenset({"member.invite"})
    w.invite("new@example.test", by="p-admin")
    w.t += 1
    w.invites.create(w.claims("p-owner"), A, Channel("phone", "+966500000001"))
    w.repo.remove_membership_recording_version("p-admin", A)
    assert w.routes.list(w.claims("p-owner")) == (200, DOC["example"])


def test_the_codes_and_limits_are_the_ones_of_the_route():
    assert DOC["refusals"] == STATUS
    assert DOC["responseHeaders"] == {"Cache-Control": "no-store"}  # the gateway sends it; tested there with the routes
    assert DOC["limits"] == {"members": directory.MAX_MEMBERS, "invites": directory.MAX_INVITES, "roles": directory.MAX_ROLES,
                             "name": directory.MAX_NAME, "address": directory.MAX_ADDRESS,
                             "rolesPerMember": directory.MAX_HELD, "placesPerRole": directory.MAX_PLACES}
