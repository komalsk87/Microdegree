"""Streamlit chat interface for the employee IT support RAG demo."""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from rag_pipeline import (
    DEFAULT_CHAT_MODEL,
    DEFAULT_COLLECTION,
    DEFAULT_EMBED_MODEL,
    answer_question,
    get_collection,
    index_sources,
    ollama_url,
)


APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
CHROMA_DIR = APP_DIR / "chroma_db"

st.set_page_config(
    page_title="Employee IT support",
    page_icon=":material/support_agent:",
)
st.title("Employee IT support")
st.caption("Ask about equipment, connectivity, or workplace applications.")
st.info(
    "This demo uses synthetic support guidance. Follow your organization's "
    "approved procedures and contact IT for unresolved or safety-related issues."
)

st.session_state.setdefault("messages", [])

chat_model = st.sidebar.text_input(
    "Ollama chat model",
    value=os.getenv("OLLAMA_CHAT_MODEL", DEFAULT_CHAT_MODEL),
)
embedding_model = st.sidebar.text_input(
    "Ollama embedding model",
    value=os.getenv("OLLAMA_EMBED_MODEL", DEFAULT_EMBED_MODEL),
)
collection_name = os.getenv("CHROMA_COLLECTION", DEFAULT_COLLECTION)
st.sidebar.caption(f"Ollama: `{ollama_url()}`")

try:
    collection = get_collection(CHROMA_DIR, collection_name)
except ImportError as exc:
    st.error(f"ChromaDB is unavailable. Install this demo's requirements: {exc}")
    st.stop()

st.sidebar.metric("Indexed chunks", collection.count())
if st.sidebar.button("Index source data", icon=":material/database_upload:"):
    with st.sidebar:
        with st.spinner("Reading source files, creating embeddings, and saving to ChromaDB..."):
            try:
                chunk_count = index_sources(DATA_DIR, collection, embedding_model)
            except (RuntimeError, ValueError, OSError) as exc:
                st.error(f"Indexing failed: {exc}")
            else:
                st.success(f"Indexed {chunk_count} chunks.")
                st.rerun()

st.sidebar.caption(
    "First run? Pull the chat and embedding models with `ollama pull` "
    "(see README.md). Re-index after changing source files or the embedding model."
)

if not st.session_state.messages:
    st.markdown("**Try asking:**")
    st.markdown(
        "- My laptop is connected to the dock but the monitor is blank.\n"
        "- I cannot connect to the company VPN from home.\n"
        "- What should I do if my work laptop battery looks swollen?"
    )

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message.get("sources"):
            with st.expander("Retrieved sources"):
                for source in message["sources"]:
                    location = (
                        f", page {source['page']}"
                        if source["page"] is not None
                        else f", row {source['row']}"
                        if source["row"] is not None
                        else ""
                    )
                    st.caption(f"{source['source']}{location}")

question = st.chat_input("Describe the issue you're experiencing")
if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        try:
            with st.spinner("Searching the support knowledge base..."):
                answer, sources = answer_question(
                    question,
                    collection,
                    chat_model=chat_model,
                    embedding_model=embedding_model,
                )
        except (RuntimeError, ValueError, OSError) as exc:
            st.error(f"Could not answer the question: {exc}")
        else:
            st.markdown(answer)
            source_records = [
                {
                    "source": source.source,
                    "page": source.page,
                    "row": source.row,
                }
                for source in sources
            ]
            if source_records:
                with st.expander("Retrieved sources"):
                    for source in source_records:
                        location = (
                            f", page {source['page']}"
                            if source["page"] is not None
                            else f", row {source['row']}"
                            if source["row"] is not None
                            else ""
                        )
                        st.caption(f"{source['source']}{location}")
            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": answer,
                    "sources": source_records,
                }
            )
