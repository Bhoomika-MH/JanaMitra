import { useEffect, useState } from 'react';
import { AnimatePresence, MotionConfig, motion } from 'framer-motion';
import { Gauge } from 'lucide-react';
import CitizenApp from './pages/CitizenApp';
import AuthorityDashboard from './pages/AuthorityDashboard';
import AdminDashboard from './pages/AdminDashboard';
import FieldOfficerApp from './pages/FieldOfficerApp';
import JanamitraLogo from './components/JanamitraLogo';
import HeaderNavDrawer, {
  LanguageCode,
  PortalRoleKey,
} from './components/HeaderNavDrawer';
import AuthPortalModal from './components/AuthPortalModal';
import LandingPage, {
  PublicStatsSummary,
  WorkspaceView,
} from './components/LandingPage';
import {
  apiFetch,
  apiUrl,
  AuthUser,
  clearSession,
  getStoredUser,
  saveSession,
} from './lib/api';

type View = WorkspaceView;

const LANG_STORAGE_KEY = 'jm_lang';

function getInitialLanguage(): LanguageCode {
  try {
    const saved = localStorage.getItem(LANG_STORAGE_KEY);
    if (saved === 'en' || saved === 'kn' || saved === 'hi' || saved === 'ta' || saved === 'te') {
      return saved;
    }
  } catch {
    // ignore storage errors
  }
  return 'en';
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

  const [language, setLanguage] = useState<LanguageCode>(() => getInitialLanguage());
  const [publicStats, setPublicStats] = useState<PublicStatsSummary | null>(null);
  const [showAuthModal, setShowAuthModal] = useState(false);
  const [authRole, setAuthRole] = useState<PortalRoleKey>('citizen');
  const [authErr, setAuthErr] = useState('');
  const [authBusy, setAuthBusy] = useState(false);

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
        // optional live stats banner
      });
    return () => {
      active = false;
    };
  }, [view]);

  const handleLanguageChange = (nextLang: LanguageCode) => {
    setLanguage(nextLang);
    try {
      localStorage.setItem(LANG_STORAGE_KEY, nextLang);
    } catch {
      // ignore storage errors
    }
  };

  const defaultRouteForUser = (u: AuthUser): View => {
    if (u.role === 'admin') return 'admin';
    if (u.role === 'officer' || u.role === 'supervisor') return 'authority';
    return 'citizen';
  };

  const resolveAuthorizedView = (u: AuthUser, requested: PortalRoleKey): View | null => {
    if (requested === 'citizen') return 'citizen';
    if (requested === 'authority' || requested === 'field') {
      return ['officer', 'supervisor', 'admin'].includes(u.role) ? requested : null;
    }
    if (requested === 'admin') {
      return u.role === 'admin' ? 'admin' : null;
    }
    return defaultRouteForUser(u);
  };

  const handleLogin = async (
    loginEmail: string,
    loginPassword: string,
    targetRole: PortalRoleKey,
  ) => {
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
      const nextView = resolveAuthorizedView(res.user, targetRole) ?? defaultRouteForUser(res.user);
      setView(nextView);
    } catch (e) {
      setAuthErr(e instanceof Error ? e.message : 'Sign-in failed');
    } finally {
      setAuthBusy(false);
    }
  };

  const handleRegisterCitizen = async (payload: {
    name: string;
    ward: string;
    email: string;
    password: string;
  }) => {
    setAuthBusy(true);
    setAuthErr('');
    try {
      const res = await apiFetch<{ access_token: string; user: AuthUser }>('/api/auth/register', {
        method: 'POST',
        body: JSON.stringify(payload),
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
    const roleKey: PortalRoleKey = target;
    if (!user) {
      setAuthRole(roleKey);
      setAuthErr('');
      setShowAuthModal(true);
      return;
    }
    const allowed = resolveAuthorizedView(user, roleKey);
    if (!allowed) {
      setAuthRole(roleKey);
      setAuthErr(
        roleKey === 'admin'
          ? 'Administrator credentials required for Admin Console.'
          : 'Officer or Supervisor credentials required for Authority & Field workspaces.',
      );
      setShowAuthModal(true);
      return;
    }
    setView(allowed);
  };

  const handleNavigateHomeSection = (sectionId: string) => {
    const scrollToTarget = () => {
      if (sectionId === 'story-home') {
        window.scrollTo({ top: 0, behavior: 'smooth' });
        return;
      }
      const element = document.getElementById(sectionId);
      if (element) {
        element.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    };

    if (view !== 'home') {
      setView('home');
      window.setTimeout(scrollToTarget, 260);
    } else {
      scrollToTarget();
    }
  };

  return (
    <MotionConfig reducedMotion="user">
      <div className="min-h-screen cs-bg flex flex-col">
        <HeaderNavDrawer
          user={user}
          view={view}
          language={language}
          onLanguageChange={handleLanguageChange}
          onNavigateHomeSection={handleNavigateHomeSection}
          onSelectRolePortal={(roleKey) => openWorkspace(roleKey)}
          onLogout={logout}
        />

        <AuthPortalModal
          open={showAuthModal}
          initialRole={authRole}
          errorMessage={authErr}
          busy={authBusy}
          onClose={() => setShowAuthModal(false)}
          onClearError={() => setAuthErr('')}
          onLogin={handleLogin}
          onRegisterCitizen={handleRegisterCitizen}
        />

        <main className="max-w-7xl w-full mx-auto px-4 py-6 flex-1 space-y-8">
          <AnimatePresence mode="wait">
            <motion.div
              key={view}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
            >
              {view === 'home' && (
                <LandingPage user={user} publicStats={publicStats} onOpenWorkspace={openWorkspace} />
              )}
              {view === 'citizen' && user && <CitizenApp user={user} />}
              {view === 'authority' && user && (
                <AuthorityDashboard user={user} onOpenFieldApp={() => setView('field')} />
              )}
              {view === 'field' && user && <FieldOfficerApp user={user} />}
              {view === 'admin' && user && <AdminDashboard />}
            </motion.div>
          </AnimatePresence>
        </main>

        <footer className="border-t cs-border py-6 mt-auto cs-surface-subtle">
          <div className="max-w-7xl mx-auto px-4 flex flex-wrap items-center justify-between gap-3 text-xs cs-text-subtle">
            <span className="inline-flex items-center gap-2.5">
              <JanamitraLogo size={24} showWordmark={false} />
              <span>© 2026 Janamitra — Your Voice. Our Responsibility.</span>
            </span>
            <span className="inline-flex items-center gap-2">
              <Gauge className="w-3.5 h-3.5" />
              React + TypeScript + Leaflet + Recharts • FastAPI + PostgreSQL/PostGIS/pgvector schema
            </span>
          </div>
        </footer>
      </div>
    </MotionConfig>
  );
}
