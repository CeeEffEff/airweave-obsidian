# Architecture: Obsidian Sync Flow

This document visualizes the end-to-end flow of an Obsidian sync operation, detailing the interactions between the Temporal Worker, the Obsidian Source implementation, the Local REST API, and the Database.

## Sync Sequence Diagram

```mermaid
sequenceDiagram
    participant Worker as Temporal Worker
    participant Source as ObsidianSource
    participant API as Obsidian Local REST API
    participant DB as Postgres DB

    Note over Worker, DB: Job Started (Triggered by Orchestrator)

    Worker->>Source: run()
    
    rect rgb(240, 248, 255)
        Note right of Source: Validation Phase
        Source->>API: GET / (root)
        API-->>Source: 200 OK {"service": "Obsidian Local REST API"}
    end

    rect rgb(255, 250, 240)
        Note right of Source: Discovery Phase
        Source->>Source: _list_vault_recursive()
        Source->>API: GET /vault/ (stat+json)
        API-->>Source: 200 OK {files: [...]}
        Note right of Source: Recursively fetches folder contents
    end

    rect rgb(240, 255, 240)
        Note right of Source: Processing Phase (Concurrent)
        loop For each batch of files
            Source->>API: GET /vault/path/to/note.md
            API-->>Source: Note Content + Metadata
            
            Source->>Source: generate_entities()
            Note right of Source: Markdown Parsing & Chunking
            
            Source->>DB: Upsert Entities (Batch)
        end
    end
    
    Worker->>DB: Update Sync Job Status -> COMPLETED
    Note over Worker, DB: Job Finished
```

## detailed Steps

1.  **Validation**: The worker first checks connectivity by hitting the root endpoint of the configured URL. It expects the typical JSON identification response from the Obsidian Local REST API.
2.  **Discovery**: The `_list_vault_recursive` method crawls the vault structure. Efficiency depends on the API's ability to return folder listings (which it does via the `/vault/` endpoint).
3.  **Processing**: Files are fetched concurrently. The content is parsed, and chunks are generated using the `ObsidianNoteEntity` model.
4.  **Upsert**: Processed entities are written to the database in batches (currently configured to 16 items per batch for stability).
