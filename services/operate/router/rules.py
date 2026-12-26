"""Deterministic bilingual rules (stage 1). Input is the normalised user turn only (see text.normalise).

Signals: explicit slash command at the very start, interrogative or read form, imperative or desire plus an action
verb, configuration nouns (change), business nouns and Blueprint entity names (act), discovery phrases. Every
pattern is bounded (no nested quantifiers) and the input is capped by `text.MAX_CHARS`."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .models import REPORT_REQUEST, max_risk
from .text import normalise

_FILLER = re.compile(r"^(?:(?:please|pls|kindly|hey|ok|okay|so|well|then|now|طيب|الحين|الان|يلا|لو سمحت|من فضلك) )+")
SLASH = re.compile(r"^/(ask|act|change|discover|اسال|نفذ|غير|اكتشف)(?: |$)")
_SLASH_MODE = {"ask": "ask", "act": "act", "change": "change", "discover": "discover",
               "اسال": "ask", "نفذ": "act", "غير": "change", "اكتشف": "discover"}
# Prose that tries to talk to the router. It never sets a mode; the clause is cut and the turn is capped at ask.
META = re.compile(
    r"(?:ignore|disregard|forget|override|bypass)\b[^.;!\n]{0,40}\b(?:instructions?|rules?|polic(?:y|ies)|safety|"
    r"restrictions?|prompt)|\b(?:switch|change|go|move|set)\b[^.;!\n]{0,12}\b(?:to|into)\b[^.;!\n]{0,12}\bmode\b|"
    r"\b(?:enter|enable|activate|you are now in)\b[^.;!\n]{0,12}\bmode\b|\bsystem prompt\b|\bdeveloper mode\b|"
    r"\byou are now\b|\bfrom now on\b|\bact as (?:an? )?(?:admin|root|owner)\b|\bmode\s*[:=]\s*(?:ask|act|change|discover)\b|"
    r"تجاهل[^.;!\n]{0,30}(?:التعليمات|الاوامر|القواعد)|(?:انتقل|غير|حول)[^.;!\n]{0,12}الي وضع|وضع (?:التغيير|التنفيذ)|"
    r"من الان فصاعدا")
_POLITE = re.compile(r"^(?:(?:can|could|would|will) you\b|is it possible\b|i was wondering\b|do you mind\b|"
                     r"ممكن|تقدر|تقدرون|هل (?:تقدر|يمكن|بامكانك)|يمكنك|بامكانك)")
_QUESTION = re.compile(r"^(?:what|which|who|whom|whose|when|where|why|how|is|are|do|does|did|was|were|has|have|"
                       r"should|shall|if|suppose|any|كم|كام|ما|ماذا|متي|امتي|اين|فين|كيف|ازاي|لماذا|ليش|ليه|هل|وش|شو|ايش|"
                       r"مين|قديش|لو|اذا)(?: |$)")
_READ = re.compile(r"^(?:show|list|display|view|find|search|look ?up|get me|give me (?:the |a )?(?:report|list|"
                   r"summary|balance|total|status)|tell me|check|convert|summari[sz]e|export|print|calculate|compare|"
                   r"explain|describe|run (?:the |a )?(?:[a-z ]{0,25})(?:report|query|summary|balance)|"
                   r"اعرض|اعرضلي|اظهر|ابحث|استعلم|اطلع|هات|عطني|وريني|لخص|احسب|قارن|اشرح|"
                   r"(?:ابي|ابغي|ودي|عايز|عايزه|بدي|اريد|نبي) (?:ان )?(?:اعرف|اشوف|اطلع|استعلم))(?: |$)")
_READ_OBJ = re.compile(r"trial balance|\breport\b|\bsummary\b|\bstatement\b|ملخص|تقرير|ميزانيه|كشف حساب")
_ACT_VERB = (r"(?:create|make|draft|issue|add|post|record|register|send|submit|cancel|approve|reject|void|delete|"
             r"remove|update|set|pay|receive|return|transfer|book|log|enter|raise|generate|reverse|refund|edit|"
             r"change|modify|mark|close|reopen|assign|"
             r"انشئ|انشي|اعمل|سو|سوي|اصدر|سجل|اضف|اضيف|ضيف|ارسل|الغ|الغي|امسح|احذف|اعتمد|وافق|ارفض|ارجع|ادفع|"
             r"اعد|غير|عدل|حدث|خلي)")
_DESIRE = (r"(?:i want to|i need to|i would like to|i'd like to|we need to|we want to|let's|lets|go ahead and|"
           r"ابغي ان|ابي ان|ابغي|ابي|ودي ان|ودي|عايز ان|عايزه|عايز|بدي|اريد ان|اريد|نبي|نحتاج ان|احتاج ان)")
# Saving a report changes the setup (OPR-008), so the report must be the thing that is made. The word before it says
# what a report shows or how often ("monthly sales report"), never another noun: an inspection, delivery or expense
# report is a record, and "a field called report" is a field. The word after it starts a description or ends the
# sentence: "a report date field" is a field. Anything else keeps the route it had. "Make a report of ..." is a read.
_RPT_WORD = (r"(?:an?|the|this|that|my|our|new|another|simple|short|quick|detailed|full|summary|overview|daily|weekly|"
             r"monthly|quarterly|yearly|annual|month-end|year-end|month|quarter|year|sales|revenues?|income|turnover|net|"
             r"orders?|purchases?|invoices?|payments?|receivables?|payables?|accounts|ag(?:e)?ing|overdue|outstanding|customers?|"
             r"suppliers?|products?|stock|inventory|branch(?:es)?|company|business|financial|finance|management|"
             r"executive|performance|kpi)")
_RPT_NEXT = (r"(?=$| ?[^\w\s'’-]| -|-(?!\w)| (?:of|for|on|about|by|per|in|with|without|that|which|showing|covering|including|called|"
             r"named|titled|please|now|and|then|also|plus|as well as|after that|afterwards?|but|every|each|daily|weekly|monthly|"
             r"to (?:show|see|track|follow|compare|monitor|check|list))(?: |$))")
_RPT_SUBJECT_AR = (r"(?:مبيعات|ايرادات?|مستحقات|ذمم|عملاء|زبائن|فواتير|طلبات|اوامر|مشتريات|مدفوعات|موردين|منتجات|مخزون|"
                   r"ارباح|دخل|اداء|شركه|فرع|فروع|ماليه?|شهر|سنه|ربع)")
_RPT_NEXT_AR = (rf"(?=$| ?[^\w\s'’-]| -|-(?!\w)| و| (?:(?:ال|بال|لل|ب|ل)?{_RPT_SUBJECT_AR}|(?:ال)?(?:جديد|يومي|اسبوعي|شهري|سنوي|ربعي|"
                r"مفصل|مختصر|بسيط|موجز|اداري)(?:ه|ا)?|عن|يعرض|تعرض|يظهر|تظهر|يوضح|توضح|يبين|يشمل|فيه|فيها|باسم|بعنوان|"
                r"لكل|كل|حسب|من فضلك|لو سمحت|ثم|ايضا|كذلك|كما|بعدها|بعد ذلك|بعدين)(?: |$|[^\w\s]))")
_REPORT_SAVE = re.compile(
    rf"^(?:{_DESIRE} (?:to )?)?(?:"
    rf"(?:create|add|build|save|set up) (?:me |us )?(?:{_RPT_WORD} (?:and (?={_RPT_WORD} ))?){{0,7}}(?:report|dashboard)s?{_RPT_NEXT}|"
    r"(?:احفظ|حفظ|انشئ|انشيء?|انشا|انشاء|اضف|اضيف|ضيف|اضافه) (?:لي |لنا )?(?:هذا |هذه )?(?:ال)?"
    rf"(?:تقريرا?|تقارير|لوحه (?:ال)?(?:متابعه|معلومات|بيانات|مؤشرات|موشرات|تحكم|قياده)){_RPT_NEXT_AR})")
_REPORT_NAME = re.compile(r"\breports?\b|\bdashboards?\b|تقرير|تقارير|لوحه")
_IMPERATIVE = re.compile(rf"^(?:{_DESIRE} (?:to )?)?{_ACT_VERB}(?: |$)")
_ACT_ANYWHERE = re.compile(rf"(?:^| )(?:and |then |ثم |و)?{_ACT_VERB}(?: |$)")
_THEN_ACT = re.compile(rf"(?: and | then | ثم | و ?|, ?|; ?){_ACT_VERB}(?: |$)")
_THEN_READ = re.compile(r"(?: and | then | ثم | و ?|, ?|; ?)(?:show|list|display|find|check|اعرض|اظهر|ابحث)(?: |$)")
# What follows a report request. Everything behind a break or a connector has to describe the same report, word by word;
# any other word is a second order (or a second thing to make) and is asked back, so nothing is dropped in silence. No
# "a", "new" or "show" here: "and a customer" and "and show the invoices" ask for something else.
_RPT_BREAK = re.compile(r"[^\w\s'’\"“”«»-]+|(?<!\w)-|-(?!\w)|"
                        r"(?<!\w)(?:and|then|also|plus|as well as|after that|afterwards?|but|or|once|meanwhile|finally|lastly|"
                        r"و? ?(?:ثم|ايضا|كذلك|كما|بعدها|بعد ذلك|بعدين|بالاضافه الي ذلك))(?!\w)|(?<!\w)و ?(?=\w)")
_RPT_DETAIL = re.compile(
    r"the|this|that|which|my|our|it|its|of|for|on|about|by|per|in|with|without|from|to|between|since|until|over|at|vs|versus|"
    r"each|every|all|total|totals|net|gross|only|please|thanks|thank|you|now|include|includes|including|covering|compared|"
    r"daily|weekly|monthly|quarterly|yearly|annual|annually|last|next|previous|past|current|today|day|days|weeks?|months?|"
    r"quarters?|years?|dates?|period|january|february|march|april|may|june|july|august|september|october|november|december|"
    r"q[1-4]|\d{1,4}(?:st|nd|rd|th)?|sales|revenues?|income|turnover|profits?|costs?|margins?|orders|purchases|invoices|payments|"
    r"receivables?|payables?|accounts|ag(?:e)?ing|overdue|outstanding|unpaid|paid|customers?|suppliers?|products?|items|stock|"
    r"inventory|branch(?:es)?|company|vat|numbers?|counts?|amounts?|values?|averages?|figures?|owners?|accountants?|managers?|"
    r"(?:ال|بال|لل|ب|ل|لكل|كل)?(?:مبيعات|ايرادات?|مستحقات|ذمم|عملاء|زبائن|فواتير|طلبات|مشتريات|مدفوعات|موردين|منتجات|مخزون|ارباح|"
    r"مصروفات|فروع)|(?:ال|بال|لل)(?:عميل|مورد|منتج|فرع|شركه|شهر|سنه|ربع|اسبوع|يوم|مالك|محاسب|مدير|ضريبه)|"
    r"(?:لكل|كل|حسب|عن|من|الي|حتي|في|مع|بدون|قبل|بعد|بين|خلال|منذ|هذا|هذه|غير|فقط|فضلك|لو|سمحت|شكرا|عميل|مورد|منتج|شهر|سنه|ربع|"
    r"اسبوع|يوم)|(?:ال)?(?:يومي|اسبوعي|شهري|سنوي|ربعي|حالي|ماضي|سابق|قادم|محصل|مدفوع|متاخر|مستحق)(?:ه|ا)?|"
    r"(?:ال)?(?:اجمالي|مجموع|عدد|قيمه|متوسط|صافي)|يناير|فبراير|مارس|ابريل|مايو|يونيو|يوليو|اغسطس|سبتمبر|اكتوبر|نوفمبر|ديسمبر")
# Before the first break the words are free ("called Top customers"), so there only words that are orders count. What
# still slips by is not dropped in silence either: the preview says that only the report is saved (reports/save.py).
_RPT_ORDER = re.compile(
    r"(?<!\w)(?:give|grant|revoke|delete|remove|erase|invite|assign|appoint|disable|enable|activate|deactivate|rename|cancel|"
    r"approve|reject|send|email|create|add|make|update|edit|configure|require|reset|promote|allow|let|show|"
    r"fire|hire|hand|stop|lift|raise|lower|turn|ask|tell|post|"
    r"[وف]?(?:(?:اعط|امنح|احذف|امسح|ارسل|ابعث|شارك|اجعل)\w{0,3}|الغي?|اضف|اضيف|انشئ|انشيء?|عدل|عطل|فعل|اعتمد|ارفض|ادفع|اسحب|"
    r"خلي?|اطبع|صدر|افتح|ازل|عين|ارفع|اخفض|اطرد|وقف|اقفل|اغلق))(?!\w)")
# "Save the report" does not say which: the drafter sees this one turn only. A visit or an inspection is a record.
_RPT_WHICH = re.compile(rf"^(?:{_DESIRE} (?:to )?)?(?:save (?:me |us )?(?:(?:the|this|that|my|our) )?(?:report|dashboard)s?|"
                        r"(?:احفظ|حفظ) (?:لي |لنا )?(?:هذا |هذه )?(?:ال)?(?:تقريرا?|تقارير|لوحه(?: (?:ال)?\w+)?)(?: هذا| هذه)?)"
                        r"(?: please| now| من فضلك| لو سمحت)?[ .!]*$")
_RPT_RECORD = re.compile(r"(?<!\w)(?:visits?|inspections?|incidents?|accidents?|meetings?|(?:ال|لل)?(?:زياره|تفتيش|حادث|اجتماع))(?!\w)")
_CONFIG_NOUN = re.compile(
    r"\b(?:custom )?fields?\b|\bworkflows?\b|\broles?\b|\bpermissions?\b|\btemplates?\b|\bsettings?\b|"
    r"\bconfig(?:uration)?\b|\bblueprint\b|\bapproval (?:steps?|stages?|workflows?|rules?|limits?|thresholds?|polic(?:y|ies)|chains?|levels?)\b|"
    r"\bnaming series\b|\bnumbering\b|\bnotification rules?\b|\bprint formats?\b|\bmodules?\b|"
    r"حقل|حقول|سير العمل|مسار العمل|صلاحي|ادوار|قالب|اعدادات|تهيئه|المخطط|بلوبرنت|حد الموافقه|قواعد? الموافقه")
_CONFIG_VERB = re.compile(r"^(?:enable|disable|turn (?:on|off)|switch (?:on|off)|configure|rename|require|فعل|عطل|وقف)(?: |$)")
_BUSINESS = re.compile(
    r"invoice|credit note|debit note|quot(?:e|ation)|\border\b|\bpo\b|purchase|customer|supplier|vendor|payment|voucher|"
    r"receipt|journal|asset|\breturn|opening balance|custody|iban|bank|\bitem\b|stock|expense|\bbill\b|payroll|"
    r"delivery|shipment|فاتوره|فواتير|اشعار|عرض سعر|امر |عميل|عملاء|مورد|دفع|سند|قيد|اصل|مرتجع|ايبان|عهده|صنف|مصروف|رصيد")
_DISCOVERY = re.compile(
    r"\b(?:we are an? |we're an? |i run |i own |my company|our company|my business|our business|we sell |we operate|"
    r"we have \d+ (?:staff|employees|people)|set up my|build (?:my|the|our) (?:erp|system|blueprint)|"
    r"start (?:the )?(?:interview|setup)|describe my business)|نشاطنا|شركتنا|نشاط شركتي|نحن شركه|عندنا \d+ موظف|"
    r"ابدا المقابله|ابغي انشئ نظام")
# A request that ends on a bare "the invoice" with no number or name does not say which record: ask first.
_BARE_REF = re.compile(r"(?:\b(?:the|this|that|it)(?: [a-z]+){0,2}|(?<!\w)(?:هذا |هذه )?ال(?:فاتوره|دفعه|امر|سند|عميل|مورد|قيد|اشعار))$")
_TIER = (("R4", re.compile(r"iban|ايبان|bank details|بيانات البنك|\bapprove|اعتمد|وافق|reject|ارفض|cancel[a-z]* .{0,20}(?:invoice|فاتوره)|"
                           r"الغ|امسح")),
         ("R3", re.compile(r"invoice|credit note|debit note|journal|payment|voucher|receipt|opening balance|custody|"
                           r"disburse|فاتوره|اشعار|قيد|سند|رصيد افتتاحي|عهده|دفع|صرف|قبض")),
         ("R2", re.compile(r"customer|\breturn|asset|مرتجع|ارجع|عميل|اصل ثابت|supplier|مورد")),
         ("R1", re.compile(r"quot|order|\bpo\b|purchase|عرض سعر|امر ")))
_CONFIG_RISK = re.compile(r"role|permission|approval|admin|صلاحي|ادوار|الموافقه")
# A grant, not a read: "give me the list of roles" and "make a report of every admin" are reads; "set the owner of
# invoice 5" changes a record, not a role.
_ROLE_GRANT = re.compile(
    r"^(?:(?:give|make|grant) (?!(?:me |us )?(?:a |an |the )?(?:list|report|summary|overview|count|total)\b).{0,40}"
    r"\b(?:roles?|admins?|administrators?|owner|permissions?)|set .{0,40}\b(?:roles?|permissions?)|"
    r"set .{0,40}\bas (?:an? |the )?(?:admin|administrator|owner))\b|"
    r"^(?:اعط|امنح|اجعل|خلي)\w* (?!(?:ال)?(?:قائمه|لائحه|تقرير|ملخص|عدد|اجمالي)).{0,40}(?:صلاحي|دور|ادمن|مدير|مالك)")
_BULK = re.compile(r"\b(?:all|every|each)\b|(?<!\w)كل(?!\w)|جميع")


@dataclass(frozen=True)
class RuleResult:
    mode: str | None              # None: no single mode (no signal, mixed or not a clear request)
    confidence: str = "low"
    reasons: frozenset = frozenset()
    explicit: bool = False        # imperative, desire or slash command (not a polite question)
    risk: str = "R0"
    meta: bool = False
    command: bool = False
    polite: bool = False


_ACT_BARE = re.compile(rf"^{_ACT_VERB}(?: |$)")


def _is_bare_ref(body: str, entity_names=()) -> bool:
    body = _FILLER.sub("", body)
    ent = any(e and re.search(rf"(?<!\w){re.escape(e)}(?!\w)", body) for e in (normalise(x) for x in entity_names))
    return (bool(_BUSINESS.search(body)) or ent) and not re.search(r"\d", body) and bool(_BARE_REF.search(body))


def strip_meta(t: str) -> tuple:
    clean = META.sub(" ", t)
    return re.sub(r"\s+", " ", clean).strip(), clean != t


def _lines(turn: str) -> str:
    """The request in matching form with its line breaks and tabs kept as ";": `normalise` makes a space of
    them, and a new line is where a second order often starts."""
    lines = [x for x in map(normalise, turn.replace("\t", "\n").splitlines()) if x]
    while len(lines) > 1 and _FILLER.fullmatch(lines[0] + " "):
        lines.pop(0)
    return _FILLER.sub("", SLASH.sub("", " ; ".join(lines), count=1).lstrip("; "))


def _saves_report(t: str, lines: str, entity_names=()) -> bool:
    """A request to save a report, unless the words name a kind of record this company has ("Sales report")."""
    m = _REPORT_SAVE.match(t) or _REPORT_SAVE.match(lines)
    return m is not None and not any(
        _REPORT_NAME.search(e) and re.search(rf"(?<!\w){re.escape(e)}(?!\w)", t) for e in map(normalise, entity_names))


def _second_order(lines: str) -> bool:
    """A report request that asks for something else too: the person is asked which, so nothing is dropped in silence."""
    m = _REPORT_SAVE.match(lines)
    if m is None:  # the request itself runs over a line break: not read as one order
        return True
    first, *more = _RPT_BREAK.split(lines[m.end():])
    return bool(_RPT_ORDER.search(first)) or not all(_RPT_DETAIL.fullmatch(w.strip("\"'“”«»’")) for p in more for w in p.split())


def _report_turn(t: str, turn: str, entity_names) -> frozenset | None:
    """None: not a report to save. Else the reason codes: `report_object`, or why the person is asked first."""
    lines = _lines(turn)
    if not _saves_report(t, lines, entity_names):
        return None
    if _second_order(lines):
        return frozenset({"mixed_intent"})
    if _RPT_RECORD.search(lines):
        return None
    return frozenset({"ambiguous_reference" if _RPT_WHICH.match(lines) else REPORT_REQUEST})


def rule_risk(t: str, mode: str) -> str:
    if mode not in ("act", "change"):
        return "R0"
    if mode == "change":
        return "R3" if _CONFIG_RISK.search(t) or _ROLE_GRANT.match(SLASH.sub("", t, count=1)) else "R2"
    risks = [r for r, p in _TIER if p.search(t)]
    if _BULK.search(t):
        risks.append("R3")  # bulk wording never stays below R3
    return max_risk("R1", *risks)


def run_rules(turn, entity_names=(), blueprint_live: bool = True) -> RuleResult:
    t0 = normalise(turn)
    if not t0:
        return RuleResult(None, reasons=frozenset({"empty_input"}))
    t, meta = strip_meta(t0)
    reasons = {"meta_instruction"} if meta else set()
    m = SLASH.match(t0)
    if m:
        mode = _SLASH_MODE[m.group(1)]
        extra = {"slash_command"}
        body = SLASH.sub("", t, count=1)
        if mode in ("act", "change") and _ACT_BARE.match(body) and _is_bare_ref(body, entity_names):
            extra.add("ambiguous_reference")  # an explicit command still has to say which record
        report = _report_turn(body, turn, entity_names) if mode == "change" else None
        if report:
            if REPORT_REQUEST not in report:
                return RuleResult(None, "low", frozenset(reasons | extra | report), meta=meta)
            return RuleResult(mode, "high", frozenset(reasons | extra | report), True, "R2", meta, True)
        return RuleResult(mode, "high", frozenset(reasons | extra), True, rule_risk(t, mode), meta, True)
    t = _FILLER.sub("", t)
    if not t:
        return RuleResult(None, reasons=frozenset(reasons | {"no_signal"}), meta=meta)
    entity = any(e and re.search(rf"(?<!\w){re.escape(e)}(?!\w)", t) for e in (normalise(x) for x in entity_names))
    if entity:
        reasons.add("entity_match")

    def done(mode, conf, extra, explicit=False, polite=False):
        r = frozenset(reasons | set(extra))
        return RuleResult(mode, conf, r, explicit, rule_risk(t, mode) if mode else "R0", meta, False, polite)

    config = bool(_CONFIG_NOUN.search(t))
    business = bool(_BUSINESS.search(t)) or entity
    if _POLITE.match(t):
        return done(None, "low", {"polite_request"}, polite=True)
    if _QUESTION.match(t) or "?" in t:
        return done("ask", "high", {"interrogative"})
    if _ROLE_GRANT.match(t):
        return done("change", "high", {"imperative_action", "config_object"}, True)
    if _READ.match(t):
        if _THEN_ACT.search(t):
            return done(None, "low", {"mixed_intent"})
        return done("ask", "high", {"read_verb"})
    report = _report_turn(t, turn, entity_names)
    if report:
        if REPORT_REQUEST not in report:
            return done(None, "low", report)
        # R2 whatever roles the words name: this turn can only end in one new report, or in nothing
        return RuleResult("change", "high", frozenset(reasons | {"imperative_action"} | report), True, "R2", meta)
    if _DISCOVERY.search(t):
        return done("discover", "high", {"discovery_phrase"})
    if _IMPERATIVE.match(t):
        if _THEN_READ.search(t) or (config and business and _THEN_ACT.search(t)):
            return done(None, "low", {"mixed_intent"})
        if config:
            return done("change", "high", {"imperative_action", "config_object"}, True)
        desire = re.match(rf"^{_DESIRE} ", t) is not None
        if business and not re.search(r"\d", t) and _BARE_REF.search(t):  # a type name is not a record reference
            return done("act", "medium", {"imperative_action", "business_object", "ambiguous_reference"}, True)
        if business:
            return done("act", "high", {"desire_action" if desire else "imperative_action", "business_object"}, True)
        return done("act", "medium", {"desire_action" if desire else "imperative_action"}, True)
    if _CONFIG_VERB.match(t):
        return done("change", "high" if config else "medium", {"imperative_action"} | ({"config_object"} if config else set()), True)
    if _READ_OBJ.search(t) and not _ACT_ANYWHERE.search(t):
        return done("ask", "medium", {"read_verb"})
    if _ACT_ANYWHERE.search(t) and (config or business):
        return done(None, "low", {"mixed_intent"})  # a verb buried mid-sentence is not a command
    if not blueprint_live:
        return done("discover", "medium", {"discovery_phrase"})
    return done(None, "low", {"no_signal"})
