from __future__ import annotations

import argparse
import csv
import json
import math
import re
from collections import defaultdict
from pathlib import Path

from PIL import Image


ALLOWED_OPEN_IMAGES_LICENSE = "https://creativecommons.org/licenses/by/2.0"
SPLITS = ("train", "validation", "test")
CLASS_NAMES = ("gun", "knife", "other")


def normalize_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def weapon_group_for_name(value: str) -> str | None:
    name = normalize_name(value)
    if name in {"firearm", "gun", "handgun", "pistol", "revolver", "rifle", "shotgun"}:
        return "gun"
    if name in {"blade", "dagger", "knife", "kitchenknife", "sword"}:
        return "knife"
    return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Prepare rights-filtered Open Images bounding boxes for RT-DETR training and held-out evaluation."
    )
    parser.add_argument("--class-descriptions", type=Path, required=True, help="Official boxable class descriptions CSV.")
    parser.add_argument("--image-labels", action="append", required=True, metavar="SPLIT=CSV", help="Human-verified image labels for each split.")
    parser.add_argument("--boxes", action="append", required=True, metavar="SPLIT=CSV", help="Bounding-box annotations for each split.")
    parser.add_argument("--image-metadata", action="append", required=True, metavar="[SPLIT=]CSV", help="Official per-split images.csv files as SPLIT=CSV, or one combined metadata CSV.")
    parser.add_argument("--images-root", type=Path, required=True, help="Downloaded Open Images tree containing train/, validation/, and test/ image folders.")
    parser.add_argument("--output", type=Path, required=True, help="Output directory for COCO annotations, evaluation labels, and attribution manifests.")
    parser.add_argument("--rights-reviewed", action="store_true", required=True, help="Attest that each included image's license and source landing page have been reviewed for this use.")
    parser.add_argument("--allowed-license", action="append", default=[], help="Additional exact license URLs reviewed and approved for this project. Defaults to CC BY 2.0 only.")
    return parser.parse_args()


def parse_split_files(values: list[str], argument_name: str) -> dict[str, Path]:
    output: dict[str, Path] = {}
    for value in values:
        split, separator, raw_path = value.partition("=")
        if not separator or split not in SPLITS or not raw_path:
            raise ValueError(f"{argument_name} entries must use SPLIT=CSV for train, validation, or test.")
        if split in output:
            raise ValueError(f"{argument_name} contains duplicate split {split!r}.")
        output[split] = Path(raw_path).expanduser().resolve()
    missing = set(SPLITS) - set(output)
    if missing:
        raise ValueError(f"{argument_name} is missing split(s): {', '.join(sorted(missing))}.")
    return output


def read_weapon_classes(path: Path) -> tuple[dict[str, str], dict[str, str], set[str]]:
    classes: dict[str, str] = {}
    descriptions: dict[str, str] = {}
    ambiguous_weapon_mids: set[str] = set()
    with path.open(newline="", encoding="utf-8-sig") as source:
        for row in csv.DictReader(source):
            mid = row.get("LabelName", "").strip()
            description = row.get("DisplayName", "").strip()
            group = weapon_group_for_name(description)
            if mid and group:
                classes[mid] = group
                descriptions[mid] = description
            elif mid and normalize_name(description) in {"weapon", "weapons"}:
                ambiguous_weapon_mids.add(mid)
    groups = set(classes.values())
    if groups != {"gun", "knife"}:
        raise ValueError("The class-description CSV must contain recognized firearm and knife box classes.")
    return classes, descriptions, ambiguous_weapon_mids


def read_verified_labels(
    path: Path,
    target_mids: set[str],
    ambiguous_weapon_mids: set[str],
) -> tuple[dict[str, dict[str, int]], set[str]]:
    labels: dict[str, dict[str, int]] = defaultdict(dict)
    ambiguous_positive_images: set[str] = set()
    with path.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        for row in reader:
            if row.get("Source", "").strip() != "verification":
                continue
            mid = row.get("LabelName", "").strip()
            if mid not in target_mids and mid not in ambiguous_weapon_mids:
                continue
            try:
                confidence = int(row.get("Confidence", ""))
            except ValueError:
                continue
            image_id = row["ImageID"].strip()
            if mid in ambiguous_weapon_mids and confidence == 1:
                ambiguous_positive_images.add(image_id)
            elif mid in target_mids and confidence in (0, 1):
                labels[image_id][mid] = confidence
    return labels, ambiguous_positive_images


def read_image_metadata(path: Path, candidate_ids: set[str], allowed_licenses: set[str]) -> dict[str, dict[str, str]]:
    metadata: dict[str, dict[str, str]] = {}
    with path.open(newline="", encoding="utf-8-sig") as source:
        for row in csv.DictReader(source):
            image_id = row.get("ImageID", "").strip()
            if image_id not in candidate_ids:
                continue
            license_url = row.get("License", "").strip().rstrip("/")
            landing_url = row.get("OriginalLandingURL", "").strip()
            rotation_value = row.get("Rotation", "").strip().casefold()
            try:
                rotation = float(rotation_value)
            except ValueError:
                continue
            if (
                license_url not in allowed_licenses
                or not landing_url.startswith("https://")
                or not math.isfinite(rotation)
                or rotation % 360 != 0
            ):
                continue
            metadata[image_id] = {
                "license": license_url,
                "landing_url": landing_url,
                "author": row.get("Author", "").strip(),
                "title": row.get("Title", "").strip(),
                "rotation": rotation_value,
            }
    return metadata


def normalized_xywh(row: dict[str, str]) -> list[float] | None:
    try:
        xmin, xmax = float(row["XMin"]), float(row["XMax"])
        ymin, ymax = float(row["YMin"]), float(row["YMax"])
    except (KeyError, ValueError):
        return None
    if not all(math.isfinite(value) for value in (xmin, xmax, ymin, ymax)):
        return None
    if not (0 <= xmin < xmax <= 1 and 0 <= ymin < ymax <= 1):
        return None
    return [xmin, ymin, xmax - xmin, ymax - ymin]


def read_boxes(
    path: Path,
    candidate_ids: set[str],
    target_classes: dict[str, str],
    ambiguous_weapon_mids: set[str],
) -> tuple[dict[str, list[dict]], set[str], set[str]]:
    annotations: dict[str, list[dict]] = defaultdict(list)
    grouped_weapon_images: set[str] = set()
    ambiguous_weapon_images: set[str] = set()
    with path.open(newline="", encoding="utf-8-sig") as source:
        for row in csv.DictReader(source):
            image_id = row.get("ImageID", "").strip()
            if image_id not in candidate_ids:
                continue
            box = normalized_xywh(row)
            if box is None:
                continue
            mid = row.get("LabelName", "").strip()
            group = target_classes.get(mid)
            if mid in ambiguous_weapon_mids:
                ambiguous_weapon_images.add(image_id)
                continue
            if group and row.get("IsGroupOf", "0").strip() == "1":
                grouped_weapon_images.add(image_id)
                continue
            if group:
                category_id = 1 if group == "gun" else 2
                annotations[image_id].append({"bbox": box, "category_id": category_id, "mid": mid})
            else:
                annotations[image_id].append({"bbox": box, "category_id": 3, "mid": mid})
    return annotations, grouped_weapon_images, ambiguous_weapon_images


def write_split(
    *,
    split: str,
    box_file: Path,
    labels: dict[str, dict[str, int]],
    target_classes: dict[str, str],
    ambiguous_weapon_mids: set[str],
    metadata: dict[str, dict[str, str]],
    images_root: Path,
    output_root: Path,
) -> dict:
    target_mids = set(target_classes)
    candidates = {
        image_id: values
        for image_id, values in labels.items()
        if target_mids.issubset(values)
    }
    metadata = read_image_metadata_for_candidates(metadata, candidates)
    candidate_ids = set(metadata)
    boxes_by_image, grouped_weapon_images, ambiguous_weapon_images = read_boxes(
        box_file, candidate_ids, target_classes, ambiguous_weapon_mids
    )

    license_urls = sorted({row["license"] for row in metadata.values()})
    license_ids = {url: index for index, url in enumerate(license_urls, start=1)}
    coco = {
        "info": {"description": "Open Images weapon-only subset; image licenses are recorded per image."},
        "licenses": [
            {"id": license_ids[url], "name": url, "url": url}
            for url in license_urls
        ],
        "images": [],
        "annotations": [],
        "categories": [{"id": 1, "name": "gun"}, {"id": 2, "name": "knife"}],
    }
    label_dir = output_root / "evaluation" / "labels" / split
    label_dir.mkdir(parents=True, exist_ok=True)
    attribution_path = output_root / "attribution" / f"{split}.csv"
    attribution_path.parent.mkdir(parents=True, exist_ok=True)

    included = 0
    positive_images = 0
    negative_images = 0
    weapon_boxes = 0
    other_boxes = 0
    annotation_id = 1
    with attribution_path.open("w", newline="", encoding="utf-8") as attribution_file:
        attribution_writer = csv.DictWriter(
            attribution_file,
            fieldnames=["ImageID", "License", "OriginalLandingURL", "Author", "Title", "Rotation"],
        )
        attribution_writer.writeheader()
        for image_id in sorted(candidate_ids):
            image_labels = candidates[image_id]
            positive_mids = {mid for mid, value in image_labels.items() if value == 1}
            if image_id in grouped_weapon_images or image_id in ambiguous_weapon_images:
                continue
            image_boxes = boxes_by_image.get(image_id, [])
            annotated_mids = {item["mid"] for item in image_boxes if item["category_id"] in (1, 2)}
            if not positive_mids.issubset(annotated_mids):
                continue
            relative_image = Path(split) / f"{image_id}.jpg"
            image_path = images_root / relative_image
            if not image_path.is_file():
                continue

            license_row = metadata[image_id]
            has_weapon = any(item["category_id"] in (1, 2) for item in image_boxes)
            if has_weapon != bool(positive_mids):
                continue
            image_numeric_id = int(image_id, 16)
            with Image.open(image_path) as image:
                image_width, image_height = image.size
            if image_width <= 0 or image_height <= 0:
                continue
            coco["images"].append({
                "id": image_numeric_id,
                "file_name": f"{image_id}.jpg",
                "width": image_width,
                "height": image_height,
                "license": license_ids[license_row["license"]],
                "open_images_id": image_id,
            })
            eval_lines: list[str] = []
            for item in image_boxes:
                normalized_x, normalized_y, normalized_width, normalized_height = item["bbox"]
                center_x = normalized_x + normalized_width / 2
                center_y = normalized_y + normalized_height / 2
                if item["category_id"] in (1, 2):
                    eval_index = item["category_id"] - 1
                    pixel_box = [
                        normalized_x * image_width,
                        normalized_y * image_height,
                        normalized_width * image_width,
                        normalized_height * image_height,
                    ]
                    coco["annotations"].append({
                        "id": annotation_id,
                        "image_id": image_numeric_id,
                        "category_id": item["category_id"],
                        "bbox": pixel_box,
                        "area": pixel_box[2] * pixel_box[3],
                        "iscrowd": 0,
                    })
                    annotation_id += 1
                    weapon_boxes += 1
                else:
                    eval_index = 2
                    other_boxes += 1
                eval_lines.append(
                    f"{eval_index} {center_x:.8f} {center_y:.8f} {normalized_width:.8f} {normalized_height:.8f}"
                )
            if has_weapon:
                positive_images += 1
            else:
                negative_images += 1
            label_path = label_dir / f"{image_id}.txt"
            label_path.write_text("\n".join(eval_lines) + ("\n" if eval_lines else ""), encoding="utf-8")
            attribution_writer.writerow({
                "ImageID": image_id,
                "License": license_row["license"],
                "OriginalLandingURL": license_row["landing_url"],
                "Author": license_row["author"],
                "Title": license_row["title"],
                "Rotation": license_row["rotation"],
            })
            included += 1

    coco_path = output_root / "annotations" / f"instances_{split}.json"
    coco_path.parent.mkdir(parents=True, exist_ok=True)
    coco_path.write_text(json.dumps(coco, separators=(",", ":")), encoding="utf-8")
    return {
        "images": included,
        "positive_images": positive_images,
        "negative_images": negative_images,
        "weapon_boxes": weapon_boxes,
        "other_box_annotations": other_boxes,
        "annotations": str(coco_path),
        "attribution_manifest": str(attribution_path),
        "evaluation_labels": str(label_dir),
    }


def read_image_metadata_for_candidates(
    metadata: dict[str, dict[str, str]], candidates: dict[str, dict[str, int]]
) -> dict[str, dict[str, str]]:
    return {image_id: metadata[image_id] for image_id in candidates if image_id in metadata}


def main() -> int:
    args = parse_args()
    labels_by_split = parse_split_files(args.image_labels, "--image-labels")
    boxes_by_split = parse_split_files(args.boxes, "--boxes")
    if not args.images_root.is_dir():
        raise SystemExit(f"Images root does not exist: {args.images_root}")
    if not args.class_descriptions.is_file():
        raise SystemExit("The class-descriptions CSV file must exist.")
    if len(args.image_metadata) == 1 and "=" not in args.image_metadata[0]:
        combined_metadata_file = Path(args.image_metadata[0]).expanduser().resolve()
        if not combined_metadata_file.is_file():
            raise SystemExit("The combined image metadata CSV file must exist.")
        metadata_files = None
    else:
        combined_metadata_file = None
        metadata_files = parse_split_files(args.image_metadata, "--image-metadata")
        if any(not path.is_file() for path in metadata_files.values()):
            raise SystemExit("Every split-specific image metadata CSV file must exist.")

    target_classes, class_descriptions, ambiguous_weapon_mids = read_weapon_classes(args.class_descriptions)
    allowed_licenses = {ALLOWED_OPEN_IMAGES_LICENSE, *(value.rstrip("/") for value in args.allowed_license)}
    output_root = args.output.expanduser().resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    reports: dict[str, dict] = {}
    candidate_metadata: dict[str, dict[str, dict[str, str]]] = {}
    verified_labels: dict[str, dict[str, dict[str, int]]] = {}
    complete_ids_by_split: dict[str, set[str]] = {}
    ambiguous_label_exclusions: dict[str, int] = {}

    for split in SPLITS:
        labels, ambiguous_positive_images = read_verified_labels(
            labels_by_split[split], set(target_classes), ambiguous_weapon_mids
        )
        verified_labels[split] = labels
        complete_ids_by_split[split] = {
            image_id
            for image_id, values in labels.items()
            if set(target_classes).issubset(values) and image_id not in ambiguous_positive_images
        }
        ambiguous_label_exclusions[split] = len(ambiguous_positive_images)

    if combined_metadata_file is not None:
        all_complete_ids = set.union(*complete_ids_by_split.values())
        complete_metadata = read_image_metadata(combined_metadata_file, all_complete_ids, allowed_licenses)
        for split in SPLITS:
            candidate_metadata[split] = read_image_metadata_for_candidates(
                complete_metadata,
                {image_id: {} for image_id in complete_ids_by_split[split]},
            )
    else:
        for split in SPLITS:
            candidate_metadata[split] = read_image_metadata(
                metadata_files[split], complete_ids_by_split[split], allowed_licenses
            )

    for split in SPLITS:
        reports[split] = write_split(
            split=split,
            box_file=boxes_by_split[split],
            labels=verified_labels[split],
            target_classes=target_classes,
            ambiguous_weapon_mids=ambiguous_weapon_mids,
            metadata=candidate_metadata[split],
            images_root=args.images_root.expanduser().resolve(),
            output_root=output_root,
        )
        reports[split]["ambiguous_verified_weapon_images_excluded"] = ambiguous_label_exclusions[split]

    (output_root / "evaluation" / "classes.txt").write_text("\n".join(CLASS_NAMES) + "\n", encoding="utf-8")
    (output_root / "images_root.txt").write_text(str(args.images_root.expanduser().resolve()) + "\n", encoding="utf-8")
    manifest = {
        "dataset": "Open Images V7",
        "dataset_source": "https://storage.googleapis.com/openimages/web/index.html",
        "annotation_license": "CC BY 4.0; preserve Open Images attribution when redistributing annotations.",
        "image_license_policy": "Only exact, allowlisted per-image license URLs are included; each source URL, author, and orientation is in attribution/.",
        "rights_review_attested": bool(args.rights_reviewed),
        "class_mapping": {
            mid: {"source_class": class_descriptions[mid], "app_class": group}
            for mid, group in target_classes.items()
        },
        "class_names_file": str(output_root / "evaluation" / "classes.txt"),
        "splits": reports,
        "limitations": [
            "Images without human-verified positive or negative labels for every mapped weapon class are excluded.",
            "Images with non-zero or unknown Open Images rotation metadata are excluded to keep boxes aligned without implicit orientation transforms.",
            "Weapon group-of boxes and generic Weapon boxes are excluded because their instances cannot be assigned reliably to gun versus knife.",
            "Open Images image-level verification is not a substitute for per-image legal review; confirm each attribution manifest before use or redistribution.",
        ],
    }
    (output_root / "data_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(reports, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
