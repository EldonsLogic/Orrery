"""OPR-008: a request to save a report goes to the change path; asking for figures stays a read or an ordinary turn."""
import pytest

from router import IntentRouter, RouteContext

LIVE = RouteContext(entity_names=("Shipment",))


def route(text, ctx=LIVE):
    return IntentRouter().route(text, ctx)


@pytest.mark.parametrize("text", [
    "Create a report of monthly sales", "please add a new sales report", "Save this report", "Build me a dashboard",
    "I want to create a report that shows revenue and receivables", "Create a purchase order report",
    "Create a report for our company revenue", "Save a revenue report for the accountant role",
    "أنشئ تقرير المبيعات الشهرية", "احفظ هذا التقرير", "ابغى اضيف تقرير جديد للإيرادات", "أضف لوحة متابعة للمبيعات",
    "/change create a report of revenue for the owner role"])
def test_saving_a_report_is_a_change_of_the_ordinary_change_risk(text):
    d = route(text)
    assert d.mode == "change" and d.requires_confirmation and "report_object" in d.reasons, d
    assert d.risk_hint == "R2"  # a role named as a reader is not a role change: the only outcome is a new report


@pytest.mark.parametrize("text", [
    "Show the report", "Run the trial balance report for October", "Give me a report of overdue invoices",
    "Make a report of every admin", "How do I create a report?", "Can you create a report?", "عطني تقرير الميزانية",
    "Create invoice and show the report", "Add a note to the report", "Create an expense report for Ahmed",
    "Add INV-0399 to the sales report", "Delete the sales report", "اعرض تقرير المبيعات"])
def test_other_words_about_reports_do_not_reach_the_save_path(text):
    d = route(text)
    assert "report_object" not in d.reasons and d.mode != "change", d


@pytest.mark.parametrize("text", ["Create a report of sales and delete customer 5",
                                  "Create a report of sales and show overdue invoices"])
def test_a_report_request_with_a_second_order_asks_first(text):
    d = route(text)
    assert d.abstain and d.mode == "ask" and "mixed_intent" in d.reasons


def test_before_go_live_a_report_request_belongs_to_the_interview():
    assert route("Create a report of monthly sales", RouteContext(blueprint_live=False)).mode == "discover"
