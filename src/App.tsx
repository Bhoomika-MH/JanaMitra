import { useEffect, useState } from 'react';
import {
  ShieldCheck,
  MapPin,
  Users,
  Building2,
  Settings,
  LogIn,
  ChevronRight,
  Globe,
  Mic,
  GitMerge,
  Gauge,
  BookOpen,
  CheckCircle2,
  LogOut,
  X,
  Clock,
  Smartphone,
  Sparkles,
  AlertCircle,
} from 'lucide-react';
import CitizenApp from './pages/CitizenApp';
import AuthorityDashboard from './pages/AuthorityDashboard';
import AdminDashboard from './pages/AdminDashboard';
import FieldOfficerApp from './pages/FieldOfficerApp';
import ThemeToggle from './components/ThemeToggle';
import {
  apiFetch,
  apiUrl,
  AuthUser,
  clearSession,
  getStoredUser,
  saveSession,
  WARDS,
} from './lib/api';

type View = 'home' | 'citizen' | 'authority' | 'field' | 'admin';

interface DemoDirectoryResponse {
  enabled: boolean;
  env?: string;
  note?: string;
  default_password?: string;
  accounts: { label: string; email: string; role: string; ward?: string }[];
}

interface PublicStatsSummary {
  total: number;
  incidents: number;
  resolved: number;
  liveRecords: number;
  demoRecords: number;
}

export default function App() {
  const [user, setUser] = useState<AuthUser | null>(() => getStoredUser());
  const [view, setView] = useState<View>(() => {
    const u = getStoredUser();
    if (!u) return 'home';
    if (u.role === 'admin') return 'admin';
    if (u.role === 'officer' || u.role === 'supervisor') return 'authority';
    return 'citizen';
  });

  const [publicStats, setPublicStats] = useState<PublicStatsSummary | null>(null);
  const [demoConfig, setDemoConfig] = useState<DemoDirectoryResponse | null>(null);
  const [showAuthModal, setShowAuthModal] = useState(false);
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [ward, setWard] = useState(WARDS[0]);
  const [authErr, setAuthErr] = useState('');
  const [authBusy, setAuthBusy] = useState(false);

  useEffect(() => {
    let active = true;
    fetch(apiUrl('/api/auth/demo-accounts'))
      .then((r) => (r.ok ? r.json() : null))
      .then((d: DemoDirectoryResponse | null) => {
        if (active && d && typeof d.enabled === 'boolean') {
          setDemoConfig(d);
        }
      })
      .catch(() => {
        // non-fatal if demo directory disabled
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    fetch(apiUrl('/api/stats'))
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (active && d && typeof d.total === 'number') {
          setPublicStats({
            total: d.total,
            incidents: d.incidents,
            resolved: d.resolved,
            liveRecords: d.liveRecords ?? 0,
            demoRecords: d.demoRecords ?? 0,
          });
        }
      })
      .catch(() => {
        // optional stats banner
      });
    return () => {
      active = false;
    };
  }, [view]);

  const routeForRole = (u: AuthUser): View => {
    if (u.role === 'admin') return 'admin';
    if (u.role === 'officer' || u.role === 'supervisor') return 'authority';
    return 'citizen';
  };

  const handleLogin = async (loginEmail = email, loginPassword = password) => {
    setAuthBusy(true);
    setAuthErr('');
    try {
      const res = await apiFetch<{ access_token: string; user: AuthUser }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email: loginEmail, password: loginPassword }),
      });
      saveSession(res.access_token, res.user);
      setUser(res.user);
      setShowAuthModal(false);
      setView(routeForRole(res.user));
    } catch (e) {
      setAuthErr(e instanceof Error ? e.message : 'Sign-in failed');
    } finally {
      setAuthBusy(false);
    }
  };

  const handleRegister = async () => {
    if (!name.trim() || !email.trim() || password.length < 6) {
      setAuthErr('Name, valid email, and password (6+ characters) are required.');
      return;
    }
    setAuthBusy(true);
    setAuthErr('');
    try {
      const res = await apiFetch<{ access_token: string; user: AuthUser }>('/api/auth/register', {
        method: 'POST',
        body: JSON.stringify({ name, email, password, ward }),
      });
      saveSession(res.access_token, res.user);
      setUser(res.user);
      setShowAuthModal(false);
      setView('citizen');
    } catch (e) {
      setAuthErr(e instanceof Error ? e.message : 'Registration failed');
    } finally {
      setAuthBusy(false);
    }
  };

  const logout = () => {
    clearSession();
    setUser(null);
    setView('home');
  };

  const openWorkspace = (target: View) => {
    if (target === 'home') {
      setView('home');
      return;
    }
    if (!user) {
      if (demoConfig?.enabled) {
        const defaultEmail =
          target === 'admin'
            ? 'admin@civicsense.in'
            : target === 'authority' || target === 'field'
              ? 'officer@bbmp.gov.in'
              : 'demo@civicsense.in';
        setEmail(defaultEmail);
        setPassword(demoConfig.default_password || '');
      } else {
        setEmail('');
        setPassword('');
      }
      setAuthErr('');
      setShowAuthModal(true);
      return;
    }
    if (target === 'admin' && user.role !== 'admin') {
      setAuthErr('Administrator credentials required for Admin Console.');
      setEmail('');
      setPassword('');
      setShowAuthModal(true);
      return;
    }
    if ((target === 'authority' || target === 'field') && !['officer', 'supervisor', 'admin'].includes(user.role)) {
      setAuthErr('Officer or Supervisor credentials required for Authority & Field workspaces.');
      setEmail('');
      setPassword('');
      setShowAuthModal(true);
      return;
    }
    setView(target);
  };

  const navItems: [View, string][] = [
    ['home', 'Home'],
    ['citizen', 'Citizen App'],
    ...(user && ['officer', 'supervisor', 'admin'].includes(user.role)
      ? ([
          ['authority', 'Authority'],
          ['field', 'Field App'],
        ] as [View, string][])
      : !user
        ? ([
            ['authority', 'Authority'],
            ['field', 'Field App'],
          ] as [View, string][])
        : []),
    ...(user?.role === 'admin' || !user ? ([['admin', 'Admin']] as [View, string][]) : []),
  ];

  return (
    <div className="min-h-screen cs-bg flex flex-col">
      <header className="sticky top-0 z-40 backdrop-blur-xl border-b cs-header">
        <div className="max-w-7xl mx-auto px-4 py-3 flex items-center justify-between gap-3">
          <button
            onClick={() => setView('home')}
            className="flex items-center gap-2.5 text-left rounded-xl focus-visible:outline-2"
          >
            <div className="w-10 h-10 rounded-2xl bg-gradient-to-br from-[#2563EB] to-[#06B6D4] flex items-center justify-center font-black text-white text-lg shadow-md">
              CS
            </div>
            <div>
              <p className="font-black leading-none tracking-tight cs-text">
                CivicSense <span className="cs-accent">AI</span>
              </p>
              <p className="text-[10px] cs-text-subtle font-semibold tracking-widest">
                CIVIC INTELLIGENCE PLATFORM • BENGALURU
              </p>
            </div>
          </button>

          <nav
            aria-label="Primary workspace navigation"
            className="hidden lg:flex rounded-full p-1 border cs-border cs-surface-muted"
          >
            {navItems.map(([v, l]) => (
              <button
                key={v}
                onClick={() => openWorkspace(v)}
                className={`px-4 py-2 rounded-full text-sm font-bold transition ${
                  view === v ? 'bg-[#2563EB] text-white shadow-sm' : 'cs-text-muted hover:opacity-80'
                }`}
              >
                {l}
              </button>
            ))}
          </nav>

          <div className="flex items-center gap-2">
            <ThemeToggle compact />
            {user ? (
              <>
                <span className="hidden sm:block text-xs font-semibold cs-text-muted">
                  {user.name} •{' '}
                  <span className="cs-accent uppercase font-bold">{user.role}</span>
                </span>
                <button
                  onClick={logout}
                  className="text-xs font-bold px-3.5 py-2 rounded-full border cs-border cs-surface-muted cs-text flex items-center gap-1 hover:opacity-90"
                >
                  <LogOut className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">Logout</span>
                </button>
              </>
            ) : (
              <button
                onClick={() => {
                  setAuthErr('');
                  setShowAuthModal(true);
                }}
                className="bg-[#2563EB] hover:bg-blue-700 text-white text-sm font-black px-4 py-2 rounded-full flex items-center gap-1.5 shadow-sm"
              >
                <LogIn className="w-4 h-4" /> Sign In
              </button>
            )}
          </div>
        </div>

        {/* Responsive Mobile/Tablet Nav */}
        <div className="lg:hidden flex gap-1.5 px-4 pb-3 overflow-x-auto">
          {navItems.map(([v, l]) => (
            <button
              key={v}
              onClick={() => openWorkspace(v)}
              className={`px-3 py-1.5 rounded-full text-xs font-bold whitespace-nowrap border ${
                view === v
                  ? 'bg-[#2563EB] text-white border-[#2563EB]'
                  : 'cs-surface-muted cs-border cs-text-muted'
              }`}
            >
              {l}
            </button>
          ))}
        </div>
      </header>

      {/* JWT AUTH MODAL */}
      {showAuthModal && (
        <div
          className="fixed inset-0 bg-black/60 backdrop-blur-sm z-50 flex items-center justify-center p-4"
          onClick={() => setShowAuthModal(false)}
          role="dialog"
          aria-modal="true"
          aria-label="Sign in to CivicSense AI"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="cs-card border rounded-3xl p-6 w-full max-w-md space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h3 className="font-black text-xl cs-text">CivicSense AI Sign In</h3>
              <button
                onClick={() => setShowAuthModal(false)}
                aria-label="Close sign in"
                className="p-1 rounded-lg cs-text-muted hover:opacity-80"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="grid grid-cols-2 gap-1 cs-surface-muted p-1 rounded-xl border cs-border text-xs font-bold">
              <button
                onClick={() => {
                  setAuthMode('login');
                  setAuthErr('');
                }}
                className={`py-2 rounded-lg ${authMode === 'login' ? 'bg-[#2563EB] text-white' : 'cs-text-muted'}`}
              >
                Sign In
              </button>
              <button
                onClick={() => {
                  setAuthMode('register');
                  setAuthErr('');
                }}
                className={`py-2 rounded-lg ${authMode === 'register' ? 'bg-[#2563EB] text-white' : 'cs-text-muted'}`}
              >
                Citizen Register
              </button>
            </div>

            {authErr && (
              <p className="text-xs text-red-600 dark:text-red-300 bg-red-500/10 border border-red-500/30 rounded-xl p-2.5 flex items-center gap-1.5">
                <AlertCircle className="w-4 h-4 shrink-0" />
                {authErr}
              </p>
            )}

            <div className="space-y-2.5 text-sm">
              {authMode === 'register' && (
                <>
                  <label className="block">
                    <span className="text-[11px] font-bold cs-text-subtle">FULL NAME</span>
                    <input
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Full Name"
                      className="mt-1 w-full cs-input border rounded-xl px-4 py-2.5"
                    />
                  </label>
                  <label className="block">
                    <span className="text-[11px] font-bold cs-text-subtle">HOME WARD</span>
                    <select
                      value={ward}
                      onChange={(e) => setWard(e.target.value)}
                      className="mt-1 w-full cs-input border rounded-xl px-3 py-2.5 text-xs"
                    >
                      {WARDS.map((w) => (
                        <option key={w}>{w}</option>
                      ))}
                    </select>
                  </label>
                </>
              )}
              <label className="block">
                <span className="text-[11px] font-bold cs-text-subtle">EMAIL</span>
                <input
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="Email"
                  type="email"
                  className="mt-1 w-full cs-input border rounded-xl px-4 py-2.5"
                />
              </label>
              <label className="block">
                <span className="text-[11px] font-bold cs-text-subtle">PASSWORD</span>
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      if (authMode === 'login') void handleLogin();
                      else void handleRegister();
                    }
                  }}
                  placeholder="Password"
                  className="mt-1 w-full cs-input border rounded-xl px-4 py-2.5"
                />
              </label>
              <button
                disabled={authBusy}
                onClick={() => (authMode === 'login' ? void handleLogin() : void handleRegister())}
                className="w-full bg-[#2563EB] hover:bg-blue-700 text-white font-black py-3 rounded-xl disabled:opacity-50"
              >
                {authBusy ? 'Authenticating…' : authMode === 'login' ? 'Sign In →' : 'Create Citizen Account →'}
              </button>
            </div>

            {authMode === 'login' && demoConfig?.enabled && demoConfig.accounts.length > 0 && (
              <div className="pt-3 border-t cs-border space-y-2">
                <p className="text-[11px] cs-text-subtle font-semibold">
                  Hackathon Demo Mode ({demoConfig.env || 'dev'}) •{' '}
                  {demoConfig.default_password && (
                    <>
                      password: <code className="cs-accent font-bold">{demoConfig.default_password}</code>
                    </>
                  )}
                </p>
                <div className="grid grid-cols-2 gap-1.5">
                  {demoConfig.accounts.slice(0, 6).map((dc) => (
                    <button
                      key={dc.email}
                      type="button"
                      onClick={() => void handleLogin(dc.email, demoConfig.default_password || '')}
                      className="text-left cs-surface-muted hover:opacity-90 border cs-border rounded-xl px-3 py-2 text-[11px]"
                    >
                      <p className="font-bold cs-text truncate">{dc.label}</p>
                      <p className="cs-text-subtle truncate">{dc.email}</p>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      <main className="max-w-7xl w-full mx-auto px-4 py-6 flex-1 space-y-8">
        {view === 'home' && (
          <div className="space-y-8">
            {/* Hero Section */}
            <section className="relative rounded-[28px] overflow-hidden border cs-border min-h-[420px] flex items-end shadow-lg">
              <img
                src="/images/hero-city.jpg"
                alt="Bengaluru urban civic infrastructure"
                className="absolute inset-0 w-full h-full object-cover"
              />
              <div className="absolute inset-0 bg-gradient-to-t from-slate-950 via-slate-950/75 to-slate-950/25" />
              <div className="relative p-6 md:p-10 max-w-3xl text-white">
                <span className="inline-flex items-center gap-1.5 bg-[#06B6D4] text-slate-950 text-[11px] font-black px-3 py-1 rounded-full tracking-wide">
                  <Sparkles className="w-3.5 h-3.5" /> CIVICSENSE AI • MULTILINGUAL CIVIC OPERATIONS
                </span>
                <h1 className="font-display text-3xl sm:text-5xl font-black leading-[1.02] mt-4">
                  One report can be noise.
                  <br />
                  <span className="text-[#38BDF8]">Collective intelligence drives action.</span>
                </h1>
                <p className="text-slate-200 mt-4 text-sm sm:text-base leading-relaxed">
                  Citizens report potholes, flooding, garbage, and outages by voice, photo, and GPS in 5 languages.
                  CivicSense AI consolidates duplicate reports into single incidents, enforces SLA deadlines with automatic
                  escalations, empowers field officers offline, and verifies repairs with human oversight.
                </p>
                <div className="flex flex-wrap gap-3 mt-6">
                  <button
                    onClick={() => openWorkspace('citizen')}
                    className="bg-[#2563EB] hover:bg-blue-700 text-white font-black px-6 py-3 rounded-full flex items-center gap-2 shadow-md"
                  >
                    Open Citizen App <ChevronRight className="w-4 h-4" />
                  </button>
                  {(!user || ['officer', 'supervisor', 'admin'].includes(user.role)) && (
                    <>
                      <button
                        onClick={() => openWorkspace('authority')}
                        className="bg-white/15 hover:bg-white/25 backdrop-blur border border-white/30 text-white font-bold px-5 py-3 rounded-full"
                      >
                        Authority Command Centre
                      </button>
                      <button
                        onClick={() => openWorkspace('field')}
                        className="bg-white/15 hover:bg-white/25 backdrop-blur border border-white/30 text-white font-bold px-5 py-3 rounded-full inline-flex items-center gap-1.5"
                      >
                        <Smartphone className="w-4 h-4" /> Field Officer App
                      </button>
                    </>
                  )}
                </div>
              </div>
            </section>

            {/* Verified Live Database Metrics */}
            <section aria-label="Platform database summary" className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <div className="cs-card border rounded-2xl p-4">
                <p className="text-2xl font-black text-[#2563EB]">{publicStats ? publicStats.total : '—'}</p>
                <p className="text-xs font-semibold cs-text-muted mt-1">Database Complaints</p>
                <p className="text-[10px] cs-text-subtle mt-0.5">
                  {publicStats ? `${publicStats.liveRecords} live • ${publicStats.demoRecords} synthetic demo` : 'Loading live DB count…'}
                </p>
              </div>
              <div className="cs-card border rounded-2xl p-4">
                <p className="text-2xl font-black cs-accent">{publicStats ? publicStats.incidents : '—'}</p>
                <p className="text-xs font-semibold cs-text-muted mt-1">Consolidated Incidents</p>
                <p className="text-[10px] cs-text-subtle mt-0.5">Clustered via semantic + geo matching</p>
              </div>
              <div className="cs-card border rounded-2xl p-4">
                <p className="text-2xl font-black text-[#10B981]">{publicStats ? publicStats.resolved : '—'}</p>
                <p className="text-xs font-semibold cs-text-muted mt-1">Resolved Records</p>
                <p className="text-[10px] cs-text-subtle mt-0.5">Verified via citizen/supervisor review</p>
              </div>
              <div className="cs-card border rounded-2xl p-4">
                <p className="text-2xl font-black text-[#F59E0B]">5 Languages</p>
                <p className="text-xs font-semibold cs-text-muted mt-1">EN • ಕನ್ನಡ • हिन्दी • தமிழ் • తెలుగు</p>
                <p className="text-[10px] cs-text-subtle mt-0.5">Original preserved, translation editable</p>
              </div>
            </section>

            {/* How CivicSense AI Works */}
            <section className="space-y-4">
              <div>
                <h2 className="font-display text-2xl font-black cs-text">How CivicSense AI Works</h2>
                <p className="text-sm cs-text-muted">
                  End-to-end transparent workflow from citizen submission to verified infrastructure repair.
                </p>
              </div>
              <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
                {[
                  {
                    step: '01',
                    title: 'Multimodal Capture',
                    desc: 'Citizens submit text, voice, photos, and GPS in 5 languages and edit AI summaries before filing.',
                  },
                  {
                    step: '02',
                    title: 'Collective Clustering',
                    desc: '384-d embeddings + geospatial proximity group duplicate reports; uncertain matches go to human review.',
                  },
                  {
                    step: '03',
                    title: 'SLA & Field Dispatch',
                    desc: 'Business-calendar SLAs trigger 3-level escalations while field officers work online or offline.',
                  },
                  {
                    step: '04',
                    title: 'AI + Human Verification',
                    desc: 'Before/after visual diffing checks repair evidence, while citizens and supervisors approve closure.',
                  },
                ].map((item) => (
                  <div key={item.step} className="cs-card border rounded-2xl p-5 space-y-2">
                    <span className="inline-block font-mono text-xs font-black px-2.5 py-1 rounded-full bg-[#2563EB]/10 text-[#2563EB]">
                      STEP {item.step}
                    </span>
                    <h3 className="font-bold text-base cs-text">{item.title}</h3>
                    <p className="text-xs cs-text-muted leading-relaxed">{item.desc}</p>
                  </div>
                ))}
              </div>
            </section>

            {/* Core Capabilities */}
            <section className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
              {[
                {
                  icon: GitMerge,
                  t: 'Collective Complaint Intelligence',
                  d: 'Fuses semantic similarity, geodesic proximity, category, time & context with approve/reject/merge/separate officer controls.',
                  c: 'text-[#10B981] bg-[#10B981]/10',
                },
                {
                  icon: Mic,
                  t: 'Real-Time Citizen Tracking',
                  d: 'Unique CS-2026 tracking IDs, 8-stage visual timelines, WebSocket/SSE live updates, notifications, and reopening controls.',
                  c: 'text-[#2563EB] bg-[#2563EB]/10',
                },
                {
                  icon: Clock,
                  t: 'SLA & 3-Level Escalation',
                  d: 'Configurable response & resolution targets with working calendars, delay notices, and Officer → Supervisor → Admin alerts.',
                  c: 'text-[#F59E0B] bg-[#F59E0B]/10',
                },
                {
                  icon: Smartphone,
                  t: 'Field Officer Mobile App',
                  d: 'Mobile task queue, map navigation, GPS check-in, photo uploads, local drafts, and conflict-safe offline sync.',
                  c: 'text-[#06B6D4] bg-[#06B6D4]/10',
                },
                {
                  icon: ShieldCheck,
                  t: 'AI Resolution Verification',
                  d: 'Compares original vs repair photos, surfaces confidence & limitations, and enforces mandatory human verification.',
                  c: 'text-[#10B981] bg-[#10B981]/10',
                },
                {
                  icon: BookOpen,
                  t: 'RAG Authority Copilot & Digital Twin',
                  d: 'Permission-scoped Copilot with verified policy citations, predictive ML forecasts, and ward infrastructure health twins.',
                  c: 'text-[#2563EB] bg-[#2563EB]/10',
                },
              ].map((f, i) => (
                <div key={i} className="cs-card border rounded-2xl p-5">
                  <div className={`w-10 h-10 rounded-xl flex items-center justify-center ${f.c}`}>
                    <f.icon className="w-5 h-5" />
                  </div>
                  <h3 className="font-bold mt-3 cs-text">{f.t}</h3>
                  <p className="text-xs cs-text-muted leading-relaxed mt-1">{f.d}</p>
                </div>
              ))}
            </section>

            {/* Role Workspaces & Demonstration Guide */}
            <section className="grid md:grid-cols-2 lg:grid-cols-4 gap-4">
              {[
                {
                  icon: Users,
                  t: 'Citizen Portal',
                  d: '3-step guided complaint filing, live CS-2026 tracking timeline, and evidence verification.',
                  v: 'citizen' as View,
                  btn: 'Open Citizen App',
                },
                {
                  icon: Building2,
                  t: 'Authority Command',
                  d: 'Collective matching review, SLA monitor, AI verification queue, Digital Twin & Copilot.',
                  v: 'authority' as View,
                  btn: 'Open Authority',
                },
                {
                  icon: MapPin,
                  t: 'Field Officer App',
                  d: 'Mobile-first task queue, route navigation, inspection checklists, and offline queue sync.',
                  v: 'field' as View,
                  btn: 'Open Field App',
                },
                {
                  icon: Settings,
                  t: 'Admin Console',
                  d: 'RBAC users, SLA calendars, AI thresholds, knowledge base, audit logs & DB backups.',
                  v: 'admin' as View,
                  btn: 'Open Admin',
                },
              ].map((c) => (
                <div key={c.v} className="cs-card border rounded-2xl p-5 flex flex-col justify-between gap-4">
                  <div>
                    <c.icon className="w-6 h-6 text-[#2563EB]" />
                    <h3 className="font-black text-base mt-2 cs-text">{c.t}</h3>
                    <p className="text-xs cs-text-muted mt-1 leading-relaxed">{c.d}</p>
                  </div>
                  <button
                    onClick={() => openWorkspace(c.v)}
                    className="bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-black px-4 py-2.5 rounded-full w-fit"
                  >
                    {c.btn} →
                  </button>
                </div>
              ))}
            </section>

            {/* Prototype Disclaimer */}
            <section className="cs-card border rounded-2xl p-5 flex flex-wrap gap-4 items-center justify-between">
              <div className="flex gap-2.5 items-center text-xs cs-text-muted">
                <Globe className="w-5 h-5 text-[#2563EB] shrink-0" />
                <span>
                  <b className="cs-text">Prototype Notice:</b> CivicSense AI is a civic intelligence demonstration platform.
                  Seeded ward records and demo accounts are synthetic; AI scores are advisory and require human verification.
                </span>
              </div>
              <div className="flex flex-wrap gap-4 text-xs cs-text-muted">
                {['RBAC Enforced', 'Human-in-the-loop', 'Audit Logged'].map((t) => (
                  <span key={t} className="flex items-center gap-1">
                    <CheckCircle2 className="w-3.5 h-3.5 text-[#10B981]" />
                    {t}
                  </span>
                ))}
              </div>
            </section>
          </div>
        )}

        {view === 'citizen' && user && <CitizenApp user={user} />}
        {view === 'authority' && user && (
          <AuthorityDashboard user={user} onOpenFieldApp={() => setView('field')} />
        )}
        {view === 'field' && user && <FieldOfficerApp user={user} />}
        {view === 'admin' && user && <AdminDashboard />}
      </main>

      <footer className="border-t cs-border py-6 mt-auto cs-surface-subtle">
        <div className="max-w-7xl mx-auto px-4 flex flex-wrap justify-between gap-2 text-xs cs-text-subtle">
          <span>
            © 2026 CivicSense AI — Civic Operations &amp; Intelligence Platform (Prototype).
          </span>
          <span className="inline-flex items-center gap-2">
            <Gauge className="w-3.5 h-3.5" />
            React + TypeScript + Leaflet + Recharts • FastAPI + PostgreSQL/PostGIS/pgvector schema
          </span>
        </div>
      </footer>
    </div>
  );
}
