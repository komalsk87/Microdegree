from __future__ import annotations

import asyncio
import os
from pathlib import Path

from langchain_core.documents import Document
from schemas import InventoryRow, PlanogramRow, Product


class InventoryRetriever:
    """Persist SKU, department, inventory, and planogram facts in a Chroma vector DB."""

    def __init__(self, persist_directory: Path) -> None:
        from langchain_chroma import Chroma
        from langchain_huggingface import HuggingFaceEmbeddings

        embedding_model = os.getenv(
            "EMBEDDING_MODEL",
            "sentence-transformers/all-MiniLM-L6-v2",
        )
        self.embeddings = HuggingFaceEmbeddings(model_name=embedding_model)
        self.store = Chroma(
            collection_name="shelf_inventory",
            embedding_function=self.embeddings,
            persist_directory=str(persist_directory),
        )

    def index(
        self,
        products: dict[str, Product],
        inventory: dict[str, InventoryRow],
        planograms: list[PlanogramRow],
    ) -> None:
        documents: list[Document] = []
        ids: list[str] = []
        for planogram in planograms:
            product = products[planogram.sku]
            stock = inventory[planogram.sku]
            text = (
                f"SKU {product.sku}; item {product.item_name}; brand {product.brand}; "
                f"department {product.department}; store {planogram.store_id}; "
                f"aisle {planogram.aisle}; shelf {planogram.shelf}; "
                f"target facings {planogram.target_facings}; expected price "
                f"{planogram.expected_price:.2f}; on-hand stock {stock.on_hand}; "
                f"reorder point {stock.reorder_point}; case pack {stock.case_pack}."
            )
            documents.append(
                Document(
                    page_content=text,
                    metadata={
                        "sku": product.sku,
                        "department": product.department,
                        "store_id": planogram.store_id,
                    },
                )
            )
            ids.append(f"{planogram.store_id}-{product.sku}")
        if documents:
            existing_ids = self.store.get()["ids"]
            if existing_ids:
                self.store.delete(ids=existing_ids)
            self.store.add_documents(documents=documents, ids=ids)

    async def retrieve(self, sku: str, query: str, store_id: str) -> list[str]:
        documents: list[Document] = await asyncio.to_thread(
            self.store.similarity_search,
            query,
            k=3,
            filter={
                "$and": [
                    {"sku": {"$eq": sku}},
                    {"store_id": {"$eq": store_id}},
                ]
            },
        )
        return [document.page_content for document in documents]
