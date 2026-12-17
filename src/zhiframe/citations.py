"""Deterministic, contiguous source excerpts shared by extraction and review."""
import re
from typing import Any

from .models import Evidence, ParsedSource


def source_spans(source: ParsedSource, *, limit: int = 300) -> tuple[dict[str, Any], dict[str, Evidence]]:
    """Partition source without dropping text; IDs resolve only to server text.

    Normal sentence/word boundaries are preferred. An unusually long word can
    still require a hard boundary to respect Evidence's 300-character maximum.
    Short or whitespace-only pieces remain context without a selectable ID.
    """
    payload = source.model_dump(mode="json")
    anchors: dict[str, Evidence] = {}
    for unit in payload["units"]:
        text = unit.pop("text")
        spans, start = [], 0
        while start < len(text):
            end = min(start + limit, len(text))
            if 0 < len(text) - end < 8:
                end = len(text) - 8
            window = text[start:end]
            boundaries = [m.end() for m in re.finditer(r"[。！？!?；;\n]|\.(?=\s|$)", window)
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
