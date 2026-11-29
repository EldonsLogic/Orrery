// Icons named in content/pages/*.json (kebab-case lucide names). Explicit map so only these icons are bundled.
// A test asserts every name in the content files resolves; unknown names fall back to a neutral icon.
import {
  Activity, AlertTriangle, ArrowLeftRight, BadgeCheck, BadgePercent, Ban, Banknote, BarChart3, Bell, BellRing,
  BookOpen, Bot, Building2, Calculator, Calendar, CalendarCheck, CalendarClock, CalendarDays, CalendarRange,
  CheckCheck, CircleHelp, ClipboardCheck, ClipboardList, Clock, Coins, Copy, CreditCard, Download, Factory, FileCheck,
  FileClock, FileOutput, FileSpreadsheet, FileText, Filter, Flag, GanttChart, GitBranch, GitCompare, Hash, History,
  IdCard, Inbox, KanbanSquare, Landmark, Languages, Layers, LayoutDashboard, Lightbulb, Link, ListChecks, ListOrdered,
  ListTree, Lock, LogOut, Mail, MapPin, MessageCircle, MessageCircleQuestion, MessageSquareText, MessageSquareWarning,
  Package, PackageCheck, PackageOpen, PackageSearch, Percent, PieChart, PiggyBank, Plug, QrCode, Receipt, ReceiptText,
  RefreshCw, Scale, ScanBarcode, ScanText, ScrollText, Search, Send, ShieldAlert, ShieldCheck, ShoppingBag,
  ShoppingCart, Sparkles, Split, Square, Store, Table, Tags, Target, Timer, TrendingDown, TrendingUp, Truck, Undo2,
  Upload, User, UserCheck, UserLock, UserMinus, UserPlus, Users, Wallet, Warehouse, WifiOff, Workflow, XCircle,
  type LucideIcon,
} from 'lucide-react';

export const CONTENT_ICONS: Record<string, LucideIcon> = {
  'activity': Activity, 'alert-triangle': AlertTriangle, 'arrow-left-right': ArrowLeftRight,
  'badge-check': BadgeCheck, 'badge-percent': BadgePercent, 'ban': Ban, 'banknote': Banknote,
  'bar-chart-3': BarChart3, 'bell': Bell, 'bell-ring': BellRing, 'book-open': BookOpen, 'bot': Bot,
  'building-2': Building2, 'calculator': Calculator, 'calendar': Calendar, 'calendar-check': CalendarCheck,
  'calendar-clock': CalendarClock, 'calendar-days': CalendarDays, 'calendar-range': CalendarRange,
  'check-check': CheckCheck, 'clipboard-check': ClipboardCheck, 'clipboard-list': ClipboardList, 'clock': Clock,
  'coins': Coins, 'copy': Copy, 'credit-card': CreditCard, 'download': Download, 'factory': Factory,
  'file-check': FileCheck, 'file-clock': FileClock, 'file-output': FileOutput, 'file-spreadsheet': FileSpreadsheet,
  'file-text': FileText, 'filter': Filter, 'flag': Flag, 'gantt-chart': GanttChart, 'git-branch': GitBranch,
  'git-compare': GitCompare, 'hash': Hash, 'history': History, 'id-card': IdCard, 'inbox': Inbox,
  'kanban-square': KanbanSquare, 'landmark': Landmark, 'languages': Languages, 'layers': Layers,
  'layout-dashboard': LayoutDashboard, 'lightbulb': Lightbulb, 'link': Link, 'list-checks': ListChecks,
  'list-ordered': ListOrdered, 'list-tree': ListTree, 'lock': Lock, 'log-out': LogOut, 'mail': Mail,
  'map-pin': MapPin, 'message-circle': MessageCircle, 'message-circle-question': MessageCircleQuestion,
  'message-square-text': MessageSquareText, 'message-square-warning': MessageSquareWarning, 'package': Package,
  'package-check': PackageCheck, 'package-open': PackageOpen, 'package-search': PackageSearch, 'percent': Percent,
  'pie-chart': PieChart, 'piggy-bank': PiggyBank, 'plug': Plug, 'qr-code': QrCode, 'receipt': Receipt,
  'receipt-text': ReceiptText, 'refresh-cw': RefreshCw, 'scale': Scale, 'scan-barcode': ScanBarcode,
  'scan-text': ScanText, 'scroll-text': ScrollText, 'search': Search, 'send': Send, 'shield-alert': ShieldAlert,
  'shield-check': ShieldCheck, 'shopping-bag': ShoppingBag, 'shopping-cart': ShoppingCart, 'sparkles': Sparkles,
  'split': Split, 'square': Square, 'store': Store, 'table': Table, 'tags': Tags, 'target': Target, 'timer': Timer,
  'trending-down': TrendingDown, 'trending-up': TrendingUp, 'truck': Truck, 'undo-2': Undo2, 'upload': Upload,
  'user': User, 'user-check': UserCheck, 'user-lock': UserLock, 'user-minus': UserMinus, 'user-plus': UserPlus,
  'users': Users, 'wallet': Wallet, 'warehouse': Warehouse, 'wifi-off': WifiOff, 'workflow': Workflow,
  'x-circle': XCircle,
};

export const FALLBACK_ICON: LucideIcon = CircleHelp;
export const contentIcon = (name: string): LucideIcon => CONTENT_ICONS[name] ?? FALLBACK_ICON;
