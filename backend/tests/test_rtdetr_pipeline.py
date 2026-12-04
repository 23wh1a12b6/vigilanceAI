from __future__ import annotations

import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PIL import Image

from app.services.paddle_rtdetr_onnx_model import PaddleRtdetrModelError, PaddleRtdetrOnnxModel
from app.services.model_download import ModelDownloadError
from scripts import prepare_open_images_rtdetr
from scripts.evaluate_weapon_dataset import evaluate_dataset
from scripts.prepare_open_images_rtdetr import (
    normalized_xywh,
    read_image_metadata,
    read_verified_labels,
    read_weapon_classes,
    weapon_group_for_name,
)


class FakeRtdetrSession:
    def __init__(self) -> None:
        self.feed = None

    def run(self, output_names, feed):
        self.feed = feed
        self.asserted_outputs = output_names
        return [
            np.array(
                [[0, 0.91, -5, 20, 120, 200], [1, 0.49, 30, 40, 60, 80]],
                dtype=np.float32,
            ),
            np.array([2], dtype=np.int32),
        ]


class PaddleRtdetrInferenceTests(unittest.TestCase):
    def test_model_load_requires_manifest_checksum_and_exact_onnx_signature(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "model.onnx"
            body = b"fake-onnx-artifact"
            path.write_bytes(body)
            metadata = {
                "contract": "paddledetection-rtdetr-v1",
                "input_size": [640, 640],
                "class_names": {"0": "gun", "1": "knife"},
                "trained_weights_license_review": PaddleRtdetrOnnxModel.LICENSE_REVIEW_ATTESTATION,
                "onnx_sha256": hashlib.sha256(body).hexdigest(),
            }
            Path(f"{path}.json").write_text(json.dumps(metadata), encoding="utf-8")

            class Session:
                def get_inputs(self):
                    return [
                        SimpleNamespace(name="image", type="tensor(float)", shape=[1, 3, 640, 640]),
                        SimpleNamespace(name="im_shape", type="tensor(float)", shape=[1, 2]),
                        SimpleNamespace(name="scale_factor", type="tensor(float)", shape=[1, 2]),
                    ]

                def get_outputs(self):
                    return [
                        SimpleNamespace(name="bbox", type="tensor(float)", shape=[None, 6]),
                        SimpleNamespace(name="bbox_num", type="tensor(int32)", shape=[1]),
                    ]

            with patch("app.services.paddle_rtdetr_onnx_model.ort.InferenceSession", return_value=Session()):
                model = PaddleRtdetrOnnxModel(path)
            self.assertEqual(model.names, {0: "gun", 1: "knife"})

            metadata["trained_weights_license_review"] = "Pending review"
            Path(f"{path}.json").write_text(json.dumps(metadata), encoding="utf-8")
            with self.assertRaisesRegex(PaddleRtdetrModelError, "rights must be reviewed"):
                PaddleRtdetrOnnxModel(path)

            metadata["trained_weights_license_review"] = PaddleRtdetrOnnxModel.LICENSE_REVIEW_ATTESTATION
            metadata["onnx_sha256"] = "0" * 64
            Path(f"{path}.json").write_text(json.dumps(metadata), encoding="utf-8")
            with self.assertRaisesRegex(PaddleRtdetrModelError, "SHA-256"):
                PaddleRtdetrOnnxModel(path)

    def test_resize_rgb_and_paddle_detection_output_contract(self) -> None:
        session = FakeRtdetrSession()
        model = object.__new__(PaddleRtdetrOnnxModel)
        model.session = session
        model.names = {0: "gun", 1: "knife"}
        model.output_names = ["bbox", "bbox_num"]
        frame = np.full((200, 400, 3), [10, 20, 30], dtype=np.uint8)

        detections = model.predict(frame, confidence=0.5)

        self.assertEqual(session.asserted_outputs, ["bbox", "bbox_num"])
        self.assertEqual(session.feed["image"].shape, (1, 3, 640, 640))
        self.assertEqual(session.feed["image"].dtype, np.float32)
        np.testing.assert_allclose(session.feed["image"][0, :, 0, 0], [30 / 255, 20 / 255, 10 / 255])
        np.testing.assert_allclose(session.feed["im_shape"], [[640, 640]])
        np.testing.assert_allclose(session.feed["scale_factor"], [[3.2, 1.6]])
        self.assertEqual(len(detections), 1)
        self.assertEqual(detections[0]["category"], "gun")
        self.assertEqual(detections[0]["bbox"], [0.0, 20.0, 120.0, 200.0])
        self.assertAlmostEqual(detections[0]["confidence"], 0.91, places=6)

    def test_invalid_boxes_and_unmapped_classes_are_skipped(self) -> None:
        model = object.__new__(PaddleRtdetrOnnxModel)
        model.names = {0: "gun", 1: "knife"}
        model.output_names = ["bbox", "bbox_num"]

        class Session:
            def run(self, _names, _feed):
                return [
                    np.array([
                        [4, 0.99, 0, 0, 20, 20],
                        [0, 0.99, 20, 20, 10, 30],
                    ], dtype=np.float32),
                    np.array([2], dtype=np.int32),
                ]

        model.session = Session()
        detections = model.predict(np.zeros((40, 40, 3), dtype=np.uint8), confidence=0.5)
        self.assertEqual(detections, [])


    def test_registry_routes_sidecar_models_to_rt_detr_runtime(self) -> None:
        class FakeModel:
            names = {0: "gun", 1: "knife"}

            def __init__(self, _path):
                pass
            metadata = {
                "paddledetection_revision": "test-revision",
                "trained_weights_license_review": PaddleRtdetrOnnxModel.LICENSE_REVIEW_ATTESTATION,
            }
            input_size = (640, 640)
            output_shape = (None, 6)

            def predict(self, frame, confidence):
                return []

        settings = SimpleNamespace(
            weapon_model_path="",
            models_dir="/unused/models",
            person_model_path="",
            default_weapon_confidence=0.65,
            default_person_confidence=0.6,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            model_path = Path(temp_dir) / "rtdetr.onnx"
            model_path.write_bytes(b"model")
            Path(f"{model_path}.json").write_text("{}", encoding="utf-8")
            settings.weapon_model_path = str(model_path)
            with patch("app.services.model_registry.get_settings", return_value=settings), patch(
                "app.services.model_registry.PaddleRtdetrOnnxModel", FakeModel
            ), patch(
                "app.services.model_registry.ensure_person_model",
                side_effect=ModelDownloadError("offline in test"),
            ):
                from app.services.model_registry import ModelRegistry

                registry = ModelRegistry()
                registry.load()
                self.assertTrue(registry.ready("weapon"))
                self.assertEqual(registry.infer("weapon", np.zeros((20, 20, 3), dtype=np.uint8), 0.5), [])
                self.assertEqual(registry.health()["weapon_detection"]["model_source"], "PaddleDetection RT-DETR")
                self.assertEqual(
                    registry.health()["weapon_detection"]["model_artifact_license"],
                    PaddleRtdetrOnnxModel.LICENSE_REVIEW_ATTESTATION,
                )


class ApplicationPipelineEvaluationTests(unittest.TestCase):
    def test_real_frame_evaluator_reports_weapon_and_background_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            images = root / "images"
            labels = root / "labels"
            images.mkdir()
            labels.mkdir()
            Image.new("RGB", (100, 100), color="white").save(images / "positive.png")
            Image.new("RGB", (100, 100), color="black").save(images / "negative.png")
            (labels / "positive.txt").write_text(
                "0 0.25000000 0.25000000 0.50000000 0.50000000\n"
                "2 0.75000000 0.75000000 0.20000000 0.20000000\n",
                encoding="utf-8",
            )
            (labels / "negative.txt").write_text(
                "2 0.50000000 0.50000000 0.40000000 0.40000000\n",
                encoding="utf-8",
            )
            class_names = root / "classes.txt"
            class_names.write_text("gun\nknife\nother\n", encoding="utf-8")

            class Registry:
                def infer(self, key, frame, confidence):
                    self.assertions = (key, frame.shape, confidence)
                    return [{"category": "gun", "confidence": 0.9, "bbox": [0, 0, 50, 50]}]

            registry = Registry()
            result = evaluate_dataset(
                images_dir=images,
                labels_dir=labels,
                class_names=["gun", "knife", "other"],
                registry=registry,
                confidence=0.5,
                iou_threshold=0.5,
                minimum_positive_images=1,
                minimum_negative_images=1,
            )

            self.assertEqual(registry.assertions, ("weapon", (100, 100, 3), 0.5))
            self.assertEqual(result["non_weapon_ground_truth_objects"], 2)
            self.assertEqual(result["object_level"]["true_positives"], 1)
            self.assertEqual(result["object_level"]["false_positives"], 1)
            self.assertEqual(result["object_level"]["false_negatives"], 0)
            self.assertEqual(result["object_level"]["precision"], 0.5)
            self.assertEqual(result["object_level"]["recall"], 1.0)
            self.assertEqual(result["frame_level"]["false_positive_rate"], 1.0)
            self.assertEqual(result["frame_level"]["false_negative_rate"], 0.0)


class OpenImagesPreparationTests(unittest.TestCase):
    def test_weapon_classes_collapse_to_app_contract(self) -> None:
        self.assertEqual(weapon_group_for_name("Handgun"), "gun")
        self.assertEqual(weapon_group_for_name("Kitchen knife"), "knife")
        self.assertEqual(weapon_group_for_name("Rifle"), "gun")
        self.assertEqual(weapon_group_for_name("Person"), None)
        self.assertEqual(weapon_group_for_name("Weapon"), None)

    def test_open_images_normalized_box_is_xywh(self) -> None:
        np.testing.assert_allclose(
            normalized_xywh({"XMin": "0.1", "XMax": "0.5", "YMin": "0.2", "YMax": "0.8"}),
            [0.1, 0.2, 0.4, 0.6],
        )
        self.assertIsNone(
            normalized_xywh({"XMin": "0.8", "XMax": "0.5", "YMin": "0.2", "YMax": "0.8"})
        )

    def test_metadata_excludes_images_with_unknown_or_nonzero_rotation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "images.csv"
            with path.open("w", newline="", encoding="utf-8") as source:
                writer = csv.DictWriter(source, fieldnames=["ImageID", "License", "OriginalLandingURL", "Author", "Title", "Rotation"])
                writer.writeheader()
                for image_id, rotation in (("upright", "0"), ("rotated", "90"), ("unknown", "nan")):
                    writer.writerow({
                        "ImageID": image_id,
                        "License": "https://creativecommons.org/licenses/by/2.0/",
                        "OriginalLandingURL": "https://images.example/source",
                        "Author": "Author",
                        "Title": "Image",
                        "Rotation": rotation,
                    })
            metadata = read_image_metadata(
                path,
                {"upright", "rotated", "unknown"},
                {"https://creativecommons.org/licenses/by/2.0"},
            )
            self.assertEqual(set(metadata), {"upright"})
            self.assertEqual(metadata["upright"]["rotation"], "0")

    def test_verified_generic_weapon_label_is_marked_ambiguous(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            descriptions = Path(temp_dir) / "classes.csv"
            descriptions.write_text(
                "LabelName,DisplayName\n/gun,Handgun\n/knife,Knife\n/weapon,Weapon\n",
                encoding="utf-8",
            )
            target_classes, _descriptions, ambiguous_mids = read_weapon_classes(descriptions)
            self.assertEqual(ambiguous_mids, {"/weapon"})
            labels_path = Path(temp_dir) / "labels.csv"
            with labels_path.open("w", newline="", encoding="utf-8") as source:
                writer = csv.DictWriter(source, fieldnames=["ImageID", "Source", "LabelName", "Confidence"])
                writer.writeheader()
                for mid, confidence in (("/gun", 0), ("/knife", 0), ("/weapon", 1)):
                    writer.writerow({"ImageID": "image-1", "Source": "verification", "LabelName": mid, "Confidence": confidence})
            labels, ambiguous_images = read_verified_labels(labels_path, set(target_classes), ambiguous_mids)
            self.assertEqual(labels["image-1"], {"/gun": 0, "/knife": 0})
            self.assertEqual(ambiguous_images, {"image-1"})

    def test_conversion_filters_by_license_and_writes_coco_and_eval_labels(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            image_root = root / "images"
            output = root / "prepared"
            descriptions = root / "class-descriptions-boxable.csv"
            descriptions.write_text(
                "LabelName,DisplayName\n/gun,Handgun\n/knife,Knife\n/person,Person\n",
                encoding="utf-8",
            )
            metadata = root / "image_ids.csv"
            with metadata.open("w", newline="", encoding="utf-8") as source:
                writer = csv.DictWriter(source, fieldnames=["ImageID", "License", "OriginalLandingURL", "Author", "Title", "Rotation"])
                writer.writeheader()
                for split in ("train", "validation", "test"):
                    for suffix, _ in (("1", True), ("2", False)):
                        image_id = f"{int(suffix):016x}" if split == "train" else f"{(10 if split == 'validation' else 20) + int(suffix):016x}"
                        license_url = "https://example.invalid/all-rights-reserved" if suffix == "2" and split == "test" else "https://creativecommons.org/licenses/by/2.0/"
                        writer.writerow({
                            "ImageID": image_id,
                            "License": license_url,
                            "OriginalLandingURL": f"https://images.example/{image_id}",
                            "Author": "Dataset author",
                            "Title": "Test image",
                            "Rotation": "0",
                        })

            image_label_args: list[str] = []
            box_args: list[str] = []
            for split in ("train", "validation", "test"):
                label_file = root / f"{split}-labels.csv"
                box_file = root / f"{split}-boxes.csv"
                with label_file.open("w", newline="", encoding="utf-8") as source:
                    writer = csv.DictWriter(source, fieldnames=["ImageID", "Source", "LabelName", "Confidence"])
                    writer.writeheader()
                    for suffix, positive in (("1", True), ("2", False)):
                        image_id = f"{int(suffix):016x}" if split == "train" else f"{(10 if split == 'validation' else 20) + int(suffix):016x}"
                        writer.writerow({"ImageID": image_id, "Source": "verification", "LabelName": "/gun", "Confidence": int(positive)})
                        writer.writerow({"ImageID": image_id, "Source": "verification", "LabelName": "/knife", "Confidence": 0})
                        image_dir = image_root / split
                        image_dir.mkdir(parents=True, exist_ok=True)
                        Image.new("RGB", (100, 50), color="white").save(image_dir / f"{image_id}.jpg")
                with box_file.open("w", newline="", encoding="utf-8") as source:
                    writer = csv.DictWriter(source, fieldnames=["ImageID", "LabelName", "XMin", "XMax", "YMin", "YMax", "IsGroupOf"])
                    writer.writeheader()
                    for suffix, positive in (("1", True), ("2", False)):
                        image_id = f"{int(suffix):016x}" if split == "train" else f"{(10 if split == 'validation' else 20) + int(suffix):016x}"
                        if positive:
                            writer.writerow({"ImageID": image_id, "LabelName": "/gun", "XMin": "0.1", "XMax": "0.5", "YMin": "0.2", "YMax": "0.6", "IsGroupOf": "0"})
                        writer.writerow({"ImageID": image_id, "LabelName": "/person", "XMin": "0.6", "XMax": "0.9", "YMin": "0.2", "YMax": "0.8", "IsGroupOf": "0"})
                image_label_args.append(f"{split}={label_file}")
                box_args.append(f"{split}={box_file}")

            cli_args = [
                "prepare_open_images_rtdetr.py",
                "--class-descriptions", str(descriptions),
                "--image-labels", image_label_args[0],
                "--image-labels", image_label_args[1],
                "--image-labels", image_label_args[2],
                "--boxes", box_args[0],
                "--boxes", box_args[1],
                "--boxes", box_args[2],
                "--image-metadata", f"train={metadata}",
                "--image-metadata", f"validation={metadata}",
                "--image-metadata", f"test={metadata}",
                "--images-root", str(image_root),
                "--output", str(output),
                "--rights-reviewed",
            ]
            with patch("sys.argv", cli_args):
                prepare_open_images_rtdetr.main()

            report = json.loads((output / "data_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(report["splits"]["test"]["images"], 1)
            self.assertEqual(report["splits"]["test"]["positive_images"], 1)
            self.assertEqual(report["splits"]["test"]["negative_images"], 0)
            test_json = json.loads((output / "annotations/instances_test.json").read_text(encoding="utf-8"))
            self.assertEqual(len(test_json["images"]), 1)
            self.assertEqual(test_json["images"][0]["width"], 100)
            self.assertEqual(test_json["images"][0]["height"], 50)
            self.assertEqual(test_json["annotations"][0]["bbox"], [10.0, 10.0, 40.0, 20.0])
            test_labels = (output / "evaluation/labels/test/0000000000000015.txt").read_text(encoding="utf-8")
            self.assertIn("0 0.30000000 0.40000000 0.40000000 0.40000000", test_labels)
            self.assertIn("2 0.75000000 0.50000000 0.30000000 0.60000000", test_labels)


if __name__ == "__main__":
    unittest.main()
