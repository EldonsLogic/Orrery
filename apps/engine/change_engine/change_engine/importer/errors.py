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
        result = {"code": self.code, "messages": {"en": en, "ar": ar},
                "ar_review": "unreviewed_arabic"}
        if self.report_counts is not None:
            result["report_counts"] = self.report_counts
        if self.duplicate is not None:
            result["duplicate"] = self.duplicate
        if self.where is not None:
            result["where"] = self.where
        return result
