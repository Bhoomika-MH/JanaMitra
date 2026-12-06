import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Brain,
  BookOpen,
  Users,
  Building2,
  Settings,
  FileText,
  Plus,
  Trash2,
  DatabaseBackup,
  ShieldCheck,
  Clock,
} from 'lucide-react';
import { apiFetch, DepartmentItem, WARDS } from '../lib/api';
import { SkeletonCard } from '../components/MotionPrimitives';

type AdminTab = 'overview' | 'users' | 'departments' | 'categories' | 'sla' | 'ai' | 'kb' | 'logs';

interface SlaPolicyRow {
  id: number;
  category: string;
  priority_level: 'Critical' | 'High' | 'Medium' | 'Low';
  response_target_hours: number;
  resolution_target_hours: number;
  reminder_before_hours: number;
  working_days: string[];
  work_start_hour: number;
  work_end_hour: number;
  holidays: string[];
  escalation_enabled: number;
}

interface AdminUserRow {
  id: number;
  name: string;
  email: string;
  role: 'citizen' | 'officer' | 'supervisor' | 'admin';
  ward: string;
  department_id?: number | null;
  is_active: number;
}

interface ConfigRow {
  id: number;
  key: string;
  value: string;
  category: string;
  description: string;
}

interface AdminOverviewResponse {
  audit: {
    id: number;
    actor: string;
    actor_role: string;
    action: string;
    entity: string;
    details: string;
    created_at: string;
  }[];
  aiLogs: {
    id: number;
    model: string;
    decision_type: string;
    input_summary: string;
    output_summary: string;
    confidence: number;
    created_at: string;
  }[];
  config: ConfigRow[];
  profiles: AdminUserRow[];
  feedback: { id: number; complaint_id: number; rating: number; comment: string; verified: number }[];
  systemHealth: {
    status: string;
    dbEngine: string;
    dbVersion?: string;
    extensions?: string[];
    tableCounts?: { complaints: number; incidents: number; notifications: number };
    totalRequests: number;
    errorCount: number;
    avgLatencyMs: number;
    slowQueryCount?: number;
    env?: string;
    uploadStorageKb: number;
    backups: { name: string; size_kb: number }[];
  };
}

interface CategoryRow {
  id: number;
  name: string;
  description: string;
  color: string;
  department_name?: string;
}

interface KnowledgeRow {
  id: number;
  title: string;
  category: string;
  content: string;
  source: string;
  tags: string;
}

export default function AdminDashboard() {
  const [tab, setTab] = useState<AdminTab>('overview');
  const [data, setData] = useState<AdminOverviewResponse | null>(null);
  const [depts, setDepts] = useState<DepartmentItem[]>([]);
  const [cats, setCats] = useState<CategoryRow[]>([]);
  const [kb, setKb] = useState<KnowledgeRow[]>([]);
  const [slaPolicies, setSlaPolicies] = useState<SlaPolicyRow[]>([]);
  const [newPolicy, setNewPolicy] = useState({
    category: 'Potholes',
    priority_level: 'Critical' as 'Critical' | 'High' | 'Medium' | 'Low',
    response_target_hours: 2,
    resolution_target_hours: 24,
    reminder_before_hours: 2,
    working_days: 'Mon,Tue,Wed,Thu,Fri,Sat',
    work_start_hour: 8,
    work_end_hour: 20,
    holidays: '',
    escalation_enabled: true,
  });
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [logSearch, setLogSearch] = useState('');
  const [logRoleFilter, setLogRoleFilter] = useState('All');

  const [newUser, setNewUser] = useState({
    name: '',
    email: '',
    password: '',
    role: 'officer' as 'citizen' | 'officer' | 'supervisor' | 'admin',
    ward: 'All Wards',
  });
  const [newDept, setNewDept] = useState({
    name: '',
    code: '',
    jurisdiction: 'All Wards',
    officer_name: '',
    officer_count: 8,
    sla_hours: 24,
    email: '',
  });
  const [newCat, setNewCat] = useState({ name: '', description: '', color: '#2563EB' });
  const [newKb, setNewKb] = useState({
    title: '',
    category: 'Policy',
    content: '',
    source: '',
    tags: '',
  });

  const loadAll = useCallback(async () => {
    try {
      const [a, d, c, k, sp] = await Promise.all([
        apiFetch<AdminOverviewResponse>('/api/admin'),
        apiFetch<DepartmentItem[]>('/api/departments'),
        apiFetch<CategoryRow[]>('/api/categories'),
        apiFetch<KnowledgeRow[]>('/api/knowledge'),
        apiFetch<SlaPolicyRow[]>('/api/sla/policies'),
      ]);
      setErr('');
      setData(a);
      setDepts(d);
      setCats(c);
      setKb(k);
      setSlaPolicies(sp);
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Failed to load Admin Console');
    }
  }, []);

  useEffect(() => {
    const t = setTimeout(() => {
      void loadAll();
    }, 0);
    return () => clearTimeout(t);
  }, [loadAll]);

  const updateConfig = async (key: string, value: string) => {
    try {
      await apiFetch('/api/admin', {
        method: 'PUT',
        body: JSON.stringify({ key, value }),
      });
      setMsg(`Updated ${key} = ${value}`);
      await loadAll();
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Config update failed');
    }
  };

  const createBackup = async () => {
    try {
      const res = await apiFetch<{ filename: string; size_kb: number; sha256: string }>(
        '/api/admin/backup',
        { method: 'POST' }
      );
      setMsg(`Backup created: ${res.filename} (${res.size_kb} KB)`);
      await loadAll();
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Backup failed');
    }
  };

  const resetDemoData = async () => {
    try {
      const res = await apiFetch<{ demo_incidents: number; demo_complaints: number; live_preserved: number }>(
        '/api/admin/demo-reset',
        { method: 'POST' }
      );
      setMsg(
        `Synthetic demo reset (${res.demo_incidents} clusters, ${res.demo_complaints} complaints). Live records preserved: ${res.live_preserved}.`
      );
      await loadAll();
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Demo reset failed');
    }
  };

  if (err && !data) {
    return (
      <div className="cs-surface-muted text-red-700 dark:text-red-300 rounded-3xl p-8 border border-red-500/30">
        {err}
      </div>
    );
  }
  if (!data) {
    return (
      <div className="cs-surface-muted rounded-[28px] p-6 border cs-border space-y-4">
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <SkeletonCard lines={1} />
          <SkeletonCard lines={1} />
          <SkeletonCard lines={1} />
          <SkeletonCard lines={1} />
        </div>
        <SkeletonCard lines={4} />
      </div>
    );
  }

  const cfgVal = (key: string) => data.config.find((c) => c.key === key)?.value || '';

  return (
    <div className="cs-surface-muted cs-text rounded-[28px] border cs-border overflow-hidden shadow-2xl">
      <div className="grid lg:grid-cols-[230px_1fr] min-h-[720px]">
        {/* SIDEBAR (#111B2E) */}
        <aside className="cs-sidebar border-b lg:border-b-0 lg:border-r cs-border p-4 space-y-4">
          <div className="px-2">
            <p className="text-[10px] font-bold tracking-widest cs-accent uppercase">
              Janamitra Governance
            </p>
            <h2 className="font-display font-extrabold text-base cs-text mt-0.5">Admin Console</h2>
            <p className="text-[11px] cs-text-subtle">RBAC • AI Weights • Audit</p>
          </div>

          <nav className="flex lg:flex-col gap-1.5 overflow-x-auto pb-1 lg:pb-0">
            {(
              [
                ['overview', 'System Health', Activity],
                ['users', 'Users & Roles', Users],
                ['departments', 'Departments', Building2],
                ['categories', 'Categories', Settings],
                ['sla', 'SLA & Escalation Rules', Clock],
                ['ai', 'AI & Verification Config', Brain],
                ['kb', 'Knowledge Base', BookOpen],
                ['logs', 'Audit & AI Logs', FileText],
              ] as const
            ).map(([id, label, Icon]) => (
              <button
                key={id}
                onClick={() => setTab(id)}
                className={`flex items-center gap-2 px-3.5 py-2.5 rounded-xl text-xs font-bold whitespace-nowrap transition ${
                  tab === id
                    ? 'bg-[#2563EB] text-white shadow-lg shadow-blue-600/25'
                    : 'cs-text-muted cs-hover'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                {label}
              </button>
            ))}
          </nav>
        </aside>

        {/* WORKSPACE */}
        <div className="p-4 sm:p-6 space-y-5 overflow-x-hidden">
          {msg && (
            <div className="bg-[#10B981]/15 border border-[#10B981]/40 text-emerald-800 dark:text-emerald-200 rounded-2xl px-4 py-2.5 text-xs flex justify-between">
              <span>{msg}</span>
              <button onClick={() => setMsg('')} className="underline font-bold">
                Close
              </button>
            </div>
          )}
          {err && (
            <div className="bg-[#EF4444]/15 border border-[#EF4444]/40 text-red-800 dark:text-red-200 rounded-2xl px-4 py-2.5 text-xs">
              {err}
            </div>
          )}

          {/* OVERVIEW & REAL SYSTEM HEALTH */}
          {tab === 'overview' && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                {[
                  { l: 'Users', v: data.profiles.length },
                  { l: 'Departments', v: depts.length },
                  { l: 'Knowledge Docs', v: kb.length },
                  { l: 'AI Decisions Logged', v: data.aiLogs.length },
                  { l: 'Audit Events', v: data.audit.length },
                  { l: 'Feedback Entries', v: data.feedback.length },
                  { l: 'Measured Latency', v: `${data.systemHealth.avgLatencyMs} ms` },
                  { l: 'API Requests', v: data.systemHealth.totalRequests },
                ].map((s, i) => (
                  <div key={i} className="cs-card border cs-border rounded-2xl p-4">
                    <p className="text-2xl font-black cs-text">{s.v}</p>
                    <p className="text-xs cs-text-subtle mt-0.5">{s.l}</p>
                  </div>
                ))}
              </div>

              <div className="cs-card border border-[#10B981]/30 rounded-2xl p-4 flex flex-wrap items-center justify-between gap-4">
                <div className="space-y-1 text-xs">
                  <p className="font-black text-[#10B981] flex items-center gap-1.5">
                    <ShieldCheck className="w-4 h-4" /> System Health: {data.systemHealth.status.toUpperCase()}
                  </p>
                  <p className="cs-text-muted">
                    Database: <b>{data.systemHealth.dbEngine}</b>
                    {data.systemHealth.dbVersion ? ` (${data.systemHealth.dbVersion})` : ''} • Media Storage: {data.systemHealth.uploadStorageKb} KB • Errors: {data.systemHealth.errorCount}
                  </p>
                  {data.systemHealth.tableCounts && (
                    <p className="cs-text-subtle">
                      Live Records — Complaints: <b>{data.systemHealth.tableCounts.complaints}</b> • Incidents: <b>{data.systemHealth.tableCounts.incidents}</b> • Notifications: <b>{data.systemHealth.tableCounts.notifications}</b>
                      {data.systemHealth.extensions && data.systemHealth.extensions.length > 0 && (
                        <> • Extensions: {data.systemHealth.extensions.join(', ')}</>
                      )}
                    </p>
                  )}
                  {data.systemHealth.backups.length > 0 && (
                    <p className="cs-text-subtle">
                      Latest backup: {data.systemHealth.backups[0].name} ({data.systemHealth.backups[0].size_kb} KB)
                    </p>
                  )}
                </div>
                <div className="flex flex-wrap gap-2">
                  {data.systemHealth.env !== 'production' && (
                    <button
                      onClick={resetDemoData}
                      className="cs-btn-secondary border font-bold text-xs px-3.5 py-2.5 rounded-xl flex items-center gap-1.5"
                    >
                      Reset Demo Dataset
                    </button>
                  )}
                  <button
                    onClick={createBackup}
                    className="bg-[#2563EB] text-white font-bold text-xs px-4 py-2.5 rounded-xl flex items-center gap-2"
                  >
                    <DatabaseBackup className="w-4 h-4" /> Create Backup Snapshot
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* USERS & RBAC ROLES */}
          {tab === 'users' && (
            <div className="cs-card border cs-border rounded-2xl p-4 space-y-4">
              <div className="grid sm:grid-cols-6 gap-2">
                <input
                  placeholder="Full Name"
                  value={newUser.name}
                  onChange={(e) => setNewUser({ ...newUser, name: e.target.value })}
                  className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs"
                />
                <input
                  placeholder="Email"
                  value={newUser.email}
                  onChange={(e) => setNewUser({ ...newUser, email: e.target.value })}
                  className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs"
                />
                <input
                  type="password"
                  placeholder="Temp password (6+ chars)"
                  value={newUser.password}
                  onChange={(e) => setNewUser({ ...newUser, password: e.target.value })}
                  className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs"
                />
                <select
                  value={newUser.role}
                  onChange={(e) =>
                    setNewUser({ ...newUser, role: e.target.value as AdminUserRow['role'] })
                  }
                  className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs"
                >
                  <option value="citizen">citizen</option>
                  <option value="officer">officer</option>
                  <option value="supervisor">supervisor</option>
                  <option value="admin">admin</option>
                </select>
                <select
                  value={newUser.ward}
                  onChange={(e) => setNewUser({ ...newUser, ward: e.target.value })}
                  className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs"
                >
                  <option>All Wards</option>
                  {WARDS.map((w) => (
                    <option key={w}>{w}</option>
                  ))}
                </select>
                <button
                  onClick={async () => {
                    if (!newUser.email || !newUser.name || newUser.password.length < 6) {
                      setErr('Name, email, and temporary password (6+ characters) are required.');
                      return;
                    }
                    await apiFetch('/api/admin/users', {
                      method: 'POST',
                      body: JSON.stringify(newUser),
                    });
                    setNewUser({
                      name: '',
                      email: '',
                      password: '',
                      role: 'officer',
                      ward: 'All Wards',
                    });
                    setMsg('User created');
                    loadAll();
                  }}
                  className="bg-[#2563EB] text-white font-bold rounded-xl text-xs flex items-center justify-center gap-1 py-2"
                >
                  <Plus className="w-4 h-4" /> Add User
                </button>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-xs min-w-[640px]">
                  <thead>
                    <tr className="text-left cs-text-subtle border-b cs-border">
                      <th className="py-2">Name</th>
                      <th>Email</th>
                      <th>Role</th>
                      <th>Jurisdiction</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.profiles.map((u) => (
                      <tr key={u.id} className="border-b cs-border">
                        <td className="py-2.5 font-semibold">{u.name}</td>
                        <td className="cs-text-subtle">{u.email}</td>
                        <td>
                          <select
                            value={u.role}
                            onChange={async (e) => {
                              await apiFetch(`/api/admin/users/${u.id}`, {
                                method: 'PUT',
                                body: JSON.stringify({ role: e.target.value }),
                              });
                              loadAll();
                            }}
                            className="cs-surface-muted border cs-border rounded-lg px-2 py-1 text-xs"
                          >
                            <option value="citizen">citizen</option>
                            <option value="officer">officer</option>
                            <option value="supervisor">supervisor</option>
                            <option value="admin">admin</option>
                          </select>
                        </td>
                        <td className="cs-text-muted">{u.ward}</td>
                        <td>
                          <button
                            onClick={async () => {
                              await apiFetch(`/api/admin/users/${u.id}`, {
                                method: 'PUT',
                                body: JSON.stringify({ is_active: !u.is_active }),
                              });
                              loadAll();
                            }}
                            className={`px-2.5 py-1 rounded-full text-[10px] font-bold ${
                              u.is_active ? 'bg-[#10B981]/20 text-[#10B981]' : 'bg-[#EF4444]/20 text-[#EF4444]'
                            }`}
                          >
                            {u.is_active ? 'ACTIVE' : 'DISABLED'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* DEPARTMENTS */}
          {tab === 'departments' && (
            <div className="space-y-3">
              <div className="cs-card border cs-border rounded-2xl p-4 grid sm:grid-cols-5 gap-2">
                <input
                  placeholder="Department Name"
                  value={newDept.name}
                  onChange={(e) => setNewDept({ ...newDept, name: e.target.value })}
                  className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs sm:col-span-2"
                />
                <input
                  placeholder="Code (e.g. SWD)"
                  value={newDept.code}
                  onChange={(e) => setNewDept({ ...newDept, code: e.target.value })}
                  className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs"
                />
                <input
                  placeholder="Lead Officer"
                  value={newDept.officer_name}
                  onChange={(e) => setNewDept({ ...newDept, officer_name: e.target.value })}
                  className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs"
                />
                <button
                  onClick={async () => {
                    if (!newDept.name || !newDept.code) return;
                    await apiFetch('/api/departments', {
                      method: 'POST',
                      body: JSON.stringify(newDept),
                    });
                    setNewDept({
                      name: '',
                      code: '',
                      jurisdiction: 'All Wards',
                      officer_name: '',
                      officer_count: 8,
                      sla_hours: 24,
                      email: '',
                    });
                    loadAll();
                  }}
                  className="bg-[#2563EB] text-white font-bold rounded-xl text-xs py-2"
                >
                  Add Dept
                </button>
              </div>
              {depts.map((d) => (
                <div
                  key={d.id}
                  className="cs-card border cs-border rounded-2xl p-4 flex items-center justify-between gap-3"
                >
                  <div>
                    <p className="font-bold text-sm">
                      {d.name} <span className="text-xs cs-accent">({d.code})</span>
                    </p>
                    <p className="text-xs cs-text-subtle">
                      {d.jurisdiction} • Lead: {d.officer_name} • {d.officer_count} officers • SLA {d.sla_hours}h
                    </p>
                  </div>
                  <button
                    onClick={async () => {
                      await apiFetch(`/api/departments/${d.id}`, { method: 'DELETE' });
                      loadAll();
                    }}
                    className="text-[#EF4444] bg-[#EF4444]/10 border border-[#EF4444]/30 px-3 py-2 rounded-xl text-xs"
                    aria-label={`Delete ${d.name}`}
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}

          {/* CATEGORIES */}
          {tab === 'categories' && (
            <div className="space-y-3">
              <div className="cs-card border cs-border rounded-2xl p-4 flex flex-wrap gap-2">
                <input
                  placeholder="Category Name"
                  value={newCat.name}
                  onChange={(e) => setNewCat({ ...newCat, name: e.target.value })}
                  className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs"
                />
                <input
                  placeholder="Description"
                  value={newCat.description}
                  onChange={(e) => setNewCat({ ...newCat, description: e.target.value })}
                  className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs flex-1"
                />
                <button
                  onClick={async () => {
                    if (!newCat.name) return;
                    await apiFetch('/api/categories', {
                      method: 'POST',
                      body: JSON.stringify({ ...newCat, department_id: depts[0]?.id }),
                    });
                    setNewCat({ name: '', description: '', color: '#2563EB' });
                    loadAll();
                  }}
                  className="bg-[#2563EB] text-white font-bold px-4 py-2 rounded-xl text-xs"
                >
                  Add Category
                </button>
              </div>
              <div className="grid md:grid-cols-2 gap-3">
                {cats.map((c) => (
                  <div
                    key={c.id}
                    className="cs-card border cs-border rounded-2xl p-4 flex justify-between items-center"
                  >
                    <div>
                      <p className="font-bold text-sm flex items-center gap-2">
                        <span className="w-3 h-3 rounded-full" style={{ background: c.color }} />
                        {c.name}
                      </p>
                      <p className="text-xs cs-text-subtle mt-1">
                        {c.description} • {c.department_name || ''}
                      </p>
                    </div>
                    <button
                      onClick={async () => {
                        await apiFetch(`/api/categories/${c.id}`, { method: 'DELETE' });
                        loadAll();
                      }}
                      className="text-xs font-bold text-[#EF4444]"
                    >
                      Delete
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* SLA & ESCALATION RULES */}
          {tab === 'sla' && (
            <div className="space-y-4">
              <div className="cs-card border cs-border rounded-2xl p-4 space-y-3">
                <h3 className="font-black text-sm flex items-center gap-2">
                  <Clock className="w-4 h-4 cs-accent" /> Configure SLA Policy &amp; Working Calendar
                </h3>
                <div className="grid sm:grid-cols-4 gap-2 text-xs">
                  <input
                    value={newPolicy.category}
                    onChange={(e) => setNewPolicy({ ...newPolicy, category: e.target.value })}
                    placeholder="Category (or Default)"
                    className="cs-surface-muted border cs-border rounded-xl px-3 py-2"
                  />
                  <select
                    value={newPolicy.priority_level}
                    onChange={(e) =>
                      setNewPolicy({
                        ...newPolicy,
                        priority_level: e.target.value as SlaPolicyRow['priority_level'],
                      })
                    }
                    className="cs-surface-muted border cs-border rounded-xl px-3 py-2"
                  >
                    <option>Critical</option>
                    <option>High</option>
                    <option>Medium</option>
                    <option>Low</option>
                  </select>
                  <input
                    type="number"
                    step="0.5"
                    value={newPolicy.response_target_hours}
                    onChange={(e) =>
                      setNewPolicy({ ...newPolicy, response_target_hours: Number(e.target.value) })
                    }
                    placeholder="Response Target (h)"
                    className="cs-surface-muted border cs-border rounded-xl px-3 py-2"
                  />
                  <input
                    type="number"
                    step="0.5"
                    value={newPolicy.resolution_target_hours}
                    onChange={(e) =>
                      setNewPolicy({ ...newPolicy, resolution_target_hours: Number(e.target.value) })
                    }
                    placeholder="Resolution Target (h)"
                    className="cs-surface-muted border cs-border rounded-xl px-3 py-2"
                  />
                  <input
                    value={newPolicy.working_days}
                    onChange={(e) => setNewPolicy({ ...newPolicy, working_days: e.target.value })}
                    placeholder="Working Days (Mon,Tue,...)"
                    className="cs-surface-muted border cs-border rounded-xl px-3 py-2 sm:col-span-2"
                  />
                  <input
                    value={newPolicy.holidays}
                    onChange={(e) => setNewPolicy({ ...newPolicy, holidays: e.target.value })}
                    placeholder="Holidays (YYYY-MM-DD, comma-sep)"
                    className="cs-surface-muted border cs-border rounded-xl px-3 py-2"
                  />
                  <button
                    onClick={async () => {
                      await apiFetch('/api/sla/policies', {
                        method: 'PUT',
                        body: JSON.stringify({
                          ...newPolicy,
                          working_days: newPolicy.working_days.split(',').map((s) => s.trim()).filter(Boolean),
                          holidays: newPolicy.holidays.split(',').map((s) => s.trim()).filter(Boolean),
                        }),
                      });
                      setMsg(`Saved SLA policy for ${newPolicy.category} (${newPolicy.priority_level})`);
                      await loadAll();
                    }}
                    className="bg-[#2563EB] text-white font-bold rounded-xl px-4 py-2"
                  >
                    Save Policy
                  </button>
                </div>
              </div>

              <div className="cs-card border cs-border rounded-2xl p-4 overflow-x-auto">
                <table className="w-full text-xs min-w-[680px]">
                  <thead>
                    <tr className="text-left cs-text-subtle border-b cs-border">
                      <th className="py-2">Category</th>
                      <th>Priority</th>
                      <th>Response SLA</th>
                      <th>Resolution SLA</th>
                      <th>Reminder</th>
                      <th>Calendar</th>
                      <th>Escalation</th>
                    </tr>
                  </thead>
                  <tbody>
                    {slaPolicies.map((p) => (
                      <tr key={p.id} className="border-b cs-border">
                        <td className="py-2.5 font-bold">{p.category}</td>
                        <td>{p.priority_level}</td>
                        <td>{p.response_target_hours}h</td>
                        <td>{p.resolution_target_hours}h</td>
                        <td>{p.reminder_before_hours}h before</td>
                        <td className="cs-text-subtle">
                          {p.working_days.join(', ')} ({p.work_start_hour}:00–{p.work_end_hour}:00)
                        </td>
                        <td className={p.escalation_enabled ? 'text-[#10B981]' : 'cs-text-subtle'}>
                          {p.escalation_enabled ? 'Enabled (L1/L2/L3)' : 'Paused'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* AI MODEL, MATCHING & PRIORITY WEIGHTS */}
          {tab === 'ai' && (
            <div className="cs-card border cs-border rounded-2xl p-5 space-y-5">
              <h3 className="font-black text-sm flex items-center gap-2">
                <Brain className="w-4 h-4 cs-accent" /> Collective Matching & Priority Scoring Configuration
              </h3>

              <div className="grid md:grid-cols-2 gap-5">
                <div className="space-y-3">
                  <p className="text-xs font-bold cs-accent uppercase">Collective Matching Thresholds & Weights</p>
                  {[
                    ['match_threshold_merge', 'Auto-Merge Threshold (M)', 0.45, 0.95],
                    ['match_threshold_review', 'Human-Review Threshold (M)', 0.25, 0.75],
                    ['weight_semantic', 'Weight: Semantic Embedding', 0.1, 0.7],
                    ['weight_geo', 'Weight: Geo Proximity', 0.1, 0.6],
                    ['weight_category', 'Weight: Category Compat.', 0.05, 0.4],
                  ].map(([key, label, min, max]) => {
                    const val = parseFloat(cfgVal(String(key)) || '0.5');
                    return (
                      <div key={String(key)}>
                        <div className="flex justify-between text-xs">
                          <span>{label}</span>
                          <b className="cs-accent">{val.toFixed(2)}</b>
                        </div>
                        <input
                          type="range"
                          min={Number(min)}
                          max={Number(max)}
                          step="0.01"
                          value={val}
                          onChange={(e) => updateConfig(String(key), e.target.value)}
                          className="w-full accent-[#2563EB]"
                        />
                      </div>
                    );
                  })}
                </div>

                <div className="space-y-3">
                  <p className="text-xs font-bold text-[#F59E0B] uppercase">Explainable Priority Scoring Weights</p>
                  {[
                    ['prio_w_safety', 'Weight: Safety Severity', 0.1, 0.5],
                    ['prio_w_impact', 'Weight: Public Impact', 0.05, 0.4],
                    ['prio_w_reports', 'Weight: Related Reports', 0.05, 0.35],
                    ['prio_w_duration', 'Weight: Duration Open', 0.05, 0.35],
                    ['prio_w_infra', 'Weight: Infrastructure Importance', 0.05, 0.3],
                    ['prio_w_confidence', 'Weight: Evidence & Confidence', 0.05, 0.25],
                  ].map(([key, label, min, max]) => {
                    const val = parseFloat(cfgVal(String(key)) || '0.15');
                    return (
                      <div key={String(key)}>
                        <div className="flex justify-between text-xs">
                          <span>{label}</span>
                          <b className="text-[#F59E0B]">{val.toFixed(2)}</b>
                        </div>
                        <input
                          type="range"
                          min={Number(min)}
                          max={Number(max)}
                          step="0.01"
                          value={val}
                          onChange={(e) => updateConfig(String(key), e.target.value)}
                          className="w-full accent-[#F59E0B]"
                        />
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="border-t cs-border pt-4 space-y-3">
                <p className="text-xs font-bold text-[#10B981] uppercase">AI Resolution Verification Thresholds</p>
                <div className="grid md:grid-cols-2 gap-4">
                  {[
                    ['verify_min_change_score', 'Minimum Visual Change Score (likely_changed)', 0.1, 0.7],
                    ['verify_duplicate_threshold', 'Duplicate Image Detection Delta Cutoff', 0.01, 0.1],
                  ].map(([key, label, min, max]) => {
                    const val = parseFloat(cfgVal(String(key)) || '0.25');
                    return (
                      <div key={String(key)}>
                        <div className="flex justify-between text-xs">
                          <span>{label}</span>
                          <b className="text-[#10B981]">{val.toFixed(3)}</b>
                        </div>
                        <input
                          type="range"
                          min={Number(min)}
                          max={Number(max)}
                          step="0.005"
                          value={val}
                          onChange={(e) => updateConfig(String(key), e.target.value)}
                          className="w-full accent-[#10B981]"
                        />
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="grid md:grid-cols-3 gap-3 pt-2">
                {[
                  ['llm_model', 'Authority Copilot Engine'],
                  ['embedding_model', 'Semantic Embeddings'],
                  ['stt_model', 'Speech-to-Text'],
                ].map(([k, lbl]) => (
                  <div key={k} className="cs-surface-muted border cs-border rounded-xl p-3">
                    <p className="text-[10px] font-bold cs-text-subtle uppercase">{lbl}</p>
                    <p className="text-xs font-semibold mt-1">{cfgVal(k)}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* KNOWLEDGE BASE */}
          {tab === 'kb' && (
            <div className="space-y-3">
              <div className="cs-card border cs-border rounded-2xl p-4 space-y-2">
                <input
                  placeholder="Policy / SOP Document Title"
                  value={newKb.title}
                  onChange={(e) => setNewKb({ ...newKb, title: e.target.value })}
                  className="w-full cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs"
                />
                <textarea
                  rows={3}
                  placeholder="Verified policy content (indexed with 384-d embeddings for RAG citations)"
                  value={newKb.content}
                  onChange={(e) => setNewKb({ ...newKb, content: e.target.value })}
                  className="w-full cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs"
                />
                <div className="flex flex-wrap gap-2">
                  <input
                    placeholder="Official Source Citation"
                    value={newKb.source}
                    onChange={(e) => setNewKb({ ...newKb, source: e.target.value })}
                    className="flex-1 cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs"
                  />
                  <input
                    placeholder="Tags (comma-separated)"
                    value={newKb.tags}
                    onChange={(e) => setNewKb({ ...newKb, tags: e.target.value })}
                    className="flex-1 cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs"
                  />
                  <button
                    onClick={async () => {
                      if (!newKb.title || !newKb.content || !newKb.source) return;
                      await apiFetch('/api/knowledge', {
                        method: 'POST',
                        body: JSON.stringify(newKb),
                      });
                      setNewKb({ title: '', category: 'Policy', content: '', source: '', tags: '' });
                      loadAll();
                    }}
                    className="bg-[#2563EB] text-white font-bold px-4 py-2 rounded-xl text-xs"
                  >
                    Index & Save Doc
                  </button>
                </div>
              </div>
              {kb.map((doc) => (
                <div
                  key={doc.id}
                  className="cs-card border cs-border rounded-2xl p-4 flex justify-between gap-3"
                >
                  <div>
                    <p className="font-bold text-sm">{doc.title}</p>
                    <p className="text-xs cs-text-muted mt-1">{doc.content}</p>
                    <p className="text-[11px] cs-accent mt-1">
                      Source: {doc.source} • Tags: {doc.tags}
                    </p>
                  </div>
                  <button
                    onClick={async () => {
                      await apiFetch(`/api/knowledge/${doc.id}`, { method: 'DELETE' });
                      loadAll();
                    }}
                    className="text-xs font-bold text-[#EF4444] shrink-0"
                  >
                    Delete
                  </button>
                </div>
              ))}
            </div>
          )}

          {/* AUDIT & AI DECISION LOGS */}
          {tab === 'logs' && (
            <div className="space-y-4">
              <div className="cs-card border cs-border rounded-2xl p-3 flex flex-wrap items-center gap-2">
                <input
                  value={logSearch}
                  onChange={(e) => setLogSearch(e.target.value)}
                  placeholder="Search audit events, actors, or AI decisions…"
                  className="flex-1 min-w-[220px] cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs cs-text"
                />
                <select
                  value={logRoleFilter}
                  onChange={(e) => setLogRoleFilter(e.target.value)}
                  className="cs-surface-muted border cs-border rounded-xl px-3 py-2 text-xs cs-text font-semibold"
                >
                  <option value="All">All Actor Roles</option>
                  <option value="citizen">citizen</option>
                  <option value="officer">officer</option>
                  <option value="supervisor">supervisor</option>
                  <option value="admin">admin</option>
                  <option value="system">system</option>
                </select>
                {(logSearch || logRoleFilter !== 'All') && (
                  <button
                    type="button"
                    onClick={() => {
                      setLogSearch('');
                      setLogRoleFilter('All');
                    }}
                    className="text-xs font-bold cs-accent px-2"
                  >
                    Reset
                  </button>
                )}
              </div>

              <div className="grid lg:grid-cols-2 gap-4">
                <div className="cs-card border cs-border rounded-2xl p-4">
                  <h3 className="font-bold text-sm mb-3">Immutable Audit Trail</h3>
                  <div className="space-y-2 max-h-[500px] overflow-y-auto">
                    {data.audit
                      .filter((a) => {
                        const roleOk = logRoleFilter === 'All' || a.actor_role === logRoleFilter;
                        const q = logSearch.trim().toLowerCase();
                        const textOk =
                          !q ||
                          `${a.action} ${a.entity} ${a.actor} ${a.details}`.toLowerCase().includes(q);
                        return roleOk && textOk;
                      })
                      .map((a) => (
                        <div key={a.id} className="cs-surface-muted border cs-border rounded-xl p-3 text-xs">
                          <p className="font-bold cs-text">
                            {a.action} — {a.entity}
                          </p>
                          <p className="cs-text-subtle">
                            {a.actor} ({a.actor_role}) • {new Date(a.created_at).toLocaleString('en-IN')}
                          </p>
                          <p className="cs-text-subtle mt-0.5">{a.details}</p>
                        </div>
                      ))}
                  </div>
                </div>
                <div className="cs-card border cs-border rounded-2xl p-4">
                  <h3 className="font-bold text-sm mb-3">AI Decision Explainability Logs</h3>
                  <div className="space-y-2 max-h-[500px] overflow-y-auto">
                    {data.aiLogs
                      .filter((a) => {
                        const q = logSearch.trim().toLowerCase();
                        return (
                          !q ||
                          `${a.decision_type} ${a.model} ${a.input_summary} ${a.output_summary}`
                            .toLowerCase()
                            .includes(q)
                        );
                      })
                      .map((a) => (
                        <div key={a.id} className="cs-surface-muted border border-[#2563EB]/30 rounded-xl p-3 text-xs">
                          <p className="font-bold cs-accent">
                            {a.decision_type} • {Math.round(a.confidence * 100)}% confidence
                          </p>
                          <p className="text-[11px] cs-text-subtle">{a.model}</p>
                          <p className="cs-text-subtle mt-1">In: {a.input_summary}</p>
                          <p className="cs-text">Out: {a.output_summary}</p>
                        </div>
                      ))}
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
