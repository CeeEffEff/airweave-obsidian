"""Obsidian entity schemas."""

from datetime import datetime
from typing import List, Optional

from airweave.platform.entities._airweave_field import AirweaveField
from airweave.platform.entities._base import BaseEntity


class ObsidianNoteEntity(BaseEntity):
    """Schema for an Obsidian note.

    Reference:
        https://github.com/vrtmrz/obsidian-local-rest-api
    """

    note_id: str = AirweaveField(..., description="Unique ID for the note (usually path).", is_entity_id=True)
    title: str = AirweaveField(..., description="Title of the note.", embeddable=True, is_name=True)
    path: str = AirweaveField(..., description="Path of the note within the vault.", embeddable=True)
    content: str = AirweaveField(..., description="Markdown content of the note.", embeddable=True)
    tags: List[str] = AirweaveField(default_factory=list, description="Tags associated with the note.", embeddable=True)
    folder: Optional[str] = AirweaveField(None, description="Folder containing the note.", embeddable=True)
    created_at_time: Optional[datetime] = AirweaveField(None, description="Time the note was created.", is_created_at=True)
    last_modified: Optional[datetime] = AirweaveField(None, description="Time the note was last modified.", is_updated_at=True)
