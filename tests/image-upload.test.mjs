import assert from "node:assert/strict"
import test from "node:test"

import {
  getEmptyImageDetectionsMessage,
  getImageAnalysisErrorMessage,
  IMAGE_UPLOAD_LIMIT,
  validateImageUpload,
} from "../src/lib/image-upload.js"

test("accepts JPG, JPEG, and PNG images with matching MIME types", () => {
  assert.equal(validateImageUpload({ name: "knife.jpg", type: "image/jpeg", size: 1024 }), null)
  assert.equal(validateImageUpload({ name: "scene.jpeg", type: "image/jpeg", size: 1024 }), null)
  assert.equal(validateImageUpload({ name: "scene.png", type: "image/png", size: 1024 }), null)
})

test("rejects unsupported, mismatched, empty, and oversized image files", () => {
  assert.match(validateImageUpload({ name: "scene.webp", type: "image/webp", size: 1024 }), /JPG, JPEG, or PNG/)
  assert.match(validateImageUpload({ name: "scene.jpg", type: "image/png", size: 1024 }), /JPG, JPEG, or PNG/)
  assert.match(validateImageUpload({ name: "scene.png", type: "image/png", size: 0 }), /empty or unreadable/)
  assert.equal(validateImageUpload({ name: "scene.png", type: "image/png", size: IMAGE_UPLOAD_LIMIT + 1 }), "Choose an image that is 50 MiB or smaller.")
})

test("reports an explicit message when image analysis returns no detections", () => {
  assert.match(getEmptyImageDetectionsMessage([]), /No threshold-matched detections/)
  assert.equal(getEmptyImageDetectionsMessage([{ category: "weapon:knife" }]), null)
})

test("provides useful timeout, backend, and network error messages", () => {
  assert.match(getImageAnalysisErrorMessage({ name: "AbortError" }), /timed out/)
  assert.equal(
    getImageAnalysisErrorMessage({ status: 503, message: "Weapon model unavailable." }),
    "Backend request failed (503): Weapon model unavailable.",
  )
  assert.match(getImageAnalysisErrorMessage(new TypeError("fetch failed")), /Could not reach the inference backend/)
})
