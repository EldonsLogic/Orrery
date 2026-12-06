# OPR-040: Owner-facing error and refusal messages for the chat

Status: draft
Owner: eldon
Plan ID: OPR-040 (G2, Tier 2, spec only)
Related: [ADR-0016](../decisions/ADR-0016-engine-invisibility.md), [ADR-0036](../decisions/ADR-0036-tool-api-domain-errors.md), [tool-api-error-catalog.json](../../contracts/tool-api-error-catalog.json), [chat-rate-limits.md](../security/chat-rate-limits.md), [action-policy-table.md](../security/action-policy-table.md), RULES 32 and 35

Copy status: **every Arabic string below is unreviewed.** An Arabic speaker (Gulf and Egyptian readers) must review it before any string ships (RULES 32; ADR-0033). Until then the catalogue `review` field stays `unreviewed`.

## 1. Purpose and scope

The Operate chat can refuse or fail in a small number of ways. The owner must always learn three things in plain words: what happened, which field or record it concerns, and what to do next. This spec fixes the message for each class, in Arabic and English, with its i18n key and the internal reason code that goes to the log only.

It covers copy and rules. It adds no code and changes no contract. Where a class already has an entry in the Tool API error catalogue (ADR-0036), this spec reuses that entry's id and its `errors.domain.<id>` key and proposes wording changes as a catalogue change for the owner of that contract; it does not edit the catalogue here.

## 2. Rules for every message

1. Plain words. Short sentences, no jargon, no abbreviations an owner would not use in conversation.
2. Name the thing. Every message that concerns a field or record names it by its label in the owner's language (for example "Customer name", "Invoice INV-0042"), through a `{field}` or `{record}` parameter. A message that cannot name the thing says "this" only when the chat has just shown it.
3. Give the next step. Every message ends with one concrete action the owner can take. If the owner cannot fix it, the step is to ask a named role or to contact support.
4. No codes, no engine words (ADR-0016). A message never contains a reason code, an error class, an HTTP status, a stack text, a table or document-type name from the engine, or the words Frappe, ERPNext or "engine". Internal reason codes appear in the log and the audit trail only (section 5).
5. No blame, no alarm. Say "cannot" and "needs", not "forbidden", "illegal" or "failed".
6. Seshna is written in Latin letters in every language, isolated left-to-right in Arabic text (RULES 37). Only Arabic-script text for the rest.
7. Parameters are filled from validated slots, escaped and stripped of bidirectional control characters, as ADR-0036 requires. Values that come from customer data are shown as data and never read as instructions (RULES 25).
8. Every string goes through an i18n key. Arabic and English are equal: a class is not shippable without both.
9. Never reveal what the owner may not see. A refusal for role or tenant reasons must not leak the existence, name or amount of a record the user cannot read (see class E1 and E4 notes).
10. Numbers and dates in a message come from code, not from the model (RULES 21). The model may introduce the message in its own words only for chat flow; the catalogue text above is the authoritative content and is shown as is.

## 3. Message catalogue

Key pattern: `errors.owner.<class_id>`; classes that map to an ADR-0036 entry reuse `errors.domain.<id>`. Placeholders: `{field}` field label, `{record}` record label, `{role}` role label, `{minutes}` whole minutes, `{channel}` channel name (for example WhatsApp), `{person}` contact name, `{period}` period label, `{limit}` limit label, `{action}` the verb phrase for what was asked, `{approver_role}` the role that can do it, `{record_kind}` and `{value}` the kind and number the owner typed, `{item}` `{warehouse}` `{shortfall_qty}` `{currency}` `{date}` `{changed}` `{reset_date}` as in the catalogue, `{reference}` the support reference.

### E1. Not allowed for your role
- Key: `errors.domain.metric_permission_denied` (reads) and `errors.owner.role_not_allowed` (actions)
- English: "Your role ({role}) cannot do this. Ask {approver_role} to do it or to give you access." When the user may read the record, the first sentence names it: "Your role ({role}) cannot {action} {record}."
- Arabic: "دورك ({role}) لا يسمح بتنفيذ هذا الإجراء. اطلب من {approver_role} تنفيذه أو منحك الصلاحية." عند السماح بقراءة السجل: "دورك ({role}) لا يسمح بـ {action} الخاص بـ {record}."
- Next step: ask the named role, or ask the owner of the company to change the role.
- Reason code (log only): `permission_denied`, `metric_permission_denied`
- Note: `{approver_role}` is a role the user is allowed to know exists. If naming it would leak, the message uses "the company owner".

### E2. Needs a second approver
- Key: `errors.owner.second_approver_needed`
- English: "{record} is ready, but it needs a second person to approve it. Ask {approver_role} to open it and approve. Someone other than you must approve it."
- Arabic: "{record} جاهز، لكنه يحتاج إلى موافقة شخص ثانٍ. اطلب من {approver_role} فتحه والموافقة عليه. يجب أن توافق عليه جهة غير مقدّم الطلب."
- Next step: ask the named second person; the chat offers to send them the request. Where the sole-owner fallback applies (action-policy-table, Q-41: R1 to R3 rows, no other person holds the role), the chat instead tells the owner the approval will be recorded as self-approved and asks for step-up; this message is for every other case.
- Reason code (log only): `approval_required`, `SOD-DIFF`

### E2b. No second person is available
- Key: `errors.owner.no_second_approver`
- English: "{record} needs a second person to approve it, and no one else in your company has that role yet. Add a person with the role {role}, then ask again."
- Arabic: "{record} يحتاج إلى موافقة شخص ثانٍ، ولا يوجد في شركتك شخص آخر بهذا الدور حالياً. أضف شخصاً بدور {role} ثم أعد الطلب."
- Next step: add a person with that role. Applies where the sole-owner fallback does not: R4 rows, or an initiator who is not the sole owner (action-policy-table, Q-41).
- Reason code (log only): `no_eligible_approver`

### E2c. The record changed after approval was requested
- Key: `errors.domain.stale_approval_state`
- English: "{record} changed after approval was requested ({changed}). Open it again, check it, and send it for approval once more."
- Arabic: "تغيّر {record} بعد طلب الموافقة ({changed}). افتحه من جديد وراجعه ثم أرسله للموافقة مرة أخرى."
- Next step: refresh and resubmit. `{changed}` is shown as the owner-language word for quantity, amount, status, approver or record.
- Reason code (log only): `stale_approval_state`

### E3. Period closed
- Key: `errors.domain.fiscal_period_closed`
- English: "The accounting period {period} is closed, so {record} cannot be posted to it. Choose a date in an open period, or ask {approver_role} to reopen {period}."
- Arabic: "الفترة المحاسبية {period} مغلقة، ولا يمكن تسجيل {record} فيها. اختر تاريخاً ضمن فترة مفتوحة، أو اطلب من {approver_role} إعادة فتح {period}."
- Next step: change the date, or ask for the period to be reopened.
- Reason code (log only): `fiscal_period_closed`

### E4. Number or record not found
- Key: `errors.owner.record_not_found`
- English: "I could not find {record_kind} {value}. Check the number for typing mistakes, or tell me the customer or date and I will search."
- Arabic: "لم أجد {record_kind} رقم {value}. تحقق من الرقم، أو أخبرني باسم العميل أو التاريخ وسأبحث عنه."
- Next step: correct the number or give another detail.
- Reason code (log only): `not_found`
- Note: the same message is used when the record exists but the user may not read it, so the refusal never confirms existence.

### E4b. Required information is missing or invalid
- Key: `errors.domain.required_field_missing`, `errors.domain.tax_registration_invalid`, `errors.domain.duplicate_tax_id`, `errors.domain.currency_rate_missing`
- English: "{field} is required. Tell me the {field} and I will continue." Tax number: "The tax number you gave is not valid. Check the number on the registration certificate." Duplicate: "This tax number is already registered to another customer or supplier. Check the number, or open the existing record." Currency: "No exchange rate is set for {currency} on {date}. Add the rate, then ask again."
- Arabic: "{field} مطلوب. أخبرني بـ {field} وسأتابع." الرقم الضريبي: "الرقم الضريبي الذي ذكرته غير صحيح. راجع الرقم في شهادة التسجيل." المكرر: "هذا الرقم الضريبي مسجّل لعميل أو مورد آخر. راجع الرقم أو افتح السجل الموجود." العملة: "لا يوجد سعر صرف للعملة {currency} بتاريخ {date}. أضف السعر ثم أعد الطلب."
- Next step: supply or correct the named field.
- Reason code (log only): `required_field_missing`, `tax_registration_invalid`, `duplicate_tax_id`, `currency_rate_missing`

### E5. Channel opted out
- Key: `errors.owner.contact_opted_out`
- English: "{person} has opted out of messages on {channel}, so I did not send it. You can contact {person} another way, or ask them to opt in again."
- Arabic: "تم إلغاء استلام الرسائل عبر {channel} لدى {person}، لذلك لم أرسل الرسالة. يمكنك التواصل مع {person} بطريقة أخرى، أو طلب الاشتراك من جديد."
- Next step: use another channel, or ask the contact to opt in. The chat never offers to override the opt-out.
- Reason code (log only): `consent_opted_out`, `consent_stop`

### E5b. Channel not ready to send
- Key: `errors.owner.channel_not_ready`
- English: "I cannot send on {channel} yet because it is not connected or the template is not approved. Open Settings, Channels, and finish the setup."
- Arabic: "لا أستطيع الإرسال عبر {channel} حالياً لأن القناة غير موصولة أو لأن القالب غير معتمد. افتح الإعدادات ثم القنوات وأكمل الإعداد."
- Next step: finish channel setup.
- Reason code (log only): `channel_unavailable`, `template_not_approved`

### E6. Service busy
- Key: `errors.chat_rate_limited` (existing; waits in minutes) and `errors.owner.service_busy` (fallback with no wait time)
- English (wait known): "You are sending messages faster than I can safely handle. Please wait {minutes} minute(s) and try again." The key is plural-aware (one, other). Fallback: "Seshna is busy right now. Your request was not processed. Please try again in a few minutes."
- Arabic (wait known): "ترسل الرسائل أسرع مما أستطيع معالجته بأمان. انتظر {minutes} ثم حاول مرة أخرى." The minutes value is rendered with an Arabic plural-aware unit (دقيقة، دقيقتان، دقائق، دقيقة) from the i18n plural rules, not a fixed word. الاحتياطي: "<bdi>Seshna</bdi> مشغول حالياً ولم تتم معالجة طلبك. حاول مرة أخرى بعد دقائق."
- Next step: wait, then retry. The message states that nothing was done, so the owner does not repeat an action twice.
- Reason code (log only): `rate_limited`, `user_limit`, `tenant_limit`
- Note: a missing identity, missing policy or store fault is E8 (chat-rate-limits.md rule 2).

### E6b. Still working on your last request
- Key: `errors.owner.run_in_progress`
- English: "I am still working on your last request. Wait for my answer, then send the next one. Nothing was lost."
- Arabic: "ما زلت أعمل على طلبك السابق. انتظر ردي ثم أرسل الطلب التالي. لم يضع شيء."
- Next step: wait for the reply. Costs no quota.
- Reason code (log only): `chat_run_in_progress`

### E7. Limit reached
- Key: `errors.owner.limit_reached`, `errors.owner.budget_reached`, `errors.domain.credit_limit_exceeded`, `errors.domain.insufficient_stock`, `errors.domain.negative_valuation_blocked`
- English (plan or usage limit): "Your company has reached its {limit} for this month. Ask {approver_role} to raise it, or wait until it resets on {reset_date}." Credit: "{person} is over the credit limit, so {record} was not posted. Ask {approver_role} to approve it or record a payment first." Stock: "There is not enough {item} in {warehouse}. Short by {shortfall_qty}. Receive more stock or choose another warehouse." Negative value: "This would make the stock value of {item} negative, so it was stopped. Check the quantity and the cost."
- Arabic (plan or usage limit): "وصلت شركتك إلى {limit} لهذا الشهر. اطلب من {approver_role} رفعه، أو انتظر حتى يُعاد ضبطه في {reset_date}." الائتمان: "{person} تجاوز حد الائتمان، لذلك لم يُسجَّل {record}. اطلب من {approver_role} الموافقة أو سجّل دفعة أولاً." المخزون: "الكمية المتوفرة من {item} في {warehouse} غير كافية، والنقص {shortfall_qty}. استلم كمية إضافية أو اختر مستودعاً آخر." القيمة السالبة: "هذا سيجعل قيمة مخزون {item} سالبة، لذلك تم إيقافه. راجع الكمية والتكلفة."
- Budget (`budget_exceeded`): English "Your company has used this period's AI allowance, so I cannot continue. Ask {approver_role} to raise it, or wait until {reset_date}." Arabic "استهلكت شركتك حصة الذكاء الاصطناعي لهذه الفترة، لذلك لا أستطيع المتابعة. اطلب من {approver_role} رفعها، أو انتظر حتى {reset_date}."
- Next step: raise the limit, free capacity or change the request.
- Reason code (log only): `limit_reached`, `credit_limit_exceeded`, `insufficient_stock`, `negative_valuation_blocked`, `budget_exceeded`

### E8. Fallback: something went wrong on our side
- Key: `errors.owner.something_went_wrong`, `errors.domain.unbalanced_entry`, `errors.domain.metric_bad_event_data`
- Not retryable faults (`identity_missing`, `policy_missing`, `store_error`) use the existing `errors.chat_limit_unavailable` key with the same shape: no "try again", contact support with the reference.
- English: "Something went wrong and nothing was changed. Try again. If it happens again, contact support and give them this reference: {reference}."
- Arabic: "حدث خطأ ولم يتم تغيير أي شيء. حاول مرة أخرى. إذا تكرر ذلك، تواصل مع الدعم وزوّدهم بهذا الرقم المرجعي: {reference}."
- Next step: retry once, then contact support with the reference.
- Reason code (log only): `internal_error`, `engine_error`, `store_error`, `identity_missing`, `policy_missing`, `unbalanced_entry`, `metric_bad_event_data`, `metric_no_principal`, `metric_tenant_mismatch`
- Note: `{reference}` is a short correlation reference for support, not an internal code; it carries no meaning on its own. Every error that cannot be mapped to a class above lands here. The reason is never guessed in the message.

### E9. Record already final
- Key: `errors.domain.record_already_submitted`, `errors.domain.record_already_cancelled`, `errors.domain.document_not_submittable`, `errors.domain.linked_document_exists`
- English: "{record} is already approved and cannot be changed. To correct it, ask me to create a correction." Cancelled: "{record} is already cancelled. Nothing more is needed; open the record to see why." Not ready: "{record} is not ready to approve. Complete the missing details first." Linked: "{record} cannot be removed because other documents depend on it. Cancel those first, or ask {approver_role}."
- Arabic: "{record} معتمد مسبقاً ولا يمكن تعديله. لتصحيحه اطلب مني إنشاء تصحيح." الملغى: "{record} ملغى مسبقاً. لا حاجة لأي إجراء؛ افتح السجل لمعرفة السبب." غير جاهز: "{record} غير جاهز للاعتماد. أكمل البيانات الناقصة أولاً." المرتبط: "لا يمكن حذف {record} لأن مستندات أخرى تعتمد عليه. ألغِ تلك المستندات أولاً أو اسأل {approver_role}."
- Next step: create a correction, finish the details, or clear the links.
- Reason code (log only): `record_already_submitted`, `record_already_cancelled`, `document_not_submittable`, `linked_document_exists`

## 4. Mapping to existing catalogue entries

Existing ADR-0036 entries are reused by id, not duplicated. Wording above is a proposal; where it differs from the current catalogue text, the change goes through a catalogue version bump (minor, backward compatible) in its own plan row, not here. New entries needed in the catalogue, if the chat adopts this spec: `role_not_allowed`, `second_approver_needed`, `no_second_approver`, `record_not_found`, `contact_opted_out`, `channel_not_ready`, `service_busy`, `limit_reached`, `something_went_wrong`.

Not covered (no tool or chat path produces them yet): bank-detail and role-change refusals specific to a single step-up failure, and messages for the owner during the Blueprint review gate. Both need their own rows.

## 5. Where the internal reason goes

The reason code, the full refusal class, the tenant, the user, the correlation reference and any engine detail go to the log and the audit trail (chat-rate-limits.md rule 6; the audit port). The reason code is never sent to the client in a message string. The client receives only the key, the validated parameters and the correlation reference. A mapping gap fails closed to E8, never to engine text (ADR-0036).

## 6. Acceptance check (to run when the strings are loaded into i18n)

1. Every class E1 to E9 has an English string and an Arabic string under its key.
2. Every message has a next step: it contains an action the owner can take (verified by the reviewer against section 3, and by a test that the string is not only a statement).
3. No message, in either language, contains: any engine name (`Frappe`, `ERPNext`, `frappe`, `erpnext`, `engine`, `محرك`), an internal reason code from section 3 (any code listed under "Reason code"), a snake_case identifier, a status number (three digits), a file path or a stack text. A test scans the template text (not filled parameter values, which may legitimately contain digits or customer words) and fails on any match; a second test fills sample parameters and checks only for engine names and reason codes.
4. Parameters render only validated values; a parameter value containing bidi controls or markup comes out stripped (ADR-0036 rule).
5. Seshna appears in Latin letters only, wrapped for left-to-right isolation in Arabic.
6. Arabic strings are marked `unreviewed` until an Arabic speaker signs off; the sign-off is recorded in the catalogue `review` field, not in this file.
7. A class with no mapped message falls back to E8 and writes the reason to the log.

## 7. Open points

- Who reviews the Arabic copy, and the dialect target (Modern Standard with Gulf and Egyptian checks), needs a named reviewer (RULES 32).
- The `{reset_date}` for plan limits depends on the pricing and entitlement rows; until they exist E7's first message cannot name a date and the "wait until it resets" half is dropped.
- Whether the chat may show the name of the second approver, not only the role, needs a privacy decision (small tenants).
