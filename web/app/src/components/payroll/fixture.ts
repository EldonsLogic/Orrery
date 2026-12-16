// WEB-047: synthetic payroll data for screens only. Every figure is stored as the payroll service would return it
// (ADR-0080): nothing here or in the views adds, prorates or converts an amount. Invented people, masked identifiers;
// the figures illustrate layout and are no statement of any rate or rule.

export type Labels = { ar: string; en: string };
export type Market = 'qa' | 'eg';
export type Currency = 'QAR' | 'EGP';
export type RunStatus = 'draft' | 'awaiting_approval' | 'approved' | 'returned';
export type EarningKey = 'basic' | 'housing' | 'transport' | 'overtime';
export type DeductionKey = 'absence' | 'loan' | 'socialInsurance' | 'salaryTax';
export type IssueKey = 'newJoiner' | 'unpaidLeave' | 'missingBankAccount';
export type Component<K> = { key: K; amount: string };

/** Every salary figure of one person. Left out of the data a caller without salary access receives. */
export type Pay = {
  earnings: Array<Component<EarningKey>>;
  deductions: Array<Component<DeductionKey>>;
  gross: string;
  totalDeductions: string;
  net: string;
  /** Egypt only. */
  insurableWage?: string;
  employerInsurance?: string;
  taxableWage?: string;
};

export type Employee = {
  id: string;
  code: string;
  name: Labels;
  job: Labels;
  /** Already masked by the service: the screens never hold a full identifier. */
  nationalIdMasked: string;
  bankAccountMasked?: string;
  insuranceNumberMasked?: string;
};

export type Line = { employeeId: string; pay?: Pay };
export type Issue = { key: IssueKey; employeeId: string; blocking: boolean };
export type Totals = { gross: string; deductions: string; net: string };
export type Run = {
  id: string;
  code: string;
  market: Market;
  currency: Currency;
  /** ISO year and month. */
  period: string;
  status: RunStatus;
  /** ISO date the salaries are due. */
  payDate: string;
  preparedBy: Labels;
  approvedBy?: Labels;
  headcount: number;
  totals?: Totals;
  lines: Line[];
  issues: Issue[];
};

// The Blueprint contract has no payroll module yet, so these roles are fixture settings. Deny by default.
export const payrollRoles = {
  approve: ['owner'],
  salaries: ['owner', 'payroll_officer'],
  view: ['owner', 'payroll_officer', 'accountant'],
};

export const employer: Labels = { en: 'Sample Trading Co', ar: 'شركة العينة للتجارة' };

export const employees: readonly Employee[] = [
  { id: 'e1', code: 'QA-001', name: { en: 'Mariam Haddad', ar: 'مريم حداد' }, job: { en: 'Operations manager', ar: 'مديرة العمليات' }, nationalIdMasked: '•••••••4821', bankAccountMasked: '••••3107' },
  { id: 'e2', code: 'QA-002', name: { en: 'Yousef Nasser', ar: 'يوسف ناصر' }, job: { en: 'Sales representative', ar: 'مندوب مبيعات' }, nationalIdMasked: '•••••••7335', bankAccountMasked: '••••8842' },
  { id: 'e3', code: 'QA-003', name: { en: 'Ravi Menon', ar: 'رافي مينون' }, job: { en: 'Warehouse supervisor', ar: 'مشرف المستودع' }, nationalIdMasked: '•••••••1190', bankAccountMasked: '••••5526' },
  { id: 'e4', code: 'EG-001', name: { en: 'Nour El Sayed', ar: 'نور السيد' }, job: { en: 'Accountant', ar: 'محاسبة' }, nationalIdMasked: '••••••••••6014', bankAccountMasked: '••••2290', insuranceNumberMasked: '••••••55' },
  { id: 'e5', code: 'EG-002', name: { en: 'Karim Fathy', ar: 'كريم فتحي' }, job: { en: 'Driver', ar: 'سائق' }, nationalIdMasked: '••••••••••9873', bankAccountMasked: '••••7741', insuranceNumberMasked: '••••••08' },
];

const preparer: Labels = { en: 'Payroll officer', ar: 'مسؤول الرواتب' };
const owner: Labels = { en: 'Workspace owner', ar: 'مالك مساحة العمل' };

const qaLine = (employeeId: string, basic: string, housing: string, transport: string, gross: string, deductions: Pay['deductions'], totalDeductions: string, net: string): Line => ({
  employeeId,
  pay: { earnings: [{ key: 'basic', amount: basic }, { key: 'housing', amount: housing }, { key: 'transport', amount: transport }], deductions, gross, totalDeductions, net },
});

export const runs: readonly Run[] = [
  {
    id: 'qa-2026-12', code: 'PAY-QA-2026-12', market: 'qa', currency: 'QAR', period: '2026-12', status: 'awaiting_approval', payDate: '2026-12-31',
    preparedBy: preparer, headcount: 3, totals: { gross: '38600.00', deductions: '1400.00', net: '37200.00' },
    lines: [
      qaLine('e1', '14000.00', '4000.00', '1000.00', '19000.00', [], '0.00', '19000.00'),
      qaLine('e2', '7000.00', '2500.00', '800.00', '10300.00', [{ key: 'loan', amount: '1000.00' }], '1000.00', '9300.00'),
      qaLine('e3', '6000.00', '2500.00', '800.00', '9300.00', [{ key: 'absence', amount: '400.00' }], '400.00', '8900.00'),
    ],
    issues: [
      { key: 'unpaidLeave', employeeId: 'e3', blocking: false },
    ],
  },
  {
    id: 'qa-2026-11', code: 'PAY-QA-2026-11', market: 'qa', currency: 'QAR', period: '2026-11', status: 'approved', payDate: '2026-11-30',
    preparedBy: preparer, approvedBy: owner, headcount: 3, totals: { gross: '38600.00', deductions: '1000.00', net: '37600.00' },
    lines: [
      qaLine('e1', '14000.00', '4000.00', '1000.00', '19000.00', [], '0.00', '19000.00'),
      qaLine('e2', '7000.00', '2500.00', '800.00', '10300.00', [{ key: 'loan', amount: '1000.00' }], '1000.00', '9300.00'),
      qaLine('e3', '6000.00', '2500.00', '800.00', '9300.00', [], '0.00', '9300.00'),
    ],
    issues: [],
  },
  {
    id: 'eg-2026-12', code: 'PAY-EG-2026-12', market: 'eg', currency: 'EGP', period: '2026-12', status: 'draft', payDate: '2026-12-31',
    preparedBy: preparer, headcount: 2, totals: { gross: '31000.00', deductions: '5520.00', net: '25480.00' },
    lines: [
      { employeeId: 'e4', pay: { earnings: [{ key: 'basic', amount: '18000.00' }, { key: 'transport', amount: '2000.00' }], deductions: [{ key: 'socialInsurance', amount: '1760.00' }, { key: 'salaryTax', amount: '2240.00' }], gross: '20000.00', totalDeductions: '4000.00', net: '16000.00', insurableWage: '16000.00', employerInsurance: '3000.00', taxableWage: '18240.00' } },
      { employeeId: 'e5', pay: { earnings: [{ key: 'basic', amount: '9000.00' }, { key: 'overtime', amount: '2000.00' }], deductions: [{ key: 'socialInsurance', amount: '990.00' }, { key: 'salaryTax', amount: '530.00' }], gross: '11000.00', totalDeductions: '1520.00', net: '9480.00', insurableWage: '9000.00', employerInsurance: '1690.00', taxableWage: '10010.00' } },
    ],
    issues: [{ key: 'missingBankAccount', employeeId: 'e5', blocking: true }],
  },
  {
    id: 'eg-2026-11', code: 'PAY-EG-2026-11', market: 'eg', currency: 'EGP', period: '2026-11', status: 'approved', payDate: '2026-11-30',
    preparedBy: preparer, approvedBy: owner, headcount: 2, totals: { gross: '29000.00', deductions: '5100.00', net: '23900.00' },
    lines: [
      { employeeId: 'e4', pay: { earnings: [{ key: 'basic', amount: '18000.00' }, { key: 'transport', amount: '2000.00' }], deductions: [{ key: 'socialInsurance', amount: '1760.00' }, { key: 'salaryTax', amount: '2240.00' }], gross: '20000.00', totalDeductions: '4000.00', net: '16000.00', insurableWage: '16000.00', employerInsurance: '3000.00', taxableWage: '18240.00' } },
      { employeeId: 'e5', pay: { earnings: [{ key: 'basic', amount: '9000.00' }], deductions: [{ key: 'socialInsurance', amount: '990.00' }, { key: 'salaryTax', amount: '110.00' }], gross: '9000.00', totalDeductions: '1100.00', net: '7900.00', insurableWage: '9000.00', employerInsurance: '1690.00', taxableWage: '8010.00' } },
    ],
    issues: [],
  },
];
