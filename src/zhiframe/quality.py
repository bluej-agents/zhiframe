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
    suggested_sections: int = 1
    max_output_tokens: int = 4096

    @classmethod
    def for_source(cls, source: ParsedSource) -> "GenerationPolicy":
        length = source_body_characters(source)
        if length < 400:
            return cls(length, 3, 220)
        if length <= 1000:
            return cls(length, 6, min(650, ceil(length * .62)),
                       max_summary_characters=90, max_section_body_characters=190, suggested_sections=4)
        if length <= 2500:
            return cls(length, 8, min(1300, max(650, ceil(length * .6))),
                       max_summary_characters=110, max_section_body_characters=235, suggested_sections=5)
        if length <= 6500:
            return cls(length, 10, min(2150, max(1300, ceil(length * .44))),
                       max_summary_characters=130, max_section_body_characters=280,
                       suggested_sections=7, max_output_tokens=6144)
        return cls(length, 12, min(4200, ceil(length * .42)),
                   max_summary_characters=170, max_section_body_characters=360,
                   suggested_sections=10, max_output_tokens=8192)

    def instruction(self) -> str:
        instructions = (
            "\n本次生成约束（去掉空白后按字符计数；不要求写满）：\n"
            f"- 建议{self.suggested_sections}至{self.max_sections}个独立重点。"
            "独立观点较少时可以少于建议数量，不为凑数拆开同一观点。\n"
            f"- 总标题、概述、各段标题和正文合计不超过{self.max_narrative_characters}字符；原文引文另计。\n"
            f"- 各段共享总篇幅，优先按约{self.max_narrative_characters * 4 // 5}字符规划全文，再检查总量，不要让每一段都写到上限。\n"
            f"- 总标题最多{self.max_title_characters}字符，概述最多{self.max_summary_characters}字符，概述只用一两句话交代主题，不再罗列所有重点。\n"
            f"- 各段标题最多{self.max_section_title_characters}字符，正文最多{self.max_section_body_characters}字符。\n"
            "- 先通读全部原文，覆盖开头、中段与后段有实质区别的论点。"
            "每个重点说明论点及其理由或做法，尽量保留能解释观点的原文例子、关键数据和限制条件。\n"
            f"- 每条引文保持8至{self.max_quote_characters}字符，必要时可用多条引文覆盖合并后的观点；不能删掉会改变含义的条件来凑长度。\n"
        )
        if self.source_characters >= 2500:
            instructions += (
                "- 长资料先辨认原文的章节任务和论证顺序。"
                "给每个承载独立问题、机制、框架或练习的主要章节分配空间，再合并真正重复的内容。\n"
                "- 优先保留会改变理解的细节。实验写清做法和反直觉结果，"
                "框架写清各维度和类型之间的区别，例子写清它如何支持观点。"
                "区分作者主张、研究描述和类比，不把解释性比喻写成证据。\n"
                "- 有多步练习时，保留原来的分组、顺序、关键提问和最终要做的事。"
                "不要把几组可独立操作的练习压成一个长段。"
                "检查反例、例外与关键限制是否被合并时丢失。\n"
            )
        return instructions


def _canonical(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return "".join(c for c in value if not c.isspace() and not unicodedata.category(c).startswith("P"))


def generation_issues(draft: ContentDraft, policy: GenerationPolicy) -> list[str]:
    """Return measurable issues in priority order for a single correction."""
    issues = []
    fail = issues.append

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
    return issues


def validate_generation(draft: ContentDraft, policy: GenerationPolicy) -> None:
    """Reject invalid automatic drafts; never constrain later human edits."""
    issues = generation_issues(draft, policy)
    if issues:
        raise ProductError(issues[0], code="generation_quality", status=502)
