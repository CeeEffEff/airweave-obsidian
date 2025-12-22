"""Sparse embedder using fastembed BM25 for keyword search."""

import asyncio
from typing import List

from fastembed import SparseEmbedding, SparseTextEmbedding, TextEmbedding

from airweave.platform.sync.async_helpers import run_in_thread_pool
from airweave.platform.sync.context import SyncContext
from airweave.platform.sync.exceptions import SyncFailureError

from ._base import BaseEmbedder


class FastDenseEmbedder(BaseEmbedder):
    """Singleton dense embedder using fastembed (local, no API).

    Uses BAAI/bge-small-en-v1.5 (384-dim) by default.
    Model runs locally, no network calls required.
    """

    MODEL_NAME = "BAAI/bge-small-en-v1.5"
    VECTOR_DIMENSIONS = 384

    def __init__(self, vector_size: int = None):
        """Initialize dense embedder. Models load lazily in embed_many."""
        self._model = None
        self._initialized = False

    async def _ensure_model(self, sync_context: SyncContext):
        """Lazy initialization of the embedding model (async-safe)."""
        if self._initialized:
            return

        # Heartbeat before potentially long-running model loading
        await sync_context.progress.heartbeat()

        try:

            def _load():
                return TextEmbedding(self.MODEL_NAME)

            self._model = await run_in_thread_pool(_load)
            self._initialized = True

            # Heartbeat after successful loading
            await sync_context.progress.heartbeat()
        except Exception as e:
            raise SyncFailureError(f"Failed to load dense embedding model: {e}")

    async def embed_many(self, texts: List[str], sync_context: SyncContext) -> List[List[float]]:
        """Embed batch of texts using local FastEmbed model.

        Returns exactly len(texts) vectors (384-dim).
        Fastembed is synchronous, so run in thread pool.

        Args:
            texts: List of text strings to embed
            sync_context: Sync context with logger

        Returns:
            List of 384-dimensional embedding vectors

        Raises:
            SyncFailureError: On any error
        """
        await self._ensure_model(sync_context)
        if not texts:
            return []

        # Split into sub-batches to allow heartbeats
        from airweave.core.config import settings

        max_subbatch = settings.EMBEDDER_SUBBATCH_SIZE

        if len(texts) > max_subbatch:
            all_embeddings = []
            for i in range(0, len(texts), max_subbatch):
                sub_batch = texts[i : i + max_subbatch]
                sub_embeddings = await self.embed_many(sub_batch, sync_context)
                all_embeddings.extend(sub_embeddings)
                await asyncio.sleep(0)
                await sync_context.progress.heartbeat()
            return all_embeddings

        try:

            def _embed_sync():
                # Fastembed returns a generator, convert to list of lists (floats)
                embeddings = [e.tolist() for e in self._model.embed(texts)]
                if len(embeddings) != len(texts):
                    raise ValueError(f"Got {len(embeddings)} embeddings for {len(texts)} texts")
                return embeddings

            return await run_in_thread_pool(_embed_sync)

        except Exception as e:
            sync_context.logger.error(f"Local dense embedding failed: {e}")
            raise SyncFailureError(f"Local dense embedding failed: {e}")


class SparseEmbedder(BaseEmbedder):
    """Singleton sparse embedder using fastembed BM25 (local, no API).

    Uses Qdrant/bm25 model for keyword search.
    Model runs locally, no network calls required.
    """

    MODEL_NAME = "Qdrant/bm25"

    def __init__(self):
        """Initialize sparse embedder. Models load lazily in embed_many."""
        self._model = None
        self._initialized = False

    async def _ensure_model(self, sync_context: SyncContext = None):
        """Lazy initialization of the sparse embedding model (async-safe).."""
        if self._initialized:
            return

        # Heartbeat before potentially long-running model loading
        if sync_context:
            await sync_context.progress.heartbeat()

        try:

            def _load():
                return SparseTextEmbedding(self.MODEL_NAME)

            self._model = await run_in_thread_pool(_load)
            self._initialized = True

            # Heartbeat after successful loading
            if sync_context:
                await sync_context.progress.heartbeat()
        except Exception as e:
            raise SyncFailureError(f"Failed to load sparse embedding model: {e}")

    async def embed_many(self, texts: List[str], sync_context: SyncContext = None) -> List[SparseEmbedding]:
        """Embed batch of texts for keyword search.

        Returns exactly len(texts) SparseEmbedding objects.
        Fastembed is synchronous, so run in thread pool to avoid blocking event loop.

        Args:
            texts: List of text strings to embed
            sync_context: Optional sync context with logger (for sync operations)

        Returns:
            List of SparseEmbedding objects

        Raises:
            SyncFailureError: On any error
        """
        await self._ensure_model(sync_context)
        if not texts:
            return []

        # Split into smaller batches to avoid blocking and allow heartbeats
        # Max texts per sub-batch to prevent long blocking periods
        from airweave.core.config import settings

        max_subbatch = settings.EMBEDDER_SUBBATCH_SIZE

        if len(texts) > max_subbatch:
            if sync_context and hasattr(sync_context, "logger"):
                sync_context.logger.debug(
                    f"Splitting {len(texts)} texts into sub-batches of {max_subbatch} "
                    f"to allow heartbeats and prevent Temporal timeout"
                )
            all_embeddings = []
            for i in range(0, len(texts), max_subbatch):
                sub_batch = texts[i : i + max_subbatch]
                sub_embeddings = await self.embed_many(sub_batch, sync_context)
                all_embeddings.extend(sub_embeddings)
                # Yield control to event loop between sub-batches
                await asyncio.sleep(0)
                if sync_context and hasattr(sync_context, "progress"):
                    await sync_context.progress.heartbeat()
            return all_embeddings

        try:

            def _embed_sync():
                """Synchronous embedding (run in thread pool)."""
                embeddings = list(self._model.embed(texts))
                if len(embeddings) != len(texts):
                    raise ValueError(f"Got {len(embeddings)} embeddings for {len(texts)} texts")
                return embeddings

            return await run_in_thread_pool(_embed_sync)

        except Exception as e:
            if sync_context and hasattr(sync_context, "logger"):
                sync_context.logger.error(f"Sparse embedding failed: {e}")
            raise SyncFailureError(f"Sparse embedding failed: {e}")

    async def embed(self, text: str) -> SparseEmbedding:
        """Embed single text for keyword search.

        Convenience method for single text embedding (used by search module).

        Args:
            text: Text string to embed

        Returns:
            SparseEmbedding object

        Raises:
            SyncFailureError: On any error
        """
        if not text:
            raise SyncFailureError("Cannot embed empty text")

        embeddings = await self.embed_many([text])
        return embeddings[0]
