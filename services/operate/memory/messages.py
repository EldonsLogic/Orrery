"""Plain-language text for the host layer (OPR-022, review item 5), in English and Arabic. Refusal codes stay
internal: the host shows `user_message(code, locale)`, never the code. Every code in `errors.CODES` has a sentence in
both languages that names the field and the fix. The Arabic is written from meaning by an AI agent and still needs a
native-speaker review (same status as the site copy, BRD-016)."""
from __future__ import annotations

_MESSAGES = {
    "not_admin": ("Only a workspace owner or admin who confirmed their sign-in just now can open the memory list.",
                  "يمكن لمالك مساحة العمل أو مديرها فقط فتح قائمة الذاكرة، بعد أن يؤكد تسجيل دخوله قبل لحظات."),
    "not_available": ("This action is not available yet. Nothing was changed.",
                      "هذا الإجراء غير متاح بعد. لم يتغير شيء."),
    "not_owner": ("You can only confirm a memory that belongs to you. Sign in as its owner and try again.",
                  "يمكنك تأكيد الذاكرة التي تخصك فقط. سجّل الدخول بحساب صاحبها وحاول مرة أخرى."),
    "reveal_limit": ("You have opened the maximum number of memory entries for this hour. Wait an hour or ask another admin.",
                     "وصلت إلى الحد الأقصى لعدد الإدخالات المفتوحة في هذه الساعة. انتظر ساعة أو اطلب من مدير آخر."),
    "no_cap_halt": ("This workspace has no purge held back by the safety cap, so there is nothing to override. Refresh and check the halt first.",
                    "لا توجد عملية حذف موقوفة بسبب حد الأمان في مساحة العمل هذه، فلا شيء لتجاوزه. حدّث الصفحة وتحقق من الإيقاف أولًا."),
    "invalid_scope": ("The workspace or user in this request is not valid. Reload the page and try again.",
                      "مساحة العمل أو المستخدم في هذا الطلب غير صالح. أعد تحميل الصفحة وحاول مرة أخرى."),
    "invalid_input": ("One of the fields is empty, too long or not in the expected form. Check the reason and the entry, then try again.",
                      "أحد الحقول فارغ أو طويل جدًا أو بصيغة غير متوقعة. راجع السبب والإدخال ثم حاول مرة أخرى."),
    "kind_not_allowed": ("That kind of memory is not allowed. Choose preference, fact or another listed kind.",
                         "هذا النوع من الذاكرة غير مسموح. اختر تفضيلًا أو معلومة أو نوعًا آخر من القائمة."),
    "too_large": ("The memory text is too long. Shorten it and save again.",
                  "نص الذاكرة طويل جدًا. اختصره ثم احفظ مرة أخرى."),
    "empty_after_redaction": ("Nothing was left to save after personal details were removed. Write the memory without names, numbers or addresses.",
                              "لم يبقَ شيء للحفظ بعد إزالة البيانات الشخصية. اكتب الذاكرة دون أسماء أو أرقام أو عناوين."),
    "quota_exceeded": ("The memory list is full. Delete or confirm some entries, then save again.",
                       "قائمة الذاكرة ممتلئة. احذف بعض الإدخالات أو أكّدها ثم احفظ مرة أخرى."),
    "clock_invalid": ("The system clock could not be read, so nothing was saved. Try again in a minute.",
                      "تعذّرت قراءة ساعة النظام فلم يُحفظ شيء. حاول مرة أخرى بعد دقيقة."),
    "not_found": ("That memory entry does not exist or has expired. Refresh the list.",
                  "هذا الإدخال غير موجود أو انتهت صلاحيته. حدّث القائمة."),
    "audit_failed": ("The action could not be recorded, so it was not done. Try again in a minute.",
                     "تعذّر تسجيل الإجراء فلم يتم تنفيذه. حاول مرة أخرى بعد دقيقة."),
    "store_failed": ("The memory store did not answer, so nothing was changed. Try again in a minute.",
                     "لم يستجب مخزن الذاكرة فلم يتغير شيء. حاول مرة أخرى بعد دقيقة."),
    "not_unverified": ("That entry is already confirmed. Refresh the list.",
                       "هذا الإدخال مؤكَّد بالفعل. حدّث القائمة."),
    "secret_detected": ("The text looks like a password or key, so it was not saved. Remove it and save again.",
                        "يبدو النص كلمة مرور أو مفتاحًا فلم يُحفظ. أزله واحفظ مرة أخرى."),
}
_FALLBACK = ("Something went wrong and nothing was changed. Try again, or contact support.",
             "حدث خطأ ولم يتغير شيء. حاول مرة أخرى أو تواصل مع الدعم.")


def user_message(code: str, locale: str = "en") -> str:
    """Sentence for the host to show: Arabic when `locale` starts with `ar`, English otherwise."""
    en, ar = _MESSAGES.get(code, _FALLBACK)
    return ar if str(locale).lower().startswith("ar") else en
