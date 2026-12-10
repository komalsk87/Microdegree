import os
import sys
from pathlib import Path

# Flexible imports to handle different version setups cleanly
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter

try:
    from langchain_huggingface import HuggingFaceEmbeddings
except ImportError:
    from langchain_community.embeddings import HuggingFaceEmbeddings

from langchain_community.vectorstores import Chroma


def log_step(step_num: int, title: str, content: str, log_filename: str):
    """Prints status to the terminal and appends step output to the TXT file."""
    header = f"=== STEP {step_num}: {title.upper()} ==="
    separator = "=" * len(header)
    
    # 1. Print formatted update to Terminal
    print(f"\n{separator}\n{header}\n{separator}")
    print(content)
    
    # 2. Append step details to output TXT file
    with open(log_filename, "a", encoding="utf-8") as f:
        f.write(f"{header}\n")
        f.write(f"{content}\n\n")


def run_ingestion_pipeline(file_path: str, output_log: str = "ingestion_output_log.txt"):
    path = Path(file_path)
    if not path.exists():
        print(f"[ERROR] File not found: {file_path}")
        return

    # Initialize / reset the text log file
    with open(output_log, "w", encoding="utf-8") as f:
        f.write("====================================================\n")
        f.write("       RAG PIPELINE EXECUTION LOG         \n")
        f.write("====================================================\n\n")

    print(f"Starting Ingestion Pipeline for file: {file_path}")

    # -------------------------------------------------------------
    # STEP 1: LOAD PDF OR TEXT FILE
    # -------------------------------------------------------------
    print("[1/5] Loading document into memory...")
    if path.suffix.lower() == ".pdf":
        loader = PyPDFLoader(file_path)
    elif path.suffix.lower() in [".txt", ".md"]:
        loader = TextLoader(file_path, encoding="utf-8")
    else:
        raise ValueError("Unsupported format! Please provide a .pdf or .txt file.")

    documents = loader.load()
    total_chars = sum(len(doc.page_content) for doc in documents)
    
    log_step(
        1, "Document Loading",
        f"Source File      : {path.name}\n"
        f"File Extension   : {path.suffix}\n"
        f"Pages/Docs Loaded: {len(documents)}\n"
        f"Total Characters : {total_chars}",
        output_log
    )

    # -------------------------------------------------------------
    # STEP 2: CHUNK TEXT
    # -------------------------------------------------------------
    print("[2/5] Chunking text using RecursiveCharacterTextSplitter...")
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200,
        separators=["\n\n", "\n", " ", ""]
    )
    chunks = splitter.split_documents(documents)

    log_step(
        2, "Text Chunking",
        f"Splitter Strategy : RecursiveCharacterTextSplitter\n"
        f"Chunk Size        : 1000\n"
        f"Chunk Overlap     : 200\n"
        f"Total Chunks      : {len(chunks)}\n"
        f"Sample Chunk [0]  : \"{chunks[0].page_content[:150].strip()}...\"",
        output_log
    )

    # -------------------------------------------------------------
    # STEP 3: EMBED CHUNKS
    # -------------------------------------------------------------
    print("[3/5] Loading Sentence-Transformers model & generating embeddings...")
    embeddings = HuggingFaceEmbeddings(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )

    log_step(
        3, "Embedding Model Initialization",
        f"Embedding Model   : sentence-transformers/all-MiniLM-L6-v2\n"
        f"Vector Dimension  : 384\n"
        f"Status            : Model initialized and ready for vectorization.",
        output_log
    )

    # -------------------------------------------------------------
    # STEP 4: UPSERT INTO CHROMADB
    # -------------------------------------------------------------
    print("[4/5] Upserting vectors into ChromaDB...")
    db_path = "./chroma_db"
    vectorstore = Chroma.from_documents(
        documents=chunks,
        embedding=embeddings,
        collection_name="pdf_ingestion_collection",
        persist_directory=db_path
    )

    log_step(
        4, "ChromaDB Storage",
        f"Database Type     : ChromaDB (Persistent)\n"
        f"Storage Location  : {db_path}\n"
        f"Collection Name   : pdf_ingestion_collection\n"
        f"Status            : {len(chunks)} chunks stored successfully.",
        output_log
    )

    # -------------------------------------------------------------
    # STEP 5: VERIFY COLLECTION COUNT
    # -------------------------------------------------------------
    print("[5/5] Verifying stored chunk count in ChromaDB...")
    collection_count = vectorstore._collection.count()

    log_step(
        5, "Collection Verification",
        f"Verified Count    : {collection_count}\n"
        f"Expected Count    : {len(chunks)}\n"
        f"Pipeline Success  : {'YES' if collection_count == len(chunks) else 'NO'}",
        output_log
    )

    print(f"\nPipeline finished! Complete execution output logged to '{output_log}'.")


if __name__ == "__main__":
    # Specify your file here
    FILE_TO_INGEST = "Every_day_is_an_opportunity_to_learn_something_new.pdf"
    run_ingestion_pipeline(FILE_TO_INGEST)
