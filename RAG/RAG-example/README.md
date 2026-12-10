# Employee IT support: local RAG demo

A small, local-first retrieval-augmented support assistant for common employee
equipment and application problems. It indexes the included synthetic handbook,
runbook, incident history, and recommendations in persistent ChromaDB, then
uses Ollama to retrieve and answer questions with source citations.

## Requirements

- Python 3.10 or newer
- [Ollama](https://ollama.com/) installed and running locally
- Enough memory for the selected Ollama models

The defaults are `llama3.2:3b` for chat and `nomic-embed-text` for embeddings.
Download them once:

```powershell
ollama pull llama3.2:3b
ollama pull nomic-embed-text
```

If Ollama is not already running as a background service, start it in a
separate terminal with `ollama serve`.

## Install and run (Windows)

From this directory:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
streamlit run streamlit_app.py
```

Use the sidebar's **Index source data** button on first launch and after
changing the files under `data/` or switching the embedding model. The
persistent vector database is created in `chroma_db/`. The model names,
Ollama URL, and Chroma collection can be overridden with `OLLAMA_CHAT_MODEL`,
`OLLAMA_EMBED_MODEL`, `OLLAMA_BASE_URL`, and `CHROMA_COLLECTION`.

## Included synthetic source data

- `data/equipment_handbook.pdf` — laptop, dock, display, Wi-Fi, and safety
  guidance.
- `data/application_runbook.docx` — VPN, email, and collaboration app checks.
- `data/troubleshooting_history.csv` — example incidents, symptoms, root
  causes, and verified outcomes.
- `data/recommendations.csv` — approved first-line checks and escalation
  guidance.
- `data/quick_reference.md` — intake and escalation practices.

All records are fictional examples, not company policy. Replace them with
approved internal documentation before relying on this assistant. Never use
the sample instructions to bypass security controls or open/repair electrical
equipment.

## Pipeline

1. Read PDF pages, DOCX paragraphs, Markdown/text files, and CSV records.
2. Split the source text into overlapping chunks and request local vectors
   from Ollama.
3. Store chunks and source metadata in a persistent ChromaDB collection.
4. Embed each question locally, retrieve the most similar chunks, and pass
   only those sources to the local Ollama chat model.
5. Show the retrieved source names alongside the answer.

The assistant is instructed to stay within retrieved material and say when
available documentation does not answer a question. Similarity retrieval is
not a guarantee of correctness: employees should follow their organization's
approved procedures and contact IT for unresolved, security-sensitive, or
potentially hazardous issues.

## Tests

```powershell
python -m unittest discover -s tests -v
```
