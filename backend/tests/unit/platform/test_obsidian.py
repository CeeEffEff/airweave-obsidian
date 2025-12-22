"""Tests for Obsidian source connector."""

from datetime import datetime
from unittest.mock import AsyncMock, PropertyMock, patch

import httpx
import pytest

from airweave.platform.entities.obsidian import ObsidianNoteEntity
from airweave.platform.sources.obsidian import ObsidianSource


@pytest.mark.asyncio
async def test_obsidian_source_generate_entities():
    # Mock credentials and config
    credentials = {"url": "https://localhost:27124", "api_key": "test_key"}
    config = {"batch_size": 2}

    # Create source instance
    source = await ObsidianSource.create(credentials, config)

    # Mock cursor
    with patch.object(ObsidianSource, "cursor", new_callable=PropertyMock) as mock_cursor:
        mock_cursor.return_value.data = {}

        # Mock responses for vault listing (with stats)
        mock_files_resp = {
            "files": [
                {"name": "note1.md", "path": "note1.md", "isDir": False, "mtime": 1700000000000, "ctime": 1600000000000, "size": 100},
                {"name": "folder", "path": "folder", "isDir": True, "mtime": 1700000000000, "ctime": 1600000000000, "size": 200},
            ]
        }
        mock_folder_resp = {
            "files": [
                {"name": "note2.md", "path": "folder/note2.md", "isDir": False, "mtime": 1700000000000, "ctime": 1600000000000, "size": 300},
            ]
        }

        # Mock stat response for individual file
        mock_stat_resp = {"path": "note1.md", "mtime": 1700000000000, "ctime": 1600000000000, "size": 100}

        with patch.object(ObsidianSource, "http_client") as mock_http_client:
            mock_client = AsyncMock()
            mock_http_client.return_value.__aenter__.return_value = mock_client

            # Setup sequence of responses for the client
            mock_client.get.side_effect = [
                # 1. Root vault listing
                AsyncMock(status_code=200, json=lambda: mock_files_resp, raise_for_status=lambda: None),
                # 2. Subfolder listing
                AsyncMock(status_code=200, json=lambda: mock_folder_resp, raise_for_status=lambda: None),
                # 3. Note 1 stats
                AsyncMock(status_code=200, json=lambda: mock_stat_resp, raise_for_status=lambda: None),
                # 4. Note 1 content
                AsyncMock(status_code=200, text="---\ntags: [work, obsidian]\n---\n# Note 1 content", raise_for_status=lambda: None),
                # 5. Note 2 stats
                AsyncMock(status_code=200, json=lambda: mock_folder_resp["files"][0], raise_for_status=lambda: None),
                # 6. Note 2 content
                AsyncMock(status_code=200, text="# Note 2 content", raise_for_status=lambda: None),
            ]

            entities = []
            async for entity in source.generate_entities():
                entities.append(entity)

            assert len(entities) == 2
            assert isinstance(entities[0], ObsidianNoteEntity)
            assert entities[0].title == "note1"
            assert "work" in entities[0].tags
            assert entities[0].last_modified == datetime.fromtimestamp(1700000000000 / 1000.0)
            assert entities[1].title == "note2"
            assert entities[1].path == "folder/note2.md"


@pytest.mark.asyncio
async def test_obsidian_source_incremental_sync():
    """Test that notes are skipped if they haven't been modified."""
    credentials = {"url": "https://localhost:27124", "api_key": "test_key"}
    source = await ObsidianSource.create(credentials)

    # Mock cursor
    with patch.object(ObsidianSource, "cursor", new_callable=PropertyMock) as mock_cursor:
        last_sync = datetime(2023, 1, 1)
        mock_cursor.return_value.data = {"modified_after": last_sync.isoformat()}

        # Mock responses: one old note, one new note
        mock_files_resp = {
            "files": [
                {"name": "old_note.md", "path": "old_note.md", "isDir": False, "mtime": int(datetime(2022, 12, 31).timestamp() * 1000)},
                {"name": "new_note.md", "path": "new_note.md", "isDir": False, "mtime": int(datetime(2023, 1, 2).timestamp() * 1000)},
            ]
        }

        with patch.object(ObsidianSource, "http_client") as mock_http_client:
            mock_client = AsyncMock()
            mock_http_client.return_value.__aenter__.return_value = mock_client

            mock_client.get.side_effect = [
                # 1. Vault listing
                AsyncMock(status_code=200, json=lambda: mock_files_resp, raise_for_status=lambda: None),
                # 2. new_note stats
                AsyncMock(status_code=200, json=lambda: {"mtime": int(datetime(2023, 1, 2).timestamp() * 1000)}, raise_for_status=lambda: None),
                # 3. new_note content
                AsyncMock(status_code=200, text="New content", raise_for_status=lambda: None),
            ]

            entities = []
            async for entity in source.generate_entities():
                entities.append(entity)

            # Only new_note should be synced
            assert len(entities) == 1
            assert entities[0].note_id == "new_note.md"


@pytest.mark.asyncio
async def test_obsidian_source_validate():
    credentials = {"url": "https://localhost:27124", "api_key": "test_key"}
    source = await ObsidianSource.create(credentials)

    with patch.object(ObsidianSource, "http_client") as mock_http_client:
        mock_client = AsyncMock()
        mock_http_client.return_value.__aenter__.return_value = mock_client

        # Success case
        mock_client.get.return_value = AsyncMock(
            status_code=200, json=lambda: {"service": "Obsidian Local REST API"}
        )
        assert await source.validate() is True

        # Failure case - wrong service
        mock_client.get.return_value = AsyncMock(status_code=200, json=lambda: {"service": "Something else"})
        assert await source.validate() is False

        # Failure case - 401
        mock_client.get.return_value = AsyncMock(status_code=401, text="Unauthorized")
        assert await source.validate() is False


@pytest.mark.asyncio
async def test_obsidian_source_validate_connection_error():
    """Test validate() when a connection error occurs."""
    credentials = {"url": "https://localhost:27124", "api_key": "test_key"}
    source = await ObsidianSource.create(credentials)

    with patch.object(ObsidianSource, "http_client") as mock_http_client:
        mock_client = AsyncMock()
        mock_http_client.return_value.__aenter__.return_value = mock_client
        mock_client.get.side_effect = httpx.ConnectError("Connection refused")

        with pytest.raises(ValueError) as excinfo:
            await source.validate()

        assert "Could not connect to Obsidian" in str(excinfo.value)
        assert "host.docker.internal" in str(excinfo.value)


@pytest.mark.asyncio
async def test_obsidian_source_list_format():
    """Test that notes are correctly synced when the API returns a list of strings."""
    credentials = {"url": "https://localhost:27124", "api_key": "test_key"}
    source = await ObsidianSource.create(credentials)

    # Mock cursor
    with patch.object(ObsidianSource, "cursor", new_callable=PropertyMock) as mock_cursor:
        mock_cursor.return_value.data = {}

        # Mock responses: just a list of strings
        mock_files_resp = ["note1.md", "note2.md", "README.md"]

        with patch.object(ObsidianSource, "http_client") as mock_http_client:
            mock_client = AsyncMock()
            mock_http_client.return_value.__aenter__.return_value = mock_client

            mock_client.get.side_effect = [
                # 1. Vault listing
                AsyncMock(status_code=200, json=lambda: mock_files_resp, raise_for_status=lambda: None),
                # 2. Note 1 stats
                AsyncMock(status_code=200, json=lambda: {}, raise_for_status=lambda: None),
                # 3. Note 1 content
                AsyncMock(status_code=200, text="Content 1", raise_for_status=lambda: None),
                # 4. Note 2 stats
                AsyncMock(status_code=200, json=lambda: {}, raise_for_status=lambda: None),
                # 5. Note 2 content
                AsyncMock(status_code=200, text="Content 2", raise_for_status=lambda: None),
                # 6. README.md stats
                AsyncMock(status_code=200, json=lambda: {}, raise_for_status=lambda: None),
                # 7. README.md content
                AsyncMock(status_code=200, text="Content 3", raise_for_status=lambda: None),
            ]

            entities = []
            async for entity in source.generate_entities():
                entities.append(entity)

            # Only .md files should be synced
            assert len(entities) == 3
            assert entities[0].note_id == "note1.md"
            assert entities[1].note_id == "note2.md"
            assert entities[2].note_id == "README.md"


@pytest.mark.asyncio
async def test_obsidian_source_invalid_stat_json():
    """Test that notes are correctly synced even if the stats JSON is invalid."""
    credentials = {"url": "https://localhost:27124", "api_key": "test_key"}
    source = await ObsidianSource.create(credentials)

    # Mock cursor
    with patch.object(ObsidianSource, "cursor", new_callable=PropertyMock) as mock_cursor:
        mock_cursor.return_value.data = {}

        # Mock responses: vault listing
        mock_files_resp = ["note1.md"]

        with patch.object(ObsidianSource, "http_client") as mock_http_client:
            mock_client = AsyncMock()
            mock_http_client.return_value.__aenter__.return_value = mock_client

            # stat_response.json() is a synchronous method in httpx.
            # We use a regular MagicMock for the response to handle sync methods correctly.
            from unittest.mock import MagicMock
            stat_mock = MagicMock(status_code=200)
            stat_mock.json.side_effect = ValueError("Invalid JSON")

            mock_client.get.side_effect = [
                # 1. Vault listing
                AsyncMock(status_code=200, json=lambda: mock_files_resp, raise_for_status=lambda: None),
                # 2. Note 1 stats (invalid JSON)
                stat_mock,
                # 3. Note 1 content
                AsyncMock(status_code=200, text="Content 1", raise_for_status=lambda: None),
            ]

            entities = []
            async for entity in source.generate_entities():
                entities.append(entity)

            # Note should still be synced with defaults
            assert len(entities) == 1
            assert entities[0].note_id == "note1.md"
            assert entities[0].last_modified is None


@pytest.mark.asyncio
async def test_obsidian_source_recursive_sync():
    """Test that notes in subdirectories are correctly discovered and synced."""
    credentials = {"url": "https://localhost:27124", "api_key": "test_key"}
    source = await ObsidianSource.create(credentials)

    # Mock cursor
    with patch.object(ObsidianSource, "cursor", new_callable=PropertyMock) as mock_cursor:
        mock_cursor.return_value.data = {}

        # Mock responses: root listing contains a directory
        root_files_resp = {
            "files": [
                {"name": "root_note.md", "path": "root_note.md", "isDir": False, "mtime": 1700000000000},
                {"name": "Subfolder", "path": "Subfolder", "isDir": True, "mtime": 1700000000000},
            ]
        }
        subfolder_files_resp = {
            "files": [
                {"name": "sub_note.md", "path": "Subfolder/sub_note.md", "isDir": False, "mtime": 1700000000000},
            ]
        }

        with patch.object(ObsidianSource, "http_client") as mock_http_client:
            mock_client = AsyncMock()
            mock_http_client.return_value.__aenter__.return_value = mock_client

            mock_client.get.side_effect = [
                # 1. Root vault listing
                AsyncMock(status_code=200, json=lambda: root_files_resp, raise_for_status=lambda: None),
                # 2. Subfolder listing
                AsyncMock(status_code=200, json=lambda: subfolder_files_resp, raise_for_status=lambda: None),
                # 3. root_note stats
                AsyncMock(status_code=200, json=lambda: root_files_resp["files"][0], raise_for_status=lambda: None),
                # 4. root_note content
                AsyncMock(status_code=200, text="Root content", raise_for_status=lambda: None),
                # 5. sub_note stats
                AsyncMock(status_code=200, json=lambda: subfolder_files_resp["files"][0], raise_for_status=lambda: None),
                # 6. sub_note content
                AsyncMock(status_code=200, text="Sub content", raise_for_status=lambda: None),
            ]

            entities = []
            async for entity in source.generate_entities():
                entities.append(entity)

            assert len(entities) == 2
            paths = [e.path for e in entities]
            assert "root_note.md" in paths
            assert "Subfolder/sub_note.md" in paths


@pytest.mark.asyncio
async def test_obsidian_source_url_encoding():
    """Test that file paths with spaces and special characters are correctly URL-encoded."""
    credentials = {"url": "https://localhost:27124", "api_key": "test_key"}
    source = await ObsidianSource.create(credentials)

    # Mock cursor
    with patch.object(ObsidianSource, "cursor", new_callable=PropertyMock) as mock_cursor:
        mock_cursor.return_value.data = {}

        file_with_spaces = "Folder Name/Note With Spaces.md"
        mock_files_resp = {"files": [{"name": "Note With Spaces.md", "path": file_with_spaces, "isDir": False}]}

        with patch.object(ObsidianSource, "http_client") as mock_http_client:
            mock_client = AsyncMock()
            mock_http_client.return_value.__aenter__.return_value = mock_client

            mock_client.get.side_effect = [
                # 1. Vault listing
                AsyncMock(status_code=200, json=lambda: mock_files_resp, raise_for_status=lambda: None),
                # 2. Note stats
                AsyncMock(status_code=200, json=lambda: {}, raise_for_status=lambda: None),
                # 3. Note content
                AsyncMock(status_code=200, text="Encoded content", raise_for_status=lambda: None),
            ]

            entities = []
            async for entity in source.generate_entities():
                entities.append(entity)

            assert len(entities) == 1
            assert entities[0].path == file_with_spaces

            # Verify URL encoding in calls
            import urllib.parse
            encoded_path = urllib.parse.quote(file_with_spaces)
            
            # The second and third calls should use the encoded path
            # First call is /vault/
            # Second call is /vault/Folder%20Name/Note%20With%20Spaces.md
            # Wait, the way I implemented _list_vault_recursive, the root listing is /vault/
            # But subsequent directory listings or file reads use encoded_path.
            
            call_urls = [args[0] for args, kwargs in mock_client.get.call_args_list]
            assert f"{source.url}/vault/{encoded_path}" in call_urls
