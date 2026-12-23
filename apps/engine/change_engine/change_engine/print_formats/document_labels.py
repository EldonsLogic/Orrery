"""Bilingual labels for the branded quote, purchase order and delivery note templates.

Labels shared with the tax invoice stay in ``BILINGUAL_LABELS`` (ERP-007). The labels below are
new in ERP-016 or ERP-025. Their Arabic wording was drafted without a native-speaker review and is
UNREVIEWED under ADR-0033 (a native Arabic speaker must review the document set before any
customer sees it). Every key here is listed in ``UNREVIEWED_ARABIC_LABELS``; a reviewer removes a
key from that set only after approving its wording.

Renderers read every label through ``label_pair``. Outside dev and test (``CHANGE_ENGINE_ENV`` not
``dev`` or ``test``; unset counts as production, as in ERP-027) a document that needs an
unreviewed Arabic label is refused with ``UnreviewedArabicLabelError`` (round 6, fail closed).
"""

from __future__ import annotations

import os

from .bilingual_tax_invoice import BILINGUAL_LABELS

ENGINE_ENV_VAR = "CHANGE_ENGINE_ENV"
REVIEW_EXEMPT_ENVS = frozenset({"dev", "test"})


class UnreviewedArabicLabelError(RuntimeError):
    """A document needs an Arabic label no native speaker has approved yet (ADR-0033)."""

    code = "unreviewed_arabic_label"

    def __init__(self, key: str) -> None:
        super().__init__(f"{self.code}: label '{key}' needs a native Arabic review before it "
                         "can print outside dev and test")
        self.key = key

DOCUMENT_LABELS: dict[str, tuple[str, str]] = {
    "quote_title": ("عرض سعر", "Quotation"),
    "quote_number": ("رقم العرض", "Quote Number"),
    "valid_until": ("صالح حتى", "Valid Until"),
    # ERP-019 slice 2: the label of the Hijri date under valid_until / required_by. The Arabic
    # appends "(هجري)" to the Gregorian label's wording; a native reader must confirm both.
    "valid_until_hijri": ("صالح حتى (هجري)", "Valid Until (Hijri)"),
    "customer_reference": ("مرجع العميل", "Customer Reference"),
    "terms": ("الشروط والأحكام", "Terms & Conditions"),
    "no_terms": ("لا توجد شروط إضافية", "No additional terms"),
    "po_title": ("أمر شراء", "Purchase Order"),
    "po_number": ("رقم أمر الشراء", "PO Number"),
    "supplier": ("المورّد", "Supplier"),
    "buyer": ("المشتري", "Buyer"),
    "required_by": ("تاريخ التسليم المطلوب", "Required Delivery Date"),
    "required_by_hijri": ("تاريخ التسليم المطلوب (هجري)", "Required Delivery Date (Hijri)"),
    "delivery_address": ("عنوان التسليم", "Delivery Address"),
    "delivery_unspecified": ("غير محدد", "Not specified"),
    "payment_terms": ("شروط الدفع", "Payment Terms"),
    "status": ("الحالة", "Status"),
    "powered_by": ("مدعوم من المنصة", "Powered by the platform"),
    "status_pending": ("قيد الانتظار", "Pending"),
    "status_accepted": ("مقبول", "Accepted"),
    "status_expired": ("منتهي", "Expired"),
    # Informational only (ERP-016 round 5, Q-552): the invoice discount the engine spread into
    # the line amounts, shown on its own; it is never subtracted again.
    "invoice_discount_included": ("خصم الفاتورة (مشمول في مبالغ البنود)",
                                  "Invoice discount (included in line amounts)"),
    # ERP-025: the Arabic follows the trading Blueprint fixture's name for the record.
    "delivery_note_title": ("إذن تسليم", "Delivery Note"),
    "delivery_note_number": ("رقم إذن التسليم", "Delivery Note Number"),
    # ERP-025 slice 3: the line's unit of measure (the trading Blueprint fixture's word) and the
    # blank received-by block filled in by hand.
    "unit": ("الوحدة", "Unit"),
    "received_by": ("المستلم", "Received by"),
    "received_by_name": ("الاسم", "Name"),
    "received_by_signature": ("التوقيع", "Signature"),
    "received_by_date": ("التاريخ", "Date"),
    # CMP-046, UAE tax invoice. The Arabic title, TRN and supply-date terms are the words of the
    # Arabic Cabinet Decision 52/2017 Art. 59 (MoF consolidated text, accessed 2026-12-16); they
    # still wait for the native review like every label here.
    "uae_tax_invoice_title": ("فاتورة ضريبية", "Tax Invoice"),
    "trn": ("رقم التسجيل الضريبي", "TRN"),
    "supply_date": ("تاريخ التوريد", "Date of Supply"),
    # PR 759, Eldon's line-by-line item 7: the installed print's error for a Company with no
    # country. The English is his wording; the Arabic is a draft for the native review.
    "company_country_missing": ("لم يتم تحديد دولة الشركة. حدد الدولة في إعدادات الشركة، ثم اطبع "
                                "الفاتورة مرة أخرى.",
                                "The company has no country set. Set the country in the company "
                                "settings, then print the invoice again."),
    # CMP-046 routing: why the installed print refuses a UAE invoice. Arabic drafts, unreviewed.
    "uae_invoice_not_posted": ("لا يمكن طباعة الفاتورة الضريبية قبل اعتمادها أو بعد إلغائها.",
                               "A tax invoice prints only after the invoice is submitted, and not "
                               "once it is cancelled."),
    "uae_supply_date_missing": ("أدخل تاريخ التوريد في الفاتورة.",
                                "Enter the date of supply on the invoice."),
    "uae_buyer_registration_missing": ("حدد في الفاتورة ما إذا كان العميل مسجلاً لضريبة القيمة "
                                       "المضافة.",
                                       "State on the invoice whether the customer is registered "
                                       "for VAT."),
    "uae_special_cases_missing": ("حدد في الفاتورة ما إذا كانت خاضعة للاحتساب العكسي، أو صادرة عن "
                                  "المشتري، أو صادرة عن وكيل، أو توريداً في دولة مطبقة.",
                                  "State on the invoice whether it is a reverse charge, is raised "
                                  "by the buyer, is issued by an agent, or is a supply in an "
                                  "Implementing State."),
    "uae_item_discount_unsupported": ("لا يمكن بعد طباعة خصم على بند في الفاتورة الضريبية الإماراتية.",
                                      "A discount on an item cannot print on a UAE tax invoice "
                                      "yet."),
    "uae_discount_after_vat_unsupported": ("طبّق خصم الفاتورة على الإجمالي قبل الضريبة.",
                                           "Apply the invoice discount to the total before VAT."),
    "uae_rounded_total_unsupported": ("أوقف تقريب الإجمالي: المبلغ المطلوب يختلف عن إجمالي الفاتورة.",
                                      "Turn off the rounded total: the amount due differs from "
                                      "the invoice total."),
    "uae_row_tax_rounding_unsupported": ("يجب إيقاف تقريب الضريبة لكل بند في إعدادات الحسابات.",
                                         "Tax rounding per row must be off in the accounts "
                                         "settings."),
    "uae_standard_rate_unavailable": ("نسبة الضريبة الأساسية في الإمارات غير مهيأة بعد.",
                                      "The UAE standard VAT rate is not set up yet."),
    "uae_vat_rate_not_standard": ("نسبة الضريبة في أحد البنود ليست النسبة الأساسية في الإمارات.",
                                  "A line's VAT rate is not the UAE standard rate."),
    "uae_country_pack_unavailable": ("تعذرت قراءة إعدادات دولة الإمارات.",
                                     "The UAE country settings could not be read."),
    "uae_tax_invoice_not_released": ("الفاتورة الضريبية الإماراتية غير متاحة بعد.",
                                     "The UAE tax invoice is not available yet."),
    "uae_supply_date_invalid": ("تاريخ التوريد في الفاتورة غير صالح.",
                                "The date of supply on the invoice is not a valid date."),
    "uae_supplier_details_missing": ("أضف اسم الشركة وعنوانها إلى الفاتورة.",
                                     "Add the company's name and address to the invoice."),
    "uae_supplier_trn_invalid": ("رقم التسجيل الضريبي للشركة غير موجود أو غير صالح.",
                                 "The company's TRN is missing or not valid."),
    "uae_buyer_details_missing": ("أضف اسم العميل وعنوانه إلى الفاتورة.",
                                  "Add the customer's name and address to the invoice."),
    "uae_buyer_trn_missing": ("أضف رقم التسجيل الضريبي للعميل: الفاتورة تذكر أنه مسجل.",
                              "Add the customer's TRN: the invoice says the customer is "
                              "registered for VAT."),
    "uae_buyer_trn_unexpected": ("الفاتورة تذكر أن العميل غير مسجل، لكن له رقم تسجيل ضريبي.",
                                 "The invoice says the customer is not registered for VAT, but "
                                 "the customer has a TRN."),
    "uae_buyer_trn_invalid": ("رقم التسجيل الضريبي للعميل غير صالح.",
                              "The customer's TRN is not valid."),
    "uae_terms_unsupported": ("لا يمكن بعد طباعة الشروط في الفاتورة الضريبية الإماراتية.",
                              "Terms cannot print on a UAE tax invoice yet."),
    "uae_amendment_reason_unsupported": ("لا يمكن طباعة سبب التعديل في الفاتورة الضريبية الإماراتية.",
                                         "An amendment reason cannot print on a UAE tax invoice."),
    "uae_vat_treatment_not_stated": ("حدد المعاملة الضريبية لكل بند بدون ضريبة.",
                                     "State the VAT treatment of each line that has no VAT."),
    "uae_vat_treatment_unsupported": ("لا يمكن بعد طباعة المعاملة الضريبية لأحد البنود، أو أنها لا "
                                      "تطابق نسبة الضريبة.",
                                      "A line's VAT treatment cannot print on a UAE tax invoice "
                                      "yet, or does not match its VAT rate."),
    "uae_tax_inclusive_prices_unsupported": ("لا يمكن بعد طباعة الأسعار الشاملة للضريبة. استخدم أسعاراً "
                                             "قبل الضريبة.",
                                             "Prices that include VAT cannot print on a UAE tax "
                                             "invoice yet. Use prices before VAT."),
    "uae_invoice_details_disagree": ("تفاصيل الفاتورة أو مبالغها غير مكتملة أو غير متطابقة، لذلك لا "
                                     "يمكن طباعتها كفاتورة ضريبية إماراتية.",
                                     "The invoice's details or amounts are incomplete or do not "
                                     "agree, so it cannot print as a UAE tax invoice."),
    # The layout's own refusals (ADR-0125 item 5), under the layout's codes.
    "uae_tax_note_unsupported": ("لا يمكن بعد طباعة الإشعارات الدائنة والمدينة الإماراتية.",
                                 "UAE tax credit and debit notes cannot print yet."),
    "uae_simplified_tax_invoice_unsupported": ("لا يمكن بعد طباعة الفاتورة الضريبية المبسطة الإماراتية.",
                                               "The UAE simplified tax invoice cannot print yet."),
    "uae_tax_invoice_currency_unsupported": ("لا يمكن بعد طباعة فاتورة ضريبية إماراتية إلا بالدرهم.",
                                             "Only an invoice in AED can print as a UAE tax "
                                             "invoice for now."),
    "uae_reverse_charge_unsupported": ("لا يمكن بعد طباعة فاتورة خاضعة للاحتساب العكسي.",
                                       "A reverse charge invoice cannot print yet."),
    "uae_buyer_raised_invoice_unsupported": ("لا يمكن بعد طباعة فاتورة صادرة عن المشتري.",
                                             "An invoice raised by the buyer cannot print yet."),
    "uae_agent_invoice_unsupported": ("لا يمكن بعد طباعة فاتورة صادرة عن وكيل.",
                                      "An invoice issued by an agent cannot print yet."),
    "uae_implementing_state_supply_unsupported": ("لا يمكن بعد طباعة فاتورة توريد في دولة مطبقة.",
                                                  "An invoice for a supply in an Implementing "
                                                  "State cannot print yet."),
    "uae_tax_invoice_supplier_not_in_uae": ("يجب أن تكون دولة الشركة هي الإمارات العربية المتحدة.",
                                            "The company's country must be the United Arab "
                                            "Emirates."),
}

UNREVIEWED_ARABIC_LABELS: frozenset[str] = frozenset(DOCUMENT_LABELS)

_overlap = set(DOCUMENT_LABELS) & set(BILINGUAL_LABELS)
if _overlap:  # pragma: no cover - import-time guard against silently shadowing reviewed copy
    raise RuntimeError(f"ERP-016 labels shadow reviewed ERP-007 labels: {sorted(_overlap)}")

ALL_LABELS: dict[str, tuple[str, str]] = {**BILINGUAL_LABELS, **DOCUMENT_LABELS}


def require_review_exempt_env(key: str) -> None:
    """Refuse unreviewed Arabic copy ``key`` outside dev and test (unset counts as production)."""
    if os.environ.get(ENGINE_ENV_VAR, "").strip().lower() not in REVIEW_EXEMPT_ENVS:
        raise UnreviewedArabicLabelError(key)


def label_pair(key: str) -> tuple[str, str]:
    """(Arabic, English) for ``key``; refuses an unreviewed Arabic label outside dev and test."""
    if key in UNREVIEWED_ARABIC_LABELS:
        require_review_exempt_env(key)
    return ALL_LABELS[key]

# Quote status -> (fixed status token, icon). Colour is never the only signal (rule 40).
QUOTE_STATUSES: dict[str, tuple[str, str, str]] = {
    "pending": ("warning", "!", "status_pending"),
    "accepted": ("success", "✓", "status_accepted"),
    "expired": ("danger", "×", "status_expired"),
}
