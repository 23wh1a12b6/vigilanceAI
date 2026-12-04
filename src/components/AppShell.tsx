import { useEffect, useRef, useState } from "react"
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom"
import { Activity, BarChart3, Bell, Camera, ChevronLeft, ChevronRight, CircleUserRound, Command, FileText, LayoutDashboard, Menu, MonitorPlay, Radio, Search, Settings, Shield, Users, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useAuth } from "@/auth/AuthProvider"
import type { UserRole } from "@/types"
import { cn } from "@/lib/utils"

type NavigationItem = { label: string; path: string; icon: typeof LayoutDashboard; roles?: UserRole[]; authRequired?: boolean }

const navigation: NavigationItem[] = [
  { label: "Overview", path: "/", icon: LayoutDashboard },
  { label: "Live surveillance", path: "/surveillance", icon: MonitorPlay },
  { label: "Cameras", path: "/cameras", icon: Camera },
  { label: "Alerts center", path: "/alerts", icon: Bell },
  { label: "Incidents", path: "/incidents", icon: FileText },
  { label: "Staff registry", path: "/staff", icon: Users, roles: ["administrator", "security_officer"] },
  { label: "Analytics", path: "/analytics", icon: BarChart3 },
  { label: "AI model status", path: "/model-status", icon: Activity },
]

const utilityNavigation: NavigationItem[] = [
  { label: "Administrator dashboard", path: "/admin", icon: Shield, roles: ["administrator"], authRequired: true },
  { label: "Settings", path: "/settings", icon: Settings, roles: ["administrator"] },
  { label: "My profile", path: "/profile", icon: CircleUserRound },
]

function NavItems({ collapsed, onNavigate, role, authenticated }: { collapsed: boolean; onNavigate?: () => void; role: UserRole | null; authenticated: boolean }) {
  const items = [...navigation, ...utilityNavigation].filter((item) =>
    (!item.roles || (role !== null && item.roles.includes(role)))
    && (!item.authRequired || authenticated))
  return (
    <nav aria-label="Primary navigation" className="nav-list">
      {items.map(({ label, path, icon: Icon }) => (
        <NavLink
          key={path}
          to={path}
          end={path === "/"}
          title={collapsed ? label : undefined}
          onClick={onNavigate}
          className={({ isActive }) => cn("nav-link", isActive && "nav-link-active", collapsed && "nav-link-collapsed")}
        >
          <Icon aria-hidden="true" />
          {!collapsed && <span>{label}</span>}

        </NavLink>
      ))}
    </nav>
  )
}

export function AppShell() {
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [search, setSearch] = useState("")
  const [signOutError, setSignOutError] = useState("")
  const searchInputRef = useRef<HTMLInputElement>(null)
  const { session, role, profile, signOut, loading } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const title = [...navigation, ...utilityNavigation].find((item) => item.path === location.pathname)?.label ?? "Command center"
  const mode = loading ? "VERIFYING SESSION" : session ? "LIVE DATA" : "DEMO MODE"

  useEffect(() => {
    const focusSearch = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault()
        searchInputRef.current?.focus()
      }
    }
    window.addEventListener("keydown", focusSearch)
    return () => window.removeEventListener("keydown", focusSearch)
  }, [])

  const submitSearch = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const value = search.trim()
    if (value) navigate(`/alerts?search=${encodeURIComponent(value)}`)
  }

  const handleSignOut = async () => {
    setSignOutError("")
    try {
      await signOut()
      navigate("/login")
    } catch {
      setSignOutError("Could not sign out. Check your connection and try again.")
    }
  }

  return (
    <div className="app-shell">
      <aside className={cn("sidebar", collapsed && "sidebar-collapsed", mobileOpen && "sidebar-mobile-open")}>
        <div className="brand-row">
          <Link to="/" className="brand-mark" aria-label="VigilanceAI overview"><Shield aria-hidden="true" /><span className="brand-scan" /></Link>
          {!collapsed && <Link to="/" className="brand-copy"><strong>Vigilance<span>AI</span></strong><small>THREATGUARD AI</small></Link>}
          <Button variant="ghost" size="icon-sm" className="sidebar-collapse" aria-label={collapsed ? "Expand navigation" : "Collapse navigation"} onClick={() => setCollapsed((value) => !value)}>
            {collapsed ? <ChevronRight /> : <ChevronLeft />}
          </Button>
          <Button variant="ghost" size="icon-sm" className="mobile-sidebar-close" aria-label="Close navigation" onClick={() => setMobileOpen(false)}><X /></Button>
        </div>
        {!collapsed && <div className="workspace-label"><span className="status-dot status-dot-cyan" /> Security Operations</div>}
        <NavItems collapsed={collapsed} onNavigate={() => setMobileOpen(false)} role={role ?? (session ? null : "administrator")} authenticated={Boolean(session)} />
        <div className="sidebar-bottom">
          {!collapsed && <div className="sidebar-health"><div className="health-icon"><Radio /></div><div><strong>System health</strong><span>Health checks on AI status page</span></div></div>}
          <div className="sidebar-user">
            <div className="user-avatar">{(profile?.full_name ?? session?.user.email ?? "D").slice(0, 1).toUpperCase()}</div>
            {!collapsed && <div className="user-copy"><strong>{session ? profile?.full_name ?? session.user.email : "Demo workspace"}</strong><span>{session ? role?.replaceAll("_", " ") ?? "Role pending" : "Administrator · sample"}</span></div>}
          </div>
        </div>
      </aside>
      {mobileOpen && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileOpen(false)} />}
      <main className="main-panel">
        <header className="topbar">
          <div className="topbar-left">
            <Button variant="ghost" size="icon" className="mobile-menu-button" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><Menu /></Button>
            <div className="breadcrumbs"><span>VigilanceAI</span><span className="breadcrumb-slash">/</span><strong>{title}</strong></div>
          </div>
          <div className="topbar-actions">
            <form className="global-search" role="search" onSubmit={submitSearch}>
              <Search aria-hidden="true" />
              <Input ref={searchInputRef} aria-label="Search alerts" value={search} onChange={(event) => setSearch(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && (event.nativeEvent.isComposing || event.keyCode === 229)) event.preventDefault() }} placeholder="Search alerts..." />
              <kbd>⌘ K</kbd>
            </form>
            <span className={cn("mode-pill", session || loading ? "mode-live" : "mode-demo")}><span />{mode}</span>
            <Button variant="ghost" size="icon" aria-label="Open alerts" onClick={() => navigate("/alerts")} className="topbar-icon"><Bell /><span className="notification-dot" /></Button>
            {session ? <Button variant="outline" size="sm" onClick={handleSignOut}>Sign out</Button> : <Button size="sm" onClick={() => navigate("/login")}><Command data-icon="inline-start" /> Sign in</Button>}
          </div>
        </header>
        {signOutError && <p role="alert" className="signout-error">{signOutError}</p>}
        <div className="page-content"><Outlet /></div>
        <footer className="app-footer"><span>VigilanceAI Security Platform</span><span>{session ? "Connected session · access scoped by database policy" : "Simulated records · no live AI detections"}</span></footer>
      </main>
    </div>
  )
}
