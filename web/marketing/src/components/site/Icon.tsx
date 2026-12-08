import {
  Activity, ArrowRight, ArrowUpRight, Check, BookOpen, BookText, Boxes, Briefcase, Calculator, CircleCheck, ChevronDown, ChartColumn,
  Cog, Contact, Cookie, CreditCard, Factory, FileText, FolderKanban, Globe, Handshake, HardHat, History, Info, Landmark,
  Languages, LayoutGrid, Layers, LifeBuoy, ListChecks, Lock, Mail, MapPin, Megaphone, Menu, MessageCircle, Network, Newspaper, Package,
  Percent, Plug, Receipt, Scale, ScanBarcode, ShieldCheck, ShoppingBag, ShoppingCart, Sparkles, Store, Tag, TrendingUp, Truck,
  UserRound, Users, Wallet, Warehouse, Workflow, X, type LucideIcon,
} from 'lucide-react';
import type { IconName } from '../../site/icons';

const ICONS: Record<IconName, LucideIcon> = {
  platform: LayoutGrid, workflow: Workflow, assistant: Sparkles, trust: ShieldCheck, pricing: Tag,
  accounting: BookOpen, banking: Landmark, payments: CreditCard, tax: Percent, invoice: Receipt, reports: ChartColumn,
  sales: ShoppingCart, purchasing: Truck, inventory: Boxes, manufacturing: Factory, pos: ScanBarcode, storefront: Store,
  hr: Users, payroll: Wallet, projects: FolderKanban, crm: Contact, inbox: MessageCircle, email: Mail, marketing: Megaphone,
  trading: Package, wholesale: Warehouse, retail: ShoppingBag, ecommerce: ShoppingCart, contracting: HardHat, cog: Cog, services: Briefcase,
  owner: UserRound, finance: Calculator, operations: Workflow, team: Users, growth: TrendingUp, partner: Handshake,
  country: MapPin, integrations: Plug, compare: Scale, guides: BookText, glossary: Languages, tools: Calculator, facts: ListChecks, changelog: History, help: LifeBuoy,
  about: Info, contact: Mail, press: Newspaper, status: Activity, terms: FileText, privacy: Lock, cookies: Cookie, data: ShieldCheck, network: Network, rules: CircleCheck,
  modules: Layers, solutions: Briefcase, chevron: ChevronDown, menu: Menu, close: X, globe: Globe, arrow: ArrowRight, external: ArrowUpRight, check: Check,
};

/** Decorative icon: hidden from assistive tech, sized by CSS (.s-icon). */
export function Icon({ name, className }: { name: IconName; className?: string }) {
  const Cmp = ICONS[name];
  return <Cmp className={className ? `s-icon ${className}` : 's-icon'} aria-hidden="true" focusable="false" strokeWidth={1.75} />;
}
