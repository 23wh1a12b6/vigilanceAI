from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.schemas.detection import Thresholds
from app.services.detection_engine import evaluate_frame
from app.services.detection_rules import canonical_weapon_label
from app.services.model_registry import ModelRegistry

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def intersection_over_union(first: list[float], second: list[float]) -> float:
    left = max(first[0], second[0])
    top = max(first[1], second[1])
    right = min(first[2], second[2])
    bottom = min(first[3], second[3])
    intersection = max(0.0, right - left) * max(0.0, bottom - top)
    area_first = max(0.0, first[2] - first[0]) * max(0.0, first[3] - first[1])
    area_second = max(0.0, second[2] - second[0]) * max(0.0, second[3] - second[1])
    union = area_first + area_second - intersection
    return intersection / union if union > 0 else 0.0


def match_objects(
    predictions: list[dict],
    ground_truths: list[dict],
    iou_threshold: float,
) -> tuple[Counter, dict[str, Counter]]:
    counts: Counter = Counter()
    per_class: dict[str, Counter] = {}
    class_names = sorted({item["category"] for item in predictions + ground_truths})

    for class_name in class_names:
        class_predictions = sorted(
            (item for item in predictions if item["category"] == class_name),
            key=lambda item: item["confidence"],
            reverse=True,
        )
        unmatched_ground_truths = {
            index
            for index, item in enumerate(ground_truths)
            if item["category"] == class_name
        }
        class_counts: Counter = Counter()

        for prediction in class_predictions:
            best_index = None
            best_iou = iou_threshold
            for ground_truth_index in unmatched_ground_truths:
                overlap = intersection_over_union(
                    prediction["bbox"], ground_truths[ground_truth_index]["bbox"]
                )
                if overlap >= best_iou:
                    best_index = ground_truth_index
                    best_iou = overlap
            if best_index is None:
                class_counts["false_positives"] += 1
            else:
                unmatched_ground_truths.remove(best_index)
                class_counts["true_positives"] += 1

        class_counts["false_negatives"] = len(unmatched_ground_truths)
        class_counts["ground_truth_objects"] = sum(
            item["category"] == class_name for item in ground_truths
        )
        per_class[class_name] = class_counts
        counts.update(class_counts)

    return counts, per_class


def safe_ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_class_names(path: Path) -> list[str]:
    names = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not names:
        raise ValueError(f"The class-name file is empty: {path}")
    return names


def read_ground_truths(label_path: Path, class_names: list[str], width: int, height: int) -> tuple[list[dict], int]:
    weapons: list[dict] = []
    non_weapon_objects = 0
    for line_number, line in enumerate(label_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        fields = line.split()
        if len(fields) != 5:
            raise ValueError(f"{label_path}:{line_number}: expected YOLO `class x_center y_center width height`.")
        try:
            class_index = int(fields[0])
            x_center, y_center, box_width, box_height = map(float, fields[1:])
        except ValueError:
            raise ValueError(f"{label_path}:{line_number}: invalid class index or box coordinates.") from None
        if not 0 <= class_index < len(class_names):
            raise ValueError(f"{label_path}:{line_number}: class index is outside the class-name file.")
        if not all(math.isfinite(value) for value in (x_center, y_center, box_width, box_height)):
            raise ValueError(f"{label_path}:{line_number}: box coordinates must be finite.")
        if not (0 <= x_center <= 1 and 0 <= y_center <= 1 and 0 < box_width <= 1 and 0 < box_height <= 1):
            raise ValueError(f"{label_path}:{line_number}: normalized box coordinates are out of range.")

        class_name = canonical_weapon_label(class_names[class_index])
        if class_name is None:
            non_weapon_objects += 1
            continue
        x1 = max(0.0, (x_center - box_width / 2) * width)
        y1 = max(0.0, (y_center - box_height / 2) * height)
        x2 = min(float(width), (x_center + box_width / 2) * width)
        y2 = min(float(height), (y_center + box_height / 2) * height)
        weapons.append({"category": class_name, "bbox": [x1, y1, x2, y2]})
    return weapons, non_weapon_objects


def evaluate_dataset(
    *,
    images_dir: Path,
    labels_dir: Path,
    class_names: list[str],
    registry: ModelRegistry,
    confidence: float,
    iou_threshold: float,
    minimum_positive_images: int,
    minimum_negative_images: int,
) -> dict:
    images = sorted(
        path for path in images_dir.rglob("*")
        if path.is_file() and path.suffix.casefold() in IMAGE_EXTENSIONS
    )
    if not images:
        raise ValueError(f"No supported images found under {images_dir}.")

    thresholds = Thresholds(weapon=confidence)
    counts: Counter = Counter()
    per_class: dict[str, Counter] = {}
    image_counts: Counter = Counter()
    non_weapon_objects = 0
    positive_frames = 0
    negative_frames = 0

    for image_path in images:
        relative_path = image_path.relative_to(images_dir)
        label_path = (labels_dir / relative_path).with_suffix(".txt")
        if not label_path.is_file():
            raise ValueError(f"Missing annotation file for {relative_path}; negative images need empty `.txt` files.")
        frame = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError(f"Could not decode image {relative_path}.")
        height, width = frame.shape[:2]
        ground_truths, background_objects = read_ground_truths(label_path, class_names, width, height)
        non_weapon_objects += background_objects
        if ground_truths:
            positive_frames += 1
        else:
            negative_frames += 1

        pipeline_events = evaluate_frame(
            frame,
            modules={"weapon_detection"},
            zones=[],
            thresholds=thresholds,
            registry=registry,
            timestamp=datetime.now(UTC),
        )
        predictions = [
            {
                "category": event["category"].removeprefix("weapon:"),
                "confidence": float(event["confidence"]),
                "bbox": [
                    event["bbox"]["x1"],
                    event["bbox"]["y1"],
                    event["bbox"]["x2"],
                    event["bbox"]["y2"],
                ],
            }
            for event in pipeline_events
        ]
        frame_counts, frame_classes = match_objects(predictions, ground_truths, iou_threshold)
        counts.update(frame_counts)
        for category, category_counts in frame_classes.items():
            per_class.setdefault(category, Counter()).update(category_counts)

        if ground_truths:
            if frame_counts["true_positives"]:
                image_counts["positive_frames_detected"] += 1
            else:
                image_counts["positive_frames_missed"] += 1
        elif predictions:
            image_counts["negative_frames_with_false_alarm"] += 1
        else:
            image_counts["negative_frames_without_false_alarm"] += 1

    if positive_frames < minimum_positive_images:
        raise ValueError(
            f"Dataset has {positive_frames} weapon-positive images; at least {minimum_positive_images} are required."
        )
    if negative_frames < minimum_negative_images:
        raise ValueError(
            f"Dataset has {negative_frames} weapon-negative images; at least {minimum_negative_images} are required."
        )
    if non_weapon_objects == 0:
        raise ValueError("Dataset must contain annotated non-weapon objects to support false-positive evaluation.")
    if counts["ground_truth_objects"] == 0:
        raise ValueError("Dataset does not contain any annotated weapon objects.")

    true_positives = counts["true_positives"]
    false_positives = counts["false_positives"]
    false_negatives = counts["false_negatives"]
    positive_frames_detected = image_counts["positive_frames_detected"]
    negative_frames_with_false_alarm = image_counts["negative_frames_with_false_alarm"]

    return {
        "images": len(images),
        "weapon_positive_images": positive_frames,
        "weapon_negative_images": negative_frames,
        "non_weapon_ground_truth_objects": non_weapon_objects,
        "iou_threshold": iou_threshold,
        "confidence_threshold": confidence,
        "object_level": {
            "true_positives": true_positives,
            "false_positives": false_positives,
            "false_negatives": false_negatives,
            "precision": safe_ratio(true_positives, true_positives + false_positives),
            "recall": safe_ratio(true_positives, true_positives + false_negatives),
            "false_negative_rate": safe_ratio(false_negatives, true_positives + false_negatives),
        },
        "frame_level": {
            "positive_frames_detected": positive_frames_detected,
            "positive_frames_missed": image_counts["positive_frames_missed"],
            "negative_frames_with_false_alarm": negative_frames_with_false_alarm,
            "negative_frames_without_false_alarm": image_counts["negative_frames_without_false_alarm"],
            "false_positive_rate": safe_ratio(negative_frames_with_false_alarm, negative_frames),
            "false_negative_rate": safe_ratio(image_counts["positive_frames_missed"], positive_frames),
        },
        "per_class": {
            category: {
                "ground_truth_objects": category_counts["ground_truth_objects"],
                "true_positives": category_counts["true_positives"],
                "false_positives": category_counts["false_positives"],
                "false_negatives": category_counts["false_negatives"],
                "precision": safe_ratio(
                    category_counts["true_positives"],
                    category_counts["true_positives"] + category_counts["false_positives"],
                ),
                "recall": safe_ratio(
                    category_counts["true_positives"],
                    category_counts["true_positives"] + category_counts["false_negatives"],
                ),
            }
            for category, category_counts in sorted(per_class.items())
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate authorized, YOLO-formatted images through VigilanceAI's real weapon detection pipeline."
    )
    parser.add_argument("--images", type=Path, required=True, help="Directory of authorized evaluation images.")
    parser.add_argument("--labels", type=Path, required=True, help="YOLO labels directory mirroring the image paths.")
    parser.add_argument("--classes", type=Path, required=True, help="UTF-8 class names, one label per line.")
    parser.add_argument("--model", type=Path, required=True, help="Independently licensed or authorized model weights.")
    parser.add_argument("--authorized-for-evaluation", action="store_true", required=True, help="Confirm that the dataset is authorized for this evaluation.")
    parser.add_argument("--confidence", type=float, default=0.65)
    parser.add_argument("--iou", type=float, default=0.50)
    parser.add_argument("--minimum-positive-images", type=int, default=25)
    parser.add_argument("--minimum-negative-images", type=int, default=25)
    parser.add_argument("--output", type=Path, help="Optional path for the JSON metrics report.")
    args = parser.parse_args()

    try:
        if not args.images.is_dir() or not args.labels.is_dir():
            raise ValueError("The images and labels paths must both be directories.")
        if not args.classes.is_file() or not args.model.is_file():
            raise ValueError("The class-name file and model weights must exist.")
        if not 0.05 <= args.confidence <= 0.99:
            raise ValueError("Confidence must be between 0.05 and 0.99.")
        if not 0.10 <= args.iou <= 0.95:
            raise ValueError("IoU threshold must be between 0.10 and 0.95.")
        if args.minimum_positive_images < 1 or args.minimum_negative_images < 1:
            raise ValueError("Minimum positive and negative image counts must be at least 1.")

        os.environ["WEAPON_MODEL_PATH"] = str(args.model.resolve())
        get_settings.cache_clear()
        registry = ModelRegistry()
        registry.load()
        if not registry.ready("weapon"):
            raise ValueError(f"The configured model is unavailable: {registry.health()['weapon_detection']['error']}")

        metrics = evaluate_dataset(
            images_dir=args.images,
            labels_dir=args.labels,
            class_names=read_class_names(args.classes),
            registry=registry,
            confidence=args.confidence,
            iou_threshold=args.iou,
            minimum_positive_images=args.minimum_positive_images,
            minimum_negative_images=args.minimum_negative_images,
        )
        report = {
            "model": args.model.name,
            "model_sha256": sha256_file(args.model),
            "method": "Object metrics use class-aware greedy IoU matching; frame FPR/FNR use any predicted weapon per image.",
            "metrics": metrics,
            "limitations": [
                "Evaluation results apply only to this authorized labeled dataset, model, confidence threshold, and IoU threshold.",
                "This report is not a substitute for independent legal review or deployment validation.",
            ],
        }
        serialized = json.dumps(report, indent=2, sort_keys=True)
        if args.output:
            args.output.write_text(serialized + "\n", encoding="utf-8")
        print(serialized)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
