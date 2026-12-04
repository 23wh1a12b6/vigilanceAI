from __future__ import annotations

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

try:
    import onnxruntime as ort
except ImportError:
    ort = None


class PaddleRtdetrModelError(Exception):
    pass


class PaddleRtdetrOnnxModel:
    INPUT_SIZE = (640, 640)
    CONTRACT = "paddledetection-rtdetr-v1"
    LICENSE_REVIEW_ATTESTATION = "Operator reviewed training-code, trained-weight, and image-data terms for intended use."

    def __init__(self, path: Path) -> None:
        if ort is None:
            raise PaddleRtdetrModelError("ONNX Runtime is missing. Install the backend requirements.")
        sidecar_path = Path(f"{path}.json")
        if not sidecar_path.is_file():
            raise PaddleRtdetrModelError("RT-DETR ONNX requires its generated provenance and tensor-contract sidecar.")
        try:
            metadata = json.loads(sidecar_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raise PaddleRtdetrModelError("The RT-DETR ONNX sidecar is unavailable or invalid.") from None
        if not isinstance(metadata, dict) or metadata.get("contract") != self.CONTRACT:
            raise PaddleRtdetrModelError("The RT-DETR ONNX sidecar declares an unsupported model contract.")
        if metadata.get("input_size") != list(self.INPUT_SIZE):
            raise PaddleRtdetrModelError("The RT-DETR sidecar must declare a 640x640 input.")
        if metadata.get("trained_weights_license_review") != self.LICENSE_REVIEW_ATTESTATION:
            raise PaddleRtdetrModelError("Training-code, trained-weight, and image-data rights must be reviewed before use.")
        expected_sha256 = metadata.get("onnx_sha256")
        if not isinstance(expected_sha256, str) or len(expected_sha256) != 64:
            raise PaddleRtdetrModelError("The RT-DETR sidecar must pin the ONNX artifact SHA-256.")
        digest = hashlib.sha256()
        try:
            with Path(path).open("rb") as model_file:
                for chunk in iter(lambda: model_file.read(1024 * 1024), b""):
                    digest.update(chunk)
        except OSError:
            raise PaddleRtdetrModelError("The RT-DETR ONNX artifact could not be read for integrity validation.") from None
        if digest.hexdigest() != expected_sha256.casefold():
            raise PaddleRtdetrModelError("The RT-DETR ONNX artifact does not match its sidecar SHA-256.")
        names = metadata.get("class_names")
        if not isinstance(names, dict) or names != {"0": "gun", "1": "knife"}:
            raise PaddleRtdetrModelError("The RT-DETR sidecar must map exactly class 0 to gun and class 1 to knife.")
        self.names = {int(index): name for index, name in names.items()}
        self.metadata = metadata
        self.input_size = self.INPUT_SIZE

        try:
            self.session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        except Exception as error:
            raise PaddleRtdetrModelError(f"ONNX Runtime rejected the RT-DETR model ({type(error).__name__}).") from None

        inputs = {value.name: value for value in self.session.get_inputs()}
        outputs = {value.name: value for value in self.session.get_outputs()}
        required_inputs = {"image", "im_shape", "scale_factor"}
        required_outputs = {"bbox", "bbox_num"}
        if set(inputs) != required_inputs or set(outputs) != required_outputs:
            raise PaddleRtdetrModelError("The ONNX graph does not match PaddleDetection RT-DETR input/output names.")
        image_input = inputs["image"]
        if image_input.type != "tensor(float)" or image_input.shape != [1, 3, 640, 640]:
            raise PaddleRtdetrModelError("RT-DETR image input must be float32 [1,3,640,640].")
        for input_name in ("im_shape", "scale_factor"):
            model_input = inputs[input_name]
            if model_input.type != "tensor(float)" or model_input.shape != [1, 2]:
                raise PaddleRtdetrModelError(f"RT-DETR {input_name} input must be float32 [1,2].")
        bbox_output = outputs["bbox"]
        if bbox_output.type != "tensor(float)" or len(bbox_output.shape) not in (2, 3) or bbox_output.shape[-1] != 6:
            raise PaddleRtdetrModelError("RT-DETR bbox output must be float32 [N,6] or [1,N,6].")
        count_output = outputs["bbox_num"]
        if count_output.type not in ("tensor(int32)", "tensor(int64)") or len(count_output.shape) not in (1, 2):
            raise PaddleRtdetrModelError("RT-DETR bbox_num output must be an integer count tensor.")

        self.input_names = {name: name for name in required_inputs}
        self.output_names = ["bbox", "bbox_num"]
        self.output_shape = tuple(bbox_output.shape)
        self.count_type = count_output.type

    def predict(self, frame: np.ndarray, confidence: float) -> list[dict]:
        if (
            frame is None
            or not isinstance(frame, np.ndarray)
            or frame.ndim != 3
            or frame.shape[2] != 3
            or frame.dtype != np.uint8
        ):
            raise ValueError("RT-DETR detection expects a three-channel uint8 OpenCV image frame.")
        if not 0 <= confidence <= 1:
            raise ValueError("Detection confidence must be between 0 and 1.")

        height, width = frame.shape[:2]
        if height <= 0 or width <= 0:
            raise ValueError("Image frame dimensions must be positive.")
        input_width, input_height = self.INPUT_SIZE
        resized = cv2.resize(frame, (input_width, input_height), interpolation=cv2.INTER_CUBIC)
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        image = np.transpose(rgb.astype(np.float32) / 255.0, (2, 0, 1))[None, ...]
        im_shape = np.array([[input_height, input_width]], dtype=np.float32)
        scale_factor = np.array([[input_height / height, input_width / width]], dtype=np.float32)
        try:
            bbox_rows, bbox_counts = self.session.run(
                self.output_names,
                {"image": image, "im_shape": im_shape, "scale_factor": scale_factor},
            )
        except Exception as error:
            raise PaddleRtdetrModelError(f"RT-DETR ONNX inference failed ({type(error).__name__}).") from None

        rows = np.asarray(bbox_rows)
        if rows.ndim == 3:
            if rows.shape[0] != 1:
                raise PaddleRtdetrModelError("RT-DETR returned a batch size other than one.")
            rows = rows[0]
        if rows.ndim != 2 or rows.shape[1] != 6:
            raise PaddleRtdetrModelError("RT-DETR runtime output changed from the validated [N,6] bbox contract.")
        counts = np.asarray(bbox_counts).reshape(-1)
        if counts.size != 1:
            raise PaddleRtdetrModelError("RT-DETR returned an invalid bbox_num batch.")
        valid_count = int(counts[0])
        if valid_count < 0 or valid_count > rows.shape[0]:
            raise PaddleRtdetrModelError("RT-DETR returned a bbox_num value outside the bbox tensor bounds.")

        detections: list[dict] = []
        for row in rows[:valid_count]:
            if not np.isfinite(row).all():
                continue
            class_value, score, x1, y1, x2, y2 = map(float, row)
            class_index = int(round(class_value))
            if abs(class_value - class_index) > 1e-4 or class_index not in self.names:
                continue
            if score < confidence or not 0 <= score <= 1:
                continue
            x1 = min(float(width), max(0.0, x1))
            y1 = min(float(height), max(0.0, y1))
            x2 = min(float(width), max(0.0, x2))
            y2 = min(float(height), max(0.0, y2))
            if x2 <= x1 or y2 <= y1:
                continue
            detections.append({
                "category": self.names[class_index],
                "confidence": score,
                "bbox": [x1, y1, x2, y2],
            })
        return detections
