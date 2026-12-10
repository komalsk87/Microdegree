# import os
# import pandas as pd
# from langchain_groq import ChatGroq
# from langchain_community.document_loaders import CSVLoader
# from langchain_community.vectorstores import FAISS
# from langchain_community.embeddings import HuggingFaceEmbeddings
# from langchain_core.prompts import ChatPromptTemplate
# from langchain_core.output_parsers import StrOutputParser
# from langchain_core.runnables import RunnablePassthrough

# # Set your Groq API key here (or via environment variable)
# os.environ["GROQ_API_KEY"] = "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"

# csv_filename = "indian_retail_store_1000_products.csv"

# if not os.path.exists(csv_filename):
#     raise FileNotFoundError(f"Could not find dataset: {csv_filename}")

# # ---------------------------------------------------------------------------
# # 1. INITIALIZE GROQ LLM PIPELINE
# # ---------------------------------------------------------------------------
# # 
# llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0.1)


# # ---------------------------------------------------------------------------
# # 2. BASE LLM PIPELINE (PRODUCES HALLUCINATION)
# # ---------------------------------------------------------------------------
# def query_base_llm(user_question: str) -> str:
#     """Sends query directly to Groq LLM without CSV context."""
#     prompt = ChatPromptTemplate.from_template(
#         "You are an Indian e-commerce retail store assistant. "
#         "Answer the customer's question directly and concisely:\n{question}"
#     )
#     chain = prompt | llm | StrOutputParser()
#     return chain.invoke({"question": user_question})


# # ---------------------------------------------------------------------------
# # 3. RAG PIPELINE (GROUNDED IN INDIAN RETAIL DATASET)
# # ---------------------------------------------------------------------------
# def build_rag_chain(csv_path: str):
#     """Indexes the Indian retail dataset into FAISS and creates a grounded RAG chain."""
#     print("Loading CSV product records into FAISS Vector Store...")
    
#     # Step A: Load CSV records as documents
#     loader = CSVLoader(file_path=csv_path, encoding="utf-8")
#     documents = loader.load()

#     # Step B: Generate embeddings locally & store in FAISS
#     embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
#     vectorstore = FAISS.from_documents(documents, embeddings)
#     retriever = vectorstore.as_retriever(search_kwargs={"k": 3})

#     # Step C: Format context documents
#     def format_docs(docs):
#         return "\n\n".join(doc.page_content for doc in docs)

#     # Step D: Strict contextual prompt
#     rag_prompt = ChatPromptTemplate.from_template(
#         "You are an Indian e-commerce store assistant. "
#         "Answer the customer's question strictly using ONLY the retrieved product details below. "
#         "State prices in ₹ (INR), stock quantities, and accurate specs from the context. "
#         "If the information is not present in the context, state that you do not have that inventory item.\n\n"
#         "CONTEXT:\n{context}\n\n"
#         "USER QUESTION: {question}\n"
#         "ANSWER:"
#     )

#     # Step E: Construct LCEL Chain
#     rag_chain = (
#         {"context": retriever | format_docs, "question": RunnablePassthrough()}
#         | rag_prompt
#         | llm
#         | StrOutputParser()
#     )
#     return rag_chain


# # ---------------------------------------------------------------------------
# # 4. EXECUTION & COMPARISON ON YOUR DATA
# # ---------------------------------------------------------------------------
# if __name__ == "__main__":
#     # Test Question referencing specific product item in your dataset (P1001)
#     test_question = (
#         "What is the price, discount, and stock availability of the 'Adidas Eco Polo T-Shirt'?"
#     )

#     print("=" * 80)
#     print(f"CUSTOMER QUESTION: {test_question}")
#     print("=" * 80)

#     # --- STAGE 1: BASE LLM (HALLUCINATES) ---
#     print("\n[STAGE 1: BASE GROQ LLM PIPELINE (WITHOUT RAG)]")
#     print("-" * 60)
#     base_response = query_base_llm(test_question)
#     print(f"Response:\n{base_response}\n")
#     print(
#         "⚠️ HALLUCINATION ANALYSIS:\n"
#         "The base LLM hallucinates typical retail prices/discounts because it cannot see your CSV inventory."
#     )

#     # --- STAGE 2: RAG PIPELINE (CORRECTS HALLUCINATION) ---
#     print("\n" + "=" * 80)
#     print("[STAGE 2: GROQ RAG PIPELINE (WITH FAISS RETRIEVAL FROM CSV)]")
#     print("-" * 60)
#     rag_chain = build_rag_chain(csv_filename)
#     rag_response = rag_chain.invoke(test_question)
#     print(f"Response:\n{rag_response}\n")
#     print(
#         "✅ RAG CORRECTION ANALYSIS:\n"
#         "The pipeline retrieved the exact record for 'P1001' (Price: ₹1500, Discount: 10%, Stock: 188)."
#     )

import os
import pandas as pd
from langchain_groq import ChatGroq
from langchain_community.document_loaders import CSVLoader
from langchain_community.vectorstores import FAISS
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough

# ---------------------------------------------------------------------------
# API KEY & DATASET SETUP
# ---------------------------------------------------------------------------
os.environ["GROQ_API_KEY"] = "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"
csv_filename = "indian_retail_store_1000_products.csv"

if not os.path.exists(csv_filename):
    raise FileNotFoundError(f"Could not find dataset: {csv_filename}")

# Initialize Groq LLM
llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0.1)


# ---------------------------------------------------------------------------
# 1. BASE LLM PIPELINE 
# ---------------------------------------------------------------------------
def query_base_llm(user_question: str) -> str:
    """Sends query directly to Groq LLM without CSV context."""
    prompt = ChatPromptTemplate.from_template(
        "You are an Indian e-commerce retail store assistant. "
        "Answer the customer's question directly and concisely:\n{question}"
    )
    chain = prompt | llm | StrOutputParser()
    return chain.invoke({"question": user_question})


# ---------------------------------------------------------------------------
# 2. RAG PIPELINE (GROUNDED IN CSV DATASET)
# ---------------------------------------------------------------------------
def build_rag_chain(csv_path: str):
    """Indexes the Indian retail dataset into FAISS and creates a grounded RAG chain."""
    print("Loading CSV product records into FAISS Vector Store...")
    
    loader = CSVLoader(file_path=csv_path, encoding="utf-8")
    documents = loader.load()

    embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
    vectorstore = FAISS.from_documents(documents, embeddings)
    retriever = vectorstore.as_retriever(search_kwargs={"k": 3})

    def format_docs(docs):
        return "\n\n".join(doc.page_content for doc in docs)

    rag_prompt = ChatPromptTemplate.from_template(
        "You are an Indian e-commerce store assistant. "
        "Answer the customer's question strictly using ONLY the retrieved product details below. "
        "State prices in ₹ (INR), stock quantities, and accurate specs from the context. "
        "If the information is not present in the context, state that you do not have that inventory item.\n\n"
        "CONTEXT:\n{context}\n\n"
        "USER QUESTION: {question}\n"
        "ANSWER:"
    )

    rag_chain = (
        {"context": retriever | format_docs, "question": RunnablePassthrough()}
        | rag_prompt
        | llm
        | StrOutputParser()
    )
    return rag_chain


# ---------------------------------------------------------------------------
# 3. EXECUTION BLOCK (UPDATED WITH SOLUTION 1)
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # --- SOLUTION 1: Dynamic lookup of P1004 using Pandas ---
    df = pd.read_csv(csv_filename)
    
    # Filter row for P1004 safely
    target_product = df[df["product_id"] == "P1004"].iloc[0]
    product_name = target_product["product_name"]

    # Construct clean query string dynamically
    test_question = f"What is the price, discount, and stock availability of '{product_name}'?"

    print("=" * 80)
    print(f"CUSTOMER QUESTION: {test_question}")
    print("=" * 80)

    # Stage 1: Base LLM (Without RAG - Hallucinates specs)
    print("\n[STAGE 1: BASE GROQ LLM PIPELINE (WITHOUT RAG)]")
    print("-" * 60)
    base_response = query_base_llm(test_question)
    print(f"Response:\n{base_response}\n")

    # Stage 2: RAG Pipeline (With CSV Retrieval - Accurate facts)
    print("=" * 80)
    print("[STAGE 2: GROQ RAG PIPELINE (WITH CSV RETRIEVAL)]")
    print("-" * 60)
    rag_chain = build_rag_chain(csv_filename)
    rag_response = rag_chain.invoke(test_question)
    print(f"Response:\n{rag_response}\n")