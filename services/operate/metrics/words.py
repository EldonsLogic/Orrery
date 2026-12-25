"""The computed figures as the person reads them, in English and Arabic, written by code and never by a model: one line
for each figure with its name, the month or day it is for, the part of the company it is limited to, currency and value.
Arabic is UNREVIEWED."""
from __future__ import annotations

from decimal import Decimal

# A metric without a name here is shown by its id.
METRIC_NAMES = {
    "sales.revenue": {"en": "Sales revenue", "ar": "إيرادات المبيعات"},
    "sales.revenue_net": {"en": "Sales revenue before VAT", "ar": "إيرادات المبيعات قبل ضريبة القيمة المضافة"},
    "sales.order_count": {"en": "Number of sales invoices issued", "ar": "عدد فواتير المبيعات الصادرة"},
    "finance.receivables_outstanding": {"en": "Receivables outstanding", "ar": "المستحقات غير المحصّلة"},
}
_WORDS = {
    "en": {"period": " in {}", "as_of": " on {}", "branch_id": ", only branch {}", "customer_id": ", only customer {}"},
    "ar": {"period": " في {}", "as_of": " في {}", "branch_id": "، الفرع {} فقط", "customer_id": "، العميل {} فقط"},
}
# Beside every figure without a branch or a customer: a limit that the person asked for and the model left out shows here.
WHOLE = {"en": "The figures cover the whole company.", "ar": "تشمل الأرقام الشركة كلها."}
# Beside every figure until a cancellation is written with its own date and taken off (OPR-047, ADR-0172).
NOT_OFF = {"en": "A cancelled document is not taken off yet.", "ar": "المستند الملغى لا يُخصم من الأرقام بعد."}


def figure_lines(results, branch: dict | None = None) -> dict:
    """`{"en", "ar"}` for results of `MetricService.get`; the same figure is told once. The currency stands before the
    value, so that a minus sign stays on its side of the number in Arabic text too. A parameter without words here
    raises: a line that leaves out what a figure is limited to would say too much. `branch`: its names, shown for the id."""
    out = {}
    for lang, words in _WORDS.items():
        lines = []
        for r in results:
            name = METRIC_NAMES.get(r["metric_id"], {}).get(lang, r["metric_id"])
            asked = {k: v for k, v in r["params"].items() if k != "currency"}
            if branch and "branch_id" in asked:
                asked["branch_id"] = branch[lang]
            when = "".join(words[k].format(asked[k]) for k in sorted(asked, key=list(words).index))
            amount = f"{Decimal(str(r['value'])):,}"
            lines.append(f"{name}{when}: " + (f"{r['currency']} {amount}" if r["currency"] else amount))
        out[lang] = "\n".join(dict.fromkeys(lines))
    return out
