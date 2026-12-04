export const IMAGE_UPLOAD_LIMIT: number

export function validateImageUpload(file: File | null | undefined): string | null

export function getImageAnalysisErrorMessage(error: unknown): string

export function getEmptyImageDetectionsMessage(detections: readonly unknown[]): string | null
