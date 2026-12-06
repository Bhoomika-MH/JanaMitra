import { useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Building2,
  ChevronRight,
  Compass,
  Globe,
  LogOut,
  MapPin,
  Settings,
  ShieldCheck,
  Sparkles,
  UserCheck,
  Users,
  X,
} from 'lucide-react';
import JanamitraLogo from './JanamitraLogo';
import ThemeToggle from './ThemeToggle';
import type { AuthUser } from '../lib/api';
import type { WorkspaceView } from './LandingPage';

export type LanguageCode = 'en' | 'kn' | 'hi' | 'ta' | 'te';

const LANGUAGE_OPTIONS: { code: LanguageCode; label: string; native: string }[] = [
  { code: 'en', label: 'English', native: 'EN' },
  { code: 'kn', label: 'ಕನ್ನಡ', native: 'KN' },
  { code: 'hi', label: 'हिन्दी', native: 'HI' },
  { code: 'ta', label: 'தமிழ்', native: 'TA' },
  { code: 'te', label: 'తెలుగు', native: 'TE' },
];

export type PortalRoleKey = 'citizen' | 'authority' | 'field' | 'admin';

interface HeaderNavDrawerProps {
  user: AuthUser | null;
  view: WorkspaceView;
  language: LanguageCode;
  onLanguageChange: (lang: LanguageCode) => void;
  onNavigateHomeSection: (sectionId: string) => void;
  onSelectRolePortal: (role: PortalRoleKey) => void;
  onLogout: () => void;
}

const NAV_LINKS = [
  { label: 'Home', sectionId: 'story-home', meta: 'Overview' },
  { label: 'About Janamitra', sectionId: 'story-about', meta: 'Ecosystem' },
  { label: 'Our Mission', sectionId: 'story-mission', meta: 'Collective AI' },
  { label: 'How It Works', sectionId: 'story-workflow', meta: '15-Stage Flow' },
  { label: 'Our Impact', sectionId: 'story-impact', meta: 'Intelligence' },
  { label: 'Contact', sectionId: 'story-contact', meta: 'Civic Desk' },
];

const ROLE_CARDS: {
  key: PortalRoleKey;
  title: string;
  subtitle: string;
  description: string;
  icon: typeof Users;
  accentBg: string;
  accentText: string;
}[] = [
  {
    key: 'citizen',
    title: 'Citizen Portal',
    subtitle: 'Citizen login & registration',
    description: 'Submit multilingual grievances and track live resolution updates.',
    icon: Users,
    accentBg: 'bg-cyan-500/12 border-cyan-500/30',
    accentText: 'text-cyan-600 dark:text-cyan-300',
  },
  {
    key: 'authority',
    title: 'Authority Command',
    subtitle: 'Government authority login',
    description: 'Complaint management, SLA escalation, clusters and analytics.',
    icon: Building2,
    accentBg: 'bg-sky-500/12 border-sky-500/30',
    accentText: 'text-sky-600 dark:text-sky-300',
  },
  {
    key: 'field',
    title: 'Field Officer App',
    subtitle: 'Officer login',
    description: 'Assigned inspections, field verification and before/after repairs.',
    icon: MapPin,
    accentBg: 'bg-teal-500/12 border-teal-500/30',
    accentText: 'text-teal-600 dark:text-teal-300',
  },
  {
    key: 'admin',
    title: 'Admin Console',
    subtitle: 'Administrator access',
    description: 'System governance, RBAC permissions, SLA policies and audit logs.',
    icon: Settings,
    accentBg: 'bg-indigo-500/12 border-indigo-500/30',
    accentText: 'text-indigo-600 dark:text-indigo-300',
  },
];

function userCanAccessRole(user: AuthUser | null, roleKey: PortalRoleKey): boolean {
  if (!user) return false;
  if (roleKey === 'citizen') return true;
  if (roleKey === 'authority' || roleKey === 'field') {
    return ['officer', 'supervisor', 'admin'].includes(user.role);
  }
  return user.role === 'admin';
}

export default function HeaderNavDrawer({
  user,
  view,
  language,
  onLanguageChange,
  onNavigateHomeSection,
  onSelectRolePortal,
  onLogout,
}: HeaderNavDrawerProps) {
  const [drawerOpen, setDrawerOpen] = useState(false);

  useEffect(() => {
    if (!drawerOpen) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setDrawerOpen(false);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [drawerOpen]);

  const handleSectionClick = (sectionId: string) => {
    setDrawerOpen(false);
    onNavigateHomeSection(sectionId);
  };

  const handleRoleClick = (role: PortalRoleKey) => {
    setDrawerOpen(false);
    onSelectRolePortal(role);
  };

  return (
    <>
      <header className="sticky top-0 z-40 backdrop-blur-xl border-b cs-header">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-3 flex items-center justify-between gap-3">
          {/* Left: Official Janamitra Logo + Tagline */}
          <button
            type="button"
            onClick={() => onNavigateHomeSection('story-home')}
            className="flex items-center gap-2.5 text-left rounded-xl focus-visible:outline-2 focus-visible:outline-cyan-400"
            aria-label="Janamitra Home"
          >
            <JanamitraLogo size={40} subtitle="Your Voice. Our Responsibility." />
          </button>

          {/* Right: Minimalist Utility Controls + Animated Hamburger Trigger */}
          <div className="flex items-center gap-2 sm:gap-2.5">
            <ThemeToggle compact />

            {/* Compact Language Selector */}
            <label
              className="hidden sm:inline-flex items-center gap-1.5 rounded-full border cs-border cs-surface-muted px-2.5 py-1.5 text-xs font-medium cs-text-muted focus-within:border-cyan-500/60 transition"
              title="Display & Intake Language"
            >
              <Globe className="w-3.5 h-3.5 cs-accent shrink-0" />
              <select
                aria-label="Select preferred language"
                value={language}
                onChange={(e) => onLanguageChange(e.target.value as LanguageCode)}
                className="bg-transparent cs-text text-xs font-semibold outline-none cursor-pointer pr-1"
              >
                {LANGUAGE_OPTIONS.map((opt) => (
                  <option key={opt.code} value={opt.code} className="bg-slate-900 text-slate-100">
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            {/* Active Session Badge & Quick Logout (no role workspace clutter) */}
            {user && (
              <div className="hidden md:flex items-center gap-2 pl-1">
                <span className="inline-flex items-center gap-1.5 rounded-full border cs-border cs-surface-muted px-3 py-1.5 text-xs font-semibold cs-text-muted">
                  <UserCheck className="w-3.5 h-3.5 cs-accent" />
                  <span className="cs-text max-w-[120px] truncate">{user.name}</span>
                  <span className="text-[10px] font-tech uppercase tracking-wider cs-accent">
                    {user.role}
                  </span>
                </span>
                <button
                  type="button"
                  onClick={onLogout}
                  className="text-xs font-semibold px-3 py-1.5 rounded-full border cs-border cs-surface-muted cs-text-muted hover:cs-text inline-flex items-center gap-1.5 transition"
                  aria-label="Sign out"
                >
                  <LogOut className="w-3.5 h-3.5" />
                  <span>Logout</span>
                </button>
              </div>
            )}

            {/* Animated Hamburger Menu Button */}
            <button
              type="button"
              onClick={() => setDrawerOpen((prev) => !prev)}
              aria-label={drawerOpen ? 'Close navigation menu' : 'Open navigation menu'}
              aria-expanded={drawerOpen}
              aria-controls="janamitra-nav-drawer"
              className="group relative inline-flex items-center gap-2.5 rounded-full border cs-border cs-surface-muted hover:border-cyan-500/50 pl-3.5 pr-3 py-2 text-xs font-display font-bold cs-text shadow-sm transition"
            >
              <span className="hidden sm:inline tracking-wide uppercase font-tech text-[11px] cs-text-muted group-hover:cs-text transition">
                {drawerOpen ? 'Close' : 'Menu'}
              </span>
              <span className="relative w-5 h-4 flex flex-col justify-between items-end" aria-hidden="true">
                <motion.span
                  animate={drawerOpen ? { rotate: 45, y: 7, width: '20px' } : { rotate: 0, y: 0, width: '20px' }}
                  transition={{ duration: 0.24, ease: [0.22, 1, 0.36, 1] }}
                  className="block h-[2px] rounded-full bg-current origin-center"
                />
                <motion.span
                  animate={drawerOpen ? { opacity: 0, x: 6 } : { opacity: 1, x: 0 }}
                  transition={{ duration: 0.18 }}
                  className="block h-[2px] w-3.5 rounded-full bg-cyan-500 dark:bg-cyan-400"
                />
                <motion.span
                  animate={drawerOpen ? { rotate: -45, y: -7, width: '20px' } : { rotate: 0, y: 0, width: '16px' }}
                  transition={{ duration: 0.24, ease: [0.22, 1, 0.36, 1] }}
                  className="block h-[2px] rounded-full bg-current origin-center"
                />
              </span>
            </button>
          </div>
        </div>
      </header>

      {/* Full-Height Animated Navigation Drawer */}
      <AnimatePresence>
        {drawerOpen && (
          <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Janamitra navigation menu">
            {/* Backdrop */}
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.22 }}
              onClick={() => setDrawerOpen(false)}
              className="fixed inset-0 bg-[#050811]/65 backdrop-blur-sm"
            />

            {/* Drawer Surface */}
            <motion.aside
              id="janamitra-nav-drawer"
              initial={{ x: '100%' }}
              animate={{ x: 0 }}
              exit={{ x: '100%' }}
              transition={{ duration: 0.34, ease: [0.22, 1, 0.36, 1] }}
              className="relative z-10 w-full sm:w-[460px] h-full cs-surface border-l cs-border shadow-2xl flex flex-col justify-between overflow-y-auto"
            >
              <div className="p-6 sm:p-7 space-y-7">
                {/* Brand Section */}
                <div className="flex items-start justify-between gap-4 pb-5 border-b cs-border">
                  <JanamitraLogo size={42} subtitle="Your Voice. Our Responsibility." />
                  <button
                    type="button"
                    onClick={() => setDrawerOpen(false)}
                    aria-label="Close navigation drawer"
                    className="p-2 rounded-full border cs-border cs-surface-muted cs-text-muted hover:cs-text hover:border-cyan-500/40 transition"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>

                {/* Signed-in Banner inside Drawer (helpful on mobile) */}
                {user && (
                  <div className="rounded-2xl border cs-border cs-surface-muted p-3.5 flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-[10px] font-tech uppercase tracking-widest cs-accent">
                        Active Session • {user.role}
                      </p>
                      <p className="text-sm font-display font-bold cs-text truncate">{user.name}</p>
                      <p className="text-[11px] cs-text-subtle truncate">{user.email}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setDrawerOpen(false);
                        onLogout();
                      }}
                      className="shrink-0 text-xs font-bold px-3 py-1.5 rounded-full border cs-border cs-card cs-text hover:border-red-400/50 inline-flex items-center gap-1 transition"
                    >
                      <LogOut className="w-3.5 h-3.5" /> Logout
                    </button>
                  </div>
                )}

                {/* Navigation Links */}
                <nav aria-label="Platform sections" className="space-y-1.5">
                  <p className="text-[10px] font-tech uppercase tracking-[0.2em] cs-text-subtle px-1 pb-1.5 flex items-center gap-1.5">
                    <Compass className="w-3.5 h-3.5 cs-accent" />
                    Navigation
                  </p>
                  <div className="grid grid-cols-1 gap-1">
                    {NAV_LINKS.map((item, idx) => (
                      <motion.button
                        key={item.sectionId}
                        type="button"
                        initial={{ opacity: 0, x: 14 }}
                        animate={{ opacity: 1, x: 0 }}
                        transition={{ duration: 0.24, delay: 0.04 + idx * 0.03 }}
                        onClick={() => handleSectionClick(item.sectionId)}
                        className="group w-full flex items-center justify-between px-3.5 py-2.5 rounded-2xl hover:cs-surface-muted border border-transparent hover:cs-border text-left transition"
                      >
                        <div className="flex items-baseline gap-3">
                          <span className="text-[10px] font-tech cs-text-subtle">
                            0{idx + 1}
                          </span>
                          <span className="font-display font-bold text-base cs-text group-hover:cs-accent transition-colors">
                            {item.label}
                          </span>
                        </div>
                        <span className="inline-flex items-center gap-1 text-[11px] font-tech uppercase tracking-wider cs-text-subtle group-hover:cs-text transition">
                          {item.meta}
                          <ChevronRight className="w-3.5 h-3.5 transition-transform group-hover:translate-x-0.5" />
                        </span>
                      </motion.button>
                    ))}
                  </div>
                </nav>

                {/* Workspace / Login Role Selection */}
                <div className="space-y-3">
                  <div className="flex items-center justify-between px-1">
                    <p className="text-[10px] font-tech uppercase tracking-[0.2em] cs-text-subtle flex items-center gap-1.5">
                      <Sparkles className="w-3.5 h-3.5 cs-accent" />
                      Workspace &amp; Portal Access
                    </p>
                    <span className="text-[10px] font-tech cs-text-subtle">RBAC Verified</span>
                  </div>

                  <div className="grid grid-cols-1 gap-2.5">
                    {ROLE_CARDS.map((card, idx) => {
                      const hasAccess = userCanAccessRole(user, card.key);
                      const isCurrentView = view === card.key;
                      return (
                        <motion.button
                          key={card.key}
                          type="button"
                          initial={{ opacity: 0, y: 10 }}
                          animate={{ opacity: 1, y: 0 }}
                          transition={{ duration: 0.26, delay: 0.14 + idx * 0.04 }}
                          onClick={() => handleRoleClick(card.key)}
                          className={`group w-full text-left rounded-2xl border p-3.5 transition flex items-start gap-3.5 ${
                            isCurrentView
                              ? 'border-cyan-500/60 cs-surface-muted shadow-sm'
                              : 'cs-border cs-card hover:border-cyan-500/45'
                          }`}
                        >
                          <div
                            className={`w-10 h-10 rounded-xl border flex items-center justify-center shrink-0 ${card.accentBg}`}
                          >
                            <card.icon className={`w-5 h-5 ${card.accentText}`} />
                          </div>
                          <div className="min-w-0 flex-1 space-y-0.5">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-display font-bold text-sm cs-text group-hover:cs-accent transition-colors">
                                {card.title}
                              </span>
                              <span className="inline-flex items-center gap-1 text-[10px] font-tech uppercase tracking-wider px-2 py-0.5 rounded-full cs-surface-muted border cs-border cs-text-subtle">
                                {hasAccess ? (
                                  <>
                                    <ShieldCheck className="w-3 h-3 text-teal-500" />
                                    {isCurrentView ? 'Active' : 'Enter'}
                                  </>
                                ) : (
                                  'Sign In'
                                )}
                              </span>
                            </div>
                            <p className="text-[11px] font-semibold cs-accent">{card.subtitle}</p>
                            <p className="text-xs cs-text-muted leading-snug">{card.description}</p>
                          </div>
                        </motion.button>
                      );
                    })}
                  </div>
                </div>
              </div>

              {/* Drawer Footer Controls */}
              <div className="p-5 sm:p-6 border-t cs-border cs-surface-subtle space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="space-y-1">
                    <span className="block text-[10px] font-tech uppercase tracking-widest cs-text-subtle">
                      Appearance
                    </span>
                    <ThemeToggle />
                  </div>

                  <div className="space-y-1">
                    <span className="block text-[10px] font-tech uppercase tracking-widest cs-text-subtle">
                      Language
                    </span>
                    <label className="inline-flex items-center gap-1.5 rounded-full border cs-border cs-surface px-3 py-1.5 text-xs font-semibold cs-text">
                      <Globe className="w-3.5 h-3.5 cs-accent" />
                      <select
                        aria-label="Select interface language"
                        value={language}
                        onChange={(e) => onLanguageChange(e.target.value as LanguageCode)}
                        className="bg-transparent outline-none cursor-pointer"
                      >
                        {LANGUAGE_OPTIONS.map((opt) => (
                          <option key={opt.code} value={opt.code} className="bg-slate-900 text-slate-100">
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-3 pt-1">
                  <p className="text-[11px] cs-text-subtle">
                    Janamitra • Smart Civic Intelligence
                  </p>
                  <button
                    type="button"
                    onClick={() => setDrawerOpen(false)}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full border cs-border cs-card text-xs font-display font-bold cs-text hover:border-cyan-500/45 transition"
                  >
                    <X className="w-3.5 h-3.5" /> Close Menu
                  </button>
                </div>
              </div>
            </motion.aside>
          </div>
        )}
      </AnimatePresence>
    </>
  );
}
