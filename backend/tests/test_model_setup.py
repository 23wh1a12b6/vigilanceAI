from __future__ import annotations

import hashlib
import os
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from app.config import get_settings
from app.schemas.detection import DetectionOutput, Thresholds
from app.services import model_download
from app.services.detection_engine import evaluate_frame
from app.services.model_registry import ModelRegistry
from app.services.onnx_detection_model import OnnxDetectionModel
from app.services.model_download import ModelDownloadError, ensure_weapon_model, model_file_is_valid
from scripts.evaluate_weapon_dataset import match_objects


class FakeResponse:
    status = 200

    def __init__(self, body: bytes) -> None:
        self.body = body
        self.headers = {"Content-Length": str(len(body))}

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_args) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        chunk, self.body = self.body[:size], self.body[size:]
        return chunk


class OnnxInferenceContractTests(unittest.TestCase):
    def test_preprocessing_matches_rgb_float_letterbox_contract(self) -> None:
        model = object.__new__(OnnxDetectionModel)
        model.input_size = (640, 640)
        frame = np.full((360, 640, 3), [10, 20, 30], dtype=np.uint8)

        tensor, scale, pad_left, pad_top = model._preprocess(frame)

        self.assertEqual(tensor.shape, (1, 3, 640, 640))
        self.assertEqual(tensor.dtype, np.float32)
        self.assertEqual((scale, pad_left, pad_top), (1.0, 0, 140))
        np.testing.assert_allclose(tensor[0, :, 0, 0], [114 / 255, 114 / 255, 114 / 255])
        np.testing.assert_allclose(tensor[0, :, 140, 0], [30 / 255, 20 / 255, 10 / 255])

    def test_yolo_output_decodes_labels_boxes_and_class_aware_nms(self) -> None:
        output = np.zeros((1, 6, 8400), dtype=np.float32)
        output[0, :, 0] = [320, 320, 100, 100, 0.90, 0.05]
        output[0, :, 1] = [321, 320, 100, 100, 0.80, 0.05]
        output[0, :, 2] = [320, 320, 100, 100, 0.01, 0.95]

        class FakeSession:
            def run(self, _output_names, _inputs):
                return [output]

        model = object.__new__(OnnxDetectionModel)
        model.session = FakeSession()
        model.names = {0: "gun", 1: "knife"}
        model.input_name = "images"
        model.output_name = "output0"
        model.output_shape = (1, 6, 8400)
        model.input_size = (640, 640)

        detections = model.predict(np.zeros((640, 640, 3), dtype=np.uint8), confidence=0.5)

        self.assertEqual([item["category"] for item in detections], ["gun", "knife"])
        self.assertEqual(detections[0]["bbox"], [270.0, 270.0, 370.0, 370.0])
        self.assertAlmostEqual(detections[0]["confidence"], 0.9)
        self.assertAlmostEqual(detections[1]["confidence"], 0.95)


class DatasetMetricTests(unittest.TestCase):
    def test_object_metrics_require_class_and_iou_match(self) -> None:
        ground_truths = [
            {"category": "gun", "bbox": [0.0, 0.0, 10.0, 10.0]},
            {"category": "knife", "bbox": [20.0, 20.0, 30.0, 30.0]},
        ]
        predictions = [
            {"category": "gun", "confidence": 0.9, "bbox": [0.0, 0.0, 10.0, 10.0]},
            {"category": "gun", "confidence": 0.8, "bbox": [0.0, 0.0, 10.0, 10.0]},
            {"category": "knife", "confidence": 0.7, "bbox": [50.0, 50.0, 60.0, 60.0]},
        ]

        counts, per_class = match_objects(predictions, ground_truths, 0.5)

        self.assertEqual(counts["true_positives"], 1)
        self.assertEqual(counts["false_positives"], 2)
        self.assertEqual(counts["false_negatives"], 1)
        self.assertEqual(per_class["gun"]["true_positives"], 1)
        self.assertEqual(per_class["knife"]["false_negatives"], 1)


class ModelLicenseGateTests(unittest.TestCase):
    def test_disputed_model_is_never_loaded_without_custom_path(self) -> None:
        settings = SimpleNamespace(
            weapon_model_path="",
            models_dir="/unwritten/model/cache",
            person_model_path="",
            default_weapon_confidence=0.65,
            default_person_confidence=0.6,
        )
        registry = ModelRegistry()

        with patch("app.services.model_registry.get_settings", return_value=settings), patch(
            "app.services.model_registry.ensure_person_model",
            side_effect=ModelDownloadError("offline in test"),
        ):
            registry.load()

        self.assertFalse(registry.ready("weapon"))
        self.assertIn("MIT", registry.health()["weapon_detection"]["error"])
        self.assertIn("AGPL-3.0", registry.health()["weapon_detection"]["error"])
        self.assertIn("no override", registry.health()["weapon_detection"]["error"])
        self.assertEqual(registry.health()["weapon_detection"]["model_artifact_license"], "AGPL-3.0 (embedded Ultralytics ONNX metadata)")


class ModelRegistryReadinessTests(unittest.TestCase):
    def test_general_coco_labels_cannot_enable_weapon_detection(self) -> None:
        class FakeModel:
            names = {0: "person", 43: "knife"}
            task = "detect"

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "coco.pt"
            path.write_bytes(b"weights")
            registry = ModelRegistry()
            with patch("app.services.model_registry.YOLO", return_value=FakeModel()):
                registry._load_model("weapon", str(path), "weapon detection")

            status = registry.health()["weapon_detection"]
            self.assertFalse(status["model_loaded"])
            self.assertEqual(status["status"], "error")
            self.assertIn("both firearm and knife classes", status["error"])

    def test_existing_weights_are_not_ready_until_startup_inference_passes(self) -> None:
        class FakeModel:
            names = {0: "person"}

            def predict(self, **_kwargs):
                raise RuntimeError("forward pass failed")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "person.pt"
            path.write_bytes(b"weights")
            registry = ModelRegistry()
            with patch("app.services.model_registry.YOLO", return_value=FakeModel()):
                registry._load_model("person", str(path), "person detection")

            status = registry.health()["person_detection"]
            self.assertFalse(status["model_loaded"])
            self.assertEqual(status["status"], "error")
            self.assertIn("RuntimeError", status["error"])
            self.assertIsNone(status["last_successful_inference_test"])

    def test_successful_startup_inference_is_reported_as_ready(self) -> None:
        class FakeModel:
            names = {0: "person"}
            calls = 0

            def predict(self, **kwargs):
                self.calls += 1
                self.asserted_image = kwargs["source"]
                self.asserted_confidence = kwargs["conf"]
                self.asserted_size = kwargs["imgsz"]
                return []

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "person.pt"
            path.write_bytes(b"weights")
            model = FakeModel()
            registry = ModelRegistry()
            with patch("app.services.model_registry.YOLO", return_value=model):
                registry._load_model("person", str(path), "person detection")

            status = registry.health()["person_detection"]
            self.assertTrue(status["model_loaded"])
            self.assertEqual(status["status"], "ready")
            self.assertEqual(status["supported_classes"], ["person"])
            self.assertIsNotNone(status["last_successful_inference_test"])
            self.assertEqual(model.calls, 1)
            self.assertEqual(model.asserted_image.shape, (640, 640, 3))
            self.assertEqual(model.asserted_confidence, 1.0)
            self.assertEqual(model.asserted_size, 640)

    def test_relative_model_paths_resolve_from_backend_not_process_cwd(self) -> None:
        class FakeModel:
            names = {0: "person"}

            def predict(self, **_kwargs):
                return []

        backend_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=backend_root) as model_directory, tempfile.TemporaryDirectory() as other_cwd:
            model_path = Path(model_directory) / "person.pt"
            model_path.write_bytes(b"weights")
            relative_path = model_path.relative_to(backend_root)
            original_cwd = Path.cwd()
            try:
                os.chdir(other_cwd)
                registry = ModelRegistry()
                with patch("app.services.model_registry.YOLO", return_value=FakeModel()):
                    registry._load_model("person", str(relative_path), "person detection")
            finally:
                os.chdir(original_cwd)

            self.assertTrue(registry.ready("person"))

    def test_local_weapon_checkpoint_is_selected_when_no_override_is_set(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            model_path = Path(directory) / "weapon" / "best.pt"
            model_path.parent.mkdir()
            model_path.write_bytes(b"checkpoint")
            with patch.dict(
                os.environ,
                {"MODELS_DIR": directory, "WEAPON_MODEL_PATH": ""},
                clear=False,
            ):
                get_settings.cache_clear()
                try:
                    self.assertEqual(get_settings().weapon_model_path, str(model_path))
                finally:
                    get_settings.cache_clear()

    def test_custom_ultralytics_weapon_model_uses_checkpoint_size_and_maps_results(self) -> None:
        class Value:
            def __init__(self, value):
                self.value = value

            def item(self):
                return self.value

        class Coordinates:
            def tolist(self):
                return [10.0, 20.0, 110.0, 220.0]

        class Box:
            cls = Value(1)
            conf = Value(0.91)
            xyxy = [Coordinates()]

        class Architecture:
            yaml = {"nc": 3}

        class FakeModel:
            names = {0: "handgun", 1: "knife", 2: "rifle"}
            task = "detect"
            ckpt = {
                "version": "8.3.12",
                "license": "AGPL-3.0",
                "train_args": {"imgsz": 320},
            }
            model = Architecture()

            def __init__(self):
                self.calls = []

            def predict(self, **kwargs):
                self.calls.append(kwargs)
                return [SimpleNamespace(boxes=[Box()] if kwargs["conf"] < 1.0 else [])]

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "best.pt"
            path.write_bytes(b"checkpoint")
            model = FakeModel()
            registry = ModelRegistry()
            with patch("app.services.model_registry.YOLO", return_value=model):
                registry._load_model("weapon", str(path), "weapon detection")

            self.assertTrue(registry.ready("weapon"))
            status = registry.health()["weapon_detection"]
            self.assertEqual(status["supported_classes"], ["handgun", "knife", "rifle"])
            self.assertEqual(status["input_size"], [320, 320])
            self.assertIn("8.3.12", status["model_version"])
            self.assertIn("AGPL-3.0", status["model_license"])
            self.assertIn("not verified", status["model_license"])
            self.assertEqual(model.calls[0]["imgsz"], 320)
            self.assertEqual(model.calls[0]["source"].shape, (320, 320, 3))

            frame = np.zeros((240, 320, 3), dtype=np.uint8)
            with self.assertLogs("vigilanceai.models", level="INFO") as captured:
                events = evaluate_frame(
                    frame,
                    modules={"weapon_detection"},
                    zones=[],
                    thresholds=Thresholds(weapon=0.65),
                    registry=registry,
                    timestamp=datetime.now(UTC),
                )
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["category"], "weapon:knife")
            self.assertAlmostEqual(events[0]["confidence"], 0.91)
            self.assertEqual(events[0]["bbox"], {"x1": 10.0, "y1": 20.0, "x2": 110.0, "y2": 220.0})
            self.assertEqual(model.calls[-1]["conf"], 0.65)
            self.assertIn("'class': 'knife'", captured.output[0])
            self.assertIn("'confidence': 0.91", captured.output[0])
            DetectionOutput.model_validate(events[0])

    def test_custom_ultralytics_non_detection_checkpoint_is_rejected(self) -> None:
        class FakeModel:
            names = {0: "handgun", 1: "knife"}
            task = "classify"

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.pt"
            path.write_bytes(b"checkpoint")
            registry = ModelRegistry()
            with patch("app.services.model_registry.YOLO", return_value=FakeModel()):
                registry._load_model("weapon", str(path), "weapon detection")

            status = registry.health()["weapon_detection"]
            self.assertFalse(status["model_loaded"])
            self.assertEqual(status["status"], "error")
            self.assertIn("not an Ultralytics object-detection model", status["error"])


class ModelDownloadTests(unittest.TestCase):
    def test_verified_cached_model_is_reused_without_network(self) -> None:
        body = b"verified onnx bytes"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / model_download.MODEL_FILENAME
            path.write_bytes(body)
            with patch.object(model_download, "MODEL_SIZE_BYTES", len(body)), patch.object(
                model_download, "MODEL_SHA256", hashlib.sha256(body).hexdigest()
            ), patch.object(model_download, "urlopen", side_effect=AssertionError("network must not be used")):
                self.assertTrue(model_file_is_valid(path))
                self.assertEqual(ensure_weapon_model(path), path)

    def test_download_is_checksum_verified_and_atomically_saved(self) -> None:
        body = b"verified onnx bytes"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / model_download.MODEL_FILENAME
            with patch.object(model_download, "MODEL_SIZE_BYTES", len(body)), patch.object(
                model_download, "MODEL_SHA256", hashlib.sha256(body).hexdigest()
            ), patch.object(model_download, "urlopen", return_value=FakeResponse(body)):
                self.assertEqual(ensure_weapon_model(path), path)
                self.assertEqual(path.read_bytes(), body)
                self.assertTrue(model_file_is_valid(path))
            self.assertEqual(list(Path(directory).glob("*.download")), [])

    def test_network_failure_returns_actionable_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / model_download.MODEL_FILENAME
            with patch.object(model_download, "urlopen", side_effect=OSError("offline")):
                with self.assertRaisesRegex(ModelDownloadError, "Check backend network access"):
                    ensure_weapon_model(path)
            self.assertFalse(path.exists())
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_checksum_failure_does_not_replace_existing_file(self) -> None:
        original = b"old cached"
        untrusted = b"bad cached"
        expected = b"new cached"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / model_download.MODEL_FILENAME
            path.write_bytes(original)
            with patch.object(model_download, "MODEL_SIZE_BYTES", len(untrusted)), patch.object(
                model_download, "MODEL_SHA256", hashlib.sha256(expected).hexdigest()
            ), patch.object(model_download, "urlopen", return_value=FakeResponse(untrusted)):
                with self.assertRaises(ModelDownloadError):
                    ensure_weapon_model(path)
            self.assertEqual(path.read_bytes(), original)

    def test_verified_person_checkpoint_is_reused_without_network(self) -> None:
        body = b"verified person weights"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / model_download.PERSON_MODEL_FILENAME
            path.write_bytes(body)
            with patch.object(model_download, "PERSON_MODEL_SIZE_BYTES", len(body)), patch.object(
                model_download, "PERSON_MODEL_SHA256", hashlib.sha256(body).hexdigest()
            ), patch.object(model_download, "urlopen", side_effect=AssertionError("network must not be used")):
                self.assertTrue(model_download.person_model_file_is_valid(path))
                self.assertEqual(model_download.ensure_person_model(path), path)

    def test_person_checkpoint_download_is_checksum_verified(self) -> None:
        body = b"verified person weights"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / model_download.PERSON_MODEL_FILENAME
            with patch.object(model_download, "PERSON_MODEL_SIZE_BYTES", len(body)), patch.object(
                model_download, "PERSON_MODEL_SHA256", hashlib.sha256(body).hexdigest()
            ), patch.object(model_download, "urlopen", return_value=FakeResponse(body)):
                self.assertEqual(model_download.ensure_person_model(path), path)
                self.assertEqual(path.read_bytes(), body)
                self.assertTrue(model_download.person_model_file_is_valid(path))


if __name__ == "__main__":
    unittest.main()
