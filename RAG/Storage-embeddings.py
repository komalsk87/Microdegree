import chromadb
from chromadb.utils import embedding_functions
from langchain_text_splitters import RecursiveCharacterTextSplitter

# 1. Sample text (e.g., extracted from a PDF)
sample_text = """
Retrieval-Augmented Generation (RAG) is an AI framework that connects LLMs to external data.
ChromaDB is an open-source vector database designed to store and query vector embeddings.
Vector embeddings map semantic meaning into multi-dimensional floating-point vectors.
When querying ChromaDB, it compares query vectors against stored vectors using distance metrics.
"""

# 2. Chunk the text
splitter = RecursiveCharacterTextSplitter(chunk_size=150, chunk_overlap=20)
chunks = splitter.split_text(sample_text)

print(f"Generated {len(chunks)} text chunks.\n")

# 3. Initialize persistent ChromaDB client (saves data locally to disk)
client = chromadb.PersistentClient(path="./my_chroma_db")

# 4. Define an embedding function (e.g., SentenceTransformers)
embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
    model_name="all-MiniLM-L6-v2"
)

# 5. Create or retrieve a Collection (analogous to a SQL table)
collection = client.get_or_create_collection(
    name="pdf_knowledge_base",
    embedding_function=embedding_fn,
    metadata={"hnsw:space": "cosine"}  # Similarity metric: cosine, l2, or ip
)

# 6. Prepare metadata, IDs, and add chunks to ChromaDB
ids = [f"chunk_id_{i}" for i in range(len(chunks))]
metadatas = [{"source": "sample_pdf", "chunk_index": i} for i in range(len(chunks))]

# Adding documents triggers the embedding function automatically
collection.add(
    documents=chunks,
    metadatas=metadatas,
    ids=ids
)

print("Successfully stored chunks and generated embeddings in ChromaDB!\n")


# =========================================================
# VERIFICATION: Inspecting the stored vector data
# =========================================================
# Retrieve stored entries including the raw vector float arrays
stored_data = collection.get(include=["embeddings", "documents", "metadatas"])

for i in range(len(stored_data["ids"])):
    chunk_id = stored_data["ids"][i]
    doc = stored_data["documents"][i]
    vector = stored_data["embeddings"][i]
    
    print(f"--- ID: {chunk_id} ---")
    print(f"Document Text: '{doc.strip()}'")
    print(f"Vector Shape : [{len(vector)} dimensions]")
    print(f"Vector Sample: {vector[:5]}... (first 5 values)")
    print()