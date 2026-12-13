from __future__ import annotations

import asyncio
import csv
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from llm import summarize_shelf_evidence
from rag import InventoryRetriever
from schemas import (
    DailyReport,
    InventoryRow,
    ItemNarrative,
    PlanogramRow,
    Product,
    ReportItem,
    ShelfNarrative,
)
from vision import ShelfVision

PROJECT_DIR = Path(__file__).resolve().parent
load_dotenv(PROJECT_DIR / ".env")


def derive_alerts(
    *,
    observed_count: int,
    target_facings: int,
    on_hand: int,
    reorder_point: int,
    observed_price: float | None,
    expected_price: float,
) -> tuple[bool, bool, bool, bool]:
    shelf_restock = observed_count < target_facings and on_hand > 0
    reorder = on_hand <= reorder_point
    missing_price = observed_price is None
    price_mismatch = (
        observed_price is not None and abs(observed_price - expected_price) >= 0.01
    )
    return shelf_restock, reorder, missing_price, price_mismatch


def _read_models(path: Path, model_type: type[Product] | type[InventoryRow] | type[PlanogramRow]):
    if not path.is_file():
        raise FileNotFoundError(f"Required CSV file was not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    if not rows:
        raise ValueError(f"CSV file has no data rows: {path}")
    return [model_type.model_validate(row) for row in rows]


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f"{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            file.write(content)
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def render_markdown(report: DailyReport) -> str:
    lines = [
        f"# Shelf & Planogram Report — {report.report_date}",
        "",
        f"**Store:** {report.store_id}  ",
        f"**Generated:** {report.generated_at.isoformat()}",
        "",
        report.summary,
        "",
        "## Alerts",
        "",
        f"- Shelf restock alerts: **{report.total_shelf_restock_alerts}**",
        f"- Reorder alerts: **{report.total_reorder_alerts}**",
        f"- Missing price tags: **{report.total_missing_price_tags}**",
        f"- Price mismatches: **{report.total_price_mismatches}**",
        "",
        "## SKU checklist",
    ]
    for item in report.observations:
        lines.extend(
            [
                "",
                f"### {item.item_name} (`{item.sku}`)",
                f"- Department / location: {item.department} / aisle {item.aisle}, shelf {item.shelf}",
                f"- Vision count: {item.observed_count} / {item.target_facings} target facings "
                f"(YOLO labels: {', '.join(item.detected_labels) or 'none detected'})",
                f"- Stock: {item.on_hand} on hand; reorder point {item.reorder_point}",
                f"- Price tag: {'missing or unreadable' if item.missing_price_tag else f'${item.observed_price:.2f} detected'}",
                f"- Alerts: {', '.join(label for label, active in (('shelf restock', item.shelf_restock_alert), ('reorder', item.reorder_alert), ('missing price tag', item.missing_price_tag), ('price mismatch', item.price_mismatch_alert)) if active) or 'none'}",
                f"- Summary: {item.summary}",
                "- Checklist:",
                *(f"  - {task}" for task in item.checklist),
            ]
        )
        if item.reorder_note:
            lines.append(f"- Draft reorder note: {item.reorder_note}")
    lines.extend(["", "## Inventory RAG sources", ""])
    lines.extend(f"- {source}" for source in report.sources)
    lines.append("")
    return "\n".join(lines)


def _check_references(
    narrative: ShelfNarrative,
    expected_skus: set[str],
) -> dict[str, ItemNarrative]:
    narratives = {item.sku: item for item in narrative.items}
    if len(narratives) != len(narrative.items) or set(narratives) != expected_skus:
        raise ValueError("LLM response must contain exactly one narrative for each observed SKU.")
    return narratives


async def generate_daily_report(
    *,
    products_path: Path = PROJECT_DIR / "data" / "products.csv",
    inventory_path: Path = PROJECT_DIR / "data" / "inventory.csv",
    planogram_path: Path = PROJECT_DIR / "data" / "planogram.csv",
    images_dir: Path = PROJECT_DIR / "data" / "images",
    reports_dir: Path = PROJECT_DIR / "reports",
    vector_dir: Path = PROJECT_DIR / "vector_db",
    timezone_name: str | None = None,
) -> DailyReport:
    timezone_name = timezone_name or os.getenv("STORE_TIMEZONE", "Asia/Kolkata")
    timezone = ZoneInfo(timezone_name)
    products_list = _read_models(products_path, Product)
    inventory_list = _read_models(inventory_path, InventoryRow)
    planograms = _read_models(planogram_path, PlanogramRow)
    products = {item.sku: item for item in products_list}
    inventory = {item.sku: item for item in inventory_list}
    if len(products) != len(products_list) or len(inventory) != len(inventory_list):
        raise ValueError("Product and inventory CSV files must not contain duplicate SKUs.")

    for planogram in planograms:
        if planogram.sku not in products or planogram.sku not in inventory:
            raise ValueError(f"SKU {planogram.sku} is missing from products.csv or inventory.csv.")
    if len({row.sku for row in planograms}) != len(planograms):
        raise ValueError("planogram.csv must contain one shelf image row per SKU.")

    store_ids = {row.store_id for row in planograms}
    if len(store_ids) != 1:
        raise ValueError("Each daily report must contain planogram rows for exactly one store.")

    retriever = InventoryRetriever(vector_dir)
    retriever.index(products, inventory, planograms)
    vision = ShelfVision()
    semaphore = asyncio.Semaphore(4)

    async def inspect_row(row: PlanogramRow):
        async with semaphore:
            observation = await vision.inspect(
                sku=row.sku,
                image_path=images_dir / row.image_file,
                image_file=row.image_file,
            )
        context = await retriever.retrieve(
            row.sku,
            f"{products[row.sku].item_name} shelf stock and planogram",
            row.store_id,
        )
        return row, observation, context

    inspected = await asyncio.gather(*(inspect_row(row) for row in planograms))
    evidence = []
    for row, observation, context in inspected:
        evidence.append(
            {
                "product": products[row.sku].model_dump(),
                "inventory": inventory[row.sku].model_dump(),
                "planogram": row.model_dump(),
                "vision": observation.model_dump(),
                "retrieved_inventory_context": context,
            }
        )

    narrative = await summarize_shelf_evidence(evidence)
    narrative_by_sku = _check_references(narrative, {row.sku for row in planograms})
    report_items: list[ReportItem] = []
    for row, observation, context in inspected:
        product = products[row.sku]
        stock = inventory[row.sku]
        item_narrative = narrative_by_sku[row.sku]
        shelf_restock_alert, reorder_alert, missing_price_tag, price_mismatch_alert = derive_alerts(
            observed_count=observation.object_count,
            target_facings=row.target_facings,
            on_hand=stock.on_hand,
            reorder_point=stock.reorder_point,
            observed_price=observation.observed_price,
            expected_price=row.expected_price,
        )
        checklist = list(item_narrative.checklist)
        if shelf_restock_alert:
            checklist.insert(0, f"Restock the shelf toward {row.target_facings} facings.")
        if missing_price_tag:
            checklist.append("Verify and replace the shelf price tag.")
        elif price_mismatch_alert:
            checklist.append(
                f"Verify the shelf price; OCR detected ${observation.observed_price:.2f} "
                f"but the planogram lists ${row.expected_price:.2f}."
            )
        if reorder_alert:
            checklist.append(f"Prepare a purchase order; stock is at or below {stock.reorder_point}.")
        report_items.append(
            ReportItem(
                sku=row.sku,
                item_name=product.item_name,
                department=product.department,
                store_id=row.store_id,
                aisle=row.aisle,
                shelf=row.shelf,
                image_file=row.image_file,
                target_facings=row.target_facings,
                observed_count=observation.object_count,
                detected_labels=observation.detected_labels,
                on_hand=stock.on_hand,
                reorder_point=stock.reorder_point,
                expected_price=row.expected_price,
                observed_price=observation.observed_price,
                missing_price_tag=missing_price_tag,
                price_mismatch_alert=price_mismatch_alert,
                shelf_restock_alert=shelf_restock_alert,
                reorder_alert=reorder_alert,
                summary=item_narrative.summary,
                checklist=list(dict.fromkeys(checklist)),
                reorder_note=item_narrative.reorder_note if reorder_alert else "",
                rag_context=context,
            )
        )

    now = datetime.now(timezone)
    report = DailyReport(
        report_date=now.date().isoformat(),
        generated_at=now,
        store_id=next(iter(store_ids)),
        summary=narrative.summary,
        observations=report_items,
        total_shelf_restock_alerts=sum(item.shelf_restock_alert for item in report_items),
        total_reorder_alerts=sum(item.reorder_alert for item in report_items),
        total_missing_price_tags=sum(item.missing_price_tag for item in report_items),
        total_price_mismatches=sum(item.price_mismatch_alert for item in report_items),
        sources=[
            f"products: {products_path.name}",
            f"stock: {inventory_path.name}",
            f"planogram: {planogram_path.name}",
            "inventory facts retrieved from persistent Chroma vector database",
        ],
    )
    daily_dir = reports_dir / report.report_date
    _atomic_write(
        daily_dir / "report.json",
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2),
    )
    _atomic_write(daily_dir / "report.md", render_markdown(report))
    return report
