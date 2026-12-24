# Fixed-setup terms: draft for counsel

**Draft. Not reviewed by a lawyer. Not to be signed.**

<div dir="rtl" lang="ar">

**مسودة. لم يراجعها محامٍ، وليست للتوقيع.**

</div>

Status: AI draft, not legal advice; Arabic is a draft and needs a native legal reader
Owner: eldon
Plan ID: LEG-013
Related: [anonymised-reuse clause](leg-013-anonymised-reuse-clause.md), [IP clause](leg-013-ip-clause.md), [paid-pilot terms](leg-013-paid-pilot-terms.md), [counsel scope](counsel-scope-of-work.md) Q26 and Q29, [ADR-0005](../decisions/ADR-0005-human-review-gate-free-first.md), [ADR-0008](../decisions/ADR-0008-no-client-specific-code.md), [pricing](../strategy/07-pricing.md), Q-404 and Q-405 in [open questions](../open-questions.md)

## What this is
The part of the customer agreement about the one-time setup: what we do, what it costs, when it is paid and how it changes. Names in `[square brackets]` are blanks. The Order Form is the page signed for each customer that fills them in. The monthly subscription, service levels and data processing terms are separate documents.

## Clauses

### S.1 Scope
> We set up the Service for your company as described in the Order Form, the page both sides sign: the business areas, companies and branches, user roles, connections to other systems and data to be imported. Anything not written in the Order Form is outside this setup. The Order Form gives `[Target dates]`. They are estimates unless the Order Form says otherwise.

Why: a fixed price only works against a written scope.

<div dir="rtl" lang="ar">

**S.1 النطاق**

نُعدّ «الخدمة» لشركتك وفق ما ورد في «نموذج الطلب»، وهو الصفحة التي يوقّعها الطرفان: مجالات العمل، والشركات والفروع، وأدوار المستخدمين، والربط مع الأنظمة الأخرى، والبيانات المطلوب استيرادها. وكل ما لم يُذكر كتابةً في نموذج الطلب يقع خارج نطاق هذا الإعداد. ويبيّن نموذج الطلب `[المواعيد المستهدفة]`، وهي تقديرية ما لم ينص نموذج الطلب على خلاف ذلك.

</div>

### S.2 Fixed fee
> The setup fee is `[Setup fee]` `[Currency]`, for the scope in the Order Form. If the work takes us longer than we expected, the fee does not go up. Taxes that the law requires on our invoice are added and shown separately. Services from outside providers (for example an e-invoicing provider) are shown as separate lines, at the price agreed in the Order Form before any cost is incurred.

Why: fixed-price setup is our decision (strategy 08); our overrun is our cost.

<div dir="rtl" lang="ar">

**S.2 الرسوم الثابتة**

رسوم الإعداد هي `[رسوم الإعداد]` `[العملة]` مقابل النطاق الوارد في نموذج الطلب. ولا تزيد الرسوم إذا استغرق العمل منّا وقتاً أطول مما توقعنا. وتُضاف الضرائب التي يوجب القانون إدراجها في فاتورتنا وتظهر في بند مستقل. أما خدمات المزوّدين الخارجيين (مثل مزوّد الفوترة الإلكترونية) فتظهر في بنود مستقلة بالسعر المتفق عليه في نموذج الطلب قبل تحمّل أي تكلفة.

</div>

### S.3 Payment in three stages
> The fee is paid in three parts, each invoiced when the stage is reached: (a) `[Share 1]` when you approve the written design of your system (the "Blueprint"); (b) `[Share 2]` when a simulated month of your business passes the checks listed in the Order Form; (c) `[Share 3]` at go-live. Each invoice is due within `[Payment days]` days of its date.

Why: the three stages are decided (Q-405); the shares and due date are not.

<div dir="rtl" lang="ar">

**S.3 السداد على ثلاث مراحل**

تُسدَّد الرسوم على ثلاث دفعات، وتصدر فاتورة كل دفعة عند بلوغ مرحلتها: (أ) `[النسبة الأولى]` عند اعتمادك التصميم المكتوب لنظامك («المخطط»)؛ (ب) `[النسبة الثانية]` عندما تجتاز محاكاةُ شهرٍ من أعمالك الفحوصَ المدرجة في نموذج الطلب؛ (ج) `[النسبة الثالثة]` عند بدء التشغيل الفعلي. وتستحق كل فاتورة خلال `[مهلة السداد بالأيام]` يوماً من تاريخها.

</div>

### S.4 Your approvals and our review
> A person on our team reviews your setup before it is built and again before go-live. You approve the Blueprint and the go-live in writing or in the Service. If you neither approve nor give reasons for refusing within `[Review days]` working days, we may pause the work and the dates move accordingly. Silence is never an approval.

Why: human review is decided (ADR-0005), and a person, not a timer, approves money and go-live.

<div dir="rtl" lang="ar">

**S.4 موافقاتك ومراجعتنا**

يراجع أحد أعضاء فريقنا إعداد نظامك قبل بنائه، ثم مرة أخرى قبل التشغيل الفعلي. وتعتمد أنت المخطط وبدء التشغيل كتابةً أو من داخل الخدمة. وإذا لم تعتمد ولم تبيّن أسباب الرفض خلال `[أيام المراجعة]` أيام عمل، جاز لنا إيقاف العمل مؤقتاً وتُزاح المواعيد تبعاً لذلك. ولا يُعدّ السكوت اعتماداً بأي حال.

</div>

### S.5 What you give us
> You name one person who can decide for your company. You give us correct information and data, access to the systems we are to connect, and answers within a reasonable time. You open and keep in your own name the outside accounts your setup needs, such as the e-invoicing registration and signing certificate, the payment gateway and the bank's payroll file service. You remain responsible for the accuracy of your data and for having the right to give it to us.

Why: setup stalls without a decision maker and real information.

<div dir="rtl" lang="ar">

**S.5 ما تقدّمه لنا**

تسمّي شخصاً واحداً مخوّلاً باتخاذ القرار عن شركتك. وتزوّدنا بمعلومات وبيانات صحيحة، وتتيح لنا الوصول إلى الأنظمة المطلوب ربطها، وتجيب عن استفساراتنا خلال مدة معقولة. وتفتح باسمك الحسابات الخارجية التي يحتاج إليها الإعداد وتُبقيها سارية، مثل التسجيل في منظومة الفوترة الإلكترونية وشهادة التوقيع وبوابة الدفع وخدمة ملف الرواتب لدى البنك. وتظل مسؤولاً عن دقة بياناتك وعن حقك في تزويدنا بها.

</div>

### S.6 Changes
> A change to the scope takes effect only when both sides agree it in writing, with its effect on the fee and the dates. Fixing our own errors against the agreed scope is not a change and costs you nothing.

Why: protects the customer from surprise bills and us from silent growth of scope.

<div dir="rtl" lang="ar">

**S.6 التغييرات**

لا يسري أي تغيير في النطاق إلا إذا اتفق عليه الطرفان كتابةً، مع بيان أثره في الرسوم والمواعيد. ولا يُعدّ تصحيحُنا لأخطائنا قياساً على النطاق المتفق عليه تغييراً، ولا يكلّفك شيئاً.

</div>

### S.7 Needs that are not covered
> We build one product for all customers and do not write code for one customer only. If you need something the Service does not cover, we tell you in writing. We may offer to add it to the Service for all customers, on terms agreed in writing. If it is already in your Order Form, it leaves the scope only by a change agreed under clause S.6.

Why: no client-specific code is a fixed rule (ADR-0008).

<div dir="rtl" lang="ar">

**S.7 الاحتياجات غير المشمولة**

نبني منتجاً واحداً لجميع العملاء، ولا نكتب برمجيات خاصة بعميل بعينه. وإذا احتجت إلى ما لا تغطيه الخدمة أبلغناك كتابةً. ولنا أن نعرض إضافته إلى الخدمة لصالح جميع العملاء بشروط يُتفق عليها كتابةً. وإذا كان وارداً في نموذج طلبك، فلا يخرج من النطاق إلا بتغيير يُتفق عليه وفق البند S.6.

</div>

### S.8 Compliance and figures
> Where your Order Form includes accounting, tax, e-invoicing or payroll, those figures are calculated by fixed program rules. AI helps draft your setup; people approve it. You remain responsible for your books, your filings and your legal duties. Before go-live your accountant checks the setup and confirms the opening balances in writing. This clause does not remove our responsibility for faults in our Service.

Why: matches our principle that money and tax maths are never written by AI, without shifting every risk to the customer.

<div dir="rtl" lang="ar">

**S.8 الامتثال والأرقام**

إذا شمل نموذج طلبك المحاسبة أو الضرائب أو الفوترة الإلكترونية أو الرواتب، فإن أرقامها تُحتسب بقواعد برمجية ثابتة. ويساعد الذكاء الاصطناعي في صياغة إعداد نظامك، ويعتمده أشخاص. وتظل مسؤولاً عن دفاترك وإقراراتك والتزاماتك القانونية. ويراجع محاسبك الإعداد قبل التشغيل الفعلي ويؤكد الأرصدة الافتتاحية كتابةً. ولا يُسقط هذا البند مسؤوليتنا عن الأخطاء في خدمتنا.

</div>

### S.9 Ending before go-live
> Either side may end the setup before go-live by `[Setup notice]` days' written notice. You pay for the stages already reached and nothing for later stages. If we end it without your being at fault, `[Refund rule]`. You may ask for a copy of your data and your Blueprint.

Why: a customer should not pay for stages that never happen. The refund when we end it is undecided.

<div dir="rtl" lang="ar">

**S.9 الإنهاء قبل التشغيل الفعلي**

لأيٍّ من الطرفين إنهاء الإعداد قبل التشغيل الفعلي بإشعار كتابي مدته `[مهلة إنهاء الإعداد بالأيام]` يوماً. وتدفع مقابل المراحل التي بلغها العمل فقط، ولا تدفع شيئاً عن المراحل اللاحقة. وإذا أنهيناه دون خطأ منك، `[قاعدة رد المبالغ]`. ولك أن تطلب نسخة من بياناتك ومن المخطط.

</div>

### S.10 Liability, law and parties
> This agreement is between you and `[Contracting company]`, registered in `[Place of registration]`. It is governed by the law of `[Governing law]` and disputes go to `[Court or arbitration seat]`. Our total liability is limited to `[Liability cap]`. No limit applies where the law does not allow one. The `[Language that prevails]` text prevails if the Arabic and English differ, unless the law requires otherwise.

Why: these need a company and counsel; nothing here is decided.

<div dir="rtl" lang="ar">

**S.10 المسؤولية والقانون والأطراف**

هذه الاتفاقية بينك وبين `[الشركة المتعاقدة]` المسجلة في `[مكان التسجيل]`. وتخضع لقانون `[القانون الواجب التطبيق]`، وتُنظر المنازعات أمام `[المحكمة أو مقر التحكيم]`. وتقتصر مسؤوليتنا الإجمالية على `[سقف المسؤولية]`، ولا يسري أي حدٍّ حيث لا يجيزه القانون. وعند اختلاف النصين العربي والإنجليزي يُعتدّ بالنص `[اللغة المعتمدة]` ما لم يوجب القانون خلاف ذلك.

</div>

## Blanks and questions for the founders
Each recommendation is a suggestion, not a decision.

| Blank | Question | Recommendation |
|---|---|---|
| `[Setup fee]` | What do we charge per tier? | Start from the test range in [pricing](../strategy/07-pricing.md) (three tiers, Q-404), which are hypotheses (Q-400). Put the figure only in the Order Form |
| `[Currency]` | Which currency per market, and who carries exchange risk in Egypt (Q-216)? | SAR, AED and QAR for those markets. Egypt: state the price in EGP with a short quote validity, unless counsel allows a US-dollar reference |
| `[Share 1]` to `[Share 3]` | How is the fee split? | Put the larger part in the first two stages, so most of the work is paid before go-live |
| `[Payment days]` | When is an invoice due? | A short term, and work on the next stage pauses while an invoice is overdue |
| `[Review days]` | How long may the customer take to answer? | A few working days, the same in every contract |
| `[Refund rule]` | What do we return if we end the setup? Does it also apply when we end a pilot after go-live? | Refund what was paid for the stage not yet delivered; consider refunding all of it if no usable system was delivered. For a pilot ended after go-live: yes, for the subscription paid in advance |
| `[Setup notice]` | How much notice to end a setup? | A short period, the same for both sides |
| `[Target dates]` | Do we promise dates? | No: give estimates in the Order Form |
| Outside providers (S.2) | At cost, or with a margin? [Pricing](../strategy/07-pricing.md) plans cost plus a small margin | A small margin, shown as one price per line |
| Accountant (S.8) | Who pays the customer's accountant? | The customer; say so in the Order Form |
| S.9 before the Blueprint is approved | A customer who leaves before approving pays nothing and may take the draft. Accept this? | Accept it: the risk is one stage, and holding a design back breaks the export promise |
| Branch in Saudi Arabia or the UAE | Is such a branch of a customer elsewhere outside the sold scope too? The ADRs name markets only | Yes, until that market's release passes |
| `[Contracting company]`, `[Place of registration]` | Which company signs? LEG-010 is closed in the plan, and no company is recorded in the repo | The entity you form. The checklist suggests a UAE entity, pending counsel (UNVERIFIED) |
| `[Governing law]`, `[Court or arbitration seat]` | Which law and forum? | The law and courts, or arbitration seat, of the company's home, if counsel confirms it can be enforced in the customer's market |
| `[Liability cap]` | How much can we owe? | The fees the customer paid in a set recent period, with separate treatment for data protection, confidentiality and fraud |
| `[Language that prevails]` | Arabic or English? | Arabic where the law or a court requires it; otherwise counsel's advice |

## Differences by market
Nothing below changes the clause text yet. Official sources were not re-fetched for this draft; they are carried from [ADR-0129](../decisions/ADR-0129-hosting-provider-google-cloud-primary-azure-uae-and-fallback.md) (Proposed) with its access dates.

| Market | Point |
|---|---|
| Saudi Arabia | Not sold until the Saudi release passes ([ADR-0104](../decisions/ADR-0104-sa-ae-excluded-from-sold-scope-until-release.md)). VAT Implementing Regulations Art. 66 requires records to be kept in the Kingdom, including by electronic access from it (unofficial English: https://www.zatca.gov.sa/en/RulesRegulations/Taxes/Documents/Implmenting%20Regulations%20of%20the%20VAT%20Law_EN.pdf, accessed 2026-12-17) |
| UAE | Not sold until the UAE release passes (ADR-0104). Contract language, VAT on our invoices and limits on liability clauses: UNVERIFIED |
| Egypt | No hosting place is chosen (ADR-0129, Proposed); sending personal data abroad needs a licence or permit, or the founders' recorded risk acceptance for model calls only (EG-RD1 in the [real-data checklist](../compliance/real-data-and-live-posting-checklists.md)). Contract language, currency and collection rules, VAT and withholding on our invoices: UNVERIFIED |
| Qatar | Income Tax Executive Regulations Art. 36(1) concerns where books are kept (unofficial English: https://gta.gov.qa/assets/pdf/Income%20Tax%20Law%20EN%202024.pdf, accessed 2026-12-10). Its effect on a hosted service and the other contract points: UNVERIFIED |

## For counsel first
1. Whether the liability cap, its exclusions and S.8 hold in each market.
2. Whether payment in stages and S.9 are enforceable, and any mandatory consumer or small-business protection.
3. Governing law, forum, language and e-signature.
4. Tax wording on our own invoices, and who bears tax the customer must withhold from our fee.
5. Whether a cap on our liability only, and none on the customer's, is fair and valid.
6. Confidentiality for customers who are not in a pilot: clause P.9 belongs in the general terms before such a customer signs.
