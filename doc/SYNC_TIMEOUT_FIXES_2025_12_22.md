# Handover: Sync Timeout Fixes & Async Model Loading

Date: 2025-12-22

## 1. Executive Summary

This document details the fixes implemented to resolve persistent sync job timeouts during long-running operations. The primary issues were the lack of activity reporting (heartbeats) during blocking model loading phases and large bulk persistence operations. We refactored model loading to be asynchronous and integrated granular heartbeats across the entire pipeline.

## 2. Core Fixes

### A. Async Model Loading (Non-blocking)

- **Issue**: `SemanticChunker`, `CodeChunker`, `FastDenseEmbedder`, and `SparseEmbedder` were loading models synchronously. This blocked the event loop for up to 6 minutes (downloading/loading generic models), causing Temporal to mark the worker as dead.
- **Fix**: Refactored `_ensure_chunkers` and `_ensure_model` methods to run model loading in a thread pool using `run_in_thread_pool`.
- **Heartbeats**: Added `sync_context.progress.heartbeat()` calls *before* and *after* the async loading to ensuring the job stays "alive" during this phase.

### B. Comprehensive Heartbeat Integration

Integrated `sync_context.progress.heartbeat()` into the following loops:

- **FastEmbed**: Added heartbeats between sub-batches (every 100 items) in `embed_many`.
- **SemanticChunker**: Added heartbeats between sub-batches of document processing.
- **EntityPipeline**: Added heartbeats after bulk database instructions (Insert/Update/Delete) and after embedding variable preparation.
- **CodeChunker**: Added heartbeats during chunking batches.

### C. Regression Fixes

During verification, we identified and fixed:

- **`SemanticChunker`**: Fixed a missing `await` in `chunk_batch` that caused a `NoneType` error during model lazy loading.
- **`SyncProgress`**: Implemented the missing `finalize` method to ensure proper job status reporting at completion.

## 3. Verification

The fixes were verified with sync job `8d6addc4-e94f-44c4-afef-475052991646`.

- **Status**: Running -> Completed.
- **Logs**: Confirmed continuous `Heartbeat for job ...` messages during the previously silent "Processing entities" phase.
- **Outcome**: Qdrant upserts succeeded, and the sync did not time out.

## 4. Key Code Changes

### Async Loading Pattern

```python
async def _ensure_model(self, sync_context: SyncContext):
    if self._initialized: return
    
    await sync_context.progress.heartbeat() # Pre-load heartbeat
    
    # Load in thread pool
    self._model = await run_in_thread_pool(self._load_sync)
    
    await sync_context.progress.heartbeat() # Post-load heartbeat
```

### Persistent Heartbeats

```python
# entity_pipeline.py
await crud.entity.bulk_create(db, objs=create_objs, ctx=sync_context.ctx)
await sync_context.progress.heartbeat() # Heartbeat after DB write
```
