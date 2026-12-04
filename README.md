# VigilanceAI FastAPI inference service

This directory is a separate Python service for the existing React/Supabase application. It does not replace the frontend, alter the Supabase schema, or run automatically in the web preview. The API reports its real model readiness; inference endpoints return `503` when required model weights are missing or incompatible.

## Runtime and dependencies

Use Python 3.11–3.13 in a dedicated service/container. The pinned requirements include ONNX Runtime for safe graph-based inference without loading downloaded PyTorch pickle checkpoints. From this directory, install the pinned dependencies and start the API:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

The backend loads `backend/.env` from the configuration file's location, regardless of the process working directory. Existing process environment variables take precedence. Restart the backend after changing `.env`; keep it out of source control. Set the same variables in the backend deployment environment. During Vite development, the frontend defaults to `http://localhost:8000` when `VITE_AI_BACKEND_URL` is unset. For a different local port or any deployment, set `VITE_AI_BACKEND_URL` to the API origin and rebuild/redeploy the frontend. Configure `CORS_ORIGINS` with the exact local, preview, and production browser origins—never `*`.

## Required server configuration

- `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` (or legacy `SUPABASE_ANON_KEY` / `SUPABASE_KEY`), and server-only `SUPABASE_SERVICE_ROLE_KEY`. The backend validates each bearer token through Supabase Auth, reads the trusted `profiles.role` using the service key, and then enforces the existing RLS-equivalent roles. Never expose the service key to the browser or commit it.
- `CORS_ORIGINS`: comma-separated exact origins.
- Optional `SUPABASE_EVIDENCE_BUCKET`: an already-created **private** Supabase Storage bucket. If unset or unavailable, alert/detection metadata contains no evidence reference and the API returns a warning; uploaded source files are not retained. Private evidence is referenced by bucket/path; alert details and short-lived signed URLs are limited to administrators and security officers.

The service uses the existing `cameras`, `restricted_zones`, `detection_events`, `alerts`, and `profiles` tables. It makes no DDL changes. Detection/alert writes are available to `administrator` and `security_officer`; zone reads are available to those roles, while zone creation/deletion is administrator-only to match the live RLS policies. Camera/alert reads require a valid Supabase account. The client cannot submit detection results or trusted confidence values—the backend creates them only from model inference.

## Model setup and limits

The CamThink `gun-knife-yolo11n` page declares MIT and documents YOLO11n, 640x640 input, and `gun`/`knife` classes: [CamThink model page](https://www.camthink.ai/developer-center/models/gun-knife-yolo11n/). The exact ONNX artifact's embedded metadata instead declares AGPL-3.0 and identifies an Ultralytics export. The backend pins its digest for integrity only; that is not a rights determination. **This artifact is hard-disabled: no environment variable can re-enable it. Do not distribute it or deploy weapon inference.**

The backend automatically selects `MODELS_DIR/weapon/best.pt` (default: `backend/models/weapon/best.pt`) when present; `WEAPON_MODEL_PATH` overrides that location. The local VigilanceAI checkpoint was inspected and reports Ultralytics `DetectionModel`, task `detect`, classes `handgun`, `knife`, and `rifle`, training image size 320, Ultralytics checkpoint version 8.3.12, and an AGPL-3.0 checkpoint license field. The previous project's training files do not establish the handgun/rifle dataset source or license; its separate Kaggle knife data is CC BY-NC-SA 4.0. Health reports this provenance limitation. Verify rights for the weights and training data before deployment. The runtime validates detection task, firearm and knife class labels, and a real startup forward pass; inference uses the checkpoint's recorded image size. `/health` runtime readiness and blank-frame inference do not establish detection accuracy. Human review is required; a predicted object class does not establish intent or guarantee a threat.

The configured user checkpoint is loaded using the existing Ultralytics interface. The CamThink ONNX artifact remains hard-disabled due to conflicting license declarations and is never substituted for a configured checkpoint. Compatible ONNX models may use the existing ONNX decoder.

When `PERSON_MODEL_PATH` is unset, the service uses the official [Ultralytics YOLO11n COCO checkpoint](https://github.com/ultralytics/assets/releases/tag/v8.3.0) from the pinned v8.3.0 assets release. It is cached at `MODELS_DIR/yolo11n.pt` (default: `backend/models/yolo11n.pt`), checked against a pinned size and SHA-256, and is not downloaded again when the cache is valid. Its upstream license is AGPL-3.0; confirm the license obligations for your deployment. COCO includes the `person` class (class 0) and `knife` (class 43), but it was not trained as a weapon detector; the runtime exposes only `person` from this checkpoint for person/zone/loitering use. No general COCO checkpoint is enabled for weapon detection. Use `PERSON_MODEL_PATH` to select a separately verified compatible checkpoint instead. If download, integrity checks, initialization, or the real startup inference test fails, health reports an error and inference returns `503`; no demo detections are fabricated.

Model initialization starts in a background thread so `/health` remains responsive and reports `loading` until each model has loaded, exposed the required class, and passed an actual blank-frame inference smoke test. This test proves that preprocessing and forward inference execute; it does not prove detection accuracy. For person-detection quality, evaluate on authorized representative data.

Restricted zones store normalized polygon points (`x` and `y` from 0 to 1) in the existing `restricted_zones.configuration` JSONB field. Zone-based inference requires a selected registered camera with at least one active polygon. Tracking IDs are temporary process-local association labels, not identities; video IDs are clip-local and webcam IDs expire after five minutes without inference. Loitering duration is configurable; the default is 20 seconds. Duplicate alerts are suppressed per worker process for the configured cooldown. Live webcam tracker state is in-memory, scoped to the authenticated user and camera, and expires after five minutes idle. Multi-instance production deployments should move cooldown/tracking state to a shared store before scaling horizontally.

Facial-expression analysis is disabled and never creates an alert or infers intent. The existing staff table has no secret badge credential or verification device, so badge/identity checks report unavailable rather than treating a staff ID as proof. No face recognition, identity matching, biometric storage, or dangerousness inference is implemented. RTSP/IP camera transport is not yet implemented; those sources are listed as inventory records only. Browser camera access and uploaded clips are supported by the web client when the API and compatible model are available.

## API

- `GET /health` — public service status, model loading state, safe model identifier, source/version/license, supported classes, initialization errors, startup inference-test time, last successful request inference, and evidence-storage configuration. Absolute server paths and secrets are not returned.
- `GET /cameras` — authenticated registered camera inventory.
- `POST /detect/image` — multipart image (`file`), optional registered `camera_id`, JSON `modules`, and JSON `thresholds` form fields. Requires administrator/security officer.
- `POST /detect/video` — same fields with a supported video. Defaults: 50 MiB upload, 120 seconds maximum, 2 sampled frames/second, and 480 sampled frames maximum. Each response includes timestamped bounding boxes and labels for client overlays.
- `GET /alerts?camera_id=&status=&limit=` — authenticated alert records.
- `GET /alerts/{alert_id}` — administrator/security-officer alert details plus linked detection metadata and a short-lived signed evidence URL when evidence exists.
- `GET /zones?camera_id=` / `POST /zones` / `DELETE /zones/{zone_id}` — restricted-zone workflows, matching the existing roles.
- `POST /staff/verify-badge` — administrator/security-officer-only optional verification interface. It returns `verification_unavailable` until a secure badge credential or device is provisioned; a staff ID alone is not accepted as proof.

Supported `modules` are `weapon_detection`, `intrusion`, and `loitering`. Threshold JSON can contain `weapon` (0.05–0.99), `person` (0.05–0.99), and `loiter_seconds` (1–3600). All alerts are potential threats requiring human review, not conclusions about a person.

## Evaluation on authorized data

No representative authorized dataset is bundled. **Recommended public source: [Open Images V7](https://storage.googleapis.com/openimages/web/index.html)**, using its held-out validation/test box annotations and non-weapon object boxes. The box taxonomy includes weapon-related classes such as Handgun, Knife, Rifle, Shotgun, Dagger, and Sword; group labels to `gun`/`knife` only according to the documented evaluation protocol. Use human-verified negative image labels when selecting weapon-negative frames. Open Images annotations are CC BY 4.0; its maintainers warn that image licenses must be checked per image, so filter out any image whose license/attribution cannot be verified before downloading or using it. Open Images is a candidate source, not an already approved or evaluated dataset. Do not run evaluation on footage you are not authorized to process.

Use a held-out, representative dataset with both weapon-positive and weapon-negative images, annotated non-weapon objects, and an annotation file for every image (use an empty `.txt` for images with no objects). `classes.txt` lists one class name per line; labels use standard normalized YOLO rows: `class_index x_center y_center width height`.

The evaluator invokes the same `evaluate_frame` detection pipeline used by `/detect/image`, and does not write alerts or upload samples. Defaults require at least 25 positive and 25 negative images. Object precision/recall and object false-negative rate use class-aware greedy IoU matching; false-positive and false-negative rates are also reported per frame. Confidence defaults to 0.65 and IoU to 0.50. Report metrics are specific to the provided dataset and thresholds; review the class breakdown and dataset protocol before use.

```bash
python scripts/evaluate_weapon_dataset.py \\
  --images /path/to/authorized/images \\
  --labels /path/to/authorized/labels \\
  --classes /path/to/authorized/classes.txt \\
  --model /path/to/authorized/model.onnx \\
  --authorized-for-evaluation \\
  --output /path/to/private/evaluation-report.json
```

## Regression tests

The tests cover download integrity, fail-closed licensing, ONNX letterboxing/output decoding, and detection rules. They do not need a test dataset, model weights, or network access:

```bash
python -m unittest discover -s tests
python -m compileall -q app scripts tests
```
