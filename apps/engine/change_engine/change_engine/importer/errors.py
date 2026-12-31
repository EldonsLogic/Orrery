"""Importer domain messages; Arabic terminology awaits ADR-0033 native review."""
MESSAGES = {
    "IMP-SCHEMA": ("Invalid import schema or field mapping.", "مخطط الاستيراد أو ربط الحقول غير صالح."),
    "IMP-NUMBER": ("Invalid exact amount or quantity.", "المبلغ الدقيق أو الكمية غير صالحين."),
    "IMP-PRECISION": ("An amount exceeds the currency precision.", "يتجاوز المبلغ الدقة العشرية للعملة."),
    "IMP-CURRENCY": ("Batch currency does not match the company functional currency.", "عملة الدفعة لا تطابق العملة الوظيفية للشركة."),
    "IMP-LIMIT": ("Import size limit exceeded.", "تم تجاوز حد حجم الاستيراد."),
    "IMP-FORMULA": ("Spreadsheet formula content is blocked.", "تم حظر محتوى صيغ جدول البيانات."),
    "IMP-DUPLICATE": ("Two records use the same code or name, or differ only in capitals, spaces or digits. Change one of them.",
                      "سجلان يستخدمان الرمز أو الاسم نفسه، أو يختلفان فقط في الأحرف الكبيرة أو المسافات أو الأرقام. غيّر أحدهما."),
    "IMP-REPORT": ("Prevalidation is missing, stale or requires owner review.", "التحقق المسبق مفقود أو قديم أو يتطلب مراجعة المالك."),
    "IMP-BALANCE": ("Opening debits and credits do not balance exactly.", "الأرصدة الافتتاحية المدينة والدائنة غير متوازنة بدقة."),
    "IMP-RECONCILE": ("Opening detail does not reconcile to its control account.", "تفاصيل الأرصدة الافتتاحية لا تتطابق مع حساب المراقبة."),
    "IMP-AUTH": ("An authorised human session is required for this company.", "تلزم جلسة بشرية مخولة لهذه الشركة."),
    "IMP-CONFIRM": ("Confirm the exact preview using your authenticated identity.", "أكد المعاينة الدقيقة باستخدام هويتك الموثقة."),
    "IMP-CONFLICT": ("Batch identity already belongs to a different plan.", "هوية الدفعة مرتبطة بخطة مختلفة بالفعل."),
    "IMP-OPENING-CONFLICT": ("Opening balances already exist for this company.", "توجد أرصدة افتتاحية لهذه الشركة بالفعل."),
    "IMP-PARTS": ("Not every part of this opening has been sent yet; nothing was posted.",
                  "لم تُرسَل جميع أجزاء الأرصدة الافتتاحية بعد، ولم يُرحَّل شيء."),
    # Eldon 12: only while the waiting set has not posted; a posted opening keeps IMP-OPENING-CONFLICT.
    "IMP-PARTS-WAITING": ("An opening in parts is waiting for this company. Nothing of it has been posted. "
                          "Send the missing parts and post it, or withdraw it first.",
                          "توجد أرصدة افتتاحية في أجزاء تنتظر هذه الشركة، ولم يُرحَّل منها شيء. "
                          "أرسل الأجزاء الناقصة ثم رحّلها، أو اسحبها أولًا."),
    # ERP-013 B2 item 6: opening documents entered by hand (drafts too) hold the company; never changed by us.
    "IMP-OPENING-MANUAL": ("This company already has opening balances entered by hand (an opening journal, opening "
                           "invoices or opening stock, drafts included). The import never changes or removes them: "
                           "cancel or delete them in the books first.",
                           "لدى هذه الشركة أرصدة افتتاحية أُدخلت يدويًا (قيد افتتاحي أو فواتير افتتاحية أو مخزون "
                           "افتتاحي، بما في ذلك المسودات). لا يغيّرها الاستيراد ولا يحذفها: ألغها أو احذفها في الدفاتر أولًا."),
    # ERP-013 B2 item 1 (#967 L2, Eldon M3): either these items moved in the books after the opening date (the
    # revaluation our posting would start was rolled back with it), or an older revaluation waits or failed.
    "IMP-STOCK-LATER": ("These items moved in the books after the opening date, or an older stock revaluation for "
                        "them is still waiting or has failed. Nothing was posted. Cancel those movements in the "
                        "books, or let the revaluation finish in the books, then send the file again.",
                        "تحرّكت هذه الأصناف في الدفاتر بعد تاريخ الأرصدة الافتتاحية، أو أن إعادة تقييم أقدم لمخزونها "
                        "ما زالت منتظرة أو فشلت. لم يُرحَّل شيء. ألغِ تلك الحركات في الدفاتر، أو اترك إعادة التقييم "
                        "تكتمل في الدفاتر، ثم أرسل الملف مرة أخرى."),
    # #967 Eldon M3: quantity and value are right, but the warehouse already held this item before the opening.
    # F1 (bench job): read before any opening document; the books refuse an earlier movement even back at zero.
    "IMP-STOCK-HELD": ("This warehouse already holds stock of this item in the books, or had a stock movement of it "
                       "before the opening date, so the opening would not add up. Nothing was posted. Cancel that stock movement in the books, or take this line out and "
                       "correct the stock in the trial balance to match, then send the file again.",
                       "يحتوي هذا المستودع في الدفاتر على مخزون من هذا الصنف بالفعل، أو جرت فيه حركة مخزون لهذا "
                       "الصنف قبل تاريخ الأرصدة الافتتاحية، فلن تتطابق الأرصدة الافتتاحية. "
                       "لم يُرحَّل شيء. ألغِ حركة المخزون تلك في الدفاتر، أو احذف هذا السطر وصحّح المخزون في ميزان "
                       "المراجعة ليتطابق، ثم أرسل الملف مرة أخرى."),
    # F2 (bench job): the item's stock unit in the books must be a whole number; read before any opening document.
    "IMP-WHOLE-UNIT": ("This item's unit in the books allows only whole numbers, so its quantity cannot hold a "
                       "fraction. Nothing was posted. Write the quantity as a whole number, or give the item a unit "
                       "that allows fractions, then send the file again.",
                       "وحدة هذا الصنف في الدفاتر لا تقبل إلا الأعداد الصحيحة، فلا يجوز أن تحتوي كميته على كسر. لم "
                       "يُرحَّل شيء. اكتب الكمية عددًا صحيحًا بلا كسور، أو أعطِ الصنف وحدة تقبل الكسور، ثم أرسل "
                       "الملف مرة أخرى."),
    # Switch-on point 6 (partner, 2026-12-31, #950 comment 8253059538): a due date per opening invoice, never filled in.
    # Switch-on point 10: the business, the company and the person come from the sign-in only.
    "IMP-SESSION": ("This request named the business, the company or the person itself. These always come from your "
                    "sign-in, never from the request. Nothing was changed.",
                    "حدّد هذا الطلب النشاط التجاري أو الشركة أو الشخص بنفسه. تُؤخذ هذه البيانات دائمًا من تسجيل "
                    "دخولك، ولا تُؤخذ من الطلب أبدًا. لم يتغيّر شيء."),
    # A Gregorian date, year-month-day; the Arabic shows the example in that order inside a left-to-right isolate
    # (U+2066 ... U+2069, as i18n/hijri.py does), since a right-to-left line would show it as 31-03-2026.
    "IMP-DUE-DATE": ("Each customer or supplier line needs its own due date: a Gregorian date written as "
                     "year-month-day (for example 2026-03-31). No date is filled in for you. Nothing was posted.",
                     "يحتاج كل سطر عميل أو مورد إلى تاريخ استحقاقه: تاريخ ميلادي مكتوب بصيغة سنة-شهر-يوم (مثل "
                     "\u20662026-03-31\u2069). لا يُملأ أي تاريخ نيابةً عنك. لم يُرحَّل شيء."),
    # The books refuse an invoice due before its posting date, and opening invoices post on the opening date.
    "IMP-DUE-DATE-EARLY": ("This due date is before the opening date. The books cannot yet hold an opening balance "
                           "that fell due before the opening date, so this line cannot be brought in as it is. "
                           "Nothing was posted. Due dates are Gregorian dates written as year-month-day. Ask us "
                           "before you change the date.",
                           "تاريخ الاستحقاق هذا قبل تاريخ الأرصدة الافتتاحية. لا تقبل الدفاتر بعدُ رصيدًا افتتاحيًا "
                           "استحق قبل تاريخ الأرصدة الافتتاحية، فلا يمكن إدخال هذا السطر كما هو. لم يُرحَّل شيء. "
                           "تواريخ الاستحقاق تواريخ ميلادية مكتوبة بصيغة سنة-شهر-يوم. اسألنا قبل أن تغيّر التاريخ."),
    # The read-back before the commit found a due date the books did not keep as approved (live_check.py).
    "IMP-DUE-DATE-KEPT": ("The books did not keep the due date of these lines as approved. Nothing was posted. Ask "
                          "us before going on.",
                          "لم تحفظ الدفاتر تاريخ استحقاق هذه الأسطر كما اعتُمد. لم يُرحَّل شيء. اسألنا قبل المتابعة."),
    # #967 Eldon M5: a stock line with a quantity and the value 0.00 (the books refuse it); refused until decided.
    "IMP-STOCK-ZERO": ("A stock line with a quantity needs a value above zero. Nothing was posted.",
                       "سطر المخزون الذي له كمية يحتاج إلى قيمة أكبر من صفر. لم يُرحَّل شيء."),
    # #967 Eldon Low 2: the company needs exactly one temporary opening account for the offsets.
    "IMP-TEMPORARY-ACCOUNT": ("This company needs exactly one temporary opening account in the books. Nothing was "
                              "posted.",
                              "تحتاج هذه الشركة إلى حساب افتتاحي مؤقت واحد فقط في الدفاتر. لم يُرحَّل شيء."),
    # #1024 Eldon L2: a trial balance line on the temporary opening account would leave that account off zero.
    "IMP-TEMPORARY-LINE": ("This trial balance line is on the temporary opening account. The import uses that "
                           "account only for its own offsets, and it must end at zero. Nothing was posted. Put this "
                           "balance on its real account.",
                           "سطر ميزان المراجعة هذا على الحساب الافتتاحي المؤقت. يستخدم الاستيراد هذا الحساب لموازناته "
                           "فقط، ويجب أن ينتهي رصيده بصفر. لم يُرحَّل شيء. ضع هذا الرصيد على حسابه الحقيقي."),
    # #1024 Eldon M1: the record an earlier import made is no longer the same document in the books (or was kept by an
    # older version without what tells it apart). #1024 N2: the way out an owner has for a deleted record is named.
    "IMP-RECORD-CHANGED": ("A record that an earlier import made can no longer be matched to the same record in the "
                           "books: it was renamed, deleted or replaced by another record with the same name, or it was "
                           "kept by an older version of the import. Nothing was posted. If it was renamed, give it back "
                           "its earlier name in the books, written exactly as before, capitals included. If it was "
                           "deleted, give it a new code in the file (a warehouse: a new name), in every list that names "
                           "it, and send the file again. Otherwise ask us before going on.",
                           "لم يعد ممكنًا مطابقة سجل أنشأه استيراد سابق مع السجل نفسه في الدفاتر: فقد أُعيدت تسميته أو "
                           "حُذف أو حلّ محله سجل آخر بالاسم نفسه، أو حفظته نسخة أقدم من الاستيراد. لم يُرحَّل شيء. إن "
                           "أُعيدت تسميته فأعد إليه اسمه السابق في الدفاتر مكتوبًا كما كان تمامًا، بما في ذلك الأحرف "
                           "الكبيرة. وإن حُذف فأعطه رمزًا جديدًا في الملف (للمستودع: اسمًا جديدًا) في كل قائمة تذكره، "
                           "ثم أرسل الملف مرة أخرى. وإلا فاسألنا قبل المتابعة."),
    # #967 Eldon Low 5: somebody else was saving in the books at the same moment.
    "IMP-BUSY": ("Somebody else was saving in the books at the same moment. Nothing was posted. Try again.",
                 "كان شخص آخر يحفظ في الدفاتر في اللحظة نفسها. لم يُرحَّل شيء. حاول مرة أخرى."),
    # #967 M1: the books hold a value set by hand since the last import, and this file changes the same field.
    "IMP-HAND-CHANGED": ("This field was changed by hand in the books since the last import, and this file changes "
                         "it too. Nothing was posted. Put the same value in the books and in the file, then send the "
                         "file again.",
                         "تغيّر هذا الحقل يدويًا في الدفاتر منذ آخر استيراد، وهذا الملف يغيّره أيضًا. لم يُرحَّل شيء. "
                         "ضع القيمة نفسها في الدفاتر وفي الملف، ثم أرسل الملف مرة أخرى."),
    # #952 Low 4 (and the rename check): the books would keep a name or code otherwise than the file wrote it.
    "IMP-STORED-DIFFERENT": ("The books would store this field differently from the file (for example without text "
                             "in angle brackets, or without spaces at the start or end). Nothing was posted. Change "
                             "the value in the file so that it is stored as written, then send the file again.",
                             "ستحفظ الدفاتر هذا الحقل بشكل مختلف عمّا في الملف (مثلًا من دون نص بين علامتي < >، أو من "
                             "دون مسافات في البداية أو النهاية). لم يُرحَّل شيء. غيّر القيمة في الملف لتُحفظ كما كُتبت، ثم "
                             "أرسل الملف مرة أخرى."),
    # #952 M2: the books refuse income and expense accounts in an opening (until the accountant's rule).
    # #1024 Eldon L1: the next step is to ask us; "الميزانية العمومية", since "الميزانية" alone can mean a budget.
    "IMP-OPENING-PNL": ("These trial balance lines are on income or expense accounts. For now an opening can hold only "
                        "balance sheet accounts (assets, liabilities and equity): the rule for a company that starts "
                        "in the middle of its year is not decided yet. Nothing was posted. Ask us before going on.",
                        "هذه الأسطر من ميزان المراجعة على حسابات إيرادات أو مصروفات. لا تقبل الأرصدة الافتتاحية حاليًا "
                        "إلا حسابات الميزانية العمومية (الأصول والخصوم وحقوق الملكية): لم تُحدَّد بعد القاعدة لشركة تبدأ "
                        "في منتصف سنتها. لم يُرحَّل شيء. اسألنا قبل المتابعة."),
    "IMP-REFERENCE": ("Unknown or inconsistent master reference.", "مرجع البيانات الأساسية غير معروف أو غير متسق."),
    "IMP-WRITE": ("Import failed; its transaction was rolled back.", "فشل الاستيراد وتم التراجع عن معاملته."),
    "IMP-RECOVERY": ("Import outcome requires operator recovery before retry.", "تتطلب نتيجة الاستيراد معالجة المشغل قبل إعادة المحاولة."),
}
# Eldon D19: a twin in an opening list is two lines for one account, customer, supplier or item;
# the owner adds them together instead of changing one (which could put money on the wrong party).
LINE_TWIN_LISTS = frozenset({"TrialBalance", "AR", "AP", "Stock"})
LINE_TWIN_MESSAGES = ("Two lines are for the same account, customer, supplier or item. Add them together into one line.",
                      "سطران للحساب أو العميل أو المورد أو الصنف نفسه. اجمعهما في سطر واحد.")

# Eldon 33: IMP-PRECISION on a stock line's qty field is a stock line whose price per piece does not give its value back.
STOCK_PRICE_MESSAGES = ("For this stock line the price per piece, worked out from value and quantity, does not give "
                        "the value back. Check the quantity, or use a bigger unit.",
                        "في سطر المخزون هذا، سعر القطعة المحسوب من القيمة والكمية لا يعيد القيمة نفسها. "
                        "راجع الكمية، أو استخدم وحدة أكبر.")

# #1024 Eldon L1: IMP-NUMBER on a stock quantity, and IMP-LIMIT on the batch number, say the rule (validation.py
# QTY_PLACES, MAX_BATCH_ID; a test pins both numbers). The books may keep fewer quantity decimals (live_post.py).
QTY_MESSAGES = ("Write the quantity as a number above zero with at most 2 decimal places (fewer where the books "
                "keep fewer).",
                "اكتب الكمية رقمًا أكبر من صفر بمنزلتين عشريتين على الأكثر (أو أقل إذا كانت الدفاتر تحفظ أقل).")
BATCH_ID_MESSAGES = ("The batch number is too long: use at most 140 characters.",
                     "رقم الدفعة طويل جدًا: استخدم 140 حرفًا على الأكثر.")

# Eldon D13: a cell refused for a sign that does not show (a hidden direction or joining mark, another
# format or control sign, or a blank-looking symbol) says so; the sign itself is never echoed.
INVISIBLE_MESSAGES = ("This cell holds an invisible sign, such as a hidden direction mark or a blank-looking "
                      "symbol. Retype it without that sign.",
                      "تحتوي هذه الخانة على علامة غير مرئية، مثل علامة اتجاه مخفية أو رمز يبدو فارغًا. "
                      "أعد كتابتها من دون هذه العلامة.")


# Eldon #941 Low 3 (ERP-013 B2 item 7): a preview note, not a refusal.
NAME_ROUTE_MESSAGES = ("This line names a record by its name. It goes to the record without a code that has this "
                       "name, not to the record with a code and the same name.",
                       "يذكر هذا السطر سجلًا باسمه، فيُنسب إلى السجل الذي لا رمز له بهذا الاسم، لا إلى السجل "
                       "الذي له رمز والاسم نفسه.")

# ERP-013 B2 item 3: the books refused, but did not say which row or field; added to the message, never guessed.
NOT_NAMED_MESSAGES = {
    ("field",): ("The books did not say which field they refused: check the whole row.",
                 "لم تذكر الدفاتر أي حقل رفضته: راجع السطر كله."),
    ("rows", "field"): ("The books did not say which row or field they refused: check the whole list.",
                        "لم تذكر الدفاتر أي سطر أو حقل رفضته: راجع القائمة كلها."),
}


class ImportFailure(Exception):
    """Safe bilingual failure: never embed source cells or backend exceptions."""

    def __init__(self, code: str, *, report_counts: dict | None = None,
                 name_groups: list[dict] | None = None, plan_hash: str | None = None,
                 duplicate: dict | None = None, where: dict | None = None):
        self.code = code if code in MESSAGES else "IMP-WRITE"
        # Where a twin sits: list name and 1-based row numbers only, never a value.
        self.duplicate = duplicate
        # Where a non-twin refusal sits (Eldon D4): list, 1-based rows, schema field, part numbers, an
        # invisible-sign marker, missing part numbers or a waiting set's batch id; never a cell value.
        self.where = where
        self.report_counts = report_counts
        self.name_groups = name_groups
        self.plan_hash = plan_hash
        super().__init__(self.code)

    def to_dict(self) -> dict:
        """Return catalog messages and the explicit unreviewed-Arabic marker."""
        en, ar = MESSAGES[self.code]
        if self.code == "IMP-DUPLICATE" and (self.duplicate or {}).get("list") in LINE_TWIN_LISTS:
            en, ar = LINE_TWIN_MESSAGES
        if (self.code == "IMP-PRECISION" and self.where is not None
                and self.where.get("list") == "Stock" and self.where.get("field") == "qty"):
            en, ar = STOCK_PRICE_MESSAGES  # quantity never has currency decimals: only the price check says qty
        field = (self.where or {}).get("field")
        if self.code == "IMP-NUMBER" and field == "qty":
            en, ar = QTY_MESSAGES
        if self.code == "IMP-LIMIT" and field == "batch_id":
            en, ar = BATCH_ID_MESSAGES
        if self.where is not None and self.where.get("invisible") is True:
            en, ar = INVISIBLE_MESSAGES
        not_named = NOT_NAMED_MESSAGES.get(tuple((self.where or {}).get("not_named") or ()))
        if not_named:
            en, ar = f"{en} {not_named[0]}", f"{ar} {not_named[1]}"
        result = {"code": self.code, "messages": {"en": en, "ar": ar},
                "ar_review": "unreviewed_arabic"}
        if self.report_counts is not None:
            result["report_counts"] = self.report_counts
        if self.duplicate is not None:
            result["duplicate"] = self.duplicate
        if self.where is not None:
            result["where"] = self.where
        return result
