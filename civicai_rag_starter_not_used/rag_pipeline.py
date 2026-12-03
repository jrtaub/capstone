import argparse
import json
import os
import re
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from openai import OpenAI
from pypdf import PdfReader

load_dotenv()

EMBEDDING_MODEL = "text-embedding-3-small"
ANSWER_MODEL = "gpt-5.6-luna"
CHUNK_SIZE = 1400
CHUNK_OVERLAP = 250
TOP_K = 4

client = OpenAI()


def clean_text(text: str) -> str:
    """Clean PDF extraction while keeping the original wording."""
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_pdf(pdf_path: str) -> list[dict]:
    """Extract text page-by-page so citations can keep page numbers."""
    reader = PdfReader(pdf_path)
    pages = []

    for page_number, page in enumerate(reader.pages, start=1):
        text = clean_text(page.extract_text() or "")
        if text:
            pages.append({
                "page": page_number,
                "text": text,
            })

    return pages


def chunk_text(text: str, chunk_size: int = CHUNK_SIZE,
               overlap: int = CHUNK_OVERLAP) -> list[str]:
    """
    Split text into overlapping chunks.

    This beginner-friendly version uses characters instead of tokens.
    For a larger production corpus, token-aware chunking can be added later.
    """
    if len(text) <= chunk_size:
        return [text]

    chunks = []
    start = 0

    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunk = text[start:end]

        # Try not to split in the middle of a sentence.
        if end < len(text):
            last_break = max(
                chunk.rfind(". "),
                chunk.rfind("\n"),
                chunk.rfind("; ")
            )
            if last_break > chunk_size * 0.55:
                end = start + last_break + 1
                chunk = text[start:end]

        chunk = chunk.strip()
        if chunk:
            chunks.append(chunk)

        if end >= len(text):
            break

        start = max(0, end - overlap)

    return chunks


def build_chunks(pdf_path: str) -> list[dict]:
    """Create searchable chunks with source metadata."""
    pages = extract_pdf(pdf_path)
    document_name = Path(pdf_path).name
    chunks = []
    chunk_id = 0

    for page in pages:
        page_chunks = chunk_text(page["text"])

        for page_chunk in page_chunks:
            chunks.append({
                "id": chunk_id,
                "document": document_name,
                "page": page["page"],
                "text": page_chunk,
            })
            chunk_id += 1

    return chunks


def embed_texts(texts: list[str]) -> np.ndarray:
    """Create embeddings for a batch of text."""
    response = client.embeddings.create(
        model=EMBEDDING_MODEL,
        input=texts,
    )

    vectors = [item.embedding for item in response.data]
    return np.array(vectors, dtype=np.float32)


def save_index(chunks: list[dict], embeddings: np.ndarray,
               index_dir: str = "rag_index") -> None:
    """Persist metadata and vectors locally."""
    path = Path(index_dir)
    path.mkdir(exist_ok=True)

    with open(path / "chunks.json", "w", encoding="utf-8") as f:
        json.dump(chunks, f, ensure_ascii=False, indent=2)

    np.save(path / "embeddings.npy", embeddings)


def load_index(index_dir: str = "rag_index"):
    """Load an existing local index."""
    path = Path(index_dir)

    with open(path / "chunks.json", "r", encoding="utf-8") as f:
        chunks = json.load(f)

    embeddings = np.load(path / "embeddings.npy")
    return chunks, embeddings


def cosine_similarity(query_vector: np.ndarray,
                      document_vectors: np.ndarray) -> np.ndarray:
    """Calculate cosine similarity between one query and every stored chunk."""
    query_norm = np.linalg.norm(query_vector)
    document_norms = np.linalg.norm(document_vectors, axis=1)

    denominator = document_norms * query_norm
    denominator[denominator == 0] = 1e-12

    return (document_vectors @ query_vector) / denominator


def retrieve(question: str, chunks: list[dict],
             embeddings: np.ndarray, top_k: int = TOP_K) -> list[dict]:
    """Retrieve the chunks that are most semantically related to the question."""
    query_vector = embed_texts([question])[0]
    scores = cosine_similarity(query_vector, embeddings)

    top_indices = np.argsort(scores)[::-1][:top_k]

    results = []
    for index in top_indices:
        result = dict(chunks[int(index)])
        result["score"] = float(scores[index])
        results.append(result)

    return results


def format_context(results: list[dict]) -> str:
    """Turn retrieved chunks into clearly labeled source context."""
    blocks = []

    for result in results:
        source = f'{result["document"]}, page {result["page"]}'
        blocks.append(
            f"[SOURCE: {source}]\n{result['text']}"
        )

    return "\n\n".join(blocks)


def answer_question(question: str, results: list[dict]) -> str:
    """
    Ask the LLM to answer only from retrieved text.
    This is the generation step of RAG.
    """
    context = format_context(results)

    instructions = """
You are CivicAI, a neutral civic-information assistant.

Your job is to explain legislation in clear, plain language.

RULES:
1. Answer only from the supplied source passages.
2. Do not invent facts, effects, deadlines, motives, or legal conclusions.
3. If the source passages do not answer the question, say that the document
   does not provide enough information.
4. Separate what the bill explicitly says from reasonable explanation.
5. Cite factual claims using the source label in parentheses, for example:
   (a10621b.pdf, p. 2).
6. Use plain English and explain legal jargon.
7. Do not tell the user whether they should support or oppose the bill.
8. If useful, organize the response under:
   - What it means
   - Who is affected
   - Important details
"""

    prompt = f"""
USER QUESTION:
{question}

RETRIEVED SOURCE PASSAGES:
{context}

Answer the user's question using only these passages.
"""

    response = client.responses.create(
        model=ANSWER_MODEL,
        instructions=instructions,
        input=prompt,
    )

    return response.output_text


def create_index(pdf_path: str, index_dir: str = "rag_index"):
    """Process a PDF and create its local RAG index."""
    print(f"Reading: {pdf_path}")
    chunks = build_chunks(pdf_path)

    if not chunks:
        raise ValueError("No readable text was extracted from the PDF.")

    print(f"Created {len(chunks)} chunks.")
    print("Creating embeddings...")

    embeddings = embed_texts([chunk["text"] for chunk in chunks])
    save_index(chunks, embeddings, index_dir)

    print(f"Index saved to: {index_dir}/")
    return chunks, embeddings


def main():
    parser = argparse.ArgumentParser(
        description="Simple CivicAI RAG pipeline for legislation PDFs"
    )
    parser.add_argument(
        "pdf",
        nargs="?",
        help="Path to the PDF to index"
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Rebuild the vector index even if one already exists"
    )
    parser.add_argument(
        "--index-dir",
        default="rag_index",
        help="Directory where the local vector index is stored"
    )
    args = parser.parse_args()

    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Add it to a .env file first."
        )

    index_path = Path(args.index_dir)

    if (
        args.rebuild
        or not (index_path / "chunks.json").exists()
        or not (index_path / "embeddings.npy").exists()
    ):
        if not args.pdf:
            raise ValueError(
                "Provide a PDF path when building the index."
            )
        chunks, embeddings = create_index(args.pdf, args.index_dir)
    else:
        print(f"Loading existing index from: {args.index_dir}/")
        chunks, embeddings = load_index(args.index_dir)

    print("\nCivicAI RAG is ready.")
    print("Ask a question about the bill.")
    print("Type 'quit' to exit.\n")

    while True:
        question = input("You: ").strip()

        if question.lower() in {"quit", "exit", "q"}:
            break

        if not question:
            continue

        results = retrieve(question, chunks, embeddings)

        print("\nRetrieved sources:")
        for result in results:
            print(
                f'  - {result["document"]}, page {result["page"]} '
                f'(similarity={result["score"]:.3f})'
            )

        answer = answer_question(question, results)
        print(f"\nCivicAI:\n{answer}\n")


if __name__ == "__main__":
    main()
