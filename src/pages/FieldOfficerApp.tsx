import { useCallback, useEffect, useState } from 'react';
import {
  MapPin,
  Navigation,
  Upload,
  Wifi,
  WifiOff,
  RefreshCw,
  CheckCircle2,
  Clock,
  AlertTriangle,
  Save,
  Send,
  Bell,
  ClipboardCheck,
} from 'lucide-react';
import MapView from '../components/MapView';
import { SkeletonCard } from '../components/MotionPrimitives';
import { apiFetch, AuthUser, NotificationItem, WARDS } from '../lib/api';
import { useRealtimeTracking } from '../lib/useRealtimeTracking';

interface FieldInspection {
  id: number;
  remarks: string;
  work_status: string;
  evidence_urls: string[];
  created_at: string;
}

interface FieldTask {
  id: number;
  tracking_id: string;
  title: string;
  description: string;
  category: string;
  priority_level: string;
  priority_score: number;
  status: string;
  ward: string;
  address: string;
  lat: number;
  lng: number;
  image_url: string;
  department_name?: string;
  sla_status?: string;
  escalation_level?: number;
  response_due_at?: string;
  resolution_due_at?: string;
  revised_resolution_at?: string;
  updated_at: string;
  inspections?: FieldInspection[];
}

interface QueuedMutation {
  client_mutation_id: string;
  complaint_id: number;
  tracking_id: string;
  base_updated_at: string;
  gps_lat: number | null;
  gps_lng: number | null;
  remarks: string;
  evidence_urls: string[];
  work_status: string;
  after_image_url: string;
  queued_at: string;
}

function slaBadgeClass(slaStatus?: string): string {
  if (slaStatus === 'Escalated') return 'bg-[#EF4444] text-white';
  if (slaStatus === 'Overdue') return 'bg-red-500/20 text-red-700 dark:text-red-300 border border-red-500/40';
  if (slaStatus === 'Due Soon') return 'bg-[#F59E0B]/20 text-amber-700 dark:text-amber-300 border border-[#F59E0B]/40';
  if (slaStatus === 'Met') return 'bg-[#10B981]/20 text-emerald-700 dark:text-emerald-300 border border-[#10B981]/40';
  return 'bg-[#06B6D4]/20 text-sky-700 dark:text-cyan-300 border border-[#06B6D4]/40';
}

export default function FieldOfficerApp({ user }: { user: AuthUser }) {
  const queueStorageKey = `cs_field_queue_${user.id}`;
  const draftStorageKey = `cs_field_drafts_${user.id}`;

  const [tasks, setTasks] = useState<FieldTask[]>([]);
  const [notifs, setNotifs] = useState<NotificationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [view, setView] = useState<'pending' | 'completed' | 'all'>('pending');
  const [priFilter, setPriFilter] = useState('All');
  const [wardFilter, setWardFilter] = useState('All Wards');
  const [slaFilter, setSlaFilter] = useState('All');

  const [selectedTask, setSelectedTask] = useState<FieldTask | null>(null);
  const [remarks, setRemarks] = useState('');
  const [workStatus, setWorkStatus] = useState('In Progress');
  const [gps, setGps] = useState<{ lat: number | null; lng: number | null }>({ lat: null, lng: null });
  const [evidenceUrls, setEvidenceUrls] = useState<string[]>([]);
  const [afterImageUrl, setAfterImageUrl] = useState('');
  const [uploading, setUploading] = useState(false);
  const [checklist, setChecklist] = useState({
    siteVerified: false,
    safetySecured: false,
    evidenceCaptured: false,
  });

  const [simulatedOffline, setSimulatedOffline] = useState(false);
  const [browserOnline, setBrowserOnline] = useState(() =>
    typeof navigator !== 'undefined' ? navigator.onLine : true
  );
  const isOnline = browserOnline && !simulatedOffline;

  const [queue, setQueue] = useState<QueuedMutation[]>(() => {
    try {
      const raw = localStorage.getItem(queueStorageKey);
      return raw ? (JSON.parse(raw) as QueuedMutation[]) : [];
    } catch {
      return [];
    }
  });
  const [syncing, setSyncing] = useState(false);
  const [banner, setBanner] = useState('');
  const [errMsg, setErrMsg] = useState('');

  const persistQueue = useCallback(
    (next: QueuedMutation[]) => {
      setQueue(next);
      localStorage.setItem(queueStorageKey, JSON.stringify(next));
    },
    [queueStorageKey]
  );

  const loadTasks = useCallback(async () => {
    try {
      const qs = new URLSearchParams({ view });
      if (priFilter !== 'All') qs.set('priority', priFilter);
      if (wardFilter !== 'All Wards') qs.set('ward', wardFilter);
      if (slaFilter !== 'All') qs.set('deadline_status', slaFilter);

      const [t, n] = await Promise.all([
        apiFetch<FieldTask[]>(`/api/field/tasks?${qs.toString()}`),
        apiFetch<NotificationItem[]>('/api/notifications'),
      ]);
      setTasks(t);
      setNotifs(n);
      setErrMsg('');
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : 'Unable to fetch field tasks (offline mode active)');
    } finally {
      setLoading(false);
    }
  }, [view, priFilter, wardFilter, slaFilter]);

  useEffect(() => {
    const t = setTimeout(() => {
      void loadTasks();
    }, 0);
    return () => clearTimeout(t);
  }, [loadTasks]);

  useRealtimeTracking(isOnline, () => {
    void loadTasks();
  });

  const syncOfflineQueue = useCallback(async () => {
    if (!isOnline || queue.length === 0) return;
    setSyncing(true);
    try {
      const res = await apiFetch<{
        processed: number;
        results: { status: string; complaint_id: number; reason?: string }[];
      }>('/api/field/sync', {
        method: 'POST',
        body: JSON.stringify({ mutations: queue }),
      });
      const conflicts = res.results.filter((r) => r.status === 'conflict' || r.status === 'error');
      const syncedCnt = res.results.filter((r) => r.status === 'synced' || r.status === 'duplicate_ignored').length;
      persistQueue([]);
      setBanner(
        `Offline sync complete: ${syncedCnt} synced${conflicts.length ? `, ${conflicts.length} conflict(s): ${conflicts[0].reason}` : ''}.`
      );
      await loadTasks();
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : 'Sync failed — items remain safely queued');
    } finally {
      setSyncing(false);
    }
  }, [isOnline, queue, persistQueue, loadTasks]);

  useEffect(() => {
    const onOnline = () => setBrowserOnline(true);
    const onOffline = () => setBrowserOnline(false);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, []);

  useEffect(() => {
    if (isOnline && queue.length > 0) {
      const t = setTimeout(() => {
        void syncOfflineQueue();
      }, 400);
      return () => clearTimeout(t);
    }
    return undefined;
  }, [isOnline, queue.length, syncOfflineQueue]);

  const openTask = (task: FieldTask) => {
    setSelectedTask(task);
    setErrMsg('');
    try {
      const drafts = JSON.parse(localStorage.getItem(draftStorageKey) || '{}') as Record<
        string,
        { remarks: string; workStatus: string }
      >;
      const d = drafts[String(task.id)];
      setRemarks(d?.remarks || '');
      setWorkStatus(d?.workStatus || (task.status === 'Submitted' ? 'In Progress' : task.status));
    } catch {
      setRemarks('');
      setWorkStatus('In Progress');
    }
    setEvidenceUrls([]);
    setAfterImageUrl('');
    setGps({ lat: task.lat, lng: task.lng });
  };

  const saveLocalDraft = () => {
    if (!selectedTask) return;
    try {
      const drafts = JSON.parse(localStorage.getItem(draftStorageKey) || '{}') as Record<string, unknown>;
      drafts[String(selectedTask.id)] = { remarks, workStatus, savedAt: new Date().toISOString() };
      localStorage.setItem(draftStorageKey, JSON.stringify(drafts));
      setBanner(`Draft inspection saved offline for ${selectedTask.tracking_id}.`);
    } catch {
      setErrMsg('Failed to save local draft.');
    }
  };

  const clearLocalDraft = (taskId: number) => {
    try {
      const drafts = JSON.parse(localStorage.getItem(draftStorageKey) || '{}') as Record<string, unknown>;
      delete drafts[String(taskId)];
      localStorage.setItem(draftStorageKey, JSON.stringify(drafts));
    } catch {
      // ignore
    }
  };

  const uploadFieldPhoto = async (file: File | undefined, isAfter = false) => {
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      setErrMsg('Image exceeds maximum 5 MB upload size.');
      return;
    }
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await apiFetch<{ url: string }>('/api/media/upload?kind=image', {
        method: 'POST',
        body: fd,
      });
      if (isAfter) {
        setAfterImageUrl(res.url);
      } else {
        setEvidenceUrls((prev) => [...prev, res.url]);
      }
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : 'Photo upload failed');
    } finally {
      setUploading(false);
    }
  };

  const captureGps = () => {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(
      (p) => setGps({ lat: Number(p.coords.latitude.toFixed(5)), lng: Number(p.coords.longitude.toFixed(5)) }),
      () => setErrMsg('GPS permission unavailable; using site pin.')
    );
  };

  const submitOrQueueInspection = async () => {
    if (!selectedTask) return;
    if (remarks.trim().length < 3) {
      setErrMsg('Please enter inspection or progress remarks.');
      return;
    }

    const completedChecks = [
      checklist.siteVerified ? 'Site verified' : '',
      checklist.safetySecured ? 'Safety perimeter checked' : '',
      checklist.evidenceCaptured ? 'Photo evidence attached' : '',
    ].filter(Boolean);
    const fullRemarks = completedChecks.length
      ? `${remarks.trim()} [Checklist: ${completedChecks.join(', ')}]`
      : remarks.trim();

    const mutation: QueuedMutation = {
      client_mutation_id: `mut_${user.id}_${selectedTask.id}_${Date.now()}`,
      complaint_id: selectedTask.id,
      tracking_id: selectedTask.tracking_id,
      base_updated_at: selectedTask.updated_at,
      gps_lat: gps.lat,
      gps_lng: gps.lng,
      remarks: fullRemarks,
      evidence_urls: evidenceUrls,
      work_status: workStatus,
      after_image_url: afterImageUrl,
      queued_at: new Date().toISOString(),
    };

    if (!isOnline) {
      persistQueue([...queue, mutation]);
      clearLocalDraft(selectedTask.id);
      setBanner(`Offline: Queued update for ${selectedTask.tracking_id}. Will sync automatically when online.`);
      setSelectedTask(null);
      return;
    }

    try {
      await apiFetch('/api/field/inspections', {
        method: 'POST',
        body: JSON.stringify(mutation),
      });
      clearLocalDraft(selectedTask.id);
      setBanner(`Inspection & status '${workStatus}' synced for ${selectedTask.tracking_id}.`);
      setSelectedTask(null);
      await loadTasks();
    } catch (e) {
      // Queue safely if network failed unexpectedly
      if (e instanceof TypeError) {
        persistQueue([...queue, mutation]);
        setBanner(`Network dropped — queued ${selectedTask.tracking_id} safely for retry.`);
        setSelectedTask(null);
      } else {
        setErrMsg(e instanceof Error ? e.message : 'Failed to submit inspection');
      }
    }
  };

  const escalationNotifs = notifs.filter((n) => !n.is_read).slice(0, 3);

  return (
    <div className="cs-surface-muted cs-text rounded-[28px] border cs-border p-4 sm:p-6 space-y-5 max-w-5xl mx-auto shadow-2xl">
      {/* Mobile Header + Offline Status */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b cs-border pb-4">
        <div>
          <span className="text-[10px] font-black uppercase tracking-widest cs-accent">
            Janamitra Field Officer App
          </span>
          <h2 className="font-display text-xl font-extrabold cs-text">{user.name}</h2>
          <p className="text-xs cs-text-subtle">
            Jurisdiction: {user.ward} • {tasks.length} task(s)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setSimulatedOffline((s) => !s)}
            className={`px-3 py-2 rounded-full text-xs font-bold border inline-flex items-center gap-1.5 ${
              isOnline
                ? 'bg-[#10B981]/15 text-[#10B981] border-[#10B981]/30'
                : 'bg-[#F59E0B]/20 text-amber-700 dark:text-amber-300 border-[#F59E0B]/40'
            }`}
          >
            {isOnline ? <Wifi className="w-3.5 h-3.5" /> : <WifiOff className="w-3.5 h-3.5" />}
            {isOnline ? 'Online (Tap to Test Offline)' : 'Offline Mode Active'}
          </button>

          {queue.length > 0 && (
            <button
              onClick={() => void syncOfflineQueue()}
              disabled={!isOnline || syncing}
              className="bg-[#2563EB] text-white px-3.5 py-2 rounded-full text-xs font-black inline-flex items-center gap-1.5 disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${syncing ? 'animate-spin' : ''}`} />
              Sync Queue ({queue.length})
            </button>
          )}
        </div>
      </div>

      {banner && (
        <div className="bg-[#10B981]/15 border border-[#10B981]/30 text-emerald-800 dark:text-emerald-200 rounded-2xl px-4 py-2.5 text-xs flex justify-between">
          <span>{banner}</span>
          <button onClick={() => setBanner('')} className="underline font-bold">
            Close
          </button>
        </div>
      )}
      {errMsg && (
        <div className="bg-[#EF4444]/15 border border-[#EF4444]/40 text-red-800 dark:text-red-200 rounded-2xl px-4 py-2.5 text-xs">
          {errMsg}
        </div>
      )}

      {/* Assignment & Escalation Alerts */}
      {escalationNotifs.length > 0 && !selectedTask && (
        <div className="cs-card border border-[#F59E0B]/40 rounded-2xl p-3.5 space-y-1.5">
          <p className="text-xs font-black text-[#F59E0B] flex items-center gap-1.5">
            <Bell className="w-4 h-4" /> Alerts &amp; SLA Escalations ({escalationNotifs.length})
          </p>
          {escalationNotifs.map((n) => (
            <p key={n.id} className="text-xs cs-text-muted">
              • <b>{n.title}:</b> {n.message}
            </p>
          ))}
        </div>
      )}

      {/* TASK DETAIL & INSPECTION WORKSPACE */}
      {selectedTask ? (
        <div className="space-y-4">
          <button
            onClick={() => setSelectedTask(null)}
            className="text-xs font-bold cs-accent hover:underline"
          >
            ← Back to Assigned Tasks
          </button>

          <div className="cs-card border cs-border rounded-3xl p-4 sm:p-5 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-black cs-surface-muted cs-accent px-2.5 py-0.5 rounded-full">
                    {selectedTask.tracking_id}
                  </span>
                  <span className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full ${slaBadgeClass(selectedTask.sla_status)}`}>
                    SLA: {selectedTask.sla_status || 'On Track'}
                  </span>
                  <span className="text-xs font-bold cs-text-muted">
                    {selectedTask.priority_level} ({selectedTask.priority_score}/100)
                  </span>
                </div>
                <h3 className="font-black text-lg cs-text mt-2">{selectedTask.title}</h3>
                <p className="text-xs cs-text-muted mt-1">{selectedTask.description}</p>
                <p className="text-xs cs-text-subtle mt-1 flex items-center gap-1">
                  <MapPin className="w-3.5 h-3.5 cs-accent" />
                  {selectedTask.address || selectedTask.ward} ({selectedTask.ward})
                </p>
              </div>

              <a
                href={`https://www.google.com/maps/dir/?api=1&destination=${selectedTask.lat},${selectedTask.lng}`}
                target="_blank"
                rel="noreferrer"
                className="bg-[#2563EB] text-white font-black text-xs px-4 py-2.5 rounded-full inline-flex items-center gap-1.5 shrink-0"
              >
                <Navigation className="w-3.5 h-3.5" /> Navigate to Site
              </a>
            </div>

            {selectedTask.image_url && (
              <img
                src={selectedTask.image_url}
                alt="Citizen reported photo"
                className="w-full h-44 object-cover rounded-2xl border cs-border"
              />
            )}

            <MapView
              items={[selectedTask]}
              center={[selectedTask.lat, selectedTask.lng]}
              zoom={15}
              showClusters={false}
              height="200px"
            />

            {/* Field Inspection & Progress Form */}
            <div className="cs-surface-muted border cs-border rounded-2xl p-4 space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="font-black text-sm cs-text flex items-center gap-1.5">
                  <ClipboardCheck className="w-4 h-4 text-[#10B981]" /> Field Inspection &amp; Work Update
                </h4>
                <button
                  type="button"
                  onClick={captureGps}
                  className="cs-card border cs-border px-3 py-1.5 rounded-xl font-semibold cs-accent"
                >
                  GPS Check-In ({gps.lat}, {gps.lng})
                </button>
              </div>

              <div>
                <label className="font-bold cs-text-subtle">WORK STATUS</label>
                <select
                  value={workStatus}
                  onChange={(e) => setWorkStatus(e.target.value)}
                  className="mt-1 w-full cs-card border cs-border rounded-xl px-3 py-2.5"
                >
                  <option>Under Review</option>
                  <option>Officer Assigned</option>
                  <option>In Progress</option>
                  <option>Needs Information</option>
                  <option>Resolved</option>
                </select>
              </div>

              <div>
                <label className="font-bold cs-text-subtle">FIELD INSPECTION CHECKLIST</label>
                <div className="mt-1.5 grid sm:grid-cols-3 gap-2">
                  {[
                    ['siteVerified', 'Location & issue verified'],
                    ['safetySecured', 'Safety perimeter / barricades'],
                    ['evidenceCaptured', 'Before / after evidence'],
                  ].map(([key, label]) => {
                    const k = key as keyof typeof checklist;
                    return (
                      <label
                        key={key}
                        className="flex items-center gap-2 cs-card border cs-border rounded-xl px-3 py-2 cursor-pointer"
                      >
                        <input
                          type="checkbox"
                          checked={checklist[k]}
                          onChange={(e) => setChecklist((prev) => ({ ...prev, [k]: e.target.checked }))}
                        />
                        <span className="cs-text">{label}</span>
                      </label>
                    );
                  })}
                </div>
              </div>

              <div>
                <label className="font-bold cs-text-subtle">INSPECTION / RESOLUTION REMARKS</label>
                <textarea
                  rows={3}
                  value={remarks}
                  onChange={(e) => setRemarks(e.target.value)}
                  placeholder="Record field observations, measurements, materials used, or resolution report…"
                  className="mt-1 w-full cs-card border cs-border rounded-xl p-3"
                />
              </div>

              <div className="grid sm:grid-cols-2 gap-2">
                <label className="flex items-center justify-center gap-2 cs-card border cs-border py-2.5 px-3 rounded-xl cursor-pointer font-bold">
                  <Upload className="w-4 h-4 text-[#2563EB]" />
                  {uploading ? 'Uploading…' : `Progress Photo (${evidenceUrls.length})`}
                  <input
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    capture="environment"
                    className="hidden"
                    onChange={(e) => void uploadFieldPhoto(e.target.files?.[0], false)}
                  />
                </label>

                <label className="flex items-center justify-center gap-2 cs-card border cs-border py-2.5 px-3 rounded-xl cursor-pointer font-bold">
                  <Upload className="w-4 h-4 text-[#10B981]" />
                  {afterImageUrl ? 'After-Repair Photo ✓' : 'After-Repair Photo'}
                  <input
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    capture="environment"
                    className="hidden"
                    onChange={(e) => void uploadFieldPhoto(e.target.files?.[0], true)}
                  />
                </label>
              </div>

              <div className="flex flex-wrap gap-2 pt-1">
                <button
                  type="button"
                  onClick={saveLocalDraft}
                  className="cs-card border cs-border cs-text font-bold px-4 py-3 rounded-xl inline-flex items-center gap-1.5"
                >
                  <Save className="w-4 h-4" /> Save Draft Offline
                </button>
                <button
                  type="button"
                  onClick={() => void submitOrQueueInspection()}
                  className="flex-1 bg-[#10B981] text-slate-950 font-black px-5 py-3 rounded-xl inline-flex items-center justify-center gap-1.5"
                >
                  <Send className="w-4 h-4" />
                  {isOnline ? 'Submit Inspection & Update' : 'Queue Update Offline'}
                </button>
              </div>
            </div>
          </div>
        </div>
      ) : (
        /* TASK LIST VIEW */
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2 items-center justify-between">
            <div className="flex gap-1.5">
              {(
                [
                  ['pending', 'Pending Tasks'],
                  ['completed', 'Completed'],
                  ['all', 'All'],
                ] as const
              ).map(([id, lbl]) => (
                <button
                  key={id}
                  onClick={() => setView(id)}
                  className={`px-3.5 py-2 rounded-full text-xs font-bold ${
                    view === id ? 'bg-[#2563EB] text-white' : 'cs-card cs-text-muted border cs-border'
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>

            <div className="flex flex-wrap gap-2 text-xs">
              <select
                value={priFilter}
                onChange={(e) => setPriFilter(e.target.value)}
                className="cs-card border cs-border rounded-xl px-2.5 py-2"
              >
                <option value="All">Priority: All</option>
                <option>Critical</option>
                <option>High</option>
                <option>Medium</option>
                <option>Low</option>
              </select>
              <select
                value={slaFilter}
                onChange={(e) => setSlaFilter(e.target.value)}
                className="cs-card border cs-border rounded-xl px-2.5 py-2"
              >
                <option value="All">SLA: All</option>
                <option>Escalated</option>
                <option>Overdue</option>
                <option>Due Soon</option>
                <option>On Track</option>
              </select>
              <select
                value={wardFilter}
                onChange={(e) => setWardFilter(e.target.value)}
                className="cs-card border cs-border rounded-xl px-2.5 py-2"
              >
                <option>All Wards</option>
                {WARDS.map((w) => (
                  <option key={w}>{w}</option>
                ))}
              </select>
            </div>
          </div>

          {loading ? (
            <div className="grid md:grid-cols-2 gap-3">
              <SkeletonCard lines={3} />
              <SkeletonCard lines={3} />
            </div>
          ) : (
            <div className="grid md:grid-cols-2 gap-3">
              {tasks.map((t) => (
                <div
                  key={t.id}
                  className="cs-card border cs-border rounded-2xl p-4 space-y-2.5 hover:border-[#2563EB]/60 transition"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-black cs-accent">
                      {t.tracking_id}
                    </span>
                    <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${slaBadgeClass(t.sla_status)}`}>
                      {t.sla_status || 'On Track'}
                      {t.escalation_level ? ` • L${t.escalation_level}` : ''}
                    </span>
                  </div>
                  <h4 className="font-bold text-sm cs-text">{t.title}</h4>
                  <p className="text-xs cs-text-subtle flex items-center gap-1">
                    <MapPin className="w-3.5 h-3.5 cs-accent" /> {t.address || t.ward} ({t.ward})
                  </p>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] cs-text-subtle pt-1">
                    <span className="inline-flex items-center gap-1">
                      {t.status === 'Resolved' || t.status === 'Verified' ? (
                        <CheckCircle2 className="w-3.5 h-3.5 text-[#10B981]" />
                      ) : t.sla_status === 'Overdue' || t.sla_status === 'Escalated' ? (
                        <AlertTriangle className="w-3.5 h-3.5 text-[#EF4444]" />
                      ) : (
                        <Clock className="w-3.5 h-3.5 cs-accent" />
                      )}
                      {t.status} • {t.priority_level} ({t.priority_score})
                    </span>
                    <button
                      onClick={() => openTask(t)}
                      className="bg-[#2563EB] text-white font-bold px-3.5 py-1.5 rounded-full text-xs"
                    >
                      Open Task →
                    </button>
                  </div>
                </div>
              ))}
              {tasks.length === 0 && (
                <p className="md:col-span-2 text-center py-8 text-xs cs-text-subtle">
                  No field tasks match your filters.
                </p>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
