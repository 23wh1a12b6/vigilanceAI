from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from app.config import get_settings
from app.services.detection_rules import canonical_weapon_label
from app.services.model_download import (
    MODEL_CLASSES,
    MODEL_FILENAME,
    MODEL_INPUT_SIZE,
    MODEL_ARTIFACT_LICENSE,
    MODEL_LICENSE,
    MODEL_OUTPUT_SHAPE,
    MODEL_PAGE_LICENSE,
    MODEL_SHA256,
    MODEL_SOURCE_URL,
    MODEL_VERSION,
    PERSON_MODEL_FILENAME,
    PERSON_MODEL_LICENSE,
    PERSON_MODEL_SHA256,
    PERSON_MODEL_SOURCE_URL,
    PERSON_MODEL_VERSION,
    ModelDownloadError,
    ensure_person_model,
)
from app.services.onnx_detection_model import OnnxDetectionModel
from app.services.paddle_rtdetr_onnx_model import PaddleRtdetrOnnxModel

logger = logging.getLogger("vigilanceai.models")

try:
    from ultralytics import YOLO
except ImportError:
    YOLO = None


class ModelUnavailableError(Exception):
    pass


class ModelRegistry:
    def __init__(self) -> None:
        self._models: dict[str, object] = {}
        self._classes: dict[str, dict[int, str]] = {}
        self._errors: dict[str, str | None] = {}
        self._last_inference: dict[str, str | None] = {"weapon": None, "person": None}
        self._last_inference_test: dict[str, str | None] = {"weapon": None, "person": None}
        self._model_paths: dict[str, Path] = {}
        self._model_metadata: dict[str, dict] = {}
        self._status: dict[str, str] = {"weapon": "loading", "person": "loading"}
        self._lock = threading.RLock()
        self._loading_thread: threading.Thread | None = None
        self._loading_started = False

    def start_loading(self) -> None:
        with self._lock:
            if self._loading_started:
                return
            self._loading_started = True
            self._status = {"weapon": "loading", "person": "loading"}
            self._loading_thread = threading.Thread(
                target=self._load_in_background,
                name="vigilanceai-model-initialization",
                daemon=True,
            )
            thread = self._loading_thread
        thread.start()

    def _load_in_background(self) -> None:
        try:
            self.load()
        except Exception as error:
            with self._lock:
                for key in ("weapon", "person"):
                    self._status[key] = "error"
                    self._errors[key] = f"Model initialization failed ({type(error).__name__}). Check backend logs."
            logger.exception("Model initialization failed")

    def load(self) -> None:
        settings = get_settings()
        with self._lock:
            self._models.clear()
            self._classes.clear()
            self._errors.clear()
            self._model_paths.clear()
            self._model_metadata.clear()
            self._last_inference = {"weapon": None, "person": None}
            self._last_inference_test = {"weapon": None, "person": None}
            self._status = {"weapon": "loading", "person": "loading"}

        if settings.weapon_model_path:
            self._load_model(
                "weapon",
                settings.weapon_model_path,
                "Potential firearm and knife object detection",
            )
        else:
            weapon_path = Path(settings.models_dir) / MODEL_FILENAME
            metadata = {
                "model_source": MODEL_SOURCE_URL,
                "model_version": MODEL_VERSION,
                "model_license": MODEL_LICENSE,
                "model_page_license": MODEL_PAGE_LICENSE,
                "model_artifact_license": MODEL_ARTIFACT_LICENSE,
                "model_path": self._display_path(weapon_path),
                "input_size": list(MODEL_INPUT_SIZE),
                "output_shape": list(MODEL_OUTPUT_SHAPE),
                "validation_results": [f"Expected SHA-256: {MODEL_SHA256}"],
                "automatic_model": False,
            }
            self._model_paths["weapon"] = weapon_path
            self._model_metadata["weapon"] = metadata
            self._status["weapon"] = "disabled"
            self._errors["weapon"] = (
                "The bundled CamThink artifact is disabled: its source page declares MIT, but the exact ONNX "
                "artifact metadata declares AGPL-3.0. no override can enable it. Configure WEAPON_MODEL_PATH "
                "with an independently licensed, compatible model whose provenance you have verified."
            )
            metadata["validation_results"].append(
                "License conflict hard-blocked; no model download or inference was attempted."
            )
            logger.warning("Bundled weapon model is disabled; configure independently licensed weights")

        person_path_value = settings.person_model_path
        person_metadata: dict = {}
        if not person_path_value:
            default_path = Path(settings.models_dir) / PERSON_MODEL_FILENAME
            person_path_value = str(default_path)
            person_metadata = {
                "model_source": PERSON_MODEL_SOURCE_URL,
                "model_version": PERSON_MODEL_VERSION,
                "model_license": PERSON_MODEL_LICENSE,
                "model_artifact_license": PERSON_MODEL_LICENSE,
                "model_path": self._display_path(default_path),
                "model_architecture": "Ultralytics YOLO11n",
                "input_size": [640, 640],
                "output_format": "Ultralytics Results with per-box xyxy coordinates, confidence, and class ID",
                "validation_results": [f"Expected SHA-256: {PERSON_MODEL_SHA256}"],
            }
            self._model_paths["person"] = default_path
            self._model_metadata["person"] = person_metadata
            try:
                ensure_person_model(default_path)
            except ModelDownloadError as error:
                self._status["person"] = "error"
                self._errors["person"] = str(error)
                person_metadata["validation_results"].append("The official checkpoint was not loaded.")
                logger.warning("Could not provision the official person model: %s", error)
                return

        self._load_model(
            "person",
            person_path_value,
            "Person detection used for zone and loitering rules",
            metadata=person_metadata or None,
        )

    def _load_model(
        self,
        key: str,
        path_value: str,
        purpose: str,
        *,
        metadata: dict | None = None,
        validate_default_model: bool = False,
    ) -> None:
        if metadata is not None:
            self._model_metadata[key] = metadata
        model_metadata = self._model_metadata.setdefault(key, {})
        model_metadata.setdefault("purpose", purpose)
        if not path_value:
            self._status[key] = "unavailable"
            self._errors[key] = "Model weights are not configured."
            return

        path = Path(path_value).expanduser()
        if not path.is_absolute():
            path = Path(__file__).resolve().parents[2] / path
        self._model_paths[key] = path
        model_metadata.setdefault("model_path", self._display_path(path))
        if not path.is_file():
            self._status[key] = "error"
            self._errors[key] = f"The configured model weights file is unavailable: {path.name}."
            return

        try:
            if validate_default_model:
                model = OnnxDetectionModel(path)
            elif path.suffix.casefold() == ".onnx" and Path(f"{path}.json").is_file():
                model = PaddleRtdetrOnnxModel(path)
            elif YOLO is not None:
                model = YOLO(str(path))
            elif path.suffix.casefold() == ".onnx":
                model = OnnxDetectionModel(path)
            else:
                self._status[key] = "error"
                self._errors[key] = "Install the backend requirements to load PyTorch model weights."
                return

            if key == "weapon" and path.suffix.casefold() == ".pt" and getattr(model, "task", None) != "detect":
                self._status[key] = "error"
                self._errors[key] = "The configured PyTorch checkpoint is not an Ultralytics object-detection model."
                return

            input_size = self._record_ultralytics_metadata(model, model_metadata)
            names = getattr(model, "names", {})
            if isinstance(names, list):
                classes = {index: str(name) for index, name in enumerate(names)}
            elif isinstance(names, dict):
                classes = {int(index): str(name) for index, name in names.items()}
            else:
                classes = {}

            if key == "weapon":
                supported = {index: label for index, name in classes.items() if (label := canonical_weapon_label(name))}
                supported_labels = set(supported.values())
                has_firearm_class = bool(
                    supported_labels & {"gun", "firearm", "handgun", "pistol", "revolver", "rifle", "shotgun"}
                )
                has_blade_class = bool(supported_labels & {"knife", "dagger", "sword", "blade"})
                if not has_firearm_class or not has_blade_class:
                    self._status[key] = "error"
                    self._errors[key] = "The loaded model must expose both firearm and knife classes to enable weapon detection."
                    return
                if validate_default_model and classes != MODEL_CLASSES:
                    self._status[key] = "error"
                    self._errors[key] = "The downloaded model labels do not match the pinned gun/knife class contract."
                    return
            else:
                supported = {index: name for index, name in classes.items() if name.casefold().strip() == "person"}
                if not supported:
                    self._status[key] = "error"
                    self._errors[key] = "The loaded model does not expose the required person class."
                    return

            validation_results = model_metadata.setdefault("validation_results", [])
            validation_results.append("Model opened successfully and required class labels were verified.")
            if model_metadata.get("model_page_license") and model_metadata.get("model_artifact_license"):
                validation_results.append(
                    "Source-page and artifact license declarations remain in conflict; verify rights for this exact model before deployment."
                )
            if isinstance(model, OnnxDetectionModel):
                model_metadata["input_size"] = list(model.input_size)
                model_metadata["output_shape"] = list(model.output_shape)
                model_metadata["model_artifact_license"] = model.metadata.get("license", "Not declared in ONNX metadata")
                validation_results.append("ONNX tensor shapes and embedded class metadata were validated.")
                validation_results.append("Frames are letterboxed to RGB float32 [1,3,640,640] before inference.")
            if isinstance(model, PaddleRtdetrOnnxModel):
                model_metadata["model_source"] = "PaddleDetection RT-DETR"
                model_metadata["model_version"] = model.metadata.get("paddledetection_revision")
                model_metadata["model_license"] = "PaddleDetection source code: Apache-2.0"
                model_metadata["model_artifact_license"] = model.metadata.get(
                    "trained_weights_license_review",
                    "Trained-weight license review is not recorded.",
                )
                model_metadata["input_size"] = list(model.input_size)
                model_metadata["output_shape"] = list(model.output_shape)
                validation_results.append("PaddleDetection RT-DETR ONNX signature, class contract, and provenance sidecar were validated.")
                validation_results.append("An operator rights-review attestation is required; the application does not independently verify underlying licenses.")
            if validate_default_model:
                if (
                    not isinstance(model, OnnxDetectionModel)
                    or model.input_size != MODEL_INPUT_SIZE
                    or model.output_shape != MODEL_OUTPUT_SHAPE
                ):
                    self._errors[key] = "The downloaded model tensor shapes do not match the verified 640x640 detection contract."
                    return
                validation_results.append("No positive/negative detection-accuracy evaluation has been performed; class labels reflect model metadata.")

            self._smoke_test(model, input_size)
            validation_results.append("Startup inference smoke test passed on a blank frame; its output was discarded.")
            if key == "person" and model_metadata.get("model_source") == PERSON_MODEL_SOURCE_URL:
                validation_results.append("The checkpoint is trained on COCO and supports person detection; it is not a weapon detector.")

            with self._lock:
                self._classes[key] = supported
                self._last_inference_test[key] = datetime.now(UTC).isoformat()
                self._models[key] = model
                self._status[key] = "ready"
                self._errors[key] = None
            logger.info("Loaded %s model with %s compatible classes", key, len(supported))
        except Exception as error:
            with self._lock:
                self._models.pop(key, None)
                self._classes.pop(key, None)
                self._status[key] = "error"
                self._errors[key] = f"Model load or startup inference test failed ({type(error).__name__}). Check model compatibility and backend logs."
            logger.exception("Could not load or validate %s model", key)

    @staticmethod
    def _record_ultralytics_metadata(model: object, metadata: dict) -> tuple[int, int]:
        default_size = getattr(model, "input_size", (640, 640))
        checkpoint = getattr(model, "ckpt", None)
        if not isinstance(checkpoint, dict):
            height, width = default_size
            metadata.setdefault("input_size", [height, width])
            return height, width

        training_args = checkpoint.get("train_args")
        raw_size = training_args.get("imgsz", 640) if isinstance(training_args, dict) else 640
        if isinstance(raw_size, int) and raw_size > 0:
            input_size = (raw_size, raw_size)
        elif (
            isinstance(raw_size, (list, tuple))
            and len(raw_size) == 2
            and all(isinstance(value, int) and value > 0 for value in raw_size)
        ):
            input_size = (raw_size[0], raw_size[1])
        else:
            input_size = (640, 640)

        architecture = getattr(model, "model", None)
        architecture_name = type(architecture).__name__ if architecture is not None else "Unknown"
        model_config = getattr(architecture, "yaml", {})
        class_count = model_config.get("nc") if isinstance(model_config, dict) else None
        task = getattr(model, "task", None)
        checkpoint_license = checkpoint.get("license")
        framework_version = checkpoint.get("version")
        metadata.setdefault(
            "model_source",
            "Local user-provided checkpoint; original source and training-data provenance are not independently verified.",
        )
        metadata.setdefault(
            "model_version",
            f"Ultralytics {framework_version}" if framework_version else "Ultralytics version not recorded",
        )
        metadata.setdefault(
            "model_architecture",
            f"Ultralytics {architecture_name} ({task or 'task not recorded'}; {class_count or 'unknown'} classes)",
        )
        metadata.setdefault("input_size", list(input_size))
        metadata.setdefault(
            "output_format",
            "Ultralytics Results with per-box xyxy coordinates, confidence, and class ID",
        )
        if checkpoint_license:
            metadata.setdefault(
                "model_license",
                f"{checkpoint_license}; training-data rights are not verified",
            )
            metadata.setdefault("model_artifact_license", str(checkpoint_license))
        else:
            metadata.setdefault("model_license", "Checkpoint and training-data license are not verified")
            metadata.setdefault("model_artifact_license", "Not declared in checkpoint metadata")
        metadata.setdefault("validation_results", []).append(
            "Checkpoint metadata was read; training dataset source and license remain unverified."
        )
        return input_size

    @staticmethod
    def _display_path(path: Path) -> str:
        project_root = Path(__file__).resolve().parents[2]
        try:
            return path.resolve().relative_to(project_root).as_posix()
        except ValueError:
            return path.name

    def ready(self, key: str) -> bool:
        return key in self._models and bool(self._classes.get(key))

    def require(self, key: str) -> None:
        if not self.ready(key):
            if self._status.get(key) == "loading":
                raise ModelUnavailableError("The required model is still initializing.")
            raise ModelUnavailableError(self._errors.get(key) or "The required model is unavailable.")

    def infer(self, key: str, frame, confidence: float) -> list[dict]:
        self.require(key)
        model = self._models[key]
        try:
            if key == "weapon":
                height, width = frame.shape[:2]
                logger.info("Weapon inference received decoded frame width=%s height=%s", width, height)
            with self._lock:
                detections = self._predict_model(key, model, frame, confidence)
                self._last_inference[key] = datetime.now(UTC).isoformat()
            if key == "weapon":
                logger.info(
                    "Weapon inference retained %s detections at confidence threshold %.2f",
                    len(detections),
                    confidence,
                )
            logger.info(
                "Inference completed model=%s threshold=%.2f detections=%s",
                key,
                confidence,
                [
                    {"class": item["category"], "confidence": round(float(item["confidence"]), 4)}
                    for item in detections
                ],
            )
            return detections
        except ModelUnavailableError:
            raise
        except Exception as error:
            logger.exception(
                "Inference failed for %s model at confidence threshold %.2f (%s)",
                key,
                confidence,
                type(error).__name__,
            )
            raise ModelUnavailableError("Model inference failed. Check the backend logs and model compatibility.") from None

    @staticmethod
    def _smoke_test(model: object, input_size: tuple[int, int]) -> None:
        height, width = input_size
        frame = np.zeros((height, width, 3), dtype=np.uint8)
        if isinstance(model, (OnnxDetectionModel, PaddleRtdetrOnnxModel)):
            model.predict(frame, 1.0)
        else:
            image_size: int | tuple[int, int] = height if height == width else input_size
            model.predict(source=frame, conf=1.0, imgsz=image_size, verbose=False)

    def _predict_model(self, key: str, model: object, frame, confidence: float) -> list[dict]:
        if isinstance(model, (OnnxDetectionModel, PaddleRtdetrOnnxModel)):
            return [
                detection
                for detection in model.predict(frame, confidence)
                if detection["category"] in self._classes.get(key, {}).values()
            ]
        input_size = self._model_metadata.get(key, {}).get("input_size", [640, 640])
        height, width = input_size
        image_size: int | tuple[int, int] = height if height == width else (height, width)
        candidate_confidence = 0.0 if key == "weapon" else confidence
        results = model.predict(source=frame, conf=candidate_confidence, imgsz=image_size, verbose=False)
        detections: list[dict] = []
        for result in results:
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue
            for box in boxes:
                class_index = int(box.cls.item())
                label = self._classes.get(key, {}).get(class_index)
                score = float(box.conf.item())
                if key == "weapon":
                    names = getattr(model, "names", {})
                    if isinstance(names, dict):
                        raw_label = names.get(class_index)
                    elif isinstance(names, list) and class_index < len(names):
                        raw_label = names[class_index]
                    else:
                        raw_label = None
                    logger.info(
                        "Weapon raw candidate class_id=%s class_label=%s confidence=%.4f",
                        class_index,
                        label or raw_label,
                        score,
                    )
                if label is None or score < confidence:
                    continue
                coordinates = [float(value) for value in box.xyxy[0].tolist()]
                detections.append({
                    "category": label,
                    "confidence": score,
                    "bbox": coordinates,
                })
        return detections

    def health(self) -> dict[str, dict]:
        settings = get_settings()
        specs = {
            "weapon_detection": ("weapon", "Potential firearm and knife object detection", settings.default_weapon_confidence),
            "person_detection": ("person", "Person detection used for restricted-zone and loitering rules", settings.default_person_confidence),
        }
        output: dict[str, dict] = {}
        with self._lock:
            for public_name, (key, purpose, confidence) in specs.items():
                classes = self._classes.get(key, {})
                loaded = self.ready(key)
                output[public_name] = {
                    "purpose": self._model_metadata.get(key, {}).get("purpose", purpose),
                    "status": "ready" if loaded else self._status.get(key, "unavailable"),
                    "model_name": self._model_paths[key].name if key in self._model_paths else None,
                    "model_loaded": loaded,
                    "supported_classes": sorted(set(classes.values())),
                    "confidence_threshold": confidence,
                    "last_successful_inference": self._last_inference.get(key),
                    "last_successful_inference_test": self._last_inference_test.get(key),
                    "model_source": self._model_metadata.get(key, {}).get("model_source"),
                    "model_version": self._model_metadata.get(key, {}).get("model_version"),
                    "model_license": self._model_metadata.get(key, {}).get("model_license"),
                    "model_page_license": self._model_metadata.get(key, {}).get("model_page_license"),
                    "model_artifact_license": self._model_metadata.get(key, {}).get("model_artifact_license"),
                    "model_path": self._model_metadata.get(key, {}).get("model_path"),
                    "model_architecture": self._model_metadata.get(key, {}).get("model_architecture"),
                    "input_size": self._model_metadata.get(key, {}).get("input_size"),
                    "output_shape": self._model_metadata.get(key, {}).get("output_shape"),
                    "output_format": self._model_metadata.get(key, {}).get("output_format"),
                    "validation_results": self._model_metadata.get(key, {}).get("validation_results", []),
                    "error": self._errors.get(key),
                }
        output["facial_expression"] = {
            "purpose": "Optional facial-expression estimates; not a safety signal",
            "status": "disabled",
            "model_name": None,
            "model_loaded": False,
            "supported_classes": [],
            "confidence_threshold": None,
            "last_successful_inference": None,
            "last_successful_inference_test": None,
            "error": "Disabled by default. Expressions never create alerts or imply intent.",
        }
        output["staff_verification"] = {
            "purpose": "Optional badge verification against the staff registry",
            "status": "unavailable",
            "model_name": None,
            "model_loaded": False,
            "supported_classes": [],
            "confidence_threshold": None,
            "last_successful_inference": None,
            "last_successful_inference_test": None,
            "error": "A secure badge credential or verification device is not configured.",
        }
        return output


_registry = ModelRegistry()


def get_model_registry() -> ModelRegistry:
    return _registry
