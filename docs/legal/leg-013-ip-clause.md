# Intellectual property clause: draft for counsel

**Draft. Not reviewed by a lawyer. Not to be signed.**

Status: AI draft, not legal advice; Arabic is a draft and needs a native legal reader
Owner: eldon
Plan ID: LEG-013
Related: [anonymised-reuse clause](leg-013-anonymised-reuse-clause.md), [fixed-setup terms](leg-013-fixed-setup-terms.md), [hosting and data ownership](../strategy/05-hosting-and-data.md), [ADR-0008](../decisions/ADR-0008-no-client-specific-code.md), [ADR-0029](../decisions/ADR-0029-engine-disclosure-wording-and-saas-only.md), [ADR-0080](../decisions/ADR-0080-ip-boundary-business-logic-outside-the-engine.md) (Proposed), [counsel scope](counsel-scope-of-work.md) Q28

## What this is
Who owns what between the customer and us. "Customer Data" has the meaning in clause X.1 of the reuse clause.

## Clauses

### I.1 Your data is yours
> You own your Customer Data. You give us only the right to host, copy and process it to provide the Service to you, under this agreement and the data processing agreement.

Why: client owns its data (RULES 26).

<div dir="rtl" lang="ar">

بيانات العميل ملك لك. وأنت تمنحنا فقط حق استضافتها ونسخها ومعالجتها لتقديم الخدمة لك، وفق هذه الاتفاقية واتفاقية معالجة البيانات.

</div>

### I.2 Your Blueprint and configuration
> You own the content of your Blueprint and of the configuration made for your company: your structure, rules, account names and documents. This does not give you ownership of the Service, the components or the general methods they use, or of patterns that any business could have.

Why: the customer keeps its own business design; we keep the building blocks everyone shares.

<div dir="rtl" lang="ar">

أنت تملك محتوى المخطط الخاص بك ومحتوى الإعدادات المُعدّة لشركتك: هيكلك وقواعدك وأسماء حساباتك ومستنداتك. ولا يمنحك ذلك ملكية الخدمة أو مكوّناتها أو الأساليب العامة التي تستخدمها، ولا الأنماط التي يمكن أن تتوافر لدى أي منشأة.

</div>

### I.3 Taking your data out
> While this agreement runs, and for `[Export period]` after it ends, you may get a copy of your Customer Data and Blueprint in commonly used, machine-readable formats, at no extra charge. After that period we delete them under the data processing agreement, except what the law requires us to keep.

Why: export is never held back to keep a customer (strategy 05; pricing: export is never gated).

<div dir="rtl" lang="ar">

لك، طوال مدة هذه الاتفاقية ولمدة `[مدة التصدير]` بعد انتهائها، أن تحصل على نسخة من بيانات العميل ومن المخطط بصيغ شائعة قابلة للقراءة آلياً دون رسوم إضافية. وبعد انقضاء تلك المدة نحذفها وفق اتفاقية معالجة البيانات، باستثناء ما يوجب القانون الاحتفاظ به.

</div>

### I.4 Our product
> We, or our licensors, own the Service, its software, its library of components, templates, interface, documentation and the improvements to them, including components we add after learning of a need from you. While your subscription is paid, you may use them for your own business. This right cannot be passed to others. We do not write software for one customer only, so no setup fee transfers ownership of software.

Why: one product for all customers (ADR-0008); without this a setup fee can look like a purchase of code.

<div dir="rtl" lang="ar">

نملك نحن، أو من رخّص لنا، الخدمة وبرمجياتها ومكتبة مكوّناتها وقوالبها وواجهتها ووثائقها وما يطرأ عليها من تحسينات، بما في ذلك المكوّنات التي نضيفها بعد علمنا بحاجة لديك. ولك استخدامها في أعمالك ما دام اشتراكك مدفوعاً، ولا يجوز نقل هذا الحق إلى الغير. ونحن لا نكتب برمجيات خاصة بعميل بعينه، فلا تنقل أي رسوم إعداد ملكية أي برمجيات.

</div>

### I.5 Online service only
> We provide the Service online. This agreement does not include delivering, installing or licensing a copy of any software to you or to anyone for you, and does not include source code or escrow.

Why: online-only delivery is decided (ADR-0029), and the licence rules for the open-source engine depend on it.

<div dir="rtl" lang="ar">

نقدّم الخدمة عبر الإنترنت. ولا تشمل هذه الاتفاقية تسليم أي نسخة من أي برنامج إليك أو إلى من ينوب عنك، ولا تثبيتها ولا الترخيص بها، ولا تشمل الشيفرة المصدرية ولا إيداعها لدى طرف ثالث.

</div>

### I.6 Open-source parts
> The platform is our own product: our builder, guardrails, component library and interface. The accounting core runs on a mature open-source ERP engine that we host and maintain. We share the full component list under a confidentiality agreement. Open-source parts remain under their own licences, and nothing in this agreement limits rights those licences give.

Why: the wording is fixed by ADR-0029 so that we never claim to have written the engine.

<div dir="rtl" lang="ar">

المنصة منتجنا الخاص: أداة البناء، وضوابط الحماية، ومكتبة المكوّنات، والواجهة. أما النواة المحاسبية فتعمل على محرك ناضج مفتوح المصدر لتخطيط موارد المنشآت نستضيفه ونتولى صيانته. ونطلعك على قائمة المكوّنات كاملة بموجب اتفاقية سرية. وتظل الأجزاء مفتوحة المصدر خاضعة لتراخيصها، ولا يقيّد أي نص في هذه الاتفاقية الحقوق التي تمنحها تلك التراخيص.

</div>

### I.7 Anonymised patterns
> Our right to reuse anonymised configuration patterns is set out only in clause X (Anonymised configuration patterns). That clause applies over I.2 for those patterns.

Why: one place for the reuse right, so the two cannot disagree.

<div dir="rtl" lang="ar">

يقتصر تنظيم حقنا في إعادة استخدام أنماط الإعداد المجهّلة الهوية على البند «س» (أنماط الإعداد المجهّلة الهوية). ويُقدَّم ذلك البند على البند I.2 فيما يخص تلك الأنماط.

</div>

### I.8 Your ideas and your name
> If you suggest an improvement, we may use it without payment; this gives us no right to your Customer Data or your confidential information. We use your name, logo or story only with your written permission.

Why: suggestions should not create ownership disputes; publicity needs consent.

<div dir="rtl" lang="ar">

إذا اقترحت تحسيناً جاز لنا استخدامه دون مقابل، ولا يمنحنا ذلك أي حق في بيانات العميل أو معلوماتك السرية. ولا نستخدم اسمك أو شعارك أو قصتك إلا بإذن كتابي منك.

</div>

### I.9 If someone claims rights
> We will defend you against a claim that our Service, used as this agreement allows, infringes another person's intellectual property, and pay what is finally awarded or agreed by us, up to `[IP indemnity cap]`. You will tell us promptly and let us handle the claim. You are responsible for claims caused by data or content you gave us.

Why: customers commonly ask for it; whether to offer it, and how much, is undecided.

<div dir="rtl" lang="ar">

ندافع عنك ضد أي مطالبة بأن خدمتنا، عند استخدامها وفق ما تجيزه هذه الاتفاقية، تعتدي على حقوق ملكية فكرية للغير، ونتحمل ما يُقضى به نهائياً أو ما نوافق على التسوية به، بحدّ أقصى `[سقف التعويض عن الملكية الفكرية]`. وعليك إبلاغنا دون تأخير وترك إدارة المطالبة لنا. وأنت مسؤول عن المطالبات الناشئة عن بيانات أو محتوى زوّدتنا به.

</div>

## Delivery-of-software check (LEG-020 rule 3)
| Clauses | Gives the customer a copy of software? |
|---|---|
| I.1 to I.4, I.6 to I.9 | No |
| I.5 | No: it excludes delivery, installation, source code and escrow |
| S.1 to S.10 and P.1 to P.9 | No: they cover setup work, money and data copies |
| X.1 to X.8 | No: the licence runs from the customer to us |

## Blanks and questions for the founders
| Blank | Question | Recommendation |
|---|---|---|
| `[Export period]` | How long can a customer export after the end (decision D-1 in [data retention](../security/data-retention.md))? | Long enough to cover one month-end close; state one period for all customers |
| `[IP indemnity cap]` | Do we offer I.9, and up to what? | Offer it, limited to the same amount as `[Liability cap]`. Ask an insurer before signing (LEG-016) |

## Differences by market
Ownership of software, data and configurations, and the form a licence or assignment must take, in Saudi Arabia, the UAE, Egypt and Qatar: UNVERIFIED. No official source was read for this draft.

## For counsel first
1. Do we own what I.4 says we own? The IP assignment from founders, contractors and the earlier prototype (LEG-001) is closed in the plan and its documents are outside the repo, so this draft has not checked it.
2. Whether I.2 and I.4 draw a line a court can apply, and whether AI-drafted configuration attracts any protection.
3. I.6 wording and any notice the open-source licences require (ADR-0029, LEG-018).
4. I.9 and its interaction with the general liability cap.

Before signing: the export in I.3 and the deletion after it are plan rows DAT-006 and DAT-007, both still to do. We must be able to carry them out, by hand if need be, when a customer asks.
