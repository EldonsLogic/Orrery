/** Languages supported by the local Seshna marketing experience. */
export type Locale = 'en' | 'ar';

/** Localized title and explanation for a marketing content item. */
export interface ContentItem {
  id: string;
  titleKey: string;
  descriptionKey: string;
}

/** A bounded, pre-authored request that selects a distinct product surface. */
/** A module's content metadata. `roadmap` records internal status only; the site does not label it (founder decision). */
export interface ModuleItem extends ContentItem { roadmap: boolean }
export interface ModuleGroup extends ContentItem {
  id: 'core' | 'ai' | 'region';
  items: ModuleItem[];
}

/**
 * Founder-supplied draft copy adapted to avoid unsupported launch, timing,
 * certification, and provider-contract claims. Arabic uses a simple regional
 * register and needs native review before publication. Seshna stays Latin.
 */
const copy: Array<[string, string, string]> = [
  ['ui.pauseMotion', 'Pause motion', 'أوقف الحركة'],
  ['ui.resumeMotion', 'Resume motion', 'شغّل الحركة'],
  ['ui.carousel', 'carousel', 'عرض متتابع'],
  ['ui.slide', 'slide', 'شريحة'],
  ['ui.highlights', 'Seshna highlights', 'لمحة عن Seshna'],
  ['ui.prevSlide', 'Previous slide', 'الشريحة السابقة'],
  ['ui.nextSlide', 'Next slide', 'الشريحة التالية'],
  ['nav.setup', 'How it works', 'كيف يشتغل'],
  ['nav.daily', 'In your day', 'في يومك'],
  ['nav.platform', 'The platform', 'المنصة'],
  ['nav.trust', 'Why Seshna', 'لماذا Seshna'],
  ['hero.eyebrow', 'The AI transformation platform for the Middle East', 'منصة التحول بالذكاء الاصطناعي في الشرق الأوسط'],
  ['hero.line1', 'Your whole business.', 'شركتك كلها.'],
  ['hero.line2', 'One intelligent system.', 'نظام واحد ذكي.'],
  ['hero.description', 'Tell Seshna how your company works, in Arabic or English. Explore how it plans your ERP, tests the setup, and brings your business together.', 'احكِ لـ Seshna كيف تشتغل شركتك، بالعربي أو بالإنجليزي. شوف كيف يخطّط لنظامك، ويختبر الإعداد، ويجمع شغل الشركة في مكان واحد.'],
  ['hero.note', 'An interactive look at the product. Sample data, real possibilities.', 'نظرة تفاعلية على المنتج. بيانات توضيحية، وإمكانيات تستكشفها بنفسك.'],
  ['hero.benefit1', 'Arabic & English', 'بالعربي والإنجليزي'],
  ['hero.benefit2', 'People stay in control', 'القرار يبقى لكم'],
  ['hero.benefit3', 'One connected business', 'شغل الشركة مترابط'],
  ['problem.title', 'Business software should make the work easier.', 'المفروض إن برامج الأعمال تسهّل الشغل.'],
  ['problem.description', 'When your tools do not fit the way you work, the gaps end up in spreadsheets, messages, and extra work for your team.', 'لما البرامج ما تناسب طريقة شغلك، ترجع التفاصيل لملفات الإكسل والرسائل، ويصير على فريقك شغل إضافي عشان يربطها.'],
  ['problem.pain1.title', 'Setup becomes a project', 'الإعداد يصير مشروعًا بحد ذاته'],
  ['problem.pain1.description', 'Workshops, changes, and disconnected decisions can get between your team and the system they need.', 'ورش عمل وتعديلات وقرارات متفرقة تفصل فريقك عن النظام اللي يحتاجه.'],
  ['problem.pain2.title', 'The business adapts to the software', 'الشركة تتكيّف مع البرنامج'],
  ['problem.pain2.description', 'Complicated screens and unfamiliar workflows can pull people away from the way the business actually runs.', 'الشاشات المعقدة والخطوات غير المألوفة تبعد الناس عن طريقة الشغل الفعلية.'],
  ['problem.pain3.title', 'Local needs arrive late', 'احتياجات المنطقة تجي متأخرة'],
  ['problem.pain3.description', 'Language, documents, and country requirements should be part of the setup conversation from the start.', 'اللغة والمستندات ومتطلبات كل دولة لازم تكون جزءًا من نقاش الإعداد من البداية.'],
  ['shift.title', 'AI belongs in the way your business runs.', 'الذكاء الاصطناعي يكون في قلب الشغل.'],
  ['shift.description', 'Seshna brings the conversation, the business plan, and the connected workspace into one product. Sales, purchasing, stock, and accounts share the same picture.', 'Seshna يجمع المحادثة ومخطط الأعمال ومساحة العمل المترابطة في منتج واحد. المبيعات والمشتريات والمخزون والحسابات، كلها تشوف الصورة نفسها.'],
  ['setup.title', 'Tell it how you work.\nSee your system take shape.', 'احكِ كيف تشتغل.\nوشوف نظامك يتكوّن.'],
  ['setup.description', 'Start with a short conversation. Seshna drafts your Blueprint, shows how work will flow, and names what is still missing. Choose a request to watch the real screens build.', 'ابدأ بمحادثة قصيرة. Seshna يكتب مخطط شركتك، ويورّيك كيف بيمشي الشغل، ويسمّي الناقص. اختر طلبًا وشوف الشاشات الحقيقية تتكوّن.'],
  ['daily.title', 'A clearer view.\nA better way through the day.', 'صورة أوضح.\nوطريقة أسهل لإدارة اليوم.'],
  ['daily.description', 'Ask, review and approve from one place. These are real Seshna screens with sample data.', 'اسأل وراجع واعتمد من مكان واحد. هذي شاشات حقيقية من Seshna ببيانات توضيحية.'],
  ['platform.title', 'One platform for\nthe whole company.', 'منصة واحدة\nلكل الشركة.'],
  ['platform.description', 'A vetted library of business modules, assembled around your needs. Explore the core, the AI experience, and regional capabilities.', 'مكتبة من وحدات الأعمال المختارة، تتجمع حسب احتياج شركتك. استكشف الأساس وتجربة الذكاء الاصطناعي واحتياجات المنطقة.'],
  ['group.core.title', 'Run the business', 'شغّل الشركة'],
  ['group.core.description', 'The connected ERP foundation.', 'أساس مترابط لنظام إدارة الشركة.'],
  ['group.ai.title', 'Build and work with AI', 'ابنِ واشتغل بالذكاء الاصطناعي'],
  ['group.ai.description', 'From understanding the business to preparing the next action.', 'من فهم الشركة إلى تجهيز الخطوة القادمة.'],
  ['group.region.title', 'Fit the way you work', 'يناسب طريقة شغلك'],
  ['group.region.description', 'Regional needs, your data, your identity, and the right access.', 'احتياجات المنطقة، وبياناتك، وهويتك، والصلاحيات المناسبة.'],
  ['trust.title', 'AI prepares the work.\nPeople make the decisions.', 'الذكاء الاصطناعي يجهّز.\nوأنتم تقرّرون.'],
  ['trust.description', 'Clear review points, defined permissions, and bilingual working belong in the product from the start.', 'المراجعة الواضحة والصلاحيات المحددة والعمل باللغتين، جزء من تصميم المنتج من البداية.'],
  ['trust.review.title', 'Review before it changes', 'راجع قبل ما يتغيّر شيء'],
  ['trust.review.description', 'Important proposed changes stay subject to human review. Accounting, tax, and payroll calculations belong to deterministic systems, not model-written logic.', 'التغييرات المهمة تبقى خاضعة لمراجعة شخص مسؤول. وحسابات المحاسبة والضريبة والرواتب تعتمد على أنظمة حتمية، مو منطق يكتبه النموذج.'],
  ['trust.permissions.title', 'Access follows your role', 'الوصول حسب دورك'],
  ['trust.permissions.description', 'People and automated actions work within the permissions assigned to them. The right work reaches the right person.', 'الأشخاص والإجراءات الآلية يشتغلون ضمن الصلاحيات المحددة لهم، والشغل المناسب يوصل للشخص المناسب.'],
  ['trust.language.title', 'Arabic and English, from the start', 'بالعربي والإنجليزي من البداية'],
  ['trust.language.description', 'A bilingual product with right-to-left Arabic layouts and familiar business screens for the team.', 'منتج باللغتين، بواجهات عربية من اليمين لليسار وشاشات أعمال مألوفة للفريق.'],
  ['faq.title', 'A few things you might be wondering.', 'أسئلة يمكن تدور في بالك.'],
  ['faq.setup.title', 'How does Seshna set up my business?', 'كيف Seshna يجهّز نظام شركتي؟'],
  ['faq.setup.description', 'The journey starts with a conversation about how you work. You review a Blueprint, prepare the system from vetted components, and test simulated activity before go-live. The build is reviewed by people before it proceeds.', 'تبدأ الرحلة بمحادثة عن طريقة شغلك. تراجع المخطط، ويتجهّز النظام من مكوّنات مختارة، وتجربون نشاطًا محاكى قبل التشغيل. ويراجع الأشخاص المسؤولون البناء قبل ما يكمل.'],
  ['faq.team.title', 'Does my team have to work only through chat?', 'هل لازم فريقي يشتغل بالمحادثة فقط؟'],
  ['faq.team.description', 'The product includes familiar business screens, such as lists, forms, dashboards, and reports. The conversational experience sits alongside the work rather than replacing every screen.', 'المنتج فيه شاشات أعمال مألوفة، مثل القوائم والنماذج ولوحات المتابعة والتقارير. وتجربة المحادثة تكون بجانب الشغل، بدل ما تستبدل كل الشاشات.'],
  ['faq.language.title', 'Can we work in Arabic and English?', 'نقدر نشتغل بالعربي والإنجليزي؟'],
  ['faq.language.description', 'Yes. Both languages are part of the product design, including right-to-left Arabic layouts. You can try either language on this website.', 'نعم. اللغتان جزء من تصميم المنتج، مع واجهات عربية من اليمين لليسار. وتقدر تجرّب اللغتين في هذا الموقع.'],
  ['faq.control.title', 'Who decides what gets done?', 'مين يقرر وش يتنفّذ؟'],
  ['faq.control.description', 'Your roles and permissions define access. Human review points keep important decisions with people, while calculations stay in deterministic systems. This website uses sample data and makes no changes to a business system.', 'الأدوار والصلاحيات تحدد الوصول، ونقاط المراجعة تخلي القرارات المهمة بيد الناس، والحسابات تبقى في أنظمة حتمية. هذا الموقع يستخدم بيانات توضيحية وما يغيّر أي نظام أعمال.'],
  ['cta.title', 'See your company\ncome together on Seshna.', 'شوف شركتك\nتجتمع على Seshna.'],
  ['cta.description', 'Explore the setup, the daily work, and the modules behind it. Choose the part that matters to you.', 'استكشف الإعداد والشغل اليومي والوحدات اللي تربطها. اختر الجزء اللي يهمك.'],
  ['ui.explore', 'Explore Seshna', 'استكشف Seshna'],
  ['ui.language', 'Change language', 'غيّر اللغة'],
  ['ui.light', 'Use light theme', 'استخدم المظهر الفاتح'],
  ['ui.dark', 'Use dark theme', 'استخدم المظهر الداكن'],
  ['ui.skip', 'Skip to content', 'انتقل للمحتوى'],
  ['ui.replay', 'Replay this experience', 'أعد التجربة'],
  ['ui.local', 'Local product preview', 'معاينة محلية للمنتج'],
  ['ui.footer', 'A business platform built around the way you work.', 'منصة أعمال مبنية حول طريقة شغلك.'],
  ['ui.navigation', 'Main navigation', 'التنقل الرئيسي'],
  ['ui.chooseIntent', 'Explore', 'استكشف'],
  ['ui.askPlaceholder', 'Ask about sales, cash or stock', 'اسأل عن المبيعات أو النقد أو المخزون'],
  ['ui.building', 'Seshna is building the screen', 'Seshna يبني الشاشة'],
  ['ui.screenReady', 'Real Seshna screen', 'شاشة حقيقية من Seshna'],
  ['ui.realScreen', 'Real product screen · sample data', 'شاشة حقيقية من المنتج · بيانات توضيحية'],
  ['ui.generating', 'composing', 'يكتب الآن'],
  ['ui.generated', 'ready', 'جاهز'],
  ['hero.ask.label', 'Ask Seshna', 'اسأل Seshna'],
  ['hero.ask.p1', 'Set up a system for my trading company.', 'جهّز نظامًا لشركتي التجارية.'],
  ['hero.ask.r1', 'Blueprint drafted · ready for your review', 'المخطط جاهز · ينتظر مراجعتك'],
  ['hero.ask.p2', 'What is waiting for my approval?', 'وش اللي ينتظر اعتمادي؟'],
  ['hero.ask.r2', 'Approvals gathered · nothing posts until you approve', 'الاعتمادات جاهزة · ما يترحّل شي قبل موافقتك'],
  ['hero.ask.p3', 'Add a second branch in Jeddah.', 'أضف فرعًا ثانيًا في جدة.'],
  ['hero.ask.r3', 'Change drafted · you confirm before it goes live', 'التعديل جاهز · تأكّده قبل التشغيل'],
  ['hero.ask.p4', 'كيف حال المبيعات هذا الشهر؟', 'How are sales this month?'],
  ['hero.ask.r4', 'Answered in Arabic · from your own records', 'الإجابة بالإنجليزي · من سجلاتك'],
  ['visual.before', 'Today', 'اليوم'],
  ['visual.after', 'With Seshna', 'مع Seshna'],
  ['visual.tool1', 'Spreadsheets', 'ملفات إكسل'],
  ['visual.cost1', 'Stock retyped by hand every week', 'المخزون يندخل يدويًا كل أسبوع'],
  ['visual.fix1', 'Stock updates with every sale and receipt', 'المخزون يتحدّث مع كل بيع واستلام'],
  ['visual.tool2', 'Paper invoices', 'فواتير ورقية'],
  ['visual.cost2', 'The same invoice typed twice', 'نفس الفاتورة تنكتب مرتين'],
  ['visual.fix2', 'Invoices made from the order, recorded once', 'الفاتورة تطلع من أمر البيع وتنسجل مرة وحدة'],
  ['visual.tool3', 'Email approvals', 'اعتمادات بالإيميل'],
  ['visual.cost3', 'Decisions lost in long threads', 'قرارات تضيع في سلاسل رسائل طويلة'],
  ['visual.fix3', 'Approvals in one inbox, with the full record', 'الاعتمادات في صندوق واحد مع السجل كامل'],
  ['visual.tool4', 'Separate apps', 'تطبيقات منفصلة'],
  ['visual.cost4', 'Numbers that never match', 'أرقام ما تتطابق أبدًا'],
  ['visual.fix4', 'One set of numbers for sales, stock and cash', 'أرقام وحدة للمبيعات والمخزون والنقد'],
  ['visual.one', 'One connected workspace', 'مساحة عمل وحدة مترابطة'],
  ['visual.sample', 'Illustrative · sample data', 'توضيحي · بيانات تجريبية'],
  ['pipe.title', 'How a change reaches your books', 'كيف يوصل أي تعديل لدفاترك'],
  ['pipe.s1', 'AI drafts', 'الذكاء الاصطناعي يكتب المسودة'],
  ['pipe.s1d', 'Purchase order for low stock', 'أمر شراء لمخزون ناقص'],
  ['pipe.s2', 'Code calculates', 'الكود يحسب'],
  ['pipe.s2d', 'Fixed rules, never the model', 'قواعد ثابتة، مو النموذج'],
  ['pipe.s3', 'A person approves', 'شخص يعتمد'],
  ['pipe.s3d', 'The right role, one tap', 'الدور المناسب، بضغطة'],
  ['pipe.s4', 'Recorded', 'يُسجَّل'],
  ['pipe.s4d', 'Every step in the audit trail', 'كل خطوة في سجل التدقيق'],
  ['pipe.subtotal', 'Subtotal', 'المجموع'],
  ['pipe.vat', 'VAT 15%', 'ضريبة 15%'],
  ['pipe.total', 'Total', 'الإجمالي'],
  ['pipe.approve', 'Approve', 'اعتماد'],
  ['pipe.approved', 'Approved', 'تم الاعتماد'],
  ['pipe.log', 'Approved by the owner · logged', 'اعتمده المالك · مسجّل'],
  ['closing.l1', 'Understand it.', 'افهمها.'],
  ['closing.l2', 'Build it.', 'ابنِها.'],
  ['closing.l3', 'Run it.', 'شغّلها.'],
];

/**
 * Module facts are catalogue scope from the supplied draft, not a claim that
 * launch readiness or regulatory certification has been independently verified.
 * Roadmap status is kept as data but not shown on the site (founder decision); descriptions stay hedged.
 */
const modules: Array<[ModuleGroup['id'], string, string, string, string, string, boolean]> = [
  ['core', 'accounting', 'Accounting & finance', 'Connected accounts, receivables, payables, and financial statements.', 'المحاسبة والمالية', 'حسابات مترابطة، وذمم مدينة ودائنة، وقوائم مالية.', false],
  ['core', 'sales', 'Sales & CRM', 'Leads, quotations, orders, customer accounts, and follow-ups.', 'المبيعات وإدارة العملاء', 'عملاء محتملون، وعروض أسعار، وأوامر بيع، وحسابات عملاء، ومتابعات.', false],
  ['core', 'purchasing', 'Purchasing', 'Suppliers, purchase requests, orders, receipts, and invoices.', 'المشتريات', 'موردون، وطلبات وأوامر شراء، واستلام، وفواتير.', false],
  ['core', 'inventory', 'Inventory & warehouses', 'Items, stock movements, warehouses, batches, and reorder levels.', 'المخزون والمستودعات', 'أصناف، وحركات مخزون، ومستودعات، ودفعات، وحدود إعادة الطلب.', false],
  ['core', 'pos', 'Point of sale', 'In-store selling connected to stock and accounts.', 'نقاط البيع', 'بيع داخل المحل مرتبط بالمخزون والحسابات.', true],
  ['core', 'manufacturing', 'Manufacturing', 'Materials, work orders, production planning, and costing.', 'التصنيع', 'مواد، وأوامر عمل، وتخطيط إنتاج، وتكاليف.', true],
  ['core', 'projects', 'Projects & services', 'Projects, tasks, time, billing, and profitability.', 'المشاريع والخدمات', 'مشاريع، ومهام، ووقت، وفوترة، وربحية.', true],
  ['core', 'hr', 'HR & payroll', 'Employees, leave, attendance, and payroll workflows.', 'الموارد البشرية والرواتب', 'موظفون، وإجازات، وحضور، ومسارات عمل للرواتب.', true],
  ['core', 'assets', 'Assets', 'Fixed assets, depreciation schedules, and maintenance.', 'الأصول', 'أصول ثابتة، وجداول إهلاك، وصيانة.', true],
  ['core', 'quality', 'Quality', 'Inspections, quality procedures, and non-conformance.', 'الجودة', 'فحوصات، وإجراءات جودة، وحالات عدم المطابقة.', true],
  ['core', 'support', 'Support desk', 'Customer tickets, service levels, and warranty requests.', 'الدعم الفني', 'تذاكر عملاء، ومستويات خدمة، وطلبات ضمان.', true],
  ['ai', 'discovery', 'Discovery interview', 'Understand the business through a conversation and shared files.', 'مقابلة الاكتشاف', 'فهم الشركة من خلال محادثة وملفات تشاركها.', false],
  ['ai', 'blueprint', 'Blueprint & pricing', 'A clear system plan and proposed price, reviewed by you.', 'المخطط والتسعير', 'مخطط واضح للنظام وسعر مقترح تراجعه أنت.', false],
  ['ai', 'test-month', 'Test month', 'Simulated business activity to review before go-live.', 'الشهر التجريبي', 'نشاط أعمال محاكى تراجعه قبل التشغيل.', false],
  ['ai', 'assistant', 'Business questions', 'Explore answers from your data within your permissions.', 'أسئلة عن الشركة', 'إجابات من بياناتك وضمن صلاحياتك.', true],
  ['ai', 'approvals', 'Approvals inbox', 'Bring proposed work together for the right person to review.', 'صندوق الموافقات', 'جمع العمل المقترح ليراجعه الشخص المسؤول.', true],
  ['ai', 'agents', 'Scheduled AI agents', 'Prepare reminders, reorders, and follow-ups for human review.', 'وكلاء أذكياء بجدول محدد', 'تجهيز تذكيرات وإعادة طلب ومتابعات لمراجعتها بشريًا.', true],
  ['ai', 'reports', 'Reports & dashboards', 'Connected business views for owners and managers.', 'التقارير ولوحات المتابعة', 'عروض مترابطة لأصحاب الشركات والمديرين.', true],
  ['ai', 'changes', 'Reviewed system changes', 'Preview, approve, and review proposed changes to the workspace.', 'تعديلات النظام بعد المراجعة', 'معاينة التغييرات المقترحة لمساحة العمل ومراجعتها واعتمادها.', true],
  ['region', 'saudi-einvoice', 'Saudi e-invoicing', 'Country-specific invoicing; integration status awaits confirmation.', 'الفوترة الإلكترونية السعودية', 'فوترة حسب متطلبات الدولة؛ حالة التكامل تحتاج تأكيدًا.', true],
  ['region', 'uae-einvoice', 'UAE e-invoicing', 'Country-specific electronic invoicing workflows.', 'الفوترة الإلكترونية في الإمارات', 'مسارات للفوترة الإلكترونية حسب متطلبات الدولة.', true],
  ['region', 'vat', 'VAT records', 'Tax configuration and records within financial workflows.', 'سجلات ضريبة القيمة المضافة', 'إعدادات وسجلات ضريبية ضمن مسارات العمل المالية.', false],
  ['region', 'vat-return', 'VAT return worksheet', 'A proposed return worksheet for your accountant to review.', 'مسودة إقرار ضريبي', 'ورقة عمل مقترحة للإقرار يراجعها محاسبك.', true],
  ['region', 'calendars', 'Local calendars', 'Company calendars, weekends, working hours, and Hijri dates.', 'التقويم المحلي', 'تقويم الشركة، والعطلات الأسبوعية، وساعات العمل، والتاريخ الهجري.', false],
  ['region', 'residency', 'Regional data hosting', 'Hosting location is subject to deployment confirmation.', 'استضافة البيانات في المنطقة', 'مكان الاستضافة يحتاج تأكيدًا حسب بيئة التشغيل.', true],
  ['region', 'migration', 'Spreadsheet migration', 'Bring business data from spreadsheets into the setup.', 'نقل بيانات الجداول', 'نقل بيانات الشركة من الجداول إلى إعداد النظام.', false],
  ['region', 'migration-systems', 'Migration from other systems', 'Import paths from existing business software.', 'النقل من أنظمة أخرى', 'مسارات لنقل البيانات من برامج الأعمال الحالية.', true],
  ['region', 'branding', 'Your brand', 'Your logo, colours, and branded documents.', 'هويتك', 'شعارك وألوانك ومستنداتك بهويتك.', false],
  ['region', 'roles', 'Roles & permissions', 'Defined access for each person and role.', 'الأدوار والصلاحيات', 'وصول محدد لكل شخص ودور.', false],
  ['region', 'integrations', 'Integrations', 'Connections to banks, payments, and messaging.', 'التكاملات', 'ربط مع البنوك والمدفوعات والرسائل.', true],
];

for (const [, id, enTitle, enDescription, arTitle, arDescription] of modules) {
  copy.push([`module.${id}.title`, enTitle, arTitle], [`module.${id}.description`, enDescription, arDescription]);
}

/** All text shown in the interface is resolved from this paired dictionary. */
export const messages: Record<Locale, Record<string, string>> = {
  en: Object.fromEntries(copy.map(([key, en]) => [key, en])),
  ar: Object.fromEntries(copy.map(([key, , ar]) => [key, ar])),
};

/** Resolve localized text, falling back to English and then a diagnostic key. */
export function t(locale: Locale, key: string): string {
  return messages[locale][key] ?? messages.en[key] ?? key;
}


/** Map simple content item IDs to the paired translation dictionary. */
function items(kind: string, ids: string[]): ContentItem[] {
  return ids.map((id) => ({ id, titleKey: `${kind}.${id}.title`, descriptionKey: `${kind}.${id}.description` }));
}

export const faqs = items('faq', ['setup', 'team', 'language', 'control']);
export const trustItems = items('trust', ['review', 'permissions', 'language']);
export const moduleGroups: ModuleGroup[] = (['core', 'ai', 'region'] as const).map((id) => ({
  id,
  titleKey: `group.${id}.title`,
  descriptionKey: `group.${id}.description`,
  items: modules.filter(([group]) => group === id).map(([, moduleId, , , , , roadmap]) => ({
    id: moduleId, titleKey: `module.${moduleId}.title`, descriptionKey: `module.${moduleId}.description`, roadmap,
  })),
}));
