"""Dense and sparse embedders for sync pipeline."""

from airweave.core.config import settings

from .fastembed import FastDenseEmbedder, SparseEmbedder
from .openai import OpenAIDenseEmbedder


def DenseEmbedder(vector_size: int = None):
    """Factory for dense embedders.

    Returns:
        OpenAIDenseEmbedder if vector_size is 1536/3072 AND OPENAI_API_KEY is present.
        FastDenseEmbedder otherwise (local fallback).
    """
    if vector_size in [1536, 3072] and settings.OPENAI_API_KEY:
        return OpenAIDenseEmbedder(vector_size=vector_size)

    # Default to local FastEmbed (384-dim)
    return FastDenseEmbedder(vector_size=vector_size)


__all__ = ["DenseEmbedder", "SparseEmbedder"]
