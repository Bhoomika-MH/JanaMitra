/**
 * Typed CivicSense AI API client with JWT auth management and structured error handling.
 */

export type UserRole = 'citizen' | 'officer' | 'supervisor' | 'admin';

export interface AuthUser {
  id: number;
  name: string;
  email: string;
  role: UserRole;
  ward: string;
  department_id?: number | null;
  phone?: string;
}

export interface PriorityFactors {
  safety: number;
  publicImpact: number;
  reports: number;
  duration: number;
  infrastructure: number;
  confidence: number;
  weights?: Record<string, number>;
}

export interface StatusHistoryItem {
  id: number;
  from_status: string;
  to_status: string;
  actor_name: string;
  actor_role: string;
  note: string;
  created_at: string;
}

export interface ResolutionEvidenceItem {
  id: number;
  complaint_id: number;
  before_url: string;
  after_url: string;
  ai_change_score: number;
  ai_visual_diff_summary: string;
  ai_status: 'likely_changed' | 'uncertain_needs_human_review' | 'insufficient_evidence';
  human_verified: number;
  verification_note: string;
  created_at: string;
  verified_at?: string | null;
}

export interface ComplaintItem {
  id: number;
  tracking_id?: string;
  title: string;
  description: string;
  original_language: string;
  language_code: string;
  translated_text: string;
  audio_transcript?: string;
  category: string;
  severity: 'Critical' | 'High' | 'Medium' | 'Low';
  status: string;
  priority_score: number;
  priority_level: 'Critical' | 'High' | 'Medium' | 'Low';
  priority_factors?: PriorityFactors;
  priority_override_reason?: string;
  lat: number;
  lng: number;
  address: string;
  ward: string;
  city: string;
  citizen_name: string;
  citizen_email: string;
  department_id?: number | null;
  department_name?: string;
  department_code?: string;
  officer_name: string;
  ai_summary: string;
  ai_confidence: number;
  image_url: string;
  image_insight?: string;
  progress_photos?: { url: string; caption: string; uploaded_at: string }[];
  incident_id?: number | null;
  match_score?: number | null;
  resolution_notes?: string;
  internal_notes?: string;
  expected_resolution_at?: string | null;
  reopen_count?: number;
  is_demo?: number;
  created_at: string;
  updated_at?: string;
  resolved_at?: string | null;
  verified_at?: string | null;
  status_history?: StatusHistoryItem[];
  resolution_evidence?: ResolutionEvidenceItem[];
}

export interface MyTrackingItem {
  id: number;
  tracking_id: string;
  title: string;
  category: string;
  created_at: string;
  updated_at: string;
  ward: string;
  address: string;
  lat: number;
  lng: number;
  status: string;
  priority_level: string;
  priority_score: number;
  department_name: string;
  expected_resolution_at?: string | null;
  incident_id?: number | null;
  reopen_count: number;
  last_public_update?: string;
  image_url?: string;
}

export interface TimelineStage {
  step: number;
  key: string;
  label: string;
  state: 'completed' | 'current' | 'pending';
  timestamp: string | null;
}

export interface ActionHistoryItem {
  id: string;
  source: 'complaint' | 'incident_cluster';
  event_type: string;
  from_status: string;
  status: string;
  remarks: string;
  responsible_actor: string;
  department: string;
  evidence_url: string;
  timestamp: string;
}

export interface TrackingDetailResponse {
  complaint: {
    id: number;
    tracking_id: string;
    title: string;
    description: string;
    original_language: string;
    translated_text: string;
    audio_transcript?: string;
    category: string;
    severity: string;
    status: string;
    priority_score: number;
    priority_level: string;
    priority_factors?: PriorityFactors;
    lat: number;
    lng: number;
    address: string;
    ward: string;
    city: string;
    department_name: string;
    assigned_handler: string;
    ai_summary: string;
    ai_confidence: number;
    image_url: string;
    progress_photos: { url: string; caption: string; uploaded_at: string }[];
    resolution_notes: string;
    expected_resolution_at?: string | null;
    reopen_count: number;
    incident_id?: number | null;
    created_at: string;
    updated_at: string;
    resolved_at?: string | null;
    verified_at?: string | null;
  };
  timeline: {
    current_status: string;
    is_exceptional: boolean;
    exceptional_status: string | null;
    stages: TimelineStage[];
  };
  public_history: ActionHistoryItem[];
  incident_summary: {
    id: number;
    title: string;
    summary: string;
    category: string;
    status: string;
    priority_level: string;
    priority_score: number;
    ward: string;
    complaint_count: number;
    department_name?: string;
    public_history: {
      id: number;
      from_status: string;
      to_status: string;
      actor_role: string;
      department_name: string;
      note: string;
      created_at: string;
    }[];
  } | null;
  resolution_evidence: ResolutionEvidenceItem[];
  feedback: {
    id: number;
    rating: number;
    comment: string;
    verified: number;
    reopen_reason: string;
    evidence_url: string;
    created_at: string;
  }[];
  notifications: NotificationItem[];
}

export interface IncidentItem {
  id: number;
  title: string;
  summary: string;
  category: string;
  status: string;
  priority_score: number;
  priority_level: 'Critical' | 'High' | 'Medium' | 'Low';
  priority_factors?: PriorityFactors;
  lat: number;
  lng: number;
  address: string;
  ward: string;
  complaint_count: number;
  affected_population: number;
  department_id?: number | null;
  department_name?: string;
  officer_name: string;
  first_report: string;
  latest_report: string;
  is_demo?: number;
  linked_complaints?: ComplaintItem[];
}

export interface MergeReviewItem {
  id: number;
  complaint_id: number;
  candidate_incident_id?: number | null;
  candidate_complaint_id?: number | null;
  match_score: number;
  semantic_score: number;
  geo_score: number;
  geo_distance_m: number;
  category_score: number;
  time_score: number;
  context_score: number;
  explanation: string;
  status: 'auto_merged' | 'pending_review' | 'approved' | 'rejected' | 'separated';
  complaint_title: string;
  complaint_description: string;
  original_language: string;
  translated_text: string;
  complaint_category: string;
  complaint_ward: string;
  complaint_image?: string;
  incident_title?: string;
  incident_ward?: string;
  incident_count?: number;
  candidate_complaint_title?: string;
  candidate_complaint_description?: string;
  created_at: string;
}

export interface DepartmentItem {
  id: number;
  name: string;
  code: string;
  jurisdiction: string;
  officer_name: string;
  officer_count: number;
  sla_hours: number;
  email: string;
}

export interface NotificationItem {
  id: number;
  title: string;
  message: string;
  type: string;
  complaint_id?: number | null;
  incident_id?: number | null;
  is_read: number;
  created_at: string;
}

const TOKEN_KEY = 'cs_token';
const USER_KEY = 'cs_user';

export const API_BASE_URL: string = (
  import.meta.env.VITE_API_BASE_URL || ''
).replace(/\/+$/, '');

export function apiUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) return path;
  const clean = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE_URL}${clean}`;
}

export function wsUrl(path: string): string {
  const clean = path.startsWith('/') ? path : `/${path}`;
  if (API_BASE_URL) {
    return `${API_BASE_URL.replace(/^http/i, 'ws')}${clean}`;
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}${clean}`;
}

export function getStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function getStoredUser(): AuthUser | null {
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? (JSON.parse(raw) as AuthUser) : null;
  } catch {
    return null;
  }
}

export function saveSession(token: string, user: AuthUser): void {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

export async function apiFetch<T = unknown>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(apiUrl(path), { ...options, headers });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const errBody = await res.json();
      msg = errBody.error || errBody.detail || msg;
    } catch {
      // keep fallback message
    }
    if (res.status === 401) {
      clearSession();
    }
    throw new Error(msg);
  }
  const ctype = res.headers.get('content-type') || '';
  if (ctype.includes('application/json')) {
    return (await res.json()) as T;
  }
  return (await res.text()) as unknown as T;
}

export const WARDS = [
  'Ward 151 — Koramangala',
  'Ward 80 — Indiranagar',
  'Ward 150 — Bellandur',
  'Ward 174 — HSR Layout',
  'Ward 84 — Whitefield',
  'Ward 21 — Hebbal',
  'Ward 65 — Malleshwaram',
  'Ward 111 — Shivajinagar',
];
