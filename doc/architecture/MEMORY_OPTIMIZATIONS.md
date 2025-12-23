# Architecture: Memory Optimizations

This document describes the memory optimization strategies implemented to resolve OOM (Out of Memory) issues in the Airweave worker, specifically during the processing of large files.

## The "Copy-Bomb" Memory Leak

### Problem
The Airweave worker was crashing with OOM errors when processing files larger than ~50MB. Investigation revealed that memory usage scaled exponentially with the number of chunks generated from a file.

### Technical Analysis
The core issue was located in `airweave.platform.sync.entity_pipeline.py`.

The chunking logic roughly followed this pattern:
```python
# OLD BROKEN LOGIC
for chunk in chunks:
    # deep=True copies EVERYTHING, including the massive 'content' field
    new_entity = original_entity.model_copy(deep=True) 
    new_entity.content = chunk.text
    # ...
```

When `original_entity` contained a 50MB string in its `content` field, `model_copy(deep=True)` would duplicate that 50MB string for *every single chunk*.
- 1 file = 50MB
- 100 chunks = 100 * 50MB = **5GB of RAM**

This "copy-bomb" rapidly exhausted available memory.

```mermaid
flowchart TD
    subgraph Problem [Problem: The Copy Bomb]
        Orig[Original Entity<br/>Content: 50MB]
        Orig -->|model_copy deep=True| C1[Chunk 1<br/>Content: 50MB]
        Orig -->|model_copy deep=True| C2[Chunk 2<br/>Content: 50MB]
        Orig -.->|x 100| CN[Chunk N<br/>Content: 50MB]
        style C1 fill:#ffdddd
        style C2 fill:#ffdddd
        style CN fill:#ffdddd
    end
```

### Solution: The `chunk_base` Pattern

We introduced a pattern to create a lightweight "template" entity before entering the chunking loop.

```python
# NEW OPTIMIZED LOGIC

# 1. Create a lightweight base by clearing the heavy content
chunk_base = entity.model_copy(deep=True)
chunk_base.content = None
chunk_base.text = None

# 2. Use the lightweight base for all subsequent copies
for chunk in chunks:
    # This copy is cheap because 'content' is None
    new_entity = chunk_base.model_copy(deep=True)
    new_entity.content = chunk.text
    # ...
```

```mermaid
flowchart TD
    subgraph Solution [Solution: Chunk Base Pattern]
        Orig2[Original Entity<br/>Content: 50MB]
        Orig2 -->|Step 1: Create Base| Base[Chunk Base<br/>Content: None]
        Base -->|Step 2: Copy from Base| Safe1[Chunk 1<br/>Content: Small]
        Base -->|Step 2: Copy from Base| Safe2[Chunk 2<br/>Content: Small]
        style Base fill:#ddffdd
        style Safe1 fill:#ddffdd
        style Safe2 fill:#ddffdd
    end
```

By ensuring the source of the copy (`chunk_base`) does not hold the massive data, we prevent the duplication. The memory usage now scales with the size of the *chunks* (small), not the size of the *original file*.

## Garbage Collection Tuning

In addition to the algorithmic fix, we added explicit garbage collection triggers in high-volume loops:

1.  **`SyncOrchestrator`**: Calls `gc.collect()` after flushing a batch of entities.
2.  **`SemanticChunker`**: Calls `gc.collect()` after embedding massive documents.

These calls help return memory to the OS more aggressively, which is critical in constrained Docker environments.

## Configuration Tuning

To further reduce memory pressure, we adjusted the default configuration in `airweave.core.config`:

-   **`SYNC_BATCH_SIZE`**: Reduced from `64` to `16`. This limits the number of entities held in memory simultaneously during database upserts.
-   **`MAX_SEMANTIC_INPUT_LENGTH`**: Reduced to `20,000` tokens/chars. This forces huge files to be processed in smaller sub-batches during semantic chunking.
