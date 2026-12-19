"""Read-only outline preview from a current confirmation, without model or speech calls."""
from __future__ import annotations

from copy import deepcopy
import re

from .models import ContentDraft


def make_mindmap_preview(snapshot: dict, source: dict) -> dict:
    draft = ContentDraft.model_validate(snapshot['draft'])
    units = {str(unit['id']): unit for unit in source['units']}
    # Reading estimates are for silent preview only; never presented as voice alignment.
    intro_end = max(4.0, len(draft.summary) / 6)
    cursor = intro_end
    sections = []
    for original in draft.sections:
        item = deepcopy(original.model_dump(mode='json'))
        item['start'] = round(cursor, 3)
        cursor += max(7.0, (len(original.title) + len(original.body)) / 6)
        item['end'] = round(cursor, 3)
        for evidence in item['evidence']:
            evidence['location'] = units.get(evidence['unit_id'], {}).get('location', '原文依据')
        sections.append(item)
    return {
        'project_id': snapshot['project_id'], 'revision': snapshot['revision'],
        'source_hash': snapshot['source_hash'], 'title': draft.title, 'summary': draft.summary,
        'sections': sections, 'intro_end': round(intro_end, 3), 'duration': round(cursor + 4, 3),
        'timing_status': 'reading_estimate', 'structure_status': 'confirmed_section_order',
    }


def render_mindmap_markdown(plan: dict, groups: list[dict] | None = None) -> str:
    """Export confirmed mindmap content as editable Markdown outline with source citations."""
    lines = [f"# {plan['title']}", "", f"> {plan['summary']}", ""]
    by_id = {s['id']: s for s in plan['sections']}

    def append_section(section: dict, heading_level: str, index_label: str) -> None:
        lines.append(f"{heading_level} {index_label} {section['title']}".strip())
        lines.append("")
        lines.append(section['body'])
        if section.get('evidence'):
            lines.append("")
            for ev in section['evidence']:
                quote_text = " ".join(str(ev.get('quote', '')).split())
                loc = ev.get('location', '原文依据')
                lines.append(f"- 原文依据（{loc}）：「{quote_text}」")
        lines.append("")

    if groups:
        for gi, group in enumerate(groups, 1):
            lines.append(f"## {gi:02d} {group['title']}")
            if group.get('rationale'):
                lines.append("")
                lines.append(f"*{group['rationale']}*")
            lines.append("")
            for si, sid in enumerate(group.get('section_ids', []), 1):
                section = by_id.get(sid)
                if section:
                    append_section(section, "###", f"{gi}.{si}")
    else:
        for idx, section in enumerate(plan['sections'], 1):
            append_section(section, "##", f"{idx:02d}")
    return "\n".join(lines).rstrip() + "\n"


def _mermaid_label(text: str, limit: int = 44) -> str:
    cleaned = re.sub(r"[\r\n\t]+", " ", str(text or "")).strip()
    cleaned = re.sub(r'["()\[\]{}<>`]', " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > limit:
        cleaned = cleaned[: limit - 1].rstrip() + "…"
    return cleaned or "未命名"


def render_mindmap_mermaid(plan: dict, groups: list[dict] | None = None) -> str:
    """Export confirmed mindmap as valid Mermaid mindmap syntax."""
    root = _mermaid_label(plan['title'], 36)
    lines = ["mindmap", f'  root(("{root}"))']
    by_id = {s['id']: s for s in plan['sections']}
    if groups:
        for group in groups:
            lines.append(f'    "{_mermaid_label(group["title"], 32)}"')
            for sid in group.get('section_ids', []):
                section = by_id.get(sid)
                if section:
                    lines.append(f'      "{_mermaid_label(section["title"], 36)}"')
    else:
        for idx, section in enumerate(plan['sections'], 1):
            lines.append(f'    "{idx:02d} {_mermaid_label(section["title"], 34)}"')
            snippet = _mermaid_label(section['body'], 40)
            if snippet:
                lines.append(f'      "{snippet}"')
    return "\n".join(lines) + "\n"
