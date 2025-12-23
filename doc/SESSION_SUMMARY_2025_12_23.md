# Session Summary: 2025-12-23 - Obsidian Sync & Memory Fixes

This document details the critical issues resolved and architectural improvements made during the session on December 23, 2025.

## 1. Critical Fix: Obsidian API Port Conflict (IPv4 vs IPv6)

**Issue**: The Obsidian sync was succeeding (based on DB records), but manual audits using `curl` or scripts were failing with `404 Not Found` or `Empty reply from server`.

**Root Cause**: A port conflict on `3443` on the host machine.
- **IPv4 (127.0.0.1:3443)**: Served by the **Obsidian Local REST API** (Correct service).
- **IPv6 (::1:3443)**: Served by an **Obsidian MCP Plugin** (Incorrect service for this connector, returns 404 for `/vault/` path).

**Resolution**:
- Forced all connections to use **IPv4** by specifying `127.0.0.1` instead of `localhost`.
- Updated `backend/scripts/audit_obsidian_vault.py` to default to `https://127.0.0.1:3443`.
- Validated that `host.docker.internal` inside Docker correctly resolves to the IPv4 address, explaining why the worker was succeeding while local tests failed.

**Action Item**: Always use `127.0.0.1` when testing the Obsidian Local REST API locally on macOS.

## 2. Critical Fix: Memory Leak in Entity Pipeline

**Issue**: The `airweave-temporal-worker` was experiencing OOM kills or massive memory spikes when processing large files.

**Root Cause**: The `chunk_entity` logic in `entity_pipeline.py` was using `model_copy(deep=True)` on the original entity *before* clearing large content fields. This caused `pydantic` to duplicate the massive `content` string for every single chunk generated, leading to exponential memory growth (e.g., 100 chunks * 50MB file = 5GB RAM).

**Resolution**:
- Modified `backend/airweave/platform/sync/entity_pipeline.py` to create a lightweight `chunk_base` entity with `content=None` *before* the chunking loop.
- All subsequent chunks are deep-copied from this lightweight base, ensuring the heavy content is never duplicated in memory.
- Added explicit `gc.collect()` calls in `orchestrator.py` and `semantic.py` to aggressively free memory after processing large batches.

## 3. Automation Scripts

### `backend/scripts/bootstrap_obsidian.py`
A new script to automate the initialization of the Airweave environment.
- **Function**: Checks for API health, creates a default Organization and Collection, and initializes the Obsidian Source Connection.
- **Usage**: `poetry run python scripts/bootstrap_obsidian.py`
- **Key Logic**: Uses `short_name="obsidian"` to safely identify existing connections.

### `backend/scripts/audit_obsidian_vault.py`
Updated to be robust against networking issues.
- **Function**: Crawls the Obsidian Local REST API to list files and sizes.
- **Usage**: `poetry run python scripts/audit_obsidian_vault.py`
- **Key Update**: Defaults to `127.0.0.1` to avoid the IPv6 port conflict.

## 4. Configuration Tuning

Adjusted `backend/airweave/core/config.py` for stability:
- **`SYNC_BATCH_SIZE`**: Reduced from `64` to `16` to lower peak memory pressure.
- **`MAX_SEMANTIC_INPUT_LENGTH`**: Reduced to `20000` chars in `semantic.py` to prevent OOMs during embedding of massive files.

## Summary of Success
- **Sync Status**: Validated successful sync of **153 entities** from the user's vault.
- **Stability**: Worker memory stabilized at ~4.1GB during peak load (safe within 12GB limit).
- **Verifiably Correct**: Database entities matched the files on disk on the host.

## Detailed Documentation

For deep dives into specific topics, see:

-   **[Troubleshooting: Obsidian Connectivity](troubleshooting/OBSIDIAN_CONNECTIVITY.md)**: Detailed analysis of the IPv4/IPv6 port conflict and network flow diagrams.
-   **[Architecture: Memory Optimizations](architecture/MEMORY_OPTIMIZATIONS.md)**: Technical breakdown of the "Copy-Bomb" leak, the `chunk_base` fix, and memory model diagrams.
-   **[Architecture: Sync Flow](architecture/OBSIDIAN_SYNC_FLOW.md)**: Sequence diagram of the end-to-end sync process.
-   **[Operations: Utility Scripts](operations/SCRIPTS.md)**: Guide for `bootstrap_obsidian.py` and `audit_obsidian_vault.py`.
