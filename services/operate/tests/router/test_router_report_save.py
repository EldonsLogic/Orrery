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
    "Create a sales and receivables report", "Create the month-end revenue report, please", "Add a dashboard to track sales",
    "Create a report called Top customers", "أنشئ تقريرًا للمبيعات الشهرية", "أنشئ تقريراً بالإيرادات", "انشئ تقريرا شهريا",
    "أنشيء تقريرا عن المبيعات", "انشا تقرير الايرادات", "اريد ان انشئ تقريرا للمبيعات", "أريد إنشاء تقرير عن الإيرادات",
    "أنشئ تقارير المبيعات", "أضف تقريرًا جديدًا", "احفظ التقرير باسم مبيعات الشهر", "أنشئ لوحة معلومات",
    "/غير أنشئ تقريرًا للمبيعات", "أنشئ تقرير المبيعات الشهرية", "احفظ هذا التقرير", "ابغى اضيف تقرير جديد للإيرادات", "أضف لوحة متابعة للمبيعات",
    "/change create a report of revenue for the owner role"])
def test_saving_a_report_is_a_change_of_the_ordinary_change_risk(text):
    d = route(text)
    assert d.mode == "change" and d.requires_confirmation and "report_object" in d.reasons, d
    assert d.risk_hint == "R2"  # a role named as a reader is not a role change: the only outcome is a new report


@pytest.mark.parametrize("text", [
    "Show the report", "Run the trial balance report for October", "Give me a report of overdue invoices",
    "Make a report of every admin", "How do I create a report?", "Can you create a report?", "عطني تقرير الميزانية",
    "Create invoice and show the report", "Add a note to the report", "Create an expense report for Ahmed",
    "Add INV-0399 to the sales report", "Delete the sales report", "اعرض تقرير المبيعات",
    "Create an inspection report for site 4", "create a delivery report", "Add this report to invoice 5",
    "أضف تقرير زيارة", "أضف تقرير مصروفات لأحمد", "أنشئ تقريرًا مصروفات لأحمد", "أنشئ تقرير تفتيش للموقع 4",
    "أنشئ تقرير وصول الشحنة", "أضف لوحة السيارة"])
def test_other_words_about_reports_do_not_reach_the_save_path(text):
    d = route(text)
    assert "report_object" not in d.reasons and d.mode != "change", d


@pytest.mark.parametrize("text", [
    "Add a field called report date to the invoice", "Add a report date field to the shipment",
    "Add a new field named report number", "Add a field called report", "Add a field called sales report to the customer",
    "Create a report template", "/change add a report date field to invoices", "أضف حقل تاريخ التقرير إلى الفاتورة",
    "أضف حقلاً اسمه تقرير", "أضف حقل رقم التقرير"])
def test_a_field_with_report_in_its_name_stays_an_ordinary_change(text):
    d = route(text)
    assert d.mode == "change" and "report_object" not in d.reasons, d


@pytest.mark.parametrize("name,text", [
    ("Sales report", "Create a sales report for Ahmed"), ("Report", "Create a report for Ahmed"),
    ("تقرير المبيعات", "أنشئ تقرير المبيعات لأحمد")])
def test_a_record_type_this_company_calls_a_report_is_a_record(name, text):
    assert "report_object" in route(text).reasons
    d = route(text, RouteContext(entity_names=(name,)))
    assert "report_object" not in d.reasons and d.mode != "change", d


@pytest.mark.parametrize("text", ["Create a report of sales and delete customer 5",
                                  "Create a report of sales and show overdue invoices",
                                  "Create the report and give Ali the owner role",
                                  "/change create a report of sales and give Ali the owner role",
                                  "/change create a report of sales and delete the accountant role",
                                  "/change create a report of sales and show overdue invoices",
                                  "/غير أنشئ تقرير المبيعات وأعط علي دور المالك",
                                  "Create a sales report then email it to Ali",
                                  "أنشئ تقريرًا للمبيعات وأعط علي دور المالك", "أنشئ تقرير المبيعات ثم احذف العميل 5"])
def test_a_report_request_with_a_second_order_asks_first(text):
    d = route(text)
    assert d.abstain and d.mode == "ask" and "mixed_intent" in d.reasons


def test_before_go_live_a_report_request_belongs_to_the_interview():
    assert route("Create a report of monthly sales", RouteContext(blueprint_live=False)).mode == "discover"
