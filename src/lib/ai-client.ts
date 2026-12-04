import type { Alert, Camera } from "@/types"

const backendUrl = (
  import.meta.env.VITE_AI_BACKEND_URL?.trim()
  || (import.meta.env.DEV ? "http://localhost:8000" : "")
).replace(/\/$/, "")

export type ModelModuleStatus = {
  purpose: string
  status: "loading" | "ready" | "unavailable" | "disabled" | "error"
  model_name: string | null
  model_loaded: boolean
  supported_classes: string[]
  confidence_threshold: number | null
  last_successful_inference: string | null
  last_successful_inference_test: string | null
  model_source: string | null
  model_version: string | null
  model_license: string | null
  model_artifact_license: string | null
  model_path: string | null
  model_architecture: string | null
  input_size: number[] | null
  output_shape: number[] | null
  output_format: string | null
  validation_results: string[]
  error: string | null
}

export type BackendHealth = {
  status: "online" | "offline"
  version: string | null
  models: Record<string, ModelModuleStatus>
  supabaseConfigured: boolean
  evidenceStorageConfigured: boolean
  checkedAt: string
  error: string | null
}

export type AiDetection = {
  category: string
  detection_type: string
  confidence: number
  bbox: { x1: number; y1: number; x2: number; y2: number }
  timestamp: string
  camera_id: string | null
  model_name: string
  zone_name: string | null
  tracking_id: string | null
  time_seconds: number | null
  alert_id: string | null
  evidence_reference: { bucket: string; path: string } | null
  processing_status: string | null
}

export type DetectionFrame = {
  time_seconds: number
  width: number
  height: number
  detections: AiDetection[]
}

export type DetectionResponse = {
  status: "processed"
  source: "image" | "video"
  camera_id: string | null
  width: number
  height: number
  frames_processed: number
  events: AiDetection[]
  frames: DetectionFrame[]
  alerts_created: number
  warnings: string[]
}

export type RestrictedZone = {
  id: string
  camera_id: string
  name: string
  description: string | null
  configuration: { polygon?: Array<{ x: number; y: number }> }
  is_active: boolean
  created_at: string
}

export type ZonePayload = {
  camera_id: string
  name: string
  description: string | null
  polygon: Array<{ x: number; y: number }>
}

export class AiApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = "AiApiError"
    this.status = status
  }
}

export function getAiBackendUrl() {
  return backendUrl || null
}

function getBackendUrl() {
  const url = getAiBackendUrl()
  if (!url) throw new AiApiError("The FastAPI backend URL is not configured.", 503)
  return url
}

async function requestJson<T>(path: string, token: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${getBackendUrl()}${path}`, {
    ...init,
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      ...init.headers,
    },
  })
  const payload = await response.json().catch(() => null) as { detail?: unknown } | null
  if (!response.ok) {
    const detail = payload?.detail
    const message = typeof detail === "string" ? detail : `Backend request failed (${response.status}).`
    throw new AiApiError(message, response.status)
  }
  return payload as T
}

export async function checkAiBackend(): Promise<BackendHealth> {
  const checkedAt = new Date().toISOString()
  if (!backendUrl) {
    return { status: "offline", version: null, models: {}, supabaseConfigured: false, evidenceStorageConfigured: false, checkedAt, error: "No FastAPI backend URL is configured." }
  }
  try {
    const response = await fetch(`${backendUrl}/health`, { method: "GET", headers: { Accept: "application/json" } })
    if (!response.ok) throw new Error(`Health endpoint responded with ${response.status}.`)
    const payload = await response.json() as {
      version?: string
      models?: Record<string, ModelModuleStatus>
      supabase_configured?: boolean
      evidence_storage_configured?: boolean
      checked_at?: string
    }
    return {
      status: "online",
      version: payload.version ?? null,
      models: payload.models ?? {},
      supabaseConfigured: payload.supabase_configured === true,
      evidenceStorageConfigured: payload.evidence_storage_configured === true,
      checkedAt: payload.checked_at ?? checkedAt,
      error: null,
    }
  } catch (error) {
    return {
      status: "offline",
      version: null,
      models: {},
      supabaseConfigured: false,
      evidenceStorageConfigured: false,
      checkedAt,
      error: error instanceof Error ? error.message : "The FastAPI service could not be reached.",
    }
  }
}

export function getBackendCameras(token: string) {
  return requestJson<Camera[]>("/cameras", token)
}

export function getBackendAlerts(token: string, limit = 8) {
  return requestJson<Alert[]>(`/alerts?limit=${limit}`, token)
}

export function getRestrictedZones(token: string, cameraId: string) {
  return requestJson<RestrictedZone[]>(`/zones?camera_id=${encodeURIComponent(cameraId)}`, token)
}

export function createRestrictedZone(token: string, payload: ZonePayload) {
  return requestJson<RestrictedZone>("/zones", token, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  })
}

export function deleteRestrictedZone(token: string, zoneId: string) {
  return requestJson<void>(`/zones/${encodeURIComponent(zoneId)}`, token, { method: "DELETE" })
}

async function submitDetection(
  endpoint: "image" | "video",
  file: File | Blob,
  cameraId: string | null,
  modules: string[],
  thresholds: { weapon: number; person: number; loiter_seconds: number },
  token: string,
  signal?: AbortSignal,
) {
  const form = new FormData()
  form.append("file", file, file instanceof File ? file.name : "webcam-frame.jpg")
  if (cameraId) form.append("camera_id", cameraId)
  form.append("modules", JSON.stringify(modules))
  form.append("thresholds", JSON.stringify(thresholds))
  return requestJson<DetectionResponse>(`/detect/${endpoint}`, token, { method: "POST", body: form, signal })
}

export function detectImage(
  file: File | Blob,
  cameraId: string | null,
  modules: string[],
  thresholds: { weapon: number; person: number; loiter_seconds: number },
  token: string,
  signal?: AbortSignal,
) {
  return submitDetection("image", file, cameraId, modules, thresholds, token, signal)
}

export function detectVideo(
  file: File,
  cameraId: string | null,
  modules: string[],
  thresholds: { weapon: number; person: number; loiter_seconds: number },
  token: string,
) {
  return submitDetection("video", file, cameraId, modules, thresholds, token)
}
