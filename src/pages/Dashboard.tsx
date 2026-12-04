import { Link } from "react-router-dom"
import { Activity, AlertTriangle, ArrowRight, ArrowUpRight, Bell, Camera, MonitorPlay, Radio, ShieldAlert, Users } from "lucide-react"
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { PageHeading } from "@/components/PageHeading"
import { StatusBadge } from "@/components/StatusBadge"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { buttonVariants } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { useAuth } from "@/auth/AuthProvider"
import { useResource } from "@/lib/use-resource"
import { trendSeries } from "@/data/demo"
import type { DetectionEvent } from "@/types"

function startOfLocalDay() {
  const date = new Date()
  date.setHours(0, 0, 0, 0)
  return date
}

function buildDailySeries(demo: boolean, events: DetectionEvent[]) {
  return Array.from({ length: 7 }, (_, index) => {
    const date = new Date()
    date.setHours(0, 0, 0, 0)
    date.setDate(date.getDate() - (6 - index))
    const day = new Intl.DateTimeFormat("en", { weekday: "short" }).format(date)
    if (demo) return { day, primary: trendSeries[index].critical, secondary: trendSeries[index].elevated }
    const detections = events.filter((event) => new Date(event.detected_at).toDateString() === date.toDateString()).length
    return { day, primary: detections, secondary: 0 }
  })
}

const palette = ["#35d2e5", "#f4b84e", "#ff6675", "#8f83ff", "#5fca99"]
const timeAgo = (value: string) => {
  const minutes = Math.max(1, Math.floor((Date.now() - new Date(value).getTime()) / 60_000))
  return minutes < 60 ? `${minutes}m ago` : `${Math.floor(minutes / 60)}h ago`
}

function MetricCard({ label, value, helper, href, icon: Icon, tone = "cyan", trend }: { label: string; value: number; helper: string; href: string; icon: typeof Camera; tone?: string; trend?: string }) {
  return <Link to={href} className={`metric-card metric-${tone}`}><div className="metric-top"><span>{label}</span><span className="metric-icon"><Icon /></span></div><div className="metric-value">{value.toLocaleString()}</div><div className="metric-foot"><span>{helper}</span>{trend && <span className="metric-trend"><ArrowUpRight />{trend}</span>}<ArrowRight className="metric-arrow" /></div></Link>
}

export function Dashboard() {
  const { session, loading, role } = useAuth()
  const cameras = useResource("cameras")
  const alerts = useResource("alerts")
  const incidents = useResource("incidents")
  const events = useResource("detection_events")
  const demo = !session && !loading
  const online = cameras.items.filter((camera) => camera.status === "online").length
  const offline = cameras.items.filter((camera) => camera.status === "offline").length
  const todayStart = startOfLocalDay()
  const todayAlerts = alerts.items.filter((alert) => new Date(alert.detected_at).getTime() >= todayStart.getTime()).length
  const criticalOpen = alerts.items.filter((alert) => alert.severity === "critical" && alert.status !== "resolved").length
  const investigating = incidents.items.filter((incident) => incident.status === "investigating").length
  const categories = Object.entries(events.items.reduce<Record<string, number>>((result, event) => {
    result[event.category] = (result[event.category] ?? 0) + 1
    return result
  }, {})).map(([name, value]) => ({ name, value }))
  const daily = buildDailySeries(demo, events.items)
  const recent = [...events.items].sort((left, right) => right.detected_at.localeCompare(left.detected_at)).slice(0, 5)
  const hasError = cameras.error || alerts.error || incidents.error || events.error

  return <>
    <PageHeading eyebrow="SECURITY OPERATIONS · OVERVIEW" title="Good morning, team" description="A focused view of facility status, detections, and active response." action={<span className="updated-at"><span className="status-dot status-dot-cyan" /> {demo ? "Sample snapshot" : "Current database records"}</span>} />
    {demo && <div className="demo-strip"><span className="demo-strip-dot" /><div><strong>DEMO MODE</strong><span>Sample records are simulated for demonstration. No live cameras or AI detections are connected.</span></div></div>}
    {hasError && <Alert variant="destructive" className="mb-4"><AlertTriangle /><AlertTitle>Some live data could not be loaded</AlertTitle><AlertDescription>{(cameras.error ?? alerts.error ?? incidents.error ?? events.error)?.message} Sign out to use the labeled demo dataset.</AlertDescription></Alert>}
    <section className="metrics-grid" aria-label="Key security metrics">
      <MetricCard label="Total cameras" value={cameras.items.length} helper={`${online} reported online`} href="/cameras" icon={Camera} trend={demo ? "sample" : undefined} />
      <MetricCard label="Threats today" value={todayAlerts} helper="Detected events" href="/alerts?range=today" icon={ShieldAlert} tone="amber" trend={demo ? "sample" : undefined} />
      <MetricCard label="Critical alerts" value={criticalOpen} helper="Unresolved" href="/alerts?severity=critical" icon={AlertTriangle} tone="red" />
      <MetricCard label="Under investigation" value={investigating} helper="Active incidents" href="/incidents?status=investigating" icon={Activity} tone="violet" />
    </section>

    <section className="dashboard-charts" aria-label="Security activity analytics">
      <Card className="chart-card trend-card"><CardHeader className="chart-heading"><div><p className="card-overline">ACTIVITY</p><CardTitle>Detection trends</CardTitle></div><Link to="/analytics" className="subtle-link">View analytics <ArrowRight /></Link></CardHeader><CardContent className="chart-content"><div className="chart-legend"><span><i className="legend-dot legend-cyan" /> {demo ? "Critical" : "Detections"}</span>{demo && <span><i className="legend-dot legend-amber" /> Elevated</span>}</div><div className="chart-area"><ResponsiveContainer width="100%" height="100%"><BarChart data={daily} barGap={6} margin={{ top: 12, right: 10, left: -22, bottom: 0 }}><CartesianGrid stroke="#26333d" vertical={false} /><XAxis dataKey="day" tick={{ fill: "#7d8a96", fontSize: 11 }} axisLine={false} tickLine={false} /><YAxis tick={{ fill: "#7d8a96", fontSize: 11 }} axisLine={false} tickLine={false} allowDecimals={false} /><Tooltip cursor={{ fill: "rgba(53,210,229,.06)" }} contentStyle={{ background: "#121c24", border: "1px solid #293943", borderRadius: 10, color: "#eef5f8" }} /><Bar dataKey="primary" name={demo ? "Critical" : "Detections"} fill="#35d2e5" radius={[4, 4, 0, 0]} />{demo && <Bar dataKey="secondary" name="Elevated" fill="#eaa84c" radius={[4, 4, 0, 0]} />}</BarChart></ResponsiveContainer></div></CardContent></Card>
      <Card className="chart-card distribution-card"><CardHeader className="chart-heading"><div><p className="card-overline">THREAT LANDSCAPE</p><CardTitle>Category breakdown</CardTitle></div><Link to="/alerts" className="subtle-link">All alerts <ArrowRight /></Link></CardHeader><CardContent className="distribution-content"><div className="donut-wrap"><ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={categories} dataKey="value" nameKey="name" innerRadius={62} outerRadius={82} paddingAngle={3} stroke="none">{categories.map((item, index) => <Cell key={item.name} fill={palette[index % palette.length]} />)}</Pie><Tooltip contentStyle={{ background: "#121c24", border: "1px solid #293943", borderRadius: 10, color: "#eef5f8" }} /></PieChart></ResponsiveContainer><div className="donut-total"><strong>{events.items.length}</strong><span>events</span></div></div><div className="category-legend">{categories.length === 0 ? <span className="muted-copy">No detection categories recorded.</span> : categories.slice(0, 4).map((item, index) => <div key={item.name}><span><i className="legend-dot" style={{ background: palette[index % palette.length] }} />{item.name}</span><strong>{item.value}</strong></div>)}</div></CardContent></Card>
    </section>

    <section className="dashboard-lower">
      <Card className="feed-card"><CardHeader className="chart-heading"><div><p className="card-overline">RECENT ACTIVITY</p><CardTitle>Detection feed</CardTitle></div><Link to="/alerts" className="subtle-link">Open alerts <ArrowRight /></Link></CardHeader><CardContent className="feed-content">{recent.length === 0 ? <div className="empty-state compact-empty">No detection events recorded.</div> : recent.map((event) => {
        const alert = alerts.items.find((item) => item.camera_id === event.camera_id && item.category === event.category)
        const camera = cameras.items.find((item) => item.id === event.camera_id)
        return <div className="feed-row" key={event.id}><span className={`feed-icon ${alert?.severity === "critical" ? "feed-icon-red" : "feed-icon-cyan"}`}>{alert?.severity === "critical" ? <AlertTriangle /> : <Radio />}</span><div className="feed-copy"><strong>{event.category}</strong><span>{camera?.name ?? "Unknown camera"} · {camera?.location ?? "Location unavailable"}</span></div><div className="feed-meta">{alert && <StatusBadge value={alert.severity} sample={event.is_demo} />}<time>{timeAgo(event.detected_at)}</time></div></div>
      })}</CardContent></Card>
      <Card className="health-card"><CardHeader className="chart-heading"><div><p className="card-overline">DEVICE STATUS</p><CardTitle>Camera health</CardTitle></div><Link to="/cameras" className="subtle-link">Manage <ArrowRight /></Link></CardHeader><CardContent className="health-content"><div className="health-summary"><span><i className="status-dot status-dot-green" /> {online} online</span><span><i className="status-dot status-dot-red" /> {offline} offline</span></div>{cameras.items.slice(0, 4).map((camera) => <div key={camera.id} className="camera-health-row"><span className="camera-mini-icon"><Camera /></span><div className="camera-health-copy"><strong>{camera.name}</strong><span>{camera.location}</span></div><StatusBadge value={camera.status} sample={camera.is_demo} /></div>)}{cameras.items.length === 0 && <div className="empty-state compact-empty">No cameras registered.</div>}</CardContent></Card>
    </section>

    <section className="quick-actions"><div><p className="card-overline">QUICK ACTIONS</p><strong>Keep response moving</strong></div><div className="quick-action-links"><Link to="/surveillance" className={buttonVariants({ variant: "outline", size: "sm" })}><MonitorPlay data-icon="inline-start" /> Open surveillance</Link><Link to="/alerts" className={buttonVariants({ variant: "outline", size: "sm" })}><Bell data-icon="inline-start" /> Review alerts</Link>{(!session || role === "administrator" || role === "security_officer") && <Link to="/staff" className={buttonVariants({ variant: "outline", size: "sm" })}><Users data-icon="inline-start" /> Staff registry</Link>}</div></section>
  </>
}
