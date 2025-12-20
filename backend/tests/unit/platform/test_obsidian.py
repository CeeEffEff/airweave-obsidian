"""Tests for Obsidian source connector."""

import pytest
import httpx
from unittest.mock import AsyncMock, patch
from airweave.platform.sources.obsidian import ObsidianSource
from airweave.platform.entities.obsidian import ObsidianNoteEntity

@pytest.mark.asyncio
async def test_obsidian_source_generate_entities():
    # Mock credentials and config
    credentials = {
        "url": "https://localhost:27124",
        "api_key": "test_key"
    }
    config = {"include_tags": True}
    
    # Create source instance
    source = await ObsidianSource.create(credentials, config)
    
    # Mock responses
    mock_files_resp = {
        "files": ["note1.md", "folder/note2.md", "image.png"]
    }
    
    with patch("httpx.AsyncClient.get") as mock_get:
        # Mock vault listing
        mock_get.side_effect = [
            AsyncMock(status_code=200, json=lambda: mock_files_resp, raise_for_status=lambda: None),
            AsyncMock(status_code=200, text="# Note 1 content", raise_for_status=lambda: None),
            AsyncMock(status_code=200, text="# Note 2 content", raise_for_status=lambda: None),
        ]
        
        entities = []
        async for entity in source.generate_entities():
            entities.append(entity)
            
        assert len(entities) == 2
        assert isinstance(entities[0], ObsidianNoteEntity)
        assert entities[0].title == "note1"
        assert entities[0].content == "# Note 1 content"
        assert entities[1].title == "note2"
        assert entities[1].path == "folder/note2.md"

@pytest.mark.asyncio
async def test_obsidian_source_validate():
    credentials = {"url": "https://localhost:27124", "api_key": "test_key"}
    source = await ObsidianSource.create(credentials)
    
    with patch("httpx.AsyncClient.get") as mock_get:
        mock_get.return_value = AsyncMock(status_code=200)
        assert await source.validate() is True
        
        mock_get.return_value = AsyncMock(status_code=401)
        assert await source.validate() is False

@pytest.mark.asyncio
async def test_obsidian_source_create_with_pydantic_models():
    """Test create method with Pydantic models instead of dicts."""
    from airweave.platform.configs.auth import ObsidianAuthConfig
    from airweave.platform.configs.config import ObsidianConfig

    credentials = ObsidianAuthConfig(
        url="https://localhost:27124",
        api_key="secret-key"
    )
    config = ObsidianConfig(include_tags=True)

    source = await ObsidianSource.create(credentials, config=config)

    assert source.url == "https://localhost:27124"
    assert source.api_key == "secret-key"
    assert source.config["include_tags"] is True
@pytest.mark.asyncio
async def test_obsidian_source_validate_connection_error():
    """Test validate() when a connection error occurs."""
    credentials = {"url": "https://localhost:27124", "api_key": "test_key"}
    source = await ObsidianSource.create(credentials)

    with patch("httpx.AsyncClient.get") as mock_get:
        # Simulate a connection error
        mock_get.side_effect = httpx.ConnectError("Connection refused")

        with pytest.raises(ValueError) as excinfo:
            await source.validate()

        assert "Could not connect to Obsidian" in str(excinfo.value)
        assert "host.docker.internal" in str(excinfo.value)
