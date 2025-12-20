import asyncio
import os

# Set dummy env vars to satisfy Settings validation
os.environ["FIRST_SUPERUSER"] = "admin@example.com"
os.environ["FIRST_SUPERUSER_PASSWORD"] = "testtesttesttest"
os.environ["ENCRYPTION_KEY"] = "testtesttesttesttesttesttesttest"
os.environ["STATE_SECRET"] = "testtesttesttesttesttesttesttest"
os.environ["POSTGRES_HOST"] = "localhost"
os.environ["POSTGRES_USER"] = "postgres"
os.environ["POSTGRES_PASSWORD"] = "postgres"
os.environ["MISTRAL_API_KEY"] = "test"
os.environ["OPENAI_API_KEY"] = "test"
os.environ["ANTHROPIC_API_KEY"] = "test"
os.environ["COHERE_API_KEY"] = "test"
os.environ["QDRANT_HOST"] = "localhost"

import uuid

from airweave.api.context import ApiContext
from airweave.core.config import settings
from airweave.core.logging import logger
from airweave.core.shared_models import AuthMethod
from airweave.platform.embedders import DenseEmbedder
from airweave.schemas import Organization
from airweave.search.factory import SearchFactory


async def test_embedder_factory():
    print("--- Testing Embedder Factory ---")

    # Test case 1: OpenAI key present, vector size 3072
    old_key = settings.OPENAI_API_KEY
    settings.OPENAI_API_KEY = "sk-test"
    try:
        embedder = DenseEmbedder(vector_size=3072)
        print(f"Vector size 3072, API key present: {type(embedder).__name__}")
        assert "OpenAIDenseEmbedder" in type(embedder).__name__
    finally:
        settings.OPENAI_API_KEY = old_key

    # Test case 2: OpenAI key missing, any vector size
    old_key = settings.OPENAI_API_KEY
    settings.OPENAI_API_KEY = None
    try:
        embedder = DenseEmbedder(vector_size=3072)
        print(f"Vector size 3072, API key missing: {type(embedder).__name__}")
        assert "FastDenseEmbedder" in type(embedder).__name__
    finally:
        settings.OPENAI_API_KEY = old_key

    # Test case 3: Vector size 384 (local)
    embedder = DenseEmbedder(vector_size=384)
    print(f"Vector size 384: {type(embedder).__name__}")
    assert "FastDenseEmbedder" in type(embedder).__name__


async def test_anthropic_registration():
    print("\n--- Testing Anthropic Registration ---")
    factory = SearchFactory()
    org = Organization(
        id=uuid.uuid4(),
        name="test",
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        modified_at="2024-01-01T00:00:00",
    )
    ctx = ApiContext(logger=logger, db=None, request_id="test", organization=org, auth_method=AuthMethod.API_KEY)
    available_keys = factory._get_available_api_keys()
    print(f"Available keys in factory: {list(available_keys.keys())}")
    assert "anthropic" in available_keys

    # Mock ANTHROPIC_API_KEY
    old_key = settings.ANTHROPIC_API_KEY
    try:
        # Test creating a provider for reranking (which we enabled for anthropic)
        providers = factory._init_all_providers_for_operation("reranking", {"anthropic": "sk-ant-test"}, ctx, 1536)
        provider_names = [type(p).__name__ for p in providers]
        print(f"Initialized providers for reranking: {provider_names}")
        assert "AnthropicProvider" in provider_names
    finally:
        settings.ANTHROPIC_API_KEY = old_key


if __name__ == "__main__":
    asyncio.run(test_embedder_factory())
    asyncio.run(test_anthropic_registration())
