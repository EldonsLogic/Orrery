# 13 Arabic style: clear neutral Arabic ("white Arabic")

Status: draft
Owner: eldon
Date: 2026-11-29

All Seshna Arabic (website, product, emails, documents) is written in **clear, simple Modern Standard Arabic**, readable in the same way by owners in Saudi Arabia, the UAE, Egypt and Qatar. It is neither Gulf nor Egyptian dialect, and it isn't stiff, classical or legal Arabic. This refines the Arabic line in [06-voice-tone.md](06-voice-tone.md): "Gulf-friendly" now means neutral, never dialect. A native speaker reviews all Arabic before launch.

## Rules
1. **No dialect words.** Use the MSA word instead:

   | Don't (dialect) | Use (neutral) |
   |---|---|
   | شوف، تشوف | انظر، اطّلع على، تعرّف على |
   | يورّيك، يوريك | يعرض لك، يُظهر لك |
   | بيمشي، يمشي (for work) | يسير، تسير، يتم |
   | هذي، هاذي | هذه |
   | وش، إيش، ايه | ماذا، ما |
   | كذا، كده | هكذا، بهذه الطريقة |
   | الحين، دلوقتي | الآن |
   | زي | مثل |
   | عشان، علشان | لكي، حتى، من أجل |
   | فيه (there is) | يوجد، هناك |
   | تقدر | يمكنك، تستطيع |
   | الشغل | العمل |
   | حق (belonging to) | الخاص بـ، لـ |
   | خلّي | اجعل، دع |
   | ابغى، عايز | أريد |

2. **Address the reader directly as أنت,** in short active sentences. Prefer the verb form: "يجهّز Seshna المسودة، وتعتمدها أنت". Avoid long passive chains and noun piles ("تمّت عملية إجراء المراجعة").
3. **Simple, modern vocabulary.** Prefer common business words over rare classical ones. One idea per sentence.
4. **Name and brand.** Seshna and Sesh stay in Latin letters, isolated as `<bdi>Seshna</bdi>` and `<bdi>Sesh</bdi>` in body text, never written in Arabic script (ADR-0066).
5. **Numbers and dates.** Western digits (0–9), as in the rest of the product. Write currency codes in Latin letters (SAR, AED, EGP, QAR), or the Arabic name in running text.
6. **Punctuation.** Arabic comma (،) and question mark (؟). Keep tashkeel only where a word would otherwise be misread (for example المُعتمَد where needed). Don't add decorative diacritics.
7. **English terms.** Keep a widely used English term in Latin letters only when owners actually say it that way (ERP، CRM، POS). Write WhatsApp as واتساب, and VAT as ضريبة القيمة المضافة. Explain an English term once in Arabic where helpful.
8. **Spelling.** Write tanween fath without the mark (أبدا، دائما), and supplier as مورد. Official platform names keep their own Arabic names (مدد for Mudad).

## Glossary (use these terms consistently)
| English | Arabic |
|---|---|
| Blueprint | المخطط |
| module | وحدة (pl. وحدات) |
| code (as in "code computes the numbers") | الكود (masculine: يحسب الكود، الكود يحسب) |
| set up | يُجهّز / إعداد |
| draft (noun / verb) | مسودة / يُعدّ مسودة |
| approve, approval | يعتمد، اعتماد |
| approved by a person | اعتمده شخص |
| review | مراجعة |
| run (the business) | تشغيل / إدارة |
| simulate a month | محاكاة شهر |
| go live | التشغيل الفعلي |
| e-invoice, e-invoicing | فاتورة إلكترونية، الفوترة الإلكترونية |
| e-receipt | إيصال إلكتروني |
| VAT | ضريبة القيمة المضافة |
| corporate tax | ضريبة الشركات |
| zakat | الزكاة |
| payroll | الرواتب، مسير الرواتب |
| end of service | مكافأة نهاية الخدمة |
| stock, inventory | المخزون |
| warehouse | المستودع |
| purchase order | أمر شراء |
| quotation | عرض سعر |
| sales order | أمر بيع |
| customer, supplier | عميل، مورد |
| CRM | إدارة علاقات العملاء (CRM) |
| inbox | صندوق الوارد |
| campaign | حملة |
| storefront, online store | المتجر الإلكتروني |
| point of sale | نقاط البيع |
| bank reconciliation | التسوية البنكية |
| payment link | رابط دفع |
| dashboard | لوحة المتابعة |
| audit trail | سجل التدقيق |
| permissions, role | الصلاحيات، الدور |
| sample data | بيانات توضيحية |
| book a demo | احجز عرضاً توضيحياً |
| sign in | تسجيل الدخول |
| country pack | حزمة الدولة |
