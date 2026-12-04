from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import yaml


REPO_CONFIG = "configs/rtdetr/rtdetr_r50vd_6x_coco.yml"
GENERATED_CONFIG = "configs/rtdetr/rtdetr_openimages_vigilance.generated.yml"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command: list[str], *, cwd: Path) -> None:
    print("Running:", " ".join(str(part) for part in command), flush=True)
    subprocess.run(command, cwd=cwd, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Train PaddleDetection RT-DETR from scratch on the rights-reviewed Open Images subset, evaluate, and export ONNX."
    )
    parser.add_argument("--paddledetection", type=Path, required=True, help="Clean checkout of PaddleDetection (Apache-2.0).")
    parser.add_argument("--dataset", type=Path, required=True, help="Output directory created by prepare_open_images_rtdetr.py.")
    parser.add_argument("--output", type=Path, required=True, help="Directory for checkpoints and exported model.")
    parser.add_argument("--backend-python", type=Path, default=Path(sys.executable), help="Python interpreter for the installed application runtime and ONNX dependencies.")
    parser.add_argument("--minimum-test-positive-images", type=int, default=25, help="Minimum verified weapon-positive images in the held-out test split.")
    parser.add_argument("--minimum-test-negative-images", type=int, default=25, help="Minimum verified weapon-negative images in the held-out test split.")
    parser.add_argument("--test-confidence", type=float, default=0.65, help="Application-pipeline confidence threshold for held-out test metrics.")
    parser.add_argument("--test-iou", type=float, default=0.50, help="IoU threshold for held-out object matching.")
    parser.add_argument("--rights-reviewed", action="store_true", required=True, help="Confirm the dataset attribution manifests were reviewed for training and intended deployment.")
    parser.add_argument("--model-rights-reviewed", action="store_true", required=True, help="Attest that the training-code, trained-weight, and image-data terms were reviewed for intended use.")
    args = parser.parse_args()

    repo = args.paddledetection.expanduser().resolve()
    dataset = args.dataset.expanduser().resolve()
    output = args.output.expanduser().resolve()
    manifest_path = dataset / "data_manifest.json"
    if not (repo / ".git").is_dir() or not (repo / "LICENSE").is_file():
        parser.error("--paddledetection must point to a Git checkout with its LICENSE file.")
    source_license = (repo / "LICENSE").read_text(encoding="utf-8", errors="replace")
    if "Apache License" not in source_license or "Version 2.0" not in source_license:
        parser.error("The PaddleDetection checkout does not declare Apache License 2.0 in LICENSE.")
    tracked_changes = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=all"], cwd=repo, text=True
    ).strip()
    if tracked_changes:
        parser.error("Use a clean PaddleDetection checkout so the recorded source revision matches the training code.")
    try:
        source_origin = subprocess.check_output(
            ["git", "remote", "get-url", "origin"], cwd=repo, text=True
        ).strip()
    except subprocess.CalledProcessError:
        parser.error("The PaddleDetection checkout must have the official GitHub origin configured.")
    normalized_origin = source_origin.casefold().removesuffix(".git").replace("git@github.com:", "https://github.com/")
    if normalized_origin != "https://github.com/paddlepaddle/paddledetection":
        parser.error("Training source must be the official PaddlePaddle/PaddleDetection repository.")
    if not manifest_path.is_file():
        parser.error("The dataset manifest is missing; run prepare_open_images_rtdetr.py first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("dataset") != "Open Images V7" or manifest.get("rights_review_attested") is not True:
        parser.error("The dataset must be Open Images V7 and carry the explicit image-rights review attestation.")
    for split in ("train", "validation", "test"):
        if not (dataset / "annotations" / f"instances_{split}.json").is_file():
            parser.error(f"Missing prepared annotation file for split {split!r}.")
    split_data = {
        split: json.loads((dataset / "annotations" / f"instances_{split}.json").read_text(encoding="utf-8"))
        for split in ("train", "validation", "test")
    }
    expected_categories = [{"id": 1, "name": "gun"}, {"id": 2, "name": "knife"}]
    for split, data in split_data.items():
        if data.get("categories") != expected_categories:
            parser.error(f"The prepared {split} dataset must use exactly the app's gun/knife class contract.")
        if not data.get("images"):
            parser.error(f"The prepared {split} annotation file has no images.")
        if not (dataset / "attribution" / f"{split}.csv").is_file():
            parser.error(f"The prepared {split} attribution manifest is missing.")
    train_image_ids = {row["id"] for row in split_data["train"]["images"]}
    validation_image_ids = {row["id"] for row in split_data["validation"]["images"]}
    test_image_ids = {row["id"] for row in split_data["test"]["images"]}
    if train_image_ids & validation_image_ids or train_image_ids & test_image_ids or validation_image_ids & test_image_ids:
        parser.error("Train, validation, and held-out test images must not overlap.")
    for split in ("train", "validation", "test"):
        category_ids = {row["category_id"] for row in split_data[split].get("annotations", [])}
        if category_ids != {1, 2}:
            parser.error(f"The prepared {split} split must contain annotated gun and knife objects.")
        split_report = manifest.get("splits", {}).get(split, {})
        if split_report.get("images", 0) < 1:
            parser.error(f"The prepared {split} split is empty after verification and image-license filtering.")
    minimum_positive = args.minimum_test_positive_images
    minimum_negative = args.minimum_test_negative_images
    test_report = manifest["splits"]["test"]
    if minimum_positive < 1 or minimum_negative < 1:
        parser.error("Minimum held-out positive and negative image counts must be at least 1.")
    if test_report.get("positive_images", 0) < minimum_positive or test_report.get("negative_images", 0) < minimum_negative:
        parser.error("The held-out test split does not meet the configured representative positive/negative image minimums.")
    if test_report.get("other_box_annotations", 0) < 1:
        parser.error("The held-out test split must contain annotated non-weapon objects for false-positive evaluation.")
    if not 0.05 <= args.test_confidence <= 0.99 or not 0.10 <= args.test_iou <= 0.95:
        parser.error("Test confidence must be 0.05–0.99 and IoU must be 0.10–0.95.")

    output.mkdir(parents=True, exist_ok=True)
    output_images_root = dataset / "images_root.txt"
    if not output_images_root.is_file():
        parser.error("The prepared dataset must include images_root.txt pointing to the local split image tree.")
    images_root = Path(output_images_root.read_text(encoding="utf-8").strip()).expanduser().resolve()
    if not images_root.is_dir():
        parser.error("The local Open Images split image directory is unavailable.")
    backend_root = Path(__file__).resolve().parents[1]
    backend_python = args.backend_python.expanduser().resolve()
    if not backend_python.is_file():
        parser.error("--backend-python must point to the Python interpreter for the installed application runtime.")
    preflight = (
        "import sys; sys.path.insert(0, sys.argv[1]); import cv2, onnxruntime; "
        "from app.services.detection_engine import evaluate_frame; "
        "from app.services.model_registry import ModelRegistry"
    )
    try:
        subprocess.run(
            [str(backend_python), "-c", preflight, str(backend_root)],
            cwd=backend_root,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError):
        parser.error("The selected backend Python must import OpenCV, ONNX Runtime, and the application detection pipeline before training.")
    config = yaml.safe_load((repo / REPO_CONFIG).read_text(encoding="utf-8"))
    config["num_classes"] = 2
    config["weights"] = None
    config["pretrain_weights"] = None
    config["TrainDataset"] = {
        "name": "COCODataSet",
        "image_dir": "train",
        "anno_path": str((dataset / "annotations" / "instances_train.json").resolve()),
        "dataset_dir": str(images_root),
        "data_fields": ["image", "gt_bbox", "gt_class", "is_crowd"],
        "allow_empty": True,
    }
    config["EvalDataset"] = {
        "name": "COCODataSet",
        "image_dir": "validation",
        "anno_path": str((dataset / "annotations" / "instances_validation.json").resolve()),
        "dataset_dir": str(images_root),
        "allow_empty": True,
    }
    config["TestDataset"] = {
        "name": "ImageFolder",
        "anno_path": str((dataset / "annotations" / "instances_validation.json").resolve()),
        "dataset_dir": str(images_root),
    }
    config["metric"] = "COCO"
    config["save_dir"] = str(output / "checkpoints")
    config_path = repo / GENERATED_CONFIG
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    test_config = dict(config)
    test_config["EvalDataset"] = {
        "name": "COCODataSet",
        "image_dir": "test",
        "anno_path": str((dataset / "annotations" / "instances_test.json").resolve()),
        "dataset_dir": str(images_root),
        "allow_empty": True,
    }
    test_config_path = repo / "configs/rtdetr/rtdetr_openimages_vigilance_test.generated.yml"
    test_config_path.write_text(yaml.safe_dump(test_config, sort_keys=False), encoding="utf-8")

    git_revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    checkpoint_dir = output / "checkpoints"
    export_dir = output / "inference"
    onnx_path = output / "rtdetr_open_images_gun_knife.onnx"
    run([sys.executable, "tools/train.py", "-c", str(config_path.relative_to(repo)), "--eval"], cwd=repo)
    checkpoint = checkpoint_dir / "model_final"
    if not checkpoint.exists() and not checkpoint.with_suffix(".pdparams").exists():
        parser.error(f"Training did not produce the expected final checkpoint at {checkpoint}.")
    run([sys.executable, "tools/eval.py", "-c", str(config_path.relative_to(repo)), "-o", f"weights={checkpoint}"], cwd=repo)
    run([sys.executable, "tools/eval.py", "-c", str(test_config_path.relative_to(repo)), "-o", f"weights={checkpoint}"], cwd=repo)
    run([sys.executable, "tools/export_model.py", "-c", str(config_path.relative_to(repo)), "-o", f"weights={checkpoint}", "--output_dir", str(export_dir)], cwd=repo)

    model_files = list(export_dir.rglob("model.pdmodel"))
    if len(model_files) != 1:
        parser.error(f"Expected one exported Paddle inference model under {export_dir}; found {len(model_files)}.")
    model_file = model_files[0]
    inference_dir = model_file.parent
    params_file = inference_dir / "model.pdiparams"
    if not params_file.is_file():
        parser.error(f"PaddleDetection did not export model.pdiparams under {inference_dir}.")
    run([
        "paddle2onnx",
        "--model_dir", str(inference_dir),
        "--model_filename", model_file.name,
        "--params_filename", params_file.name,
        "--opset_version", "16",
        "--save_file", str(onnx_path),
    ], cwd=repo)

    try:
        import onnx
    except ImportError:
        parser.error("Install ONNX in the isolated RT-DETR training environment before exporting.")
    graph = onnx.load(str(onnx_path))
    onnx.checker.check_model(graph)
    input_names = [value.name for value in graph.graph.input]
    output_names = [value.name for value in graph.graph.output]
    if set(input_names) != {"image", "im_shape", "scale_factor"} or set(output_names) != {"bbox", "bbox_num"}:
        parser.error(f"Unexpected ONNX contract. Inputs={input_names}, outputs={output_names}.")

    sidecar = {
        "contract": "paddledetection-rtdetr-v1",
        "architecture": "PaddleDetection RT-DETR R50",
        "paddledetection_repository": "https://github.com/PaddlePaddle/PaddleDetection",
        "paddledetection_revision": git_revision,
        "paddledetection_source_license": "Apache-2.0",
        "license_review_attestation": bool(args.model_rights_reviewed),
        "training_initialization": "Random initialization; no third-party detector or pretrained backbone weights were loaded.",
        "trained_weights_license_review": "Operator reviewed training-code, trained-weight, and image-data terms for intended use.",
        "license_review_attestation": True,
        "training_dataset": "Open Images V7; per-image license and attribution manifests are required and preserved.",
        "class_names": {"0": "gun", "1": "knife"},
        "input_size": [640, 640],
        "image_input": "RGB float32 [1,3,640,640], direct cubic resize matching PaddleDetection EvalReader interp=2, divide by 255.",
        "shape_inputs": "im_shape [[640,640]] and scale_factor [[640/original_height,640/original_width]].",
        "output_contract": "bbox rows [class_id,score,x1,y1,x2,y2] in original image pixels; bbox_num[0] is valid row count.",
        "onnx_sha256": sha256_file(onnx_path),
        "training_data_manifest": str(manifest_path),
        "train_annotation_sha256": sha256_file(dataset / "annotations" / "instances_train.json"),
        "validation_annotation_sha256": sha256_file(dataset / "annotations" / "instances_validation.json"),
        "held_out_test_annotation_sha256": sha256_file(dataset / "annotations" / "instances_test.json"),
        "attribution_manifest_sha256": {
            split: sha256_file(dataset / "attribution" / f"{split}.csv")
            for split in ("train", "validation", "test")
        },
    }
    (onnx_path.parent / f"{onnx_path.name}.json").write_text(json.dumps(sidecar, indent=2), encoding="utf-8")

    evaluator = backend_root / "scripts" / "evaluate_weapon_dataset.py"
    metrics_path = output / "application_pipeline_test_metrics.json"
    run(
        [
            str(backend_python),
            str(evaluator),
            "--images", str(images_root / "test"),
            "--labels", str(dataset / "evaluation" / "labels" / "test"),
            "--classes", str(dataset / "evaluation" / "classes.txt"),
            "--model", str(onnx_path),
            "--authorized-for-evaluation",
            "--confidence", str(args.test_confidence),
            "--iou", str(args.test_iou),
            "--minimum-positive-images", str(minimum_positive),
            "--minimum-negative-images", str(minimum_negative),
            "--output", str(metrics_path),
        ],
        cwd=backend_root,
    )
    print(json.dumps({
        "onnx_model": str(onnx_path),
        "sidecar": str(onnx_path.parent / f"{onnx_path.name}.json"),
        "sha256": sidecar["onnx_sha256"],
        "paddledetection_revision": git_revision,
        "application_pipeline_metrics": str(metrics_path),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
