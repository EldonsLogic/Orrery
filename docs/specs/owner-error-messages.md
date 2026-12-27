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

Key pattern: `errors.owner.<class_id>` for chat-level classes, which belong to the chat error table (`services/operate/chat/errors.py`) and not to the Tool API catalogue; only classes that map to an ADR-0036 Tool API domain error reuse `errors.domain.<id>`, and those entries stay in that catalogue. Placeholders: `{field}` field label, `{record}` record label, `{role}` role label, `{minutes}` whole minutes, `{channel}` channel name (for example WhatsApp), `{person}` contact name, `{period}` period label, `{limit}` limit label, `{action}` the verb phrase for what was asked, `{approver_role}` the role that can do it, `{record_kind}` and `{value}` the kind and number the owner typed, `{item}` `{warehouse}` `{shortfall_qty}` `{currency}` `{date}` `{changed}` `{reset_date}` as in the catalogue, `{reference}` the support reference.

### E1. Not allowed for your role
- Key: `errors.domain.metric_permission_denied` (reads) and `errors.owner.role_not_allowed` (actions)
- English: "Your role ({role}) cannot do this. Ask {approver_role} to do it or to give you access." When the user may read the record, the first sentence names it: "Your role ({role}) cannot {action} {record}."
- Arabic: "دورك ({role}) لا يسمح بتنفيذ هذا الإجراء. اطلب من {approver_role} تنفيذه أو منحك الصلاحية." عند السماح بقراءة السجل: "دورك ({role}) لا يسمح بـ {action} الخاص بـ {record}."
- Next step: ask the named role, or ask the owner of the company to change the role.
- Reason code (log only): `permission_denied`, `metric_permission_denied`
- Note: `{approver_role}` is a role the user is allowed to know exists. If naming it would leak, the message uses "the company owner".

### E2. Ready for your review
- Key: `errors.owner.review_needed`
- When: the runtime parked an R2 call, or a tainted R1 call, for the user to confirm (`approval_required` status; the user confirms, ADR-0043 rule 3). A human who submits an agent's draft becomes its initiator (action-policy-table).
- Route condition: the "open and confirm" copy below is used only when the runtime returns, for that parked call, a verified route that this user can open and that lets them confirm it (the approval inbox, OPR-007 and WEB-005, both todo). Until such a route exists, and for any parked call without one (a parked create may have no record yet), only the no-route copy is used. The chat never invents a route, never shows a button without one and never mentions an approvals inbox.
- English (verified route): "{record} is ready for your review. Open it, check the details, and confirm it when you are happy."
- Arabic (verified route): "{record} جاهز لمراجعتك. افتحه وراجع التفاصيل ثم أكّده عندما تكون راضياً عنه."
- English (no route): "{action} is waiting for confirmation, and I cannot confirm it from this chat yet. Ask {approver_role} to complete it, or contact support and give them this reference: {reference}."
- Arabic (no route): "{action} بانتظار التأكيد، ولا أستطيع تأكيده من هذه المحادثة حالياً. اطلب من {approver_role} إتمامه، أو تواصل مع الدعم وزوّدهم بهذا الرقم المرجعي: {reference}."
- Next step: with a verified route, open the item and confirm; with no route, ask the named role or contact support with the reference (E9 style). The no-route copy names no record, because a parked create may have none, and contains no instruction to open or confirm anything.
- Reason code (log only): `approval_required`

### E2a. Needs a second approver
- Key: `errors.owner.second_approver_needed`
- When: chosen from the evaluated policy outcome for that action, never from `approval_required` alone. Any rule that requires a different approver qualifies: `SOD-DIFF`, and `SOD-DIFF-AUTHOR` (for example AP-FIN-01 above its limit, action-policy-table). The sole-owner fallback (Q-41) is applied first; this message is for what remains.
- English: "{record} is ready, but it needs a second person to approve it. Ask {approver_role} to open it and approve. Someone other than you must approve it." The "open it" instruction is used only under the E2 route condition; with no verified route the second sentence is "Ask {approver_role} to approve it." (Arabic: "اطلب من {approver_role} الموافقة عليه.").
- Arabic: "{record} جاهز، لكنه يحتاج إلى موافقة شخص ثانٍ. اطلب من {approver_role} فتحه والموافقة عليه. يجب أن توافق عليه جهة غير مقدّم الطلب."
- Next step: ask the named second person; conditional: the chat offers to send them the request once OPR-007 (todo) exists. Where the sole-owner fallback applies (action-policy-table, Q-41: R1 to R3 rows, no other person holds the role), the chat instead tells the owner the approval will be recorded as self-approved and asks for step-up; this message is for every other case.
- Reason code (log only): the evaluated outcome, `SOD-DIFF` or `SOD-DIFF-AUTHOR`

### E2b. No second person is available
- Key: `errors.owner.no_second_approver`
- English: "{record} needs a second person to approve it, and no one else in your company has that role yet. Add a person with the role {role}, then ask again."
- Arabic: "{record} يحتاج إلى موافقة شخص ثانٍ، ولا يوجد في شركتك شخص آخر بهذا الدور حالياً. أضف شخصاً بدور {role} ثم أعد الطلب."
- Next step: add a person with that role. Applies where the sole-owner fallback does not: R4 rows, or an initiator who is not the sole owner (action-policy-table, Q-41).
- Reason code (log only): `no_eligible_approver` (proposed: no producer in the repo yet)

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
- Next step: correct the number or give another detail. Conditional: "I will search" holds only once a chat search path exists; until then the message ends at checking the number.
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
- English: "{person} has opted out of messages on {channel}, so I did not send it. You can contact {person} another way."
- Arabic: "تم إلغاء استلام الرسائل عبر {channel} لدى {person}، لذلك لم أرسل الرسالة. يمكنك التواصل مع {person} بطريقة أخرى."
- Next step: use another channel. The chat never offers to override the opt-out and does not suggest asking the contact to opt in again: whether that is allowed under WhatsApp rules and the markets' data-protection laws is UNVERIFIED, routed to SEC-033 and the LEG-023 counsel pack before any such wording ships.
- Reason code (log only): `consent_opted_out`, `consent_stop` (both proposed: no producer in the repo yet)

### E5b. Channel not ready to send
- Key: `errors.owner.channel_not_ready`
- English: "I cannot send on {channel} yet because it is not connected or the template is not approved. Open Settings, Channels, and finish the setup."
- Arabic: "لا أستطيع الإرسال عبر {channel} حالياً لأن القناة غير موصولة أو لأن القالب غير معتمد. افتح الإعدادات ثم القنوات وأكمل الإعداد."
- Next step: finish channel setup.
- Reason code (log only): `channel_unavailable`, `template_not_approved` (both proposed: no producer in the repo yet)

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
- Key: `errors.owner.limit_reached`, `errors.owner.budget_reached` and `errors.owner.budget_reached_no_date` (tenant-period AI allowance only), `errors.domain.credit_limit_exceeded`, `errors.domain.insufficient_stock`, `errors.domain.negative_valuation_blocked`
- English (plan or usage limit): "Your company has reached its {limit} for this month. Ask {approver_role} to raise it, or wait until it resets on {reset_date}." Credit: "{person} is over the credit limit, so {record} was not posted. Ask {approver_role} to approve it or record a payment first." Stock: "There is not enough {item} in {warehouse}. Short by {shortfall_qty}. Receive more stock or choose another warehouse." Negative value: "This would make the stock value of {item} negative, so it was stopped. Check the quantity and the cost."
- Arabic (plan or usage limit): "وصلت شركتك إلى {limit} لهذا الشهر. اطلب من {approver_role} رفعه، أو انتظر حتى يُعاد ضبطه في {reset_date}." الائتمان: "{person} تجاوز حد الائتمان، لذلك لم يُسجَّل {record}. اطلب من {approver_role} الموافقة أو سجّل دفعة أولاً." المخزون: "الكمية المتوفرة من {item} في {warehouse} غير كافية، والنقص {shortfall_qty}. استلم كمية إضافية أو اختر مستودعاً آخر." القيمة السالبة: "هذا سيجعل قيمة مخزون {item} سالبة، لذلك تم إيقافه. راجع الكمية والتكلفة."
- Tenant-period AI allowance (reason `tenant_budget_exhausted`, emitted by PLT-021, a partner row, todo; confirmed by the partner on 2026-12-07 in PR #552): with a reset date (`errors.owner.budget_reached`), English "Your company has used this period's AI allowance, so I cannot continue. Ask {approver_role} to raise it, or wait until {reset_date}." Arabic "استهلكت شركتك حصة الذكاء الاصطناعي لهذه الفترة، لذلك لا أستطيع المتابعة. اطلب من {approver_role} رفعها، أو انتظر حتى {reset_date}." Without a reset date (`errors.owner.budget_reached_no_date`), English "Your company has used this period's AI allowance, so I cannot continue. Ask {approver_role} to raise it." Arabic "استهلكت شركتك حصة الذكاء الاصطناعي لهذه الفترة، لذلك لا أستطيع المتابعة. اطلب من {approver_role} رفعها." `{reset_date}` comes only from the PLT-021 budget policy; when the policy sets no reset date, the text without the date is used, and a date is never invented or computed. This text is used only for a tenant-period budget. The runtime's `budget_exceeded` is a per-run stop code and maps to E10, never here.
- Next step: raise the limit, free capacity or change the request.
- Reason code (log only): `limit_reached`, `credit_limit_exceeded`, `insufficient_stock`, `negative_valuation_blocked`, `tenant_budget_exhausted` (PLT-021). `limit_reached` is also proposed: no producer in the repo yet

### E8. Fallback: something went wrong on our side
- Key: `errors.owner.something_went_wrong` (retryable faults), `errors.domain.unbalanced_entry`, `errors.domain.metric_bad_event_data`
- Not retryable faults (`identity_missing`, `policy_missing`, `store_error`, and the catalogue entries `unbalanced_entry` and `metric_bad_event_data`) never say "try again": they use the existing `errors.chat_limit_unavailable` shape, contact support with the reference.
- English: "Something went wrong and nothing was changed. Try again. If it happens again, contact support and give them this reference: {reference}."
- Arabic: "حدث خطأ ولم يتم تغيير أي شيء. حاول مرة أخرى. إذا تكرر ذلك، تواصل مع الدعم وزوّدهم بهذا الرقم المرجعي: {reference}."
- Next step: for retryable faults, retry once, then contact support with the reference; for not retryable faults, contact support with the reference.
- Reason code (log only): `internal_error`, `engine_error`, `store_error`, `identity_missing`, `policy_missing`, `unbalanced_entry`, `metric_bad_event_data`, `metric_no_principal`, `metric_tenant_mismatch`
- Note: `{reference}` is a short correlation reference for support, not an internal code; it carries no meaning on its own. Every error that cannot be mapped to a class above lands here. The reason is never guessed in the message.

### E9. Record already final
- Key: `errors.domain.record_already_submitted`, `errors.domain.record_already_cancelled`, `errors.domain.document_not_submittable`, `errors.domain.linked_document_exists`
- English: "{record} is already final and cannot be changed. To correct it, ask me to create a correction." Cancelled: "{record} is already cancelled. Nothing more is needed; open the record to see why." Not ready: "{record} is not ready to approve. Complete the missing details first." Linked: "{record} cannot be removed because other documents depend on it. Cancel those first, or ask {approver_role}."
- Arabic: "{record} نهائي مسبقاً ولا يمكن تعديله. لتصحيحه اطلب مني إنشاء تصحيح." الملغى: "{record} ملغى مسبقاً. لا حاجة لأي إجراء؛ افتح السجل لمعرفة السبب." غير جاهز: "{record} غير جاهز للاعتماد. أكمل البيانات الناقصة أولاً." المرتبط: "لا يمكن حذف {record} لأن مستندات أخرى تعتمد عليه. ألغِ تلك المستندات أولاً أو اسأل {approver_role}."
- Next step: create a correction, finish the details, or clear the links. Conditional: "create a correction" holds only once a correction path exists (no plan row builds it yet). Fallback for a final record while no correction path exists: English "{record} is already final and cannot be changed. If it is wrong, ask {approver_role} or contact support with this reference: {reference}." Arabic "{record} نهائي مسبقاً ولا يمكن تعديله. إذا كان فيه خطأ، اطلب من {approver_role} أو تواصل مع الدعم وزوّدهم بهذا الرقم المرجعي: {reference}."
- Reason code (log only): `record_already_submitted`, `record_already_cancelled`, `document_not_submittable`, `linked_document_exists`

### E10. This request was stopped by a per-run limit
- Key: `errors.owner.run_stopped`
- When: the run hit a per-run limit (steps, tokens, wall clock, cost, repeated refusals, loop guard, tool-call count, rate limiting in the run). Mapped by stop reason, not by the single `budget_exceeded` code; the adapter must send the reason class (target, delivered by OPR-005, see section 7).
- English: "I stopped this request because it needed too much work in one go. Some steps may already have been done. Check what was completed before you send it again, then try a smaller request or split it into steps."
- Arabic: "أوقفت هذا الطلب لأنه يحتاج إلى عمل كثير دفعة واحدة. ربما تم تنفيذ بعض الخطوات بالفعل. راجع ما اكتمل قبل أن ترسل الطلب مرة أخرى، ثم جرّب طلباً أصغر أو قسّمه إلى خطوات."
- Next step: check what completed, then send a smaller request. The loop can finish one write and stop on a later call (`services/operate/runtime/loop.py`), and a fresh run gets a new call key, so a repeat could duplicate a write. "Nothing was changed" is used only when the confirmed effect status says no write happened; until that status reaches the chat, the text above is the only one used.
- Reason code (log only): `budget_exceeded` with its stop reason (`steps`, `tokens`, `wall_clock`, `cost`, and the others in `services/operate/runtime/loop.py`)

### E11. Prepared, but I cannot post or approve it myself
- Key: `errors.owner.prepared_not_posted` (for `errors.needs_approval` and the ADR-0043 refusal), `errors.owner.prepare_unavailable` (for `errors.propose_unavailable`)
- When: `needs_approval` is what the owner sees when the model kept trying ledger, signing or tax-code writes and nothing was queued (`services/operate/runtime/loop.py`). The ADR-0043 refusal ("I can prepare this, but I cannot post or approve it") has the same class. Per-call refusals inside a run are worded by the model, not by this catalogue.
- English: "I can prepare this, but I cannot post or approve it myself. Nothing was posted by me, and no approval request was created. Ask the person who is allowed to do this to review it." Unavailable: "I cannot prepare this right now. Nothing was changed. Try again in a few minutes, or create it yourself."
- Arabic: "أستطيع تجهيز هذا، لكن لا أستطيع ترحيله أو اعتماده بنفسي. لم أرحّل أي شيء ولم يتم إنشاء طلب موافقة. اطلب من الشخص المخوّل بذلك أن يراجعه." غير متاح: "لا أستطيع تجهيز هذا الآن. لم يتم تغيير أي شيء. حاول مرة أخرى بعد دقائق أو أنشئه بنفسك."
- Next step: human review by the person or role the policy names for that action (for example cancelling a posted invoice needs a different approver, AP-FIN-02), chosen from the policy result; the message never implies a draft exists, because this stop creates no request for that call (`services/operate/runtime/allowlist.py`, `loop.py`). For the unavailable case, retry later.
- Reason code (log only): `needs_approval`, `propose_unavailable`

### E12. The cost of an AI request is still being checked
- Key: `errors.ai_charge_unconfirmed` (existing; OPR-045). OPR-005 decides whether it moves to `errors.owner.*` with the others.
- When: the gateway refuses a model call with `budget_refused`, `meter_unavailable` (contracts/model-call.md section 5): the cost store cannot be reached, or a cost of this or an earlier call is not confirmed as written. No limit is used up, so it is never E7 or E10.
- English: "The assistant is paused while we check the cost of an AI request. This does not mean that your AI budget is used up. The check usually finishes by itself: try again in a few minutes. If the assistant had already started on your request, look first at what is already done. If it stays paused, contact support."
- Arabic: "توقف المساعد مؤقتاً لأننا نتحقق من تكلفة أحد طلبات الذكاء الاصطناعي. هذا لا يعني أن ميزانية الذكاء الاصطناعي لديك قد نفدت. ينتهي التحقق عادةً من تلقاء نفسه: حاول مرة أخرى بعد دقائق. إذا كان المساعد قد بدأ العمل على طلبك، فراجع أولاً ما تم إنجازه. إذا استمر التوقف، فتواصل مع الدعم."
- Next step: try again in a few minutes; the next request makes the gateway settle the open cost. In rare cases one of our people has to close it, so the last step is support.
- Reason code (log only): `meter_unavailable`

## 4. Mapping to existing catalogue entries

Existing ADR-0036 entries are reused by id, not duplicated. Wording above is a proposal; where it differs from the current catalogue text, the change goes through a catalogue version bump (minor, backward compatible) in its own plan row, not here. New entries needed, if the chat adopts this spec, go to the chat error table, not the Tool API catalogue (`errors.owner.*` are chat-level classes, not ADR-0036 domain errors): `role_not_allowed`, `review_needed`, `second_approver_needed`, `no_second_approver`, `run_stopped`, `budget_reached`, `budget_reached_no_date`, `prepared_not_posted`, `prepare_unavailable`, `record_not_found`, `contact_opted_out`, `channel_not_ready`, `service_busy`, `limit_reached`, `something_went_wrong`.

Not covered (no tool or chat path produces them yet): bank-detail and role-change refusals specific to a single step-up failure, and messages for the owner during the Blueprint review gate. Both need their own rows.

## 5. Where the internal reason goes

The reason code, the full refusal class, the tenant, the user, the correlation reference and any engine detail go to the log and the audit trail (chat-rate-limits.md rule 6; the audit port). The reason code is never sent to the client in a message string. Target: the client receives only the key, the validated parameters and the correlation reference. Today `RUN_ERROR` also carries `code` (`services/operate/agui/events.py`, `run_error`); removing it is delivered by OPR-005 (section 7), not made here. A mapping gap fails closed to E8, never to engine text (ADR-0036).

## 6. Acceptance check (to run when the strings are loaded into i18n)

1. Every class E1 to E11 has an English string and an Arabic string under its key.
2. Every message has a next step: it contains an action the owner can take (verified by the reviewer against section 3, and by a test that the string is not only a statement).
3. No message, in either language, contains: any engine name (`Frappe`, `ERPNext`, `frappe`, `erpnext`, `engine`, `محرك`), an internal reason code from section 3 (any code listed under "Reason code"), a snake_case identifier, a status number (three digits), a file path or a stack text. A test scans the template text after stripping `{placeholder}` tokens such as `{approver_role}` (not filled parameter values, which may legitimately contain digits or customer words) and fails on any match; a second test fills sample parameters and checks only for engine names and reason codes.
4. Parameters render only validated values; a parameter value containing bidi controls or markup comes out stripped (ADR-0036 rule).
5. Seshna appears in Latin letters only, wrapped for left-to-right isolation in Arabic.
6. Arabic strings are marked `unreviewed` until an Arabic speaker signs off; the sign-off is recorded in the catalogue `review` field, not in this file.
7. A class with no mapped message falls back to E8 and writes the reason to the log.
8. E2 with no verified route renders the no-route copy, and that copy contains no instruction to open or confirm anything (no "open", "confirm", "افتح", "أكّد") and no record name.

## 7. Open points

- Adoption is owned by OPR-005 (Operate, eldon, todo; the former OPR-043 deliverables are folded into that row in docs/PLAN.md). Its deliverables from this spec:
  1. Remove the reason `code` from `RUN_ERROR` (`services/operate/agui/events.py`, `run_error`); the client receives only the key, the validated parameters and the correlation reference (section 5).
  2. Make the adapter send the E10 stop-reason class (section 3, E10).
  3. Swap the existing chat keys in `services/operate/chat/errors.py` (for example `chat_run_in_progress`, `chat_rate_limited`) and the chat message files for the `errors.owner.*` keys and strings in section 3, both languages through i18n.
  4. Tests for section 6, including the fallback to E8 that writes the reason to the log, the identical message for a missing and an out-of-scope record, and the E2 no-route check.
  5. The RULES 32 Arabic review of every string before it ships.
- Who reviews the Arabic copy, and the dialect target (Modern Standard with Gulf and Egyptian checks), needs a named reviewer (RULES 32).
- The `{reset_date}` for plan limits depends on the pricing and entitlement rows; until they exist E7's first message cannot name a date and the "wait until it resets" half is dropped.
- Whether the chat may show the name of the second approver, not only the role, needs a privacy decision (small tenants).
