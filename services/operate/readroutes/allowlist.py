"""Reviewed served-metric allow-list and department assignment (ADR-0126 item 12). The same for every tenant.

A metric added to the registry is not served by the report and department routes until it is added here by a
reviewed change. Only aggregate money or count totals. Payroll, salary, HR and identity-document metrics are not
added until a recorded privacy review (OPR-026 conditions). The Blueprint has no department-home definition yet,
so this list also assigns each allowed metric to one department; a department with no metric is absent for
every caller."""

DEPARTMENTS = ("sales", "purchasing", "inventory", "accounting")  # closed DepartmentId set, in list order

SERVED_METRICS = {
    "sales.revenue": "sales",
    "sales.revenue_net": "sales",
    "sales.order_count": "sales",
    "finance.receivables_outstanding": "accounting",
}

# Quick actions per department: i18n keys and Blueprint entity ids from reviewed data. None reviewed yet.
QUICK_ACTIONS: dict = {}
