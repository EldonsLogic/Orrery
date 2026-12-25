"""CMP-047: what every `StepUpVerifier` must keep. A founder can approve a running roll-back again after the first one has
left only while the old sign-in can still be read (Q-947), and a call whose write was lost is made again with the same
statement. CMP-054 adds its real verifier to `VERIFIERS`; the tests use the port and the two steps below only. All data
is fictional."""
import pytest

from packupgrade.fakes import FakeStepUps
from pu_support import FDR, FDR2, T0, stamp

THIS, OTHER = "sha256:" + "1" * 64, "sha256:" + "2" * 64


class Fake:
    def __init__(self):
        self.port = FakeStepUps()

    def sign_in(self, ref, subject, statement):
        """`subject` signs in for exactly `statement`."""
        self.port.add(ref, subject, stamp(T0), statement)

    def remove(self, subject):
        """The identity service no longer knows this person as a founder or an accountant."""
        self.port.left.add(subject)


VERIFIERS = [Fake]


@pytest.fixture(params=VERIFIERS)
def v(request):
    out = request.param()
    out.sign_in("stepup:one", FDR, THIS)
    return out


def test_what_a_person_approved_stays_readable_after_they_left(v):
    assert v.port.spent_on("stepup:one", FDR) is None  # not spent yet
    assert v.port.consume("stepup:one", FDR, THIS) is True
    v.remove(FDR)
    assert v.port.spent_on("stepup:one", FDR) == THIS


def test_the_same_statement_is_accepted_again_and_no_other(v):
    assert [v.port.consume("stepup:one", FDR, x) for x in (THIS, THIS, OTHER, THIS)] == [True, True, False, True]
    assert v.port.spent_on("stepup:one", FDR) == THIS


def test_a_sign_in_for_one_statement_is_never_spent_on_another(v):
    assert v.port.consume("stepup:one", FDR, OTHER) is False and v.port.spent_on("stepup:one", FDR) is None
    assert v.port.consume("stepup:one", FDR, THIS) is True


def test_nobody_else_uses_or_reads_it(v):
    assert v.port.verify("stepup:one", FDR) == stamp(T0) and v.port.verify("stepup:one", FDR2) is None
    assert v.port.consume("stepup:one", FDR2, THIS) is False
    assert v.port.consume("stepup:one", FDR, THIS) is True and v.port.spent_on("stepup:one", FDR2) is None


def test_a_person_who_left_approves_nothing_new(v):
    v.remove(FDR)
    assert v.port.verify("stepup:one", FDR) is None and v.port.consume("stepup:one", FDR, THIS) is False
    assert v.port.spent_on("stepup:one", FDR) is None
