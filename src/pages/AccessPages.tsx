import { Link } from "react-router-dom"
import { ArrowLeft, CircleAlert, ShieldX } from "lucide-react"
import { Button, buttonVariants } from "@/components/ui/button"
import { useAuth } from "@/auth/AuthProvider"

export function AccessDeniedPage() {
  const { profileError, session, signOut } = useAuth()
  const message = profileError
    ? "Your account profile could not be verified. Confirm that the database policies are installed, then sign in again."
    : session
      ? "Your account does not have a role assigned for this workspace. Contact an administrator to request access."
      : "This view requires an authenticated account. Sign in to continue, or return to the demo workspace."
  return <main className="standalone-state"><div className="standalone-icon danger-icon"><ShieldX /></div><p className="eyebrow">ACCESS CONTROL</p><h1>Access unavailable</h1><p>{message}</p><div className="standalone-actions"><Link className={buttonVariants()} to={session ? "/" : "/login"}>{session ? "Return to overview" : "Sign in"}</Link><Link className={buttonVariants({ variant: "outline" })} to="/">Open demo workspace</Link>{session && <Button variant="ghost" onClick={() => void signOut()}>Sign out</Button>}</div></main>
}

export function NotFoundPage() {
  return <main className="standalone-state"><div className="standalone-icon"><CircleAlert /></div><p className="eyebrow">404 · ROUTE NOT FOUND</p><h1>That page isn&apos;t here</h1><p>The address may have changed or the link may be incomplete.</p><Link className={buttonVariants()} to="/"><ArrowLeft data-icon="inline-start" /> Back to overview</Link></main>
}
