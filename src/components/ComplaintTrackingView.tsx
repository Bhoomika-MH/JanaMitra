import { useCallback, useEffect, useState } from 'react';
import {
  ArrowLeft,
  Bell,
  CalendarClock,
  CheckCircle2,
  Clock,
  AlertTriangle,
  GitMerge,
  MapPin,
  RefreshCw,
  RotateCcw,
  Star,
  Upload,
  Wifi,
  ShieldCheck,
  Send,
} from 'lucide-react';
import MapView from './MapView';
import { apiFetch, TrackingDetailResponse } from '../lib/api';
import { TransportMode } from '../lib/useRealtimeTracking';

interface Props {
  complaintId: number;
  transportMode: TransportMode;
  onBack: () => void;
  onUpdated: () => void;
}

function statusPillClass(status: string): string {
  if (status === 'Verified') return 'bg-emerald-600 text-white';
  if (status === 'Resolved') return 'bg-emerald-100 dark:bg-emerald-500/25 text-emerald-800 dark:text-emerald-300 border border-emerald-300 dark:border-emerald-500/40';
  if (status === 'Reopened' || status === 'Rejected') return 'bg-red-100 dark:bg-red-500/25 text-red-800 dark:text-red-200 border border-red-300 dark:border-red-500/40';
  if (status === 'Needs Information') return 'bg-amber-100 dark:bg-amber-500/25 text-amber-900 dark:text-amber-200 border border-amber-300 dark:border-amber-500/40';
  if (status === 'Cancelled') return 'cs-surface-muted cs-text-muted';
  if (status === 'In Progress' || status === 'Officer Assigned' || status === 'Assigned') {
    return 'bg-blue-100 dark:bg-blue-500/25 text-blue-800 dark:text-blue-200 border border-blue-200 dark:border-blue-500/30';
  }
  return 'bg-sky-100 text-sky-800 border border-sky-200';
}

export default function ComplaintTrackingView({
  complaintId,
  transportMode,
  onBack,
  onUpdated,
}: Props) {
  const [detail, setDetail] = useState<TrackingDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');
  const [actionBanner, setActionBanner] = useState('');

  // Citizen verification & reopening state
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState('');
  const [showReopenBox, setShowReopenBox] = useState(false);
  const [reopenReason, setReopenReason] = useState('');
  const [reopenPhotoUrl, setReopenPhotoUrl] = useState('');
  const [uploadingPhoto, setUploadingPhoto] = useState(false);

  // Needs information reply state
  const [infoReply, setInfoReply] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const loadDetail = useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true);
    try {
      const data = await apiFetch<TrackingDetailResponse>(`/api/complaints/${complaintId}/tracking`);
      setDetail(data);
      setError('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to load complaint tracking details.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [complaintId]);

  useEffect(() => {
    const t = setTimeout(() => {
      void loadDetail(false);
    }, 0);
    return () => clearTimeout(t);
  }, [loadDetail]);

  // Also refresh automatically on polling/live ticks via parent updates
  useEffect(() => {
    const timer = setInterval(() => {
      if (transportMode === 'polling') {
        void loadDetail(true);
      }
    }, 15000);
    return () => clearInterval(timer);
  }, [loadDetail, transportMode]);

  const uploadSupportPhoto = async (file: File | undefined) => {
    if (!file) return;
    setUploadingPhoto(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await apiFetch<{ url: string }>('/api/media/upload?kind=image', {
        method: 'POST',
        body: fd,
      });
      setReopenPhotoUrl(res.url);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Photo upload failed');
    } finally {
      setUploadingPhoto(false);
    }
  };

  const confirmResolution = async () => {
    setSubmitting(true);
    setError('');
    try {
      const updated = await apiFetch<TrackingDetailResponse>(`/api/complaints/${complaintId}/feedback`, {
        method: 'POST',
        body: JSON.stringify({
          rating,
          comment: comment || 'Citizen verified resolution.',
          verified: true,
        }),
      });
      setDetail(updated);
      setActionBanner('Resolution confirmed and complaint marked Verified.');
      onUpdated();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to verify resolution');
    } finally {
      setSubmitting(false);
    }
  };

  const submitReopen = async () => {
    if (reopenReason.trim().length < 5) {
      setError('Please describe why the issue remains unresolved (at least 5 characters).');
      return;
    }
    setSubmitting(true);
    setError('');
    try {
      const updated = await apiFetch<TrackingDetailResponse>(`/api/complaints/${complaintId}/reopen`, {
        method: 'POST',
        body: JSON.stringify({
          reason: reopenReason.trim(),
          evidence_url: reopenPhotoUrl,
        }),
      });
      setDetail(updated);
      setShowReopenBox(false);
      setReopenReason('');
      setReopenPhotoUrl('');
      setActionBanner('Reopening request submitted and responsible authority notified.');
      onUpdated();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to reopen complaint');
    } finally {
      setSubmitting(false);
    }
  };

  const submitInfoResponse = async () => {
    if (infoReply.trim().length < 3) return;
    setSubmitting(true);
    setError('');
    try {
      const updated = await apiFetch<TrackingDetailResponse>(`/api/complaints/${complaintId}/respond-info`, {
        method: 'POST',
        body: JSON.stringify({
          response_text: infoReply.trim(),
          evidence_url: reopenPhotoUrl,
        }),
      });
      setDetail(updated);
      setInfoReply('');
      setReopenPhotoUrl('');
      setActionBanner('Additional information sent back for authority review.');
      onUpdated();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to submit information');
    } finally {
      setSubmitting(false);
    }
  };

  const toggleNotificationRead = async (notifId: number, currentlyRead: number) => {
    await apiFetch(`/api/notifications/${notifId}/${currentlyRead ? 'unread' : 'read'}`, {
      method: 'PUT',
    });
    await loadDetail(true);
    onUpdated();
  };

  if (loading) {
    return (
      <div className="cs-card border cs-border rounded-3xl p-8 text-center cs-text-subtle">
        Loading live complaint tracker…
      </div>
    );
  }

  if (error && !detail) {
    return (
      <div className="cs-card border border-red-200 dark:border-red-500/30 rounded-3xl p-6 space-y-3">
        <p className="text-red-700 dark:text-red-300 font-semibold text-sm">{error}</p>
        <button onClick={onBack} className="text-sm font-bold text-blue-600 underline">
          ← Back to My Complaint Tracking
        </button>
      </div>
    );
  }

  if (!detail) return null;
  const { complaint: c, timeline, public_history, incident_summary, resolution_evidence, notifications } = detail;

  return (
    <div className="space-y-5">
      {/* Top Tracking Header */}
      <div className="cs-card border cs-border rounded-3xl p-4 sm:p-5 space-y-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <button
            onClick={onBack}
            className="inline-flex items-center gap-1.5 text-sm font-bold cs-text-muted hover:text-blue-600"
          >
            <ArrowLeft className="w-4 h-4" /> Back to My Complaint Tracking
          </button>

          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-[11px] font-bold px-2.5 py-1 rounded-full cs-surface-muted cs-text-muted border cs-border">
              <Wifi className={`w-3.5 h-3.5 ${transportMode === 'polling' ? 'text-amber-600' : 'text-emerald-600'}`} />
              {transportMode === 'websocket'
                ? 'Live (WebSocket)'
                : transportMode === 'sse'
                  ? 'Live (SSE)'
                  : 'Polling Fallback'}
            </span>
            <button
              onClick={() => void loadDetail(true)}
              disabled={refreshing}
              className="inline-flex items-center gap-1 text-xs font-bold px-3 py-1.5 rounded-full bg-blue-50 dark:bg-blue-500/15 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-500/30 hover:bg-blue-100 dark:bg-blue-500/25"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} /> Refresh
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-start justify-between gap-4 border-t cs-border pt-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs font-black tracking-wider bg-slate-900 text-white px-3 py-1 rounded-full">
                {c.tracking_id}
              </span>
              <span className={`text-xs font-bold px-3 py-1 rounded-full ${statusPillClass(timeline.current_status)}`}>
                {timeline.current_status}
              </span>
              <span className="text-xs font-bold px-2.5 py-1 rounded-full cs-surface-muted cs-text-muted">
                {c.priority_level} ({c.priority_score}/100)
              </span>
            </div>
            <h2 className="text-xl font-black cs-text pt-1">{c.title}</h2>
            <p className="text-xs cs-text-subtle">
              {c.category} • Department: <b>{c.department_name}</b> • Handler: <b>{c.assigned_handler}</b>
            </p>
          </div>

          <div className="text-xs cs-text-muted space-y-1 cs-surface-subtle border cs-border rounded-2xl p-3 min-w-[220px]">
            <p>
              Submitted: <b>{new Date(c.created_at).toLocaleString('en-IN')}</b>
            </p>
            <p>
              Last Updated: <b>{new Date(c.updated_at).toLocaleString('en-IN')}</b>
            </p>
            {c.expected_resolution_at && (
              <p className="text-blue-700 dark:text-blue-300 flex items-center gap-1">
                <CalendarClock className="w-3.5 h-3.5" />
                Expected Resolution: <b>{new Date(c.expected_resolution_at).toLocaleDateString('en-IN')}</b>
              </p>
            )}
          </div>
        </div>

        {error && (
          <div className="bg-red-50 dark:bg-red-500/15 border border-red-200 dark:border-red-500/30 text-red-800 dark:text-red-200 rounded-xl px-3.5 py-2.5 text-xs">
            {error}
          </div>
        )}
        {actionBanner && (
          <div className="bg-emerald-50 dark:bg-emerald-500/15 border border-emerald-200 dark:border-emerald-500/30 text-emerald-900 dark:text-emerald-200 rounded-xl px-3.5 py-2.5 text-xs font-semibold">
            {actionBanner}
          </div>
        )}
      </div>

      {/* Exceptional Status Alert & Needs Information Reply */}
      {timeline.is_exceptional && (
        <div
          className={`rounded-2xl p-4 border space-y-3 ${
            timeline.exceptional_status === 'Needs Information'
              ? 'bg-amber-50 dark:bg-amber-500/15 border-amber-300 dark:border-amber-500/40 text-amber-950 dark:text-amber-100'
              : 'bg-red-50 dark:bg-red-500/15 border-red-200 dark:border-red-500/30 text-red-900 dark:text-red-100'
          }`}
        >
          <p className="font-black text-sm flex items-center gap-2">
            <AlertTriangle className="w-4 h-4" />
            Status Notice: {timeline.exceptional_status}
          </p>
          {timeline.exceptional_status === 'Needs Information' && (
            <div className="space-y-2">
              <p className="text-xs">
                The reviewing authority requested clarification or supporting evidence. Reply below to resume processing:
              </p>
              <textarea
                rows={2}
                value={infoReply}
                onChange={(e) => setInfoReply(e.target.value)}
                placeholder="Provide exact landmark, additional details, or clarification…"
                className="w-full cs-card border border-amber-300 dark:border-amber-500/40 rounded-xl p-2.5 text-xs"
              />
              <div className="flex flex-wrap items-center gap-2">
                <label className="inline-flex items-center gap-1.5 cs-card border border-amber-300 dark:border-amber-500/40 px-3 py-1.5 rounded-xl text-xs font-bold cursor-pointer">
                  <Upload className="w-3.5 h-3.5" />
                  {uploadingPhoto ? 'Uploading…' : reopenPhotoUrl ? 'Photo Attached ✓' : 'Attach Photo'}
                  <input
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    className="hidden"
                    onChange={(e) => void uploadSupportPhoto(e.target.files?.[0])}
                  />
                </label>
                <button
                  onClick={() => void submitInfoResponse()}
                  disabled={submitting}
                  className="bg-amber-600 text-white font-bold text-xs px-4 py-2 rounded-xl inline-flex items-center gap-1"
                >
                  <Send className="w-3.5 h-3.5" /> Submit Information
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Consolidated Incident Relationship Banner */}
      {incident_summary && (
        <div className="bg-blue-50 dark:bg-blue-500/15 border border-blue-200 dark:border-blue-500/30 rounded-2xl p-4 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs font-black text-blue-900 dark:text-blue-100 flex items-center gap-1.5">
              <GitMerge className="w-4 h-4 text-blue-700 dark:text-blue-300" />
              Linked to Consolidated Incident #{incident_summary.id}
            </p>
            <span className="text-xs font-bold text-blue-800 dark:text-blue-200 cs-card border border-blue-200 dark:border-blue-500/30 px-2.5 py-0.5 rounded-full">
              {incident_summary.complaint_count} anonymized reports • Cluster Status: {incident_summary.status}
            </span>
          </div>
          <p className="text-xs font-semibold cs-text">{incident_summary.title}</p>
          <p className="text-xs cs-text-muted">{incident_summary.summary}</p>
          {incident_summary.public_history.length > 0 && (
            <div className="cs-surface-subtle rounded-xl p-2.5 border border-blue-200 dark:border-blue-500/30 dark:border-blue-500/30 space-y-1">
              <p className="text-[10px] font-bold text-blue-800 dark:text-blue-200 uppercase">Public Incident Cluster Updates</p>
              {incident_summary.public_history.map((ih) => (
                <p key={ih.id} className="text-[11px] cs-text-muted">
                  <b>{ih.to_status}</b> ({new Date(ih.created_at).toLocaleString('en-IN')}): {ih.note}
                </p>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Main 2-Column Tracking Layout */}
      <div className="grid lg:grid-cols-[1fr_1.15fr] gap-5">
        {/* LEFT: VISUAL 8-STAGE TIMELINE + COMPLAINT INFO + MAP */}
        <div className="space-y-5">
          {/* B. Visual 8-Stage Status Timeline */}
          <div className="cs-card border cs-border rounded-3xl p-5 space-y-4">
            <h3 className="font-black text-base cs-text">Lifecycle Status Timeline</h3>
            <div className="space-y-3">
              {timeline.stages.map((st, idx) => {
                const isDone = st.state === 'completed';
                const isCur = st.state === 'current';
                return (
                  <div key={st.key} className="flex gap-3">
                    <div className="flex flex-col items-center">
                      <div
                        className={`w-7 h-7 rounded-full flex items-center justify-center text-xs font-black border ${
                          isDone
                            ? 'bg-emerald-600 text-white border-emerald-600'
                            : isCur
                              ? 'bg-[#2563EB] text-white border-[#2563EB] ring-4 ring-blue-100'
                              : 'cs-surface-muted cs-text-subtle cs-border'
                        }`}
                      >
                        {isDone ? <CheckCircle2 className="w-4 h-4" /> : st.step}
                      </div>
                      {idx < timeline.stages.length - 1 && (
                        <div className={`w-0.5 flex-1 min-h-[20px] ${isDone ? 'bg-emerald-400' : 'cs-surface-muted'}`} />
                      )}
                    </div>
                    <div className="pb-2 flex-1">
                      <div className="flex flex-wrap items-center justify-between gap-1">
                        <p
                          className={`text-sm font-bold ${
                            isDone ? 'cs-text' : isCur ? 'text-blue-700 dark:text-blue-300' : 'cs-text-subtle'
                          }`}
                        >
                          {st.label}
                        </p>
                        <span className="text-[11px] cs-text-subtle">
                          {st.timestamp ? new Date(st.timestamp).toLocaleString('en-IN') : 'Pending'}
                        </span>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* A. Complaint Information & Location Map */}
          <div className="cs-card border cs-border rounded-3xl p-5 space-y-3">
            <h3 className="font-black text-base cs-text">Complaint Information</h3>
            <p className="text-sm cs-text-muted">{c.description}</p>
            {c.translated_text && c.original_language !== 'English' && (
              <p className="text-xs text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-500/15 rounded-xl p-2.5">
                <b>Translation ({c.original_language} → EN):</b> {c.translated_text}
              </p>
            )}
            <div className="cs-surface-subtle rounded-xl p-3 text-xs cs-text-muted space-y-1 border cs-border">
              <p><b>AI Summary:</b> {c.ai_summary}</p>
              <p className="flex items-center gap-1">
                <MapPin className="w-3.5 h-3.5 text-blue-600" />
                {c.address || c.ward} ({c.ward})
              </p>
            </div>

            {c.image_url && (
              <div>
                <p className="text-[11px] font-bold cs-text-subtle mb-1">SUBMITTED PHOTOGRAPH</p>
                <img
                  src={c.image_url}
                  alt="Submitted complaint evidence"
                  className="w-full h-44 object-cover rounded-2xl border cs-border"
                />
              </div>
            )}

            {c.progress_photos && c.progress_photos.length > 0 && (
              <div className="space-y-2">
                <p className="text-[11px] font-bold cs-text-subtle">FIELD PROGRESS PHOTOGRAPHS</p>
                <div className="grid grid-cols-2 gap-2">
                  {c.progress_photos.map((p, idx) => (
                    <div key={idx} className="border cs-border rounded-xl overflow-hidden cs-surface-subtle">
                      <img src={p.url} alt={p.caption} className="w-full h-24 object-cover" />
                      <p className="text-[10px] p-1.5 cs-text-muted">{p.caption}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <MapView
              items={[
                {
                  id: c.id,
                  kind: 'complaint',
                  title: c.title,
                  category: c.category,
                  priority_level: c.priority_level,
                  priority_score: c.priority_score,
                  ward: c.ward,
                  status: c.status,
                  lat: c.lat,
                  lng: c.lng,
                },
              ]}
              center={[c.lat, c.lng]}
              zoom={15}
                            showClusters={false}
              height="210px"
            />
          </div>
        </div>

        {/* RIGHT: ACTION HISTORY, RESOLUTION EVIDENCE & VERIFICATION, NOTIFICATIONS */}
        <div className="space-y-5">
          {/* C. Chronological Action History */}
          <div className="cs-card border cs-border rounded-3xl p-5 space-y-3">
            <h3 className="font-black text-base cs-text">Public Action History</h3>
            <div className="space-y-2.5 max-h-[340px] overflow-y-auto pr-1">
              {public_history.map((item) => (
                <div key={item.id} className="cs-surface-subtle border cs-border rounded-2xl p-3 text-xs space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-bold cs-text">
                      {item.status}
                      {item.source === 'incident_cluster' && (
                        <span className="ml-1.5 text-[10px] text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-500/15 px-2 py-0.5 rounded-full">
                          Cluster Update
                        </span>
                      )}
                    </span>
                    <span className="text-[11px] cs-text-subtle">
                      {new Date(item.timestamp).toLocaleString('en-IN')}
                    </span>
                  </div>
                  <p className="cs-text-muted">{item.remarks}</p>
                  <p className="text-[11px] cs-text-subtle">
                    Responsible: <b>{item.responsible_actor}</b>
                  </p>
                  {item.evidence_url && (
                    <img
                      src={item.evidence_url}
                      alt="Update evidence"
                      className="h-24 w-36 object-cover rounded-xl border cs-border mt-1"
                    />
                  )}
                </div>
              ))}
              {public_history.length === 0 && (
                <p className="text-xs cs-text-subtle">No public history entries recorded yet.</p>
              )}
            </div>
          </div>

          {/* E. Resolution Evidence Gallery & Citizen Verification / Reopening */}
          <div className="cs-card border cs-border rounded-3xl p-5 space-y-4">
            <h3 className="font-black text-base cs-text flex items-center gap-2">
              <ShieldCheck className="w-5 h-5 text-emerald-600" />
              Resolution Evidence &amp; Verification
            </h3>

            {c.resolution_notes && (
              <div className="bg-emerald-50 dark:bg-emerald-500/15 border border-emerald-200 dark:border-emerald-500/30 rounded-xl p-3 text-xs text-emerald-950 dark:text-emerald-100">
                <b>Authority Resolution Summary:</b> {c.resolution_notes}
              </div>
            )}

            {resolution_evidence.length > 0 ? (
              <div className="space-y-3">
                {resolution_evidence.map((ev) => (
                  <div key={ev.id} className="cs-surface-subtle border cs-border rounded-2xl p-3 space-y-2">
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <p className="text-[10px] font-bold cs-text-subtle mb-1">BEFORE</p>
                        {ev.before_url ? (
                          <img src={ev.before_url} alt="Before repair" className="w-full h-32 object-cover rounded-xl border cs-border" />
                        ) : (
                          <div className="h-32 rounded-xl cs-surface-muted flex items-center justify-center text-xs cs-text-subtle">
                            No before photo
                          </div>
                        )}
                      </div>
                      <div>
                        <p className="text-[10px] font-bold cs-text-subtle mb-1">AFTER</p>
                        {ev.after_url ? (
                          <img src={ev.after_url} alt="After repair" className="w-full h-32 object-cover rounded-xl border cs-border" />
                        ) : (
                          <div className="h-32 rounded-xl cs-surface-muted flex items-center justify-center text-xs cs-text-subtle">
                            Pending
                          </div>
                        )}
                      </div>
                    </div>
                    <p className="text-xs cs-text-muted">
                      <b>AI Visual Change Check ({Math.round(ev.ai_change_score * 100)}%):</b> {ev.ai_visual_diff_summary}
                    </p>
                    <p className="text-[11px] font-bold cs-text-muted">
                      Verification State: {ev.human_verified ? 'Verified' : 'Awaiting Citizen / Supervisor Confirmation'}
                    </p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs cs-text-subtle flex items-center gap-1.5">
                <Clock className="w-4 h-4" /> Resolution evidence will appear here once submitted by the authority.
              </p>
            )}

            {/* Citizen Confirm or Request Reopen */}
            {(c.status === 'Resolved' || c.status === 'Reopened') && (
              <div className="cs-surface-subtle border cs-border rounded-2xl p-4 space-y-3">
                {c.status === 'Resolved' && (
                  <>
                    <p className="text-xs font-black cs-text">
                      Does the resolution evidence confirm the issue is fixed?
                    </p>
                    <div className="flex flex-wrap items-center gap-2">
                      <div className="flex gap-1">
                        {[1, 2, 3, 4, 5].map((star) => (
                          <button key={star} type="button" onClick={() => setRating(star)}>
                            <Star
                              className={`w-5 h-5 ${
                                rating >= star ? 'text-amber-400 fill-amber-400' : 'cs-text-subtle'
                              }`}
                            />
                          </button>
                        ))}
                      </div>
                      <input
                        value={comment}
                        onChange={(e) => setComment(e.target.value)}
                        placeholder="Optional satisfaction feedback…"
                        className="flex-1 min-w-[180px] cs-card border cs-border rounded-xl px-3 py-1.5 text-xs"
                      />
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        onClick={() => void confirmResolution()}
                        disabled={submitting}
                        className="bg-emerald-600 text-white text-xs font-bold px-4 py-2.5 rounded-full"
                      >
                        ✓ Confirm Resolution (Verify)
                      </button>
                      <button
                        onClick={() => setShowReopenBox((s) => !s)}
                        className="bg-red-50 dark:bg-red-500/15 text-red-700 dark:text-red-300 border border-red-200 dark:border-red-500/30 text-xs font-bold px-4 py-2.5 rounded-full inline-flex items-center gap-1"
                      >
                        <RotateCcw className="w-3.5 h-3.5" /> Issue Unresolved — Request Reopening
                      </button>
                    </div>
                  </>
                )}

                {(showReopenBox || c.status === 'Reopened') && c.status === 'Resolved' && (
                  <div className="pt-2 border-t cs-border space-y-2">
                    <textarea
                      rows={2}
                      value={reopenReason}
                      onChange={(e) => setReopenReason(e.target.value)}
                      placeholder="Explain why the issue remains unresolved…"
                      className="w-full cs-card border border-red-200 dark:border-red-500/30 rounded-xl p-2.5 text-xs"
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      <label className="inline-flex items-center gap-1.5 cs-card border cs-border px-3 py-1.5 rounded-xl text-xs font-semibold cursor-pointer">
                        <Upload className="w-3.5 h-3.5 text-blue-600" />
                        {uploadingPhoto ? 'Uploading…' : reopenPhotoUrl ? 'Supporting Photo Attached ✓' : 'Upload Supporting Photo'}
                        <input
                          type="file"
                          accept="image/png,image/jpeg,image/webp"
                          className="hidden"
                          onChange={(e) => void uploadSupportPhoto(e.target.files?.[0])}
                        />
                      </label>
                      <button
                        onClick={() => void submitReopen()}
                        disabled={submitting}
                        className="bg-red-600 text-white text-xs font-bold px-4 py-2 rounded-xl"
                      >
                        Submit Reopening Request
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}

            {c.status === 'Verified' && (
              <div className="bg-emerald-50 dark:bg-emerald-500/15 border border-emerald-200 dark:border-emerald-500/30 rounded-xl p-3 text-xs text-emerald-900 dark:text-emerald-200 font-semibold">
                ✓ Resolution Verified{c.verified_at ? ` on ${new Date(c.verified_at).toLocaleString('en-IN')}` : ''}.
              </div>
            )}
          </div>

          {/* F. Complaint Notification History */}
          <div className="cs-card border cs-border rounded-3xl p-5 space-y-3">
            <h3 className="font-black text-base cs-text flex items-center gap-2">
              <Bell className="w-4 h-4 text-blue-600" /> Notification History ({notifications.length})
            </h3>
            <div className="space-y-2 max-h-56 overflow-y-auto">
              {notifications.map((n) => (
                <div
                  key={n.id}
                  className={`rounded-xl p-3 border text-xs flex items-start justify-between gap-2 ${
                    n.is_read ? 'cs-surface-subtle cs-border' : 'bg-blue-50 dark:bg-blue-500/15 border-blue-200 dark:border-blue-500/30'
                  }`}
                >
                  <div>
                    <p className="font-bold cs-text">{n.title}</p>
                    <p className="cs-text-muted">{n.message}</p>
                    <p className="text-[10px] cs-text-subtle mt-0.5">
                      {new Date(n.created_at).toLocaleString('en-IN')}
                    </p>
                  </div>
                  <button
                    onClick={() => void toggleNotificationRead(n.id, n.is_read)}
                    className="text-[11px] font-bold text-blue-600 hover:underline shrink-0"
                  >
                    {n.is_read ? 'Mark unread' : 'Mark read'}
                  </button>
                </div>
              ))}
              {notifications.length === 0 && (
                <p className="text-xs cs-text-subtle">No notifications recorded for this complaint yet.</p>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
