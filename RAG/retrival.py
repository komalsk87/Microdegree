import os
import sys
from pathlib import Path

# Safe imports for both old and new LangChain packages
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter

try:
    from langchain_huggingface import HuggingFaceEmbeddings
except ImportError:
    from langchain_community.embeddings import HuggingFaceEmbeddings

from langchain_chroma import Chroma


def log_and_print(title: str, body: str, log_file: str):
    """Utility function to display on terminal and append to log file."""
    divider = "=" * 60
    print(f"\n{divider}\n{title}\n{divider}")
    print(body)
    
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(f"{divider}\n{title}\n{divider}\n")
        f.write(f"{body}\n\n")


def ingest_custom_file(file_path: str, collection_name: str = "custom_collection", log_file: str = "custom_rag_log.txt"):
    """Loads, splits, embeds, and upserts a user-provided file into ChromaDB."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    # Reset/Initialize log file
    with open(log_file, "w", encoding="utf-8") as f:
        f.write("=========================================================\n")
        f.write("      CUSTOM FILE INGESTION & RETRIEVAL SYSTEM LOG       \n")
        f.write("=========================================================\n\n")

    print("\n--- STAGE 1: INGESTION ---")

    # 1. Load File
    if path.suffix.lower() == ".pdf":
        loader = PyPDFLoader(str(path))
    elif path.suffix.lower() in [".txt", ".md"]:
        loader = TextLoader(str(path), encoding="utf-8")
    else:
        raise ValueError("Unsupported format! Please provide a .pdf or .txt file.")

    raw_docs = loader.load()
    
    # 2. Split Document
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
    chunks = splitter.split_documents(raw_docs)

    # 3. Embeddings
    embeddings = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")

    # 4. Persistence in ChromaDB
    db_path = "./chroma_db_custom"
    vectorstore = Chroma.from_documents(
        documents=chunks,
        embedding=embeddings,
        collection_name=collection_name,
        persist_directory=db_path
    )

    # Verification
    total_stored = vectorstore._collection.count()
    
    log_and_print(
        "INGESTION SUMMARY",
        f"File Name      : {path.name}\n"
        f"Pages Loaded   : {len(raw_docs)}\n"
        f"Chunks Created : {len(chunks)}\n"
        f"Chroma DB Count: {total_stored} records verified in collection",
        log_file
    )
    
    return vectorstore, embeddings


def query_custom_rag(vectorstore: Chroma, query_text: str, top_k: int = 3, log_file: str = "custom_rag_log.txt"):
    """Queries ChromaDB using a user-specified query and logs distance metrics."""
    results = vectorstore.similarity_search_with_score(query=query_text, k=top_k)
    
    output_str = f"QUERY: \"{query_text}\"\n" + "-" * 50 + "\n"
    
    for idx, (doc, score) in enumerate(results, 1):
        clean_chunk = doc.page_content.replace("\n", " ").strip()
        if len(clean_chunk) > 250:
            clean_chunk = clean_chunk[:247] + "..."
            
        output_str += f"Rank {idx} | Distance Score: {score:.4f}\n"
        output_str += f"Chunk Content: \"{clean_chunk}\"\n\n"

    # Evaluate relevance based on distance threshold
    top_score = results[0][1] if results else 999.0
    if top_score < 0.8:
        eval_msg = "HIGH RELEVANCE (Strong semantic match)"
    elif top_score < 1.2:
        eval_msg = "MODERATE RELEVANCE (Contextually related)"
    else:
        eval_msg = "LOW RELEVANCE (Weak semantic match)"

    output_str += f"Relevance Score: {eval_msg}"
    
    log_and_print(f"RETRIEVAL RESULT", output_str, log_file)


if __name__ == "__main__":
    print("=================================================")
    print("      Interactive RAG Pipeline (Custom Data)     ")
    print("=================================================")
    
    # Prompt user for PDF or TXT path
    user_file = input("Enter path to your PDF or TXT file: ").strip().strip('"')
    
    try:
        # Ingest user file
        vstore, emb_model = ingest_custom_file(user_file)
        
        print("\n--- STAGE 2: CUSTOM RETRIEVAL ---")
        print("Type your questions below. Enter 'exit' or 'q' to quit.\n")
        
        query_count = 1
        while True:
            user_query = input(f"Query [{query_count}] > ").strip()
            if user_query.lower() in ["exit", "q", "quit"]:
                print("\nExiting session. Check 'custom_rag_log.txt' for all recorded outputs.")
                break
                
            if not user_query:
                continue
                
            query_custom_rag(vstore, user_query, top_k=3)
            query_count += 1

    except Exception as e:
        print(f"\n[ERROR] {e}")