import type { Alert, Camera, DetectionEvent, Incident, ResourceMap, StaffMember } from "@/types"

const minutesAgo = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString()
const daysAgo = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString()

export const demoCameras: Camera[] = [
  { id: "demo-cam-01", camera_id: "CAM-001", name: "North Gate · Entry", location: "North entrance", source_type: "ip", status: "online", last_seen_at: minutesAgo(1), is_demo: true, created_at: daysAgo(32) },
  { id: "demo-cam-02", camera_id: "CAM-002", name: "Loading Bay 02", location: "Receiving dock", source_type: "rtsp", status: "online", last_seen_at: minutesAgo(2), is_demo: true, created_at: daysAgo(27) },
  { id: "demo-cam-03", camera_id: "CAM-003", name: "West Perimeter", location: "West fence line", source_type: "ip", status: "offline", last_seen_at: minutesAgo(48), is_demo: true, created_at: daysAgo(21) },
  { id: "demo-cam-04", camera_id: "CAM-004", name: "Server Room", location: "Building A · Level 1", source_type: "browser", status: "online", last_seen_at: minutesAgo(3), is_demo: true, created_at: daysAgo(18) },
  { id: "demo-cam-05", camera_id: "CAM-005", name: "Parking Structure", location: "Garage · Level B2", source_type: "upload", status: "demo", last_seen_at: minutesAgo(7), is_demo: true, created_at: daysAgo(12) },
]

export const demoStaff: StaffMember[] = [
  { id: "demo-staff-01", staff_id: "STF-2048", full_name: "Jordan Lee", department: "Security Operations", role: "Shift Supervisor", authorization_status: "authorized", is_active: true, is_demo: true, created_at: daysAgo(140) },
  { id: "demo-staff-02", staff_id: "STF-1932", full_name: "Sam Rivera", department: "Facilities", role: "Facilities Lead", authorization_status: "authorized", is_active: true, is_demo: true, created_at: daysAgo(110) },
  { id: "demo-staff-03", staff_id: "STF-2106", full_name: "Avery Chen", department: "Security Operations", role: "Security Officer", authorization_status: "pending", is_active: true, is_demo: true, created_at: daysAgo(8) },
  { id: "demo-staff-04", staff_id: "STF-1885", full_name: "Morgan Patel", department: "IT", role: "Systems Administrator", authorization_status: "revoked", is_active: false, is_demo: true, created_at: daysAgo(204) },
]

export const demoAlerts: Alert[] = [
  { id: "demo-alert-01", alert_id: "ALT-1048", title: "Perimeter crossing detected", category: "Perimeter breach", severity: "critical", status: "open", camera_id: "demo-cam-03", location: "West fence line", detected_at: minutesAgo(4), is_demo: true, created_at: minutesAgo(4) },
  { id: "demo-alert-02", alert_id: "ALT-1047", title: "Unrecognized access attempt", category: "Unauthorized access", severity: "high", status: "investigating", camera_id: "demo-cam-01", location: "North entrance", detected_at: minutesAgo(16), is_demo: true, created_at: minutesAgo(16) },
  { id: "demo-alert-03", alert_id: "ALT-1046", title: "After-hours movement", category: "After-hours activity", severity: "medium", status: "open", camera_id: "demo-cam-04", location: "Building A · Level 1", detected_at: minutesAgo(42), is_demo: true, created_at: minutesAgo(42) },
  { id: "demo-alert-04", alert_id: "ALT-1045", title: "Object left unattended", category: "Unattended object", severity: "low", status: "resolved", camera_id: "demo-cam-02", location: "Receiving dock", detected_at: minutesAgo(93), is_demo: true, created_at: minutesAgo(93) },
]

export const demoIncidents: Incident[] = [
  { id: "demo-incident-01", incident_id: "INC-0281", title: "West perimeter investigation", category: "Perimeter breach", severity: "critical", status: "investigating", assigned_to: "Jordan Lee", camera_id: "demo-cam-03", location: "West fence line", opened_at: minutesAgo(25), is_demo: true, created_at: minutesAgo(25) },
  { id: "demo-incident-02", incident_id: "INC-0280", title: "Badge access review", category: "Unauthorized access", severity: "high", status: "open", assigned_to: "Avery Chen", camera_id: "demo-cam-01", location: "North entrance", opened_at: minutesAgo(70), is_demo: true, created_at: minutesAgo(70) },
  { id: "demo-incident-03", incident_id: "INC-0279", title: "Loading bay object review", category: "Unattended object", severity: "medium", status: "contained", assigned_to: "Sam Rivera", camera_id: "demo-cam-02", location: "Receiving dock", opened_at: minutesAgo(240), is_demo: true, created_at: minutesAgo(240) },
]

export const demoEvents: DetectionEvent[] = [
  { id: "demo-event-01", camera_id: "demo-cam-03", category: "Perimeter breach", confidence: 0.96, detected_at: minutesAgo(4), is_demo: true },
  { id: "demo-event-02", camera_id: "demo-cam-01", category: "Unauthorized access", confidence: 0.89, detected_at: minutesAgo(16), is_demo: true },
  { id: "demo-event-03", camera_id: "demo-cam-04", category: "After-hours activity", confidence: 0.83, detected_at: minutesAgo(42), is_demo: true },
  { id: "demo-event-04", camera_id: "demo-cam-02", category: "Unattended object", confidence: 0.72, detected_at: minutesAgo(93), is_demo: true },
  { id: "demo-event-05", camera_id: "demo-cam-01", category: "Tailgating", confidence: 0.91, detected_at: minutesAgo(168), is_demo: true },
]

export const demoResourceMap: { [K in keyof ResourceMap]: ResourceMap[K][] } = {
  cameras: demoCameras,
  staff: demoStaff,
  alerts: demoAlerts,
  incidents: demoIncidents,
  detection_events: demoEvents,
}

export const trendSeries = Array.from({ length: 7 }, (_, index) => {
  const dayOffset = 6 - index
  return {
    day: new Intl.DateTimeFormat("en", { weekday: "short" }).format(new Date(Date.now() - dayOffset * 86_400_000)),
    critical: [2, 3, 1, 4, 2, 5, 3][index],
    elevated: [5, 3, 6, 4, 7, 4, 6][index],
  }
})
