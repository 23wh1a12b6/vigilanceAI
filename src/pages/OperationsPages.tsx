import { Camera } from "lucide-react"
import { SurveillanceWorkspace } from "@/components/SurveillanceWorkspace"
import { ResourcePage, StatusCell } from "@/components/ResourcePage"
import { StatusBadge } from "@/components/StatusBadge"
import { useResource } from "@/lib/use-resource"

const currentTimestamp = () => new Date().toISOString()

export function CamerasPage() {
  const cameras = useResource("cameras")
  return <ResourcePage table="cameras" eyebrow="DEVICE INVENTORY" title="Camera management" description="Register cameras, review reported status, and keep locations organized." canManage fields={[
    { key: "camera_id", label: "Camera ID", placeholder: "CAM-006", required: true },
    { key: "name", label: "Camera name", placeholder: "East entrance", required: true },
    { key: "location", label: "Location", placeholder: "Building B · East entry", required: true },
    { key: "source_type", label: "Source type", options: ["browser", "upload", "rtsp", "ip"], required: true },
  ]} dataDefaults={{ status: "demo", last_seen_at: null }} columns={[
    { label: "Camera", cell: (row) => <div className="table-primary"><span className="table-icon"><Camera /></span><div><strong>{row.name}</strong><span>{row.camera_id}</span></div></div> },
    { label: "Location", cell: (row) => <span className="table-secondary">{row.location}</span> },
    { label: "Source", cell: (row) => <span className="source-label">{row.source_type.toUpperCase()}</span> },
    { label: "Status", cell: (row) => <StatusCell value={row.status} isDemo={row.is_demo || cameras.isDemo} /> },
    { label: "Last seen", cell: (row) => <span className="table-secondary">{row.last_seen_at ? new Date(row.last_seen_at).toLocaleString([], { dateStyle: "short", timeStyle: "short" }) : "Not reported"}</span> },
  ]} emptyText="No cameras registered." />
}

export function AlertsPage() {
  const alerts = useResource("alerts")
  return <ResourcePage table="alerts" eyebrow="THREAT TRIAGE" title="Alerts center" description="Review detections, triage severity, and move confirmed alerts into incident response." fields={[
    { key: "alert_id", label: "Alert ID", placeholder: "ALT-1050", required: true },
    { key: "title", label: "Alert title", placeholder: "After-hours access", required: true },
    { key: "category", label: "Category", placeholder: "Unauthorized access", required: true },
    { key: "severity", label: "Severity", options: ["critical", "high", "medium", "low"], required: true },
    { key: "status", label: "Status", options: ["open", "investigating", "resolved"], required: true },
    { key: "location", label: "Location", placeholder: "North entrance", required: true },
  ]} canManage manageRoles={["administrator", "security_officer"]} dataDefaults={{ camera_id: null, detected_at: currentTimestamp() }} rowActions={[
    { label: "Investigate", patch: () => ({ status: "investigating" }) },
    { label: "Resolve", patch: () => ({ status: "resolved" }), tone: "outline" },
  ]} columns={[
    { label: "Alert", cell: (row) => <div className="table-primary"><span className={`severity-marker severity-${row.severity}`} /><div><strong>{row.title}</strong><span>{row.alert_id} · {row.category}</span></div></div> },
    { label: "Severity", cell: (row) => <StatusBadge value={row.severity} sample={row.is_demo || alerts.isDemo} /> },
    { label: "Location", cell: (row) => <span className="table-secondary">{row.location}</span> },
    { label: "Status", cell: (row) => <StatusBadge value={row.status} /> },
    { label: "Detected", cell: (row) => <time className="table-secondary">{new Date(row.detected_at).toLocaleString([], { dateStyle: "short", timeStyle: "short" })}</time> },
  ]} emptyText="No alerts to review." />
}

export function IncidentsPage() {
  const incidents = useResource("incidents")
  return <ResourcePage table="incidents" eyebrow="RESPONSE WORKFLOW" title="Incident investigation" description="Coordinate ownership, containment, and closure for active security incidents." fields={[
    { key: "incident_id", label: "Incident ID", placeholder: "INC-0282", required: true },
    { key: "title", label: "Incident title", placeholder: "Perimeter investigation", required: true },
    { key: "category", label: "Category", placeholder: "Perimeter breach", required: true },
    { key: "severity", label: "Severity", options: ["critical", "high", "medium", "low"], required: true },
    { key: "status", label: "Status", options: ["open", "investigating", "contained", "closed"], required: true },
    { key: "location", label: "Location", placeholder: "West fence line", required: true },
    { key: "assigned_to", label: "Assigned to", placeholder: "Jordan Lee" },
  ]} canManage manageRoles={["administrator", "security_officer"]} dataDefaults={{ camera_id: null, assigned_to: null, opened_at: currentTimestamp() }} rowActions={[
    { label: "Investigate", patch: () => ({ status: "investigating" }) },
    { label: "Contain", patch: () => ({ status: "contained" }) },
  ]} columns={[
    { label: "Incident", cell: (row) => <div className="table-primary"><span className="severity-marker severity-amber" /><div><strong>{row.title}</strong><span>{row.incident_id} · {row.category}</span></div></div> },
    { label: "Severity", cell: (row) => <StatusBadge value={row.severity} sample={row.is_demo || incidents.isDemo} /> },
    { label: "Assignee", cell: (row) => <span className="table-secondary">{row.assigned_to ?? "Unassigned"}</span> },
    { label: "Status", cell: (row) => <StatusBadge value={row.status} /> },
    { label: "Opened", cell: (row) => <time className="table-secondary">{new Date(row.opened_at).toLocaleString([], { dateStyle: "short", timeStyle: "short" })}</time> },
  ]} emptyText="No incidents in the queue." />
}

export function StaffPage() {
  const staff = useResource("staff")
  return <ResourcePage table="staff" eyebrow="AUTHORIZED PERSONNEL" title="Staff registry" description="Maintain badge-based authorization records for people assigned to your facilities." canManage fields={[
    { key: "staff_id", label: "Staff ID", placeholder: "STF-2112", required: true },
    { key: "full_name", label: "Full name", placeholder: "Taylor Nguyen", required: true },
    { key: "department", label: "Department", placeholder: "Security Operations", required: true },
    { key: "role", label: "Role", placeholder: "Security Officer", required: true },
    { key: "authorization_status", label: "Badge authorization", options: ["authorized", "pending", "revoked"], required: true },
    { key: "is_active", label: "Active status", options: ["true", "false"], required: true },
  ]} columns={[
    { label: "Staff member", cell: (row) => <div className="table-primary"><span className="staff-initial">{row.full_name.slice(0, 1)}</span><div><strong>{row.full_name}</strong><span>{row.staff_id}</span></div></div> },
    { label: "Department", cell: (row) => <span className="table-secondary">{row.department}</span> },
    { label: "Role", cell: (row) => <span className="table-secondary">{row.role}</span> },
    { label: "Badge status", cell: (row) => <StatusBadge value={row.authorization_status} sample={row.is_demo || staff.isDemo} /> },
    { label: "Employment", cell: (row) => <StatusBadge value={row.is_active ? "active" : "inactive"} /> },
  ]} emptyText="No staff records registered." />
}

export function SurveillancePage() {
  return <SurveillanceWorkspace />
}
