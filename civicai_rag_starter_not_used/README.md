# CivicAI RAG Pipeline

A beginner-friendly Retrieval-Augmented Generation (RAG) pipeline for legislation PDFs.

## What it does

1. Extracts text from a PDF page-by-page.
2. Breaks the text into overlapping chunks.
3. Converts each chunk into an embedding.
4. Stores the chunks and embeddings locally.
5. Embeds a user's question.
6. Retrieves the most relevant chunks with cosine similarity.
7. Sends only those chunks to an LLM.
8. Produces a plain-language answer with page citations.

## Project files

- `rag_pipeline.py` — the RAG pipeline.
- `requirements.txt` — Python packages.
- `.env.example` — API-key template.
- `a10621b.pdf` — sample New York bill.

## Setup

Create and activate a virtual environment if you are not already working in a course/dev container:

```bash
python -m venv .venv
source .venv/bin/activate
```

Install the packages:

```bash
pip install -r requirements.txt
```

Create a file named `.env` and add:

```text
OPENAI_API_KEY=your_key_here
```

## Run it

Build the index and start asking questions:

```bash
python rag_pipeline.py a10621b.pdf --rebuild
```

After the first run, the index is saved locally. On later runs you can use:

```bash
python rag_pipeline.py
```

## Example questions

- What does this bill do?
- Who does the fifteen-foot buffer zone protect?
- Can someone still record a police officer?
- What has to happen before someone violates this law?
- What is the penalty?
- When would the law take effect?

## Why this is actually RAG

The answer model is not given the entire PDF automatically.

Instead:

Question -> embedding -> semantic search -> relevant chunks -> LLM -> grounded answer

That retrieval step is what makes the system Retrieval-Augmented Generation.

## Next step for CivicAI

This prototype indexes one PDF. A larger CivicAI version should store many bills and add metadata such as:

- bill number
- jurisdiction
- legislative chamber
- sponsor
- introduction date
- status
- topic
- page
- section
- source URL

A production version can replace the local NumPy index with a persistent vector database such as PostgreSQL + pgvector, Chroma, Pinecone, or another vector store.
