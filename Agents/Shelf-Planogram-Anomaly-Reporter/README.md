# Shelf & Planogram Anomaly Reporter

An async, image-driven shelf audit demo. It reads product, stock, and planogram CSVs; runs OCR and YOLO object detection against every configured shelf image; retrieves related SKU/department/stock facts from a persistent Chroma vector database; and asks a LangChain/Groq model for a validated plain-English checklist and draft reorder note. Each run writes JSON and Markdown reports for the local store date.

The bundled shelf photos are the full original Wikimedia Commons images under Creative Commons licenses; credits and license links are in `data/image_sources.csv`. The associated stock and planogram quantities are illustrative, not the photographed stores' live inventory. These are static sample photos, not a live camera feed. For production, connect an approved SKU inventory feed and use detector weights trained for the store's products and camera angles.

## Project layout

```text
data/
  products.csv        SKU, item name, department, brand
  inventory.csv       on-hand quantity, reorder point, case pack
  planogram.csv       store location, target facings, price, image filename
  images/             original sample shelf scan photos
reports/              daily JSON + Markdown output (created on run)
vector_db/             persistent Chroma database (created on run)
```

Each planogram row points to one image file. The sample SKUs are aligned to products visible in the selected shelf photos. OCR text is used for visible price evidence, while YOLO counts detected objects and reports its labels. The YOLO count is generic unless `YOLO_MODEL` points to a retail/SKU-specific model.

## Setup

Use Python 3.11+ in a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

OCR uses RapidOCR with the ONNX Runtime CPU backend; no external Tesseract executable or `TESSERACT_CMD` setting is needed. Configure `GROQ_API_KEY` for the LangChain report summary. On first run, Hugging Face downloads the embedding model and Ultralytics downloads the configured YOLO weights if they are not already cached.

## Run a report

Run once from this folder:

```powershell
python main.py
```

Keep the process running to generate a report every day at 08:00 store time:

```powershell
python main.py --daily-at 08:00 --timezone Asia/Kolkata
```

Set `STORE_TIMEZONE` in `.env` or pass `--timezone` to select the store's IANA timezone. Each report is saved to `reports/YYYY-MM-DD/report.json` and `report.md`. For a managed Windows deployment, configure Task Scheduler to run `python main.py` each day, or keep the `--daily-at` process running under an approved service manager.

Open the report dashboard:

```powershell
python -m streamlit run dashboard.py
```

The dashboard displays the latest report, shelf images, model observations, checklist, and download link. The **Generate today's report** button runs the same pipeline.

## Using your own data

Replace the sample CSV rows with your store data. Keep SKUs consistent between all three CSVs. `planogram.csv` columns:

| Column | Meaning |
|---|---|
| `sku` | SKU present in products and inventory |
| `store_id`, `aisle`, `shelf` | Shelf location |
| `target_facings` | Expected visible product count |
| `expected_price` | Expected shelf price |
| `image_file` | Image basename located under `data/images/` |

Input values are validated by Pydantic. Image paths are restricted to filenames inside the configured image directory.

## How alerts work

- **Shelf restock:** YOLO's detected object count is below planogram facings and inventory is positive.
- **Reorder:** on-hand stock is at or below the CSV reorder point.
- **Missing price tag:** OCR does not find a price-like value in the shelf image.
- **Price mismatch:** OCR finds a price that differs from the planogram price by at least one cent.
- **LLM report:** summarizes the visual observations and retrieved SKU context into a checklist and optional reorder note. The alert thresholds remain deterministic and are not delegated to an unconstrained LLM response.

Review YOLO counts and OCR results against the source image before acting. Generic COCO weights may not recognize packaged goods as individual products; accurate SKU counts require weights trained and validated for your shelf images. The public sample photos are not a synchronized view of one store, and the sample inventory/facings/prices are demonstration values. The Groq request receives image-derived text and SKU/inventory context, not the image itself. Treat reports as manager assistance, not an automatic ordering action.

## Validation

```powershell
python -m unittest discover -s tests -v
```
