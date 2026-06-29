"""
Vertex AI embedding wrapper for text-embedding-004 (768 dimensions).

Provides async methods to embed single texts and batches.
Uses the new Google GenAI SDK.
"""

import os
from google import genai
from google.genai import types

# Module-level singleton — initialized once on first use
_client: genai.Client | None = None

def _get_client() -> genai.Client:
    """Lazy-initialize the Google GenAI Client."""
    global _client
    if _client is not None:
        return _client
    
    project_id = os.getenv("GCP_PROJECT_ID")
    region = os.getenv("GCP_REGION", "us-central1")
    
    _client = genai.Client(vertexai=True, project=project_id, location=region)
    return _client

async def embed(text: str) -> list[float]:
    """Embed a single text string, returning a 768-dimensional vector."""
    client = _get_client()
    response = await client.aio.models.embed_content(
        model="text-embedding-004",
        contents=text,
        config=types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT"),
    )
    return response.embeddings[0].values

async def embed_query(text: str) -> list[float]:
    """Embed a query text, optimized for retrieval queries."""
    client = _get_client()
    response = await client.aio.models.embed_content(
        model="text-embedding-004",
        contents=text,
        config=types.EmbedContentConfig(task_type="RETRIEVAL_QUERY"),
    )
    return response.embeddings[0].values

async def embed_batch(texts: list[str]) -> list[list[float]]:
    """Embed multiple texts in a single API call."""
    if not texts:
        return []
    
    client = _get_client()
    all_vectors = []
    
    # Vertex AI supports up to 250 texts per batch call
    for i in range(0, len(texts), 250):
        batch = texts[i : i + 250]
        response = await client.aio.models.embed_content(
            model="text-embedding-004",
            contents=batch,
            config=types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT"),
        )
        all_vectors.extend([e.values for e in response.embeddings])
        
    return all_vectors
