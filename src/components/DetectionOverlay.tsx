import type { AiDetection } from "@/lib/ai-client"

type Props = {
  width: number
  height: number
  detections: AiDetection[]
}

export function DetectionOverlay({ width, height, detections }: Props) {
  if (width <= 0 || height <= 0 || detections.length === 0) return null
  return <svg className="detection-overlay" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" aria-hidden="true" focusable="false">
    {detections.map((detection, index) => {
      const { x1, y1, x2, y2 } = detection.bbox
      const label = `${detection.category.replace("weapon:", "")} ${(detection.confidence * 100).toFixed(0)}%`
      const labelWidth = Math.max(102, label.length * 10)
      const labelY = Math.max(24, y1)
      return <g key={`${detection.category}-${detection.tracking_id ?? "event"}-${index}`}>
        <rect className="detection-box" x={x1} y={y1} width={Math.max(0, x2 - x1)} height={Math.max(0, y2 - y1)} rx="3" />
        <rect className="detection-label-bg" x={x1} y={labelY - 23} width={labelWidth} height="22" rx="3" />
        <text className="detection-label" x={x1 + 7} y={labelY - 8}>{label}</text>
      </g>
    })}
  </svg>
}
