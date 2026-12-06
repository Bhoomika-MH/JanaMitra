import { useRef } from 'react';
import { motion, useScroll, useTransform } from 'framer-motion';
import {
  Activity,
  ArrowDown,
  BookOpen,
  Building2,
  CheckCircle2,
  Clock,
  Eye,
  GitMerge,
  Globe,
  Layers,
  MapPin,
  Mic,
  Settings,
  ShieldCheck,
  Smartphone,
  Users,
  ChevronRight,
} from 'lucide-react';
import CivicImage from './CivicImage';
import {
  AccordionEntry,
  AnimatedAccordion,
  RevealSection,
  StaggerContainer,
  StaggerItem,
} from './MotionPrimitives';
import type { AuthUser } from '../lib/api';

export type WorkspaceView = 'home' | 'citizen' | 'authority' | 'field' | 'admin';

export interface PublicStatsSummary {
  total: number;
  incidents: number;
  resolved: number;
  liveRecords: number;
  demoRecords: number;
}

const LIFECYCLE_STAGES = [
  'Complaint Submitted',
  'AI Processed',
  'Under Review',
  'Department Assigned',
  'Officer Assigned',
  'Work In Progress',
  'Resolution Submitted',
  'Resolution Verified',
];

const WORKFLOW_ACCORDION: AccordionEntry[] = [
  {
    id: 'multimodal',
    eyebrow: '01 • Multilingual Intake',
    title: 'Citizen edits & confirms AI interpretation before submission',
    summary:
      'Reports in English, Kannada, Hindi, Tamil, and Telugu retain their exact original text alongside editable transcripts, translations, camera photos, and GPS pins.',
    details: [
      'Automatic script & language detection across 5 languages',
      'Whisper-compatible voice transcript editing before submission',
      'Image & audio validation with EXIF/magic-byte checks',
      'Guaranteed citizen review before any record is filed',
    ],
  },
  {
    id: 'collective',
    eyebrow: '02 • Collective Intelligence',
    title: 'Multi-factor consolidation prevents false merges',
    summary:
      'Janamitra fuses semantic similarity, geodesic proximity, category compatibility, timing, and incident context—never merging solely on similar words or nearby coordinates.',
    details: [
      'Configurable auto-merge vs human-review confidence bands',
      'Approve, reject, merge & separate controls for officers',
      'Original citizen reports preserved with full provenance',
      'Automatic propagation of cluster updates without leaking PII',
    ],
  },
  {
    id: 'sla-field',
    eyebrow: '03 • Business-Calendar SLAs & Offline Field App',
    title: 'Automatic 3-level escalation & conflict-safe mobile sync',
    summary:
      'Deadlines respect municipal working hours and holidays, alerting Officers, Supervisors, and Department Admins if overdue—and never auto-closing unresolved issues.',
    details: [
      'Level 1 Officer reminder → Level 2 Supervisor → Level 3 Admin',
      'Mobile-first inspection checklist & Google Maps routing',
      'Offline draft saving & idempotent batch queue sync',
      'WebSocket → SSE → polling real-time status synchronization',
    ],
  },
  {
    id: 'verification',
    eyebrow: '04 • Human-in-the-Loop Verification',
    title: 'AI compares before/after evidence while supervisors sign off',
    summary:
      'Computer vision scores visual change and surfaces clear limitations, while strict separation of duties prevents field officers from approving their own work.',
    details: [
      'Side-by-side before & after evidence comparison',
      'Supervisor / Admin-only closure approval enforcement',
      'Citizen confirmation, satisfaction rating & reopening path',
      'Immutable audit logs covering every state & override',
    ],
  },
];

export default function LandingPage({
  user,
  publicStats,
  onOpenWorkspace,
}: {
  user: AuthUser | null;
  publicStats: PublicStatsSummary | null;
  onOpenWorkspace: (target: WorkspaceView) => void;
}) {
  const heroRef = useRef<HTMLDivElement | null>(null);
  const { scrollYProgress } = useScroll({
    target: heroRef,
    offset: ['start start', 'end start'],
  });
  const bgY = useTransform(scrollYProgress, [0, 1], ['0%', '18%']);
  const heroOpacity = useTransform(scrollYProgress, [0, 0.85], [1, 0.35]);

  return (
    <div className="space-y-20 sm:space-y-28 pb-10">
      {/* FULL-SCREEN CINEMATIC HERO */}
      <section
        id="story-home"
        ref={heroRef}
        className="scroll-mt-24 relative -mt-4 sm:-mt-6 rounded-[32px] overflow-hidden border cs-border min-h-[82vh] sm:min-h-[86vh] flex flex-col justify-end shadow-2xl"
      >
        <motion.div style={{ y: bgY }} className="absolute inset-0 scale-105 will-change-transform">
          <CivicImage
            src="/images/infrastructure-corridor.webp"
            alt="Modern Indian smart-city transit and illuminated civic boulevard at dusk"
            priority
            className="w-full h-full object-cover"
          />
        </motion.div>

        {/* Architectural contrast scrim & subtle smart-city grid overlay */}
        <div className="absolute inset-0 bg-gradient-to-t from-[#070b12] via-[#070b12]/72 to-[#070b12]/35" />
        <div className="absolute inset-0 jm-city-grid opacity-35 pointer-events-none" />

        {/* Subtle animated smart-city network SVG motif */}
        <svg
          viewBox="0 0 1200 500"
          aria-hidden="true"
          className="absolute inset-x-0 top-0 w-full h-72 opacity-25 pointer-events-none"
        >
          <path
            d="M80 260 Q 320 90, 600 200 T 1120 140"
            fill="none"
            stroke="#22d3ee"
            strokeWidth="1.5"
            strokeDasharray="6 8"
          />
          <circle cx="320" cy="148" r="4" fill="#22d3ee" />
          <circle cx="600" cy="200" r="5" fill="#14b8a6" />
          <circle cx="920" cy="164" r="4" fill="#22d3ee" />
        </svg>

        <motion.div
          style={{ opacity: heroOpacity }}
          className="relative z-10 p-6 sm:p-10 lg:p-14 grid lg:grid-cols-[1.2fr_0.85fr] gap-8 items-end"
        >
          <div className="space-y-5 text-[#f6f4ef]">
            <motion.div
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.45 }}
              className="inline-flex items-center gap-2 rounded-full border border-cyan-400/35 bg-[#070b12]/70 backdrop-blur px-3.5 py-1.5 text-[11px] font-tech tracking-widest uppercase text-cyan-300"
            >
              <span className="w-2 h-2 rounded-full bg-teal-400 animate-pulse" />
              Janamitra • Your Voice. Our Responsibility. A Smarter City.
            </motion.div>

            <motion.h1
              initial={{ opacity: 0, y: 18 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.58, delay: 0.08, ease: [0.22, 1, 0.36, 1] }}
              className="font-display text-4xl sm:text-5xl lg:text-6xl font-extrabold leading-[1.03] tracking-tight"
            >
              Every Voice Matters.
              <br />
              <span className="font-editorial italic font-semibold text-cyan-300">
                Every City Deserves Better.
              </span>
            </motion.h1>

            <motion.p
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.55, delay: 0.16 }}
              className="text-slate-200 text-sm sm:text-lg max-w-2xl leading-relaxed"
            >
              An intelligent civic ecosystem connecting citizens, government authorities and field officers
              to transform public concerns into meaningful action.
            </motion.p>

            <motion.div
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.5, delay: 0.24 }}
              className="flex flex-wrap items-center gap-3 pt-1"
            >
              <button
                onClick={() => onOpenWorkspace('citizen')}
                className="group bg-cyan-400 hover:bg-cyan-300 text-[#070b12] font-display font-extrabold px-6 py-3.5 rounded-full text-sm inline-flex items-center gap-2 shadow-lg transition active:scale-[0.99]"
              >
                Report an Issue
                <ChevronRight className="w-4 h-4 transition-transform group-hover:translate-x-0.5" />
              </button>
              <a
                href="#story-voice"
                className="border border-white/25 hover:border-cyan-300/60 bg-[#070b12]/60 hover:bg-[#070b12]/80 backdrop-blur text-[#f6f4ef] font-semibold px-6 py-3.5 rounded-full text-sm inline-flex items-center gap-2 transition"
              >
                Explore Janamitra
              </a>
            </motion.div>
          </div>

          {/* Floating Interactive Database Indicators (Strictly from /api/stats) */}
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, delay: 0.28 }}
            className="grid grid-cols-2 gap-3"
          >
            {[
              {
                label: 'Verified DB Reports',
                value: publicStats ? String(publicStats.total) : '—',
                detail: publicStats
                  ? `${publicStats.liveRecords} live • ${publicStats.demoRecords} demo`
                  : 'Connected to database',
                accent: 'text-cyan-300',
              },
              {
                label: 'Consolidated Clusters',
                value: publicStats ? String(publicStats.incidents) : '—',
                detail: 'Semantic + geo fusion',
                accent: 'text-teal-300',
              },
              {
                label: 'Resolved Cases',
                value: publicStats ? String(publicStats.resolved) : '—',
                detail: 'Verified repair lifecycle',
                accent: 'text-emerald-300',
              },
              {
                label: 'Multilingual Intake',
                value: '5 Langs',
                detail: 'EN • KN • HI • TA • TE',
                accent: 'text-amber-300',
              },
            ].map((stat, idx) => (
              <div
                key={idx}
                className="rounded-2xl border border-white/15 bg-[#070b12]/72 backdrop-blur-md p-4 space-y-1 hover:border-cyan-400/40 transition"
              >
                <p className="text-[10px] font-tech uppercase tracking-widest text-slate-300">
                  {stat.label}
                </p>
                <p className={`text-2xl sm:text-3xl font-display font-extrabold ${stat.accent}`}>
                  {stat.value}
                </p>
                <p className="text-[11px] text-slate-300/90">{stat.detail}</p>
              </div>
            ))}
          </motion.div>
        </motion.div>

        <a
          href="#story-voice"
          aria-label="Scroll to Janamitra storytelling sections"
          className="relative z-10 mx-auto mb-5 inline-flex items-center gap-1.5 text-[11px] font-tech uppercase tracking-widest text-slate-300 hover:text-cyan-300 transition"
        >
          <span>Scroll to explore</span>
          <motion.span
            animate={{ y: [0, 4, 0] }}
            transition={{ repeat: Infinity, duration: 1.8, ease: 'easeInOut' }}
          >
            <ArrowDown className="w-3.5 h-3.5" />
          </motion.span>
        </a>
      </section>

      {/* STORY 1: THE VOICE OF EVERY CITIZEN */}
      <section id="story-voice" className="scroll-mt-24">
        <RevealSection className="grid lg:grid-cols-2 gap-8 lg:gap-12 items-center">
          <div className="relative rounded-[28px] overflow-hidden border cs-border aspect-[4/3] cs-card">
            <CivicImage
              src="/images/citizen-voice.webp"
              alt="Citizen using smartphone on an urban Indian street at dusk to submit a civic issue"
              className="w-full h-full object-cover"
            />
            <div className="absolute bottom-4 left-4 right-4 rounded-2xl border border-white/15 bg-[#070b12]/80 backdrop-blur-md p-3.5 text-white flex items-center justify-between gap-3">
              <div>
                <p className="text-[10px] font-tech uppercase tracking-widest text-cyan-300">
                  Citizen-First Reporting
                </p>
                <p className="text-xs sm:text-sm font-semibold mt-0.5">
                  Voice, photo &amp; GPS capture in under 30 seconds
                </p>
              </div>
              <Mic className="w-5 h-5 text-cyan-300 shrink-0" />
            </div>
          </div>

          <div className="space-y-4">
            <span className="text-[11px] font-tech font-bold uppercase tracking-widest cs-accent">
              01 • The Voice of Every Citizen
            </span>
            <h2 className="font-display text-3xl sm:text-4xl font-extrabold cs-text leading-tight">
              Speak naturally in your language.{' '}
              <span className="font-editorial italic font-semibold cs-accent">
                Stay informed at every step.
              </span>
            </h2>
            <p className="text-sm sm:text-base cs-text-muted leading-relaxed">
              Civic issues shouldn&apos;t require bureaucratic forms or English fluency. Citizens report problems
              in English, Kannada, Hindi, Tamil, or Telugu with voice dictation, site photography, and interactive map pins—and
              verify AI summaries before filing.
            </p>
            <div className="grid sm:grid-cols-2 gap-3 pt-1">
              {[
                ['Editable AI Transcripts', 'Original regional text is never overwritten.'],
                ['Unique CS-2026 Tracking ID', 'Real-time 8-stage timeline & citizen feedback.'],
              ].map(([t, d]) => (
                <div key={t} className="cs-card border rounded-2xl p-4">
                  <p className="font-display font-bold text-sm cs-text">{t}</p>
                  <p className="text-xs cs-text-subtle mt-1">{d}</p>
                </div>
              ))}
            </div>
          </div>
        </RevealSection>
      </section>

      {/* STORY 2: ONE PROBLEM. COLLECTIVE INTELLIGENCE. */}
      <section id="story-mission" className="scroll-mt-24 cs-card border rounded-[32px] p-6 sm:p-10 lg:p-12">
        <RevealSection className="grid lg:grid-cols-[1.05fr_0.95fr] gap-8 items-center">
          <div className="space-y-4">
            <span className="text-[11px] font-tech font-bold uppercase tracking-widest cs-accent">
              02 • One Problem. Collective Intelligence.
            </span>
            <h2 className="font-display text-3xl sm:text-4xl font-extrabold cs-text leading-tight">
              Turning fragmented reports into clear civic priorities.
            </h2>
            <p className="text-sm sm:text-base cs-text-muted leading-relaxed">
              When dozens of commuters report the same flooded junction across different languages, traditional
              portals drown in duplicate tickets. Janamitra fuses semantic embeddings, geodesic proximity,
              category compatibility, and time context to group matching reports into one actionable incident—while
              routing uncertain cases to human review.
            </p>
            <div className="flex flex-wrap gap-2.5 pt-2">
              {['Semantic Cosine Similarity', 'PostGIS Proximity', 'Human Merge Review', 'Zero PII Leakage'].map(
                (tag) => (
                  <span
                    key={tag}
                    className="text-xs font-semibold px-3 py-1.5 rounded-full cs-surface-muted border cs-border cs-text-muted"
                  >
                    {tag}
                  </span>
                )
              )}
            </div>
          </div>

          <div className="cs-surface-subtle border cs-border rounded-3xl p-5 sm:p-6 space-y-4 jm-city-grid">
            <div className="flex items-center justify-between text-xs">
              <span className="font-tech uppercase tracking-wider cs-accent font-bold">
                Live Database Telemetry
              </span>
              <span className="cs-text-subtle font-mono">
                {publicStats ? `${publicStats.liveRecords} live / ${publicStats.demoRecords} demo` : 'Live API'}
              </span>
            </div>
            <div className="space-y-3">
              <div className="cs-card border rounded-2xl p-4 flex items-center justify-between">
                <div>
                  <p className="text-xs cs-text-subtle">Total Submitted Complaints</p>
                  <p className="text-2xl font-display font-extrabold cs-text">
                    {publicStats ? publicStats.total : '—'}
                  </p>
                </div>
                <Layers className="w-7 h-7 cs-accent" />
              </div>
              <div className="cs-card border rounded-2xl p-4 flex items-center justify-between">
                <div>
                  <p className="text-xs cs-text-subtle">Consolidated Multi-Report Clusters</p>
                  <p className="text-2xl font-display font-extrabold text-teal-600 dark:text-teal-400">
                    {publicStats ? publicStats.incidents : '—'}
                  </p>
                </div>
                <GitMerge className="w-7 h-7 text-teal-500" />
              </div>
              <p className="text-[11px] cs-text-subtle leading-relaxed">
                Every original report retains its own tracking ID and history while receiving real-time cluster milestones.
              </p>
            </div>
          </div>
        </RevealSection>
      </section>

      {/* STORY 3: FROM COMPLAINT TO RESOLUTION */}
      <section id="story-workflow" className="scroll-mt-24 space-y-6">
        <RevealSection className="max-w-3xl space-y-2">
          <span className="text-[11px] font-tech font-bold uppercase tracking-widest cs-accent">
            03 • From Complaint to Resolution
          </span>
          <h2 className="font-display text-3xl sm:text-4xl font-extrabold cs-text">
            Transparent end-to-end accountability.
          </h2>
          <p className="text-sm sm:text-base cs-text-muted">
            Every grievance follows a verifiable 8-stage lifecycle synchronized across Citizens, Authorities, and Field Officers.
          </p>
        </RevealSection>

        <StaggerContainer className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2.5">
          {LIFECYCLE_STAGES.map((stage, i) => (
            <StaggerItem key={stage}>
              <div className="cs-card border rounded-2xl p-3.5 h-full flex flex-col justify-between gap-2 hover:border-cyan-500/50 transition">
                <span className="text-[10px] font-tech font-bold cs-accent">0{i + 1}</span>
                <p className="font-display font-bold text-xs cs-text leading-snug">{stage}</p>
              </div>
            </StaggerItem>
          ))}
        </StaggerContainer>

        <RevealSection delay={0.1}>
          <AnimatedAccordion items={WORKFLOW_ACCORDION} />
        </RevealSection>
      </section>

      {/* STORY 4: CONNECTED GOVERNMENT ECOSYSTEM */}
      <section id="story-about" className="scroll-mt-24">
        <RevealSection className="grid lg:grid-cols-2 gap-8 lg:gap-12 items-center">
          <div className="space-y-4 order-2 lg:order-1">
            <span className="text-[11px] font-tech font-bold uppercase tracking-widest cs-accent">
              04 • Connected Government Ecosystem
            </span>
            <h2 className="font-display text-3xl sm:text-4xl font-extrabold cs-text leading-tight">
              Built for dispatch rooms and field crews on the street.
            </h2>
            <p className="text-sm sm:text-base cs-text-muted leading-relaxed">
              Department routing, SLA escalation timers, and mobile field execution operate on a single real-time database.
              Field engineers inspect sites with checklists, GPS check-ins, and offline queue synchronization that heals
              automatically when connectivity returns.
            </p>
            <div className="grid sm:grid-cols-2 gap-3 pt-1">
              {[
                { icon: Clock, t: 'Business-Calendar SLAs', d: '3-level automatic escalation alerts.' },
                { icon: Smartphone, t: 'Offline Field App', d: 'Idempotent sync & conflict protection.' },
              ].map((item) => (
                <div key={item.t} className="cs-card border rounded-2xl p-4 space-y-1.5">
                  <item.icon className="w-4 h-4 cs-accent" />
                  <p className="font-display font-bold text-sm cs-text">{item.t}</p>
                  <p className="text-xs cs-text-subtle">{item.d}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="relative rounded-[28px] overflow-hidden border cs-border aspect-[4/3] cs-card order-1 lg:order-2">
            <CivicImage
              src="/images/field-inspection.webp"
              alt="Municipal field officer recording road infrastructure inspection on a tablet"
              className="w-full h-full object-cover"
            />
            <div className="absolute bottom-4 left-4 right-4 rounded-2xl border border-white/15 bg-[#070b12]/80 backdrop-blur-md p-3.5 text-white flex items-center justify-between gap-3">
              <div>
                <p className="text-[10px] font-tech uppercase tracking-widest text-teal-300">
                  Field Verification
                </p>
                <p className="text-xs sm:text-sm font-semibold mt-0.5">
                  Geo-tagged before &amp; after evidence synced live
                </p>
              </div>
              <ShieldCheck className="w-5 h-5 text-teal-300 shrink-0" />
            </div>
          </div>
        </RevealSection>
      </section>

      {/* STORY 5: INTELLIGENCE BEHIND SMARTER CITIES */}
      <section id="story-impact" className="scroll-mt-24 relative rounded-[32px] overflow-hidden border cs-border cs-card">
        <div className="grid lg:grid-cols-[0.95fr_1.05fr]">
          <div className="relative min-h-[280px] lg:min-h-[420px]">
            <CivicImage
              src="/images/smart-command.webp"
              alt="Illuminated Indian smart-city urban skyline and transit interchange at night"
              className="w-full h-full object-cover"
            />
            <div className="absolute inset-0 bg-gradient-to-t from-[#070b12]/85 via-transparent to-transparent lg:bg-gradient-to-r lg:from-transparent lg:to-[#121a29]/40" />
          </div>

          <div className="p-6 sm:p-10 space-y-5 flex flex-col justify-center">
            <span className="text-[11px] font-tech font-bold uppercase tracking-widest cs-accent">
              05 • Intelligence Behind Smarter Cities
            </span>
            <h2 className="font-display text-3xl font-extrabold cs-text">
              Explainable AI with human accountability built in.
            </h2>
            <p className="text-sm cs-text-muted leading-relaxed">
              From RAG Policy Copilots grounded in municipal SOP citations to What-If Staffing Simulators and
              before-and-after repair vision diffing—every score surfaces its exact contributing factors,
              confidence level, and known limitations.
            </p>
            <div className="grid sm:grid-cols-2 gap-3 text-xs">
              {[
                { icon: Activity, label: 'Explainable Priority (0–100)', desc: 'Weighted safety, impact, duration & count factors' },
                { icon: BookOpen, label: 'RAG Policy Copilot', desc: 'Scoped database answers with verified KB citations' },
                { icon: MapPin, label: 'Geospatial Twin', desc: 'Ward hotspots, heatmaps & polygon jurisdictions' },
                { icon: Eye, label: 'Resolution Vision Diff', desc: 'Mandatory supervisor verification before closure' },
              ].map((feat) => (
                <div key={feat.label} className="cs-surface-muted border cs-border rounded-2xl p-3.5 space-y-1">
                  <feat.icon className="w-4 h-4 cs-accent" />
                  <p className="font-bold cs-text">{feat.label}</p>
                  <p className="cs-text-subtle text-[11px]">{feat.desc}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* STORY 6: TRANSPARENT GOVERNANCE */}
      <section className="space-y-6">
        <RevealSection className="text-center max-w-2xl mx-auto space-y-2">
          <span className="text-[11px] font-tech font-bold uppercase tracking-widest cs-accent">
            06 • Transparent Governance
          </span>
          <h2 className="font-display text-3xl sm:text-4xl font-extrabold cs-text">
            Security, privacy, and auditability at the core.
          </h2>
          <p className="text-sm cs-text-muted">
            Permissions are strictly enforced on the backend—never hidden only in UI navigation.
          </p>
        </RevealSection>

        <StaggerContainer className="grid md:grid-cols-3 gap-4">
          {[
            {
              title: 'Role & Jurisdiction Enforcement',
              body: 'Citizens view only their own reports and anonymized public clusters. Scoped ward officers see only their authorized ward or department.',
            },
            {
              title: 'Separation of Duties & PII Isolation',
              body: 'Private officer remarks and personnel names are stripped from citizen APIs. Field officers cannot self-verify final closure—supervisors sign off.',
            },
            {
              title: 'Immutable Audit & Data Provenance',
              body: 'Live citizen complaints and clearly labelled synthetic demonstration records remain strictly separated across dashboards, exports, and What-If simulations.',
            },
          ].map((card) => (
            <StaggerItem key={card.title}>
              <div className="cs-card border rounded-3xl p-6 h-full space-y-2.5">
                <CheckCircle2 className="w-5 h-5 text-teal-500" />
                <h3 className="font-display font-bold text-base cs-text">{card.title}</h3>
                <p className="text-xs sm:text-sm cs-text-muted leading-relaxed">{card.body}</p>
              </div>
            </StaggerItem>
          ))}
        </StaggerContainer>
      </section>

      {/* STORY 7: JOIN THE MOVEMENT — ROLE WORKSPACE LAUNCHPAD */}
      <section className="space-y-6">
        <RevealSection className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <span className="text-[11px] font-tech font-bold uppercase tracking-widest cs-accent">
              07 • Join the Movement
            </span>
            <h2 className="font-display text-3xl sm:text-4xl font-extrabold cs-text mt-1">
              Enter your Janamitra workspace.
            </h2>
          </div>
          {user && (
            <span className="text-xs font-semibold cs-surface-muted border cs-border px-3.5 py-1.5 rounded-full cs-text-muted">
              Signed in as <b className="cs-text">{user.name}</b> ({user.role})
            </span>
          )}
        </RevealSection>

        <StaggerContainer className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[
            {
              icon: Users,
              t: 'Citizen Portal',
              d: 'Guided multilingual reporting, live tracking timeline, notifications & feedback.',
              v: 'citizen' as WorkspaceView,
              btn: 'Open Citizen App',
            },
            {
              icon: Building2,
              t: 'Authority Command',
              d: 'Collective intel reviews, SLA escalations, Impact & Simulations, Digital Twin & Copilot.',
              v: 'authority' as WorkspaceView,
              btn: 'Open Authority',
            },
            {
              icon: MapPin,
              t: 'Field Officer App',
              d: 'Mobile-first queue, map routing, inspection checklist, before/after uploads & offline sync.',
              v: 'field' as WorkspaceView,
              btn: 'Open Field App',
            },
            {
              icon: Settings,
              t: 'Admin Console',
              d: 'RBAC governance, SLA policies, AI weights, knowledge base, audit logs & DB health.',
              v: 'admin' as WorkspaceView,
              btn: 'Open Admin',
            },
          ].map((c) => (
            <StaggerItem key={c.v}>
              <div className="cs-card border rounded-3xl p-6 h-full flex flex-col justify-between gap-5 hover:border-cyan-500/50 transition">
                <div className="space-y-2.5">
                  <div className="w-10 h-10 rounded-2xl cs-surface-muted border cs-border flex items-center justify-center">
                    <c.icon className="w-5 h-5 cs-accent" />
                  </div>
                  <h3 className="font-display font-extrabold text-lg cs-text">{c.t}</h3>
                  <p className="text-xs cs-text-muted leading-relaxed">{c.d}</p>
                </div>
                <button
                  onClick={() => onOpenWorkspace(c.v)}
                  className="bg-[#0ea5e9] hover:bg-[#0284c7] text-white font-display font-bold text-xs px-5 py-2.5 rounded-full w-fit inline-flex items-center gap-1.5 transition"
                >
                  {c.btn} <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </StaggerItem>
          ))}
        </StaggerContainer>

        {/* Data Provenance, About & Civic Contact Strip */}
        <RevealSection
          id="story-contact"
          className="scroll-mt-24 cs-card border rounded-2xl p-5 flex flex-wrap gap-4 items-center justify-between"
        >
          <div className="flex gap-3 items-center text-xs cs-text-muted">
            <Globe className="w-5 h-5 cs-accent shrink-0" />
            <span>
              <b className="cs-text">About &amp; Contact Janamitra:</b> &ldquo;Your Voice. Our Responsibility.&rdquo;
              Municipal Civic Desk: <span className="cs-text font-semibold">civic-helpdesk@janamitra.gov.in</span> •
              Seeded ward records and demo accounts are clearly labelled synthetic records; AI confidence scores are advisory and require human verification.
            </span>
          </div>
          <div className="flex flex-wrap gap-4 text-xs cs-text-muted">
            {['RBAC Enforced', 'Human-in-the-loop', 'Audit Logged'].map((t) => (
              <span key={t} className="inline-flex items-center gap-1.5 font-medium">
                <CheckCircle2 className="w-3.5 h-3.5 text-teal-500" />
                {t}
              </span>
            ))}
          </div>
        </RevealSection>
      </section>
    </div>
  );
}
