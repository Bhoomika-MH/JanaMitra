import { useCallback, useEffect, useRef, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Mic,
  MicOff,
  MapPin,
  Upload,
  Sparkles,
  Send,
  Clock,
  CheckCircle2,
  AlertTriangle,
  Bell,
  Navigation,
  Languages,
  ChevronRight,
  ChevronLeft,
  ShieldCheck,
  FileAudio,
  Search,
  CalendarClock,
  Wifi,
  RefreshCw,
  Camera,
  User as UserIcon,
} from 'lucide-react';
import MapView from '../components/MapView';
import ComplaintTrackingView from '../components/ComplaintTrackingView';
import ThemeToggle from '../components/ThemeToggle';
import { SkeletonCard } from '../components/MotionPrimitives';
import {
  apiFetch,
  AuthUser,
  ComplaintItem,
  IncidentItem,
  MyTrackingItem,
  NotificationItem,
  WARDS,
} from '../lib/api';
import { useRealtimeTracking } from '../lib/useRealtimeTracking';

const CATEGORIES = [
  'Auto-detect',
  'Potholes',
  'Roads',
  'Drainage',
  'Water Supply',
  'Electricity',
  'Garbage',
  'Streetlights',
  'Public Safety',
  'Parks',
];

const SPEECH_LANG_MAP: Record<string, string> = {
  auto: 'en-IN',
  en: 'en-IN',
  kn: 'kn-IN',
  hi: 'hi-IN',
  ta: 'ta-IN',
  te: 'te-IN',
};

interface AnalyzeResponse {
  language: { code: string; name: string; confidence: number };
  originalText: string;
  translatedText: string;
  translationConfidence: number;
  translationMethod: string;
  category: string;
  severity: 'Critical' | 'High' | 'Medium' | 'Low';
  confidence: number;
  priority: {
    score: number;
    level: 'Critical' | 'High' | 'Medium' | 'Low';
    explanation: string;
    factors: Record<string, number>;
  };
  recommendedDepartment: string;
  departmentReason: string;
  summary: string;
  entities: { type: string; value: string }[];
  needsInfo: string[];
  nearbyIncidents: {
    id: number;
    title: string;
    category: string;
    status: string;
    priority_level: string;
    priority_score: number;
    complaint_count: number;
    distance_m: number;
  }[];
  imageInsight?: string | null;
  audioInsight?: string | null;
  confirmationNotice: string;
}

function priorityBadge(level: string): string {
  if (level === 'Critical') return 'bg-red-50 dark:bg-red-500/15 text-red-700 dark:text-red-300 border-red-200 dark:border-red-500/30';
  if (level === 'High') return 'bg-amber-50 dark:bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/30';
  if (level === 'Medium') return 'bg-sky-50 dark:bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-500/30';
  return 'bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/30';
}

function statusBadge(status: string): string {
  if (status === 'Verified') return 'bg-emerald-600 text-white';
  if (status === 'Resolved') return 'bg-emerald-100 dark:bg-emerald-500/25 text-emerald-800 dark:text-emerald-200';
  if (status === 'Reopened' || status === 'Rejected') return 'bg-red-100 dark:bg-red-500/25 text-red-800 dark:text-red-200';
  if (status === 'Needs Information') return 'bg-amber-100 dark:bg-amber-500/25 text-amber-900 dark:text-amber-200';
  if (status === 'In Progress' || status === 'Assigned' || status === 'Officer Assigned') return 'bg-blue-100 dark:bg-blue-500/25 text-blue-800 dark:text-blue-200';
  return 'bg-amber-100 dark:bg-amber-500/25 text-amber-800 dark:text-amber-200';
}

export default function CitizenApp({ user }: { user: AuthUser }) {
  const [complaints, setComplaints] = useState<ComplaintItem[]>([]);
  const [myTracking, setMyTracking] = useState<MyTrackingItem[]>([]);
  const [incidents, setIncidents] = useState<IncidentItem[]>([]);
  const [notifs, setNotifs] = useState<NotificationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState('');

  const [tab, setTab] = useState<'home' | 'report' | 'mine' | 'map' | 'profile'>('home');
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [trackingComplaintId, setTrackingComplaintId] = useState<number | null>(null);
  const [trackingVersion, setTrackingVersion] = useState(0);

  // Tracking filters & sorting
  const [trackQuery, setTrackQuery] = useState('');
  const [trackStatus, setTrackStatus] = useState('All');
  const [trackCategory, setTrackCategory] = useState('All');
  const [trackSort, setTrackSort] = useState<'newest' | 'updated' | 'priority' | 'oldest'>('newest');
  const [showNotifPanel, setShowNotifPanel] = useState(false);

  const [form, setForm] = useState({
    title: '',
    description: '',
    category: 'Auto-detect',
    ward: user.ward || WARDS[0],
    address: '',
    lat: 12.9352,
    lng: 77.6245,
    phone: user.phone || '',
    voiceLang: 'auto',
    linkToIncidentId: null as number | null,
  });

  const [transcript, setTranscript] = useState('');
  const [editableTranslation, setEditableTranslation] = useState('');
  const [editableSummary, setEditableSummary] = useState('');
  const [userConfirmed, setUserConfirmed] = useState(true);
  const [listening, setListening] = useState(false);
  const recRef = useRef<{ stop: () => void } | null>(null);

  const [uploadedImageUrl, setUploadedImageUrl] = useState('');
  const [uploadedImageName, setUploadedImageName] = useState('');
  const [uploadingMedia, setUploadingMedia] = useState(false);

  const [analysis, setAnalysis] = useState<AnalyzeResponse | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitBanner, setSubmitBanner] = useState<string>('');

  const [mapHeatmap, setMapHeatmap] = useState(false);

  const loadData = useCallback(async () => {
    try {
      const qs = new URLSearchParams();
      if (trackQuery.trim()) qs.set('q', trackQuery.trim());
      if (trackStatus !== 'All') qs.set('status', trackStatus);
      if (trackCategory !== 'All') qs.set('category', trackCategory);
      qs.set('sort', trackSort);

      const [c, mt, i, n] = await Promise.all([
        apiFetch<ComplaintItem[]>('/api/complaints'),
        apiFetch<MyTrackingItem[]>(`/api/complaints/my?${qs.toString()}`),
        apiFetch<IncidentItem[]>('/api/incidents'),
        apiFetch<NotificationItem[]>('/api/notifications'),
      ]);
      setErrorMsg('');
      setComplaints(c);
      setMyTracking(mt);
      setIncidents(i);
      setNotifs(n);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : 'Failed to load civic records');
    } finally {
      setLoading(false);
    }
  }, [trackQuery, trackStatus, trackCategory, trackSort]);

  useEffect(() => {
    const t = setTimeout(() => {
      void loadData();
    }, 0);
    return () => clearTimeout(t);
  }, [loadData]);

  const { mode: transportMode } = useRealtimeTracking(true, () => {
    void loadData();
    setTrackingVersion((v) => v + 1);
  });

  const startVoice = () => {
    const win = window as unknown as {
      SpeechRecognition?: new () => {
        lang: string;
        interimResults: boolean;
        onresult: (e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
        onend: () => void;
        onerror: () => void;
        start: () => void;
        stop: () => void;
      };
      webkitSpeechRecognition?: new () => {
        lang: string;
        interimResults: boolean;
        onresult: (e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
        onend: () => void;
        onerror: () => void;
        start: () => void;
        stop: () => void;
      };
    };
    const SR = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!SR) {
      alert('Browser voice capture requires Chrome/Edge. You can still upload an audio file or type in any language.');
      return;
    }
    const rec = new SR();
    rec.lang = SPEECH_LANG_MAP[form.voiceLang] || 'en-IN';
    rec.interimResults = true;
    rec.onresult = (e) => {
      let text = '';
      for (let i = 0; i < e.results.length; i += 1) {
        text += e.results[i][0].transcript;
      }
      setTranscript(text);
      setForm((prev) => ({
        ...prev,
        description: text,
        title: prev.title || text.slice(0, 65),
      }));
    };
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    recRef.current = rec;
    setListening(true);
    rec.start();
  };

  const handlePhotoUpload = async (file: File | undefined) => {
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      setErrorMsg('Image exceeds maximum 5 MB upload size. Please pick a smaller image.');
      return;
    }
    setUploadingMedia(true);
    setErrorMsg('');
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await apiFetch<{ url: string; filename: string }>('/api/media/upload?kind=image', {
        method: 'POST',
        body: fd,
      });
      setUploadedImageUrl(res.url);
      setUploadedImageName(res.filename);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : 'Photo upload failed');
    } finally {
      setUploadingMedia(false);
    }
  };

  const handleAudioUpload = async (file: File | undefined) => {
    if (!file) return;
    setUploadingMedia(true);
    setErrorMsg('');
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await apiFetch<{ transcript: string; engine: string }>(
        `/api/stt/transcribe?transcript_hint=${encodeURIComponent(form.description || file.name)}&language=${form.voiceLang}`,
        { method: 'POST', body: fd }
      );
      if (res.transcript) {
        setTranscript(res.transcript);
        if (!form.description) {
          setForm((prev) => ({ ...prev, description: res.transcript }));
        }
      }
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : 'Audio upload failed');
    } finally {
      setUploadingMedia(false);
    }
  };

  const runAnalysis = async () => {
    if (!form.title.trim() && !form.description.trim()) {
      setErrorMsg('Please enter a short title and description (text or voice) first.');
      return;
    }
    setAnalyzing(true);
    setErrorMsg('');
    try {
      const res = await apiFetch<AnalyzeResponse>('/api/analyze', {
        method: 'POST',
        body: JSON.stringify({
          title: form.title,
          text: form.description,
          lat: form.lat,
          lng: form.lng,
          ward: form.ward,
          image_name: uploadedImageName,
          image_path: uploadedImageUrl,
          has_audio: Boolean(transcript),
          audio_transcript: transcript,
        }),
      });
      setAnalysis(res);
      setEditableTranslation(res.translatedText);
      setEditableSummary(res.summary);
      setStep(3);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : 'AI analysis failed');
    } finally {
      setAnalyzing(false);
    }
  };

  const submitComplaint = async () => {
    if (!form.title.trim() || !form.description.trim()) {
      setErrorMsg('Title and description are required.');
      return;
    }
    setSubmitting(true);
    setErrorMsg('');
    try {
      const created = await apiFetch<
        ComplaintItem & {
          match?: { M?: number; isDuplicate?: boolean; needsReview?: boolean };
          departmentRecommendation?: { recommended_department_name?: string };
        }
      >('/api/complaints', {
        method: 'POST',
        body: JSON.stringify({
          title: form.title,
          description: form.description,
          translated_text: editableTranslation || analysis?.translatedText,
          ai_summary: editableSummary || analysis?.summary,
          audio_transcript: transcript,
          user_confirmed: userConfirmed,
          category: form.category === 'Auto-detect' ? analysis?.category || 'Auto-detect' : form.category,
          severity: analysis?.severity,
          lat: form.lat,
          lng: form.lng,
          address: form.address,
          ward: form.ward,
          citizen_phone: form.phone,
          image_url: uploadedImageUrl,
          image_insight: analysis?.imageInsight || '',
          link_to_incident_id: form.linkToIncidentId,
        }),
      });

      const matchMsg = created.match?.isDuplicate
        ? `Filed (${created.tracking_id || `#${created.id}`}) and linked to consolidated Incident #${created.incident_id} (Match M=${created.match.M}).`
        : created.match?.needsReview
          ? `Filed (${created.tracking_id || `#${created.id}`}) — possible duplicate flagged for officer human review (M=${created.match.M}).`
          : `Filed (${created.tracking_id || `#${created.id}`}) and routed to ${created.departmentRecommendation?.recommended_department_name || 'assigned department'}.`;

      setSubmitBanner(matchMsg);
      setAnalysis(null);
      setTranscript('');
      setEditableTranslation('');
      setEditableSummary('');
      setUploadedImageUrl('');
      setUploadedImageName('');
      setForm({
        title: '',
        description: '',
        category: 'Auto-detect',
        ward: user.ward || WARDS[0],
        address: '',
        lat: 12.9352,
        lng: 77.6245,
        phone: user.phone || '',
        voiceLang: 'auto',
        linkToIncidentId: null,
      });
      setStep(1);
      await loadData();
      setTrackingComplaintId(created.id);
      setTab('mine');
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : 'Submission failed');
    } finally {
      setSubmitting(false);
    }
  };

  const useGPS = () => {
    if (!navigator.geolocation) {
      setErrorMsg('Browser geolocation is unavailable.');
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) =>
        setForm((prev) => ({
          ...prev,
          lat: Number(pos.coords.latitude.toFixed(5)),
          lng: Number(pos.coords.longitude.toFixed(5)),
        })),
      () => setErrorMsg('Could not access GPS permission. Click directly on the map to drop a pin.')
    );
  };

  const markNotifRead = async (id: number, unread = false) => {
    await apiFetch(`/api/notifications/${id}/${unread ? 'unread' : 'read'}`, { method: 'PUT' });
    setNotifs((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: unread ? 0 : 1 } : n)));
  };

  const markAllRead = async () => {
    await apiFetch('/api/notifications/read-all', { method: 'PUT' });
    setNotifs((prev) => prev.map((n) => ({ ...n, is_read: 1 })));
  };

  if (loading) {
    return (
      <div className="cs-surface-subtle cs-text rounded-[28px] p-6 border cs-border space-y-4">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <SkeletonCard lines={1} />
          <SkeletonCard lines={1} />
          <SkeletonCard lines={1} />
          <SkeletonCard lines={1} />
        </div>
        <SkeletonCard lines={4} />
      </div>
    );
  }

  const unreadNotifs = notifs.filter((n) => !n.is_read);

  return (
    <div className="cs-surface-subtle cs-text rounded-[28px] p-4 sm:p-6 border cs-border shadow-sm space-y-5">
      {/* Citizen Portal Header & Navigation */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b cs-border pb-4">
        <div>
          <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-500/15 border border-blue-200 dark:border-blue-500/30 px-2.5 py-1 rounded-full">
            <ShieldCheck className="w-3.5 h-3.5" /> Janamitra Citizen Portal • Private & Multilingual
          </span>
          <h2 className="font-display text-xl sm:text-2xl font-extrabold cs-text mt-1">
            Namaste, {user.name}
          </h2>
          <p className="text-xs cs-text-subtle">
            Showing only your personal complaints ({user.email}) & public city clusters.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setShowNotifPanel((s) => !s)}
            className="relative px-3.5 py-2.5 rounded-full text-sm font-bold cs-card cs-text-muted border cs-border hover:cs-surface-muted inline-flex items-center gap-1.5"
            aria-label="Notifications"
          >
            <Bell className="w-4 h-4 text-blue-600" />
            {unreadNotifs.length > 0 && (
              <span className="bg-red-600 text-white text-[10px] font-black px-1.5 py-0.5 rounded-full">
                {unreadNotifs.length}
              </span>
            )}
          </button>
          {(
            [
              ['home', 'Overview'],
              ['report', '+ Report Issue'],
              ['mine', `My Complaint Tracking (${complaints.length})`],
              ['map', 'Nearby Map'],
              ['profile', 'Profile'],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              onClick={() => {
                setTab(id);
                if (id !== 'mine') setTrackingComplaintId(null);
              }}
              className={`px-4 py-2.5 rounded-full text-sm font-bold transition ${
                tab === id
                  ? 'bg-[#2563EB] text-white shadow-sm'
                  : 'cs-card cs-text-muted border cs-border hover:cs-surface-muted'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {showNotifPanel && (
        <div className="cs-card border cs-border rounded-2xl p-4 space-y-3 shadow-sm">
          <div className="flex items-center justify-between">
            <p className="text-xs font-black cs-text">
              Notification History ({unreadNotifs.length} unread)
            </p>
            {unreadNotifs.length > 0 && (
              <button onClick={() => void markAllRead()} className="text-xs font-bold text-blue-600 hover:underline">
                Mark all read
              </button>
            )}
          </div>
          <div className="space-y-2 max-h-60 overflow-y-auto">
            {notifs.map((n) => (
              <div
                key={n.id}
                className={`rounded-xl p-3 border text-xs flex items-start justify-between gap-2 ${
                  n.is_read ? 'cs-surface-subtle cs-border' : 'bg-blue-50 dark:bg-blue-500/15 border-blue-200 dark:border-blue-500/30'
                }`}
              >
                <div className="space-y-0.5">
                  <p className="font-bold cs-text">{n.title}</p>
                  <p className="cs-text-muted">{n.message}</p>
                  <p className="text-[10px] cs-text-subtle">{new Date(n.created_at).toLocaleString('en-IN')}</p>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  {n.complaint_id && (
                    <button
                      onClick={() => {
                        setTrackingComplaintId(n.complaint_id || null);
                        setTab('mine');
                        setShowNotifPanel(false);
                      }}
                      className="text-[11px] font-bold text-blue-700 dark:text-blue-300 underline"
                    >
                      Track
                    </button>
                  )}
                  <button
                    onClick={() => void markNotifRead(n.id, Boolean(n.is_read))}
                    className="text-[11px] font-bold cs-text-muted hover:underline"
                  >
                    {n.is_read ? 'Mark unread' : 'Mark read'}
                  </button>
                </div>
              </div>
            ))}
            {notifs.length === 0 && <p className="text-xs cs-text-subtle">No notifications yet.</p>}
          </div>
        </div>
      )}

      {errorMsg && (
        <div className="bg-red-50 dark:bg-red-500/15 border border-red-200 dark:border-red-500/30 text-red-800 dark:text-red-200 rounded-2xl px-4 py-3 text-sm flex items-center justify-between">
          <span>{errorMsg}</span>
          <button onClick={() => setErrorMsg('')} className="font-bold text-xs underline">
            Dismiss
          </button>
        </div>
      )}

      {submitBanner && (
        <div className="bg-emerald-50 dark:bg-emerald-500/15 border border-emerald-200 dark:border-emerald-500/30 text-emerald-900 dark:text-emerald-200 rounded-2xl px-4 py-3 text-sm flex items-center justify-between">
          <span className="font-semibold">{submitBanner}</span>
          <button onClick={() => setSubmitBanner('')} className="text-xs font-bold underline">
            Close
          </button>
        </div>
      )}

      {/* Unread Notifications */}
      {unreadNotifs.length > 0 && tab === 'home' && (
        <div className="bg-blue-50 dark:bg-blue-500/15 border border-blue-200 dark:border-blue-500/30 rounded-2xl p-4 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-blue-800 dark:text-blue-200 flex items-center gap-1.5">
              <Bell className="w-4 h-4" /> {unreadNotifs.length} Unread Update(s)
            </span>
          </div>
          {unreadNotifs.slice(0, 2).map((n) => (
            <div key={n.id} className="cs-card rounded-xl p-3 border border-blue-200 dark:border-blue-500/30 dark:border-blue-500/30 flex items-start justify-between gap-3">
              <div>
                <p className="font-bold text-sm cs-text">{n.title}</p>
                <p className="text-xs cs-text-muted mt-0.5">{n.message}</p>
              </div>
              <button
                onClick={() => markNotifRead(n.id)}
                className="text-xs font-bold text-blue-600 hover:underline shrink-0"
              >
                Mark read
              </button>
            </div>
          ))}
        </div>
      )}

      {/* HOME TAB */}
      {tab === 'home' && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            {[
              { l: 'My Filed Reports', v: complaints.length, icon: Send, cls: 'text-blue-600 bg-blue-50 dark:bg-blue-500/15' },
              {
                l: 'Active / In Progress',
                v: complaints.filter((c) => !['Resolved'].includes(c.status)).length,
                icon: Clock,
                cls: 'text-amber-600 bg-amber-50 dark:bg-amber-500/15',
              },
              {
                l: 'Resolved',
                v: complaints.filter((c) => c.status === 'Resolved').length,
                icon: CheckCircle2,
                cls: 'text-emerald-600 bg-emerald-50 dark:bg-emerald-500/15',
              },
              {
                l: 'Critical Incidents Nearby',
                v: incidents.filter((i) => i.priority_level === 'Critical').length,
                icon: AlertTriangle,
                cls: 'text-red-600 bg-red-50 dark:bg-red-500/15',
              },
            ].map((stat, idx) => (
              <div key={idx} className="cs-card border cs-border rounded-2xl p-4">
                <div className={`w-9 h-9 rounded-xl flex items-center justify-center ${stat.cls}`}>
                  <stat.icon className="w-5 h-5" />
                </div>
                <p className="text-2xl font-black cs-text mt-2">{stat.v}</p>
                <p className="text-xs cs-text-subtle font-medium">{stat.l}</p>
              </div>
            ))}
          </div>

          <div className="bg-gradient-to-r from-[#2563EB] to-[#06B6D4] rounded-3xl p-5 sm:p-6 text-white flex flex-wrap items-center justify-between gap-4 shadow-md">
            <div className="max-w-xl">
              <h3 className="font-black text-xl">Report a civic problem in 3 guided steps</h3>
              <p className="text-blue-50 text-sm mt-1">
                Speak or write in English, ಕನ್ನಡ, हिन्दी, தமிழ், or తెలుగు. Attach a photo, pin location, and review AI interpretation before submitting.
              </p>
            </div>
            <button
              onClick={() => {
                setStep(1);
                setTab('report');
              }}
              className="bg-white text-slate-900 font-black px-5 py-3 rounded-full text-sm hover:bg-blue-50 transition"
            >
              Start Report →
            </button>
          </div>

          <div>
            <h3 className="font-bold cs-text mb-3">Active Civic Clusters Near You (Anonymized Public View)</h3>
            <div className="grid md:grid-cols-2 gap-3">
              {incidents.slice(0, 4).map((inc) => (
                <div key={inc.id} className="cs-card border cs-border rounded-2xl p-4">
                  <div className="flex items-center justify-between gap-2">
                    <span className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full border ${priorityBadge(inc.priority_level)}`}>
                      {inc.priority_level} • {inc.priority_score}/100
                    </span>
                    <span className="text-xs font-semibold cs-text-subtle">
                      {inc.complaint_count} citizen reports
                    </span>
                  </div>
                  <p className="font-bold cs-text mt-2">{inc.title}</p>
                  <p className="text-xs cs-text-muted mt-1 line-clamp-2">{inc.summary}</p>
                  <p className="text-[11px] cs-text-subtle mt-2 flex items-center gap-1">
                    <MapPin className="w-3.5 h-3.5 text-blue-600" />
                    {inc.ward} • Status: <b>{inc.status}</b>
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* MULTI-STEP REPORT TAB */}
      {tab === 'report' && (
        <div className="cs-card border cs-border rounded-3xl p-5 sm:p-6 space-y-5">
          {/* Stepper Header */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b cs-border pb-4">
            <h3 className="font-black text-lg cs-text flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-blue-600" /> Guided Civic Report
            </h3>
            <div className="flex items-center gap-2 text-xs font-bold">
              {[
                [1, '1. Describe Problem'],
                [2, '2. Evidence & Location'],
                [3, '3. Confirm AI Review'],
              ].map(([s, lbl]) => (
                <button
                  key={s}
                  onClick={() => {
                    if (s === 3 && !analysis) return;
                    setStep(s as 1 | 2 | 3);
                  }}
                  className={`px-3 py-1.5 rounded-full border ${
                    step === s
                      ? 'bg-blue-600 text-white border-blue-600'
                      : 'cs-surface-subtle cs-text-muted cs-border'
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>
          </div>

          {/* STEP 1: MULTIMODAL & MULTILINGUAL INPUT */}
          {step === 1 && (
            <div className="space-y-4">
              <div className="grid sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-bold cs-text-muted">ISSUE TITLE</label>
                  <input
                    value={form.title}
                    onChange={(e) => setForm({ ...form, title: e.target.value })}
                    placeholder="e.g., Deep pothole near school gate"
                    className="mt-1 w-full cs-surface-subtle border cs-border rounded-xl px-4 py-3 text-sm cs-text"
                  />
                </div>
                <div>
                  <label className="text-xs font-bold cs-text-muted">CATEGORY (OR AUTO-DETECT)</label>
                  <select
                    value={form.category}
                    onChange={(e) => setForm({ ...form, category: e.target.value })}
                    className="mt-1 w-full cs-surface-subtle border cs-border rounded-xl px-3 py-3 text-sm cs-text"
                  >
                    {CATEGORIES.map((c) => (
                      <option key={c}>{c}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
                  <label className="text-xs font-bold cs-text-muted flex items-center gap-1">
                    <Languages className="w-4 h-4 text-blue-600" />
                    DESCRIPTION (English, ಕನ್ನಡ, हिन्दी, தமிழ், తెలుగు)
                  </label>
                  <div className="flex items-center gap-2">
                    <select
                      value={form.voiceLang}
                      onChange={(e) => setForm({ ...form, voiceLang: e.target.value })}
                      className="cs-surface-subtle border cs-border rounded-lg px-2 py-1 text-xs font-semibold"
                    >
                      <option value="auto">Voice: Auto/EN</option>
                      <option value="kn">ಕನ್ನಡ (kn-IN)</option>
                      <option value="hi">हिन्दी (hi-IN)</option>
                      <option value="ta">தமிழ் (ta-IN)</option>
                      <option value="te">తెలుగు (te-IN)</option>
                    </select>
                    <button
                      type="button"
                      onClick={listening ? () => recRef.current?.stop() : startVoice}
                      className={`flex items-center gap-1 text-xs font-bold px-3 py-1.5 rounded-full ${
                        listening
                          ? 'bg-red-600 text-white'
                          : 'bg-blue-50 dark:bg-blue-500/15 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-500/30'
                      }`}
                    >
                      {listening ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
                      {listening ? 'Stop Mic' : 'Record Voice'}
                    </button>
                  </div>
                </div>
                <textarea
                  rows={4}
                  value={form.description}
                  onChange={(e) => setForm({ ...form, description: e.target.value })}
                  placeholder="Describe what happened, landmark, since when, and safety impact…"
                  className="w-full cs-surface-subtle border cs-border rounded-xl px-4 py-3 text-sm cs-text"
                />
                {transcript && (
                  <p className="text-xs text-blue-700 dark:text-blue-300 mt-1">
                    Voice transcript captured (editable in Step 3): {transcript}
                  </p>
                )}
              </div>

              <div className="flex items-center justify-between pt-2">
                <p className="text-xs cs-text-subtle">
                  Next step lets you capture photos, upload voice audio, and pin your exact location.
                </p>
                <button
                  onClick={() => setStep(2)}
                  className="bg-[#2563EB] text-white font-bold px-6 py-3 rounded-xl text-sm flex items-center gap-1.5"
                >
                  Next: Add Evidence & Location <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            </div>
          )}

          {/* STEP 2: EVIDENCE CAPTURE, GPS & MANUAL LOCATION PIN */}
          {step === 2 && (
            <div className="grid lg:grid-cols-2 gap-5">
              <div className="space-y-4">
                <div className="rounded-2xl border cs-border cs-surface-subtle p-3.5 space-y-3">
                  <p className="text-xs font-bold cs-text-muted uppercase tracking-wider">
                    Attach Photo or Voice Evidence
                  </p>
                  <div className="flex flex-wrap items-center gap-2.5">
                    <label className="flex items-center gap-2 cs-card border cs-border hover:cs-surface-muted px-3.5 py-2 rounded-xl text-xs font-semibold cursor-pointer">
                      <Upload className="w-4 h-4 text-blue-600" />
                      {uploadingMedia ? 'Uploading…' : uploadedImageName || 'Upload Photo'}
                      <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        className="hidden"
                        onChange={(e) => handlePhotoUpload(e.target.files?.[0])}
                      />
                    </label>

                    <label className="flex items-center gap-2 cs-card border cs-border hover:cs-surface-muted px-3.5 py-2 rounded-xl text-xs font-semibold cursor-pointer">
                      <Camera className="w-4 h-4 text-sky-600" />
                      Capture Camera
                      <input
                        type="file"
                        accept="image/*"
                        capture="environment"
                        className="hidden"
                        onChange={(e) => handlePhotoUpload(e.target.files?.[0])}
                      />
                    </label>

                    <label className="flex items-center gap-2 cs-card border cs-border hover:cs-surface-muted px-3.5 py-2 rounded-xl text-xs font-semibold cursor-pointer">
                      <FileAudio className="w-4 h-4 text-emerald-600" />
                      Upload Audio
                      <input
                        type="file"
                        accept="audio/*"
                        className="hidden"
                        onChange={(e) => handleAudioUpload(e.target.files?.[0])}
                      />
                    </label>
                  </div>
                  {uploadedImageUrl && (
                    <img
                      src={uploadedImageUrl}
                      alt="Uploaded evidence preview"
                      className="h-20 w-28 object-cover rounded-xl border cs-border"
                    />
                  )}
                </div>

                <div>
                  <label className="text-xs font-bold cs-text-muted">WARD / JURISDICTION</label>
                  <select
                    value={form.ward}
                    onChange={(e) => setForm({ ...form, ward: e.target.value })}
                    className="mt-1 w-full cs-surface-subtle border cs-border rounded-xl px-3 py-3 text-sm"
                  >
                    {WARDS.map((w) => (
                      <option key={w}>{w}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="text-xs font-bold cs-text-muted">EXACT LANDMARK / STREET ADDRESS</label>
                  <input
                    value={form.address}
                    onChange={(e) => setForm({ ...form, address: e.target.value })}
                    placeholder="e.g., Outside St. John's School, 17th Main"
                    className="mt-1 w-full cs-surface-subtle border cs-border rounded-xl px-4 py-3 text-sm"
                  />
                </div>
                <div>
                  <label className="text-xs font-bold cs-text-muted">CONTACT PHONE (OPTIONAL)</label>
                  <input
                    value={form.phone}
                    onChange={(e) => setForm({ ...form, phone: e.target.value })}
                    placeholder="+91-98..."
                    className="mt-1 w-full cs-surface-subtle border cs-border rounded-xl px-4 py-3 text-sm"
                  />
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  <button
                    type="button"
                    onClick={useGPS}
                    className="flex items-center gap-2 bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-500/30 px-4 py-2.5 rounded-xl text-sm font-bold"
                  >
                    <Navigation className="w-4 h-4" /> Detect My GPS
                  </button>
                  <span className="text-xs cs-text-subtle">
                    Pin: <b>{form.lat}, {form.lng}</b> (or click anywhere on map)
                  </span>
                </div>

                <div className="flex items-center justify-between pt-3">
                  <button
                    onClick={() => setStep(1)}
                    className="cs-text-muted font-bold text-sm flex items-center gap-1"
                  >
                    <ChevronLeft className="w-4 h-4" /> Back
                  </button>
                  <button
                    onClick={runAnalysis}
                    disabled={analyzing}
                    className="bg-[#2563EB] text-white font-bold px-6 py-3 rounded-xl text-sm flex items-center gap-2 disabled:opacity-50"
                  >
                    <Sparkles className="w-4 h-4" />
                    {analyzing ? 'AI Analysing…' : 'Analyse & Review →'}
                  </button>
                </div>
              </div>

              <div>
                <MapView
                  items={incidents}
                                    height="300px"
                  selectedPin={{ lat: form.lat, lng: form.lng }}
                  onPick={(lat, lng) =>
                    setForm((prev) => ({
                      ...prev,
                      lat: Number(lat.toFixed(5)),
                      lng: Number(lng.toFixed(5)),
                    }))
                  }
                />
                <p className="text-xs cs-text-subtle mt-2">
                  Click the map to place your exact incident pin. Existing public clusters are shown for reference.
                </p>
              </div>
            </div>
          )}

          {/* STEP 3: EDITABLE AI CONFIRMATION & NEARBY INCIDENT SUGGESTIONS */}
          {step === 3 && analysis && (
            <AnimatePresence>
              <motion.div
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                className="space-y-4"
              >
                <div className="bg-blue-50 dark:bg-blue-500/15 border border-blue-200 dark:border-blue-500/30 rounded-2xl p-4">
                  <h4 className="font-black text-blue-900 dark:text-blue-100 flex items-center gap-2">
                    <Sparkles className="w-4 h-4" /> AI Interpretation — Verify & Edit Before Filing
                  </h4>
                  <p className="text-xs text-blue-700 dark:text-blue-300 mt-1">{analysis.confirmationNotice}</p>

                  <div className="grid md:grid-cols-2 gap-3 mt-3 text-sm">
                    <div className="cs-card rounded-xl p-3 border border-blue-200 dark:border-blue-500/30 dark:border-blue-500/30">
                      <p className="text-[11px] font-bold cs-text-subtle">DETECTED LANGUAGE & CLASSIFICATION</p>
                      <p className="font-bold cs-text mt-1">
                        {analysis.language.name} ({Math.round(analysis.language.confidence * 100)}%) → {analysis.category} ({analysis.severity})
                      </p>
                      <p className="text-xs cs-text-muted mt-1">
                        Explainable Priority: <b>{analysis.priority.score}/100 ({analysis.priority.level})</b>
                      </p>
                      <p className="text-xs cs-text-subtle mt-1">
                        Recommended Dept: <b>{analysis.recommendedDepartment}</b>
                      </p>
                    </div>

                    <div className="cs-card rounded-xl p-3 border border-blue-200 dark:border-blue-500/30 dark:border-blue-500/30">
                      <p className="text-[11px] font-bold cs-text-subtle">MULTIMODAL INSIGHTS</p>
                      <p className="text-xs cs-text-muted mt-1">
                        {analysis.imageInsight || 'No photo attached (optional).'}
                      </p>
                      {analysis.audioInsight && (
                        <p className="text-xs text-blue-700 dark:text-blue-300 mt-1">{analysis.audioInsight}</p>
                      )}
                      {analysis.needsInfo.map((n, i) => (
                        <p key={i} className="text-xs text-amber-700 dark:text-amber-300 mt-1 flex items-center gap-1">
                          <AlertTriangle className="w-3.5 h-3.5 shrink-0" /> {n}
                        </p>
                      ))}
                    </div>
                  </div>

                  {/* Citizen-editable Transcript / Translation / Summary */}
                  <div className="grid md:grid-cols-2 gap-3 mt-3">
                    {transcript && (
                      <div>
                        <label className="text-[11px] font-bold cs-text-muted">
                          VOICE TRANSCRIPT (EDITABLE)
                        </label>
                        <textarea
                          rows={2}
                          value={transcript}
                          onChange={(e) => setTranscript(e.target.value)}
                          className="mt-1 w-full cs-card border cs-border rounded-xl p-2.5 text-xs"
                        />
                      </div>
                    )}
                    <div>
                      <label className="text-[11px] font-bold cs-text-muted">
                        ENGLISH TRANSLATION (ORIGINAL PRESERVED VERBATIM)
                      </label>
                      <textarea
                        rows={2}
                        value={editableTranslation}
                        onChange={(e) => setEditableTranslation(e.target.value)}
                        className="mt-1 w-full cs-card border cs-border rounded-xl p-2.5 text-xs"
                      />
                    </div>
                    <div className="md:col-span-2">
                      <label className="text-[11px] font-bold cs-text-muted">
                        AI SUMMARY (EDITABLE)
                      </label>
                      <textarea
                        rows={2}
                        value={editableSummary}
                        onChange={(e) => setEditableSummary(e.target.value)}
                        className="mt-1 w-full cs-card border cs-border rounded-xl p-2.5 text-xs"
                      />
                    </div>
                  </div>
                </div>

                {/* Nearby Related Incident Suggestions */}
                {analysis.nearbyIncidents.length > 0 && (
                  <div className="bg-amber-50 dark:bg-amber-500/15 border border-amber-200 dark:border-amber-500/30 rounded-2xl p-4">
                    <p className="text-xs font-black text-amber-900 dark:text-amber-200">
                      Nearby Active Incidents Within 1.5 km — Link your report or file separately
                    </p>
                    <div className="space-y-2 mt-2">
                      {analysis.nearbyIncidents.map((ni) => (
                        <label
                          key={ni.id}
                          className="flex items-center justify-between gap-3 cs-card border border-amber-200 dark:border-amber-500/30 dark:border-amber-500/30 rounded-xl p-2.5 text-xs cursor-pointer"
                        >
                          <div className="flex items-center gap-2">
                            <input
                              type="radio"
                              name="nearbyInc"
                              checked={form.linkToIncidentId === ni.id}
                              onChange={() => setForm({ ...form, linkToIncidentId: ni.id })}
                            />
                            <span>
                              <b>{ni.title}</b> ({ni.category} • {ni.distance_m}m away • {ni.complaint_count} reports)
                            </span>
                          </div>
                          <span className="font-bold text-amber-800 dark:text-amber-200">{ni.priority_level}</span>
                        </label>
                      ))}
                      {form.linkToIncidentId && (
                        <button
                          type="button"
                          onClick={() => setForm({ ...form, linkToIncidentId: null })}
                          className="text-xs font-bold cs-text-muted underline"
                        >
                          File as independent report instead
                        </button>
                      )}
                    </div>
                  </div>
                )}

                <label className="flex items-center gap-2 text-xs cs-text-muted font-medium">
                  <input
                    type="checkbox"
                    checked={userConfirmed}
                    onChange={(e) => setUserConfirmed(e.target.checked)}
                  />
                  I confirm that the text, location, and AI summary above accurately represent my report.
                </label>

                <div className="flex items-center justify-between pt-2">
                  <button
                    onClick={() => setStep(2)}
                    className="cs-text-muted font-bold text-sm flex items-center gap-1"
                  >
                    <ChevronLeft className="w-4 h-4" /> Edit Location
                  </button>
                  <button
                    onClick={submitComplaint}
                    disabled={submitting || !userConfirmed}
                    className="bg-[#10B981] text-white font-black px-6 py-3 rounded-xl text-sm disabled:opacity-50"
                  >
                    {submitting ? 'Submitting…' : 'Confirm & Submit Report ✓'}
                  </button>
                </div>
              </motion.div>
            </AnimatePresence>
          )}
        </div>
      )}

      {/* MY COMPLAINT TRACKING TAB */}
      {tab === 'mine' && (
        trackingComplaintId ? (
          <ComplaintTrackingView
            key={`${trackingComplaintId}-${trackingVersion}`}
            complaintId={trackingComplaintId}
            transportMode={transportMode}
            onBack={() => setTrackingComplaintId(null)}
            onUpdated={() => void loadData()}
          />
        ) : (
          <div className="space-y-4">
            <div className="cs-card border cs-border rounded-3xl p-4 sm:p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="font-black text-lg cs-text">My Complaint Tracking</h3>
                  <p className="text-xs cs-text-subtle">
                    Real-time status tracking for all complaints filed by {user.email}.
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 text-[11px] font-bold px-2.5 py-1 rounded-full cs-surface-muted cs-text-muted border cs-border">
                    <Wifi className={`w-3.5 h-3.5 ${transportMode === 'polling' ? 'text-amber-600' : 'text-emerald-600'}`} />
                    {transportMode === 'websocket' ? 'Live (WebSocket)' : transportMode === 'sse' ? 'Live (SSE)' : 'Fallback Polling'}
                  </span>
                  <button
                    onClick={() => void loadData()}
                    className="inline-flex items-center gap-1 text-xs font-bold px-3 py-1.5 rounded-full bg-blue-50 dark:bg-blue-500/15 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-500/30"
                  >
                    <RefreshCw className="w-3.5 h-3.5" /> Refresh
                  </button>
                </div>
              </div>

              {/* Status Pills + Search & Sort */}
              <div className="flex flex-wrap gap-1.5">
                {['All', 'Active', 'Resolved', 'Verified', 'Reopened'].map((st) => (
                  <button
                    key={st}
                    onClick={() => setTrackStatus(st)}
                    className={`px-3.5 py-1.5 rounded-full text-xs font-bold border ${
                      trackStatus === st
                        ? 'bg-[#2563EB] text-white border-[#2563EB]'
                        : 'cs-surface-subtle cs-text-muted cs-border hover:cs-surface-muted'
                    }`}
                  >
                    {st}
                  </button>
                ))}
              </div>

              <div className="grid sm:grid-cols-3 gap-2">
                <div className="flex items-center gap-2 cs-surface-subtle border cs-border rounded-xl px-3">
                  <Search className="w-4 h-4 cs-text-subtle" />
                  <input
                    value={trackQuery}
                    onChange={(e) => setTrackQuery(e.target.value)}
                    placeholder="Search tracking ID (CS-2026-...), title, ward…"
                    className="bg-transparent py-2.5 text-xs w-full"
                  />
                </div>
                <select
                  value={trackCategory}
                  onChange={(e) => setTrackCategory(e.target.value)}
                  className="cs-surface-subtle border cs-border rounded-xl px-3 py-2.5 text-xs font-semibold"
                >
                  <option value="All">All Categories</option>
                  {CATEGORIES.filter((c) => c !== 'Auto-detect').map((c) => (
                    <option key={c}>{c}</option>
                  ))}
                </select>
                <select
                  value={trackSort}
                  onChange={(e) => setTrackSort(e.target.value as typeof trackSort)}
                  className="cs-surface-subtle border cs-border rounded-xl px-3 py-2.5 text-xs font-semibold"
                >
                  <option value="newest">Sort: Newest Submitted</option>
                  <option value="updated">Sort: Last Updated</option>
                  <option value="priority">Sort: Highest Priority</option>
                  <option value="oldest">Sort: Oldest First</option>
                </select>
              </div>
            </div>

            <div className="space-y-3">
              {myTracking.map((item) => (
                <div
                  key={item.id}
                  className="cs-card border cs-border rounded-2xl p-4 sm:p-5 flex flex-col md:flex-row md:items-center justify-between gap-4 hover:border-blue-300 transition"
                >
                  <div className="space-y-1.5 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[11px] font-black bg-slate-900 text-white px-2.5 py-0.5 rounded-full">
                        {item.tracking_id}
                      </span>
                      <span className="text-xs font-bold cs-text-subtle">{item.category}</span>
                      <span className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full ${statusBadge(item.status)}`}>
                        {item.status}
                      </span>
                      <span className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full border ${priorityBadge(item.priority_level)}`}>
                        {item.priority_level} ({item.priority_score})
                      </span>
                    </div>

                    <h4 className="font-bold cs-text text-base">{item.title}</h4>

                    <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs cs-text-muted">
                      <span className="flex items-center gap-1">
                        <MapPin className="w-3.5 h-3.5 text-blue-600" />
                        {item.address ? `${item.address} (${item.ward})` : item.ward}
                      </span>
                      <span>
                        Dept: <b>{item.department_name}</b>
                      </span>
                      <span>
                        Submitted: <b>{new Date(item.created_at).toLocaleString('en-IN')}</b>
                      </span>
                      <span>
                        Updated: <b>{new Date(item.updated_at).toLocaleString('en-IN')}</b>
                      </span>
                      {item.expected_resolution_at && (
                        <span className="text-blue-700 dark:text-blue-300 flex items-center gap-1">
                          <CalendarClock className="w-3.5 h-3.5" />
                          Expected: <b>{new Date(item.expected_resolution_at).toLocaleDateString('en-IN')}</b>
                        </span>
                      )}
                    </div>

                    {item.last_public_update && (
                      <p className="text-xs cs-text-subtle line-clamp-1">
                        Latest update: {item.last_public_update}
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      onClick={() => setTrackingComplaintId(item.id)}
                      className="bg-[#2563EB] hover:bg-blue-700 text-white font-black text-xs px-5 py-3 rounded-full inline-flex items-center gap-1.5 shadow-sm"
                    >
                      Track Complaint <ChevronRight className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              ))}

              {myTracking.length === 0 && (
                <div className="cs-card border cs-border rounded-2xl p-10 text-center">
                  <p className="cs-text-subtle font-medium">No complaints match your tracking filters.</p>
                  <button
                    onClick={() => setTab('report')}
                    className="mt-3 bg-[#2563EB] text-white font-bold px-5 py-2.5 rounded-full text-sm"
                  >
                    File a New Report
                  </button>
                </div>
              )}
            </div>
          </div>
        )
      )}

      {/* NEARBY MAP TAB */}
      {tab === 'map' && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs cs-text-muted">
              Showing anonymized public incident clusters and your submitted reports.
            </p>
            <label className="flex items-center gap-2 text-xs font-bold cs-text-muted">
              <input
                type="checkbox"
                checked={mapHeatmap}
                onChange={(e) => setMapHeatmap(e.target.checked)}
              />
              Show Complaint Heatmap
            </label>
          </div>
          <MapView
            items={[...incidents.map((i) => ({ ...i, kind: 'incident' as const })), ...complaints]}
            showHeatmap={mapHeatmap}
            height="480px"
          />
        </div>
      )}

      {/* PROFILE & PREFERENCES TAB */}
      {tab === 'profile' && (
        <div className="grid md:grid-cols-2 gap-4">
          <div className="cs-card border cs-border rounded-3xl p-5 space-y-4">
            <div className="flex items-center gap-3">
              <div className="w-11 h-11 rounded-2xl bg-blue-50 dark:bg-blue-500/15 text-blue-600 flex items-center justify-center">
                <UserIcon className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-black text-base cs-text">{user.name}</h3>
                <p className="text-xs cs-text-subtle">{user.email}</p>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="cs-surface-subtle border cs-border rounded-2xl p-3">
                <p className="text-[10px] font-bold cs-text-subtle uppercase">Assigned Ward</p>
                <p className="font-bold cs-text mt-0.5">{user.ward}</p>
              </div>
              <div className="cs-surface-subtle border cs-border rounded-2xl p-3">
                <p className="text-[10px] font-bold cs-text-subtle uppercase">Submitted Reports</p>
                <p className="font-bold cs-text mt-0.5">{complaints.length}</p>
              </div>
            </div>
            <div className="cs-surface-subtle border cs-border rounded-2xl p-3 text-xs cs-text-muted">
              {transportMode === 'websocket' || transportMode === 'sse'
                ? `Real-time ${transportMode.toUpperCase()} updates active: status transitions, officer notes, and verification notices stream live.`
                : 'Automatic polling sync active: updates refresh every 20 seconds.'}
            </div>
          </div>

          <div className="cs-card border cs-border rounded-3xl p-5 space-y-4">
            <div>
              <h3 className="font-black text-base cs-text">Appearance & Accessibility</h3>
              <p className="text-xs cs-text-subtle mt-0.5">
                Switch between Light, Dark, or your operating system theme. Saved across sessions.
              </p>
            </div>
            <ThemeToggle />
            <div className="cs-surface-subtle border cs-border rounded-2xl p-3 text-xs space-y-1 cs-text-muted">
              <p className="font-bold cs-text">Notification Summary</p>
              <p>{unreadNotifs.length} unread update(s) • {notifs.length} total notifications</p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
