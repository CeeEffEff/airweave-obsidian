"""Obsidian source implementation using Local REST API."""

from typing import Any, AsyncGenerator, Dict, Optional

import httpx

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
)
class ObsidianSource(BaseSource):
    """Obsidian source implementation using the Local REST API plugin."""

    @classmethod
    async def create(cls, credentials: Any, config: Optional[Any] = None) -> "ObsidianSource":
        """Create a new Obsidian source instance.

        Args:
            credentials: Can be a dict or ObsidianAuthConfig object.
            config: Can be a dict or ObsidianConfig object.
        """
        instance = cls()

        # Handle credentials (could be dict or Pydantic model)
        if hasattr(credentials, "model_dump"):
            creds_dict = credentials.model_dump()
        elif isinstance(credentials, dict):
            creds_dict = credentials
        else:
            creds_dict = {}

        instance.url = creds_dict.get("url", "").rstrip("/")
        instance.api_key = creds_dict.get("api_key", "")

        # Handle config (could be dict or Pydantic model)
        if hasattr(config, "model_dump"):
            instance.config = config.model_dump()
        else:
            instance.config = config or {}

        return instance

    async def _get_headers(self) -> Dict[str, str]:
        """Get headers for authenticated requests."""
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
        }

    async def generate_entities(self) -> AsyncGenerator[BaseEntity, None]:
        """Generate entities from Obsidian."""
        async with httpx.AsyncClient(verify=False) as client:
            headers = await self._get_headers()

            # 1. List all files
            try:
                # The plugin usually lists files at /active or via searching /vault
                # We'll use the search/list functionality to get all markdown files
                response = await client.get(f"{self.url}/vault/", headers=headers)
                response.raise_for_status()
                files_data = response.json()

                # The response structure usually contains a list of files with their paths
                # We filter for .md files
                all_files = files_data.get("files", [])
                for file_path in all_files:
                    if not file_path.endswith(".md"):
                        continue

                    # 2. Fetch content for each note
                    # The API expects the path to be URL encoded or used as is if it's safe
                    note_response = await client.get(f"{self.url}/vault/{file_path}", headers=headers)
                    note_response.raise_for_status()

                    # The response body is usually the raw markdown
                    content = note_response.text

                    # 3. Extract metadata (basic for now)
                    title = file_path.split("/")[-1].replace(".md", "")
                    folder = "/".join(file_path.split("/")[:-1])

                    # Create breadcrumbs
                    breadcrumbs = []
                    if folder:
                        breadcrumbs.append(Breadcrumb(entity_id=folder, name=folder, entity_type="ObsidianFolder"))

                    yield ObsidianNoteEntity(
                        note_id=file_path,
                        title=title,
                        path=file_path,
                        content=content,
                        tags=[],  # Extraction logic can be added later
                        folder=folder,
                        breadcrumbs=breadcrumbs,
                        name=title,
                    )
            except Exception as e:
                self.logger.error(f"Error syncing Obsidian vault: {str(e)}")
                raise

    async def validate(self) -> bool:
        """Validate connection to Obsidian Local REST API.

        Checks if the API is reachable and the key is valid by hitting the root endpoint.
        """
        async with httpx.AsyncClient(verify=False) as client:
            headers = await self._get_headers()
            try:
                response = await client.get(f"{self.url}/", headers=headers)
                if response.status_code == 200:
                    return True

                self.logger.error(f"Obsidian validation failed: HTTP {response.status_code} - {response.text}")
                return False
            except httpx.ConnectError as e:
                self.logger.error(f"Obsidian connection error: {str(e)}")
                raise ValueError(
                    f"Could not connect to Obsidian at {self.url}. "
                    "If Airweave is running in Docker and Obsidian is on your Mac, "
                    "use https://host.docker.internal:3443/ instead of 127.0.0.1."
                ) from e
            except Exception as e:
                self.logger.error(f"Obsidian validation error: {str(e)}")
                raise
