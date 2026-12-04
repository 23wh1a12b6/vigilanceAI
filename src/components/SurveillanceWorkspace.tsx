import { useEffect, useMemo, useRef, useState } from "react"
import { Link } from "react-router-dom"
import useSWR from "swr"
import { Activity, Camera, CircleAlert, CircleCheck, Clock3, Image as ImageIcon, LoaderCircle, Play, Radio, ShieldCheck, Upload, Video, WifiOff } from "lucide-react"
import { PageHeading } from "@/components/PageHeading"
import { StatusBadge } from "@/components/StatusBadge"
import { DetectionOverlay } from "@/components/DetectionOverlay"
import { ZoneManager } from "@/components/ZoneManager"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button, buttonVariants } from "@/components/ui/button"
import { Field, FieldContent, FieldDescription, FieldGroup, FieldLabel, FieldLegend, FieldSet } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { useAuth } from "@/auth/AuthProvider"
import { useResource } from "@/lib/use-resource"
import { AiApiError, checkAiBackend, detectImage, detectVideo, getBackendAlerts, getBackendCameras, getRestrictedZones, type AiDetection, type DetectionFrame, type RestrictedZone } from "@/lib/ai-client"
import { getEmptyImageDetectionsMessage, getImageAnalysisErrorMessage, validateImageUpload } from "@/lib/image-upload.js"
import type { Camera as CameraRecord, UserRole } from "@/types"

const IMAGE_ANALYSIS_TIMEOUT_MS = 60_000
const VIDEO_UPLOAD_LIMIT = 50 * 1024 * 1024
const CONFIDENCE_MIN = 0.05
const CONFIDENCE_MAX = 0.99
const CONFIDENCE_STEP = 0.05

type ModuleName = "weapon_detection" | "intrusion" | "loitering"
type RunStatus = "idle" | "starting" | "running" | "processing" | "unavailable" | "error"

function formatTime(value: string) {
  return new Date(value).toLocaleString([], { dateStyle: "short", timeStyle: "medium" })
}

function roleCanDetect(role: UserRole | null) {
  return role === "administrator" || role === "security_officer"
}

function describeError(error: unknown) {
  return error instanceof Error ? error.message : "The inference request could not be completed."
}

export function SurveillanceWorkspace() {
  const { session, role, loading } = useAuth()
  const cameraResource = useResource("cameras")
  const videoRef = useRef<HTMLVideoElement>(null)
  const inFlight = useRef(false)
  const [stream, setStream] = useState<MediaStream | null>(null)
  const [cameraError, setCameraError] = useState("")
  const [clip, setClip] = useState<File | null>(null)
  const [clipUrl, setClipUrl] = useState("")
  const [selectedImage, setSelectedImage] = useState<File | null>(null)
  const [imageUrl, setImageUrl] = useState("")
  const [imageEvents, setImageEvents] = useState<AiDetection[]>([])
  const [imageDimensions, setImageDimensions] = useState({ width: 0, height: 0 })
  const [imageError, setImageError] = useState("")
  const [imageDragActive, setImageDragActive] = useState(false)
  const [imageAnalyzed, setImageAnalyzed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [selectedCameraIdOverride, setSelectedCameraId] = useState<string | null>(null)
  const [selectedModules, setSelectedModules] = useState<ModuleName[]>([])
  const [weaponConfidence, setWeaponConfidence] = useState(0.65)
  const [personConfidence, setPersonConfidence] = useState(0.6)
  const [loiterSeconds, setLoiterSeconds] = useState(20)
  const [inferenceActive, setInferenceActive] = useState(false)
  const [inferenceStatus, setInferenceStatus] = useState<RunStatus>("idle")
  const [runError, setRunError] = useState("")
  const [runWarning, setRunWarning] = useState("")
  const [liveEvents, setLiveEvents] = useState<AiDetection[]>([])
  const [videoFrames, setVideoFrames] = useState<DetectionFrame[]>([])
  const [videoSeconds, setVideoSeconds] = useState(0)
  const [videoDimensions, setVideoDimensions] = useState({ width: 0, height: 0 })
  const [lastInferenceAt, setLastInferenceAt] = useState<number | null>(null)
  const defaultWeaponSelectionApplied = useRef(false)

  const { data: backendHealth, mutate: refreshHealth } = useSWR("ai-backend-health", checkAiBackend, {
    refreshInterval: 30_000,
    revalidateOnFocus: false,
  })
  const token = session?.access_token ?? null
  const { data: apiCameras, error: cameraApiError } = useSWR(
    token ? ["ai-cameras", session?.user.id, token] : null,
    () => getBackendCameras(token!),
    { revalidateOnFocus: false },
  )
  const { data: recentAlerts, error: alertApiError, mutate: refreshAlerts } = useSWR(
    token ? ["ai-alerts", session?.user.id, token] : null,
    () => getBackendAlerts(token!, 8),
    { refreshInterval: 15_000, revalidateOnFocus: false },
  )

  const cameras = (apiCameras ?? cameraResource.items) as CameraRecord[]
  const selectedCameraId = selectedCameraIdOverride === ""
    ? ""
    : cameras.some((camera) => camera.id === selectedCameraIdOverride)
      ? selectedCameraIdOverride ?? ""
      : cameras[0]?.id ?? ""
  const selectedCamera = cameras.find((camera) => camera.id === selectedCameraId) ?? null
  const online = backendHealth?.status === "online"
  const weaponStatus = backendHealth?.models.weapon_detection
  const personStatus = backendHealth?.models.person_detection
  const availableModules: Record<ModuleName, boolean> = {
    weapon_detection: online && weaponStatus?.status === "ready",
    intrusion: online && personStatus?.status === "ready",
    loitering: online && personStatus?.status === "ready",
  }
  const canManageInference = Boolean(token && roleCanDetect(role))
  const anyModelReady = Object.values(availableModules).some(Boolean)

  const { data: cameraZones } = useSWR<RestrictedZone[]>(
    token && selectedCameraId && (role === "administrator" || role === "security_officer")
      ? ["restricted-zones", selectedCameraId, token]
      : null,
    () => getRestrictedZones(token!, selectedCameraId),
    { revalidateOnFocus: false },
  )
  const activeZoneCount = cameraZones?.filter((zone) => zone.is_active).length ?? 0
  const zoneModulesAvailable = Boolean(selectedCameraId && activeZoneCount > 0)
  const zoneModuleSelected = selectedModules.includes("intrusion") || selectedModules.includes("loitering")
  const selectedModulesReady = selectedModules.length > 0 && selectedModules.every((module) => availableModules[module])
  const zoneReady = !zoneModuleSelected || zoneModulesAvailable
  const canRun = Boolean(canManageInference && online && selectedModulesReady && zoneReady)
  const canRunLive = canRun && (!zoneModuleSelected || selectedCamera?.source_type === "browser")
  const canRunImage = canRun && (!zoneModuleSelected || selectedCamera?.source_type === "browser")
  const moduleReady = (module: ModuleName) => availableModules[module] && (!((module === "intrusion" || module === "loitering")) || zoneModulesAvailable)
  const modelUnavailable = !online || !anyModelReady || (selectedModules.length > 0 && !selectedModulesReady)
  const liveInferenceBlockReason = !token
    ? "Sign in with an administrator or security officer account to run inference."
    : !roleCanDetect(role)
      ? "Your account role does not allow inference. An administrator or security officer account is required."
      : !online
        ? backendHealth?.error ?? "The inference backend is unavailable."
        : selectedModules.length === 0
          ? "Select a ready detection module to start inference."
          : !selectedModulesReady
            ? "One or more selected models are unavailable. Check model status and select a ready module."
            : !zoneReady
              ? "Restricted-zone detection requires a registered camera with an active polygon zone."
              : zoneModuleSelected && selectedCamera?.source_type !== "browser"
                ? "Zone-based live inference requires a registered browser-source camera with an active polygon zone."
                : null
  const imageAnalysisBlockReason = !token
    ? "Sign in with an administrator or security officer account to analyze images."
    : !roleCanDetect(role)
      ? "Your account role does not allow image analysis."
      : !online
        ? backendHealth?.error ?? "The inference backend is unavailable."
        : selectedModules.length === 0
          ? "Select a ready detection module to analyze this image."
          : !selectedModulesReady
            ? "One or more selected models are unavailable."
            : !zoneReady
              ? "Zone-based detection requires a registered camera with an active polygon zone."
              : zoneModuleSelected && selectedCamera?.source_type !== "browser"
                ? "Zone-based image analysis requires a browser-source camera with an active polygon zone."
                : null
  const modeLabel = clip
    ? "DEMO · PRERECORDED"
    : selectedImage
      ? "IMAGE REVIEW"
    : stream && inferenceActive && inferenceStatus === "running"
      ? "LIVE"
      : modelUnavailable
        ? "MODEL UNAVAILABLE"
        : stream
          ? "PREVIEW ONLY"
          : "OFFLINE"

  useEffect(() => {
    const video = videoRef.current
    if (!video) return
    if (stream) {
      video.srcObject = stream
      void video.play().catch(() => setCameraError("The browser camera opened, but its preview could not be played."))
    } else {
      video.srcObject = null
    }
  }, [stream, clipUrl])

  useEffect(() => {
    if (
      !stream
      || !canManageInference
      || !availableModules.weapon_detection
      || defaultWeaponSelectionApplied.current
    ) return
    defaultWeaponSelectionApplied.current = true
    setSelectedModules((current) => current.length === 0 ? ["weapon_detection"] : current)
  }, [stream, canManageInference, availableModules.weapon_detection])

  useEffect(() => () => {
    stream?.getTracks().forEach((track) => track.stop())
    if (clipUrl) URL.revokeObjectURL(clipUrl)
  }, [stream, clipUrl])

  useEffect(() => {
    if (!imageUrl) return
    return () => URL.revokeObjectURL(imageUrl)
  }, [imageUrl])

  useEffect(() => {
    if (!stream || !inferenceActive || !token || !canManageInference || !canRunLive) return
    let stopped = false
    const captureAndInfer = async () => {
      if (stopped || inFlight.current) return
      const video = videoRef.current
      if (!video || video.videoWidth <= 0 || video.videoHeight <= 0) return
      inFlight.current = true
      try {
        const canvas = document.createElement("canvas")
        canvas.width = video.videoWidth
        canvas.height = video.videoHeight
        const context = canvas.getContext("2d")
        if (!context) throw new Error("Browser frame capture is unavailable.")
        context.drawImage(video, 0, 0, canvas.width, canvas.height)
        const frame = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.82))
        if (!frame) throw new Error("The browser could not encode a camera frame.")
        const browserCameraId = selectedCamera?.source_type === "browser" ? selectedCameraId : ""
        const result = await detectImage(frame, browserCameraId || null, selectedModules, {
          weapon: weaponConfidence,
          person: personConfidence,
          loiter_seconds: loiterSeconds,
        }, token)
        if (stopped) return
        setLiveEvents(result.events)
        setVideoFrames([])
        setInferenceStatus("running")
        setLastInferenceAt(Date.now())
        setRunWarning(result.warnings.join(" "))
        setRunError("")
        void refreshAlerts()
        void refreshHealth()
      } catch (error) {
        if (!stopped) {
          setRunError(describeError(error))
          setInferenceStatus(error instanceof AiApiError && (error.status === 503 || error.status === 409) ? "unavailable" : "error")
          setInferenceActive(false)
        }
      } finally {
        inFlight.current = false
      }
    }
    void captureAndInfer()
    const interval = window.setInterval(() => void captureAndInfer(), 3000)
    return () => {
      stopped = true
      window.clearInterval(interval)
    }
  }, [stream, inferenceActive, token, canManageInference, canRunLive, selectedCamera, selectedCameraId, selectedModules, weaponConfidence, personConfidence, loiterSeconds, refreshAlerts, refreshHealth])

  async function startBrowserCamera() {
    setCameraError("")
    setRunError("")
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError("This browser does not support camera access. Use a secure browser context or choose a compatible test video.")
      return
    }
    setBusy(true)
    try {
      const cameraStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false })
      setStream(cameraStream)
      setInferenceActive(false)
      setInferenceStatus("idle")
      setLastInferenceAt(null)
      setClip(null)
      if (clipUrl) URL.revokeObjectURL(clipUrl)
      setClipUrl("")
      setSelectedImage(null)
      setImageUrl("")
      setImageEvents([])
      setImageAnalyzed(false)
      setVideoFrames([])
      setLiveEvents([])
    } catch (error) {
      setCameraError(error instanceof Error ? error.message : "Camera access was not granted.")
    } finally {
      setBusy(false)
    }
  }

  function stopBrowserCamera() {
    stream?.getTracks().forEach((track) => track.stop())
    setStream(null)
    setInferenceActive(false)
    setInferenceStatus("idle")
    setLiveEvents([])
    setLastInferenceAt(null)
  }

  function chooseVideo(file?: File) {
    setCameraError("")
    setRunError("")
    if (file && file.size > VIDEO_UPLOAD_LIMIT) {
      setCameraError("Choose a video that is 50 MiB or smaller.")
      return
    }
    if (file?.type && !["video/mp4", "video/webm", "video/quicktime", "video/x-matroska"].includes(file.type)) {
      setCameraError("Choose an MP4, WebM, or MOV video.")
      return
    }
    if (clipUrl) URL.revokeObjectURL(clipUrl)
    stream?.getTracks().forEach((track) => track.stop())
    setSelectedImage(null)
    setImageUrl("")
    setImageEvents([])
    setImageAnalyzed(false)
    setImageError("")
    setRunWarning("")
    setStream(null)
    setClip(file ?? null)
    setClipUrl(file ? URL.createObjectURL(file) : "")
    setInferenceActive(false)
    setInferenceStatus("idle")
    setLastInferenceAt(null)
    setVideoFrames([])
    setLiveEvents([])
    setVideoSeconds(0)
  }

  function chooseImage(file?: File) {
    setCameraError("")
    setImageError("")
    setRunError("")
    setRunWarning("")
    if (!file) {
      setSelectedImage(null)
      setImageUrl("")
      setImageEvents([])
      setImageAnalyzed(false)
      setImageDimensions({ width: 0, height: 0 })
      setLastInferenceAt(null)
      return
    }

    const validationError = validateImageUpload(file)
    if (validationError) {
      setImageError(validationError)
      return
    }

    if (clipUrl) URL.revokeObjectURL(clipUrl)
    stream?.getTracks().forEach((track) => track.stop())
    setStream(null)
    setClip(null)
    setClipUrl("")
    setSelectedImage(file)
    setImageUrl(URL.createObjectURL(file))
    setImageEvents([])
    setImageAnalyzed(false)
    setImageDimensions({ width: 0, height: 0 })
    setVideoFrames([])
    setLiveEvents([])
    setInferenceActive(false)
    setInferenceStatus("idle")
    setLastInferenceAt(null)
    setVideoSeconds(0)
    setSelectedModules((current) => current.length === 0 && availableModules.weapon_detection
      ? ["weapon_detection"]
      : current)
  }

  function toggleModule(module: ModuleName) {
    setSelectedModules((current) => current.includes(module)
      ? current.filter((item) => item !== module)
      : [...current, module])
    setRunError("")
    setRunWarning("")
  }

  async function analyzeClip() {
    if (!clip || !token || !canRun) return
    setInferenceStatus("processing")
    setRunError("")
    setRunWarning("")
    setLiveEvents([])
    setVideoFrames([])
    setBusy(true)
    try {
      const result = await detectVideo(clip, selectedCameraId || null, selectedModules, {
        weapon: weaponConfidence,
        person: personConfidence,
        loiter_seconds: loiterSeconds,
      }, token)
      setVideoFrames(result.frames)
      setLiveEvents(result.events)
      setInferenceStatus("running")
      setLastInferenceAt(Date.now())
      setRunWarning(result.warnings.join(" "))
      void refreshAlerts()
      void refreshHealth()
    } catch (error) {
      setRunError(describeError(error))
      setInferenceStatus(error instanceof AiApiError && (error.status === 503 || error.status === 409) ? "unavailable" : "error")
    } finally {
      setBusy(false)
    }
  }

  async function analyzeImage() {
    if (!selectedImage || !token || !canRunImage || busy) return
    const controller = new AbortController()
    const timeoutId = window.setTimeout(() => controller.abort(), IMAGE_ANALYSIS_TIMEOUT_MS)
    setImageError("")
    setImageEvents([])
    setImageAnalyzed(false)
    setLastInferenceAt(null)
    setBusy(true)
    try {
      const imageCameraId = selectedCamera?.source_type === "browser" ? selectedCameraId : ""
      const result = await detectImage(selectedImage, imageCameraId || null, selectedModules, {
        weapon: weaponConfidence,
        person: personConfidence,
        loiter_seconds: loiterSeconds,
      }, token, controller.signal)
      setImageEvents(result.events)
      setImageDimensions({ width: result.width, height: result.height })
      setImageAnalyzed(true)
      setLastInferenceAt(Date.now())
      setRunWarning(result.warnings.join(" "))
      void refreshAlerts()
      void refreshHealth()
    } catch (error) {
      setImageError(getImageAnalysisErrorMessage(error))
    } finally {
      window.clearTimeout(timeoutId)
      setBusy(false)
    }
  }

  const visibleDetections = useMemo(() => {
    if (selectedImage) return imageEvents
    if (clip) {
      const nearest = videoFrames.reduce<DetectionFrame | null>((best, frame) => {
        if (!best || Math.abs(frame.time_seconds - videoSeconds) < Math.abs(best.time_seconds - videoSeconds)) return frame
        return best
      }, null)
      return nearest && Math.abs(nearest.time_seconds - videoSeconds) <= 0.8 ? nearest.detections : []
    }
    return liveEvents
  }, [clip, imageEvents, liveEvents, selectedImage, videoFrames, videoSeconds])

  const recentForCamera = (recentAlerts ?? []).filter((alert) => !selectedCameraId || alert.camera_id === selectedCameraId).slice(0, 5)
  const modelLabel = inferenceStatus === "running" && lastInferenceAt
    ? `Last inference ${formatTime(new Date(lastInferenceAt).toISOString())}`
    : selectedModules.length > 0 && selectedModulesReady
      ? "Ready · waiting for source"
      : "Model unavailable"

  return <>
    <PageHeading eyebrow="LIVE OPERATIONS" title="Live surveillance" description="Review camera previews and run authenticated inference with configured models." action={<span className={`mode-pill surveillance-mode ${modeLabel === "LIVE" ? "mode-live" : "mode-demo"}`}><span />{loading ? "VERIFYING" : modeLabel}</span>} />
    {cameraResource.isDemo && <div className="demo-strip"><span className="demo-strip-dot" /><div><strong>DEMO MODE</strong><span>Sample records and local previews are not AI detections. No sample inference is generated.</span></div></div>}
    {!cameraResource.isDemo && <div className="integration-note">A connected preview is not LIVE until authenticated inference succeeds. RTSP/IP ingestion is not configured; those records remain inventory-only.</div>}
    {cameraError && <Alert variant="destructive" className="mb-4"><CircleAlert /><AlertTitle>Source unavailable</AlertTitle><AlertDescription>{cameraError}</AlertDescription></Alert>}
    {imageError && <Alert variant="destructive" className="mb-4"><CircleAlert /><AlertTitle>Image upload or analysis failed</AlertTitle><AlertDescription>{imageError}</AlertDescription></Alert>}
    {runError && <Alert variant="destructive" className="mb-4"><CircleAlert /><AlertTitle>Inference unavailable</AlertTitle><AlertDescription>{runError}</AlertDescription></Alert>}
    {runWarning && <Alert className="mb-4"><CircleAlert /><AlertTitle>Review note</AlertTitle><AlertDescription>{runWarning}</AlertDescription></Alert>}

    <section className="surveillance-grid">
      <Card className="video-card">
        <CardHeader className="chart-heading">
          <div><p className="card-overline">{selectedImage ? "IMAGE UPLOAD" : stream ? "BROWSER CAMERA" : clip ? "PRERECORDED SOURCE" : "LOCAL PREVIEW"}</p><CardTitle>{selectedImage?.name ?? (stream ? "Browser camera" : clip?.name ?? "No source selected")}</CardTitle></div>
          <StatusBadge value={selectedImage ? imageAnalyzed ? "image analyzed" : "image selected" : stream ? inferenceStatus === "running" ? "inference active" : "preview only" : clip ? "prerecorded" : "offline"} sample={Boolean(clip)} />
        </CardHeader>
        <CardContent className="video-content">
          {selectedImage && imageUrl ? <div className="image-preview-stage" style={imageDimensions.width > 0 ? { aspectRatio: `${imageDimensions.width} / ${imageDimensions.height}` } : undefined}>
            <img
              src={imageUrl}
              alt={`Preview of ${selectedImage.name}`}
              className="image-preview"
              onLoad={(event) => setImageDimensions({ width: event.currentTarget.naturalWidth, height: event.currentTarget.naturalHeight })}
            />
            <DetectionOverlay width={imageDimensions.width} height={imageDimensions.height} detections={imageEvents} />
          </div> : stream || clipUrl ? <div className="video-stage" style={videoDimensions.width > 0 ? { aspectRatio: `${videoDimensions.width} / ${videoDimensions.height}` } : undefined}>
            <video
              ref={videoRef}
              src={stream ? undefined : clipUrl || undefined}
              autoPlay={Boolean(stream)}
              muted
              loop={Boolean(stream)}
              controls={Boolean(clip)}
              playsInline
              className="preview-video"
              aria-label={stream ? "Local browser camera preview" : `Uploaded test video ${clip?.name ?? ""}`}
              onLoadedMetadata={(event) => setVideoDimensions({ width: event.currentTarget.videoWidth, height: event.currentTarget.videoHeight })}
              onTimeUpdate={(event) => setVideoSeconds(event.currentTarget.currentTime)}
            />
            <DetectionOverlay width={videoDimensions.width} height={videoDimensions.height} detections={visibleDetections} />
          </div> : <div className="video-empty"><div className="video-radar"><span /><span /><span /><Radio /></div><strong>Choose a source to begin</strong><p>No source is active. Camera permission is requested only after you select Start browser camera.</p></div>}
          <div className="video-controls">
            <Button onClick={stream ? stopBrowserCamera : () => void startBrowserCamera()} disabled={busy} variant={stream ? "destructive" : "default"}>
              {busy && !clip ? <LoaderCircle className="spin-icon" data-icon="inline-start" /> : stream ? <WifiOff data-icon="inline-start" /> : <Video data-icon="inline-start" />}
              {busy && !clip ? " Requesting access" : stream ? " Stop camera" : " Start browser camera"}
            </Button>
            <label className="button button-outline file-button"><Upload data-icon="inline-start" /> Choose test video<input type="file" accept="video/mp4,video/webm,video/quicktime,video/x-matroska" onChange={(event) => chooseVideo(event.target.files?.[0])} /></label>
            {stream && <Button variant={inferenceActive ? "destructive" : "outline"} disabled={!inferenceActive && (!canRunLive || busy)} onClick={() => {
              setRunError("")
              setRunWarning("")
              if (inferenceActive) {
                setInferenceActive(false)
                setInferenceStatus("idle")
              } else {
                setInferenceStatus("starting")
                setInferenceActive(true)
              }
            }}>{inferenceActive ? "Stop inference" : <><Play data-icon="inline-start" />Start inference</>}</Button>}
            {clip && <Button onClick={() => void analyzeClip()} disabled={!canRun || busy}>{busy ? <LoaderCircle className="spin-icon" data-icon="inline-start" /> : <Activity data-icon="inline-start" />}{busy ? " Analyzing clip" : " Analyze clip"}</Button>}
            {clip && <Button variant="ghost" onClick={() => chooseVideo()}>Clear clip</Button>}
          </div>
          <div
            className={`image-upload-panel${imageDragActive ? " image-drop-active" : ""}`}
            onDragOver={(event) => {
              event.preventDefault()
              if (!busy) setImageDragActive(true)
            }}
            onDragLeave={(event) => {
              if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setImageDragActive(false)
            }}
            onDrop={(event) => {
              event.preventDefault()
              setImageDragActive(false)
              if (!busy) chooseImage(event.dataTransfer.files[0])
            }}
          >
            <label className="image-dropzone" htmlFor="surveillance-image-upload">
              <ImageIcon />
              <span><strong>Image Upload</strong> · drop a JPG, JPEG, or PNG here, or browse (max 50 MiB)</span>
              <input
                id="surveillance-image-upload"
                type="file"
                accept=".jpg,.jpeg,.png,image/jpeg,image/png"
                disabled={busy}
                onChange={(event) => {
                  const file = event.currentTarget.files?.[0]
                  if (file) chooseImage(file)
                  event.currentTarget.value = ""
                }}
              />
            </label>
            {selectedImage && <>
              <Button onClick={() => void analyzeImage()} disabled={!canRunImage || busy}>
                {busy ? <LoaderCircle className="spin-icon" data-icon="inline-start" /> : <Activity data-icon="inline-start" />}
                {busy ? " Analyzing image" : " Analyze Image"}
              </Button>
              <Button variant="ghost" onClick={() => chooseImage()} disabled={busy}>Clear image</Button>
            </>}
          </div>
          {selectedImage && !imageAnalyzed && !canRunImage && imageAnalysisBlockReason && <p className="surveillance-notice" role="status"><CircleAlert /> {imageAnalysisBlockReason}</p>}
          {stream && !inferenceActive && liveInferenceBlockReason && <p className="surveillance-notice" role="status"><CircleAlert /> {liveInferenceBlockReason}</p>}
          {modelUnavailable && <p className="surveillance-notice"><WifiOff /> Required backend or model weights are unavailable. No detection results will be invented.</p>}
          {stream && selectedCameraId && selectedCamera?.source_type !== "browser" && <p className="surveillance-notice"><CircleAlert /> Browser frames will not be attributed to this non-browser inventory camera. Weapon inference can run without a camera record; zone detection requires a browser-source camera and active polygon zone.</p>}
          {(visibleDetections.length > 0 || lastInferenceAt !== null) && <div className="frame-detection-results" aria-live="polite"><p className="card-overline">{selectedImage ? "IMAGE MODEL OUTPUT" : "CURRENT MODEL OUTPUT"}</p>{visibleDetections.length > 0 ? <ul>{visibleDetections.map((detection, index) => <li key={`${detection.timestamp}-${detection.category}-${index}`}><strong>{detection.category.replace("weapon:", "")}</strong><span>{(detection.confidence * 100).toFixed(0)}% confidence{detection.zone_name ? ` · ${detection.zone_name}` : ""}{detection.tracking_id ? ` · temporary ${detection.tracking_id}` : ""}</span></li>)}</ul> : <p>{selectedImage ? getEmptyImageDetectionsMessage(imageEvents) : "No threshold-matched detections in this frame. This is not a safety determination."}</p>}</div>}
        </CardContent>
      </Card>

      <div className="surveillance-side">
        <Card className="source-card">
          <CardHeader className="chart-heading"><div><p className="card-overline">REGISTERED SOURCES</p><CardTitle>Camera inventory</CardTitle></div><Link className={buttonVariants({ variant: "ghost", size: "sm" })} to="/cameras">Manage</Link></CardHeader>
          <CardContent className="source-list">
            <label className="camera-select-label" htmlFor="surveillance-camera">Detection camera</label>
            <select id="surveillance-camera" className="camera-select" value={selectedCameraId} onChange={(event) => setSelectedCameraId(event.target.value)} disabled={cameras.length === 0}>
              <option value="">No registered camera</option>
              {cameras.map((camera) => <option key={camera.id} value={camera.id}>{camera.name} · {camera.location}</option>)}
            </select>
            {cameras.map((camera) => <div className="source-row" key={camera.id}><span className="source-icon"><Camera /></span><div className="source-copy"><strong>{camera.name}</strong><span>{camera.location} · {camera.source_type.toUpperCase()}</span></div><StatusBadge value={camera.status} sample={camera.is_demo || cameraResource.isDemo} /></div>)}
            {cameras.length === 0 && <div className="empty-state compact-empty">No cameras registered.</div>}
            {cameraApiError && <p className="source-error" role="status">Backend inventory unavailable; showing the existing camera list.</p>}
            {cameraResource.error && <p className="source-error" role="status">{cameraResource.error.message}</p>}
            <div className="source-note"><WifiOff /> <span>Browser preview captures this device only. Selecting an inventory record links events to its existing camera row; RTSP/IP transport remains unavailable.</span></div>
          </CardContent>
        </Card>

        <Card className="model-mini-card">
          <CardHeader className="chart-heading"><div><p className="card-overline">INFERENCE STATUS</p><CardTitle>Backend and models</CardTitle></div><StatusBadge value={online ? "backend online" : "offline"} /></CardHeader>
          <CardContent className="model-mini-content">
            <div className="model-mini-row"><span><ShieldCheck />Weapon detection</span><StatusBadge value={weaponStatus?.status ?? "unavailable"} /></div>
            <div className="model-mini-row"><span><ShieldCheck />Person / zone detection</span><StatusBadge value={personStatus?.status ?? "unavailable"} /></div>
            <p className="model-mini-note">{modelLabel}</p>
            <Link className={buttonVariants({ variant: "outline", size: "sm" })} to="/model-status">View model status</Link>
          </CardContent>
        </Card>

        <Card className="source-card">
          <CardHeader className="chart-heading"><div><p className="card-overline">RECENT REVIEW QUEUE</p><CardTitle>Camera alerts</CardTitle></div><Link className={buttonVariants({ variant: "ghost", size: "sm" })} to="/alerts">Open alerts</Link></CardHeader>
          <CardContent className="recent-alert-list">
            {!token && <p className="zone-help">Sign in to load authenticated alerts.</p>}
            {alertApiError && <p className="source-error" role="status">{alertApiError.message}</p>}
            {token && recentForCamera.length === 0 && !alertApiError && <p className="zone-help">No recent alerts for this camera.</p>}
            {recentForCamera.map((alert) => <div className="recent-alert-row" key={alert.id}><span className={`severity-marker severity-${alert.severity}`} /><span><strong>{alert.title}</strong><small>{alert.category} · {formatTime(alert.detected_at)}</small></span><StatusBadge value={alert.status} /></div>)}
            {token && <p className="review-note"><CircleAlert /> Every detection is a potential threat for human review, not an automated conclusion.</p>}
          </CardContent>
        </Card>
      </div>
    </section>

    <section className="surveillance-lower-grid">
      <Card className="detection-controls-card">
        <CardHeader className="chart-heading"><div><p className="card-overline">AUTHORIZED INFERENCE</p><CardTitle>Detection modules</CardTitle></div><StatusBadge value={selectedModulesReady ? "ready" : "model unavailable"} /></CardHeader>
        <CardContent className="detection-controls-content">
          <FieldSet className="module-picker" disabled={!canManageInference}>
            <FieldLegend>Select modules</FieldLegend>
            <FieldGroup className="module-options">
              {([
                ["weapon_detection", "Weapon objects", weaponStatus],
                ["intrusion", "Restricted-zone entry", personStatus],
                ["loitering", "Loitering in a zone", personStatus],
              ] as const).map(([module, label, status]) => {
                const ready = moduleReady(module)
                const inputId = `module-${module}`
                const detail = status?.status === "ready"
                  ? status.supported_classes.join(", ") || status.model_name || "Model loaded"
                  : status?.error ?? "Backend or compatible weights unavailable"
                return <Field orientation="horizontal" className={`module-option ${ready ? "" : "module-unavailable"}`} key={module}>
                  <input id={inputId} type="checkbox" checked={selectedModules.includes(module)} disabled={!ready && !selectedModules.includes(module)} onChange={() => toggleModule(module)} />
                  <FieldContent><FieldLabel htmlFor={inputId}><strong>{label}</strong></FieldLabel><FieldDescription>{!ready && status?.status === "ready" && (module === "intrusion" || module === "loitering") ? "Select a camera with an active polygon zone." : detail}</FieldDescription></FieldContent>
                  <StatusBadge value={ready ? "ready" : "unavailable"} />
                </Field>
              })}
            </FieldGroup>
          </FieldSet>
          <FieldGroup className="threshold-grid">
            <Field><FieldLabel htmlFor="weapon-confidence">Weapon confidence</FieldLabel><Input id="weapon-confidence" type="number" min={CONFIDENCE_MIN} max={CONFIDENCE_MAX} step={CONFIDENCE_STEP} value={weaponConfidence} onChange={(event) => setWeaponConfidence(Math.min(CONFIDENCE_MAX, Math.max(CONFIDENCE_MIN, Number(event.target.value) || 0.65)))} /></Field>
            <Field><FieldLabel htmlFor="person-confidence">Person confidence</FieldLabel><Input id="person-confidence" type="number" min={CONFIDENCE_MIN} max={CONFIDENCE_MAX} step={CONFIDENCE_STEP} value={personConfidence} onChange={(event) => setPersonConfidence(Math.min(CONFIDENCE_MAX, Math.max(CONFIDENCE_MIN, Number(event.target.value) || 0.6)))} /></Field>
            <Field><FieldLabel htmlFor="loiter-seconds">Loiter duration (seconds)</FieldLabel><Input id="loiter-seconds" type="number" min={1} max={3600} step={1} value={loiterSeconds} onChange={(event) => setLoiterSeconds(Math.min(3600, Math.max(1, Number(event.target.value) || 20)))} /></Field>
          </FieldGroup>

          <p className="surveillance-notice"><Clock3 /> Tracking IDs are temporary session/clip-local labels, not verified identities. Loitering requires consecutive webcam frames or an uploaded clip. Facial-expression estimates are disabled and never generate alerts.</p>
          {inferenceStatus === "starting" && <p className="run-status" role="status"><LoaderCircle className="spin-icon" /> Waiting for the first successful frame inference.</p>}
          {inferenceStatus === "running" && lastInferenceAt && <p className="run-status" role="status"><CircleCheck /> Last successful inference {formatTime(new Date(lastInferenceAt).toISOString())}</p>}
        </CardContent>
      </Card>
      <ZoneManager cameraId={selectedCameraId} accessToken={token} role={role} />
    </section>
  </>
}
