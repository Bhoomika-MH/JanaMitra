import { useCallback, useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import {
  LayoutDashboard,
  GitMerge,
  MapPin,
  TrendingUp,
  ClipboardList,
  Bot,
  Search,
  Send,
  X,
  ShieldCheck,
  Download,
  Printer,
  Check,
  Scissors,
  Ban,
  Upload,
  Wrench,
  Activity,
  Sparkles,
  FileCheck2,
  Clock,
  AlertTriangle,
  BarChart3,
} from 'lucide-react';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  PieChart,
  Pie,
  Cell,
  BarChart,
  Bar,
  CartesianGrid,
} from 'recharts';
import MapView, { HotspotItem, MapMarkerItem } from '../components/MapView';
import ImpactDashboard from './ImpactDashboard';
import { SkeletonCard } from '../components/MotionPrimitives';
import {
  apiFetch,
  apiUrl,
  AuthUser,
  ComplaintItem,
  DepartmentItem,
  getStoredToken,
  IncidentItem,
  MergeReviewItem,
  WARDS,
} from '../lib/api';
import { useRealtimeTracking } from '../lib/useRealtimeTracking';

type AuthSection = 'overview' | 'impact' | 'collective' | 'sla' | 'verification' | 'geospatial' | 'predictive' | 'complaints';

interface SlaMonitorItem {
  id: number;
  complaint_id: number;
  tracking_id: string;
  title: string;
  category: string;
  priority_level: string;
  complaint_status: string;
  ward: string;
  department_name?: string;
  officer_name?: string;
  sla_status: string;
  escalation_level: number;
  response_due_at: string;
  resolution_due_at: string;
  revised_resolution_at?: string;
  delay_reason?: string;
  elapsed_hours: number;
  remaining_hours: number;
}

interface SlaEscalationItem {
  id: number;
  complaint_id: number;
  tracking_id: string;
  title: string;
  ward: string;
  priority_level: string;
  level: number;
  notified_role: string;
  reason: string;
  acknowledged: number;
  created_at: string;
}

interface SlaAnalyticsResponse {
  summary: { total: number; on_track: number; due_soon: number; overdue: number; escalated: number; met: number };
  by_department: { department: string; total: number; compliance_pct: number; overdue: number; escalated: number }[];
}

interface PendingVerificationItem {
  id: number;
  complaint_id: number;
  tracking_id: string;
  title: string;
  category: string;
  ward: string;
  complaint_status: string;
  priority_level: string;
  resolution_notes: string;
  before_url: string;
  after_url: string;
  ai_change_score: number;
  ai_visual_diff_summary: string;
  ai_status: string;
  human_verified: number;
  confidence: number;
  relevant: boolean;
  limitations: string[];
}

const CHART_COLORS = ['#2563EB', '#06B6D4', '#10B981', '#F59E0B', '#EF4444', '#A855F7', '#EC4899'];

interface StatsResponse {
  total: number;
  pending: number;
  critical: number;
  inProgress: number;
  resolved: number;
  reopened: number;
  incidents: number;
  pendingMergeReviews: number;
  pendingResolutionVerifications: number;
  avgResolutionDays: number;
  demoRecords: number;
  liveRecords: number;
  byCategory: { name: string; value: number }[];
  byStatus: { name: string; value: number }[];
  byPriority: { name: string; value: number }[];
  trend: { date: string; count: number; resolved: number }[];
  departmentWorkload: {
    id: number;
    name: string;
    code: string;
    total: number;
    open: number;
    resolved: number;
    critical: number;
    officers: number;
    sla_hours: number;
  }[];
  officerWorkload: {
    officer: string;
    assigned: number;
    open: number;
    critical: number;
    resolved: number;
  }[];
  areaAnalytics: {
    ward: string;
    total: number;
    critical: number;
    open: number;
    avg_priority: number;
  }[];
}

interface GeospatialResponse {
  complaints: MapMarkerItem[];
  incidents: MapMarkerItem[];
  hotspots: HotspotItem[];
  jurisdiction_boundaries: Record<string, [number, number][]>;
  coordinate_disclaimer: string;
}

interface PredictiveResponse {
  model_metadata: {
    algorithms: string[];
    sample_size: number;
    demo_data_included: boolean;
    validation_mae: number;
    overall_confidence: number;
    limitations: string;
  };
  historical_daily: { date: string; count: number }[];
  weekly_forecast: { date: string; predicted: number; lower: number; upper: number }[];
  category_forecasts: {
    category: string;
    observed_count: number;
    projected_next_7d: number;
    projected_next_30d: number;
    trend: string;
    confidence: number;
  }[];
  hotspots: HotspotItem[];
  recurring_issues: {
    ward: string;
    category: string;
    occurrences: number;
    avg_priority: number;
    open_count: number;
  }[];
  anomalies: {
    date: string;
    observed_reports: number;
    baseline_avg: number;
    z_score: number;
    note: string;
  }[];
  maintenance_recommendations: {
    ward: string;
    category: string;
    priority: string;
    occurrences: number;
    recommendation: string;
  }[];
}

interface DigitalTwinResponse {
  ward: string;
  infrastructure_health_index: number;
  active_incidents: IncidentItem[];
  open_complaints: ComplaintItem[];
  infrastructure_layers: {
    system: string;
    total_reports: number;
    unresolved: number;
    avg_priority: number;
    status: string;
  }[];
  maintenance_history: {
    id: number;
    title: string;
    category: string;
    resolved_at: string;
    notes: string;
  }[];
  summary_metrics: {
    total_observations: number;
    open: number;
    critical_open: number;
    resolved: number;
    reopened: number;
  };
  data_provenance: string;
}

interface WorkOrderItem {
  id: number;
  title: string;
  draft_text: string;
  estimated_crew: string;
  sla_deadline: string;
  status: string;
  missing_information: string[];
  recommended_actions: string[];
}

interface RoutingRec {
  recommended_department_id: number;
  recommended_department_name: string;
  reason: string;
  confidence: number;
  alternatives: { department_id: number; name: string; code: string; score: number; reason: string }[];
}

interface CopilotMsg {
  role: 'user' | 'assistant';
  text: string;
  sources?: { title: string; source: string }[];
  tools?: string[];
  followUps?: string[];
  structuredData?: {
    chartType?: string;
    chartTitle?: string;
    chartData?: Record<string, string | number>[];
  };
}

function priClass(level: string): string {
  if (level === 'Critical') return 'bg-[#EF4444] text-white';
  if (level === 'High') return 'bg-[#F59E0B] text-slate-950';
  if (level === 'Medium') return 'bg-[#06B6D4] text-slate-950';
  return 'bg-[#10B981] text-slate-950';
}

export default function AuthorityDashboard({
  user,
  onOpenFieldApp,
}: {
  user: AuthUser;
  onOpenFieldApp?: () => void;
}) {
  const [section, setSection] = useState<AuthSection>('overview');
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [complaints, setComplaints] = useState<ComplaintItem[]>([]);
  const [incidents, setIncidents] = useState<IncidentItem[]>([]);
  const [mergeReviews, setMergeReviews] = useState<MergeReviewItem[]>([]);
  const [depts, setDepts] = useState<DepartmentItem[]>([]);
  const [geo, setGeo] = useState<GeospatialResponse | null>(null);
  const [predictive, setPredictive] = useState<PredictiveResponse | null>(null);
  const [twin, setTwin] = useState<DigitalTwinResponse | null>(null);
  const [workOrders, setWorkOrders] = useState<WorkOrderItem[]>([]);
  const [slaMonitor, setSlaMonitor] = useState<{ items: SlaMonitorItem[]; escalations: SlaEscalationItem[] } | null>(null);
  const [slaAnalytics, setSlaAnalytics] = useState<SlaAnalyticsResponse | null>(null);
  const [pendingVerifications, setPendingVerifications] = useState<PendingVerificationItem[]>([]);
  const [verifyNotes, setVerifyNotes] = useState<Record<number, string>>({});
  const [delayDraft, setDelayDraft] = useState<{ complaintId: number | null; reason: string; revisedDate: string }>({
    complaintId: null,
    reason: '',
    revisedDate: '',
  });

  // Global Filters
  const [wardFilter, setWardFilter] = useState('All Wards');
  const [catFilter, setCatFilter] = useState('All');
  const [priFilter, setPriFilter] = useState('All');
  const [statusFilter, setStatusFilter] = useState('All');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [searchQ, setSearchQ] = useState('');

  // Map & Twin Controls
  const [mapMode, setMapMode] = useState<'map' | 'list'>('map');
  const [showHeatmap, setShowHeatmap] = useState(true);
  const [showClusters, setShowClusters] = useState(true);
  const [showBoundaries, setShowBoundaries] = useState(true);
  const [twinWard, setTwinWard] = useState(WARDS[0]);

  // Slide-over Complaint Management Drawer
  const [sel, setSel] = useState<ComplaintItem | null>(null);
  const [routingRec, setRoutingRec] = useState<RoutingRec | null>(null);
  const [draftWo, setDraftWo] = useState<WorkOrderItem | null>(null);
  const [action, setAction] = useState({
    status: 'In Progress',
    officer: '',
    deptId: '' as string | number,
    notes: '',
    inspectionDetails: '',
    internalNotes: '',
    expectedResolutionAt: '',
    progressUrl: '',
    prioOverride: '',
    prioReason: '',
    deptReason: '',
    afterUrl: '',
  });
  const [uploadingAfter, setUploadingAfter] = useState(false);

  // Copilot Drawer
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [chat, setChat] = useState<CopilotMsg[]>([
    {
      role: 'assistant',
      text: `Command Copilot ready (${user.role.toUpperCase()} • Scope: ${user.ward}). Ask about critical incidents, overdue SLAs, recurring drainage issues, department performance, or verified BBMP/BWSSB/BESCOM policies.`,
      followUps: [
        'Show critical incidents in my jurisdiction',
        'Identify recurring drainage problems',
        'Find incidents pending for more than seven days',
        'Compare department performance',
      ],
    },
  ]);
  const [cq, setCq] = useState('');
  const [cLoading, setCLoading] = useState(false);
  const [toast, setToast] = useState('');

  const loadAll = useCallback(async () => {
    const qs = new URLSearchParams();
    if (wardFilter !== 'All Wards') qs.set('ward', wardFilter);
    if (catFilter !== 'All') qs.set('category', catFilter);
    if (priFilter !== 'All') qs.set('priority', priFilter);
    if (dateFrom) qs.set('date_from', dateFrom);
    if (dateTo) qs.set('date_to', dateTo);
    const qStr = qs.toString() ? `?${qs.toString()}` : '';

    try {
      const [s, c, inc, mr, d, g, pr, wo, sm, sa, pv] = await Promise.all([
        apiFetch<StatsResponse>(`/api/stats${qStr}`),
        apiFetch<ComplaintItem[]>(`/api/complaints${qStr}`),
        apiFetch<IncidentItem[]>('/api/incidents'),
        apiFetch<MergeReviewItem[]>('/api/incidents/merge-reviews/pending'),
        apiFetch<DepartmentItem[]>('/api/departments'),
        apiFetch<GeospatialResponse>(`/api/geospatial${qStr}`),
        apiFetch<PredictiveResponse>('/api/predictive'),
        apiFetch<WorkOrderItem[]>('/api/work-orders'),
        apiFetch<{ items: SlaMonitorItem[]; escalations: SlaEscalationItem[] }>('/api/sla/monitor'),
        apiFetch<SlaAnalyticsResponse>('/api/sla/analytics'),
        apiFetch<PendingVerificationItem[]>('/api/resolution-verifications/pending'),
      ]);
      setStats(s);
      setComplaints(c);
      setIncidents(inc);
      setMergeReviews(mr);
      setDepts(d);
      setGeo(g);
      setPredictive(pr);
      setWorkOrders(wo);
      setSlaMonitor(sm);
      setSlaAnalytics(sa);
      setPendingVerifications(pv);
    } catch (e) {
      setToast(e instanceof Error ? e.message : 'Failed to load command centre data');
    }
  }, [wardFilter, catFilter, priFilter, dateFrom, dateTo]);

  const loadTwin = useCallback(async () => {
    try {
      const t = await apiFetch<DigitalTwinResponse>(
        `/api/digital-twin?ward=${encodeURIComponent(twinWard)}`
      );
      setTwin(t);
    } catch {
      // ignore
    }
  }, [twinWard]);

  useEffect(() => {
    const t = setTimeout(() => {
      void loadAll();
    }, 0);
    return () => clearTimeout(t);
  }, [loadAll]);

  useEffect(() => {
    const t = setTimeout(() => {
      void loadTwin();
    }, 0);
    return () => clearTimeout(t);
  }, [loadTwin]);

  useRealtimeTracking(true, () => {
    void loadAll();
  });

  const openComplaintDrawer = async (c: ComplaintItem) => {
    setSel(c);
    setDraftWo(null);
    setAction({
      status: c.status,
      officer: c.officer_name || '',
      deptId: c.department_id || '',
      notes: c.resolution_notes || '',
      inspectionDetails: '',
      internalNotes: c.internal_notes || '',
      expectedResolutionAt: c.expected_resolution_at ? c.expected_resolution_at.slice(0, 10) : '',
      progressUrl: '',
      prioOverride: '',
      prioReason: '',
      deptReason: '',
      afterUrl: '',
    });
    try {
      const rec = await apiFetch<RoutingRec>(`/api/complaints/${c.id}/routing`);
      setRoutingRec(rec);
    } catch {
      setRoutingRec(null);
    }
  };

  const handleAfterUpload = async (file: File | undefined, kind: 'after' | 'progress' = 'after') => {
    if (!file) return;
    setUploadingAfter(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await apiFetch<{ url: string }>('/api/media/upload?kind=image', {
        method: 'POST',
        body: fd,
      });
      if (kind === 'progress') {
        setAction((prev) => ({ ...prev, progressUrl: res.url }));
        setToast('Progress photo attached. Save Changes to publish to citizen timeline.');
      } else {
        setAction((prev) => ({ ...prev, afterUrl: res.url }));
        setToast('After-repair photo uploaded. Save Changes to run AI visual comparison.');
      }
    } catch (e) {
      setToast(e instanceof Error ? e.message : 'Upload failed');
    } finally {
      setUploadingAfter(false);
    }
  };

  const applyComplaintAction = async () => {
    if (!sel) return;
    if (action.status === 'Resolved' && !action.notes.trim()) {
      setToast('A resolution description is required when marking a complaint Resolved.');
      return;
    }
    try {
      const payload: Record<string, unknown> = {
        status: action.status,
        officer_name: action.officer,
        resolution_notes: action.notes,
      };
      if (action.inspectionDetails.trim()) payload.inspection_details = action.inspectionDetails.trim();
      if (action.internalNotes.trim()) payload.internal_notes = action.internalNotes.trim();
      if (action.expectedResolutionAt) payload.expected_resolution_at = `${action.expectedResolutionAt}T18:00:00Z`;
      if (action.progressUrl) payload.progress_photo_url = action.progressUrl;
      if (action.deptId) {
        payload.department_id = Number(action.deptId);
        if (action.deptReason) payload.department_override_reason = action.deptReason;
      }
      if (action.prioOverride) {
        payload.priority_score = Number(action.prioOverride);
        payload.priority_override_reason = action.prioReason;
      }
      if (action.afterUrl) {
        payload.after_image_url = action.afterUrl;
      }
      await apiFetch(`/api/complaints/${sel.id}`, {
        method: 'PUT',
        body: JSON.stringify(payload),
      });
      setToast(`Complaint ${sel.tracking_id || `#${sel.id}`} updated & citizen notified in real time.`);
      setSel(null);
      await loadAll();
    } catch (e) {
      setToast(e instanceof Error ? e.message : 'Update failed');
    }
  };

  const generateDraftWorkflow = async (complaintId: number) => {
    try {
      const wo = await apiFetch<WorkOrderItem>(`/api/complaints/${complaintId}/workflow`, {
        method: 'POST',
      });
      setDraftWo(wo);
      await loadAll();
    } catch (e) {
      setToast(e instanceof Error ? e.message : 'Workflow generation failed');
    }
  };

  const decideWorkOrder = async (woId: number, decision: 'approved' | 'rejected') => {
    try {
      const updated = await apiFetch<WorkOrderItem>(`/api/work-orders/${woId}/decide`, {
        method: 'POST',
        body: JSON.stringify({ decision }),
      });
      setDraftWo(updated);
      setToast(`Work Order #${woId} ${decision}.`);
      await loadAll();
    } catch (e) {
      setToast(e instanceof Error ? e.message : 'Decision failed');
    }
  };

  const verifyEvidenceHuman = async (complaintId: number, evidenceId: number, verified: boolean) => {
    try {
      await apiFetch(`/api/complaints/${complaintId}/verify-resolution`, {
        method: 'POST',
        body: JSON.stringify({
          evidence_id: evidenceId,
          verified,
          note: verified ? 'Verified by authorised officer' : 'Insufficient resolution, reopened',
        }),
      });
      setToast(verified ? 'Resolution verified by human officer.' : 'Resolution rejected & complaint reopened.');
      setSel(null);
      await loadAll();
    } catch (e) {
      setToast(e instanceof Error ? e.message : 'Verification failed');
    }
  };

  const decideMergeReview = async (
    reviewId: number,
    decision: 'approve' | 'reject' | 'merge' | 'separate'
  ) => {
    try {
      await apiFetch(`/api/incidents/merge-reviews/${reviewId}/decide`, {
        method: 'POST',
        body: JSON.stringify({ action: decision, note: `Officer action: ${decision}` }),
      });
      setToast(`Cluster review #${reviewId}: ${decision} recorded.`);
      await loadAll();
    } catch (e) {
      setToast(e instanceof Error ? e.message : 'Review decision failed');
    }
  };

  const updateIncidentStatus = async (incId: number, status: string) => {
    try {
      await apiFetch(`/api/incidents/${incId}`, {
        method: 'PUT',
        body: JSON.stringify({ status }),
      });
      setToast(`Incident #${incId} status set to ${status}.`);
      await loadAll();
    } catch (e) {
      setToast(e instanceof Error ? e.message : 'Incident update failed');
    }
  };

  const downloadCsv = async () => {
    const token = getStoredToken();
    const res = await fetch(apiUrl('/api/export/csv'), {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'janamitra_report.csv';
    a.click();
    URL.revokeObjectURL(url);
  };

  const askCopilot = async (question?: string) => {
    const qText = (question ?? cq).trim();
    if (!qText) return;
    setChat((prev) => [...prev, { role: 'user', text: qText }]);
    if (!question) setCq('');
    setCLoading(true);
    try {
      const res = await apiFetch<{
        conversation_id: number;
        answer: string;
        sources: { title: string; source: string }[];
        tools_used: string[];
        follow_ups: string[];
        structured_data?: CopilotMsg['structuredData'];
      }>('/api/copilot', {
        method: 'POST',
        body: JSON.stringify({ question: qText, conversation_id: conversationId }),
      });
      setConversationId(res.conversation_id);
      setChat((prev) => [
        ...prev,
        {
          role: 'assistant',
          text: res.answer,
          sources: res.sources,
          tools: res.tools_used,
          followUps: res.follow_ups,
          structuredData: res.structured_data,
        },
      ]);
    } catch (e) {
      setChat((prev) => [
        ...prev,
        { role: 'assistant', text: e instanceof Error ? e.message : 'Copilot error' },
      ]);
    } finally {
      setCLoading(false);
    }
  };

  const visibleComplaints = complaints.filter((c) => {
    if (statusFilter !== 'All' && c.status !== statusFilter) return false;
    if (searchQ.trim()) {
      const s = searchQ.toLowerCase();
      const hay = `${c.title} ${c.description} ${c.ward} ${c.address} ${c.category}`.toLowerCase();
      if (!hay.includes(s)) return false;
    }
    return true;
  });

  if (!stats) {
    return (
      <div className="cs-surface-muted rounded-[28px] p-6 border cs-border space-y-4">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <SkeletonCard lines={1} />
          <SkeletonCard lines={1} />
          <SkeletonCard lines={1} />
          <SkeletonCard lines={1} />
        </div>
        <SkeletonCard lines={5} />
      </div>
    );
  }

  return (
    <div className="cs-bg cs-text rounded-[28px] border cs-border overflow-hidden shadow-2xl">
      <div className="grid lg:grid-cols-[240px_1fr] min-h-[760px]">
        {/* THEME-AWARE SIDEBAR */}
        <aside className="cs-sidebar border-b lg:border-b-0 lg:border-r cs-border p-4 flex flex-col justify-between gap-4">
          <div className="space-y-4">
            <div className="px-2">
              <p className="text-[10px] font-bold tracking-widest cs-accent uppercase">
                Janamitra Command Centre
              </p>
              <h2 className="font-display font-extrabold text-base cs-text mt-0.5">{user.ward}</h2>
              <p className="text-[11px] cs-text-subtle capitalize">
                Role: {user.role} • {stats.liveRecords} live / {stats.demoRecords} demo
              </p>
            </div>

            <nav className="flex lg:flex-col gap-1.5 overflow-x-auto pb-1 lg:pb-0">
              {(
                [
                  ['overview', 'Analytics Overview', LayoutDashboard],
                  ['impact', 'Impact & Simulation', BarChart3],
                  ['collective', `Collective Intel (${stats.pendingMergeReviews})`, GitMerge],
                  ['sla', `SLA & Escalations (${slaMonitor?.escalations.filter((e) => !e.acknowledged).length || 0})`, Clock],
                  ['verification', `AI Verification (${pendingVerifications.filter((v) => !v.human_verified).length})`, FileCheck2],
                  ['geospatial', 'Map & Digital Twin', MapPin],
                  ['predictive', 'Predictive ML', TrendingUp],
                  ['complaints', `Complaints (${visibleComplaints.length})`, ClipboardList],
                ] as const
              ).map(([id, label, Icon]) => (
                <button
                  key={id}
                  onClick={() => setSection(id)}
                  className={`flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl text-xs font-bold whitespace-nowrap transition ${
                    section === id
                      ? 'bg-[#2563EB] text-white shadow-lg shadow-blue-600/25'
                      : 'cs-text-muted cs-hover'
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  {label}
                </button>
              ))}
            </nav>
          </div>

          <div className="space-y-2">
            {onOpenFieldApp && (
              <button
                onClick={onOpenFieldApp}
                className="w-full cs-btn-secondary border font-bold py-2.5 px-3 rounded-xl text-xs flex items-center justify-center gap-2"
              >
                <Wrench className="w-4 h-4 cs-accent" /> Open Field Officer App
              </button>
            )}
            <button
              onClick={() => setCopilotOpen(true)}
              className="w-full bg-gradient-to-r from-[#2563EB] to-[#06B6D4] text-white font-black py-3 px-4 rounded-xl text-xs flex items-center justify-center gap-2 shadow-lg shadow-cyan-500/20"
            >
              <Bot className="w-4 h-4" /> AI Authority Copilot
            </button>
            <div className="grid grid-cols-2 gap-2">
              <button
                onClick={downloadCsv}
                className="cs-btn-secondary border text-[11px] font-bold py-2 rounded-xl flex items-center justify-center gap-1"
              >
                <Download className="w-3.5 h-3.5" /> CSV
              </button>
              <button
                onClick={() => window.print()}
                className="cs-btn-secondary border text-[11px] font-bold py-2 rounded-xl flex items-center justify-center gap-1"
              >
                <Printer className="w-3.5 h-3.5" /> PDF
              </button>
            </div>
          </div>
        </aside>

        {/* MAIN COMMAND WORKSPACE */}
        <div className="p-4 sm:p-6 space-y-5 overflow-x-hidden">
          {toast && (
            <div className="cs-card border border-[#06B6D4]/40 text-sky-700 dark:text-cyan-200 rounded-2xl px-4 py-3 text-xs flex items-center justify-between">
              <span>{toast}</span>
              <button onClick={() => setToast('')} className="font-bold underline">
                Dismiss
              </button>
            </div>
          )}

          {/* Global Jurisdiction & Date Filters */}
          {section !== 'impact' && (
          <div className="cs-card border cs-border rounded-2xl p-3 flex flex-wrap items-center gap-2">
            <select
              value={wardFilter}
              onChange={(e) => setWardFilter(e.target.value)}
              className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs font-semibold"
            >
              <option>All Wards</option>
              {WARDS.map((w) => (
                <option key={w}>{w}</option>
              ))}
            </select>
            <select
              value={catFilter}
              onChange={(e) => setCatFilter(e.target.value)}
              className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs font-semibold"
            >
              <option value="All">All Categories</option>
              {stats.byCategory.map((c) => (
                <option key={c.name}>{c.name}</option>
              ))}
            </select>
            <select
              value={priFilter}
              onChange={(e) => setPriFilter(e.target.value)}
              className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs font-semibold"
            >
              <option value="All">All Priorities</option>
              <option>Critical</option>
              <option>High</option>
              <option>Medium</option>
              <option>Low</option>
            </select>
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="cs-surface-muted border cs-border rounded-xl px-2.5 py-1.5 text-xs"
              aria-label="Date from"
            />
            <input
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="cs-surface-muted border cs-border rounded-xl px-2.5 py-1.5 text-xs"
              aria-label="Date to"
            />
            {(wardFilter !== 'All Wards' || catFilter !== 'All' || priFilter !== 'All' || dateFrom || dateTo) && (
              <button
                onClick={() => {
                  setWardFilter('All Wards');
                  setCatFilter('All');
                  setPriFilter('All');
                  setDateFrom('');
                  setDateTo('');
                }}
                className="text-xs font-bold cs-accent px-2"
              >
                Reset
              </button>
            )}
          </div>
          )}

          {section === 'impact' && <ImpactDashboard user={user} />}

          {/* SECTION: OVERVIEW */}
          {section === 'overview' && (
            <div className="space-y-5">
              <div className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-8 gap-3">
                {[
                  { l: 'Total', v: stats.total, cls: 'cs-text' },
                  { l: 'Pending', v: stats.pending, cls: 'text-[#F59E0B]' },
                  { l: 'Critical', v: stats.critical, cls: 'text-[#EF4444]' },
                  { l: 'In Progress', v: stats.inProgress, cls: 'cs-accent' },
                  { l: 'Resolved', v: stats.resolved, cls: 'text-[#10B981]' },
                  { l: 'Reopened', v: stats.reopened, cls: 'text-[#EF4444]' },
                  { l: 'Avg Res (d)', v: stats.avgResolutionDays, cls: 'cs-text' },
                  { l: 'Clusters', v: stats.incidents, cls: 'text-[#2563EB]' },
                ].map((k, idx) => (
                  <div key={idx} className="cs-card border cs-border rounded-2xl p-3.5">
                    <p className={`text-2xl font-black ${k.cls}`}>{k.v}</p>
                    <p className="text-[11px] cs-text-subtle font-semibold mt-0.5">{k.l}</p>
                  </div>
                ))}
              </div>

              <div className="grid lg:grid-cols-3 gap-4">
                <div className="cs-card border cs-border rounded-2xl p-4">
                  <h3 className="font-bold text-sm mb-2 flex items-center gap-2">
                    <TrendingUp className="w-4 h-4 cs-accent" /> Daily Filing vs Resolution
                  </h3>
                  <ResponsiveContainer width="100%" height={200}>
                    <AreaChart data={stats.trend}>
                      <CartesianGrid stroke="var(--cs-chart-grid)" />
                      <XAxis dataKey="date" tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                      <YAxis tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                      <Tooltip contentStyle={{ background: 'var(--cs-chart-tooltip-bg)', border: '1px solid var(--cs-chart-tooltip-border)', color: 'var(--cs-text)', borderRadius: '12px' }} />
                      <Area type="monotone" dataKey="count" stroke="#2563EB" fill="#2563EB44" name="Filed" />
                      <Area type="monotone" dataKey="resolved" stroke="#10B981" fill="#10B98133" name="Resolved" />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>

                <div className="cs-card border cs-border rounded-2xl p-4">
                  <h3 className="font-bold text-sm mb-2">Category Distribution</h3>
                  <ResponsiveContainer width="100%" height={200}>
                    <PieChart>
                      <Pie
                        data={stats.byCategory}
                        dataKey="value"
                        nameKey="name"
                        outerRadius={70}
                        label={({ name, value }) => `${name} (${value})`}
                      >
                        {stats.byCategory.map((_, i) => (
                          <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip contentStyle={{ background: 'var(--cs-chart-tooltip-bg)', border: '1px solid var(--cs-chart-tooltip-border)', color: 'var(--cs-text)', borderRadius: '12px' }} />
                    </PieChart>
                  </ResponsiveContainer>
                </div>

                <div className="cs-card border cs-border rounded-2xl p-4">
                  <h3 className="font-bold text-sm mb-2">Priority Breakdown</h3>
                  <ResponsiveContainer width="100%" height={200}>
                    <BarChart data={stats.byPriority}>
                      <CartesianGrid stroke="var(--cs-chart-grid)" />
                      <XAxis dataKey="name" tick={{ fill: 'var(--cs-chart-tick)', fontSize: 11 }} />
                      <YAxis tick={{ fill: 'var(--cs-chart-tick)', fontSize: 11 }} />
                      <Tooltip contentStyle={{ background: 'var(--cs-chart-tooltip-bg)', border: '1px solid var(--cs-chart-tooltip-border)', color: 'var(--cs-text)', borderRadius: '12px' }} />
                      <Bar dataKey="value" fill="#F59E0B" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* Department & Officer Workload */}
              <div className="grid lg:grid-cols-2 gap-4">
                <div className="cs-card border cs-border rounded-2xl p-4">
                  <h3 className="font-bold text-sm mb-3">Department-Wise Workload & SLA</h3>
                  <ResponsiveContainer width="100%" height={210}>
                    <BarChart data={stats.departmentWorkload}>
                      <CartesianGrid stroke="var(--cs-chart-grid)" />
                      <XAxis dataKey="code" tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                      <YAxis tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                      <Tooltip contentStyle={{ background: 'var(--cs-chart-tooltip-bg)', border: '1px solid var(--cs-chart-tooltip-border)', color: 'var(--cs-text)', borderRadius: '12px' }} />
                      <Bar dataKey="open" fill="#2563EB" name="Open" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="resolved" fill="#10B981" name="Resolved" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>

                <div className="cs-card border cs-border rounded-2xl p-4 overflow-x-auto">
                  <h3 className="font-bold text-sm mb-3">Officer Workload (Authorized View)</h3>
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="cs-text-subtle border-b cs-border text-left">
                        <th className="py-2">Officer</th>
                        <th>Assigned</th>
                        <th>Open</th>
                        <th>Critical</th>
                        <th>Resolved</th>
                      </tr>
                    </thead>
                    <tbody>
                      {stats.officerWorkload.map((ow) => (
                        <tr key={ow.officer} className="border-b cs-border">
                          <td className="py-2 font-semibold">{ow.officer}</td>
                          <td>{ow.assigned}</td>
                          <td className="text-[#F59E0B] font-bold">{ow.open}</td>
                          <td className="text-[#EF4444] font-bold">{ow.critical}</td>
                          <td className="text-[#10B981] font-bold">{ow.resolved}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* SECTION: COLLECTIVE COMPLAINT INTELLIGENCE */}
          {section === 'collective' && (
            <div className="space-y-5">
              {/* Human Review Queue */}
              <div className="cs-card border cs-border rounded-2xl p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="font-black text-sm cs-accent flex items-center gap-2">
                      <GitMerge className="w-4 h-4" /> Uncertain Match Queue — Human Officer Review
                    </h3>
                    <p className="text-xs cs-text-subtle">
                      Matches between review and merge thresholds are never auto-merged on wording or proximity alone.
                    </p>
                  </div>
                </div>

                {mergeReviews.map((mr) => (
                  <div
                    key={mr.id}
                    className="cs-surface-muted border cs-border rounded-2xl p-4 space-y-3"
                  >
                    <div className="flex flex-wrap justify-between gap-2">
                      <div>
                        <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-[#2563EB]/20 cs-accent">
                          M = {mr.match_score.toFixed(2)} • {mr.status.toUpperCase()}
                        </span>
                        <h4 className="font-bold text-sm mt-1.5">
                          New Report #{mr.complaint_id}: {mr.complaint_title}
                        </h4>
                        <p className="text-xs cs-text-subtle mt-0.5">{mr.complaint_description}</p>
                        {mr.incident_title && (
                          <p className="text-xs text-amber-700 dark:text-amber-300 mt-1">
                            Candidate Cluster #{mr.candidate_incident_id}: {mr.incident_title} ({mr.incident_count} reports)
                          </p>
                        )}
                      </div>
                      <div className="text-right text-[11px] cs-text-subtle space-y-0.5">
                        <p>Semantic: <b>{mr.semantic_score}</b></p>
                        <p>Geo ({Math.round(mr.geo_distance_m)}m): <b>{mr.geo_score}</b></p>
                        <p>Category: <b>{mr.category_score}</b> | Time: <b>{mr.time_score}</b></p>
                      </div>
                    </div>

                    <p className="text-xs cs-text-muted cs-card rounded-xl p-2.5">
                      {mr.explanation}
                    </p>

                    <div className="flex flex-wrap gap-2">
                      <button
                        onClick={() => decideMergeReview(mr.id, 'approve')}
                        className="bg-[#10B981] text-slate-950 font-bold text-xs px-3.5 py-2 rounded-xl flex items-center gap-1"
                      >
                        <Check className="w-3.5 h-3.5" /> Approve & Merge
                      </button>
                      <button
                        onClick={() => decideMergeReview(mr.id, 'reject')}
                        className="bg-[#EF4444]/20 text-[#EF4444] border border-[#EF4444]/30 font-bold text-xs px-3.5 py-2 rounded-xl flex items-center gap-1"
                      >
                        <Ban className="w-3.5 h-3.5" /> Reject Match
                      </button>
                      <button
                        onClick={() => decideMergeReview(mr.id, 'separate')}
                        className="cs-surface-muted cs-text font-bold text-xs px-3.5 py-2 rounded-xl flex items-center gap-1"
                      >
                        <Scissors className="w-3.5 h-3.5" /> Separate Complaint
                      </button>
                    </div>
                  </div>
                ))}
                {mergeReviews.length === 0 && (
                  <p className="text-xs cs-text-subtle">No merge review records pending.</p>
                )}
              </div>

              {/* Consolidated Incidents */}
              <div>
                <h3 className="font-black text-sm mb-3">Consolidated Incidents & Combined Evidence</h3>
                <div className="grid md:grid-cols-2 gap-4">
                  {incidents.map((inc) => (
                    <div key={inc.id} className="cs-card border cs-border rounded-2xl p-4 space-y-3">
                      <div className="flex justify-between gap-2">
                        <span className={`text-[10px] font-black px-2.5 py-1 rounded-full ${priClass(inc.priority_level)}`}>
                          {inc.priority_level} {inc.priority_score}/100
                        </span>
                        <span className="text-xs font-bold cs-accent">
                          {inc.complaint_count} linked reports • {inc.affected_population} affected
                        </span>
                      </div>
                      <h4 className="font-bold text-sm">{inc.title}</h4>
                      <p className="text-xs cs-text-muted">{inc.summary}</p>
                      <p className="text-[11px] cs-text-subtle">
                        {inc.ward} • Dept: <b>{inc.department_name || 'Unassigned'}</b>
                      </p>

                      {inc.linked_complaints && inc.linked_complaints.length > 0 && (
                        <div className="cs-surface-muted rounded-xl p-2.5 space-y-1.5 max-h-36 overflow-y-auto">
                          <p className="text-[10px] font-bold cs-text-subtle uppercase">Combined Citizen Reports</p>
                          {inc.linked_complaints.map((lc) => (
                            <div key={lc.id} className="text-[11px] border-b cs-border pb-1 last:border-0">
                              <span className="font-semibold cs-text">#{lc.id} [{lc.original_language}]</span>{' '}
                              <span className="cs-text-muted">{lc.title}</span>
                              {lc.match_score && (
                                <span className="text-[#10B981] ml-1">(M={lc.match_score})</span>
                              )}
                            </div>
                          ))}
                        </div>
                      )}

                      <div className="flex gap-2">
                        <select
                          value={inc.status}
                          onChange={(e) => updateIncidentStatus(inc.id, e.target.value)}
                          className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs flex-1"
                        >
                          <option>Open</option>
                          <option>Under Investigation</option>
                          <option>Assigned</option>
                          <option>In Progress</option>
                          <option>Resolved</option>
                          <option>Closed</option>
                        </select>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* SECTION: SLA MONITORING & AUTOMATIC ESCALATION */}
          {section === 'sla' && slaMonitor && slaAnalytics && (
            <div className="space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="font-black text-base flex items-center gap-2">
                    <Clock className="w-5 h-5 cs-accent" /> SLA Monitoring &amp; 3-Level Escalation
                  </h3>
                  <p className="text-xs cs-text-subtle">
                    L1 Officer Reminder • L2 Supervisor Escalation • L3 Department Admin Escalation. Deadlines never auto-close open complaints.
                  </p>
                </div>
                <button
                  onClick={async () => {
                    const r = await apiFetch<{ evaluated: number; new_escalations: number }>('/api/sla/evaluate', {
                      method: 'POST',
                      body: JSON.stringify({ simulated_hours_ahead: 0 }),
                    });
                    setToast(`Evaluated ${r.evaluated} SLAs (${r.new_escalations} new escalations triggered).`);
                    await loadAll();
                  }}
                  className="bg-[#2563EB] text-white text-xs font-bold px-4 py-2.5 rounded-xl"
                >
                  Run SLA Check Now
                </button>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
                {[
                  { l: 'On Track', v: slaAnalytics.summary.on_track, c: 'cs-accent' },
                  { l: 'Due Soon', v: slaAnalytics.summary.due_soon, c: 'text-[#F59E0B]' },
                  { l: 'Overdue', v: slaAnalytics.summary.overdue, c: 'text-[#EF4444]' },
                  { l: 'Escalated', v: slaAnalytics.summary.escalated, c: 'text-[#EF4444]' },
                  { l: 'SLA Met', v: slaAnalytics.summary.met, c: 'text-[#10B981]' },
                ].map((k) => (
                  <div key={k.l} className="cs-card border cs-border rounded-2xl p-3.5">
                    <p className={`text-2xl font-black ${k.c}`}>{k.v}</p>
                    <p className="text-[11px] cs-text-subtle font-semibold">{k.l}</p>
                  </div>
                ))}
              </div>

              <div className="grid lg:grid-cols-2 gap-4">
                <div className="cs-card border cs-border rounded-2xl p-4">
                  <h4 className="font-bold text-sm mb-3">Department SLA Compliance (%)</h4>
                  <ResponsiveContainer width="100%" height={200}>
                    <BarChart data={slaAnalytics.by_department}>
                      <CartesianGrid stroke="var(--cs-chart-grid)" />
                      <XAxis dataKey="department" tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                      <YAxis domain={[0, 100]} tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                      <Tooltip contentStyle={{ background: 'var(--cs-chart-tooltip-bg)', border: '1px solid var(--cs-chart-tooltip-border)', color: 'var(--cs-text)', borderRadius: '12px' }} />
                      <Bar dataKey="compliance_pct" fill="#10B981" name="Compliance %" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>

                <div className="cs-card border cs-border rounded-2xl p-4 space-y-2 max-h-[260px] overflow-y-auto">
                  <h4 className="font-bold text-sm flex items-center gap-1.5">
                    <AlertTriangle className="w-4 h-4 text-[#EF4444]" /> Escalation Queue
                  </h4>
                  {slaMonitor.escalations.map((esc) => (
                    <div key={esc.id} className="cs-surface-muted border cs-border rounded-xl p-3 text-xs flex items-start justify-between gap-2">
                      <div>
                        <p className="font-bold text-[#EF4444]">
                          Level {esc.level} ({esc.notified_role.toUpperCase()}) • {esc.tracking_id}
                        </p>
                        <p className="cs-text-muted mt-0.5">{esc.reason}</p>
                      </div>
                      {!esc.acknowledged ? (
                        <button
                          onClick={async () => {
                            await apiFetch(`/api/sla/escalations/${esc.id}/ack`, { method: 'POST' });
                            await loadAll();
                          }}
                          className="bg-[#2563EB] text-white font-bold px-2.5 py-1 rounded-lg shrink-0"
                        >
                          Ack
                        </button>
                      ) : (
                        <span className="text-[10px] text-[#10B981] font-bold">Ack&apos;d</span>
                      )}
                    </div>
                  ))}
                  {slaMonitor.escalations.length === 0 && (
                    <p className="text-xs cs-text-subtle">No active escalations.</p>
                  )}
                </div>
              </div>

              {/* SLA Monitor Table & Delay Reason Editor */}
              <div className="cs-card border cs-border rounded-2xl p-4 space-y-3 overflow-x-auto">
                <h4 className="font-bold text-sm">Active SLA Deadlines &amp; Delay Notifications</h4>
                {delayDraft.complaintId && (
                  <div className="cs-surface-muted border border-[#F59E0B]/40 rounded-xl p-3 flex flex-wrap gap-2 text-xs">
                    <input
                      value={delayDraft.reason}
                      onChange={(e) => setDelayDraft({ ...delayDraft, reason: e.target.value })}
                      placeholder="Meaningful delay reason (sent to citizen)…"
                      className="flex-1 min-w-[200px] cs-card border cs-border rounded-lg px-3 py-2"
                    />
                    <input
                      type="date"
                      value={delayDraft.revisedDate}
                      onChange={(e) => setDelayDraft({ ...delayDraft, revisedDate: e.target.value })}
                      className="cs-card border cs-border rounded-lg px-3 py-2"
                    />
                    <button
                      onClick={async () => {
                        if (!delayDraft.complaintId || !delayDraft.reason || !delayDraft.revisedDate) return;
                        await apiFetch(`/api/sla/${delayDraft.complaintId}/delay`, {
                          method: 'POST',
                          body: JSON.stringify({
                            delay_reason: delayDraft.reason,
                            revised_resolution_at: `${delayDraft.revisedDate}T18:00:00Z`,
                          }),
                        });
                        setDelayDraft({ complaintId: null, reason: '', revisedDate: '' });
                        setToast('Delay reason & revised ETA sent to citizen.');
                        await loadAll();
                      }}
                      className="bg-[#F59E0B] text-slate-950 font-bold px-3 py-2 rounded-lg"
                    >
                      Save &amp; Notify Citizen
                    </button>
                  </div>
                )}
                <table className="w-full text-xs min-w-[740px]">
                  <thead>
                    <tr className="text-left cs-text-subtle border-b cs-border">
                      <th className="py-2">Tracking ID</th>
                      <th>Complaint</th>
                      <th>SLA Status</th>
                      <th>Elapsed / Remaining</th>
                      <th>Due Date</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {slaMonitor.items.slice(0, 20).map((it) => (
                      <tr key={it.id} className="border-b cs-border">
                        <td className="py-2.5 font-mono cs-accent">{it.tracking_id}</td>
                        <td className="pr-2">
                          <p className="font-semibold">{it.title}</p>
                          <p className="text-[10px] cs-text-subtle">{it.ward} • {it.department_name || 'Unassigned'}</p>
                        </td>
                        <td>
                          <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                            it.sla_status === 'Escalated' || it.sla_status === 'Overdue'
                              ? 'bg-[#EF4444]/20 text-[#EF4444]'
                              : it.sla_status === 'Due Soon'
                                ? 'bg-[#F59E0B]/20 text-[#F59E0B]'
                                : 'bg-[#10B981]/20 text-[#10B981]'
                          }`}>
                            {it.sla_status} {it.escalation_level ? `(L${it.escalation_level})` : ''}
                          </span>
                        </td>
                        <td>{it.elapsed_hours}h / {it.remaining_hours}h</td>
                        <td className="cs-text-muted">
                          {new Date(it.revised_resolution_at || it.resolution_due_at).toLocaleString('en-IN')}
                        </td>
                        <td>
                          <button
                            onClick={() =>
                              setDelayDraft({
                                complaintId: it.complaint_id,
                                reason: it.delay_reason || '',
                                revisedDate: '',
                              })
                            }
                            className="cs-accent font-bold hover:underline"
                          >
                            Record Delay
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* SECTION: AI-POWERED RESOLUTION VERIFICATION WORKSPACE */}
          {section === 'verification' && (
            <div className="space-y-4">
              <div>
                <h3 className="font-black text-base flex items-center gap-2">
                  <FileCheck2 className="w-5 h-5 text-[#10B981]" /> AI-Powered Resolution Verification Workspace
                </h3>
                <p className="text-xs cs-text-subtle">
                  AI compares before/after evidence and flags uncertain or duplicate submissions. Authorised human sign-off is always required.
                </p>
              </div>

              {pendingVerifications.map((pv) => (
                <div key={pv.id} className="cs-card border cs-border rounded-2xl p-4 space-y-3">
                  <div className="flex flex-wrap justify-between gap-2">
                    <div>
                      <span className="font-mono text-xs cs-accent font-bold">{pv.tracking_id}</span>
                      <h4 className="font-bold text-sm">{pv.title}</h4>
                      <p className="text-xs cs-text-subtle">
                        {pv.category} • {pv.ward} • Status: <b>{pv.complaint_status}</b>
                      </p>
                    </div>
                    <span className={`h-fit text-[11px] font-bold px-3 py-1 rounded-full ${
                      pv.human_verified
                        ? 'bg-[#10B981]/20 text-[#10B981]'
                        : pv.ai_status === 'likely_changed'
                          ? 'bg-[#06B6D4]/20 cs-accent'
                          : 'bg-[#F59E0B]/20 text-[#F59E0B]'
                    }`}>
                      {pv.human_verified ? 'HUMAN VERIFIED' : `AI: ${pv.ai_status} (${Math.round(pv.confidence * 100)}% conf)`}
                    </span>
                  </div>

                  <div className="grid sm:grid-cols-2 gap-3">
                    <div>
                      <p className="text-[10px] font-bold cs-text-subtle mb-1">ORIGINAL COMPLAINT PHOTO</p>
                      {pv.before_url ? (
                        <img src={pv.before_url} alt="Original" className="w-full h-40 object-cover rounded-xl border cs-border" />
                      ) : (
                        <div className="h-40 rounded-xl cs-surface-muted flex items-center justify-center text-xs cs-text-subtle">No before photo</div>
                      )}
                    </div>
                    <div>
                      <p className="text-[10px] font-bold cs-text-subtle mb-1">RESOLUTION PHOTO</p>
                      {pv.after_url ? (
                        <img src={pv.after_url} alt="Resolution" className="w-full h-40 object-cover rounded-xl border cs-border" />
                      ) : (
                        <div className="h-40 rounded-xl cs-surface-muted flex items-center justify-center text-xs cs-text-subtle">No after photo</div>
                      )}
                    </div>
                  </div>

                  <div className="cs-surface-muted border cs-border rounded-xl p-3 text-xs space-y-1">
                    <p className="cs-text"><b>AI Visual Analysis:</b> {pv.ai_visual_diff_summary}</p>
                    <p className="text-[11px] text-amber-700 dark:text-amber-300">
                      Limitations: {pv.limitations[0]}
                    </p>
                  </div>

                  {!pv.human_verified && (
                    user.role === 'officer' ? (
                      <div className="cs-surface-muted border cs-border rounded-xl p-3 text-xs text-amber-700 dark:text-amber-300 font-semibold">
                        Separation of duties: Supervisor or Admin sign-off is required to approve or reject resolution evidence.
                      </div>
                    ) : (
                    <div className="space-y-2">
                      <input
                        value={verifyNotes[pv.id] || ''}
                        onChange={(e) => setVerifyNotes({ ...verifyNotes, [pv.id]: e.target.value })}
                        placeholder="Verification remarks (recommended before approving or rejecting)…"
                        className="w-full cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs"
                      />
                      <div className="flex flex-wrap gap-2 text-xs">
                        {(
                          [
                            ['approve', 'Approve Resolution', 'bg-[#10B981] text-slate-950'],
                            ['reject', 'Reject Evidence', 'bg-[#EF4444] text-white'],
                            ['request_evidence', 'Request Additional Evidence', 'bg-[#F59E0B] text-slate-950'],
                            ['reopen', 'Reopen Complaint', 'bg-slate-700 dark:bg-slate-600 text-white'],
                          ] as const
                        ).map(([act, lbl, cls]) => (
                          <button
                            key={act}
                            onClick={async () => {
                              await apiFetch(`/api/complaints/${pv.complaint_id}/verify-resolution`, {
                                method: 'POST',
                                body: JSON.stringify({
                                  evidence_id: pv.id,
                                  verified: act === 'approve',
                                  action: act,
                                  note: verifyNotes[pv.id] || lbl,
                                }),
                              });
                              setToast(`${pv.tracking_id}: ${lbl} recorded.`);
                              await loadAll();
                            }}
                            className={`font-bold px-3.5 py-2 rounded-xl ${cls}`}
                          >
                            {lbl}
                          </button>
                        ))}
                      </div>
                    </div>
                    )
                  )}
                </div>
              ))}
              {pendingVerifications.length === 0 && (
                <p className="text-xs cs-text-subtle">No resolution evidence records found.</p>
              )}
            </div>
          )}

          {/* SECTION: GEOSPATIAL & CIVIC DIGITAL TWIN */}
          {section === 'geospatial' && geo && (
            <div className="space-y-5">
              <div className="cs-card border cs-border rounded-2xl p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-3 text-xs font-semibold">
                    <label className="flex items-center gap-1.5">
                      <input type="checkbox" checked={showClusters} onChange={(e) => setShowClusters(e.target.checked)} />
                      Marker Clustering
                    </label>
                    <label className="flex items-center gap-1.5">
                      <input type="checkbox" checked={showHeatmap} onChange={(e) => setShowHeatmap(e.target.checked)} />
                      Heatmap
                    </label>
                    <label className="flex items-center gap-1.5">
                      <input type="checkbox" checked={showBoundaries} onChange={(e) => setShowBoundaries(e.target.checked)} />
                      Jurisdiction Boundaries
                    </label>
                  </div>
                  <div className="flex gap-1 cs-surface-muted p-1 rounded-xl border cs-border text-xs font-bold">
                    <button
                      onClick={() => setMapMode('map')}
                      className={`px-3 py-1 rounded-lg ${mapMode === 'map' ? 'bg-[#2563EB] text-white' : 'cs-text-subtle'}`}
                    >
                      Map View
                    </button>
                    <button
                      onClick={() => setMapMode('list')}
                      className={`px-3 py-1 rounded-lg ${mapMode === 'list' ? 'bg-[#2563EB] text-white' : 'cs-text-subtle'}`}
                    >
                      Area Analytics List
                    </button>
                  </div>
                </div>

                {mapMode === 'map' ? (
                  <MapView
                    items={[...geo.incidents, ...geo.complaints]}
                    hotspots={geo.hotspots}
                    boundaries={geo.jurisdiction_boundaries}
                    showHeatmap={showHeatmap}
                    showClusters={showClusters}
                    showBoundaries={showBoundaries}
                    height="420px"
                  />
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="cs-text-subtle border-b cs-border text-left">
                          <th className="py-2">Ward / Area</th>
                          <th>Total</th>
                          <th>Open</th>
                          <th>Critical</th>
                          <th>Avg Priority</th>
                        </tr>
                      </thead>
                      <tbody>
                        {stats.areaAnalytics.map((a) => (
                          <tr key={a.ward} className="border-b cs-border">
                            <td className="py-2 font-bold">{a.ward}</td>
                            <td>{a.total}</td>
                            <td className="text-[#F59E0B]">{a.open}</td>
                            <td className="text-[#EF4444]">{a.critical}</td>
                            <td>{a.avg_priority}/100</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                <p className="text-[11px] cs-text-subtle">{geo.coordinate_disclaimer}</p>
              </div>

              {/* CIVIC DIGITAL TWIN */}
              {twin && (
                <div className="cs-card border border-[#2563EB]/40 rounded-2xl p-4 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <span className="text-[10px] font-bold uppercase tracking-widest cs-accent">
                        Civic Digital Twin
                      </span>
                      <h3 className="font-black text-base">Area Infrastructure & Maintenance Twin</h3>
                    </div>
                    <select
                      value={twinWard}
                      onChange={(e) => setTwinWard(e.target.value)}
                      className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs font-bold"
                    >
                      <option>All Wards</option>
                      {WARDS.map((w) => (
                        <option key={w}>{w}</option>
                      ))}
                    </select>
                  </div>

                  <div className="grid sm:grid-cols-4 gap-3">
                    <div className="cs-surface-muted rounded-xl p-3 border cs-border">
                      <p className="text-[11px] cs-text-subtle">Infrastructure Health</p>
                      <p className={`text-2xl font-black mt-1 ${twin.infrastructure_health_index >= 70 ? 'text-[#10B981]' : 'text-[#F59E0B]'}`}>
                        {twin.infrastructure_health_index}/100
                      </p>
                    </div>
                    <div className="cs-surface-muted rounded-xl p-3 border cs-border">
                      <p className="text-[11px] cs-text-subtle">Open Critical</p>
                      <p className="text-2xl font-black text-[#EF4444] mt-1">{twin.summary_metrics.critical_open}</p>
                    </div>
                    <div className="cs-surface-muted rounded-xl p-3 border cs-border">
                      <p className="text-[11px] cs-text-subtle">Active Issues</p>
                      <p className="text-2xl font-black cs-accent mt-1">{twin.summary_metrics.open}</p>
                    </div>
                    <div className="cs-surface-muted rounded-xl p-3 border cs-border">
                      <p className="text-[11px] cs-text-subtle">Maintained / Resolved</p>
                      <p className="text-2xl font-black text-[#10B981] mt-1">{twin.summary_metrics.resolved}</p>
                    </div>
                  </div>

                  <div className="grid md:grid-cols-2 gap-4">
                    <div className="cs-surface-muted rounded-xl p-3 border cs-border space-y-2">
                      <p className="text-xs font-bold cs-text-muted">Infrastructure Subsystem Health</p>
                      {twin.infrastructure_layers.map((layer) => (
                        <div key={layer.system} className="flex items-center justify-between text-xs border-b cs-border pb-1.5">
                          <span className="font-semibold">{layer.system}</span>
                          <span className="cs-text-subtle">
                            {layer.unresolved} open / {layer.total_reports} total •{' '}
                            <b className={layer.status === 'Strained' ? 'text-[#EF4444]' : 'text-[#10B981]'}>
                              {layer.status}
                            </b>
                          </span>
                        </div>
                      ))}
                    </div>

                    <div className="cs-surface-muted rounded-xl p-3 border cs-border space-y-2">
                      <p className="text-xs font-bold cs-text-muted">Verified Maintenance History</p>
                      {twin.maintenance_history.map((m) => (
                        <div key={m.id} className="text-xs border-b cs-border pb-1.5">
                          <p className="font-semibold text-[#10B981]">#{m.id} {m.title}</p>
                          <p className="text-[11px] cs-text-subtle">{m.notes}</p>
                        </div>
                      ))}
                      {twin.maintenance_history.length === 0 && (
                        <p className="text-xs cs-text-subtle">No resolved maintenance records in this ward yet.</p>
                      )}
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* SECTION: PREDICTIVE CIVIC INTELLIGENCE */}
          {section === 'predictive' && predictive && (
            <div className="space-y-5">
              <div className="bg-[#F59E0B]/10 border border-[#F59E0B]/30 rounded-2xl p-4 text-xs text-amber-800 dark:text-amber-200 space-y-1">
                <p className="font-black flex items-center gap-1.5">
                  <Activity className="w-4 h-4" /> Model Confidence: {Math.round(predictive.model_metadata.overall_confidence * 100)}% • MAE {predictive.model_metadata.validation_mae}
                </p>
                <p>Algorithms: {predictive.model_metadata.algorithms.join(' • ')}</p>
                <p className="text-amber-900 dark:text-amber-100/90">{predictive.model_metadata.limitations}</p>
              </div>

              <div className="grid lg:grid-cols-2 gap-4">
                <div className="cs-card border cs-border rounded-2xl p-4">
                  <h3 className="font-bold text-sm mb-2">7-Day Incident Volume Forecast (Ridge Regression)</h3>
                  <ResponsiveContainer width="100%" height={210}>
                    <AreaChart data={predictive.weekly_forecast}>
                      <CartesianGrid stroke="var(--cs-chart-grid)" />
                      <XAxis dataKey="date" tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                      <YAxis tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                      <Tooltip contentStyle={{ background: 'var(--cs-chart-tooltip-bg)', border: '1px solid var(--cs-chart-tooltip-border)', color: 'var(--cs-text)', borderRadius: '12px' }} />
                      <Area type="monotone" dataKey="upper" stroke="#06B6D4" fill="#06B6D422" name="Upper 95%" />
                      <Area type="monotone" dataKey="predicted" stroke="#2563EB" fill="#2563EB55" name="Forecast" />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>

                <div className="cs-card border cs-border rounded-2xl p-4 overflow-x-auto">
                  <h3 className="font-bold text-sm mb-2">Category-Wise Weekly & Monthly Projections</h3>
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="cs-text-subtle border-b cs-border text-left">
                        <th className="py-2">Category</th>
                        <th>Observed</th>
                        <th>7d Est.</th>
                        <th>30d Est.</th>
                        <th>Trend</th>
                        <th>Conf.</th>
                      </tr>
                    </thead>
                    <tbody>
                      {predictive.category_forecasts.map((cf) => (
                        <tr key={cf.category} className="border-b cs-border">
                          <td className="py-2 font-bold">{cf.category}</td>
                          <td>{cf.observed_count}</td>
                          <td>{cf.projected_next_7d}</td>
                          <td>{cf.projected_next_30d}</td>
                          <td className={cf.trend === 'Rising' ? 'text-[#EF4444]' : 'text-[#10B981]'}>{cf.trend}</td>
                          <td>{Math.round(cf.confidence * 100)}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="grid lg:grid-cols-2 gap-4">
                <div className="cs-card border cs-border rounded-2xl p-4 space-y-2">
                  <h3 className="font-bold text-sm">Preventive Infrastructure Maintenance Recommendations</h3>
                  {predictive.maintenance_recommendations.map((rec, i) => (
                    <div key={i} className="cs-surface-muted border cs-border rounded-xl p-3 text-xs">
                      <p className="font-bold cs-accent">
                        {rec.ward} — {rec.category} ({rec.occurrences} occurrences)
                      </p>
                      <p className="cs-text-muted mt-1">{rec.recommendation}</p>
                    </div>
                  ))}
                </div>

                <div className="cs-card border cs-border rounded-2xl p-4 space-y-2">
                  <h3 className="font-bold text-sm">Detected Spike Anomalies & DBSCAN Hotspots</h3>
                  {predictive.anomalies.map((an, i) => (
                    <div key={i} className="bg-[#EF4444]/10 border border-[#EF4444]/30 rounded-xl p-3 text-xs">
                      <p className="font-bold text-[#EF4444]">{an.date} • z = {an.z_score}</p>
                      <p className="cs-text">{an.note}</p>
                    </div>
                  ))}
                  {predictive.hotspots.map((hs) => (
                    <div key={hs.cluster_id} className="cs-surface-muted border cs-border rounded-xl p-3 text-xs">
                      <p className="font-bold text-amber-700 dark:text-amber-300">
                        Hotspot #{hs.cluster_id}: {hs.ward} ({hs.dominant_category})
                      </p>
                      <p className="cs-text-subtle">
                        {hs.report_count} reports within {hs.radius_m}m • Avg Priority {hs.avg_priority}/100
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* SECTION: COMPLAINTS & WORKFLOW ENGINE */}
          {section === 'complaints' && (
            <div className="space-y-4">
              <div className="cs-card border cs-border rounded-2xl p-4">
                <div className="flex flex-wrap gap-2 mb-4">
                  <div className="flex items-center gap-2 cs-surface-muted border cs-border rounded-xl px-3 flex-1 min-w-[200px]">
                    <Search className="w-4 h-4 cs-text-subtle" />
                    <input
                      value={searchQ}
                      onChange={(e) => setSearchQ(e.target.value)}
                      placeholder="Search title, ward, address…"
                      className="bg-transparent py-2 text-xs w-full"
                    />
                  </div>
                  <select
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value)}
                    className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs"
                  >
                    <option value="All">All Statuses</option>
                    <option>Submitted</option>
                    <option>Under Review</option>
                    <option>Department Assigned</option>
                    <option>Officer Assigned</option>
                    <option>Assigned</option>
                    <option>In Progress</option>
                    <option>Needs Information</option>
                    <option>Resolved</option>
                    <option>Verified</option>
                    <option>Reopened</option>
                    <option>Rejected</option>
                  </select>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-xs min-w-[760px]">
                    <thead>
                      <tr className="text-left cs-text-subtle border-b cs-border">
                        <th className="py-2">Tracking ID</th>
                        <th>Complaint</th>
                        <th>Category / Dept</th>
                        <th>Ward</th>
                        <th>Priority</th>
                        <th>Status</th>
                        <th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {visibleComplaints.map((c) => (
                        <tr key={c.id} className="border-b cs-border hover:bg-white/[0.02]">
                          <td className="py-3 font-mono text-[11px] cs-accent">{c.tracking_id || `#${c.id}`}</td>
                          <td className="py-3 pr-3">
                            <p className="font-bold cs-text">{c.title}</p>
                            <p className="text-[11px] cs-text-subtle">
                              {c.original_language} • {c.is_demo ? 'Demo' : 'Live'}
                              {c.incident_id ? ` • Incident #${c.incident_id}` : ''}
                            </p>
                          </td>
                          <td>
                            <span className="cs-surface-muted border cs-border px-2 py-0.5 rounded-full">
                              {c.category}
                            </span>
                            <p className="text-[10px] cs-text-subtle mt-0.5">{c.department_name || ''}</p>
                          </td>
                          <td className="cs-text-muted">{c.ward}</td>
                          <td>
                            <span className={`text-[10px] font-black px-2 py-0.5 rounded-full ${priClass(c.priority_level)}`}>
                              {c.priority_score} {c.priority_level}
                            </span>
                          </td>
                          <td className="font-semibold">{c.status}</td>
                          <td>
                            <button
                              onClick={() => openComplaintDrawer(c)}
                              className="bg-[#2563EB] text-white font-bold px-3 py-1.5 rounded-full text-[11px]"
                            >
                              Manage
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Pending Draft Work Orders */}
              {workOrders.length > 0 && (
                <div className="cs-card border cs-border rounded-2xl p-4 space-y-2">
                  <h3 className="font-bold text-sm flex items-center gap-2">
                    <Wrench className="w-4 h-4 cs-accent" /> Draft Work Orders (Human Approval Required)
                  </h3>
                  <div className="grid md:grid-cols-2 gap-3">
                    {workOrders.slice(0, 4).map((wo) => (
                      <div key={wo.id} className="cs-surface-muted border cs-border rounded-xl p-3 text-xs space-y-2">
                        <div className="flex justify-between">
                          <span className="font-bold">{wo.title}</span>
                          <span className="text-[10px] uppercase font-bold cs-accent">{wo.status}</span>
                        </div>
                        <p className="cs-text-subtle">{wo.estimated_crew}</p>
                        {wo.status === 'draft_pending_approval' && (
                          <div className="flex gap-2">
                            <button
                              onClick={() => decideWorkOrder(wo.id, 'approved')}
                              className="bg-[#10B981] text-slate-950 font-bold px-3 py-1 rounded-lg"
                            >
                              Approve Work Order
                            </button>
                            <button
                              onClick={() => decideWorkOrder(wo.id, 'rejected')}
                              className="bg-[#EF4444]/20 text-[#EF4444] font-bold px-3 py-1 rounded-lg"
                            >
                              Reject
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* SLIDE-OVER MANAGE COMPLAINT DRAWER */}
      {sel && (
        <div
          className="fixed inset-0 bg-black/75 backdrop-blur-sm z-50 flex justify-end"
          onClick={() => setSel(null)}
        >
          <motion.div
            initial={{ x: 420 }}
            animate={{ x: 0 }}
            onClick={(e) => e.stopPropagation()}
            className="cs-sidebar w-full max-w-xl h-full overflow-y-auto p-5 border-l cs-border space-y-4"
          >
            <div className="flex items-center justify-between border-b cs-border pb-3">
              <div>
                <span className="font-mono text-[11px] cs-accent font-bold">{sel.tracking_id || `#${sel.id}`}</span>
                <h3 className="font-black text-base">Manage Complaint #{sel.id}</h3>
              </div>
              <button onClick={() => setSel(null)} aria-label="Close drawer">
                <X className="w-5 h-5" />
              </button>
            </div>

            {sel.status === 'Reopened' && (
              <div className="bg-[#EF4444]/15 border border-[#EF4444]/40 rounded-2xl p-3 text-xs text-red-800 dark:text-red-200">
                <b>Citizen Reopened Complaint (Reopen #{sel.reopen_count || 1}):</b> Please review citizen feedback, inspect site, and assign crew.
              </div>
            )}

            <div>
              <p className="font-bold text-sm">{sel.title}</p>
              <p className="text-xs cs-text-muted mt-1">{sel.description}</p>
              {sel.translated_text && sel.original_language !== 'English' && (
                <p className="text-xs cs-accent mt-1">
                  [{sel.original_language} → EN]: {sel.translated_text}
                </p>
              )}
              {sel.image_url && (
                <img src={sel.image_url} alt="Before evidence" className="w-full h-40 object-cover rounded-xl mt-2 border cs-border" />
              )}
            </div>

            {/* Explainable Priority Factors */}
            <div className="cs-card border cs-border rounded-2xl p-3.5 space-y-2">
              <p className="text-xs font-black cs-accent flex items-center gap-1.5">
                <ShieldCheck className="w-4 h-4" /> Explainable Priority: {sel.priority_score}/100 ({sel.priority_level})
              </p>
              {sel.priority_factors && (
                <div className="grid grid-cols-2 gap-2 text-[11px]">
                  {[
                    ['Safety', sel.priority_factors.safety],
                    ['Public Impact', sel.priority_factors.publicImpact],
                    ['Reports', sel.priority_factors.reports],
                    ['Duration', sel.priority_factors.duration],
                    ['Infrastructure', sel.priority_factors.infrastructure],
                    ['Evidence/Conf.', sel.priority_factors.confidence],
                  ].map(([k, v]) => (
                    <div key={String(k)}>
                      <div className="flex justify-between cs-text-muted">
                        <span>{k}</span>
                        <b>{v ?? 50}</b>
                      </div>
                      <div className="h-1.5 cs-surface-muted rounded-full mt-0.5">
                        <div
                          className="h-1.5 bg-[#06B6D4] rounded-full"
                          style={{ width: `${Math.min(100, Number(v ?? 50))}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Intelligent Department Routing */}
            {routingRec && (
              <div className="cs-card border cs-border rounded-2xl p-3.5 text-xs space-y-1.5">
                <p className="font-black text-[#10B981]">
                  AI Recommended Dept: {routingRec.recommended_department_name} ({Math.round(routingRec.confidence * 100)}%)
                </p>
                <p className="cs-text-muted">{routingRec.reason}</p>
                {routingRec.alternatives.length > 0 && (
                  <p className="cs-text-subtle">
                    Alternatives: {routingRec.alternatives.map((a) => a.name).join(' • ')}
                  </p>
                )}
              </div>
            )}

            {/* Intelligent Workflow Recommendation Button */}
            <div className="cs-card border cs-border rounded-2xl p-3.5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold cs-text flex items-center gap-1.5">
                  <Sparkles className="w-4 h-4 cs-accent" /> Workflow & Draft Work Order
                </span>
                <button
                  onClick={() => generateDraftWorkflow(sel.id)}
                  className="bg-[#2563EB] text-white text-[11px] font-bold px-3 py-1.5 rounded-lg"
                >
                  Generate Draft
                </button>
              </div>
              {draftWo && (
                <div className="cs-surface-muted rounded-xl p-3 text-[11px] space-y-2 border cs-border">
                  <pre className="whitespace-pre-wrap font-sans cs-text-muted">{draftWo.draft_text}</pre>
                  {draftWo.status === 'draft_pending_approval' && (
                    <div className="flex gap-2">
                      <button
                        onClick={() => decideWorkOrder(draftWo.id, 'approved')}
                        className="bg-[#10B981] text-slate-950 font-bold px-3 py-1.5 rounded-lg"
                      >
                        Approve Work Order
                      </button>
                      <button
                        onClick={() => decideWorkOrder(draftWo.id, 'rejected')}
                        className="bg-[#EF4444]/20 text-[#EF4444] font-bold px-3 py-1.5 rounded-lg"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* AI Resolution Verification Evidence */}
            {sel.resolution_evidence && sel.resolution_evidence.length > 0 && (
              <div className="cs-card border border-emerald-500/30 rounded-2xl p-3.5 space-y-2 text-xs">
                <p className="font-black text-[#10B981] flex items-center gap-1.5">
                  <FileCheck2 className="w-4 h-4" /> AI Resolution Verification (Human Sign-off Required)
                </p>
                {sel.resolution_evidence.map((ev) => (
                  <div key={ev.id} className="space-y-2">
                    <div className="grid grid-cols-2 gap-2">
                      {ev.before_url && <img src={ev.before_url} alt="Before" className="h-24 w-full object-cover rounded-lg" />}
                      {ev.after_url && <img src={ev.after_url} alt="After" className="h-24 w-full object-cover rounded-lg" />}
                    </div>
                    <p className="cs-text-muted">
                      <b>AI Status ({ev.ai_status}):</b> {ev.ai_visual_diff_summary}
                    </p>
                    {!ev.human_verified ? (
                      <div className="flex gap-2">
                        <button
                          onClick={() => verifyEvidenceHuman(sel.id, ev.id, true)}
                          className="bg-[#10B981] text-slate-950 font-bold px-3 py-1.5 rounded-lg"
                        >
                          Human Verify ✓
                        </button>
                        <button
                          onClick={() => verifyEvidenceHuman(sel.id, ev.id, false)}
                          className="bg-[#EF4444] text-white font-bold px-3 py-1.5 rounded-lg"
                        >
                          Reject & Reopen
                        </button>
                      </div>
                    ) : (
                      <p className="text-[#10B981] font-bold">Verified by human reviewer</p>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* Update Form */}
            <div className="space-y-3 text-xs">
              <div>
                <label className="font-bold cs-text-subtle">STATUS (VALID TRANSITIONS ENFORCED)</label>
                <select
                  value={action.status}
                  onChange={(e) => setAction({ ...action, status: e.target.value })}
                  className="mt-1 w-full cs-surface-muted border cs-border rounded-xl px-3 py-2.5"
                >
                  <option>Submitted</option>
                  <option>Under Review</option>
                  <option>Department Assigned</option>
                  <option>Officer Assigned</option>
                  <option>Assigned</option>
                  <option>In Progress</option>
                  <option>Needs Information</option>
                  <option>Resolved</option>
                  <option>Rejected</option>
                  <option>Reopened</option>
                </select>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="font-bold cs-text-subtle">DEPARTMENT ASSIGNMENT</label>
                  <select
                    value={action.deptId}
                    onChange={(e) => setAction({ ...action, deptId: e.target.value })}
                    className="mt-1 w-full cs-surface-muted border cs-border rounded-xl px-3 py-2.5"
                  >
                    <option value="">Keep current</option>
                    {depts.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="font-bold cs-text-subtle">EXPECTED RESOLUTION DATE</label>
                  <input
                    type="date"
                    value={action.expectedResolutionAt}
                    onChange={(e) => setAction({ ...action, expectedResolutionAt: e.target.value })}
                    className="mt-1 w-full cs-surface-muted border cs-border rounded-xl px-3 py-2"
                  />
                </div>
              </div>
              <input
                value={action.officer}
                onChange={(e) => setAction({ ...action, officer: e.target.value })}
                placeholder="Assigned officer name"
                className="w-full cs-surface-muted border cs-border rounded-xl px-3 py-2.5"
              />
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="number"
                  min={1}
                  max={100}
                  value={action.prioOverride}
                  onChange={(e) => setAction({ ...action, prioOverride: e.target.value })}
                  placeholder="Override Priority (1-100)"
                  className="cs-surface-muted border cs-border rounded-xl px-3 py-2.5"
                />
                <input
                  value={action.prioReason}
                  onChange={(e) => setAction({ ...action, prioReason: e.target.value })}
                  placeholder="Mandatory override reason"
                  className="cs-surface-muted border cs-border rounded-xl px-3 py-2.5"
                />
              </div>
              <textarea
                rows={2}
                value={action.inspectionDetails}
                onChange={(e) => setAction({ ...action, inspectionDetails: e.target.value })}
                placeholder="Public inspection / field progress update (visible to citizen)…"
                className="w-full cs-surface-muted border cs-border rounded-xl px-3 py-2.5"
              />
              <textarea
                rows={2}
                value={action.notes}
                onChange={(e) => setAction({ ...action, notes: e.target.value })}
                placeholder="Public remarks / resolution description (required if marking Resolved)…"
                className="w-full cs-surface-muted border cs-border rounded-xl px-3 py-2.5"
              />
              <textarea
                rows={2}
                value={action.internalNotes}
                onChange={(e) => setAction({ ...action, internalNotes: e.target.value })}
                placeholder="Internal administrative notes (private — hidden from citizens)…"
                className="w-full cs-surface-muted border border-amber-500/30 rounded-xl px-3 py-2.5"
              />
              <div className="grid grid-cols-2 gap-2">
                <label className="flex items-center gap-2 cs-surface-muted border cs-border px-3 py-2.5 rounded-xl cursor-pointer font-semibold">
                  <Upload className="w-4 h-4 text-[#2563EB]" />
                  {uploadingAfter ? 'Uploading…' : action.progressUrl ? 'Progress Photo ✓' : 'Progress Photo'}
                  <input
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    className="hidden"
                    onChange={(e) => handleAfterUpload(e.target.files?.[0], 'progress')}
                  />
                </label>
                <label className="flex items-center gap-2 cs-surface-muted border cs-border px-3 py-2.5 rounded-xl cursor-pointer font-semibold">
                  <Upload className="w-4 h-4 cs-accent" />
                  {uploadingAfter ? 'Uploading…' : action.afterUrl ? 'After Evidence ✓' : 'After Evidence'}
                  <input
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    className="hidden"
                    onChange={(e) => handleAfterUpload(e.target.files?.[0], 'after')}
                  />
                </label>
              </div>
              <button
                onClick={applyComplaintAction}
                className="w-full bg-[#10B981] text-slate-950 font-black py-3 rounded-xl"
              >
                Save Changes & Notify Citizen
              </button>
            </div>
          </motion.div>
        </div>
      )}

      {/* AI AUTHORITY COPILOT DRAWER */}
      {copilotOpen && (
        <div className="fixed inset-0 bg-black/75 z-50 flex justify-end" onClick={() => setCopilotOpen(false)}>
          <motion.div
            initial={{ x: 440 }}
            animate={{ x: 0 }}
            onClick={(e) => e.stopPropagation()}
            className="cs-sidebar w-full max-w-lg h-full flex flex-col border-l cs-border"
          >
            <div className="p-4 border-b cs-border flex items-center justify-between">
              <div>
                <h3 className="font-black text-sm flex items-center gap-2">
                  <Bot className="w-4 h-4 cs-accent" /> AI Authority Copilot (RAG + Safe Tools)
                </h3>
                <p className="text-[11px] cs-text-subtle">
                  Permission-scoped • Conversational memory • No unrestricted SQL
                </p>
              </div>
              <button onClick={() => setCopilotOpen(false)} aria-label="Close Copilot">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-3">
              {chat.map((m, idx) => (
                <div
                  key={idx}
                  className={`rounded-2xl p-3.5 text-xs whitespace-pre-wrap space-y-2 ${
                    m.role === 'user'
                      ? 'bg-[#2563EB] text-white ml-10'
                      : 'cs-card border cs-border mr-4'
                  }`}
                >
                  <p>{m.text}</p>
                  {m.structuredData?.chartData && m.structuredData.chartData.length > 0 && (
                    <div className="cs-surface-muted rounded-xl p-2.5 border cs-border">
                      <p className="text-[10px] font-bold cs-accent mb-1">
                        {m.structuredData.chartTitle}
                      </p>
                      <ResponsiveContainer width="100%" height={130}>
                        <BarChart data={m.structuredData.chartData}>
                          <XAxis dataKey="name" tick={{ fill: 'var(--cs-chart-tick)', fontSize: 9 }} />
                          <YAxis tick={{ fill: 'var(--cs-chart-tick)', fontSize: 9 }} />
                          <Bar
                            dataKey={m.structuredData.chartData[0].value !== undefined ? 'value' : 'open'}
                            fill="#06B6D4"
                            radius={[4, 4, 0, 0]}
                          />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                  {m.sources && m.sources.length > 0 && (
                    <div className="pt-2 border-t cs-border text-[11px] cs-accent">
                      Sources: {m.sources.map((s) => `${s.title} (${s.source})`).join(' • ')}
                    </div>
                  )}
                  {m.tools && m.tools.length > 0 && (
                    <p className="text-[10px] cs-text-subtle">Tools: {m.tools.join(', ')}</p>
                  )}
                  {m.followUps && m.followUps.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {m.followUps.map((f) => (
                        <button
                          key={f}
                          onClick={() => askCopilot(f)}
                          className="text-[10px] font-bold cs-surface-muted hover:cs-surface-muted border cs-border px-2.5 py-1 rounded-full cs-text"
                        >
                          {f}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
              {cLoading && (
                <p className="text-xs cs-accent animate-pulse">
                  Copilot running permission-aware tools & RAG search…
                </p>
              )}
            </div>

            <div className="p-3 border-t cs-border flex gap-2">
              <input
                value={cq}
                onChange={(e) => setCq(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && askCopilot()}
                placeholder="Ask Copilot (e.g., Summarise this week's complaints)…"
                className="flex-1 cs-surface-muted border cs-border rounded-xl px-3 py-2.5 text-xs"
              />
              <button
                onClick={() => askCopilot()}
                className="bg-[#2563EB] text-white px-4 rounded-xl font-bold"
              >
                <Send className="w-4 h-4" />
              </button>
            </div>
          </motion.div>
        </div>
      )}
    </div>
  );
}
