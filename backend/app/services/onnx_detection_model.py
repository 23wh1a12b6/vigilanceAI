from __future__ import annotations

import ast
import json
from pathlib import Path

import cv2
import numpy as np

try:
    import onnxruntime as ort
except ImportError:
    ort = None


class OnnxModelError(Exception):
    pass


class OnnxDetectionModel:
    def __init__(self, path: Path) -> None:
        if ort is None:
            raise OnnxModelError("ONNX Runtime is missing. Install the backend requirements.")
        try:
            self.session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        except Exception as error:
            raise OnnxModelError(f"ONNX Runtime rejected the model ({type(error).__name__}).") from None

        inputs = self.session.get_inputs()
        outputs = self.session.get_outputs()
        if len(inputs) != 1 or len(outputs) != 1:
            raise OnnxModelError("The ONNX model must expose one image input and one detection output.")

        model_input = inputs[0]
        if model_input.type != "tensor(float)" or model_input.shape != [1, 3, 640, 640]:
            raise OnnxModelError("The ONNX model must accept float32 NCHW images at 640x640 pixels.")
        self.input_name = model_input.name
        self.input_size = (640, 640)

        metadata = self.session.get_modelmeta().custom_metadata_map
        self.metadata = dict(metadata)
        self.names = self._read_names(metadata.get("names", ""))
        if not self.names:
            raise OnnxModelError("The ONNX model does not declare class names in its metadata.")

        output = outputs[0]
        if output.type != "tensor(float)" or len(output.shape) != 3:
            raise OnnxModelError("The ONNX model output is not a supported float32 detection tensor.")
        expected_channels = 4 + len(self.names)
        if output.shape[0] != 1 or output.shape[1] != expected_channels or output.shape[2] is None:
            raise OnnxModelError("The ONNX output shape does not match its declared class labels.")
        self.output_name = output.name
        self.output_shape = tuple(output.shape)

    @staticmethod
    def _read_names(raw_names: str) -> dict[int, str]:
        try:
            value = ast.literal_eval(raw_names)
        except (ValueError, SyntaxError):
            try:
                value = json.loads(raw_names)
            except (ValueError, TypeError):
                return {}
        if not isinstance(value, dict):
            return {}
        names: dict[int, str] = {}
        for index, name in value.items():
            try:
                class_index = int(index)
            except (TypeError, ValueError):
                continue
            if isinstance(name, str) and name.strip():
                names[class_index] = name.strip()
        return names

    def predict(self, frame, confidence: float) -> list[dict]:
        if (
            frame is None
            or not isinstance(frame, np.ndarray)
            or frame.ndim != 3
            or frame.shape[2] != 3
            or frame.dtype != np.uint8
        ):
            raise ValueError("ONNX detection expects a three-channel uint8 OpenCV image frame.")

        input_tensor, scale, pad_left, pad_top = self._preprocess(frame)
        raw_output = self.session.run([self.output_name], {self.input_name: input_tensor})[0]
        if raw_output.shape != self.output_shape:
            raise OnnxModelError("The ONNX runtime output changed from its validated shape.")

        predictions = raw_output[0].T
        class_scores = predictions[:, 4:]
        class_indices = class_scores.argmax(axis=1)
        scores = class_scores[np.arange(class_scores.shape[0]), class_indices]
        height, width = frame.shape[:2]
        detections: list[dict] = []

        for class_index, label in self.names.items():
            candidate_indices = np.flatnonzero((class_indices == class_index) & (scores >= confidence))
            if not candidate_indices.size:
                continue
            if candidate_indices.size > 300:
                top_candidates = np.argpartition(scores[candidate_indices], -300)[-300:]
                candidate_indices = candidate_indices[top_candidates]

            boxes: list[list[float]] = []
            valid_indices: list[int] = []
            for candidate_index in candidate_indices:
                center_x, center_y, box_width, box_height = predictions[candidate_index, :4]
                x1 = max(0.0, (float(center_x - box_width / 2) - pad_left) / scale)
                y1 = max(0.0, (float(center_y - box_height / 2) - pad_top) / scale)
                x2 = min(float(width), (float(center_x + box_width / 2) - pad_left) / scale)
                y2 = min(float(height), (float(center_y + box_height / 2) - pad_top) / scale)
                if x2 <= x1 or y2 <= y1:
                    continue
                boxes.append([x1, y1, x2 - x1, y2 - y1])
                valid_indices.append(int(candidate_index))

            if not boxes:
                continue
            selected = cv2.dnn.NMSBoxes(boxes, scores[valid_indices].tolist(), confidence, 0.5)
            if selected is None or len(selected) == 0:
                continue
            for selected_index in np.asarray(selected).reshape(-1):
                candidate_index = valid_indices[int(selected_index)]
                box = boxes[int(selected_index)]
                detections.append({
                    "category": label,
                    "confidence": float(scores[candidate_index]),
                    "bbox": [box[0], box[1], box[0] + box[2], box[1] + box[3]],
                })

        return detections

    def _preprocess(self, frame: np.ndarray) -> tuple[np.ndarray, float, int, int]:
        height, width = frame.shape[:2]
        if height <= 0 or width <= 0:
            raise ValueError("Image frame dimensions must be positive.")

        input_height, input_width = self.input_size
        scale = min(input_width / width, input_height / height)
        resized_width = int(round(width * scale))
        resized_height = int(round(height * scale))
        pad_left = int(round((input_width - resized_width) / 2 - 0.1))
        pad_top = int(round((input_height - resized_height) / 2 - 0.1))
        resized = cv2.resize(frame, (resized_width, resized_height), interpolation=cv2.INTER_LINEAR)
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        canvas = np.full((input_height, input_width, 3), 114, dtype=np.uint8)
        canvas[pad_top:pad_top + resized_height, pad_left:pad_left + resized_width] = rgb
        tensor = np.transpose(canvas.astype(np.float32) / 255.0, (2, 0, 1))[None, ...]
        return tensor, scale, pad_left, pad_top
