"""Offline checks for a six-point confirmed-content animation experiment.

These checks prove textual coverage and timing bounds, not speech recognition quality
or a general automatic outline-planning capability.
"""
from __future__ import annotations

import math
import re


def compact(text: str) -> str:
    return re.sub(r'\s+', '', text)


def validate_complete_plan(plan: dict, snapshot: dict, audio_duration: float, *, required_sections: int | None = 6) -> None:
    """Reject omissions, stale snapshots, estimated timing and truncated audio."""
    def require(condition, message):
        if not condition:
            raise ValueError(message)

    def finite(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)

    require(finite(audio_duration) and audio_duration > 0, 'Invalid audio duration')
    require(plan.get('timing_status') == 'aligned_to_generated_voice', 'Real voice timing is required')
    for key in ('project_id', 'revision', 'source_hash'):
        require(plan.get(key) == snapshot.get(key), 'Confirmed snapshot mismatch')
    draft = snapshot['draft']
    sections = plan['sections']
    count = len(draft['sections']) if required_sections is None else required_sections
    require(1 <= count <= 12 and len(sections) == len(draft['sections']) == count,
            'All six confirmed sections are required' if required_sections == 6 else 'All confirmed sections are required')
    require(plan['title'] == draft['title'] and plan['summary'] == draft['summary'], 'Title/summary mismatch')
    require(len({s['id'] for s in sections}) == count, 'Duplicate section ids')
    previous = 0
    for scene, source in zip(sections, draft['sections'], strict=True):
        for field in ('id', 'title', 'body', 'evidence'):
            require(scene.get(field) == source[field], 'Confirmed section content mismatch: ' + field)
        start, end = scene['start'], scene['end']
        require(finite(start) and finite(end) and previous <= start < end <= plan['duration'], 'Invalid section timing')
        previous = end
    require(finite(plan['duration']) and audio_duration <= plan['duration'] <= audio_duration + 12, 'Audio must fit without truncation or acceleration')
    expected = [draft['title'] + '。', draft['summary']] + [f"{i+1}，{s['title']}。{s['body']}" for i, s in enumerate(sections)]
    narration = plan['narration_segments']
    require([s['text'] for s in narration] == expected, 'Full confirmed narration is required')
    previous = 0
    for segment in narration:
        start, end = segment['start'], segment['end']
        require(finite(start) and finite(end) and previous <= start < end <= plan['duration'], 'Invalid narration timing')
        previous = end
    require(len(plan['captions']) > 0, 'Full captions are required')
    previous = 0
    for caption in plan['captions']:
        start, end = caption['start'], caption['end']
        require(finite(start) and finite(end) and previous <= start < end <= plan['duration'], 'Invalid caption timing')
        previous = end
    require(compact(''.join(s['text'] for s in plan['captions'])) == compact(''.join(expected)), 'Captions omit or change confirmed content')
