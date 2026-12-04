import { Activity, ArrowRight, Camera, FileText, Settings, Users } from "lucide-react"
import { Link } from "react-router-dom"
import { PageHeading } from "@/components/PageHeading"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { useAuth } from "@/auth/AuthProvider"

const adminSections = [
  { title: "Workspace settings", description: "Review security boundaries and service configuration.", href: "/settings", icon: Settings },
  { title: "Staff registry", description: "Manage authorized personnel and badge records.", href: "/staff", icon: Users },
  { title: "Camera inventory", description: "Review and maintain registered camera sources.", href: "/cameras", icon: Camera },
  { title: "Incident response", description: "Review alerts and coordinate incident handling.", href: "/incidents", icon: FileText },
  { title: "AI model status", description: "Check backend availability and verified model status.", href: "/model-status", icon: Activity },
]

export function AdminDashboard() {
  const { profile, session } = useAuth()

  return (
    <>
      <PageHeading
        eyebrow="ADMINISTRATOR CONSOLE"
        title="Administrator dashboard"
        description="Manage workspace access, security operations, and service configuration."
        action={<span className="updated-at">{profile?.full_name ?? session?.user.email}</span>}
      />
      <section className="metrics-grid" aria-label="Administrator actions">
        {adminSections.map(({ title, description, href, icon: Icon }) => (
          <Link to={href} key={href} className="metric-card">
            <div className="metric-top">
              <span>{title}</span>
              <span className="metric-icon"><Icon /></span>
            </div>
            <div className="metric-foot">
              <span>{description}</span>
              <ArrowRight className="metric-arrow" />
            </div>
          </Link>
        ))}
      </section>
      <Card>
        <CardHeader>
          <p className="card-overline">ACCESS CONTROL</p>
          <CardTitle>Administrator privileges verified</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="muted-copy">
            This page is available only to an authenticated account whose protected workspace profile has the administrator role.
            New registrations remain viewers until a trusted database operator assigns access.
          </p>
        </CardContent>
      </Card>
    </>
  )
}
