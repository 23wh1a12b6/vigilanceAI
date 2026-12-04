import { useState } from "react"
import { Link } from "react-router-dom"
import { Activity, ArrowDownToLine, CircleAlert, CircleCheck, Clock3, Cpu, Database, FileText, KeyRound, RefreshCw, ShieldCheck, UserRound, WifiOff } from "lucide-react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import useSWR from "swr"
import { PageHeading } from "@/components/PageHeading"
import { StatusBadge } from "@/components/StatusBadge"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button, buttonVariants } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { useAuth } from "@/auth/AuthProvider"
import { useResource } from "@/lib/use-resource"
import { checkAiBackend, getAiBackendUrl } from "@/lib/ai-client"
import { hasSupabaseConfig } from "@/lib/supabase/client"
import type { Alert as AlertRecord, DetectionEvent } from "@/types"

function buildAnalyticsSeries(events: DetectionEvent[], alerts: AlertRecord[]) {
  const days = Array.from({ length: 7 }, (_, index) => {
    const date = new Date()
    date.setHours(0, 0, 0, 0)
    date.setDate(date.getDate() - (6 - index))
    return { date, label: new Intl.DateTimeFormat("en", { weekday: "short" }).format(date), detections: 0, critical: 0 }
  })
  for (const event of events) {
    const day = days.find((item) => item.date.toDateString() === new Date(event.detected_at).toDateString())
    if (day) day.detections += 1
  }
  for (const alert of alerts) {
    const day = days.find((item) => item.date.toDateString() === new Date(alert.detected_at).toDateString())
    if (day && alert.severity === "critical") day.critical += 1
  }
  return days
}

function downloadCsv(filename: string, rows: Record<string, string | number>[]) {
  if (rows.length === 0) return
  const keys = Object.keys(rows[0])
  const escape = (value: string | number) => `"${String(value).replaceAll('"', '""')}"`
  const content = [keys.map(escape).join(","), ...rows.map((row) => keys.map((key) => escape(row[key] ?? "")).join(","))].join("\n")
  const url = URL.createObjectURL(new Blob([content], { type: "text/csv;charset=utf-8" }))
  const anchor = document.createElement("a")
  anchor.href = url
  anchor.download = filename
  anchor.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function AnalyticsPage() {
  const events = useResource("detection_events")
  const alerts = useResource("alerts")
  const grouped = buildAnalyticsSeries(events.items, alerts.items)
  const exportRows = alerts.items.map((alert) => ({ id: alert.alert_id, title: alert.title, category: alert.category, severity: alert.severity, status: alert.status, location: alert.location, detected_at: alert.detected_at }))
  return <>
    <PageHeading eyebrow="OPERATIONAL INTELLIGENCE" title="Analytics & reports" description="Review detection volume and export the records currently available to your role." action={<Button variant="outline" onClick={() => downloadCsv("vigilanceai-alerts.csv", exportRows)} disabled={exportRows.length === 0}><ArrowDownToLine data-icon="inline-start" /> Export alerts CSV</Button>} />
    {events.isDemo && <div className="demo-strip"><span className="demo-strip-dot" /><div><strong>DEMO MODE</strong><span>Charts are derived from the labeled sample dataset, not production activity.</span></div></div>}
    {(events.error || alerts.error) && <Alert variant="destructive" className="mb-4"><CircleAlert /><AlertTitle>Analytics data unavailable</AlertTitle><AlertDescription>{(events.error ?? alerts.error)?.message}</AlertDescription></Alert>}
    <div className="analytics-summary"><Card><CardContent className="summary-tile"><span className="summary-icon cyan-icon"><Activity /></span><span><small>Detection events</small><strong>{events.items.length}</strong></span></CardContent></Card><Card><CardContent className="summary-tile"><span className="summary-icon amber-icon"><CircleAlert /></span><span><small>Open alerts</small><strong>{alerts.items.filter((alert) => alert.status !== "resolved").length}</strong></span></CardContent></Card><Card><CardContent className="summary-tile"><span className="summary-icon green-icon"><CircleCheck /></span><span><small>Resolved alerts</small><strong>{alerts.items.filter((alert) => alert.status === "resolved").length}</strong></span></CardContent></Card></div>
    <Card className="chart-card analytics-chart"><CardHeader className="chart-heading"><div><p className="card-overline">LAST 7 DAYS</p><CardTitle>Detection activity</CardTitle></div><StatusBadge value={events.isDemo ? "sample data" : "database records"} /></CardHeader><CardContent className="chart-content"><div className="chart-legend"><span><i className="legend-dot legend-cyan" /> Detections</span><span><i className="legend-dot legend-red" /> Critical alerts</span></div><div className="chart-area chart-area-large"><ResponsiveContainer width="100%" height="100%"><BarChart data={grouped} barGap={6} margin={{ top: 12, right: 10, left: -22, bottom: 0 }}><CartesianGrid stroke="#26333d" vertical={false} /><XAxis dataKey="label" tick={{ fill: "#7d8a96", fontSize: 11 }} axisLine={false} tickLine={false} /><YAxis tick={{ fill: "#7d8a96", fontSize: 11 }} axisLine={false} tickLine={false} allowDecimals={false} /><Tooltip contentStyle={{ background: "#121c24", border: "1px solid #293943", borderRadius: 10, color: "#eef5f8" }} /><Bar dataKey="detections" fill="#35d2e5" radius={[4, 4, 0, 0]} /><Bar dataKey="critical" fill="#ff6675" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div></CardContent></Card>
    <div className="report-note"><FileText /><span>CSV exports include only records visible to your current account and database policies.</span></div>
  </>
}

export function ModelStatusPage() {
  const { data, error, isLoading, mutate } = useSWR("ai-backend-health", checkAiBackend, { refreshInterval: 30_000, revalidateOnFocus: false })
  const backendUrl = getAiBackendUrl()
  const modules = [
    ["weapon_detection", "Weapon detection"],
    ["person_detection", "Person / zone analysis"],
    ["facial_expression", "Facial-expression estimates"],
    ["staff_verification", "Staff verification"],
  ] as const
  const lastSuccessfulInference = Object.values(data?.models ?? {})
    .map((module) => module.last_successful_inference)
    .filter((value): value is string => Boolean(value))
    .sort((left, right) => right.localeCompare(left))[0]
  const backendOnline = data?.status === "online"

  return <>
    <PageHeading eyebrow="INFERENCE SERVICES" title="AI model status" description="Review actual backend connectivity, loaded weights, supported classes, and inference history." action={<Button variant="outline" onClick={() => void mutate()} disabled={isLoading}><RefreshCw data-icon="inline-start" /> Check health</Button>} />
    <div className="model-status-grid">
      <Card className="model-main-card">
        <CardHeader className="chart-heading"><div><p className="card-overline">BACKEND CONNECTIVITY</p><CardTitle>FastAPI inference service</CardTitle></div><StatusBadge value={backendOnline ? "online" : "offline"} /></CardHeader>
        <CardContent>
          <div className="model-state"><span className={`model-state-icon ${backendOnline ? "green-icon" : "muted-icon"}`}>{backendOnline ? <CircleCheck /> : <WifiOff />}</span><div><strong>{isLoading ? "Checking service…" : backendOnline ? "Service reachable" : "Inference service unavailable"}</strong><p>{backendOnline ? "The API is reachable. Each model below reports its actual load state; a reachable backend does not imply that inference weights are available." : data?.error ?? error?.message ?? "Configure the FastAPI health endpoint before expecting model results."}</p></div></div>
          <div className="model-details"><div><span>Health endpoint</span><strong>{backendUrl ? `${backendUrl}/health` : "Not configured"}</strong></div><div><span>Backend version</span><strong>{data?.version ?? "Not reported"}</strong></div><div><span>Last health check</span><strong>{data?.checkedAt ? new Date(data.checkedAt).toLocaleString() : "Not yet checked"}</strong></div><div><span>Last successful inference</span><strong>{lastSuccessfulInference ? new Date(lastSuccessfulInference).toLocaleString() : "Not reported"}</strong></div><div><span>Supabase backend configuration</span><strong>{data?.supabaseConfigured ? "Environment configured" : "Not configured"}</strong></div><div><span>Private evidence storage</span><strong>{data?.evidenceStorageConfigured ? "Environment configured" : "Not configured"}</strong></div></div>
          <div className="model-module-list">
            {modules.map(([key, label]) => {
              const module = data?.models[key]
              return <div className="model-module-row" key={key}>
                <div className="model-module-heading"><div><strong>{label}</strong><span>{module?.purpose ?? "No backend status reported"}</span></div><StatusBadge value={module?.status ?? "unavailable"} /></div>
                <div className="model-module-details">
                  <span>Model: <strong>{module?.model_name ?? "Not loaded"}</strong></span>
                  <span>Version: <strong>{module?.model_version ?? "Not reported"}</strong></span>
                  <span>Classes: <strong>{module?.supported_classes.join(", ") || "Not reported"}</strong></span>
                  <span>Threshold: <strong>{module?.confidence_threshold == null ? "Not configured" : `${(module.confidence_threshold * 100).toFixed(0)}%`}</strong></span>
                  <span>Model ID: <strong>{module?.model_path ?? "Not reported"}</strong></span>
                  <span>License: <strong>{module?.model_license ?? module?.model_artifact_license ?? "Not reported"}</strong></span>
                  <span>Source: <strong>{module?.model_source ?? "Not reported"}</strong></span>
                  <span>Architecture: <strong>{module?.model_architecture ?? "Not reported"}</strong></span>
                  <span>Input: <strong>{module?.input_size ? `${module.input_size.join(" × ")} pixels` : "Not reported"}</strong></span>
                  <span>Output format: <strong>{module?.output_format ?? (module?.output_shape ? module.output_shape.join(" × ") : "Not reported")}</strong></span>
                  <span>Last inference: <strong>{module?.last_successful_inference ? new Date(module.last_successful_inference).toLocaleString() : "Not reported"}</strong></span>
                  <span>Startup inference test: <strong>{module?.last_successful_inference_test ? new Date(module.last_successful_inference_test).toLocaleString() : "Not passed"}</strong></span>
                </div>
                {module?.error && <p className="model-module-error"><CircleAlert />{module.error}</p>}
                {module?.validation_results?.length ? <ul className="model-validation-results">{module.validation_results.map((result) => <li key={result}>{result}</li>)}</ul> : null}
              </div>
            })}
          </div>
          {!backendOnline && data?.error && <Alert variant="destructive"><CircleAlert /><AlertTitle>Health check unavailable</AlertTitle><AlertDescription>{data.error}</AlertDescription></Alert>}
        </CardContent>
      </Card>
      <Card className="model-side-card"><CardHeader><p className="card-overline">INTEGRATION NOTES</p><CardTitle>Backend setup</CardTitle></CardHeader><CardContent className="integration-list"><div><span className="integration-icon"><Cpu /></span><span><strong>Separate Python service</strong><small>Set VITE_AI_BACKEND_URL to the deployed FastAPI origin.</small></span></div><div><span className="integration-icon"><Activity /></span><span><strong>Verified model weights</strong><small>Models are ready only when real weights load and expose supported class labels.</small></span></div><div><span className="integration-icon"><Clock3 /></span><span><strong>Polling interval</strong><small>Health status refreshes every 30 seconds. No accuracy values or sample predictions are shown.</small></span></div><div><span className="integration-icon"><ShieldCheck /></span><span><strong>Human review</strong><small>Every detection is a potential threat, never an automated finding of identity or intent.</small></span></div><Link className={buttonVariants({ variant: "outline" })} to="/surveillance">Open surveillance</Link></CardContent></Card>
    </div>
  </>
}

export function ProfilePage() {
  const { session, profile, role, signOut, profileError, loading } = useAuth()
  const [signOutError, setSignOutError] = useState("")
  const user = session?.user
  const handleSignOut = async () => {
    setSignOutError("")
    try {
      await signOut()
    } catch {
      setSignOutError("Could not sign out. Check your connection and try again.")
    }
  }
  return <>
    <PageHeading eyebrow="ACCOUNT" title="My profile" description="Review your account identity and assigned workspace permissions." />
    {!session && !loading && <div className="demo-strip"><span className="demo-strip-dot" /><div><strong>DEMO MODE</strong><span>Sign in to view your authenticated profile.</span></div></div>}
    {profileError && <Alert variant="destructive"><CircleAlert /><AlertTitle>Profile not available</AlertTitle><AlertDescription>{profileError.message}</AlertDescription></Alert>}
    {signOutError && <Alert variant="destructive"><CircleAlert /><AlertTitle>Sign-out failed</AlertTitle><AlertDescription>{signOutError}</AlertDescription></Alert>}
    <Card className="profile-card"><CardContent><div className="profile-avatar"><UserRound /></div><div className="profile-main"><p className="card-overline">ACCOUNT IDENTITY</p><h2>{profile?.full_name ?? user?.email ?? "Demo workspace operator"}</h2><p>{user?.email ?? "No authenticated account"}</p></div><StatusBadge value={role?.replaceAll("_", " ") ?? (session ? "role pending" : "demo administrator")} /></CardContent></Card>
    <div className="profile-details"><Card><CardHeader><CardTitle>Workspace access</CardTitle></CardHeader><CardContent className="detail-list"><div><ShieldCheck /><span><small>Assigned role</small><strong>{role?.replaceAll("_", " ") ?? (session ? "Not assigned" : "Administrator (simulation only)")}</strong></span></div><div><KeyRound /><span><small>Authentication</small><strong>{session ? "Supabase Auth session" : "Demo session"}</strong></span></div><div><Database /><span><small>Data scope</small><strong>{session ? "Enforced by database policies" : "Temporary sample records"}</strong></span></div></CardContent></Card><Card><CardHeader><CardTitle>Session</CardTitle></CardHeader><CardContent className="detail-list"><div><Clock3 /><span><small>Account created</small><strong>{user?.created_at ? new Date(user.created_at).toLocaleDateString() : "Not applicable"}</strong></span></div>{session ? <Button variant="outline" onClick={() => void handleSignOut()}>Sign out of this device</Button> : <Link className={buttonVariants()} to="/login">Sign in</Link>}</CardContent></Card></div>
  </>
}

export function SettingsPage() {
  const { session, role, profileError } = useAuth()
  return <>
    <PageHeading eyebrow="WORKSPACE ADMINISTRATION" title="Settings" description="Review service connectivity and the security boundaries applied to this workspace." />
    {profileError && <Alert variant="destructive"><CircleAlert /><AlertTitle>Account profile could not be verified</AlertTitle><AlertDescription>{profileError.message}</AlertDescription></Alert>}
    <div className="settings-grid"><Card><CardHeader><div className="setting-title-icon"><Database /></div><CardTitle>Supabase data layer</CardTitle></CardHeader><CardContent className="setting-content"><p>App database access uses the public client key and row-level security. A signed-in session is not a substitute for the database role policies.</p><div className="setting-status-line"><span>Public connection</span><StatusBadge value={hasSupabaseConfig ? "configured" : "missing"} /></div><div className="setting-status-line"><span>Current session</span><StatusBadge value={session ? "authenticated" : "demo mode"} /></div></CardContent></Card>
      <Card><CardHeader><div className="setting-title-icon"><ShieldCheck /></div><CardTitle>Role enforcement</CardTitle></CardHeader><CardContent className="setting-content"><p>Administrator and security-officer access is read from the protected profiles table. User-editable metadata is never used for authorization.</p><div className="setting-status-line"><span>Your assigned role</span><StatusBadge value={role?.replaceAll("_", " ") ?? (session ? "not assigned" : "administrator · demo")} /></div><div className="setting-status-line"><span>Policy source</span><strong>Postgres RLS</strong></div></CardContent></Card>
      <Card><CardHeader><div className="setting-title-icon"><Activity /></div><CardTitle>AI integration</CardTitle></CardHeader><CardContent className="setting-content"><p>Camera ingestion and inference are separate from this web application. Configure the FastAPI health endpoint to check availability.</p><div className="setting-status-line"><span>Backend URL</span><strong>{import.meta.env.VITE_AI_BACKEND_URL ? "Configured" : "Not configured"}</strong></div><Link className={buttonVariants({ variant: "outline" })} to="/model-status">View model status</Link></CardContent></Card>
      <Card><CardHeader><div className="setting-title-icon"><FileText /></div><CardTitle>Evidence & audit</CardTitle></CardHeader><CardContent className="setting-content"><p>Evidence files use a private storage bucket. Audit records are visible only to administrators and are written by database triggers.</p><div className="setting-status-line"><span>Evidence bucket</span><StatusBadge value="private" /></div><div className="setting-status-line"><span>Audit access</span><strong>Administrator only</strong></div></CardContent></Card></div>
  </>
}
