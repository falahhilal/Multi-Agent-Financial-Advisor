'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { Activity, ArrowUpRight, Bell, ChartNoAxesCombined, ChevronDown, CircleHelp, FileClock, LayoutDashboard, Menu, PanelLeftClose, Plus, Settings2, ShieldCheck, Sparkles, WalletCards, X } from 'lucide-react';
import { useState } from 'react';
import { Brand } from '@/components/brand';

const nav = [
  { label: 'Overview', href: '/app', icon: LayoutDashboard },
  { label: 'Create portfolio', href: '/app/create', icon: Plus },
  { label: 'My portfolio', href: '/app/portfolio', icon: WalletCards },
  { label: 'Analysis & debate', href: '/app/analysis', icon: Activity },
  { label: 'Audit trail', href: '/app/audit', icon: FileClock }
];
export function AppShell({ children }: { children: React.ReactNode }) {
  const path = usePathname(); const [open, setOpen] = useState(false);
  return <div className="app-shell">
    <aside className={`sidebar ${open ? 'sidebar-open' : ''}`}>
      <div className="sidebar-brand"><Brand light/><button className="icon-button sidebar-close" onClick={() => setOpen(false)} aria-label="Close menu"><X size={18}/></button></div>
      <div className="workspace-label">WORKSPACE</div>
      <nav className="side-nav">{nav.map(item => { const Icon = item.icon; const active = path === item.href || (item.href !== '/app' && path.startsWith(item.href)); return <Link key={item.href} href={item.href} onClick={() => setOpen(false)} className={`side-link ${active ? 'active' : ''}`}><Icon size={17}/><span>{item.label}</span>{item.label === 'Create portfolio' && <span className="nav-plus">+</span>}</Link>; })}</nav>
      <div className="workspace-label dev-label">DEVELOPER</div>
      <nav className="side-nav"><Link href="/app/runs" className={`side-link ${path.startsWith('/app/runs') ? 'active' : ''}`}><Settings2 size={17}/><span>Run inspector</span></Link></nav>
      <div className="sidebar-spacer"/>
      <div className="sidebar-help"><CircleHelp size={17}/><span>How it works</span><ArrowUpRight size={14}/></div>
      <div className="profile-mini"><div className="avatar">FH</div><div className="profile-copy"><strong>Demo investor</strong><span>Personal workspace</span></div><ChevronDown size={15}/></div>
    </aside>
    {open && <button className="mobile-scrim" onClick={() => setOpen(false)} aria-label="Close navigation"/>}
    <main className="app-main">
      <header className="topbar"><div className="topbar-left"><button className="icon-button mobile-menu" onClick={() => setOpen(true)} aria-label="Open menu"><Menu size={19}/></button><span className="crumb">Workspace</span><span className="crumb-slash">/</span><span className="crumb-current">{nav.find(n => n.href === path)?.label || (path.includes('runs') ? 'Run inspector' : 'Portfolio workspace')}</span></div><div className="topbar-right"><span className="market-pill"><i/> PSX MARKET</span><button className="icon-button" aria-label="Notifications"><Bell size={17}/></button><div className="top-avatar">FH</div></div></header>
      <div className="page-content">{children}</div>
    </main>
  </div>;
}
