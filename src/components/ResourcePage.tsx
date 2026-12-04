import { useMemo, useState, type FormEvent, type ReactNode } from "react"
import { useSearchParams } from "react-router-dom"
import { Check, CircleAlert, LoaderCircle, Pencil, Plus, Search, Trash2 } from "lucide-react"
import { PageHeading } from "@/components/PageHeading"
import { StatusBadge } from "@/components/StatusBadge"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useAuth } from "@/auth/AuthProvider"
import { useResource } from "@/lib/use-resource"
import type { ResourceMap, ResourceTable, UserRole } from "@/types"

type FieldSpec = { key: string; label: string; placeholder?: string; required?: boolean; options?: string[] }
type ColumnSpec<T> = { label: string; cell: (row: T) => ReactNode }
type RowAction<T> = { label: string; patch: (row: T) => Record<string, unknown>; tone?: "default" | "outline" }

function isToday(value: string) {
  return new Date(value).toDateString() === new Date().toDateString()
}

export function ResourcePage<T extends ResourceTable>({
  table, title, description, eyebrow, fields, columns, canManage = false, manageRoles = ["administrator"], rowActions = [], emptyText, dataDefaults,
}: {
  table: T
  title: string
  description: string
  eyebrow: string
  fields: FieldSpec[]
  columns: ColumnSpec<ResourceMap[T]>[]
  canManage?: boolean
  manageRoles?: UserRole[]
  rowActions?: RowAction<ResourceMap[T]>[]
  emptyText: string
  dataDefaults?: Record<string, unknown>
}) {
  const resource = useResource(table)
  const { role, session } = useAuth()
  const [searchParams] = useSearchParams()
  const [query, setQuery] = useState(searchParams.get("search") ?? "")
  const [dialogOpen, setDialogOpen] = useState(false)
  const [selected, setSelected] = useState<ResourceMap[T] | null>(null)
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState("")
  const permitted = canManage && (!session || Boolean(role && manageRoles.includes(role)))
  const canAct = !session || role === "administrator" || role === "security_officer"
  const severityFilter = searchParams.get("severity")
  const statusFilter = searchParams.get("status")
  const todayOnly = searchParams.get("range") === "today"

  const visibleRows = useMemo(() => resource.items.filter((row) => {
    const value = JSON.stringify(row).toLowerCase()
    const matchesSearch = value.includes(query.trim().toLowerCase())
    const matchesSeverity = !severityFilter || !("severity" in row) || row.severity === severityFilter
    const matchesStatus = !statusFilter || !("status" in row) || row.status === statusFilter
    const matchesDate = !todayOnly || !("detected_at" in row) || isToday(row.detected_at)
    return matchesSearch && matchesSeverity && matchesStatus && matchesDate
  }), [resource.items, query, severityFilter, statusFilter, todayOnly])

  const openCreate = () => {
    setSelected(null)
    setNotice("")
    setDialogOpen(true)
  }

  const openEdit = (row: ResourceMap[T]) => {
    setSelected(row)
    setNotice("")
    setDialogOpen(true)
  }

  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const values = Object.fromEntries(form.entries())
    const normalized = Object.fromEntries(Object.entries(values).map(([key, value]) => [key, value === "true" ? true : value === "false" ? false : value]))
    setSaving(true)
    setNotice("")
    try {
      if (selected) await resource.update(selected.id, normalized as never)
      else await resource.create({ ...dataDefaults, ...normalized } as never)
      setDialogOpen(false)
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "The record could not be saved.")
    } finally {
      setSaving(false)
    }
  }

  const remove = async (row: ResourceMap[T]) => {
    if (!window.confirm("Delete this record? This action cannot be undone.")) return
    try {
      await resource.remove(row.id)
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "The record could not be deleted.")
    }
  }

  const updateRow = async (row: ResourceMap[T], patch: Record<string, unknown>) => {
    setNotice("")
    try {
      await resource.update(row.id, patch as never)
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "The record could not be updated.")
    }
  }

  return (
    <>
      <PageHeading eyebrow={eyebrow} title={title} description={description} action={permitted ? <Button onClick={openCreate}><Plus data-icon="inline-start" /> Add record</Button> : undefined} />
      {resource.isDemo && <div className="demo-strip"><span className="demo-strip-dot" /><div><strong>DEMO MODE</strong><span>Sample records only. Changes are temporary and will reset when you reload.</span></div></div>}
      {resource.error && <Alert variant="destructive" className="mb-4"><CircleAlert /><AlertTitle>Could not load {title.toLowerCase()}</AlertTitle><AlertDescription>{resource.error.message} Check the database setup and your account role, or sign out to return to the labeled demo workspace.</AlertDescription></Alert>}
      {notice && <Alert variant="destructive" className="mb-4"><CircleAlert /><AlertTitle>Action not completed</AlertTitle><AlertDescription>{notice}</AlertDescription></Alert>}
      <Card className="resource-card">
        <CardContent className="resource-card-content">
          <div className="table-toolbar"><div className="table-title"><span className="table-count">{visibleRows.length}</span><span>records</span></div><div className="table-search"><Search aria-hidden="true" /><Input aria-label={`Search ${title.toLowerCase()}`} placeholder="Search records..." value={query} onChange={(event) => setQuery(event.target.value)} /></div></div>
          {resource.isLoading ? <div className="loading-row"><LoaderCircle className="spin-icon" /> Loading {title.toLowerCase()}…</div> : visibleRows.length === 0 ? <div className="empty-state"><div className="empty-state-icon"><Search /></div><strong>{query ? "No matching records" : emptyText}</strong><span>{query ? "Try a different search term." : "Records will appear here when available."}</span></div> : (
            <div className="table-wrap"><Table>
              <TableHeader><TableRow>{columns.map((column) => <TableHead key={column.label}>{column.label}</TableHead>)}{(permitted || (canAct && rowActions.length > 0)) && <TableHead className="text-right">Actions</TableHead>}</TableRow></TableHeader>
              <TableBody>{visibleRows.map((row) => <TableRow key={row.id}>{columns.map((column) => <TableCell key={column.label}>{column.cell(row)}</TableCell>)}{(permitted || (canAct && rowActions.length > 0)) && <TableCell className="actions-cell"><div className="row-actions">
                {canAct && rowActions.map((action) => <Button key={action.label} variant={action.tone ?? "outline"} size="sm" onClick={() => void updateRow(row, action.patch(row))}>{action.label}</Button>)}
                {permitted && <Button variant="ghost" size="icon-sm" aria-label={`Edit ${"name" in row ? row.name : "record"}`} onClick={() => openEdit(row)}><Pencil /></Button>}
                {permitted && <Button variant="ghost" size="icon-sm" aria-label="Delete record" className="delete-action" onClick={() => void remove(row)}><Trash2 /></Button>}
              </div></TableCell>}</TableRow>)}</TableBody>
            </Table></div>
          )}
        </CardContent>
      </Card>
      {permitted && <Dialog open={dialogOpen} onOpenChange={setDialogOpen}><DialogContent className="form-dialog"><DialogHeader><DialogTitle>{selected ? "Edit record" : `Add ${title.slice(0, -1).toLowerCase()}`}</DialogTitle><DialogDescription>{resource.isDemo ? "This temporary demo record is not written to your database." : "Changes are checked by your account’s database permissions."}</DialogDescription></DialogHeader>
        <form onSubmit={(event) => void save(event)}><FieldGroup>{fields.map((field) => <Field key={field.key}><FieldLabel htmlFor={`field-${field.key}`}>{field.label}</FieldLabel>{field.options ? <Select name={field.key} defaultValue={String(selected?.[field.key as keyof ResourceMap[T]] ?? field.options[0])} required={field.required}><SelectTrigger id={`field-${field.key}`}><SelectValue placeholder={`Choose ${field.label.toLowerCase()}`} /></SelectTrigger><SelectContent><SelectGroup>{field.options.map((option) => <SelectItem key={option} value={option}>{option.replaceAll("_", " ")}</SelectItem>)}</SelectGroup></SelectContent></Select> : <Input id={`field-${field.key}`} name={field.key} defaultValue={String(selected?.[field.key as keyof ResourceMap[T]] ?? "")} placeholder={field.placeholder} required={field.required} />}</Field>)}</FieldGroup>
          <DialogFooter className="dialog-actions"><Button type="button" variant="outline" onClick={() => setDialogOpen(false)}>Cancel</Button><Button type="submit" disabled={saving}>{saving ? <><LoaderCircle className="spin-icon" data-icon="inline-start" /> Saving</> : <><Check data-icon="inline-start" /> Save record</>}</Button></DialogFooter>
        </form>
      </DialogContent></Dialog>}
    </>
  )
}

export function StatusCell({ value, isDemo }: { value: string; isDemo?: boolean }) {
  return <StatusBadge value={value} sample={isDemo} />
}
