"""People for tests of what the metric layer computes: rights are not the subject, so each role may read everything."""
from metrics import Principal

RECORDS = ("sales_invoice", "credit_note", "payment")  # what the figures of the registry count


def reads_all(tenant, user, *roles):
    return Principal(tenant, user, frozenset(roles), frozenset((r, t) for r in roles for t in RECORDS))
