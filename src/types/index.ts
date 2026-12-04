export type UserRole = "administrator" | "security_officer" | "viewer"
export type CameraStatus = "online" | "offline" | "demo"
export type CameraSource = "browser" | "upload" | "rtsp" | "ip"
export type Severity = "critical" | "high" | "medium" | "low"
export type AlertStatus = "open" | "investigating" | "resolved"
export type IncidentStatus = "open" | "investigating" | "contained" | "closed"

export type Profile = {
  id: string
  full_name: string | null
  department: string | null
  role: UserRole
  avatar_url: string | null
  created_at?: string
}

export type Camera = {
  id: string
  camera_id: string
  name: string
  location: string
  source_type: CameraSource
  status: CameraStatus
  last_seen_at: string | null
  is_demo?: boolean
  created_at: string
}

export type StaffMember = {
  id: string
  staff_id: string
  full_name: string
  department: string
  role: string
  authorization_status: "authorized" | "pending" | "revoked"
  is_active: boolean
  is_demo?: boolean
  created_at: string
}

export type Alert = {
  id: string
  alert_id: string
  title: string
  category: string
  severity: Severity
  status: AlertStatus
  camera_id: string | null
  location: string
  detected_at: string
  is_demo: boolean
  created_at: string
}

export type Incident = {
  id: string
  incident_id: string
  title: string
  category: string
  severity: Severity
  status: IncidentStatus
  assigned_to: string | null
  camera_id: string | null
  location: string
  opened_at: string
  is_demo: boolean
  created_at: string
}

export type DetectionEvent = {
  id: string
  camera_id: string | null
  category: string
  confidence: number | null
  detected_at: string
  is_demo: boolean
}

export type ResourceMap = {
  cameras: Camera
  staff: StaffMember
  alerts: Alert
  incidents: Incident
  detection_events: DetectionEvent
}

export type ResourceTable = keyof ResourceMap
