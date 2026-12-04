"""Generation-only brevity checks, separate from editable/persisted draft schema.

These checks enforce measurable bounds and exact duplicates, not semantic truth.
All source units remain available for citation; no generated text is truncated.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import ceil
import re
import unicodedata

from .errors import ProductError
from .models import ContentDraft, ParsedSource

REFERENCE_HEADING = re.compile(
    r"(?im)^[ \t]*(?:参考来源|参考文献|参考资料|资料来源|references|sources)[ \t]*[:：]"
)


def character_count(value: str) -> int:
    return len("".join(value.split()))


def source_body_characters(source: ParsedSource) -> int:
    # A clearly labelled bibliography within a unit does not enlarge the writing
    # budget. This is accounting only: the complete unit still goes to the model.
    total = 0
    for unit in source.units:
        heading = REFERENCE_HEADING.search(unit.text)
        total += character_count(unit.text[:heading.start()] if heading else unit.text)
    return total


def narrative_characters(draft: ContentDraft) -> int:
    return character_count(draft.title + draft.summary + "".join(s.title + s.body for s in draft.sections))


@dataclass(frozen=True)
class GenerationPolicy:
    source_characters: int
    max_sections: int
    max_narrative_characters: int
    max_summary_characters: int = 70
    max_title_characters: int = 40
    max_section_title_characters: int = 24
    max_section_body_characters: int = 160
    max_quote_characters: int = 140

    @classmethod
    def for_source(cls, source: ParsedSource) -> "GenerationPolicy":
        length = source_body_characters(source)
        sections = 3 if length < 400 else 4 if length <= 1000 else 6
        return cls(length, sections, min(850, max(220, ceil(length * .4))))

    def instruction(self) -> str:
        return (
            "\n本次生成约束（去掉空白后按字符计数；不要求写满）：\n"
            f"- 最多{self.max_sections}个核心内容段，短资料可以只有1段。\n"
            f"- 总标题、概述、各段标题和正文合计不超过{self.max_narrative_characters}字符；原文引文另计。\n"
            f"- 总标题最多{self.max_title_characters}字符，概述最多{self.max_summary_characters}字符，概述只用一两句话交代主题，不再罗列所有重点。\n"
            f"- 各段标题最多{self.max_section_title_characters}字符，正文最多{self.max_section_body_characters}字符。\n"
            f"- 每条引文保持8至{self.max_quote_characters}字符，必要时可用多条引文覆盖合并后的观点；不能删掉会改变含义的条件来凑长度。\n"
        )


def _canonical(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return "".join(c for c in value if not c.isspace() and not unicodedata.category(c).startswith("P"))


def validate_generation(draft: ContentDraft, policy: GenerationPolicy) -> None:
    """Reject invalid automatic drafts; never constrain later human edits."""
    def fail(message: str):
        raise ProductError(message, code="generation_quality", status=502)

    if len(draft.sections) > policy.max_sections:
        fail(f"当前有{len(draft.sections)}个内容段，最多允许{policy.max_sections}个；请按核心问题合并重复观点。")
    if character_count(draft.title) > policy.max_title_characters:
        fail(f"总标题过长，请控制在{policy.max_title_characters}字符以内。")
    if character_count(draft.summary) > policy.max_summary_characters:
        fail(f"概述有{character_count(draft.summary)}字符，请缩至{policy.max_summary_characters}字符以内，避免重复正文。")
    titles, bodies = set(), set()
    for index, section in enumerate(draft.sections, 1):
        title, body = _canonical(section.title), _canonical(section.body)
        if title in titles or body in bodies:
            fail(f"第{index}段与其他段落完全重复，请合并后重新组织。")
        titles.add(title)
        bodies.add(body)
        if character_count(section.title) > policy.max_section_title_characters:
            fail(f"第{index}段标题过长，请缩至{policy.max_section_title_characters}字符以内。")
        if character_count(section.body) > policy.max_section_body_characters:
            fail(f"第{index}段正文有{character_count(section.body)}字符，请在保留条件与否定信息的前提下缩至{policy.max_section_body_characters}字符以内。")
        if any(character_count(e.quote) > policy.max_quote_characters for e in section.evidence):
            fail(f"第{index}段引文过长，请选取不超过{policy.max_quote_characters}字符的连续原文，必要时分成多条引用。")
    actual = narrative_characters(draft)
    if actual > policy.max_narrative_characters:
        fail(f"标题、概述和正文共有{actual}字符，超过本次{policy.max_narrative_characters}字符上限；请合并同义内容，不要逐段复述。")
