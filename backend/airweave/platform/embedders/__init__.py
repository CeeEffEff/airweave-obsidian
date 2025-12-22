"""Dense and sparse embedders for sync pipeline."""

from airweave.core.config import settings

from .fastembed import FastDenseEmbedder, SparseEmbedder
from .openai import OpenAIDenseEmbedder


def DenseEmbedder(vector_size: int = None):
    """Factory for dense embedders.

    Returns:
        OpenAIDenseEmbedder if DEFAULT_DENSE_EMBEDDER is "openai" (and API key present).
        FastDenseEmbedder otherwise (local fallback).
    """
    if settings.DEFAULT_DENSE_EMBEDDER == "openai" and settings.OPENAI_API_KEY and vector_size in [1536, 3072]:
        return OpenAIDenseEmbedder(vector_size=vector_size)

    # Default to local FastEmbed (384-dim)
    return FastDenseEmbedder(vector_size=vector_size)


__all__ = ["DenseEmbedder", "SparseEmbedder"]
