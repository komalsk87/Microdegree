from __future__ import annotations

import asyncio
import os
import re
import threading
from pathlib import Path
from typing import Any

from schemas import VisionObservation

_PRICE_RE = re.compile(r"(?<!\d)\$?\s*(\d{1,3})[.,](\d{2})(?!\d)")


def parse_observed_price(text: str) -> float | None:
    """Return the first OCR-detected price-like value, if one is present."""
    match = _PRICE_RE.search(text)
    if match is None:
        return None
    return float(f"{match.group(1)}.{match.group(2)}")


class ShelfVision:
    """Run local OCR and a configurable Ultralytics object detector on each shelf image."""

    def __init__(
        self,
        model_weights: str | Path | None = None,
        confidence: float = 0.25,
    ) -> None:
        if not 0 <= confidence <= 1:
            raise ValueError("YOLO confidence must be between 0 and 1.")
        self.model_weights = str(model_weights or os.getenv("YOLO_MODEL", "yolo11n.pt"))
        self.confidence = confidence
        self._model: Any | None = None
        self._model_lock = threading.Lock()
        self._ocr_engine: Any | None = None
        self._ocr_lock = threading.Lock()

    def _read_ocr(self, image_path: Path) -> str:
        with self._ocr_lock:
            if self._ocr_engine is None:
                from rapidocr import RapidOCR

                self._ocr_engine = RapidOCR()
            result = self._ocr_engine(str(image_path))
        return "\n".join(text.strip() for text in (result.txts or []) if text.strip())

    def _load_model(self) -> Any:
        with self._model_lock:
            if self._model is None:
                from ultralytics import YOLO

                self._model = YOLO(self.model_weights)
            return self._model

    def _count_objects(self, image_path: Path) -> tuple[int, list[str]]:
        model = self._load_model()
        with self._model_lock:
            results = model.predict(
                source=str(image_path),
                conf=self.confidence,
                verbose=False,
            )
        if not results:
            return 0, []

        result = results[0]
        boxes = result.boxes
        if boxes is None or len(boxes) == 0:
            return 0, []
        labels: list[str] = []
        for class_id in boxes.cls.tolist():
            label = str(result.names[int(class_id)])
            labels.append(label)
        return len(boxes), labels

    async def inspect(
        self,
        sku: str,
        image_path: Path,
        image_file: str,
    ) -> VisionObservation:
        if not image_path.is_file():
            raise FileNotFoundError(f"Shelf image does not exist: {image_path}")
        ocr_text, (object_count, labels) = await asyncio.gather(
            asyncio.to_thread(self._read_ocr, image_path),
            asyncio.to_thread(self._count_objects, image_path),
        )
        return VisionObservation(
            sku=sku,
            image_file=image_file,
            ocr_text=ocr_text,
            object_count=object_count,
            detected_labels=labels,
            observed_price=parse_observed_price(ocr_text),
        )
