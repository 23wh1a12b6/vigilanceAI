import { useEffect, useState, type FormEvent } from "react"
import { Link, useNavigate, useSearchParams } from "react-router-dom"
import { Activity, ArrowLeft, CircleAlert, Eye, EyeOff, LoaderCircle, Shield } from "lucide-react"
import { useAuth } from "@/auth/AuthProvider"
import { Button } from "@/components/ui/button"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { hasSupabaseConfig, supabase } from "@/lib/supabase/client"
import { getAuthMessage } from "@/lib/auth-errors.js"
import { buildSignUpOptions, classifySignUpResult, isAdministratorRole } from "@/lib/auth-registration.js"

async function hasValidAuthenticatedSession(expectedUserId: string) {
  if (!supabase) return false

  const { data: { session }, error: sessionError } = await supabase.auth.getSession()
  if (sessionError || session?.user.id !== expectedUserId) return false

  const { data: { user }, error: userError } = await supabase.auth.getUser()
  return !userError && user?.id === expectedUserId
}

type AuthPageMode = "login" | "register" | "admin-login" | "admin-register"

async function getProfileRole(userId: string) {
  if (!supabase) return null
  const { data, error } = await supabase
    .from("profiles")
    .select("role")
    .eq("id", userId)
    .maybeSingle()
  if (error) throw error
  return data?.role ?? null
}

export function AuthPage({ mode }: { mode: AuthPageMode }) {
  const isRegister = mode.endsWith("register")
  const isAdminMode = mode.startsWith("admin-")
  const [searchParams] = useSearchParams()
  const [busy, setBusy] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const [message, setMessage] = useState(() => searchParams.get("confirmed") === "1"
    ? "Your email is confirmed. Sign in to continue. New accounts start with viewer access."
    : "")
  const [error, setError] = useState("")
  const navigate = useNavigate()
  const { session } = useAuth()

  useEffect(() => {
    if (!session) return
    if (isAdminMode && isRegister) return

    let active = true
    const redirectIfAuthenticated = async () => {
      try {
        const validSession = await hasValidAuthenticatedSession(session.user.id)
        if (!active || !validSession) return
        if (!isAdminMode) {
          navigate("/", { replace: true })
        } else if (isAdministratorRole(await getProfileRole(session.user.id))) {
          navigate("/admin", { replace: true })
        } else {
          setError("This account does not have administrator access. Contact a trusted operator if administrator access is required.")
        }
      } catch {
        if (active) setError("We could not verify this account's administrator role. Please try again.")
      }
    }

    void redirectIfAuthenticated()
    return () => { active = false }
  }, [session, navigate, isAdminMode, isRegister])

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError("")
    setMessage("")
    if (!supabase) {
      setError("Supabase is not configured in this build. Demo mode remains available from the dashboard.")
      return
    }
    const values = new FormData(event.currentTarget)
    const email = String(values.get("email") ?? "").trim().toLowerCase()
    const password = String(values.get("password") ?? "")
    const fullName = String(values.get("full_name") ?? "").trim()
    if (!email || !/^\S+@\S+\.\S+$/.test(email)) {
      setError("Enter a valid email address.")
      return
    }
    if (password.length < 10) {
      setError("Use a password with at least 10 characters.")
      return
    }
    if (isRegister && password !== String(values.get("confirm_password") ?? "")) {
      setError("The passwords do not match.")
      return
    }

    setBusy(true)
    try {
      if (isRegister) {
        const { data, error: authError } = await supabase.auth.signUp({
          email,
          password,
          options: buildSignUpOptions(
            fullName,
            `${window.location.origin}/auth/callback${isAdminMode ? "?next=%2Fadmin%2Flogin" : ""}`,
          ),
        })
        if (authError) throw authError
        const outcome = classifySignUpResult(data)
        if (outcome === "duplicate") {
          setError("We could not create an account with those details. If you already have an account, sign in instead.")
          return
        }
        if (outcome === "confirmation-required") {
          setMessage(isAdminMode
            ? "Account created. Confirm your email, then ask a trusted administrator to assign the administrator role in Supabase. Sign-in here will remain unavailable until that role is assigned."
            : "Account created. Check your email and follow the confirmation link before signing in. New accounts start with viewer access; an administrator must grant elevated access.")
          return
        }
        if (outcome === "missing-user") {
          setError("Supabase did not confirm that an account was created. Please try again.")
          return
        }
        if (outcome === "invalid-session") {
          setError("Supabase returned a session that could not be verified. Please try signing in again.")
          return
        }
        if (!data.session || !data.user) {
          setError("Supabase did not return a valid authenticated session. Please try signing in again.")
          return
        }
        if (data.session.user.id !== data.user.id || !(await hasValidAuthenticatedSession(data.user.id))) {
          setError("Supabase returned a session that could not be verified. Please try signing in again.")
          return
        }
        if (isAdminMode) {
          let role: string | null
          try {
            role = await getProfileRole(data.user.id)
          } catch {
            const { error: signOutError } = await supabase.auth.signOut({ scope: "local" })
            setError(signOutError
              ? "The new account's role could not be verified. Sign out and contact a trusted operator before requesting administrator access."
              : "The new account's role could not be verified. Contact a trusted operator before requesting administrator access.")
            return
          }
          const { error: signOutError } = await supabase.auth.signOut({ scope: "local" })
          if (signOutError) throw signOutError
          if (role !== "viewer") {
            setError("The new account's default viewer role could not be verified. Do not use administrator access until a trusted operator verifies the account.")
            return
          }
          setMessage("Account created with viewer access only. Confirm your email if requested, then ask a trusted operator to assign the administrator role before signing in here.")
          return
        }
        navigate("/", { replace: true })
      } else {
        const { data, error: authError } = await supabase.auth.signInWithPassword({ email, password })
        if (authError) throw authError
        if (!data.session || !data.user || data.session.user.id !== data.user.id || !(await hasValidAuthenticatedSession(data.user.id))) {
          setError("Supabase did not return a valid authenticated session. Please try signing in again.")
          return
        }
        if (isAdminMode) {
          let role: string | null
          try {
            role = await getProfileRole(data.user.id)
          } catch {
            const { error: signOutError } = await supabase.auth.signOut({ scope: "local" })
            setError(signOutError
              ? "We could not verify this account's administrator role. Sign out and try again."
              : "We could not verify this account's administrator role. Please try again.")
            return
          }
          if (!isAdministratorRole(role)) {
            const { error: signOutError } = await supabase.auth.signOut({ scope: "local" })
            if (signOutError) throw signOutError
            setError("This account does not have administrator access. Contact a trusted operator if administrator access is required.")
            return
          }
        }
        navigate(isAdminMode ? "/admin" : "/", { replace: true })
      }
    } catch (cause) {
      setError(getAuthMessage(cause, isRegister ? "sign-up" : "sign-in"))
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="auth-layout">
      <section className="auth-panel">
        <Link to="/" className="auth-brand"><span className="auth-brand-icon"><Shield /></span><span><strong>Vigilance<span>AI</span></strong><small>THREATGUARD AI</small></span></Link>
        <div className="auth-form-wrap">
          <div className="auth-kicker"><Activity /> SECURE OPERATIONS ACCESS</div>
          <h1>{isAdminMode ? (isRegister ? "Request administrator access" : "Administrator sign in") : (isRegister ? "Create your account" : "Welcome back")}</h1>
          <p>{isAdminMode
            ? (isRegister
              ? "Create an account for trusted review. Sign-up does not grant administrator privileges."
              : "Sign in with an account already assigned the administrator role.")
            : (isRegister ? "Request access to your security operations workspace." : "Sign in to continue to your security workspace.")}</p>
          {message && <Alert className="auth-alert"><CircleAlert /><AlertTitle>Account status</AlertTitle><AlertDescription>{message}</AlertDescription></Alert>}
          {error && <Alert variant="destructive" className="auth-alert"><CircleAlert /><AlertTitle>{isRegister ? "Registration unavailable" : "Sign-in unavailable"}</AlertTitle><AlertDescription>{error}</AlertDescription></Alert>}
          {!hasSupabaseConfig && <Alert className="auth-alert"><CircleAlert /><AlertTitle>Authentication is not configured</AlertTitle><AlertDescription>Set VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY in the root .env.local file, then restart Vite. New accounts get viewer access; only a trusted operator can grant administrator access.</AlertDescription></Alert>}
          <form onSubmit={(event) => void submit(event)}>
            <FieldGroup>
              {isRegister && <Field><FieldLabel htmlFor="full_name">Full name</FieldLabel><Input id="full_name" name="full_name" autoComplete="name" placeholder="Jordan Lee" required /></Field>}
              <Field><FieldLabel htmlFor="email">{isAdminMode ? "Administrator email" : "Work email"}</FieldLabel><Input id="email" name="email" type="email" autoComplete="email" placeholder={isAdminMode ? "admin@organization.com" : "you@organization.com"} required /></Field>
              <Field><FieldLabel htmlFor="password">Password</FieldLabel><div className="password-field"><Input id="password" name="password" type={showPassword ? "text" : "password"} autoComplete={isRegister ? "new-password" : "current-password"} placeholder="At least 10 characters" required minLength={10} /><Button type="button" variant="ghost" size="icon-sm" aria-label={showPassword ? "Hide password" : "Show password"} onClick={() => setShowPassword((value) => !value)}>{showPassword ? <EyeOff /> : <Eye />}</Button></div></Field>
              {isRegister && <Field><FieldLabel htmlFor="confirm_password">Confirm password</FieldLabel><Input id="confirm_password" name="confirm_password" type="password" autoComplete="new-password" required minLength={10} /></Field>}
            </FieldGroup>
            <Button className="auth-submit" type="submit" disabled={busy}>{busy ? <><LoaderCircle className="spin-icon" data-icon="inline-start" /> Please wait</> : isRegister ? "Create account" : "Sign in"}</Button>
          </form>
          <p className="auth-switch">{isAdminMode
            ? (isRegister ? "Already assigned administrator access?" : "Need to request an administrator account?")
            : (isRegister ? "Already have an account?" : "New to VigilanceAI?")}{" "}
            <Link to={isAdminMode
              ? (isRegister ? "/admin/login" : "/admin/register")
              : (isRegister ? "/login" : "/register")}>
              {isAdminMode
                ? (isRegister ? "Administrator sign in" : "Request an account")
                : (isRegister ? "Sign in" : "Create an account")}
            </Link>
          </p>
          {!isAdminMode && <p className="auth-switch"><Link to="/admin/login">Administrator sign in</Link></p>}
          <Link className="auth-back" to="/"><ArrowLeft /> Return to demo workspace</Link>
        </div>
        <div className="auth-footnote"><span><i className="status-dot status-dot-green" /> Protected access</span><span>Sessions secured by Supabase Auth</span></div>
      </section>
      <aside className="auth-visual" aria-label="Security platform overview">
        <div className="auth-visual-grid" />
        <div className="visual-radar"><div className="radar-ring radar-ring-one" /><div className="radar-ring radar-ring-two" /><div className="radar-ring radar-ring-three" /><div className="radar-sweep" /><div className="radar-center"><Shield /></div><span className="radar-ping ping-one" /><span className="radar-ping ping-two" /></div>
        <div className="visual-copy"><span>INTELLIGENT SURVEILLANCE</span><h2>See the signal.<br />Protect what matters.</h2><p>One focused workspace for camera health, threat review, and incident response.</p></div>
        <div className="visual-footer"><span>VIGILANCEAI COMMAND CENTER</span><span>01 / 04</span></div>
      </aside>
    </main>
  )
}

export function AuthCallbackPage() {
  const [status, setStatus] = useState("Establishing your secure session…")
  const navigate = useNavigate()
  useEffect(() => {
    let active = true
    const confirmSession = async () => {
      const code = new URLSearchParams(window.location.search).get("code")
      if (!supabase || !code) {
        if (active) setStatus("This authentication link is invalid or expired. Return to sign in.")
        return
      }
      const { error: callbackError } = await supabase.auth.exchangeCodeForSession(code)
      if (callbackError) {
        if (active) setStatus("We could not complete authentication. Return to sign in and try again.")
        return
      }
      const requestedPath = new URLSearchParams(window.location.search).get("next")
      const nextPath = requestedPath === "/admin/login" ? requestedPath : "/"
      if (nextPath === "/admin/login") {
        const { error: signOutError } = await supabase.auth.signOut({ scope: "local" })
        if (signOutError) {
          if (active) setStatus("Email confirmed, but the local session could not be cleared. Sign out before continuing to administrator sign in.")
          return
        }
      }
      if (active) navigate(nextPath, { replace: true })
    }
    void confirmSession()
    return () => { active = false }
  }, [navigate])
  return <main className="callback-screen"><div className="auth-brand-icon"><Shield /></div><p>{status}</p><Link to="/login">Go to sign in</Link></main>
}
