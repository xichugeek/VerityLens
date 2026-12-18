export type Mode = 'local' | 'astra' | 'gemini' | 'custom'
export type Job = {
  id: string
  name: string
  project: string
  status: 'queued' | 'running' | 'paused' | 'failed' | 'canceled' | 'completed'
  stage: string
  progress: number
  error: string | null
  created_at: string
  online: boolean
  open_verify?: boolean
  mode: Mode
  has_subtitles: boolean
  has_preview: boolean
  duration: number | null
  cloud_note?: string
  sha256?: string
  transcript_source?: string
  source_url?: string
  external_started?: boolean
  landmarks?: boolean
}
export type Config = {
  modes: { id: Mode; available: boolean; label: string; reason: string; model: string; host?: string }[]
  transcription: string
  colab_available?: boolean
  url_import_available?: boolean
}
export type Quote = { token: string; usd_max: number; model: string; host: string }
export type Cue = {
  start: number
  end: number
  text: string
  speaker?: string
  speaker_source?: string
  rate?: number
  unit?: string
}
export type Claim = Cue & {
  id: string
  kind: 'fact' | 'opinion' | 'speculation' | 'insufficient'
  is_prediction?: boolean
  is_superlative?: boolean
  metrics?: string[]
  entities?: string[]
  video_id?: string
  video_name?: string
}
export type HighlightTag = { kind: string; zh: string; en: string }
export type MultimodalHighlight = {
  claim_id: string
  start: number
  end: number
  text: string
  kind: Claim['kind']
  priority: number
  is_prediction: boolean
  is_superlative: boolean
  metrics: string[]
  entities: string[]
  check_status: Check['status'] | null
  check_reason_code: string | null
  conflict_count: number
  audio: {
    db_delta: number | null
    pitch_delta_st: number | null
    pre_pause_s: number | null
    rate_ratio: number | null
  }
  vision: {
    face_visible: boolean
    yaw_delta: number | null
    pitch_delta: number | null
    roll_delta: number | null
    event_count: number
  }
  tags: HighlightTag[]
}
export type TruthSummary = {
  headline_zh: string
  headline_en: string
  claim_breakdown: {
    total: number
    fact: number
    opinion: number
    speculation: number
    insufficient: number
    prediction: number
    superlative: number
    with_metrics: number
  }
  verification: {
    total_facts: number
    supported: number
    contradicted: number
    context_found: number
    unverified: number
    sources_used: string[]
  }
  consistency: { conflicts: number; repetitions: number }
  multimodal: {
    landmark_mode: string
    highlight_count: number
    synced_claims: number
    baseline: {
      rms_db: number | null
      pitch_hz: number | null
      speech_rate: number | null
      rate_unit: string
      pause_ratio: number
      head_yaw_deg: number | null
      head_pitch_deg: number | null
      head_roll_deg: number | null
      eye_ratio: number | null
      mouth_ratio: number | null
      landmark_mode: string
    }
  }
  top_entities: { name: string; count: number }[]
}
export type Conflict = { first: Claim; second: Claim; reason: string; reason_en?: string }
export type Check = {
  claim_id: string
  start: number
  text: string
  status: 'supported' | 'contradicted' | 'insufficient'
  sources: { url: string; title: string; excerpt?: string; retrieved_at?: string; sha256?: string }[]
  reason: string
  reason_en?: string
}
export type Face = { id: number; box: number[]; points: number[][]; roll_deg: number | null }
export type AnatomicalFace = Face & {
  yaw_deg: number | null
  pitch_deg: number | null
  eye_ratio: number | null
  mouth_ratio: number | null
}
export type LandmarkFrame = {
  time: number
  faces: AnatomicalFace[]
  poses: { points: number[][] }[]
}
export type Frame = { time: number; faces: Face[]; motion: number }
export type Observation = { time: number; end?: number; type: string; text: string; text_en?: string }
export type Quality = {
  sharpness: number
  brightness: number
  rms_db: number | null
  peak_db: number | null
  clipping_pct: number
  pitch_median_hz: number | null
  audio_sample_rate: number
  face_coverage_pct: number
  visual_fps: number
  blink_candidates: number
  blink_candidates_per_min: number | null
}
export type Report = Job & {
  media: {
    duration: number
    width: number
    height: number
    fps: number
    has_audio: boolean
    quality: Quality
    segments: { start: number; end: number; thumbnail: string }[]
    waveform: number[]
    audio: { time: number; pitch: number | null; db: number; end: number }[]
    pauses: { start: number; end: number }[]
    frames: Frame[]
    landmarks?: LandmarkFrame[]
    landmark_fps?: number
    events: Observation[]
    tracks?: { id: number; start: number; end: number; observations: number; blink_candidates: number | null }[]
  }
  language_quality?: {
    covered_seconds: number
    clipped_count: number
    discarded_count: number
    evidence_coverage: number | null
    conflict_limit_reached: boolean
    repetition_limit_reached: boolean
  }
  coverage: number
  cues: Cue[]
  claims: Claim[]
  conflicts: Conflict[]
  checks: Check[]
  repetitions?: { start: number; end: number; text: string; count: number }[]
  truth_summary?: TruthSummary
  multimodal_highlights?: MultimodalHighlight[]
  enhancement?: {
    model: string
    host: string
    usd_max: number
    observations?: { start: number; text: string; quote?: string }[]
  }
}
export const mediaFile = (id: string, file: string) =>
  '/api/jobs/' + encodeURIComponent(id) + '/files/' + encodeURIComponent(file)
export const jobUrl = (id: string, path: string) => '/api/jobs/' + encodeURIComponent(id) + '/' + path
export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch('/api' + path, { ...init, cache: 'no-store' })
  if (!res.ok) {
    const info = await res.json().catch(() => null)
    const detail = info?.detail
    throw new ApiError(
      res.status,
      typeof detail === 'string'
        ? detail
        : Array.isArray(detail)
          ? detail.map((d) => d.msg).join(', ')
          : res.status + ' ' + res.statusText,
    )
  }
  return (res.status === 204 ? undefined : await res.json()) as T
}
export const videoFormats = '.mp4,.mov,.mkv,.webm'
export const textFormats = '.srt,.vtt,.json'
export type Seek = (at: number, id?: string, align?: boolean) => void
export type Page = 'workspace' | 'report' | 'compare'
export type Action = 'pause' | 'cancel' | 'resume' | 'retry' | 'delete'

export const clamp = (n: number, l: number, h: number) => Math.max(l, Math.min(h, n))
export function timecode(seconds: number, precision = 0) {
  const n = Number.isFinite(seconds) ? Math.max(0, seconds) + 1e-9 : 0
  const pad = (value: number) => String(Math.floor(value)).padStart(2, '0')
  return (
    (n >= 3600 ? pad(n / 3600) + ':' : '') +
    pad((n / 60) % 60) +
    ':' +
    pad(n % 60) +
    (precision ? '.' + String(Math.floor((n % 1) * 10 ** precision)).padStart(precision, '0') : '')
  )
}
export function pretty(n?: number | null, unit = '', precision = 1) {
  return n == null || !Number.isFinite(n) ? '—' : String(Number(n.toFixed(precision))) + unit
}
export function indexAt<T>(arr: T[], t: number, getTime: (v: T) => number): number {
  let l = 0,
    r = arr.length
  while (l < r) {
    const m = (l + r) >>> 1
    if (getTime(arr[m]) <= t) l = m + 1
    else r = m
  }
  return l - 1
}
export const statusNames = {
  queued: ['排队中', 'Queued'],
  running: ['分析中', 'Analyzing'],
  paused: ['已暂停', 'Paused'],
  failed: ['分析失败', 'Failed'],
  canceled: ['已取消', 'Canceled'],
  completed: ['已完成', 'Complete'],
}
export const stages: Record<string, string[]> = {
  landmarks: ['云端提取关键点', 'Extracting landmarks in Colab'],
  transcribe: ['云端转写', 'Transcribing in Colab'],
  queued: ['等待分析', 'Waiting'],
  probe: ['解析视频', 'Reading metadata'],
  normalize: ['生成预览', 'Preparing preview'],
  audio: ['处理声轨', 'Processing audio'],
  vision: ['分析画面', 'Analyzing frames'],
  language: ['提取陈述', 'Extracting claims'],
  verify: ['核查来源', 'Checking sources'],
  model: ['模型分析', 'Model analysis'],
  complete: ['分析完成', 'Complete'],
}
export const claimKinds = {
  fact: ['事实陈述', 'Factual claim'],
  opinion: ['观点', 'Opinion'],
  speculation: ['推测', 'Speculation'],
  insufficient: ['证据不足', 'Insufficient evidence'],
}
export const checkStatuses = {
  supported: ['来源支持', 'Supported'],
  contradicted: ['来源不符', 'Contradicted'],
  insufficient: ['证据不足', 'Insufficient evidence'],
}
