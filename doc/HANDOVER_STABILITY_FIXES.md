# Handover: Sync Stability & UI Persistence Fixes

Date: 2025-12-21

## 1. Executive Summary

This document outlines the critical fixes implemented to stabilize the Obsidian connector and resolve "ghost sync" persistence in the Airweave UI. The primary challenges addressed were memory exhaustion (OOM) during the processing of large (7.5MB+) documents, sync job timeouts throughout the embedding process, and inconsistent UI states caused by missing terminal timestamps.

## 2. Core Fixes

### A. Memory & Stability (Semantic Chunker)

- **Recursive Splitting**: Implemented a recursive splitting strategy in `SemanticChunker`. If a block exceeds 30,000 characters, it is split into sentences and re-evaluated. This prevents the worker from attempting to embed massive single strings that lead to 9GB+ memory spikes.
- **Heartbeat Management**: Integrated `sync_context.progress.heartbeat()` and `asyncio.sleep(0)` into the chunking and embedding loops. This ensures Temporal is notified of activity even during long-running sub-processes, preventing "stuck job" cancellations.
- **Obsidian Connector Heartbeats**: Added explicit `await self.heartbeat()` calls during the recursive vault listing and note fetching phases. This prevents sync jobs from timing out during initial discovery of large Obsidian vaults.

### B. Obsidian Connector Robustness

- **Path Normalization**: Fixed issues where subdirectories returned 404s. The connector now correctly handles trailing slashes and prevents double-slash (`//`) corruption.
- **Traversal Heuristics**: Improved the file vs. directory detection. Non-markdown files (e.g., `.canvas`, `.excalidraw`) are now correctly identified as files to avoid recursion errors.

### C. UI Persistence (Ghost Sync Resolution)

- **SyncJobService Bug**: Identified that `SyncJobStatus.CANCELLED` was missing from the terminal timestamp logic.
- **The Fix**: Updated `SyncJobService._build_timestamp_update_data` to ensure `completed_at` is set for `CANCELLED` states. This allows the Frontend to recognize that a job has finished and stop displaying it as "Syncing."
- **SyncProgress Finalization Persistence**: Fixed a bug where the final status (COMPLETED/FAILED) was not being saved to the Redis progress snapshot. `SyncProgress.finalize` now correctly updates the `status` field before the final publish, ensuring the UI accurately reflects the terminal state.

## 3. Infrastructure Improvements

- **start.sh Volume Wiping**: Corrected the volume names in the script (`docker_postgres_data`, `docker_redis_data`, `docker_qdrant_data`) to match actual Docker-generated names. Previously, `/start.sh` failed to actually reset the database.
- **Environment Consistency**: Sourcing `.env` is now the mandatory procedure to ensure credentials like `POSTGRES_USER` are correctly passed to both the database and the backend.

## 4. Operational Procedures

### Clean Reset

To truly wipe the environment and start from scratch:

```bash
# 1. Source the environment
set -a; source .env; set +a; 

# 2. Run the start script
./start.sh --noninteractive
```

### Verification Commands

```sql
-- Check for active or ghost jobs
SELECT id, status, started_at, completed_at FROM sync_job WHERE completed_at IS NULL;

-- Monitor memory usage during sync
docker stats airweave-temporal-worker
```

## 5. Ongoing Recommendations

- **Model Selection**: Continue using the optimized `minishlab/potion-base-8M` model for local tasks to avoid the 401/403 errors seen with larger HuggingFace gated models.
- **Batch Sizes**: Configurable via `Settings`. Use `SYNC_BATCH_SIZE=64` for general tasks and `SYNC_HASH_BATCH_SIZE=10` for concurrent file reads. `EMBEDDER_SUBBATCH_SIZE=100` is recommended for local FastEmbed stability.
