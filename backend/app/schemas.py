from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.db.models import SourceCategory, VersionStatus


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str


class VersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    version_number: int
    filename: str
    sha256: str
    size_bytes: int
    page_count: int | None
    status: VersionStatus
    stalled: bool = False
    error: str | None
    attempts: int
    source_url: str | None
    extracted_metadata: dict
    created_at: datetime
    processed_at: datetime | None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    category: SourceCategory
    identifier: str | None
    created_at: datetime
    versions: list[VersionOut]


class DocumentPatch(BaseModel):
    title: str | None = Field(default=None, max_length=500)
    category: SourceCategory | None = None
    identifier: str | None = Field(default=None, max_length=120)


class PageOut(BaseModel):
    page_number: int
    text: str


class PassageOut(BaseModel):
    chunk_id: int
    document_id: uuid.UUID
    version_id: uuid.UUID
    document_title: str
    document_identifier: str | None
    category: str
    page_number: int
    start_char: int
    end_char: int
    heading: str | None
    text: str
    score: float
    ranks: dict[str, int | None]


class SearchOut(BaseModel):
    query_identifiers: list[str]
    channels: list[str]
    timings_ms: dict[str, float]
    passages: list[PassageOut]


class AskIn(BaseModel):
    content: str = Field(min_length=2, max_length=4000)
    document_ids: list[uuid.UUID] | None = None
    categories: list[SourceCategory] | None = None


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    role: str
    content: str
    payload: dict
    created_at: datetime


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationSummary(ConversationOut):
    question_count: int = 0
    cited_documents: list[str] = []


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]
