from __future__ import annotations

from datetime import datetime
from pathlib import PurePath, PureWindowsPath

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Product(StrictModel):
    sku: str = Field(min_length=1)
    item_name: str = Field(min_length=1)
    department: str = Field(min_length=1)
    brand: str = ""


class InventoryRow(StrictModel):
    sku: str = Field(min_length=1)
    on_hand: int = Field(ge=0)
    reorder_point: int = Field(ge=0)
    case_pack: int = Field(default=1, ge=1)


class PlanogramRow(StrictModel):
    sku: str = Field(min_length=1)
    store_id: str = Field(min_length=1)
    aisle: str = Field(min_length=1)
    shelf: str = Field(min_length=1)
    target_facings: int = Field(ge=0)
    expected_price: float = Field(ge=0)
    image_file: str = Field(min_length=1)

    @field_validator("image_file")
    @classmethod
    def require_image_basename(cls, value: str) -> str:
        if PurePath(value).name != value or PureWindowsPath(value).name != value:
            raise ValueError("image_file must be a filename inside the configured images folder.")
        return value


class VisionObservation(StrictModel):
    sku: str
    image_file: str
    ocr_text: str
    object_count: int = Field(ge=0)
    detected_labels: list[str]
    observed_price: float | None = Field(default=None, ge=0)


class ItemNarrative(StrictModel):
    sku: str
    summary: str
    checklist: list[str]
    reorder_note: str


class ShelfNarrative(StrictModel):
    summary: str
    items: list[ItemNarrative]


class ReportItem(StrictModel):
    sku: str
    item_name: str
    department: str
    store_id: str
    aisle: str
    shelf: str
    image_file: str
    target_facings: int
    observed_count: int
    detected_labels: list[str]
    on_hand: int
    reorder_point: int
    expected_price: float
    observed_price: float | None
    missing_price_tag: bool
    price_mismatch_alert: bool
    shelf_restock_alert: bool
    reorder_alert: bool
    summary: str
    checklist: list[str]
    reorder_note: str
    rag_context: list[str]


class DailyReport(StrictModel):
    report_date: str
    generated_at: datetime
    store_id: str
    summary: str
    observations: list[ReportItem]
    total_shelf_restock_alerts: int = Field(ge=0)
    total_reorder_alerts: int = Field(ge=0)
    total_missing_price_tags: int = Field(ge=0)
    total_price_mismatches: int = Field(ge=0)
    sources: list[str]
