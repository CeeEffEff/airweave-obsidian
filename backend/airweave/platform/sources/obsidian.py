"""Obsidian source implementation using the Local REST API plugin."""

import urllib.parse
from datetime import datetime
from typing import Any, AsyncGenerator, Dict, List, Optional

import httpx
import yaml

from airweave.platform.cursors import ObsidianCursor
from airweave.platform.decorators import source
from airweave.platform.entities._base import BaseEntity, Breadcrumb
from airweave.platform.entities.obsidian import ObsidianNoteEntity
from airweave.platform.sources._base import BaseSource
from airweave.schemas.source_connection import AuthenticationMethod


@source(
    name="Obsidian",
    short_name="obsidian",
    auth_methods=[AuthenticationMethod.DIRECT],
    auth_config_class="ObsidianAuthConfig",
    config_class="ObsidianConfig",
    labels=["Notes", "Knowledge Management"],
    supports_continuous=True,
    cursor_class=ObsidianCursor,
)
class ObsidianSource(BaseSource):
    """Obsidian source implementation using the Local REST API plugin."""

    class ObsidianAccessError(Exception):
        """Standard error for Obsidian access issues."""

        def __init__(self, message: str, status: Optional[int] = None):
            """Initialize the error with a message and status code."""
            super().__init__(message)
            self.status = status

    @classmethod
    async def create(cls, credentials: Any, config: Optional[Any] = None) -> "ObsidianSource":
        """Create a new Obsidian source instance.

        Args:
            credentials: Can be a dict or ObsidianAuthConfig object.
            config: Can be a dict or ObsidianConfig object.
        """
        instance = cls()

        # Handle credentials
        if hasattr(credentials, "model_dump"):
            creds_dict = credentials.model_dump()
        elif isinstance(credentials, dict):
            creds_dict = credentials
        else:
            creds_dict = {}

        instance.url = creds_dict.get("url", "").rstrip("/")
        instance.api_key = creds_dict.get("api_key", "")

        # Handle config
        if hasattr(config, "model_dump"):
            instance.config = config.model_dump()
        else:
            instance.config = config or {}

        return instance

    def _get_headers(self) -> Dict[str, str]:
        """Get headers for authenticated requests."""
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
        }

    async def _fetch_note_worker(self, file_path: str) -> AsyncGenerator[BaseEntity, None]:
        """Worker to fetch content and metadata for a single note."""
        headers = self._get_headers()
        async with self.http_client(verify=False) as client:
            try:
                # 1. Fetch metadata/stats
                encoded_path = urllib.parse.quote(file_path)
                stat_response = await client.get(
                    f"{self.url}/vault/{encoded_path}", headers={**headers, "Accept": "application/vnd.olra.v1.stat+json"}
                )

                stat_data = {}
                if stat_response.status_code == 200:
                    try:
                        # Check if response is actually JSON and not empty
                        if stat_response.status_code == 200 and stat_response.text.strip():
                            stat_data = stat_response.json()
                    except Exception as e:
                        # Only log warning if it's truly unexpected (not a simple string list fallback)
                        self.logger.debug(f"Could not parse stats for {file_path}: {str(e)}")

                # 2. Fetch content
                note_response = await client.get(f"{self.url}/vault/{encoded_path}", headers=headers)
                note_response.raise_for_status()
                content = note_response.text

                # 3. Extract metadata & build entity
                title = file_path.split("/")[-1].replace(".md", "")
                folder = "/".join(file_path.split("/")[:-1])
                tags = self._extract_tags(content)

                breadcrumbs = [
                    Breadcrumb(entity_id=part, name=part, entity_type="ObsidianFolder") for part in folder.split("/") if part
                ]

                mtime, ctime = stat_data.get("mtime"), stat_data.get("ctime")
                last_modified = datetime.fromtimestamp(mtime / 1000.0) if mtime else None
                created_at_time = datetime.fromtimestamp(ctime / 1000.0) if ctime else None

                yield ObsidianNoteEntity(
                    note_id=file_path,
                    title=title,
                    path=file_path,
                    content=content,
                    tags=tags,
                    folder=folder,
                    breadcrumbs=breadcrumbs,
                    name=title,
                    last_modified=last_modified,
                    created_at_time=created_at_time,
                )

                if last_modified:
                    current_max = self.cursor.data.get("modified_after")
                    if not current_max or last_modified > datetime.fromisoformat(current_max):
                        self.cursor.update(modified_after=last_modified.isoformat())

            except Exception as e:
                self.logger.error(f"Error fetching note {file_path}: {str(e)}")

    def _extract_tags(self, content: str) -> List[str]:
        """Extract tags from Obsidian frontmatter."""
        if not content.startswith("---"):
            return []
        try:
            _, frontmatter_str, _ = content.split("---", 2)
            frontmatter = yaml.safe_load(frontmatter_str)
            if isinstance(frontmatter, dict):
                tags = frontmatter.get("tags", [])
                return [tags] if isinstance(tags, str) else tags
        except Exception:
            pass
        return []

    async def generate_entities(self) -> AsyncGenerator[BaseEntity, None]:
        """Generate entities from Obsidian vault with incremental sync and concurrency."""
        headers = self._get_headers()
        # Get start date from cursor for incremental sync
        cursor_data = self.cursor.data if self.cursor else {}
        modified_after = cursor_data.get("modified_after")
        if modified_after and isinstance(modified_after, str):
            modified_after = datetime.fromisoformat(modified_after)

        async with self.http_client(verify=False) as client:
            try:
                # 1. List all files recursively and their stats
                files_to_sync = await self._list_vault_recursive(client, headers, modified_after)

                if not files_to_sync:
                    self.logger.info("No new or modified notes to sync in Obsidian.")
                    return

                self.logger.info(f"Syncing {len(files_to_sync)} notes from Obsidian vault.")

                # 2. Fetch content for each note concurrently
                # Heartbeat during recursive listing/fetching to keep job alive
                await self.heartbeat()
                async for entity in self.process_entities_concurrent(
                    items=files_to_sync,
                    worker=self._fetch_note_worker,
                    batch_size=self.config.get("batch_size", 10),
                ):
                    yield entity

            except httpx.HTTPStatusError as e:
                status = e.response.status_code
                text = e.response.text
                self.logger.error(f"Obsidian API error {status}: {text}")
                raise self.ObsidianAccessError(f"Obsidian API error: {text}", status=status)
            except Exception as e:
                self.logger.error(f"Error syncing Obsidian vault: {str(e)}")
                raise

    async def _list_vault_recursive(
        self, client: httpx.AsyncClient, headers: Dict[str, str], modified_after: Optional[datetime], path: str = ""
    ) -> List[str]:
        """Recursively list all .md files in the vault."""
        # Heartbeat at the start of listing a directory
        await self.heartbeat()
        files_to_sync = []
        # Normalize path to avoid double slashes and ensure no leading slash
        path = path.replace("//", "/").lstrip("/")
        encoded_path = urllib.parse.quote(path)
        url = f"{self.url}/vault/{encoded_path}" if path else f"{self.url}/vault/"

        try:
            self.logger.debug(f"Fetching vault path: {url}")
            response = await client.get(url, headers={**headers, "Accept": "application/vnd.olra.v1.stat+json"})
            response.raise_for_status()

            # Check for empty response
            text = response.text
            if not text.strip():
                self.logger.debug(f"Empty response for vault path: {url}")
                return []

            files_data = response.json()
            if not path:  # Only for debugging
                self.logger.debug(f"Root entries: {files_data}")

            # Handle different response formats
            if isinstance(files_data, dict):
                all_entries = files_data.get("files", [])
            elif isinstance(files_data, list):
                all_entries = files_data
            else:
                all_entries = []

            for entry in all_entries:
                if isinstance(entry, dict):
                    name = entry.get("name")
                    is_dir = entry.get("isDir", False)
                    entry_path = entry.get("path", "").replace("//", "/").lstrip("/")
                    mtime = entry.get("mtime")
                else:
                    # Fallback for simple string lists
                    name = str(entry)
                    # Use trailing slash as a stronger indicator for directories
                    is_dir = name.endswith("/") or "." not in name
                    entry_path = f"{path}/{name}".replace("//", "/").lstrip("/") if path else name.lstrip("/")
                    mtime = None

                if is_dir:
                    # Recursively list directory
                    files_to_sync.extend(await self._list_vault_recursive(client, headers, modified_after, entry_path))
                elif entry_path.endswith(".md"):
                    # Check modified_after if available
                    if mtime and modified_after:
                        note_mtime = datetime.fromtimestamp(mtime / 1000.0)
                        if note_mtime <= modified_after:
                            continue
                    files_to_sync.append(entry_path)

        except Exception as e:
            self.logger.warning(f"Error listing path '{path}': {str(e)}")

        return files_to_sync

    async def validate(self) -> bool:
        """Validate connection to Obsidian Local REST API."""
        headers = self._get_headers()
        async with self.http_client(verify=False) as client:
            try:
                # Check root endpoint which returns plugin info
                response = await client.get(f"{self.url}/", headers=headers)

                if response.status_code == 200:
                    # Double check it's actually the Obsidian Local REST API
                    data = response.json()
                    if data.get("service") == "Obsidian Local REST API":
                        return True

                self.logger.error(f"Obsidian validation failed: HTTP {response.status_code} - {response.text}")
                return False

            except httpx.ConnectError as e:
                self.logger.error(f"Obsidian connection error: {str(e)}")
                # Provide helpful Docker networking advice
                error_msg = f"Could not connect to Obsidian at {self.url}. "
                if "127.0.0.1" in self.url or "localhost" in self.url:
                    error_msg += (
                        "If Airweave is running in Docker and Obsidian is on your Mac, "
                        "you MUST use https://host.docker.internal:3443/ instead of localhost/127.0.0.1. "
                    )
                error_msg += "Ensure the 'Local REST API' plugin is installed and enabled in Obsidian."
                raise ValueError(error_msg) from e
            except Exception as e:
                self.logger.error(f"Obsidian validation error: {str(e)}")
                raise
