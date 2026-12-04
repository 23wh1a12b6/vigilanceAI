import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"

export function StatusBadge({ value, sample = false }: { value: string; sample?: boolean }) {
  const normalized = value.toLowerCase().replaceAll("_", " ")
  const tone = normalized.includes("critical") || normalized.includes("open") || normalized.includes("offline") || normalized.includes("revoked") || normalized.includes("error") || normalized.includes("unavailable")
    ? "tone-danger"
    : normalized.includes("high") || normalized.includes("investigat") || normalized.includes("pending") || normalized.includes("demo") || normalized.includes("loading")
      ? "tone-warning"
      : normalized.includes("resolved") || normalized.includes("closed") || normalized.includes("authorized") || normalized.includes("online") || normalized.includes("contained")
        ? "tone-success"
        : "tone-neutral"
  return <Badge variant="outline" className={cn("status-badge", tone)}>{normalized}{sample && <span className="sr-only">, sample data</span>}</Badge>
}
