import { FormEvent, useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlertCircle,
  ArrowRight,
  Building2,
  CheckCircle2,
  Eye,
  EyeOff,
  HelpCircle,
  Lock,
  Mail,
  MapPin,
  Settings,
  ShieldCheck,
  User,
  Users,
  X,
} from 'lucide-react';
import JanamitraLogo from './JanamitraLogo';
import type { PortalRoleKey } from './HeaderNavDrawer';
import { WARDS } from '../lib/api';

interface AuthPortalModalProps {
  open: boolean;
  initialRole: PortalRoleKey;
  errorMessage: string;
  busy: boolean;
  onClose: () => void;
  onClearError: () => void;
  onLogin: (email: string, password: string, targetRole: PortalRoleKey) => Promise<void>;
  onRegisterCitizen: (payload: {
    name: string;
    ward: string;
    email: string;
    password: string;
  }) => Promise<void>;
}

const REMEMBER_EMAIL_KEY = 'jm_remember_email';

interface RoleVisualConfig {
  key: PortalRoleKey;
  pillLabel: string;
  heading: string;
  registerHeading?: string;
  subheading: string;
  badge: string;
  imageSrc: string;
  imageAlt: string;
  highlights: string[];
  icon: typeof Users;
}

const ROLE_CONFIGS: Record<PortalRoleKey, RoleVisualConfig> = {
  citizen: {
    key: 'citizen',
    pillLabel: 'Citizen',
    heading: 'Welcome Back, Citizen.',
    registerHeading: 'Join Janamitra.',
    subheading:
      'Submit civic concerns with AI language assistance, track cluster resolution timelines, and verify repairs in your ward.',
    badge: 'Citizen Portal',
    imageSrc: '/images/citizen-voice.webp',
    imageAlt: 'Citizen reporting an urban infrastructure issue on a smart city street',
    highlights: [
      'Multilingual complaint reporting across 5 Indian languages',
      'Real-time tracking ID & transparent status updates',
      'Strict citizen privacy isolation on every submission',
    ],
    icon: Users,
  },
  authority: {
    key: 'authority',
    pillLabel: 'Authority',
    heading: 'Authority Workspace.',
    subheading:
      'Review collective complaint intelligence, coordinate department SLAs, run What-If staffing simulations, and verify final closures.',
    badge: 'Authority Command',
    imageSrc: '/images/smart-command.webp',
    imageAlt: 'Smart city civic operations skyline and connected transit hub',
    highlights: [
      'AI-assisted cluster review with mandatory officer approval',
      'Ward-scoped Digital Twin & Impact Simulation analytics',
      'Verified supervisor closure workflow with audit trail',
    ],
    icon: Building2,
  },
  field: {
    key: 'field',
    pillLabel: 'Field Officer',
    heading: 'Field Operations Portal.',
    subheading:
      'Access assigned ward inspections, navigate geofenced hotspots, log inspection checklists, and upload geo-tagged repair evidence.',
    badge: 'Field Operations',
    imageSrc: '/images/field-inspection.webp',
    imageAlt: 'Municipal field engineer inspecting city infrastructure on site',
    highlights: [
      'Priority-ranked field inspection dispatch queue',
      'Before-and-after photographic resolution checks',
      'Offline-ready field status updates with conflict control',
    ],
    icon: MapPin,
  },
  admin: {
    key: 'admin',
    pillLabel: 'Admin',
    heading: 'Administrative Access.',
    subheading:
      'Configure municipal SLA calendars, tune priority and AI routing policies, manage knowledge documents, and audit governance logs.',
    badge: 'Admin Console',
    imageSrc: '/images/infrastructure-corridor.webp',
    imageAlt: 'Connected smart city corridor representing municipal infrastructure governance',
    highlights: [
      'Backend-enforced RBAC & jurisdiction permissions',
      'Knowledge base management for RAG Policy Copilot',
      'Immutable system audit logs & health diagnostics',
    ],
    icon: Settings,
  },
};

export default function AuthPortalModal(props: AuthPortalModalProps) {
  const { open, onClose } = props;

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && <AuthPortalDialog key={props.initialRole} {...props} />}
    </AnimatePresence>
  );
}

function AuthPortalDialog({
  initialRole,
  errorMessage,
  busy,
  onClose,
  onClearError,
  onLogin,
  onRegisterCitizen,
}: AuthPortalModalProps) {
  const [selectedRole, setSelectedRole] = useState<PortalRoleKey>(initialRole);
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState(() => {
    try {
      return localStorage.getItem(REMEMBER_EMAIL_KEY) || '';
    } catch {
      return '';
    }
  });
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [ward, setWard] = useState(WARDS[0]);
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(() => {
    try {
      return Boolean(localStorage.getItem(REMEMBER_EMAIL_KEY));
    } catch {
      return false;
    }
  });
  const [showForgotHelp, setShowForgotHelp] = useState(false);
  const [localError, setLocalError] = useState('');

  const roleConfig = ROLE_CONFIGS[selectedRole];
  const combinedError = localError || errorMessage;
  const isRegister = selectedRole === 'citizen' && mode === 'register';

  const handleRoleSwitch = (role: PortalRoleKey) => {
    setSelectedRole(role);
    if (role !== 'citizen' && mode === 'register') {
      setMode('login');
    }
    setLocalError('');
    onClearError();
  };

  const handleModeSwitch = (nextMode: 'login' | 'register') => {
    setMode(nextMode);
    setLocalError('');
    onClearError();
  };

  const persistRememberChoice = (emailValue: string) => {
    try {
      if (rememberMe && emailValue.trim()) {
        localStorage.setItem(REMEMBER_EMAIL_KEY, emailValue.trim());
      } else {
        localStorage.removeItem(REMEMBER_EMAIL_KEY);
      }
    } catch {
      // ignore storage availability errors
    }
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setLocalError('');
    onClearError();

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !trimmedEmail.includes('@')) {
      setLocalError('Please enter a valid email address.');
      return;
    }
    if (!password || password.length < 6) {
      setLocalError('Password must be at least 6 characters.');
      return;
    }

    persistRememberChoice(trimmedEmail);

    if (isRegister) {
      if (!name.trim()) {
        setLocalError('Full name is required for citizen registration.');
        return;
      }
      await onRegisterCitizen({
        name: name.trim(),
        ward,
        email: trimmedEmail,
        password,
      });
      return;
    }

    await onLogin(trimmedEmail, password, selectedRole);
  };

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.22 }}
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Janamitra Authentication Portal"
      className="fixed inset-0 z-50 bg-[#04070e]/75 backdrop-blur-md flex items-center justify-center p-0 md:p-6 overflow-y-auto"
    >
          <motion.div
            initial={{ opacity: 0, scale: 0.97, y: 16 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97, y: 12 }}
            transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
            onClick={(e) => e.stopPropagation()}
            className="w-full h-full md:h-auto md:max-w-4xl lg:max-w-[980px] md:min-h-[620px] md:max-h-[92vh] cs-card border-0 md:border cs-border rounded-none md:rounded-[32px] shadow-2xl overflow-y-auto md:overflow-hidden grid grid-cols-1 md:grid-cols-[0.94fr_1.06fr]"
          >
            {/* LEFT COLUMN: Editorial Civic Photography, Animated Network & Brand */}
            <div className="relative min-h-[220px] md:min-h-full bg-[#070b12] text-[#f6f4ef] p-6 sm:p-8 lg:p-10 flex flex-col justify-between overflow-hidden">
              <AnimatePresence mode="wait">
                <motion.img
                  key={roleConfig.imageSrc}
                  src={roleConfig.imageSrc}
                  alt={roleConfig.imageAlt}
                  initial={{ opacity: 0.4, scale: 1.04 }}
                  animate={{ opacity: 0.65, scale: 1 }}
                  exit={{ opacity: 0.35 }}
                  transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
                  className="absolute inset-0 w-full h-full object-cover object-center"
                />
              </AnimatePresence>

              {/* High-contrast cinematic gradient scrim */}
              <div className="absolute inset-0 bg-gradient-to-t from-[#050912] via-[#070d1a]/78 to-[#070d1a]/50" />

              {/* Subtle animated civic connection SVG lines */}
              <svg
                viewBox="0 0 420 260"
                aria-hidden="true"
                className="absolute inset-x-0 bottom-10 w-full opacity-35 pointer-events-none"
              >
                <motion.path
                  d="M20 210 Q 150 95, 270 155 T 405 70"
                  fill="none"
                  stroke="#22d3ee"
                  strokeWidth="1.5"
                  strokeDasharray="6 6"
                  initial={{ pathLength: 0.3, opacity: 0.4 }}
                  animate={{ pathLength: 1, opacity: 0.9 }}
                  transition={{ duration: 1.6, ease: 'easeOut' }}
                />
                <circle cx="150" cy="136" r="4" fill="#22d3ee" />
                <circle cx="270" cy="155" r="4.5" fill="#14b8a6" />
                <circle cx="380" cy="86" r="3.5" fill="#38bdf8" />
              </svg>

              {/* Top Brand Lockup */}
              <div className="relative z-10 flex items-center justify-between gap-3">
                <JanamitraLogo variant="dark" size={40} subtitle="Your Voice. Our Responsibility." />
                <button
                  type="button"
                  onClick={onClose}
                  aria-label="Close authentication modal"
                  className="md:hidden p-2 rounded-full border border-white/20 bg-black/45 text-white hover:bg-black/65 transition"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              {/* Bottom Role Narrative */}
              <div className="relative z-10 space-y-4 pt-8">
                <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-400/35 bg-[#070b12]/70 backdrop-blur px-3 py-1 text-[10px] font-tech uppercase tracking-widest text-cyan-300">
                  <roleConfig.icon className="w-3.5 h-3.5" />
                  {roleConfig.badge}
                </span>

                <div className="space-y-2">
                  <h2 className="font-display text-2xl sm:text-3xl font-extrabold leading-tight text-white">
                    Connecting Citizens &amp; Governance.
                  </h2>
                  <p className="text-xs sm:text-sm text-slate-200/90 leading-relaxed max-w-sm">
                    {roleConfig.subheading}
                  </p>
                </div>

                <ul className="hidden md:space-y-2 md:block pt-2 border-t border-white/15">
                  {roleConfig.highlights.map((item) => (
                    <li key={item} className="flex items-start gap-2 text-xs text-slate-200/90">
                      <CheckCircle2 className="w-3.5 h-3.5 text-teal-400 shrink-0 mt-0.5" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            {/* RIGHT COLUMN: Spacious Auth Form */}
            <div className="p-6 sm:p-8 lg:p-10 flex flex-col justify-between cs-surface relative">
              {/* Desktop Close Button */}
              <button
                type="button"
                onClick={onClose}
                aria-label="Close authentication portal"
                className="hidden md:inline-flex absolute top-6 right-6 p-2 rounded-full border cs-border cs-surface-muted cs-text-muted hover:cs-text hover:border-cyan-500/45 transition"
              >
                <X className="w-4 h-4" />
              </button>

              <div className="space-y-6">
                {/* Role Switcher Pills */}
                <div className="space-y-2 pr-0 md:pr-10">
                  <span className="block text-[10px] font-tech uppercase tracking-[0.2em] cs-text-subtle">
                    Select Portal Role
                  </span>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 cs-surface-muted p-1.5 rounded-2xl border cs-border">
                    {(Object.values(ROLE_CONFIGS) as RoleVisualConfig[]).map((cfg) => {
                      const active = selectedRole === cfg.key;
                      return (
                        <button
                          key={cfg.key}
                          type="button"
                          onClick={() => handleRoleSwitch(cfg.key)}
                          className={`relative py-2 px-2.5 rounded-xl text-xs font-display font-bold transition-all inline-flex items-center justify-center gap-1.5 ${
                            active
                              ? 'bg-[#0284c7] dark:bg-[#0ea5e9] text-white shadow-sm'
                              : 'cs-text-muted hover:cs-text'
                          }`}
                        >
                          <cfg.icon className="w-3.5 h-3.5 shrink-0" />
                          <span className="truncate">{cfg.pillLabel}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Dynamic Role Heading */}
                <div className="space-y-1.5">
                  <h3 className="font-display text-2xl sm:text-3xl font-extrabold cs-text tracking-tight">
                    {isRegister ? roleConfig.registerHeading : roleConfig.heading}
                  </h3>
                  <p className="text-xs sm:text-sm cs-text-muted">
                    {isRegister
                      ? 'Register your citizen profile to file reports and follow municipal updates.'
                      : 'Enter your authorized Janamitra credentials to continue.'}
                  </p>
                </div>

                {/* Sign In vs Citizen Registration Switch */}
                {selectedRole === 'citizen' && (
                  <div className="grid grid-cols-2 gap-1.5 cs-surface-muted p-1 rounded-2xl border cs-border text-xs font-display font-bold">
                    <button
                      type="button"
                      onClick={() => handleModeSwitch('login')}
                      className={`py-2.5 rounded-xl transition ${
                        mode === 'login'
                          ? 'cs-card cs-text shadow-sm border cs-border'
                          : 'cs-text-muted hover:cs-text'
                      }`}
                    >
                      Sign In
                    </button>
                    <button
                      type="button"
                      onClick={() => handleModeSwitch('register')}
                      className={`py-2.5 rounded-xl transition ${
                        mode === 'register'
                          ? 'cs-card cs-text shadow-sm border cs-border'
                          : 'cs-text-muted hover:cs-text'
                      }`}
                    >
                      Citizen Register
                    </button>
                  </div>
                )}

                {/* Validation / Server Error Alert */}
                {combinedError && (
                  <div
                    role="alert"
                    className="text-xs text-red-700 dark:text-red-300 bg-red-500/10 border border-red-500/30 rounded-2xl px-4 py-3 flex items-start gap-2.5"
                  >
                    <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                    <span>{combinedError}</span>
                  </div>
                )}

                {/* Form Fields */}
                <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
                  {isRegister && (
                    <div className="grid sm:grid-cols-2 gap-3.5">
                      <label className="block space-y-1.5">
                        <span className="text-[11px] font-tech font-bold uppercase tracking-wider cs-text-subtle">
                          Full Name
                        </span>
                        <div className="relative">
                          <User className="w-4 h-4 cs-text-subtle absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                          <input
                            type="text"
                            required
                            autoComplete="name"
                            value={name}
                            onChange={(e) => setName(e.target.value)}
                            placeholder="Asha Kumari"
                            className="w-full cs-input border rounded-2xl pl-10 pr-4 py-3 text-sm focus:border-cyan-500 outline-none transition"
                          />
                        </div>
                      </label>

                      <label className="block space-y-1.5">
                        <span className="text-[11px] font-tech font-bold uppercase tracking-wider cs-text-subtle">
                          Home Ward
                        </span>
                        <select
                          aria-label="Home Ward"
                          value={ward}
                          onChange={(e) => setWard(e.target.value)}
                          className="w-full cs-input border rounded-2xl px-3.5 py-3 text-sm focus:border-cyan-500 outline-none transition"
                        >
                          {WARDS.map((w) => (
                            <option key={w} value={w}>
                              {w}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                  )}

                  <label className="block space-y-1.5">
                    <span className="text-[11px] font-tech font-bold uppercase tracking-wider cs-text-subtle">
                      Email Address
                    </span>
                    <div className="relative">
                      <Mail className="w-4 h-4 cs-text-subtle absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                      <input
                        type="email"
                        required
                        autoComplete="email"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        placeholder={
                          selectedRole === 'citizen'
                            ? 'citizen@example.in'
                            : 'official@municipality.gov.in'
                        }
                        className="w-full cs-input border rounded-2xl pl-10 pr-4 py-3 text-sm focus:border-cyan-500 outline-none transition"
                      />
                    </div>
                  </label>

                  <label className="block space-y-1.5">
                    <span className="text-[11px] font-tech font-bold uppercase tracking-wider cs-text-subtle">
                      Password
                    </span>
                    <div className="relative">
                      <Lock className="w-4 h-4 cs-text-subtle absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                      <input
                        type={showPassword ? 'text' : 'password'}
                        required
                        minLength={6}
                        autoComplete={isRegister ? 'new-password' : 'current-password'}
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        placeholder="Enter your password"
                        className="w-full cs-input border rounded-2xl pl-10 pr-11 py-3 text-sm focus:border-cyan-500 outline-none transition"
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword((prev) => !prev)}
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                        className="absolute right-3 top-1/2 -translate-y-1/2 p-1.5 rounded-lg cs-text-subtle hover:cs-text transition"
                      >
                        {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                      </button>
                    </div>
                  </label>

                  {/* Remember Me & Forgot Password Row */}
                  {!isRegister && (
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs pt-0.5">
                      <label className="inline-flex items-center gap-2 cursor-pointer cs-text-muted select-none">
                        <input
                          type="checkbox"
                          checked={rememberMe}
                          onChange={(e) => setRememberMe(e.target.checked)}
                          className="w-4 h-4 rounded border cs-border accent-cyan-600"
                        />
                        <span>Remember email on this device</span>
                      </label>

                      <button
                        type="button"
                        onClick={() => setShowForgotHelp((prev) => !prev)}
                        className="inline-flex items-center gap-1 font-semibold cs-accent hover:underline"
                      >
                        <HelpCircle className="w-3.5 h-3.5" />
                        Forgot password?
                      </button>
                    </div>
                  )}

                  {showForgotHelp && !isRegister && (
                    <div className="rounded-2xl border cs-border cs-surface-muted p-3.5 text-xs cs-text-muted leading-relaxed">
                      <b className="cs-text">Credential Recovery:</b> Citizens may contact the ward
                      civic desk at <span className="cs-text font-semibold">civic-helpdesk@janamitra.gov.in</span>.
                      Authorities and field officers should request an RBAC password reset from their municipal system administrator.
                    </div>
                  )}

                  <button
                    type="submit"
                    disabled={busy}
                    className="w-full bg-[#0284c7] dark:bg-[#0ea5e9] hover:opacity-95 text-white font-display font-extrabold text-sm py-3.5 px-6 rounded-2xl shadow-lg inline-flex items-center justify-center gap-2 disabled:opacity-50 transition active:scale-[0.99]"
                  >
                    <span>
                      {busy
                        ? 'Verifying Credentials…'
                        : isRegister
                          ? 'Create Citizen Account'
                          : `Sign In to ${roleConfig.pillLabel} Portal`}
                    </span>
                    <ArrowRight className="w-4 h-4" />
                  </button>
                </form>
              </div>

              {/* Footer Security Assurance */}
              <div className="pt-6 mt-6 border-t cs-border flex flex-wrap items-center justify-between gap-2 text-[11px] cs-text-subtle">
                <span className="inline-flex items-center gap-1.5">
                  <ShieldCheck className="w-3.5 h-3.5 text-teal-500" />
                  JWT authenticated • Role enforced server-side
                </span>
                <span>Janamitra Civic Security</span>
              </div>
            </div>
          </motion.div>
    </motion.div>
  );
}
