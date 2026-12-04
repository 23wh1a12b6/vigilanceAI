export const IMAGE_UPLOAD_LIMIT = 50 * 1024 * 1024

const IMAGE_TYPES = new Map([
  [".jpg", "image/jpeg"],
  [".jpeg", "image/jpeg"],
  [".png", "image/png"],
])

export function validateImageUpload(file) {
  if (!file) return "Choose a JPG, JPEG, or PNG image."
  const extension = file.name?.slice(file.name.lastIndexOf(".")).toLowerCase()
  const expectedType = IMAGE_TYPES.get(extension)
  if (!expectedType || (file.type && file.type.toLowerCase() !== expectedType)) {
    return "Choose a JPG, JPEG, or PNG image."
  }
  if (!Number.isFinite(file.size) || file.size <= 0) return "The selected image is empty or unreadable."
  if (file.size > IMAGE_UPLOAD_LIMIT) return "Choose an image that is 50 MiB or smaller."
  return null
}

export function getImageAnalysisErrorMessage(error) {
  if (error?.name === "AbortError") {
    return "Image analysis timed out. Try a smaller image or check the backend, then retry."
  }
  if (typeof error?.status === "number") {
    return `Backend request failed (${error.status}): ${error.message}`
  }
  if (error instanceof TypeError) {
    return "Could not reach the inference backend. Check your connection and try again."
  }
  return error instanceof Error ? error.message : "Image analysis could not be completed."
}

export function getEmptyImageDetectionsMessage(detections) {
  return detections.length === 0
    ? "No threshold-matched detections in this image. This is not a safety determination."
    : null
}
