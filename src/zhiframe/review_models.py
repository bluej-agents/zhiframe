from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import Evidence


class ReviewItem(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    field: Literal["title", "summary", "section"]
    section_id: str | None = None
    verdict: Literal["supported", "contradicted", "insufficient", "uncertain", "unchecked"]
    explanation: str = Field(min_length=1, max_length=600)
    evidence: list[Evidence] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def valid_target_and_support(self):
        if self.field == "section":
            if not self.section_id or not self.section_id.strip():
                raise ValueError("Section review needs an id")
        elif self.section_id is not None:
            raise ValueError("Only sections have ids")
        if self.verdict in {"supported", "contradicted"} and not self.evidence:
            raise ValueError("This verdict requires evidence")
        if self.verdict == "unchecked" and self.evidence:
            raise ValueError("An unchecked item cannot have evidence")
        return self


class ContentReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ReviewItem] = Field(min_length=3)
