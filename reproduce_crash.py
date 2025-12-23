import asyncio
import os
import sys

# Add backend to path
sys.path.append(os.path.join(os.getcwd(), "backend"))

from airweave.platform.chunkers.semantic import SemanticChunker
from airweave.platform.embedders.fastembed import FastDenseEmbedder


async def reproduce():
    chunker = SemanticChunker()
    embedder = FastDenseEmbedder()

    file_path = "/Users/conor.fehilly/Documents/repos/ultimate-dx-example/.obsidian-vault/20-daily/2025-12-19.md"
    if not os.path.exists(file_path):
        print(f"File not found: {file_path}")
        return

    with open(file_path, "r") as f:
        content = f.read()

    print(f"File size: {len(content)} characters")

    class MockProgress:
        async def heartbeat(self):
            # print("Heartbeat...")
            pass

    class MockSyncContext:
        def __init__(self):
            self.progress = MockProgress()

    ctx = MockSyncContext()

    print("Starting semantic chunking...")
    results = await chunker.chunk_batch([content], ctx)
    chunks = results[0]
    print(f"Generated {len(chunks)} chunks.")

    # We need to wrap chunks in dicts as _embed_entities expects
    # Actually FastDenseEmbedder.embed_many expects List[str]
    texts = [c["text"] for c in chunks]

    print("Starting embedding...")
    try:
        # FastDenseEmbedder.embed_many(texts, sync_context)
        embeddings = await embedder.embed_many(texts, ctx)
        print(f"Success! Generated {len(embeddings)} embeddings.")
    except Exception as e:
        print(f"Failed with exception: {e}")


if __name__ == "__main__":
    asyncio.run(reproduce())
