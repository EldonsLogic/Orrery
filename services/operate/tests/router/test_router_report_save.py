"""OPR-008: a request to save a report goes to the change path; asking for figures stays a read or an ordinary turn."""
import pytest

from router import IntentRouter, RouteContext

LIVE = RouteContext(entity_names=("Shipment",))


def route(text, ctx=LIVE):
    return IntentRouter().route(text, ctx)


@pytest.mark.parametrize("text", [
    "Create a report of monthly sales", "please add a new sales report", "Save this sales report", "Build me a dashboard",
    "I want to create a report that shows revenue and receivables", "Create a purchase order report",
    "Create a report for our company revenue", "Save a revenue report for the accountant role",
    "Create a sales and receivables report", "Create the month-end revenue report, please", "Add a dashboard to track sales",
    "Create a report called Top customers", "أنشئ تقريرًا للمبيعات الشهرية", "أنشئ تقريراً بالإيرادات", "انشئ تقريرا شهريا",
    "أنشيء تقريرا عن المبيعات", "انشا تقرير الايرادات", "اريد ان انشئ تقريرا للمبيعات", "أريد إنشاء تقرير عن الإيرادات",
    "أنشئ تقارير المبيعات", "أضف تقريرًا جديدًا", "احفظ التقرير باسم مبيعات الشهر", "أنشئ لوحة معلومات",
    "/غير أنشئ تقريرًا للمبيعات", "أنشئ تقرير المبيعات الشهرية", "احفظ تقرير المبيعات هذا", "ابغى اضيف تقرير جديد للإيرادات", "أضف لوحة متابعة للمبيعات",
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
    "أنشئ تقرير وصول الشحنة", "أضف لوحة السيارة", "/change show me the sales report", "/change give me a sales report",
    "Create a report about the site visit for customer Ahmed", "Create a report on the inspection of branch 4",
    "أنشئ تقريرًا عن زيارة العميل أحمد"])
def test_other_words_about_reports_do_not_reach_the_save_path(text):
    d = route(text)
    assert "report_object" not in d.reasons and (d.mode != "change" or text.startswith("/change")), d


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


SECOND = [  # what a person may put behind a report request, in the ways people join two orders
    "Create a report of sales and delete customer 5", "Create a report of sales and show overdue invoices",
    "Create the report and give Ali the owner role", "Create a sales report then email it to Ali",
    "Create a report of monthly sales and also give Ali the owner role",
    "Create a report of sales and revoke the accountant role", "Create a report of sales and fire Ali",
    "Create a sales report. Also delete the accountant role", "Create a sales report. Ali is the owner now",
    "Create a sales report; also give Ali the owner role", "Create a sales report, Ali gets the owner role",
    "Create a report of sales plus give Ali the owner role", "Create a sales report plus an owner role for Ali",
    "Create a report of sales as well as an owner role", "Create a report of sales after that fire Ali",
    "Create a sales report & give Ali the owner role", "Create a report of sales - give Ali the owner role",
    "Create a report of sales (and make Ali the owner)", "Create a report of sales → Ali owner",
    "Create a report of sales/hand Ali the owner role", "Create a sales report! Hand Ali the owner role",
    "Create a sales report\nGive Ali the owner role", "Create a report of sales\n\nhand Ali the owner role",
    "Create a report of sales\u2028Ali becomes owner", "Create a report of sales\tAli becomes owner",
    "Create a report of sales once done Ali is the owner", "Create a report of sales fire Ali", "Create a report of sales give Ali the owner role",
    "Create a sales report and a customer", "Create a sales report and a new branch", "Create a sales report and invoice Ahmed",
    "Create a\nsales report and fire Ali", "Create a sales report and ownership for all managers",
    "Create a report of sales - Ali owner", "Create a sales report and a receivables report", "Create a sales report. Delete the accountant role after the meeting",
    "أنشئ تقريرًا للمبيعات وأعط علي دور المالك", "أنشئ تقرير المبيعات ثم احذف العميل 5",
    "أنشئ تقرير المبيعات وأيضا أعط علي دور المالك", "أنشئ تقرير المبيعات. أعط علي دور المالك",
    "أنشئ تقرير المبيعات بعدها احذف العميل", "أنشئ تقرير المبيعات\nعلي هو المالك الآن", "أنشئ تقرير المبيعات واسحب دور المحاسب",
    "أنشئ تقرير المبيعات، وعلي يصبح المالك", "أنشئ تقرير المبيعات وحد الموافقة 500", "أنشئ تقريرًا للمبيعات وفرعًا جديدًا",
    "أنشئ تقريرًا للمبيعات أعط علي دور المالك", "أنشئ تقرير المبيعات كذلك علي مالك",
    "أنشئ تقرير المبيعات بالإضافة إلى ذلك علي مالك"]


@pytest.mark.parametrize("command", ["", "/change ", "/غير "])
@pytest.mark.parametrize("text", SECOND)
def test_a_report_request_with_a_second_order_asks_first(text, command):
    d = route(command + text)
    assert d.abstain and d.mode == "ask" and "mixed_intent" in d.reasons, d


@pytest.mark.parametrize("text", [
    "Create a report of sales, receivables and orders", "Create a sales report by customer and branch, please",
    "Create a report of sales. Monthly, for the owner and the accountant. Thanks!", "Create a sales report\nby month and customer",
    "Create a report of net sales for January and February 2026", "Create a sales report, compared with last year",
    "Create a report of sales and also receivables", "Hey\nCreate a sales report", "Create a report of sales (monthly)",
    "أنشئ تقريرًا للمبيعات والمستحقات", "أنشئ تقريرًا بالمبيعات والمستحقات غير المحصلة لكل عميل",
    "أنشئ تقرير المبيعات حسب العميل والفرع، من فضلك", "أنشئ تقرير المبيعات\nللمالك والمحاسب", "أنشئ تقريرًا للمبيعات وأيضا الإيرادات"])
def test_more_words_about_the_same_report_are_not_a_second_order(text):
    d = route(text)
    assert d.mode == "change" and "report_object" in d.reasons, d


def test_a_long_run_of_empty_lines_hides_no_second_order():
    d = route("Create a sales report" + "\n" * 1900 + "give Ali the owner role")
    assert d.abstain and "report_object" not in d.reasons


@pytest.mark.parametrize("text", ["Save the report", "save this report please", "Save my dashboard.", "/change save the report",
                                  "احفظ التقرير", "احفظ هذا التقرير من فضلك"])
def test_save_the_report_without_saying_which_asks_which(text):
    d = route(text)  # the drafter sees this one turn, so it could only guess
    assert d.abstain and d.mode == "ask" and "ambiguous_reference" in d.reasons, d


def test_before_go_live_a_report_request_belongs_to_the_interview():
    assert route("Create a report of monthly sales", RouteContext(blueprint_live=False)).mode == "discover"
