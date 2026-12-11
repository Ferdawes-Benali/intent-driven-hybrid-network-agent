"""Recherche d'extraits de documentation FRR pour enrichir le prompt.

Moteur par défaut : TF-IDF (scikit-learn), sans service externe.
RAG_BACKEND=chroma : ChromaDB + sentence-transformers si installés
(requirements-optional.txt). Le drapeau use_rag du traducteur permet
l'ablation avec/sans RAG.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

DOCS = Path(__file__).resolve().parent / "docs"


def _chunks() -> list[tuple[str, str]]:
    """(source, texte) : un extrait par section « ## » de chaque fichier."""
    out = []
    for path in sorted(DOCS.glob("*.md")):
        section: list[str] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("## ") and section:
                out.append((path.stem, "\n".join(section).strip()))
                section = []
            section.append(line)
        if section:
            out.append((path.stem, "\n".join(section).strip()))
    return out


@lru_cache(maxsize=1)
def _tfidf():
    from sklearn.feature_extraction.text import TfidfVectorizer

    chunks = _chunks()
    vec = TfidfVectorizer(strip_accents="unicode", lowercase=True, ngram_range=(1, 2))
    matrix = vec.fit_transform([t for _, t in chunks])
    return chunks, vec, matrix


def _retrieve_tfidf(query: str, k: int) -> list[str]:
    from sklearn.metrics.pairwise import cosine_similarity

    chunks, vec, matrix = _tfidf()
    scores = cosine_similarity(vec.transform([query]), matrix)[0]
    best = scores.argsort()[::-1][:k]
    return [chunks[i][1] for i in best if scores[i] > 0]


def _retrieve_chroma(query: str, k: int) -> list[str]:
    import chromadb
    from chromadb.utils import embedding_functions

    client = chromadb.PersistentClient(path=str(DOCS.parent / ".chroma"))
    ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
    col = client.get_or_create_collection("frr-docs", embedding_function=ef)
    if col.count() == 0:
        chunks = _chunks()
        col.add(ids=[str(i) for i in range(len(chunks))], documents=[t for _, t in chunks])
    res = col.query(query_texts=[query], n_results=k)
    return list(res.get("documents", [[]])[0])


def retrieve(query: str, k: int = 3) -> list[str]:
    if os.environ.get("RAG_BACKEND", "tfidf") == "chroma":
        return _retrieve_chroma(query, k)
    return _retrieve_tfidf(query, k)
