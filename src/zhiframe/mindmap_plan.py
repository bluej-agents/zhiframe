"""Read-only outline preview from a current confirmation, without model or speech calls."""
from __future__ import annotations

from copy import deepcopy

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
