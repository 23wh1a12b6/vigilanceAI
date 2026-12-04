from __future__ import annotations


class ExpressionAnalysis:
    """Expression estimates stay disabled until a separate reviewed model is configured."""

    enabled = False

    @staticmethod
    def status() -> dict[str, object]:
        return {
            "purpose": "Optional facial-expression classification; not a safety signal",
            "status": "disabled",
            "model_loaded": False,
            "supported_classes": [],
            "confidence_threshold": None,
            "last_successful_inference": None,
            "error": "Disabled by default; expressions never create alerts or imply intent.",
        }
