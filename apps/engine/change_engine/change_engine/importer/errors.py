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
    # ERP-013 B2 item 1 (#967 L2): a revaluation row for these items and warehouses is queued, running or failed;
    # the engine would change stock values after the commit. True for an old row too, so it says only that.
    "IMP-STOCK-LATER": ("A stock revaluation for these rows is waiting, running or has failed in the books. Posting "
                        "the opening now could change stock values afterwards, so nothing was posted.",
                        "إعادة تقييم المخزون لهذه الأسطر منتظرة أو جارية أو فشلت في الدفاتر. ترحيل الأرصدة "
                        "الافتتاحية الآن قد يغيّر قيم المخزون لاحقًا، لذلك لم يُرحَّل شيء."),
    # #967 M1: the books hold a value set by hand since the last import, and this file changes the same field.
    "IMP-HAND-CHANGED": ("This field was changed by hand in the books since the last import, and this file changes "
                         "it too. Nothing was posted. Put the same value in the books and in the file, then send the "
                         "file again.",
                         "تغيّر هذا الحقل يدويًا في الدفاتر منذ آخر استيراد، وهذا الملف يغيّره أيضًا. لم يُرحَّل شيء. "
                         "ضع القيمة نفسها في الدفاتر وفي الملف، ثم أرسل الملف مرة أخرى."),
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
