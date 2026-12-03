import { useCallback, useEffect, useState } from 'react';
import {
  BarChart3,
  CheckCircle2,
  Clock,
  Download,
  Filter,
  GitMerge,
  Layers,
  Printer,
  RefreshCw,
  Sliders,
  Sparkles,
  TrendingUp,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiFetch, apiUrl, AuthUser, getStoredToken } from '../lib/api';

interface ImpactSimulationPayload {
  is_simulated_projection: boolean;
  strategy: 'balanced' | 'critical_first' | 'sla_deadline_first' | 'cluster_first';
  strategyLabel: string;
  strategyDescription: string;
  parameters: {
    staff_multiplier: number;
    extra_officers_per_dept: number;
    daily_cases_per_officer: number;
  };
  baseline: {
    openWorkload: number;
    effectiveOfficers: number;
    avgResponseHours: number;
    avgResolutionHours: number;
    estimatedClearanceDays: number;
    slaAtRiskCount: number;
  };
  simulated: {
    openWorkload: number;
    effectiveOfficers: number;
    projectedResponseHours: number;
    projectedResolutionHours: number;
    projectedClearanceDays: number;
    projectedSlaAtRiskCount: number;
    responseDeltaPct: number;
    clearanceDeltaDays: number;
  };
  byDepartment: {
    department: string;
    code: string;
    openComplaints: number;
    baseOfficers: number;
    simOfficers: number;
    baseClearanceDays: number;
    simClearanceDays: number;
  }[];
  projectionCurve: {
    day: string;
    baselinePending: number;
    simulatedPending: number;
  }[];
  methodology: string;
}

interface ImpactAnalyticsResponse {
  provenance: {
    totalRecords: number;
    liveRecords: number;
    demoRecords: number;
    dataModeApplied: 'all' | 'live' | 'demo';
    note: string;
  };
  summary: {
    totalComplaints: number;
    consolidatedIncidents: number;
    clusterLinkedComplaints: number;
    potentialDuplicatesIdentified: number;
    mergeReviewsPending: number;
    mergeReviewsApproved: number;
    mergeReviewsRejected: number;
    mergeReviewsSeparated: number;
    uniqueIssuesAfterConsolidation: number;
    consolidationDelta: number;
    consolidationReductionPct: number;
    pendingComplaints: number;
    resolvedComplaints: number;
    avgResolutionHours: number;
    avgResolutionDays: number;
    slaCompliancePct: number;
    slaOverdueCount: number;
    slaEscalatedCount: number;
    slaTotalTracked: number;
  };
  complaintsVsIncidents: { metric: string; count: number; live: number; demo: number }[];
  wardDistribution: {
    ward: string;
    shortWard: string;
    total: number;
    pending: number;
    resolved: number;
    critical: number;
    incidents: number;
    live: number;
    demo: number;
  }[];
  departmentWorkload: {
    id: number;
    name: string;
    code: string;
    total: number;
    pending: number;
    resolved: number;
    critical: number;
    officers: number;
    sla_hours: number;
  }[];
  slaBreakdown: {
    total: number;
    on_track: number;
    due_soon: number;
    overdue: number;
    escalated: number;
    met: number;
    compliance_pct: number;
    chartData: { status: string; count: number; color: string }[];
  };
  monthlyTrends: {
    month: string;
    monthLabel: string;
    submitted: number;
    resolved: number;
    liveSubmitted: number;
    demoSubmitted: number;
  }[];
  priorityDistribution: {
    level: string;
    complaints: number;
    incidents: number;
    pending: number;
    color: string;
  }[];
  baselineSimulation: ImpactSimulationPayload;
  filterOptions: {
    wards: string[];
    departments: { id: number; name: string; code: string }[];
    categories: string[];
    priorities: string[];
  };
}

const TOOLTIP_STYLE = {
  background: 'var(--cs-chart-tooltip-bg)',
  border: '1px solid var(--cs-chart-tooltip-border)',
  color: 'var(--cs-text)',
  borderRadius: '12px',
  fontSize: '12px',
};

export default function ImpactDashboard({ user }: { user: AuthUser }) {
  const [ward, setWard] = useState('All Wards');
  const [departmentId, setDepartmentId] = useState<string>('all');
  const [category, setCategory] = useState('All');
  const [priority, setPriority] = useState('All');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [dataMode, setDataMode] = useState<'all' | 'live' | 'demo'>('all');

  const [data, setData] = useState<ImpactAnalyticsResponse | null>(null);
  const [simulation, setSimulation] = useState<ImpactSimulationPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [simulating, setSimulating] = useState(false);
  const [error, setError] = useState('');

  // What-if parameters
  const [staffMultiplier, setStaffMultiplier] = useState(1.25);
  const [extraOfficers, setExtraOfficers] = useState(0);
  const [strategy, setStrategy] = useState<'balanced' | 'critical_first' | 'sla_deadline_first' | 'cluster_first'>('critical_first');
  const [dailyCasesPerOfficer, setDailyCasesPerOfficer] = useState(1.2);

  const buildFilterQuery = useCallback(() => {
    const qs = new URLSearchParams();
    if (ward !== 'All Wards') qs.set('ward', ward);
    if (departmentId !== 'all') qs.set('department_id', departmentId);
    if (category !== 'All') qs.set('category', category);
    if (priority !== 'All') qs.set('priority', priority);
    if (dateFrom) qs.set('date_from', dateFrom);
    if (dateTo) qs.set('date_to', dateTo);
    qs.set('data_mode', dataMode);
    return qs.toString();
  }, [ward, departmentId, category, priority, dateFrom, dateTo, dataMode]);

  const loadImpact = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const q = buildFilterQuery();
      const res = await apiFetch<ImpactAnalyticsResponse>(`/api/impact?${q}`);
      setData(res);

      // Run current simulation sliders against filtered slice
      const simRes = await apiFetch<ImpactSimulationPayload>('/api/impact/simulate', {
        method: 'POST',
        body: JSON.stringify({
          ward: ward === 'All Wards' ? null : ward,
          department_id: departmentId === 'all' ? null : Number(departmentId),
          category: category === 'All' ? null : category,
          priority: priority === 'All' ? null : priority,
          date_from: dateFrom || null,
          date_to: dateTo || null,
          data_mode: dataMode,
          staff_multiplier: staffMultiplier,
          extra_officers_per_dept: extraOfficers,
          strategy,
          daily_cases_per_officer: dailyCasesPerOfficer,
        }),
      });
      setSimulation(simRes);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to load Impact & Simulation analytics');
    } finally {
      setLoading(false);
    }
  }, [
    buildFilterQuery,
    ward,
    departmentId,
    category,
    priority,
    dateFrom,
    dateTo,
    dataMode,
    staffMultiplier,
    extraOfficers,
    strategy,
    dailyCasesPerOfficer,
  ]);

  useEffect(() => {
    const t = setTimeout(() => {
      void loadImpact();
    }, 0);
    return () => clearTimeout(t);
  }, [loadImpact]);

  const runSimulationOnly = async () => {
    setSimulating(true);
    setError('');
    try {
      const simRes = await apiFetch<ImpactSimulationPayload>('/api/impact/simulate', {
        method: 'POST',
        body: JSON.stringify({
          ward: ward === 'All Wards' ? null : ward,
          department_id: departmentId === 'all' ? null : Number(departmentId),
          category: category === 'All' ? null : category,
          priority: priority === 'All' ? null : priority,
          date_from: dateFrom || null,
          date_to: dateTo || null,
          data_mode: dataMode,
          staff_multiplier: staffMultiplier,
          extra_officers_per_dept: extraOfficers,
          strategy,
          daily_cases_per_officer: dailyCasesPerOfficer,
        }),
      });
      setSimulation(simRes);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Simulation failed');
    } finally {
      setSimulating(false);
    }
  };

  const exportImpactCsv = async () => {
    try {
      const token = getStoredToken();
      const q = buildFilterQuery();
      const res = await fetch(apiUrl(`/api/export/csv?${q}`), {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error('CSV export failed');
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `civicsense_impact_${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to download CSV export');
    }
  };

  const resetFilters = () => {
    setWard('All Wards');
    setDepartmentId('all');
    setCategory('All');
    setPriority('All');
    setDateFrom('');
    setDateTo('');
    setDataMode('all');
  };

  if (loading && !data) {
    return (
      <div className="cs-card border cs-border rounded-2xl p-10 text-center space-y-2" role="status">
        <RefreshCw className="w-6 h-6 animate-spin cs-accent mx-auto" />
        <p className="text-sm font-bold cs-text">Loading Impact &amp; What-If Simulation Analytics…</p>
        <p className="text-xs cs-text-subtle">Computing aggregations from live database &amp; SLA records.</p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Header + Data Provenance Legend + Export Buttons */}
      <div className="cs-card border cs-border rounded-2xl p-4 sm:p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-black text-lg cs-text flex items-center gap-2">
              <BarChart3 className="w-5 h-5 cs-accent" /> Civic Impact &amp; What-If Simulation Console
            </h2>
            <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30">
              {data?.provenance.liveRecords ?? 0} Real Live Records
            </span>
            <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-800 dark:text-amber-300 border border-amber-500/30">
              {data?.provenance.demoRecords ?? 0} Synthetic Demo Records
            </span>
            <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-[#2563EB]/15 text-[#2563EB] dark:text-cyan-300 border border-[#2563EB]/30">
              What-If = Simulated Projection
            </span>
          </div>
          <p className="text-xs cs-text-subtle">
            Jurisdiction: <b>{user.ward}</b> ({user.role}) • {data?.provenance.note}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void loadImpact()}
            className="cs-btn-secondary border text-xs font-bold px-3 py-2 rounded-xl inline-flex items-center gap-1.5"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </button>
          <button
            type="button"
            onClick={() => void exportImpactCsv()}
            className="cs-btn-secondary border text-xs font-bold px-3.5 py-2 rounded-xl inline-flex items-center gap-1.5"
          >
            <Download className="w-3.5 h-3.5" /> Export CSV
          </button>
          <button
            type="button"
            onClick={() => window.print()}
            className="bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-bold px-3.5 py-2 rounded-xl inline-flex items-center gap-1.5"
          >
            <Printer className="w-3.5 h-3.5" /> Print / PDF
          </button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="bg-[#EF4444]/15 border border-[#EF4444]/40 text-red-800 dark:text-red-200 rounded-2xl px-4 py-3 text-xs flex items-center justify-between"
        >
          <span>{error}</span>
          <button type="button" onClick={() => setError('')} className="font-bold underline">
            Dismiss
          </button>
        </div>
      )}

      {/* Interactive Filter Bar */}
      <div
        role="region"
        aria-label="Impact Analytics Filters"
        className="cs-card border cs-border rounded-2xl p-3.5 flex flex-wrap items-center gap-2.5"
      >
        <span className="text-xs font-bold cs-text-subtle flex items-center gap-1 mr-1">
          <Filter className="w-3.5 h-3.5" /> Filters:
        </span>
        <select
          aria-label="Filter by Ward"
          value={ward}
          onChange={(e) => setWard(e.target.value)}
          className="cs-input border rounded-xl px-3 py-2 text-xs font-semibold"
        >
          <option value="All Wards">All Wards</option>
          {(data?.filterOptions.wards || []).map((w) => (
            <option key={w} value={w}>
              {w}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by Department"
          value={departmentId}
          onChange={(e) => setDepartmentId(e.target.value)}
          className="cs-input border rounded-xl px-3 py-2 text-xs font-semibold"
        >
          <option value="all">All Departments</option>
          {(data?.filterOptions.departments || []).map((d) => (
            <option key={d.id} value={String(d.id)}>
              {d.name} ({d.code})
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by Category"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="cs-input border rounded-xl px-3 py-2 text-xs font-semibold"
        >
          <option value="All">All Categories</option>
          {(data?.filterOptions.categories || []).map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by Priority"
          value={priority}
          onChange={(e) => setPriority(e.target.value)}
          className="cs-input border rounded-xl px-3 py-2 text-xs font-semibold"
        >
          <option value="All">All Priorities</option>
          {['Critical', 'High', 'Medium', 'Low'].map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by Data Provenance"
          value={dataMode}
          onChange={(e) => setDataMode(e.target.value as 'all' | 'live' | 'demo')}
          className="cs-input border rounded-xl px-3 py-2 text-xs font-semibold"
        >
          <option value="all">All Records (Live + Demo)</option>
          <option value="live">Real Live Records Only</option>
          <option value="demo">Synthetic Demo Only</option>
        </select>

        <input
          type="date"
          aria-label="Filter Date From"
          value={dateFrom}
          onChange={(e) => setDateFrom(e.target.value)}
          className="cs-input border rounded-xl px-2.5 py-1.5 text-xs"
        />
        <input
          type="date"
          aria-label="Filter Date To"
          value={dateTo}
          onChange={(e) => setDateTo(e.target.value)}
          className="cs-input border rounded-xl px-2.5 py-1.5 text-xs"
        />

        {(ward !== 'All Wards' ||
          departmentId !== 'all' ||
          category !== 'All' ||
          priority !== 'All' ||
          dataMode !== 'all' ||
          dateFrom ||
          dateTo) && (
          <button type="button" onClick={resetFilters} className="text-xs font-bold cs-accent px-2 hover:underline">
            Reset
          </button>
        )}
      </div>

      {data && (
        <>
          {/* Empty State Guard */}
          {data.summary.totalComplaints === 0 ? (
            <div className="cs-card border cs-border rounded-2xl p-10 text-center space-y-2">
              <p className="text-sm font-bold cs-text">No records match your selected filter criteria.</p>
              <button
                type="button"
                onClick={resetFilters}
                className="bg-[#2563EB] text-white text-xs font-bold px-4 py-2 rounded-xl"
              >
                Reset Filters
              </button>
            </div>
          ) : (
            <>
              {/* KPI Strip: Verified Database Metrics */}
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
                {[
                  {
                    label: 'Total Citizen Complaints',
                    value: data.summary.totalComplaints,
                    sub: `${data.provenance.liveRecords} live / ${data.provenance.demoRecords} demo`,
                    icon: Layers,
                    cls: 'cs-text',
                  },
                  {
                    label: 'Consolidated Incidents',
                    value: data.summary.consolidatedIncidents,
                    sub: `${data.summary.clusterLinkedComplaints} linked reports`,
                    icon: GitMerge,
                    cls: 'text-[#2563EB]',
                  },
                  {
                    label: 'Potential Duplicates Found',
                    value: data.summary.potentialDuplicatesIdentified,
                    sub: `${data.summary.consolidationReductionPct}% queue consolidation`,
                    icon: Sparkles,
                    cls: 'cs-accent',
                  },
                  {
                    label: 'Pending Complaints',
                    value: data.summary.pendingComplaints,
                    sub: `${data.summary.resolvedComplaints} resolved/verified`,
                    icon: Clock,
                    cls: 'text-[#F59E0B]',
                  },
                  {
                    label: 'SLA Compliance Rate',
                    value: `${data.summary.slaCompliancePct}%`,
                    sub: `${data.summary.slaOverdueCount} overdue • ${data.summary.slaEscalatedCount} escalated`,
                    icon: CheckCircle2,
                    cls: data.summary.slaCompliancePct >= 75 ? 'text-[#10B981]' : 'text-[#EF4444]',
                  },
                  {
                    label: 'Avg Resolution Time',
                    value: data.summary.resolvedComplaints > 0 ? `${data.summary.avgResolutionHours}h` : 'N/A',
                    sub:
                      data.summary.resolvedComplaints > 0
                        ? `${data.summary.avgResolutionDays} days across ${data.summary.resolvedComplaints} closed`
                        : 'No resolved records in filter',
                    icon: TrendingUp,
                    cls: 'cs-text',
                  },
                ].map((k, idx) => (
                  <div key={idx} className="cs-card border cs-border rounded-2xl p-4 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="text-[11px] font-bold cs-text-subtle">{k.label}</span>
                      <k.icon className="w-4 h-4 cs-text-subtle" />
                    </div>
                    <p className={`text-2xl font-black ${k.cls}`}>{k.value}</p>
                    <p className="text-[11px] cs-text-subtle">{k.sub}</p>
                  </div>
                ))}
              </div>

              {/* Row 1: Complaints vs Consolidated Incidents + SLA Compliance & Overdue */}
              <div className="grid lg:grid-cols-2 gap-4">
                <div
                  role="region"
                  aria-label="Total Citizen Complaints versus Consolidated Incidents Chart"
                  className="cs-card border cs-border rounded-2xl p-4"
                >
                  <div className="flex items-center justify-between gap-2 mb-3">
                    <div>
                      <h3 className="font-bold text-sm cs-text">
                        1 &amp; 2. Citizen Complaints vs Consolidated Incidents
                      </h3>
                      <p className="text-[11px] cs-text-subtle">
                        Reviews — Approved: {data.summary.mergeReviewsApproved} • Pending:{' '}
                        {data.summary.mergeReviewsPending} • Separated: {data.summary.mergeReviewsSeparated} • Rejected:{' '}
                        {data.summary.mergeReviewsRejected}
                      </p>
                    </div>
                  </div>
                  <div className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={data.complaintsVsIncidents}>
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--cs-chart-grid)" />
                        <XAxis dataKey="metric" tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                        <YAxis allowDecimals={false} tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} />
                        <Legend wrapperStyle={{ fontSize: '11px' }} />
                        <Bar dataKey="live" name="Real Live" stackId="src" fill="#10B981" radius={[0, 0, 0, 0]} />
                        <Bar dataKey="demo" name="Synthetic Demo" stackId="src" fill="#2563EB" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div
                  role="region"
                  aria-label="SLA Compliance and Overdue Incidents Chart"
                  className="cs-card border cs-border rounded-2xl p-4"
                >
                  <div className="flex items-center justify-between mb-3">
                    <div>
                      <h3 className="font-bold text-sm cs-text">5. SLA Compliance &amp; Overdue Breakdown</h3>
                      <p className="text-[11px] cs-text-subtle">
                        Tracked: {data.slaBreakdown.total} • Met: {data.slaBreakdown.met} • On Track:{' '}
                        {data.slaBreakdown.on_track} • Due Soon: {data.slaBreakdown.due_soon} • Overdue:{' '}
                        {data.slaBreakdown.overdue} • Escalated: {data.slaBreakdown.escalated}
                      </p>
                    </div>
                  </div>
                  <div className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={data.slaBreakdown.chartData.filter((x) => x.count > 0)}
                          dataKey="count"
                          nameKey="status"
                          innerRadius={52}
                          outerRadius={86}
                          paddingAngle={3}
                        >
                          {data.slaBreakdown.chartData
                            .filter((x) => x.count > 0)
                            .map((entry, idx) => (
                              <Cell key={idx} fill={entry.color} />
                            ))}
                        </Pie>
                        <Tooltip contentStyle={TOOLTIP_STYLE} />
                        <Legend wrapperStyle={{ fontSize: '11px' }} />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </div>

              {/* Row 2: Ward-wise Distribution + Department Workload */}
              <div className="grid lg:grid-cols-2 gap-4">
                <div
                  role="region"
                  aria-label="Ward-wise Civic Issue Distribution Chart"
                  className="cs-card border cs-border rounded-2xl p-4"
                >
                  <h3 className="font-bold text-sm cs-text mb-1">3. Ward-Wise Civic Issue Distribution</h3>
                  <p className="text-[11px] cs-text-subtle mb-3">
                    Comparing pending, resolved, and critical issues across Bengaluru wards
                  </p>
                  <div className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={data.wardDistribution}>
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--cs-chart-grid)" />
                        <XAxis dataKey="shortWard" tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                        <YAxis allowDecimals={false} tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} />
                        <Legend wrapperStyle={{ fontSize: '11px' }} />
                        <Bar dataKey="pending" name="Pending" fill="#F59E0B" radius={[4, 4, 0, 0]} />
                        <Bar dataKey="resolved" name="Resolved" fill="#10B981" radius={[4, 4, 0, 0]} />
                        <Bar dataKey="critical" name="Critical" fill="#EF4444" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div
                  role="region"
                  aria-label="Department Workload and Pending Complaints Chart"
                  className="cs-card border cs-border rounded-2xl p-4"
                >
                  <h3 className="font-bold text-sm cs-text mb-1">4. Department Workload &amp; Pending Queue</h3>
                  <p className="text-[11px] cs-text-subtle mb-3">
                    Active backlog vs closed cases by municipal department
                  </p>
                  <div className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={data.departmentWorkload}>
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--cs-chart-grid)" />
                        <XAxis dataKey="code" tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                        <YAxis allowDecimals={false} tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} />
                        <Legend wrapperStyle={{ fontSize: '11px' }} />
                        <Bar dataKey="pending" name="Pending" fill="#06B6D4" radius={[4, 4, 0, 0]} />
                        <Bar dataKey="resolved" name="Resolved" fill="#10B981" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </div>

              {/* Row 3: Monthly Trends + Priority-Wise Incident Distribution */}
              <div className="grid lg:grid-cols-2 gap-4">
                <div
                  role="region"
                  aria-label="Monthly Complaint and Resolution Trends Chart"
                  className="cs-card border cs-border rounded-2xl p-4"
                >
                  <h3 className="font-bold text-sm cs-text mb-1">7. Monthly Complaint &amp; Resolution Trends</h3>
                  <p className="text-[11px] cs-text-subtle mb-3">
                    Observed submissions vs verified/resolved closures grouped by calendar month
                  </p>
                  <div className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={data.monthlyTrends}>
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--cs-chart-grid)" />
                        <XAxis dataKey="monthLabel" tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                        <YAxis allowDecimals={false} tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} />
                        <Legend wrapperStyle={{ fontSize: '11px' }} />
                        <Area
                          type="monotone"
                          dataKey="submitted"
                          name="Submitted"
                          stroke="#2563EB"
                          fill="#2563EB"
                          fillOpacity={0.2}
                        />
                        <Area
                          type="monotone"
                          dataKey="resolved"
                          name="Resolved"
                          stroke="#10B981"
                          fill="#10B981"
                          fillOpacity={0.25}
                        />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div
                  role="region"
                  aria-label="Priority-wise Incident Distribution Chart"
                  className="cs-card border cs-border rounded-2xl p-4"
                >
                  <h3 className="font-bold text-sm cs-text mb-1">8. Priority-Wise Incident &amp; Complaint Split</h3>
                  <p className="text-[11px] cs-text-subtle mb-3">
                    Distribution of individual reports, open backlog, and consolidated clusters by priority tier
                  </p>
                  <div className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={data.priorityDistribution}>
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--cs-chart-grid)" />
                        <XAxis dataKey="level" tick={{ fill: 'var(--cs-chart-tick)', fontSize: 11 }} />
                        <YAxis allowDecimals={false} tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} />
                        <Legend wrapperStyle={{ fontSize: '11px' }} />
                        <Bar dataKey="complaints" name="Complaints" fill="#2563EB" radius={[4, 4, 0, 0]} />
                        <Bar dataKey="incidents" name="Consolidated Incidents" fill="#06B6D4" radius={[4, 4, 0, 0]} />
                        <Bar dataKey="pending" name="Still Pending" fill="#EF4444" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </div>
            </>
          )}

          {/* Row 4: Section 9 — Interactive What-If Staffing & Prioritisation Simulation */}
          <div
            role="region"
            aria-label="What-If Staffing and Prioritisation Simulator"
            className="cs-card border border-[#2563EB]/40 rounded-2xl p-5 space-y-5"
          >
            <div className="flex flex-wrap items-start justify-between gap-3 border-b cs-border pb-4">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <Sliders className="w-4 h-4 cs-accent" />
                  <h3 className="font-black text-base cs-text">
                    9. What-If Staffing &amp; Prioritisation Simulator
                  </h3>
                  <span className="text-[10px] font-black uppercase px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-800 dark:text-amber-300 border border-amber-500/30">
                    Simulated Projection (Not Historical Fact)
                  </span>
                </div>
                <p className="text-xs cs-text-subtle mt-1">
                  Test how staffing capacity and queue ordering affect current open backlog clearance and SLA response times.
                </p>
              </div>
              <button
                type="button"
                disabled={simulating}
                onClick={() => void runSimulationOnly()}
                className="bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-black px-4 py-2.5 rounded-xl disabled:opacity-50"
              >
                {simulating ? 'Simulating…' : 'Run What-If Projection'}
              </button>
            </div>

            {/* Simulation Parameter Controls */}
            <div className="grid md:grid-cols-4 gap-4 text-xs">
              <div className="cs-surface-muted border cs-border rounded-xl p-3 space-y-1.5">
                <div className="flex justify-between font-bold">
                  <label htmlFor="sim-staff-mult" className="cs-text-muted">Staffing Multiplier</label>
                  <span className="cs-accent">{staffMultiplier.toFixed(2)}x</span>
                </div>
                <input
                  id="sim-staff-mult"
                  type="range"
                  min={0.5}
                  max={2.5}
                  step={0.05}
                  value={staffMultiplier}
                  onChange={(e) => setStaffMultiplier(parseFloat(e.target.value))}
                  className="w-full accent-[#2563EB]"
                />
                <p className="text-[11px] cs-text-subtle">Scale baseline field crew capacity across departments.</p>
              </div>

              <div className="cs-surface-muted border cs-border rounded-xl p-3 space-y-1.5">
                <div className="flex justify-between font-bold">
                  <label htmlFor="sim-extra-off" className="cs-text-muted">Extra Officers / Dept</label>
                  <span className="cs-accent">{extraOfficers >= 0 ? `+${extraOfficers}` : extraOfficers}</span>
                </div>
                <input
                  id="sim-extra-off"
                  type="range"
                  min={-3}
                  max={10}
                  step={1}
                  value={extraOfficers}
                  onChange={(e) => setExtraOfficers(parseInt(e.target.value, 10))}
                  className="w-full accent-[#2563EB]"
                />
                <p className="text-[11px] cs-text-subtle">Simulate surge hires or temporary crew redeployments.</p>
              </div>

              <div className="cs-surface-muted border cs-border rounded-xl p-3 space-y-1.5">
                <div className="flex justify-between font-bold">
                  <label htmlFor="sim-throughput" className="cs-text-muted">Daily Cases / Officer</label>
                  <span className="cs-accent">{dailyCasesPerOfficer.toFixed(1)}/day</span>
                </div>
                <input
                  id="sim-throughput"
                  type="range"
                  min={0.5}
                  max={4.0}
                  step={0.1}
                  value={dailyCasesPerOfficer}
                  onChange={(e) => setDailyCasesPerOfficer(parseFloat(e.target.value))}
                  className="w-full accent-[#2563EB]"
                />
                <p className="text-[11px] cs-text-subtle">Assumed resolved complaints per officer per working day.</p>
              </div>

              <div className="cs-surface-muted border cs-border rounded-xl p-3 space-y-1.5">
                <label htmlFor="sim-strategy" className="block font-bold cs-text-muted">
                  Prioritisation Strategy
                </label>
                <select
                  id="sim-strategy"
                  value={strategy}
                  onChange={(e) => setStrategy(e.target.value as typeof strategy)}
                  className="w-full cs-input border rounded-lg px-2.5 py-2 text-xs font-semibold"
                >
                  <option value="balanced">Balanced FIFO + Ward Routing</option>
                  <option value="critical_first">Critical Severity First</option>
                  <option value="sla_deadline_first">Earliest SLA Deadline First (EDF)</option>
                  <option value="cluster_first">Consolidated Incident Batching</option>
                </select>
                <p className="text-[11px] cs-text-subtle line-clamp-2">{simulation?.strategyDescription}</p>
              </div>
            </div>

            {simulation && (
              <div className="grid lg:grid-cols-[1.2fr_1fr] gap-5">
                <div className="space-y-3">
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
                    <div className="cs-surface-muted border cs-border rounded-xl p-3">
                      <p className="text-[10px] font-bold cs-text-subtle uppercase">Effective Crew</p>
                      <p className="font-black text-base cs-text mt-0.5">
                        {simulation.baseline.effectiveOfficers} →{' '}
                        <span className="cs-accent">{simulation.simulated.effectiveOfficers}</span>
                      </p>
                    </div>
                    <div className="cs-surface-muted border cs-border rounded-xl p-3">
                      <p className="text-[10px] font-bold cs-text-subtle uppercase">Est. Response Time</p>
                      <p className="font-black text-base cs-text mt-0.5">
                        {simulation.baseline.avgResponseHours}h →{' '}
                        <span className="text-[#10B981]">{simulation.simulated.projectedResponseHours}h</span>
                      </p>
                    </div>
                    <div className="cs-surface-muted border cs-border rounded-xl p-3">
                      <p className="text-[10px] font-bold cs-text-subtle uppercase">Backlog Clearance</p>
                      <p className="font-black text-base cs-text mt-0.5">
                        {simulation.baseline.estimatedClearanceDays}d →{' '}
                        <span className="text-[#2563EB]">{simulation.simulated.projectedClearanceDays}d</span>
                      </p>
                    </div>
                    <div className="cs-surface-muted border cs-border rounded-xl p-3">
                      <p className="text-[10px] font-bold cs-text-subtle uppercase">SLA At-Risk Queue</p>
                      <p className="font-black text-base cs-text mt-0.5">
                        {simulation.baseline.slaAtRiskCount} →{' '}
                        <span className="text-[#F59E0B]">{simulation.simulated.projectedSlaAtRiskCount}</span>
                      </p>
                    </div>
                  </div>

                  <div className="h-56 cs-surface-subtle border cs-border rounded-xl p-3">
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={simulation.projectionCurve}>
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--cs-chart-grid)" />
                        <XAxis dataKey="day" tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                        <YAxis allowDecimals={false} tick={{ fill: 'var(--cs-chart-tick)', fontSize: 10 }} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} />
                        <Legend wrapperStyle={{ fontSize: '11px' }} />
                        <Area
                          type="monotone"
                          dataKey="baselinePending"
                          name="Baseline Pending (Simulated)"
                          stroke="#F59E0B"
                          fill="#F59E0B"
                          fillOpacity={0.18}
                        />
                        <Area
                          type="monotone"
                          dataKey="simulatedPending"
                          name="Projected Pending (With Changes)"
                          stroke="#10B981"
                          fill="#10B981"
                          fillOpacity={0.28}
                        />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div className="space-y-2 overflow-x-auto">
                  <p className="text-xs font-bold cs-text">Department Backlog Projection Table</p>
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="text-left cs-text-subtle border-b cs-border">
                        <th className="py-1.5">Dept</th>
                        <th>Pending</th>
                        <th>Crew</th>
                        <th>Base</th>
                        <th>Projected</th>
                      </tr>
                    </thead>
                    <tbody>
                      {simulation.byDepartment.map((row) => (
                        <tr key={row.code} className="border-b cs-border">
                          <td className="py-2 font-bold cs-text">{row.code}</td>
                          <td className="cs-text-muted">{row.openComplaints}</td>
                          <td className="cs-text-subtle">
                            {row.baseOfficers} → <b className="cs-accent">{row.simOfficers}</b>
                          </td>
                          <td className="cs-text-subtle">{row.baseClearanceDays}d</td>
                          <td className="font-bold text-[#10B981]">{row.simClearanceDays}d</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <p className="text-[11px] cs-text-subtle pt-1">{simulation.methodology}</p>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
