import { useState, type FormEvent } from "react"
import useSWR from "swr"
import { CircleAlert, LoaderCircle, MapPinned, Trash2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { createRestrictedZone, deleteRestrictedZone, getRestrictedZones, type RestrictedZone } from "@/lib/ai-client"
import type { UserRole } from "@/types"

type Props = {
  cameraId: string
  accessToken: string | null
  role: UserRole | null
}

function parsePolygon(value: string) {
  const points = value.split(";").map((pair) => pair.trim()).filter(Boolean).map((pair) => {
    const [rawX, rawY, ...extra] = pair.split(",").map((part) => part.trim())
    const x = Number(rawX)
    const y = Number(rawY)
    if (extra.length || !Number.isFinite(x) || !Number.isFinite(y) || x < 0 || x > 1 || y < 0 || y > 1) {
      throw new Error("Use coordinate pairs from 0 to 1, separated by semicolons.")
    }
    return { x, y }
  })
  if (points.length < 3 || points.length > 64 || new Set(points.map(({ x, y }) => `${x},${y}`)).size < 3) {
    throw new Error("A polygon needs 3–64 distinct coordinate points.")
  }
  return points
}

export function ZoneManager({ cameraId, accessToken, role }: Props) {
  const canView = role === "administrator" || role === "security_officer"
  const isAdmin = role === "administrator"
  const cacheKey = canView && accessToken && cameraId ? ["restricted-zones", cameraId, accessToken] : null
  const { data: zones, error: loadError, isLoading, mutate } = useSWR<RestrictedZone[]>(
    cacheKey,
    () => getRestrictedZones(accessToken!, cameraId),
    { revalidateOnFocus: false },
  )
  const [name, setName] = useState("")
  const [description, setDescription] = useState("")
  const [polygonText, setPolygonText] = useState("0.1,0.1; 0.9,0.1; 0.9,0.9; 0.1,0.9")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [message, setMessage] = useState("")

  async function saveZone(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!accessToken || !cameraId) return
    setError("")
    setMessage("")
    try {
      const polygon = parsePolygon(polygonText)
      setBusy(true)
      await createRestrictedZone(accessToken, { camera_id: cameraId, name, description: description || null, polygon })
      setName("")
      setDescription("")
      setMessage("Restricted zone saved.")
      await mutate()
    } catch (saveError) {
      setError(saveError instanceof Error ? saveError.message : "Could not save this restricted zone.")
    } finally {
      setBusy(false)
    }
  }

  async function removeZone(zoneId: string, zoneName: string) {
    if (!accessToken || !window.confirm(`Delete the ${zoneName} zone?`)) return
    setError("")
    setBusy(true)
    try {
      await deleteRestrictedZone(accessToken, zoneId)
      setMessage("Restricted zone deleted.")
      await mutate()
    } catch (deleteError) {
      setError(deleteError instanceof Error ? deleteError.message : "Could not delete this restricted zone.")
    } finally {
      setBusy(false)
    }
  }

  return <Card className="zone-manager-card">
    <CardHeader className="chart-heading">
      <div><p className="card-overline">CAMERA-LINKED POLYGONS</p><CardTitle>Restricted zones</CardTitle></div>
      <span className="zone-count">{zones?.length ?? 0}</span>
    </CardHeader>
    <CardContent className="zone-manager-content">
      {!accessToken && <p className="zone-help">Sign in to read or configure restricted zones.</p>}
      {accessToken && !canView && <p className="zone-help">Restricted zones are visible to administrators and security officers.</p>}
      {loadError && <p className="zone-error"><CircleAlert />{loadError.message}</p>}
      {isLoading && <p className="zone-help">Loading zones…</p>}
      {zones?.map((zone) => <div className="zone-row" key={zone.id}>
        <span className="source-icon"><MapPinned /></span>
        <span className="zone-row-copy"><strong>{zone.name}</strong><small>{zone.description || `${zone.configuration.polygon?.length ?? 0} normalized polygon points`}</small></span>
        <span className={`zone-state ${zone.is_active ? "zone-active" : ""}`}>{zone.is_active ? "Active" : "Inactive"}</span>
        {isAdmin && <Button aria-label={`Delete ${zone.name} zone`} size="icon" variant="ghost" disabled={busy} onClick={() => void removeZone(zone.id, zone.name)}><Trash2 /></Button>}
      </div>)}
      {canView && !isLoading && zones?.length === 0 && <p className="zone-help">No active zones are configured for this camera.</p>}
      {isAdmin && accessToken && cameraId && <form className="zone-form" onSubmit={(event) => void saveZone(event)}>
        <FieldGroup className="zone-form-fields">
          <Field><FieldLabel htmlFor="zone-name">Zone name</FieldLabel><Input id="zone-name" value={name} onChange={(event) => setName(event.target.value)} maxLength={80} required placeholder="Loading bay" /></Field>
          <Field><FieldLabel htmlFor="zone-description">Description</FieldLabel><Input id="zone-description" value={description} onChange={(event) => setDescription(event.target.value)} maxLength={500} placeholder="Staff-only service entrance" /></Field>
          <Field><FieldLabel htmlFor="zone-polygon">Polygon points <span className="zone-help-inline">normalized image coordinates</span></FieldLabel><textarea id="zone-polygon" value={polygonText} onChange={(event) => setPolygonText(event.target.value)} required rows={2} aria-describedby="zone-coordinate-help" /><FieldDescription id="zone-coordinate-help">Enter x,y pairs between 0 and 1, clockwise or counter-clockwise, separated by semicolons. 0,0 is top-left.</FieldDescription></Field>
        </FieldGroup>
        {error && <p className="zone-error" role="alert"><CircleAlert />{error}</p>}
        {message && <p className="zone-success" role="status">{message}</p>}
        <Button type="submit" size="sm" disabled={busy}>{busy ? <LoaderCircle className="spin-icon" data-icon="inline-start" /> : <MapPinned data-icon="inline-start" />}Save restricted zone</Button>
      </form>}
      {isAdmin && !accessToken && <p className="zone-help">Sign in as an administrator to configure camera-linked polygons.</p>}
      {accessToken && !isAdmin && canView && <p className="zone-help">Zone changes are administrator-only under the existing database policies.</p>}
    </CardContent>
  </Card>
}
