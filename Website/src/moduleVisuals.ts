/**
 * Illustrative, generated-looking views for each platform module. Sample data only: names are
 * fictional, totals add up, VAT rates match the country shown, and no certification is implied.
 * Text is [English, Arabic]; a plain string is the same in both (codes, numbers).
 */
export type L = string | [string, string];
export type Block =
  | { k: 'kpis'; items: { label: L; value: string; unit?: L }[] }
  | { k: 'table'; cols: L[]; rows: L[][] }
  | { k: 'flow'; steps: L[]; active: number }
  | { k: 'levels'; items: { label: L; value: number; max: number; note?: L; low?: boolean }[] }
  | { k: 'bars'; caption: L; labels: L[]; values: number[] }
  | { k: 'chat'; turns: { ai?: boolean; text: L }[] }
  | { k: 'checks'; items: { text: L; state: 'done' | 'review' | 'todo' }[] }
  | { k: 'fields'; items: { label: L; value: L | { date: 'gregory' | 'islamic-umalqura' } }[] }
  | { k: 'diff'; label: L; before: L; after: L }
  | { k: 'doc' };
export type ModuleVisualSpec = { prompt: [string, string]; blocks: Block[] };

const SAR: L = ['SAR', 'ر.س'];

export const moduleVisuals: Record<string, ModuleVisualSpec> = {
  accounting: { prompt: ['How do our books look this month?', 'كيف وضع الحسابات هذا الشهر؟'], blocks: [
    { k: 'kpis', items: [{ label: ['Receivables', 'الذمم المدينة'], value: '216,480', unit: SAR }, { label: ['Payables', 'الذمم الدائنة'], value: '94,200', unit: SAR }, { label: ['Cash in bank', 'النقد في البنك'], value: '1,204,880', unit: SAR }] },
    { k: 'table', cols: [['Account', 'الحساب'], ['Debit', 'مدين'], ['Credit', 'دائن']], rows: [
      [['Sales revenue', 'إيرادات المبيعات'], '—', '482,350.00'],
      [['Cost of goods sold', 'تكلفة البضاعة المباعة'], '301,900.00', '—'],
      [['Output VAT', 'ضريبة المخرجات'], '—', '72,352.50'],
    ] },
  ] },
  sales: { prompt: ['Where do our deals stand?', 'وين وصلت صفقاتنا؟'], blocks: [
    { k: 'kpis', items: [{ label: ['Leads', 'محتملون'], value: '14' }, { label: ['Quotations', 'عروض أسعار'], value: '8' }, { label: ['Orders', 'أوامر بيع'], value: '5' }] },
    { k: 'table', cols: [['Customer', 'العميل'], ['Stage', 'المرحلة'], ['Value', 'القيمة']], rows: [
      [['Al Noor Trading', 'النور للتجارة'], ['Quotation', 'عرض سعر'], '38,500.00'],
      [['Gulf Star Foods', 'نجمة الخليج للأغذية'], ['Order', 'أمر بيع'], '64,200.00'],
      [['Riyadh Office Supply', 'مستلزمات مكاتب الرياض'], ['Lead', 'محتمل'], '12,000.00'],
    ] },
  ] },
  purchasing: { prompt: ['Which purchase orders are open?', 'وش أوامر الشراء المفتوحة؟'], blocks: [
    { k: 'flow', steps: [['Request', 'طلب'], ['Approved', 'معتمد'], ['Ordered', 'مطلوب'], ['Received', 'مستلم'], ['Invoiced', 'مفوتر']], active: 2 },
    { k: 'table', cols: [['Order', 'الأمر'], ['Supplier', 'المورد'], ['Total', 'الإجمالي']], rows: [
      ['PO-0142', ['Desert Packaging', 'تغليف الصحراء'], '12,075.00'],
      ['PO-0143', ['Coastal Metals', 'معادن الساحل'], '8,050.00'],
    ] },
  ] },
  inventory: { prompt: ['What is running low?', 'وش الأصناف اللي قربت تخلص؟'], blocks: [
    { k: 'levels', items: [
      { label: ['Cartons, large', 'كراتين كبيرة'], value: 40, max: 100, note: ['Below reorder level', 'تحت حد إعادة الطلب'], low: true },
      { label: ['Packing tape', 'شريط تغليف'], value: 180, max: 200 },
      { label: ['Shipping labels', 'ملصقات شحن'], value: 60, max: 100, note: ['Close to reorder level', 'قريب من حد إعادة الطلب'], low: true },
    ] },
    { k: 'checks', items: [{ text: ['Reorder drafted for large cartons · waiting for approval', 'مسودة إعادة طلب للكراتين الكبيرة · بانتظار الاعتماد'], state: 'review' }] },
  ] },
  pos: { prompt: ['How is the shop doing today?', 'كيف المحل اليوم؟'], blocks: [
    { k: 'kpis', items: [{ label: ['Sales today', 'مبيعات اليوم'], value: '8,640.00', unit: SAR }, { label: ['Receipts', 'إيصالات'], value: '57' }, { label: ['Average basket', 'متوسط السلة'], value: '151.58', unit: SAR }] },
    { k: 'table', cols: [['Time', 'الوقت'], ['Items', 'الأصناف'], ['Total', 'الإجمالي']], rows: [['10:42', '3', '126.50'], ['10:47', '1', '45.00'], ['10:55', '5', '310.25']] },
  ] },
  manufacturing: { prompt: ['What is on the production line this week?', 'وش على خط الإنتاج هذا الأسبوع؟'], blocks: [
    { k: 'flow', steps: [['Materials', 'المواد'], ['In production', 'قيد الإنتاج'], ['Quality check', 'فحص الجودة'], ['Finished', 'جاهز']], active: 1 },
    { k: 'levels', items: [
      { label: ['WO-031 · Steel shelves', 'WO-031 · رفوف حديد'], value: 120, max: 200, note: ['120 of 200 made', 'تم 120 من 200'] },
      { label: ['WO-032 · Filing cabinets', 'WO-032 · خزائن ملفات'], value: 40, max: 60, note: ['40 of 60 made', 'تم 40 من 60'] },
    ] },
  ] },
  projects: { prompt: ['How profitable is the office fit-out project?', 'كم ربح مشروع تجهيز المكتب؟'], blocks: [
    { k: 'kpis', items: [{ label: ['Billed', 'المفوتر'], value: '145,000', unit: SAR }, { label: ['Cost', 'التكلفة'], value: '98,600', unit: SAR }, { label: ['Margin', 'هامش الربح'], value: '32%' }] },
    { k: 'checks', items: [{ text: ['Design approved', 'التصميم معتمد'], state: 'done' }, { text: ['Materials delivered', 'المواد وصلت'], state: 'done' }, { text: ['Final handover', 'التسليم النهائي'], state: 'todo' }] },
  ] },
  hr: { prompt: ['Who is on leave next week?', 'مين في إجازة الأسبوع الجاي؟'], blocks: [
    { k: 'table', cols: [['Employee', 'الموظف'], ['Leave', 'الإجازة'], ['Days', 'الأيام']], rows: [[['Sara A.', 'سارة أ.'], ['Annual', 'سنوية'], '3'], [['Omar K.', 'عمر ك.'], ['Sick', 'مرضية'], '1']] },
    { k: 'checks', items: [{ text: ['Payroll run prepared · waiting for HR review', 'مسير الرواتب جاهز · بانتظار مراجعة الموارد البشرية'], state: 'review' }] },
  ] },
  assets: { prompt: ['Show me the delivery van as an asset.', 'ورّني سيارة التوصيل كأصل.'], blocks: [
    { k: 'fields', items: [{ label: ['Purchase value', 'قيمة الشراء'], value: ['96,000.00 SAR', '96,000.00 ر.س'] }, { label: ['Depreciation', 'الإهلاك'], value: ['Straight line, 5 years', 'قسط ثابت، 5 سنوات'] }, { label: ['Next service', 'الصيانة الجاية'], value: ['In 12 days', 'بعد 12 يوم'] }] },
    { k: 'bars', caption: ['Book value by year (thousand SAR)', 'القيمة الدفترية حسب السنة (ألف ر.س)'], labels: ['0', '1', '2', '3', '4', '5'], values: [96, 76.8, 57.6, 38.4, 19.2, 0] },
  ] },
  quality: { prompt: ['Any failed inspections this month?', 'فيه فحوصات ما نجحت هذا الشهر؟'], blocks: [
    { k: 'kpis', items: [{ label: ['Inspections', 'الفحوصات'], value: '64' }, { label: ['Passed', 'ناجحة'], value: '61' }, { label: ['Open issues', 'ملاحظات مفتوحة'], value: '3' }] },
    { k: 'table', cols: [['Batch', 'الدفعة'], ['Check', 'الفحص'], ['Result', 'النتيجة']], rows: [['B-2207', ['Weight', 'الوزن'], ['Pass', 'ناجح']], ['B-2211', ['Seal', 'الإغلاق'], ['Fail', 'غير مطابق']], ['B-2214', ['Label', 'الملصق'], ['Pass', 'ناجح']]] },
  ] },
  support: { prompt: ['Which tickets are close to their deadline?', 'وش التذاكر اللي قرب موعدها؟'], blocks: [
    { k: 'kpis', items: [{ label: ['Open tickets', 'تذاكر مفتوحة'], value: '9' }, { label: ['Within service level', 'ضمن مستوى الخدمة'], value: '94%' }] },
    { k: 'table', cols: [['Ticket', 'التذكرة'], ['Customer', 'العميل'], ['Due in', 'المتبقي']], rows: [['T-118', ['Gulf Star Foods', 'نجمة الخليج للأغذية'], ['2 hours', 'ساعتين']], ['T-121', ['Al Noor Trading', 'النور للتجارة'], ['5 hours', '5 ساعات']]] },
  ] },
  discovery: { prompt: ['Set up a system for my company.', 'جهّز نظامًا لشركتي.'], blocks: [
    { k: 'chat', turns: [
      { text: ['We import office furniture and sell to companies.', 'نستورد أثاث مكتبي ونبيع للشركات.'] },
      { ai: true, text: ['Got it. Who approves large orders, and how many warehouses do you run?', 'تمام. مين يعتمد الطلبات الكبيرة، وكم مستودع عندكم؟'] },
      { text: ['The owner approves. Two warehouses, Riyadh and Jeddah.', 'المالك يعتمد. مستودعين، الرياض وجدة.'] },
    ] },
    { k: 'checks', items: [{ text: ['Products and customers', 'المنتجات والعملاء'], state: 'done' }, { text: ['Approvals', 'الاعتمادات'], state: 'done' }, { text: ['Payment terms · next question', 'شروط الدفع · السؤال الجاي'], state: 'todo' }] },
  ] },
  blueprint: { prompt: ['Draft the plan for my company.', 'اكتب مخطط نظام شركتي.'], blocks: [
    { k: 'table', cols: [['Module', 'الوحدة'], ['Status', 'الحالة']], rows: [[['Sales & invoicing', 'المبيعات والفوترة'], ['Approved by you', 'اعتمدتها']], [['Stock & warehouses', 'المخزون والمستودعات'], ['Drafted', 'مسودة']], [['Purchasing', 'المشتريات'], ['Drafted', 'مسودة']]] },
    { k: 'fields', items: [{ label: ['Proposed price', 'السعر المقترح'], value: ['Ready for your review', 'جاهز لمراجعتك'] }, { label: ['Goes live', 'التشغيل'], value: ['Only after you approve', 'بس بعد موافقتك'] }] },
  ] },
  'test-month': { prompt: ['Run a test month before we go live.', 'شغّل شهر تجريبي قبل التشغيل.'], blocks: [
    { k: 'levels', items: [
      { label: ['Sales orders', 'أوامر البيع'], value: 120, max: 120, note: ['120 simulated', '120 محاكاة'] },
      { label: ['Purchase orders', 'أوامر الشراء'], value: 46, max: 46, note: ['46 simulated', '46 محاكاة'] },
      { label: ['Payments', 'المدفوعات'], value: 88, max: 96, note: ['88 of 96 matched', 'تطابق 88 من 96'] },
    ] },
    { k: 'checks', items: [{ text: ['Stock never went negative', 'المخزون ما نزل تحت الصفر'], state: 'done' }, { text: ['8 payments need a reference', '8 مدفوعات تحتاج رقم مرجعي'], state: 'review' }] },
  ] },
  assistant: { prompt: ['Which customer owes us the most?', 'مين العميل اللي عليه أكبر مبلغ؟'], blocks: [
    { k: 'chat', turns: [
      { text: ['Which customer owes us the most?', 'مين العميل اللي عليه أكبر مبلغ؟'] },
      { ai: true, text: ['Gulf Star Foods: 64,200.00 SAR across 3 invoices, the oldest 18 days overdue.', 'نجمة الخليج للأغذية: 64,200.00 ر.س على 3 فواتير، أقدمها متأخرة 18 يوم.'] },
    ] },
    { k: 'checks', items: [{ text: ['Sources: 3 open invoices', 'المصادر: 3 فواتير مفتوحة'], state: 'done' }, { text: ['Answered within your permissions', 'الإجابة ضمن صلاحياتك'], state: 'done' }] },
  ] },
  approvals: { prompt: ['What is waiting for my approval?', 'وش اللي ينتظر اعتمادي؟'], blocks: [
    { k: 'kpis', items: [{ label: ['Waiting for you', 'تنتظرك'], value: '3' }] },
    { k: 'checks', items: [
      { text: ['Purchase order PO-0143 · 8,050.00 SAR', 'أمر شراء PO-0143 · 8,050.00 ر.س'], state: 'review' },
      { text: ['12% discount for Al Noor Trading', 'خصم 12% للنور للتجارة'], state: 'review' },
      { text: ['Annual leave · Sara A. · 3 days', 'إجازة سنوية · سارة أ. · 3 أيام'], state: 'review' },
    ] },
  ] },
  agents: { prompt: ['What do the scheduled agents prepare?', 'وش يجهّز الوكلاء المجدولين؟'], blocks: [
    { k: 'table', cols: [['When', 'متى'], ['Task', 'المهمة'], ['Prepared', 'الناتج']], rows: [
      [['Every morning', 'كل صباح'], ['Reorder check', 'فحص إعادة الطلب'], ['2 drafts', 'مسودتين']],
      [['Every Sunday', 'كل أحد'], ['Overdue invoices', 'الفواتير المتأخرة'], ['4 reminders', '4 تذكيرات']],
      [['Month end', 'نهاية الشهر'], ['Closing checklist', 'قائمة الإقفال'], ['Ready', 'جاهزة']],
    ] },
    { k: 'checks', items: [{ text: ['Nothing is sent until a person approves', 'ما ينرسل شي إلا بعد اعتماد شخص'], state: 'done' }] },
  ] },
  reports: { prompt: ['Show sales and margin by month.', 'ورّني المبيعات والهامش حسب الشهر.'], blocks: [
    { k: 'kpis', items: [{ label: ['Sales this month', 'مبيعات الشهر'], value: '482,350', unit: SAR }, { label: ['Gross margin', 'الهامش الإجمالي'], value: '37.4%' }] },
    { k: 'bars', caption: ['Sales by month (thousand SAR)', 'المبيعات حسب الشهر (ألف ر.س)'], labels: [['Jan', 'يناير'], ['Feb', 'فبراير'], ['Mar', 'مارس'], ['Apr', 'أبريل']], values: [312, 356, 401, 482] },
  ] },
  changes: { prompt: ['Lower the purchase approval limit to 25,000.', 'نزّل حد اعتماد المشتريات إلى 25,000.'], blocks: [
    { k: 'diff', label: ['Approval needed for purchase orders above', 'اعتماد مطلوب لأوامر الشراء فوق'], before: ['50,000 SAR', '50,000 ر.س'], after: ['25,000 SAR', '25,000 ر.س'] },
    { k: 'checks', items: [{ text: ['Preview ready', 'المعاينة جاهزة'], state: 'done' }, { text: ['Owner approves', 'المالك يعتمد'], state: 'review' }, { text: ['Applied and logged', 'يتطبّق ويتسجّل'], state: 'todo' }] },
  ] },
  'saudi-einvoice': { prompt: ['Prepare the invoice for Gulf Star Foods.', 'جهّز فاتورة نجمة الخليج للأغذية.'], blocks: [
    { k: 'fields', items: [{ label: ['Invoice', 'الفاتورة'], value: 'INV-0418' }, { label: ['Seller VAT number', 'الرقم الضريبي للبائع'], value: '300000000000003' }] },
    { k: 'table', cols: ['', ['Amount', 'المبلغ']], rows: [[['Subtotal', 'المجموع'], ['10,500.00 SAR', '10,500.00 ر.س']], [['VAT 15%', 'ضريبة 15%'], ['1,575.00 SAR', '1,575.00 ر.س']], [['Total', 'الإجمالي'], ['12,075.00 SAR', '12,075.00 ر.س']]] },
    { k: 'checks', items: [{ text: ['Required invoice fields complete', 'حقول الفاتورة المطلوبة مكتملة'], state: 'done' }, { text: ['Submission step set up during onboarding', 'خطوة الإرسال تتجهز وقت الإعداد'], state: 'todo' }] },
  ] },
  'uae-einvoice': { prompt: ['Prepare the invoice for our Dubai customer.', 'جهّز فاتورة عميلنا في دبي.'], blocks: [
    { k: 'fields', items: [{ label: ['Invoice', 'الفاتورة'], value: 'INV-0419' }, { label: ['Customer', 'العميل'], value: ['Marina Office Hub', 'مارينا أوفيس هب'] }] },
    { k: 'table', cols: ['', ['Amount', 'المبلغ']], rows: [[['Subtotal', 'المجموع'], ['4,000.00 AED', '4,000.00 د.إ']], [['VAT 5%', 'ضريبة 5%'], ['200.00 AED', '200.00 د.إ']], [['Total', 'الإجمالي'], ['4,200.00 AED', '4,200.00 د.إ']]] },
    { k: 'checks', items: [{ text: ['Required invoice fields complete', 'حقول الفاتورة المطلوبة مكتملة'], state: 'done' }, { text: ['Electronic delivery set up during onboarding', 'الإرسال الإلكتروني يتجهز وقت الإعداد'], state: 'todo' }] },
  ] },
  vat: { prompt: ['How is VAT set up for us?', 'كيف إعدادات الضريبة عندنا؟'], blocks: [
    { k: 'table', cols: [['Tax code', 'رمز الضريبة'], ['Rate', 'النسبة'], ['Used for', 'تُستخدم في']], rows: [
      [['Standard', 'أساسية'], '15%', ['Most sales and purchases', 'أغلب المبيعات والمشتريات']],
      [['Zero-rated', 'صفرية'], '0%', ['Exports', 'الصادرات']],
      [['Exempt', 'معفاة'], '—', ['Selected services', 'خدمات محددة']],
    ] },
    { k: 'checks', items: [{ text: ['Every invoice line carries a tax code', 'كل سطر فاتورة عليه رمز ضريبة'], state: 'done' }] },
  ] },
  'vat-return': { prompt: ['Prepare the VAT worksheet for this period.', 'جهّز ورقة الضريبة لهذه الفترة.'], blocks: [
    { k: 'table', cols: ['', ['Amount', 'المبلغ']], rows: [[['VAT on sales', 'ضريبة المبيعات'], ['72,352.50 SAR', '72,352.50 ر.س']], [['VAT on purchases', 'ضريبة المشتريات'], ['45,285.00 SAR', '45,285.00 ر.س']], [['Net VAT due', 'صافي الضريبة المستحقة'], ['27,067.50 SAR', '27,067.50 ر.س']]] },
    { k: 'checks', items: [{ text: ['Draft for your accountant to review', 'مسودة يراجعها محاسبك'], state: 'review' }] },
  ] },
  calendars: { prompt: ['Show our company calendar.', 'ورّني تقويم الشركة.'], blocks: [
    { k: 'fields', items: [
      { label: ['Today', 'اليوم'], value: { date: 'gregory' } },
      { label: ['Hijri', 'هجري'], value: { date: 'islamic-umalqura' } },
      { label: ['Company weekend', 'عطلة الشركة'], value: ['Friday and Saturday (your setting)', 'الجمعة والسبت (حسب إعدادك)'] },
      { label: ['Working hours', 'ساعات العمل'], value: '08:00–17:00' },
    ] },
  ] },
  residency: { prompt: ['Where will our data be hosted?', 'وين بتنحفظ بياناتنا؟'], blocks: [
    { k: 'fields', items: [{ label: ['Hosting location', 'مكان الاستضافة'], value: ['Agreed before go-live', 'يتحدد قبل التشغيل'] }, { label: ['Who decides', 'مين يقرر'], value: ['You, in your agreement', 'أنت، في اتفاقيتك'] }] },
    { k: 'checks', items: [{ text: ['Location confirmed in writing', 'المكان مؤكد كتابيًا'], state: 'todo' }, { text: ['Access limited by role', 'الوصول حسب الدور'], state: 'done' }] },
  ] },
  migration: { prompt: ['Bring in our spreadsheets.', 'انقل جداولنا للنظام.'], blocks: [
    { k: 'levels', items: [
      { label: ['Customers', 'العملاء'], value: 412, max: 412, note: ['412 of 412', '412 من 412'] },
      { label: ['Items', 'الأصناف'], value: 1286, max: 1300, note: ['1,286 of 1,300', '1,286 من 1,300'] },
      { label: ['Opening balances', 'الأرصدة الافتتاحية'], value: 58, max: 58, note: ['58 of 58', '58 من 58'] },
    ] },
    { k: 'checks', items: [{ text: ['14 items need a unit of measure', '14 صنف يحتاج وحدة قياس'], state: 'review' }] },
  ] },
  'migration-systems': { prompt: ['Move us from our old system.', 'انقلنا من نظامنا القديم.'], blocks: [
    { k: 'flow', steps: [['Export', 'تصدير'], ['Map fields', 'ربط الحقول'], ['Test import', 'استيراد تجريبي'], ['Review', 'مراجعة']], active: 2 },
    { k: 'table', cols: [['Old field', 'الحقل القديم'], ['Seshna field', 'الحقل في Seshna']], rows: [['CustName', ['Customer', 'العميل']], ['ItemCode', ['Item', 'الصنف']], ['OpenBal', ['Opening balance', 'الرصيد الافتتاحي']]] },
  ] },
  branding: { prompt: ['Put our brand on every document.', 'حط هويتنا على كل المستندات.'], blocks: [
    { k: 'doc' },
    { k: 'checks', items: [{ text: ['Invoices', 'الفواتير'], state: 'done' }, { text: ['Quotations', 'عروض الأسعار'], state: 'done' }, { text: ['Delivery notes', 'سندات التسليم'], state: 'done' }] },
  ] },
  roles: { prompt: ['Who can approve what?', 'مين يقدر يعتمد وش؟'], blocks: [
    { k: 'table', cols: [['Role', 'الدور'], ['Can approve', 'يعتمد'], ['Limit', 'الحد']], rows: [
      [['Owner', 'المالك'], ['Everything', 'كل شي'], '—'],
      [['Sales manager', 'مدير المبيعات'], ['Discounts', 'الخصومات'], ['Up to 10%', 'حتى 10%']],
      [['Warehouse lead', 'مشرف المستودع'], ['Receipts', 'الاستلام'], '—'],
    ] },
  ] },
  integrations: { prompt: ['What can we connect?', 'وش نقدر نربط؟'], blocks: [
    { k: 'flow', steps: [['Bank', 'البنك'], ['Seshna', 'Seshna'], ['Payments', 'المدفوعات']], active: 1 },
    { k: 'checks', items: [{ text: ['Bank statements', 'كشوف الحساب البنكية'], state: 'todo' }, { text: ['Payment links', 'روابط الدفع'], state: 'todo' }, { text: ['Customer messages', 'رسائل العملاء'], state: 'todo' }] },
  ] },
};
