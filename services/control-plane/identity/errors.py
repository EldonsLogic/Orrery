"""Typed identity errors. Messages are fixed per code and never carry secrets,
tokens, keys or personal data; callers may show the code, not the cause."""

MESSAGES = {
    "IDN-001": "token is malformed",
    "IDN-002": "token algorithm or header not allowed",
    "IDN-003": "token signature invalid",
    "IDN-004": "token expired",
    "IDN-005": "token not yet valid",
    "IDN-006": "token issuer, audience or realm not accepted here",
    "IDN-007": "token tenant does not match this tenant",
    "IDN-008": "token claims not as expected",
    "IDN-009": "membership not active or session revoked",
    "IDN-010": "person or staff identity unknown or disabled",
    "IDN-011": "tenant not active",
    "IDN-012": "roles could not be resolved",
    "IDN-013": "multi-factor authentication required",
    "IDN-014": "multi-factor enrolment required for this role",
    "IDN-015": "only the tenant owner may change this setting",
    "IDN-020": "refresh token invalid",
    "IDN-021": "refresh token reused; session family revoked",
    "IDN-030": "caller lacks invite permission",
    "IDN-031": "invite unknown, or not open any more",
    "IDN-032": "invite expired",
    "IDN-033": "invite channel not verified for this person",
    "IDN-034": "invite request invalid",
    "IDN-040": "approver is not an owner or admin of this tenant",
    "IDN-041": "support grant cannot be self-approved",
    "IDN-042": "support grant not active",
    "IDN-043": "support grant request invalid",
    "IDN-044": "support grant does not cover this scope",
    "IDN-045": "too many pending support grant requests",
    "IDN-060": "verification failed",
    "IDN-061": "too many attempts; try again later",
    "IDN-062": "factor enrolment or removal not allowed",
    "IDN-063": "factor unknown",
    "IDN-064": "multi-factor service unavailable",
    "IDN-065": "step-up grant invalid, used, expired or for another action",
    "IDN-050": "unknown realm",
    "IDN-070": "principal kind not allowed for this action",
    "IDN-071": "restricted staff change refused",
    "IDN-072": "contact channel not valid",
    "IDN-073": "staff change request unknown, expired or already decided",
    "IDN-074": "staff change outcome not known yet",
    "IDN-075": "account record changed by another request",
    "IDN-076": "staff change already applied",
    "IDN-077": "agent grant unknown, inactive, changed or for another agent",
    "IDN-078": "agent run check could not read the grant, run or principal",
    "IDN-079": "agent run unknown, ended or not started as asked",
    "IDN-080": "only an owner or admin of this tenant may act on another member",
    "IDN-081": "only an owner may act on an owner",
    "IDN-082": "the last owner of a tenant who can sign in cannot be suspended or removed",
    "IDN-083": "person is not a member of this tenant",
    "IDN-084": "tenant status does not allow this suspension or lift",
    "IDN-085": "tenant suspension request unknown, expired or already decided",
    "IDN-086": "the second approver must be another person",
    "IDN-087": "tenant suspension outcome not fully recorded",
    "IDN-088": "tenant suspension request already applied",
    "IDN-089": "tenant suspension reason missing or invalid",
    "IDN-090": "nobody changes their own roles",
    "IDN-091": "a role with admin rights needs an owner as one of the two people",
    "IDN-092": "a role change needs two different people",
    "IDN-093": "roles from an earlier membership are still there",
    "IDN-094": "signing out everywhere did not succeed in every company",
    "IDN-051": "identity configuration invalid",
}


# Plain words for the gateway to show (Q-431). Codes stay internal; these name what
# to do next. Codes without an entry fall back to a generic line.
PUBLIC_TEXT = {
    "IDN-012": "We could not check the roles for this. Try again in a few minutes. If it happens again, a role "
               "in this company may be incomplete and has to be corrected: contact support.",
    "IDN-013": "This needs a sign-in with your second factor. Sign in again with the code from your "
               "authenticator app. If you have not set one up yet, do that first.",
    "IDN-015": "Only an owner of the whole company can change this setting. Ask one of them.",
    "IDN-030": "You cannot invite people or withdraw an invite here. Ask an owner or an admin of the whole company.",
    "IDN-031": "This invite is not open any more. It was used or withdrawn, the person who sent it has left, is paused, "
               "may not invite any more, has a new second factor or was signed out for safety, the company was suspended "
               "after it was sent, or it was sent before you last left the company. If you were invited, ask the company "
               "for a new invite.",
    "IDN-040": "You cannot decide on this support visit. Ask an owner or an admin of the whole company.",
    "IDN-042": "This cannot be done with this support request now. Reload the page to see how it stands. It is "
               "over if it was turned down or has ended, if nobody said yes within 24 hours, or if the company was "
               "suspended after it was sent: support has to send a new one, even if the page still shows it as "
               "waiting. Any other waiting request first needs a yes from an owner or an admin of the whole company.",
    "IDN-065": "This approval needs a fresh check with your second factor. Confirm with "
               "your authenticator again, then retry.",
    "IDN-070": "This action needs a signed-in person, not a service or an agent. "
               "Sign in again with your own staff account.",
    "IDN-071": "Your account may not make this staff change. Ask a platform admin to "
               "do it, or to approve it.",
    "IDN-072": "The contact address or phone number is not valid. Check it and try again.",
    "IDN-073": "This staff change request is no longer open. Ask a platform admin to "
               "send a new request.",
    "IDN-074": "We could not confirm that this staff change was saved and announced. Wait "
               "a minute, then do the same step again to finish it.",
    "IDN-075": "Your account was changed by another request at the same moment. "
               "Try again.",
    "IDN-076": "This staff change is already applied. Nothing more is needed.",
    "IDN-014": "This role needs a second factor. Ask the person to set up an authenticator app first, then "
               "give them the role.",
    "IDN-080": "Only an owner or an admin of the whole company can do this for someone else. Ask one of them.",
    "IDN-081": "This is about an owner or the owner role. Only an owner of the whole company can do this. Ask one "
               "of them.",
    "IDN-082": "This is the last owner of the whole company who can sign in, and a company needs one. It works "
               "once another person is an owner of the whole company and has an authenticator app set up.",
    "IDN-083": "This person is not a member of this company any more. Reload the list of members.",
    "IDN-084": "This company cannot be suspended or reopened now. Check its status: it may already "
               "be suspended, reopened or closed.",
    "IDN-085": "This request is no longer open. Check the status of the company, then ask a "
               "platform admin to send a new request.",
    "IDN-086": "A second person has to approve this. Ask another platform admin; a second account "
               "of the same person does not count.",
    "IDN-087": "We could not confirm that this was saved and logged. Wait a minute, then check the status of the "
               "company and the list of waiting requests. If you approved a request, approve the same one again to "
               "finish it. If you made a request and it is not in the list, send it again.",
    "IDN-088": "This request was already carried out and logged. Nothing more is needed. The status "
               "of the company shows how it stands now.",
    "IDN-089": "Write why this company should be suspended: 10 to 500 characters of plain text without line breaks. "
               "Extra spaces and vowel marks do not count towards the 10. Then send the request again.",
    "IDN-090": "Nobody can give themselves a role or take one of their own roles away. Ask another owner or admin of "
               "the whole company to do it. If you are an owner, or if this is about an owner role, ask another owner "
               "of the whole company. If you are the only owner, this works once another person is an owner of the "
               "whole company too.",
    "IDN-091": "This role has admin rights, so an owner of the whole company has to start this change or approve it. "
               "An owner who has not set up an authenticator app does that first. If no owner can sign in now, this "
               "has to wait until one can.",
    "IDN-092": "A change of roles needs two people. Ask another owner or admin of the whole company to approve it.",
    "IDN-093": "You were in this company before, and the roles you had then are still being taken away. You can join once "
               "they are gone. Try this invite again later. If it still does not work or has ended by then, ask an owner "
               "or an admin of the company.",
    "IDN-094": "You may still be signed in to one of your companies, and an invite that you sent may still work there. "
               "Sign in again, then sign out everywhere once more. If that does not work either, or if somebody else may be using your account, ask an "
               "owner of each of your companies to end your sessions.",
}
# The same in Arabic. The older codes above have no Arabic text yet; `public_text` answers
# those with the general line.
PUBLIC_TEXT_AR = {
    "IDN-012": "لم نتمكن من التحقق من الأدوار اللازمة لهذا الإجراء. حاول مرة أخرى بعد دقائق. إذا تكرر ذلك فربما كان أحد الأدوار في هذه الشركة غير مكتمل ويجب تصحيحه: تواصل مع الدعم.",
    "IDN-013": "يتطلب هذا تسجيل الدخول بالعامل الثاني. سجّل الدخول من جديد برمز تطبيق المصادقة. إذا لم تكن قد أعددت التطبيق بعد، فأعدّه أولًا.",
    "IDN-014": "يتطلب هذا الدور عاملًا ثانيًا للتحقق. اطلب من الشخص إعداد تطبيق المصادقة أولًا، ثم امنحه الدور.",
    "IDN-015": "لا يستطيع تغيير هذا الإعداد إلا مالك للشركة كلها. اطلب ذلك من أحدهم.",
    "IDN-030": "لا يمكنك دعوة أشخاص أو سحب دعوة هنا. اطلب ذلك من مالك أو مشرف للشركة كلها.",
    "IDN-031": "لم تعد هذه الدعوة مفتوحة. ربما استُخدمت أو سُحبت، أو أن من أرسلها غادر أو أُوقف حسابه أو لم يعد يحق له إرسال الدعوات أو غيّر العامل الثاني للتحقق أو سُجّل خروجه حفاظًا على الأمان، أو أن الشركة أُوقفت بعد إرسال الدعوة، أو أنها أُرسلت قبل مغادرتك الأخيرة للشركة. إذا كنت مدعوًا، فاطلب من الشركة دعوة جديدة.",
    "IDN-040": "لا يمكنك اتخاذ قرار بشأن زيارة الدعم هذه. اطلب ذلك من مالك أو مشرف للشركة كلها.",
    "IDN-042": "لا يمكن تنفيذ هذا على طلب الدعم الآن. أعد تحميل الصفحة لترى حالة الطلب. يسقط الطلب إذا رُفض أو انتهى، أو لم يوافق عليه أحد خلال 24 ساعة، أو أُوقفت الشركة بعد إرساله: عندئذ على الدعم إرسال طلب جديد، حتى لو ظلت الصفحة تعرضه في انتظار الموافقة. أما أي طلب آخر ينتظر الموافقة، فيجب أن يوافق عليه أولًا مالك أو مشرف للشركة كلها.",
    "IDN-065": "تحتاج هذه الموافقة إلى تحقق جديد بالعامل الثاني. أكّد من تطبيق المصادقة ثم أعد المحاولة.",
    "IDN-074": "لم نتمكن من تأكيد حفظ هذا التغيير والإعلان عنه. انتظر دقيقة ثم كرّر الخطوة نفسها لإكماله.",
    "IDN-080": "لا يستطيع فعل هذا لشخص آخر إلا مالك الشركة أو مشرف على الشركة كلها. اطلب ذلك من أحدهم.",
    "IDN-081": "يخص هذا الإجراء مالكًا أو دور المالك. لا يستطيع تنفيذه إلا مالك للشركة كلها. اطلب ذلك من أحدهم.",
    "IDN-082": "هذا آخر مالك للشركة كلها يستطيع تسجيل الدخول، ولا بد للشركة من مالك. يصبح هذا ممكنًا عندما يكون للشركة كلها مالك آخر أعدّ تطبيق المصادقة.",
    "IDN-083": "لم يعد هذا الشخص عضوًا في هذه الشركة. أعد تحميل قائمة الأعضاء.",
    "IDN-084": "لا يمكن إيقاف هذه الشركة أو إعادة فتحها الآن. راجع حالتها، فقد تكون موقوفة أو أُعيد فتحها أو أُغلقت.",
    "IDN-085": "لم يعد هذا الطلب مفتوحًا. راجع حالة الشركة ثم اطلب من أحد مشرفي المنصة إرسال طلب جديد.",
    "IDN-086": "يجب أن يوافق شخص ثانٍ. اطلب ذلك من مشرف آخر للمنصة، ولا يُحتسب حساب آخر للشخص نفسه.",
    "IDN-087": "لم نتمكن من تأكيد حفظ هذا الإجراء وتسجيله. انتظر دقيقة، ثم راجع حالة الشركة وقائمة الطلبات المنتظرة. إذا كنت قد وافقت على طلب، فوافق عليه نفسه مرة أخرى لإكماله. وإذا كنت قد أرسلت طلبًا ولم تجده في القائمة، فأرسله مرة أخرى.",
    "IDN-088": "نُفّذ هذا الطلب وسُجّل من قبل، ولا يلزم شيء آخر. راجع حالة الشركة لمعرفة وضعها الآن.",
    "IDN-089": "اكتب سبب إيقاف هذه الشركة في 10 إلى 500 حرف من نص عادي دون فواصل أسطر. لا تُحتسب المسافات الزائدة ولا علامات التشكيل ضمن الحد الأدنى (10 أحرف). ثم أرسل الطلب مرة أخرى.",
    "IDN-090": "لا يستطيع أحد أن يمنح نفسه دورًا أو أن يزيل أحد أدواره بنفسه. اطلب ذلك من مالك آخر أو مشرف آخر للشركة كلها. إذا كنت مالكًا أو كان الأمر يخص دور المالك، فاطلبه من مالك آخر للشركة كلها. وإذا كنت المالك الوحيد، فيصبح هذا ممكنًا عندما يكون للشركة كلها مالك آخر.",
    "IDN-091": "يمنح هذا الدور صلاحيات المشرف، لذلك يجب أن يبدأ هذا التغيير أو يوافق عليه مالك للشركة كلها. وعلى المالك الذي لم يُعدّ تطبيق المصادقة أن يعدّه أولًا. وإذا لم يكن أي مالك قادرًا على تسجيل الدخول الآن، فيجب الانتظار حتى يتمكن أحدهم من ذلك.",
    "IDN-092": "يحتاج تغيير الأدوار إلى شخصين. اطلب من مالك آخر أو مشرف آخر للشركة كلها أن يوافق عليه.",
    "IDN-093": "كنت عضوًا في هذه الشركة من قبل، وما زالت أدوارك السابقة قيد الإزالة. يمكنك الانضمام بعد إزالتها. جرّب هذه الدعوة مرة أخرى لاحقًا. وإذا لم تنجح أو انتهت مدتها حينها، فاسأل مالك الشركة أو أحد مشرفيها.",
    "IDN-094": "ربما ما زلت مسجّل الدخول في إحدى شركاتك، وربما ما زالت دعوة أرسلتها تعمل هناك. سجّل الدخول مرة أخرى، ثم سجّل الخروج من كل الأجهزة والشركات مرة ثانية. وإذا لم ينجح ذلك أيضًا، أو إذا كان شخص آخر يستخدم حسابك، فاطلب من مالك كل شركة من شركاتك إنهاء جلساتك.",
}
GENERIC_PUBLIC_TEXT = "That did not work. Sign in again, or ask a platform admin."
GENERIC_PUBLIC_TEXT_AR = "لم تنجح العملية. سجّل الدخول من جديد أو اسأل أحد مشرفي المنصة."


def public_text(code: str, lang: str = "en") -> str:
    if lang == "ar":
        return PUBLIC_TEXT_AR.get(code, GENERIC_PUBLIC_TEXT_AR)
    return PUBLIC_TEXT.get(code, GENERIC_PUBLIC_TEXT)


class IdentityError(Exception):
    """Every identity failure. `code` is stable; the message is generic. `reason` is
    an internal sub-reason for the audit detail only (never shown to a user)."""

    def __init__(self, code: str, reason: str = ""):
        if code not in MESSAGES:
            code = "IDN-051"
        self.code = code
        self.reason = reason
        super().__init__(f"{code}: {MESSAGES[code]}")

    @property
    def public_message(self) -> str:
        return public_text(self.code)
