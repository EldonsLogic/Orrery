"""Channel failures and the closed reason table (OPR-015). Customer-facing text comes only from `TABLE`.

Reasons are internal codes returned in a `Delivery`; none carries tenant, user or provider detail. Arabic text is
UNREVIEWED (ADR-0033)."""
from __future__ import annotations

# code -> (en, ar). Shown to a tenant admin in the channel settings, never in a message to an end user.
TABLE = {
    "channel_disabled": ("This channel is switched off.", "هذه القناة متوقفة."),
    "tenant_not_cleared": ("This channel is not available for your company yet.", "هذه القناة غير متاحة لشركتك بعد."),
    "no_consent": ("This person has not agreed to receive messages here.", "لم يوافق هذا الشخص على استلام الرسائل هنا."),
    "consent_revoked": ("This person stopped messages on this channel.", "أوقف هذا الشخص الرسائل على هذه القناة."),
    "no_binding": ("This channel is not linked to this person.", "هذه القناة غير مرتبطة بهذا الشخص."),
    "binding_expired": ("The link to this channel expired. It must be verified again.",
                        "انتهت صلاحية ربط هذه القناة. يجب التحقق منها مرة أخرى."),
    "budget_exhausted": ("The message budget for this month is used up.", "نفدت ميزانية الرسائل لهذا الشهر."),
    "lint_failed": ("The message did not pass the content check and was not sent.",
                    "لم تجتز الرسالة فحص المحتوى ولم يتم إرسالها."),
    "adapter_failed": ("The message could not be delivered.", "تعذر تسليم الرسالة."),
    "store_unavailable": ("Messages are paused while we recover. Nothing was sent.",
                          "الرسائل متوقفة مؤقتا. لم يتم إرسال شيء."),
    "audit_unavailable": ("Messages are paused while we recover. Nothing was sent.",
                          "الرسائل متوقفة مؤقتا. لم يتم إرسال شيء."),
    "invalid_notification": ("The notification was not valid and was not sent.",
                             "الإشعار غير صالح ولم يتم إرساله."),
}
ARABIC_REVIEW = "unreviewed"


class ChannelFailure(Exception):
    """A refusal expressed as a code from `TABLE`; an unknown code becomes `invalid_notification`."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code if code in TABLE else "invalid_notification"


def render(code: str, locale: str = "en") -> dict:
    code = code if code in TABLE else "invalid_notification"
    en, ar = TABLE[code]
    return {"code": code, "message": ar if locale == "ar" else en, "message_key": f"channels.errors.{code}"}
