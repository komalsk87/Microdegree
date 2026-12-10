import os
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_experimental.text_splitter import SemanticChunker
from langchain_community.embeddings import HuggingFaceEmbeddings

# ==========================================
# 1. DEFINE YOUR PDF FILE PATH
# ==========================================
# Replace "your_file.pdf" with the actual path to your PDF
pdf_path = "Every_day_is_an_opportunity_to_learn_something_new.pdf"

if not os.path.exists(pdf_path):
    raise FileNotFoundError(f"Could not find file at '{pdf_path}'. Check the file path.")

print(f"Loading PDF from: {pdf_path}")

# Load the PDF file
loader = PyPDFLoader(pdf_path)
pages = loader.load()

# Combine all pages for semantic chunking
full_pdf_text = "\n\n".join([page.page_content for page in pages])

print(f"Successfully loaded {len(pages)} pages ({len(full_pdf_text)} total characters).\n")


# ==========================================
# 2. RECURSIVE CHARACTER CHUNKING
# ==========================================
print("=" * 60)
print(" 1. RECURSIVE CHARACTER CHUNKING")
print("=" * 60)

recursive_splitter = RecursiveCharacterTextSplitter(
    chunk_size=500,       # Maximum target characters per chunk
    chunk_overlap=50,     # Overlap across cuts to maintain context
    separators=["\n\n", "\n", " ", ""]  # Structure-preserving hierarchy
)

recursive_chunks = recursive_splitter.split_documents(pages)

print(f"Total Recursive Chunks Generated: {len(recursive_chunks)}")

# Display the first 3 chunks as a preview
for i, chunk in enumerate(recursive_chunks[:3]):
    page_num = chunk.metadata.get("page", 0) + 1
    print(f"\n--- [Recursive Chunk {i+1} | Page {page_num} | Length: {len(chunk.page_content)} chars] ---")
    print(chunk.page_content.strip())


# ==========================================
# 3. SEMANTIC CHUNKING
# ==========================================
print("\n" + "=" * 60)
print(" 2. SEMANTIC CHUNKING")
print("=" * 60)

print("Loading embedding model for distance calculations...")
embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")

semantic_splitter = SemanticChunker(
    embeddings=embeddings,
    breakpoint_threshold_type="percentile",  # Splits on strong topic shifts
    breakpoint_threshold_amount=80.0         # Top 20% highest distance shifts trigger splits
)

semantic_chunks = semantic_splitter.create_documents([full_pdf_text])

print(f"Total Semantic Chunks Generated: {len(semantic_chunks)}")

# Display the first 3 chunks as a preview
for i, chunk in enumerate(semantic_chunks[:3]):
    print(f"\n--- [Semantic Chunk {i+1} | Length: {len(chunk.page_content)} chars] ---")
    print(chunk.page_content.strip())
