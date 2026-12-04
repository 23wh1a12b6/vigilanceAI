import { createContext, useContext, useEffect, type ReactNode } from "react"
import { useSWRConfig } from "swr"
import useSWR from "swr"
import type { Session } from "@supabase/supabase-js"
import type { Profile, UserRole } from "@/types"
import { supabase } from "@/lib/supabase/client"

type AuthValue = {
  session: Session | null
  profile: Profile | null
  role: UserRole | null
  loading: boolean
  profileError: Error | null
  signOut: () => Promise<void>
}

const AuthContext = createContext<AuthValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const { mutate: globalMutate } = useSWRConfig()
  const { data: session, isLoading } = useSWR<Session | null>(
    supabase ? "auth-session" : null,
    async () => {
      if (!supabase) return null
      const { data, error } = await supabase.auth.getSession()
      if (error) throw error
      return data.session
    },
    { revalidateOnFocus: false, revalidateOnReconnect: false },
  )

  useEffect(() => {
    if (!supabase) return
    const { data: { subscription } } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      void globalMutate("auth-session", nextSession, { revalidate: false })
      if (nextSession) void globalMutate(["profile", nextSession.user.id])
    })
    return () => subscription.unsubscribe()
  }, [globalMutate])

  const userId = session?.user.id
  const { data: profile, error: profileError, isLoading: profileLoading } = useSWR<Profile | null>(
    userId && supabase ? ["profile", userId] : null,
    async () => {
      if (!supabase || !userId) return null
      const { data, error } = await supabase.from("profiles").select("id,full_name,department,role,avatar_url,created_at").eq("id", userId).maybeSingle()
      if (error) throw error
      return data as Profile | null
    },
    { revalidateOnFocus: false },
  )

  const signOut = async () => {
    if (!supabase) throw new Error("Authentication is not configured.")
    const { error } = await supabase.auth.signOut()
    if (error) throw error
    await globalMutate("auth-session", null, { revalidate: false })
    await globalMutate((key) => Array.isArray(key) && (key[0] === "profile" || key[0] === "live-resource"), undefined, { revalidate: false })
  }

  return (
    <AuthContext.Provider value={{
      session: session ?? null,
      profile: profile ?? null,
      role: profile?.role ?? null,
      loading: Boolean(supabase && isLoading) || Boolean(userId && profileLoading),
      profileError: profileError ?? null,
      signOut,
    }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const value = useContext(AuthContext)
  if (!value) throw new Error("useAuth must be used inside AuthProvider")
  return value
}
