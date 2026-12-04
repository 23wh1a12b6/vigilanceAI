import useSWR from "swr"
import { useAuth } from "@/auth/AuthProvider"
import { demoResourceMap } from "@/data/demo"
import { supabase } from "@/lib/supabase/client"
import type { ResourceMap, ResourceTable } from "@/types"

export function useResource<T extends ResourceTable>(table: T) {
  const { session, loading: authLoading } = useAuth()
  const isDemo = !session && !authLoading
  const cacheKey = authLoading ? null : isDemo ? ["demo-resource", table] : ["live-resource", session?.user.id, table]

  const { data, error, isLoading, mutate } = useSWR<ResourceMap[T][]>(
    cacheKey,
    async () => {
      if (!session) return demoResourceMap[table] as ResourceMap[T][]
      if (!supabase) throw new Error("Supabase is not configured. Sign out and use demo mode, or configure the public Supabase URL and key.")
      const { data: rows, error: queryError } = await supabase.from(table).select("*").order("created_at", { ascending: false })
      if (queryError) throw queryError
      return (rows ?? []) as ResourceMap[T][]
    },
    { fallbackData: isDemo ? demoResourceMap[table] as ResourceMap[T][] : undefined, revalidateOnFocus: false },
  )

  const create = async (values: Partial<ResourceMap[T]>) => {
    if (isDemo) {
      const row = { ...values, id: crypto.randomUUID(), created_at: new Date().toISOString(), is_demo: true } as ResourceMap[T]
      await mutate((current) => [row, ...(current ?? [])], { revalidate: false })
      return row
    }
    if (!supabase) throw new Error("Supabase is not configured.")
    const { data: row, error: insertError } = await supabase.from(table).insert(values as never).select("*").single()
    if (insertError) throw insertError
    await mutate()
    return row as ResourceMap[T]
  }

  const update = async (id: string, values: Partial<ResourceMap[T]>) => {
    if (isDemo) {
      await mutate((current) => (current ?? []).map((row) => row.id === id ? { ...row, ...values } : row), { revalidate: false })
      return
    }
    if (!supabase) throw new Error("Supabase is not configured.")
    const { error: updateError } = await supabase.from(table).update(values as never).eq("id", id)
    if (updateError) throw updateError
    await mutate()
  }

  const remove = async (id: string) => {
    if (isDemo) {
      await mutate((current) => (current ?? []).filter((row) => row.id !== id), { revalidate: false })
      return
    }
    if (!supabase) throw new Error("Supabase is not configured.")
    const { error: deleteError } = await supabase.from(table).delete().eq("id", id)
    if (deleteError) throw deleteError
    await mutate()
  }

  return { items: data ?? [], error: error as Error | undefined, isLoading: authLoading || isLoading, isDemo, create, update, remove, refresh: mutate }
}
