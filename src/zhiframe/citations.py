"""Deterministic, contiguous source excerpts shared by extraction and review."""
from collections import Counter
import re
import unicodedata
from typing import Any

from .models import Evidence, ParsedSource


def source_spans(
    source: ParsedSource, *, limit: int = 300, split_lines: bool = True
) -> tuple[dict[str, Any], dict[str, Evidence]]:
    """Partition source without dropping text; IDs resolve only to server text.

    Normal sentence/word boundaries are preferred. An unusually long word can
    still require a hard boundary to respect Evidence's 300-character maximum.
    Short or whitespace-only pieces remain context without a selectable ID.
    A PDF line wrap can be kept inside the sentence without changing the text.
    """
    payload = source.model_dump(mode="json")
    anchors: dict[str, Evidence] = {}
    sentence_end = r"[。！？!?；;]|\.(?=\s|$)"
    break_pattern = re.compile(sentence_end + (r"|\n" if split_lines else r"|\n[ \t]*\n"))
    for unit in payload["units"]:
        text = unit.pop("text")
        spans, start = [], 0
        while start < len(text):
            end = min(start + limit, len(text))
            if 0 < len(text) - end < 8:
                end = len(text) - 8
            window = text[start:end]
            boundaries = [m.end() for m in break_pattern.finditer(window)
                          if m.end() >= 8 and (len(text) - start - m.end() == 0 or len(text) - start - m.end() >= 8)]
            if boundaries:
                end = start + boundaries[0]
            elif end < len(text):
                boundaries = [m.end() for m in re.finditer(r"\s+|[，,]", window) if m.end() >= 8]
                if boundaries:
                    end = start + boundaries[-1]
            exact = text[start:end]
            quote = exact.strip()
            evidence_id = None
            if len(quote) >= 8:
                evidence_id = f"E{len(anchors) + 1:04d}"
                anchors[evidence_id] = Evidence(unit_id=unit["id"], quote=quote)
            spans.append({"evidence_id": evidence_id, "text": exact})
            start = end
        unit["spans"] = spans
    return payload, anchors


def _search_terms(text: str) -> set[str]:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    terms = set()
    for match in re.finditer(r"[a-z0-9]+|[\u3400-\u9fff]+", normalized):
        word = match[0]
        if word.isascii():
            if len(word) > 1:
                terms.add(word)
        else:
            terms.update(word[i:i + 2] for i in range(len(word) - 1))
    return terms


def citation_hints(anchors: dict[str, Evidence], queries: dict[int, str]) -> dict[int, list[str]]:
    """Prioritize distinctive shared terms for model review. Never select a citation."""
    limit = 6
    if len(anchors) <= limit:
        return {}
    indexed = {identifier: _search_terms(evidence.quote) for identifier, evidence in anchors.items()}
    frequency = Counter(term for terms in indexed.values() for term in terms)
    suggestions = {}
    for index, query in queries.items():
        terms = _search_terms(query)
        matches = []
        for identifier, span_terms in indexed.items():
            shared = terms & span_terms
            if len(shared) >= 2:
                score = sum(1 / frequency[term] for term in sorted(shared))
                matches.append((score, identifier))
        matches.sort(key=lambda match: match[0], reverse=True)
        if matches:
            suggestions[index] = [identifier for _, identifier in matches[:limit]]
    return suggestions
