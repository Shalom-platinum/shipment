"""
Embedding generator using the Ollama Python client.

The Microsoft Agent Framework does not yet include an Ollama
embedding connector, so we use the ``ollama`` package directly.
The embedding model is configurable via the EMBEDDING_MODEL_ID
environment variable (default: nomic-embed-text).
"""

from __future__ import annotations

import logging

import ollama as ollama_client

from config.settings import EMBEDDING_MODEL_ID, OLLAMA_HOST

logger = logging.getLogger(__name__)

# Initialise the Ollama client pointing at the local server
_client = ollama_client.Client(host=OLLAMA_HOST)


def generate_embedding(text: str, model: str | None = None) -> list[float]:
    """
    Generate an embedding vector for a single text string.

    Parameters
    ----------
    text : str
        The text to embed.
    model : str, optional
        Override the default embedding model from settings.

    Returns
    -------
    list[float]
        The embedding vector (e.g. 768 dims for nomic-embed-text).
    """
    model_id = model or EMBEDDING_MODEL_ID
    response = _client.embed(model=model_id, input=text)
    # The Ollama client returns {"embeddings": [[...]]}
    return response["embeddings"][0]


def generate_embeddings_batch(
    texts: list[str], model: str | None = None
) -> list[list[float]]:
    """
    Generate embeddings for a list of texts in one call.

    Ollama's ``embed`` endpoint accepts a list of inputs natively.
    """
    model_id = model or EMBEDDING_MODEL_ID
    response = _client.embed(model=model_id, input=texts)
    return response["embeddings"]


def embed_chunks(
    chunks: list[dict],
    model: str | None = None,
    batch_size: int = 32,
) -> list[dict]:
    """
    Add an ``embedding`` key to each chunk dict.

    Processes chunks in batches to avoid excessive memory use.
    Returns the same list of dicts, now enriched with embeddings.
    """
    model_id = model or EMBEDDING_MODEL_ID
    total = len(chunks)

    for start in range(0, total, batch_size):
        end = min(start + batch_size, total)
        batch_texts = [ch["content"] for ch in chunks[start:end]]
        embeddings = generate_embeddings_batch(batch_texts, model=model_id)
        for i, emb in enumerate(embeddings):
            chunks[start + i]["embedding"] = emb
        logger.info(
            "Embedded chunks %d–%d / %d", start + 1, end, total
        )

    return chunks
