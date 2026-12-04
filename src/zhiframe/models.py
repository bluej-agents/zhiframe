from __future__ import annotations

from typing import Literal
from uuid import uuid4
from pydantic import BaseModel, ConfigDict, Field, field_validator


class SourceUnit(BaseModel):
    id: str
    location: str
    text: str


class ParsedSource(BaseModel):
    filename: str
    media_type: str
    units: list[SourceUnit]
    warnings: list[str] = Field(default_factory=list)

    @property
    def character_count(self) -> int:
        return sum(len(unit.text) for unit in self.units)


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    unit_id: str = Field(min_length=1, max_length=100)
    quote: str = Field(min_length=8, max_length=300)


class ContentSection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=1800)
    evidence: list[Evidence] = Field(min_length=1, max_length=4)


class ContentDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=160)
    summary: str = Field(min_length=1, max_length=1400)
    sections: list[ContentSection] = Field(min_length=1, max_length=12)

    @field_validator("sections")
    @classmethod
    def unique_section_ids(cls, sections: list[ContentSection]) -> list[ContentSection]:
        ids = [s.id for s in sections]
        if len(ids) != len(set(ids)):
            raise ValueError("内容段落编号不能重复")
        return sections


class SaveDraftRequest(BaseModel):
    revision: int = Field(ge=0)
    draft: ContentDraft


class RevisionRequest(BaseModel):
    revision: int = Field(ge=0)


ProjectStatus = Literal["uploaded", "distilling", "awaiting_review", "confirmed", "failed"]
