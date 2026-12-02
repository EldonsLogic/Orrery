'use client';

import type { CSSProperties } from 'react';
import { Home, Inbox, MessageSquare, Package, Receipt, ShoppingCart, Sparkles, Search, type LucideIcon } from 'lucide-react';
import { NAV_ORDER, type Scene } from '../../site/home';
import { BlockView } from './blocks';
import { useHome } from './HomeContext';
import { Mark } from './Mark';

const NAV_ICONS: Record<string, LucideIcon> = { home: Home, ask: MessageSquare, blueprint: Sparkles, approvals: Inbox, sales: ShoppingCart, stock: Package, accounts: Receipt };

/**
 * A product screen drawn as live components with synthetic data (no screenshots): app bar, side navigation and the
 * scene's blocks. Blocks fade in one by one (`shown`), and once the story is ready the highlighted block gets its ring.
 * Sizes are in em so the whole screen scales with its frame (see .h-app in home-screens.css).
 */
export function AppScreen({ scene, shown, ready }: { scene: Scene; shown: number; ready: boolean }) {
  const { copy } = useHome();
  const { nav, search, company } = copy.chrome;
  return (
    <div className="h-app" aria-label={scene.title}>
      <header className="h-app-bar">
        <span className="h-app-brand"><Mark size={16} /><b>{company}</b></span>
        <span className="h-app-search"><Search size={12} />{search}</span>
      </header>
      <div className="h-app-body">
        <nav className="h-app-nav" aria-hidden="true">
          {NAV_ORDER.map((key) => { const Icon = NAV_ICONS[key]; return <span key={key} className={key === scene.active ? 'current' : ''}><Icon size={13} />{nav[key]}</span>; })}
        </nav>
        <div className="h-app-main">
          <h4 className="h-app-title">{scene.title}</h4>
          <div className="h-app-blocks">{scene.blocks.map((block, i) => (
            <div key={i} className={`h-screen-block${i < shown ? ' in' : ''}${ready && i === scene.highlight ? ' lit' : ''}`} data-highlight={i === scene.highlight || undefined} style={{ '--n': i } as CSSProperties}>
              <BlockView block={block} />
            </div>
          ))}</div>
        </div>
      </div>
    </div>
  );
}
