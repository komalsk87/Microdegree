from __future__ import annotations

import asyncio
import json

import pandas as pd
import streamlit as st

from pipeline import PROJECT_DIR, generate_daily_report

REPORTS_DIR = PROJECT_DIR / "reports"

st.set_page_config(page_title="Shelf anomaly report", page_icon="🛒", layout="wide")
st.title("Shelf & Planogram Anomaly Reporter")
st.caption("Computer-vision evidence, inventory retrieval, and manager-ready daily checklists.")
st.info(
    "Counts and price-tag observations are model-derived evidence. Review detections against "
    "the shelf images before acting; restock and reorder alerts use explicit inventory thresholds."
)

if st.button("Generate today's report", type="primary"):
    with st.spinner("Running OCR, object detection, inventory retrieval, and LLM summary..."):
        report = asyncio.run(generate_daily_report())
    st.success(f"Saved the report for {report.report_date}.")

report_files = sorted(REPORTS_DIR.glob("*/report.json"), reverse=True) if REPORTS_DIR.exists() else []
if not report_files:
    st.warning("No daily report exists yet. Configure the models and generate the first report.")
    st.stop()

report_path = report_files[0]
data = json.loads(report_path.read_text(encoding="utf-8"))
st.subheader(f"{data['store_id']} — {data['report_date']}")
st.write(data["summary"])
metric_columns = st.columns(4)
metric_columns[0].metric("Shelf restock", data["total_shelf_restock_alerts"])
metric_columns[1].metric("Reorder", data["total_reorder_alerts"])
metric_columns[2].metric("Missing price tags", data["total_missing_price_tags"])
metric_columns[3].metric("Price mismatches", data["total_price_mismatches"])

items = data["observations"]
frame = pd.DataFrame(
    [
        {
            "SKU": item["sku"],
            "Item": item["item_name"],
            "Department": item["department"],
            "Location": f"Aisle {item['aisle']} / shelf {item['shelf']}",
            "Vision count": item["observed_count"],
            "Target facings": item["target_facings"],
            "On hand": item["on_hand"],
            "Shelf restock": item["shelf_restock_alert"],
            "Reorder": item["reorder_alert"],
            "Missing price": item["missing_price_tag"],
            "Price mismatch": item["price_mismatch_alert"],
        }
        for item in items
    ]
)
st.dataframe(frame, use_container_width=True, hide_index=True)

for item in items:
    with st.expander(f"{item['item_name']} ({item['sku']})"):
        image_path = PROJECT_DIR / "data" / "images" / item["image_file"]
        if image_path.is_file():
            st.image(str(image_path), caption=item["image_file"], width=600)
        st.write(item["summary"])
        st.markdown("**Manager checklist**")
        for task in item["checklist"]:
            st.markdown(f"- {task}")
        if item["reorder_note"]:
            st.markdown(f"**Draft reorder note:** {item['reorder_note']}")
        st.caption("Retrieved SKU context: " + " | ".join(item["rag_context"]))

st.download_button(
    "Download Markdown report",
    data=(report_path.parent / "report.md").read_text(encoding="utf-8"),
    file_name=f"shelf-report-{data['report_date']}.md",
    mime="text/markdown",
)
