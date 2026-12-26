# Anonymised-reuse clause: draft and research record

**Draft. Not reviewed by a lawyer. Not to be signed.**

<div dir="rtl" lang="ar">

**مسودة. لم يراجعها محامٍ، وليست للتوقيع.**

</div>

Status: AI draft, not legal advice; not counsel-reviewed
Owner: eldon
Plan ID: LEG-013
Related: [DAT-008 in the plan](../PLAN.md), [data.md](../architecture/data.md) rule 6, [component-library.md](../architecture/component-library.md) (generalised patterns), [checklist.md](checklist.md) item 7 and 14, [dpa-outline-for-counsel.md](dpa-outline-for-counsel.md), [counsel-scope-of-work.md](counsel-scope-of-work.md) Q27, [real-data checklist](../compliance/real-data-and-live-posting-checklists.md) RD1

## What this is
A draft of the anonymised-reuse clause for the customer agreement, written from official sources read on 2026-12-17. It sets what DAT-008 (the anonymisation pipeline) may do and the limits it must keep. The rest of the LEG-013 contract template is drafted separately: [fixed-setup terms](leg-013-fixed-setup-terms.md), [IP clause](leg-013-ip-clause.md), [paid-pilot terms](leg-013-paid-pilot-terms.md). Counsel has not reviewed this text; review before the first customer signs it (GTM-005) is tracked by the founder outside the plan. LEG-013 stays `doing` until counsel has reviewed the drafts.

Access date for every source below: 2026-12-17. `UNVERIFIED` means the official text was not opened or the point is unsettled.

## Draft clause (English)

> **X. Anonymised configuration patterns**
>
> X.1 **Definitions.** "Customer Data" means all data the Customer or its users enter into, upload to or generate in the Service, including personal data and the Customer's confidential business information. "Configuration Pattern" means the structure of a configuration of the Service, such as the shape of a chart of accounts, a workflow, an approval rule, a document layout or a list of field types, without any value, name, label or text taken from Customer Data. "Anonymised Pattern" means a Configuration Pattern that has been processed under clause X.3 so that neither the Customer, any of its users, employees, customers or suppliers, nor any other natural or legal person can be identified from it, alone or combined with other information reasonably available to us, by any means reasonably likely to be used.
>
> X.2 **Instruction.** The Customer instructs and authorises us, as its processor, to derive Configuration Patterns from its configuration and to anonymise them under clause X.3, for the sole purpose of improving the Service for all customers. This processing is part of the services under this agreement and the data processing agreement.
>
> X.3 **How anonymisation is done.** We will: (a) run the derivation inside the Customer's hosting region, so that only Anonymised Patterns leave it; (b) remove every value, free-text entry, name, label, number, date, document and attachment taken from Customer Data, and re-express any pattern we keep in our own generic wording with fictional example data; (c) keep a pattern only where its structure is not specific to the Customer, and not where it would reveal the Customer's identity, its business relationships, prices, volumes or other confidential information; (d) assess, before release and at least yearly, whether any Anonymised Pattern could be re-identified, record the techniques used and the result, and withdraw any pattern that fails; (e) treat data that is only pseudonymised, or that can be linked back with other information, as Customer Data and not as an Anonymised Pattern; (f) exclude payroll, human-resources, health, identity-document and personal bank data, and anything derived from them, from derivation altogether, even when de-identified.
>
> X.4 **Licence.** The Customer grants us a non-exclusive, perpetual, royalty-free, worldwide licence to use, modify and include Anonymised Patterns in the Service and its component library for all customers. Anonymised Patterns are not Customer Data and are not Customer confidential information once clause X.3 is met. The Customer keeps all rights in Customer Data.
>
> X.5 **Limits.** We will not: (a) use Customer Data, or prompts, outputs or transcripts that contain it, to train or fine-tune any machine-learning model, ourselves or through a provider; (b) put Customer Data in evaluation or test sets; (c) sell or publish Customer Data or any pattern that identifies the Customer, or disclose either to a third party, except to providers who process Customer Data for us under the data processing agreement, to a recipient the Customer asks us to send it to (such as a tax authority or a bank), or where the law requires it; (d) attempt to re-identify any person or customer from an Anonymised Pattern.
>
> X.6 **Records and audit.** On written request, once a year, we will give the Customer a summary of the anonymisation method and the latest re-identification assessment.
>
> X.7 **Opt-out.** `OPEN FOUNDER DECISION (D-5, LEG-013)`: whether the Customer may opt out of X.2 and X.4 at signing or later, and whether an opt-out affects price. No text is proposed until the founders decide.
>
> X.8 **End of agreement.** Clause X.4 survives the end of this agreement for Anonymised Patterns already made. Clause X.2 ends with the agreement; Customer Data is returned and deleted under the data processing agreement.

## Draft clause (Arabic)
Draft, needs a native legal reader. Prepared from the English above; where they differ, the English is the working text until counsel settles both.

<div dir="rtl" lang="ar">

**X. أنماط الإعداد المجهّلة الهوية**

**X.1 التعريفات.** «بيانات العميل» هي جميع البيانات التي يُدخلها العميل أو مستخدموه إلى الخدمة أو يرفعونها إليها أو ينشئونها فيها، بما فيها البيانات الشخصية ومعلومات العميل التجارية السرية. و«نمط الإعداد» هو بنية إعدادٍ من إعدادات الخدمة، مثل شكل دليل الحسابات أو سير العمل أو قاعدة الاعتماد أو تخطيط المستند أو قائمة أنواع الحقول، دون أي قيمة أو اسم أو تسمية أو نص مأخوذ من بيانات العميل. و«النمط المجهّل الهوية» هو نمط إعدادٍ عولج وفق البند X.3 بحيث لا يمكن، بأي وسيلة يُرجَّح استخدامها بصورة معقولة، التعرف منه على العميل أو أيٍّ من مستخدميه أو موظفيه أو عملائه أو مورّديه أو على أي شخص طبيعي أو اعتباري آخر، سواء بمفرده أو بضمّه إلى معلومات أخرى متاحة لنا بصورة معقولة.

**X.2 التعليمات.** يكلّفنا العميل ويفوّضنا، بصفتنا معالِج البيانات لديه، باستخلاص أنماط الإعداد من إعداداته وتجهيل هويتها وفق البند X.3، لغرض وحيد هو تحسين الخدمة لجميع العملاء. وتُعدّ هذه المعالجة جزءاً من الخدمات بموجب هذه الاتفاقية واتفاقية معالجة البيانات.

**X.3 طريقة تجهيل الهوية.** نلتزم بما يلي: (أ) إجراء الاستخلاص داخل منطقة استضافة العميل، بحيث لا تغادرها إلا الأنماط المجهّلة الهوية؛ (ب) حذف كل قيمة أو نص حر أو اسم أو تسمية أو رقم أو تاريخ أو مستند أو مرفق مأخوذ من بيانات العميل، وإعادة صياغة أي نمط نحتفظ به بعباراتنا العامة مع بيانات توضيحية وهمية؛ (ج) عدم الاحتفاظ بنمط إلا إذا كانت بنيته غير خاصة بالعميل، وعدم الاحتفاظ به متى كان يكشف هوية العميل أو علاقاته التجارية أو أسعاره أو أحجام أعماله أو غيرها من المعلومات السرية؛ (د) تقييم إمكانية إعادة التعرف على أي نمط مجهّل الهوية قبل إطلاقه ومرة على الأقل كل سنة، وتوثيق الأساليب المستخدمة والنتيجة، وسحب أي نمط لا يجتاز التقييم؛ (هـ) معاملة البيانات التي اقتُصر على إخفاء هويتها باسم مستعار، أو التي يمكن إعادة ربطها بمعلومات أخرى، على أنها بيانات العميل وليست نمطاً مجهّل الهوية؛ (و) استبعاد بيانات الرواتب والموارد البشرية والصحة ووثائق الهوية والحسابات البنكية الشخصية، وكل ما يُشتق منها، من الاستخلاص كلياً، ولو بعد إزالة المعرّفات منها.

**X.4 الترخيص.** يمنحنا العميل ترخيصاً غير حصري ودائماً ودون مقابل مالي وسارياً في جميع أنحاء العالم لاستخدام الأنماط المجهّلة الهوية وتعديلها وإدراجها في الخدمة وفي مكتبة مكوّناتها لصالح جميع العملاء. ولا تُعدّ الأنماط المجهّلة الهوية من بيانات العميل ولا من معلوماته السرية متى استُوفيت شروط البند X.3. ويحتفظ العميل بجميع الحقوق في بيانات العميل.

**X.5 القيود.** نلتزم بعدم: (أ) استخدام بيانات العميل، أو المدخلات أو المخرجات أو المحادثات المحتوية عليها، لتدريب أي نموذج تعلّم آلي أو ضبطه، سواء بأنفسنا أو عبر مزوّد؛ (ب) وضع بيانات العميل ضمن مجموعات التقييم أو الاختبار؛ (ج) بيع بيانات العميل أو أي نمط يكشف هوية العميل أو نشر أيٍّ منهما، أو الإفصاح عن أيٍّ منهما لطرف ثالث، باستثناء المزوّدين الذين يعالجون بيانات العميل لصالحنا بموجب اتفاقية معالجة البيانات، أو جهة يطلب العميل إرسال البيانات إليها (مثل سلطة ضريبية أو بنك)، أو متى أوجب القانون ذلك؛ (د) محاولة إعادة التعرف على أي شخص أو عميل انطلاقاً من نمط مجهّل الهوية.

**X.6 السجلات والتدقيق.** نقدّم للعميل، بناءً على طلب كتابي ومرة في السنة، ملخصاً لأسلوب تجهيل الهوية ولآخر تقييم لإمكانية إعادة التعرف.

**X.7 الانسحاب.** `[قرار المؤسسين بشأن الانسحاب]`: لم يُقرَّر بعد ما إذا كان للعميل الانسحاب من البندين X.2 وX.4 عند التوقيع أو لاحقاً، وما إذا كان ذلك يؤثر في السعر.

**X.8 انتهاء الاتفاقية.** يستمر سريان البند X.4 بعد انتهاء هذه الاتفاقية بالنسبة إلى الأنماط المجهّلة الهوية التي أُنتجت فعلاً. وينتهي البند X.2 بانتهاء الاتفاقية، وتُعاد بيانات العميل وتُحذف وفق اتفاقية معالجة البيانات.

</div>

## Why, one line per sub-clause
| Clause | Why |
|---|---|
| X.1 | Says exactly what may leave the customer's data: structure only |
| X.2 | We act on the customer's written instruction |
| X.3 | Anonymising has to be real, checked and repeated |
| X.4 | Lets one customer's lesson improve the product for all |
| X.5 | Plain promises a customer can hold us to |
| X.6 | Lets the customer check without opening other customers' data |
| X.7 | Not decided, so no text is offered |
| X.8 | Patterns already made cannot be pulled back out; data is returned and deleted |

For X.7 (decision D-5 in [data classification](../security/data-classification.md)) the recommendation is: offer an opt-out from patterns made after the request, at no change in price, so consent is real.

## What the clause permits for DAT-008
- Deriving Configuration Patterns from a tenant's configuration, as processor work under the customer's instruction (X.2).
- Anonymising them in the tenant's region and promoting the result to the library for every tenant (X.3, X.4), matching the "written fresh, fictional test data" rule in [component-library.md](../architecture/component-library.md).
- Keeping already promoted patterns after the customer leaves (X.8).
- Nothing from payroll, HR, health, identity-document or personal bank data (X.3(f); [data-classification.md](../security/data-classification.md) bars that class from reuse without a new decision).

## Limits and the source behind each

| # | Limit for DAT-008 | Clause | Source (opened 2026-12-17 unless marked) |
|---|---|---|---|
| L1 | Anonymising personal data is itself processing, so it needs the customer's written instruction as controller. Open: whether we act as processor or as controller for this purpose (see the open list) | X.2 | SDAIA, Guide to the PDPL for controllers and processors, p.14: https://dgp.sdaia.gov.sa/wps/wcm/connect/f579bc32-fda8-47bd-bc6f-66b8cb77985c/ENG-Guide+to+the+saudi+PDP+law+for+controllersprocessors.pdf?MOD=AJPERES . Saudi PDPL Art. 8 (controller chooses processors with guarantees) and Art. 1(19) (processor acts on the controller's behalf): https://misa.gov.sa/app/uploads/2025/08/PersonalDataProtectionLaw.pdf (official text on a government mirror). Egypt Law 151/2020 Art. 5(1) (processor acts only on written instructions), unofficial translation: https://acc.com/sites/default/files/program-materials/upload/Data%20Protection%20Law%20-%20Egypt%20-%20EN%20-%20MBH.PDF . Saudi Implementing Regulations Art. 17(4) (a processor acting outside its instructions is treated as a controller): `UNVERIFIED`, search extract only. UAE Decree-Law 45/2021 Art. 8 processor duties: `UNVERIFIED`, official text not opened (https://uaelegislation.gov.ae/en/legislations/1972 refused the fetch) |
| L2 | Anonymisation must be irreversible; anonymised data then falls outside the Saudi PDPL | X.1, X.3 | Saudi Implementing Regulations Art. 1 definition (identification "permanently" impossible), quoted in the SDAIA Guide p.14 (URL as L1). The Guide says data subject rights do not apply to anonymised data |
| L3 | Re-identification risk assessed, techniques recorded and reviewed regularly | X.3(d), X.6 | SDAIA, Personal Data Destruction, Anonymization and Pseudonymization Guideline v1.0 (2024), pp.7 to 10, non-binding (p.5): https://dgp.sdaia.gov.sa/wps/wcm/connect/26a4b6a4-121f-4dc1-b22a-08b5f71ce101/Personal+Data+Destruction,+Anonymization,+and+Encryption+Guideline.pdf?MOD=AJPERES . It ties the assessment to Implementing Regulations Art. 25(1) (`UNVERIFIED`, not opened) |
| L4 | Pseudonymised or linkable data stays personal data | X.3(e) | SDAIA guideline p.8 (URL as L3). Qatar Law 13/2016 Art. 1: personal data is data of a person whose identity is defined "or can be reasonably defined", alone or with other data; NCSA unofficial English translation (the Arabic Gazette text governs): https://ncsa.gov.qa/shared/document_library/94787172324409/33000/8821/1.0~735ebb9c-e29e-4acb-a7ed-96449884a20b?mimetype=application%2Fpdf&filename=Law+No.+%2813%29+of+2016+on+Protecting+Personal+Data+Privacy.pdf . Egypt Law 151/2020 Art. 1: identified or identifiable person (translation as L1) |
| L5 | The Egypt and Qatar laws, as read here, define no anonymisation standard, so the Saudi standard is applied in all four markets | X.3 | Our own rule, from L2 to L4. Egypt Executive Regulations (2025) reportedly cover anonymisation: `UNVERIFIED`, text not retrieved. UAE Art. 1 definition of anonymisation: `UNVERIFIED` (official text not opened) |
| L6 | No values, names, labels or free text from the tenant; re-expressed with fictional data | X.1, X.3(b) | SDAIA guideline pp.9 to 10 (generalisation, aggregation without inference about individuals), URL as L3; [component-library.md](../architecture/component-library.md) generalised-pattern rule (our own rule). Labels and field names can carry names of people and firms |
| L7 | Derivation runs in the tenant's region; only anonymised output leaves | X.3(a) | Saudi PDPL Art. 29 (transfer abroad only for listed purposes and conditions), URL as L1. Egypt Law 151/2020 Art. 14 (transfer abroad needs equal protection and a licence), translation as L1. Our hosting rule Q-10 and Q-880 ([open-questions](../open-questions.md)) |
| L8 | Customer's confidential business information is protected even when no person is named | X.1, X.3(c), X.5(c) | Our own rule. Privacy laws above cover natural persons only; trade-secret and confidentiality statutes in the four markets were not read (`UNVERIFIED`) |
| L9 | No training on tenant data, no tenant data in evaluation sets | X.5(a), X.5(b) | Our own rule: [checklist.md](checklist.md) item 7, [dpa-outline-for-counsel.md](dpa-outline-for-counsel.md) AI clause |
| L10 | Retention: Customer Data deleted at the end, except the records and backups named in clause I.3; anonymised patterns kept | X.8 | Saudi PDPL Art. 18(1) (destroy when no longer needed, or keep without identifiers), URL as L1. Egypt Art. 4(7) and 5(4), translation as L1 |
| L11 | Restricted data (payroll, HR, health, identity documents, personal bank data) is never used for reuse, even de-identified | X.3(f) | Our own rule: [data-classification.md](../security/data-classification.md) (restricted class, reuse barred without a new decision) |

## UNVERIFIED and open
- **Processor or controller for this purpose: open for counsel.** The purpose (improving the Service for all customers) is ours, not the customer's. Saudi PDPL Art. 1(18) defines the controller as the party that specifies the purpose, and Arts. 5(1) and 10 restrict processing for a changed purpose. Egypt Law 151/2020 Art. 5(6) bars a processor from processing that contradicts the controller's purpose or activity, except not-for-profit statistical or educational use. The SDAIA anonymisation guideline (pp.7 to 8) puts the anonymisation duties on the controller. Until counsel settles this, X.2 may not give us a legal basis: the clause does not say who holds the legal basis or who informs the individuals, and that must be fixed before signing. Sources: URLs in L1 and L3.
- Customer opt-out (X.7, decision D-5 in [data-classification.md](../security/data-classification.md)): founders decide.
- Saudi Implementing Regulations Arts. 9, 17, 18 and 25 (sdaia.gov.sa refused the fetch); SDAIA's draft amendments to the Implementing Regulations (consultation reported to close 2026-11-05) may change the anonymisation text.
- SDAIA's General Rules for Secondary Use of Data, Data Sharing Policy and Data Monetization Policy are listed at https://dgp.sdaia.gov.sa/wps/portal/pdp/knowledgecenter but not read; relevance to a private SaaS vendor unknown.
- UAE Decree-Law 45/2021, every article; DIFC, ADGM and QFC regimes not checked.
- Egypt Executive Regulations (Ministerial Decision 816/2025, reported) not read.
- Qatar Law 13/2016 read only in the unofficial NCSA translation.
- Enforceability of a perpetual licence over anonymised patterns, and of X.7, in each market.
- Counsel review of the whole clause and a native legal reading of the Arabic draft before GTM-005 signs a pilot.
