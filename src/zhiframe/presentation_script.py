"""Generate a matching script only after final slide breaks are known."""
from io import BytesIO
import re

from docx import Document
from docx.shared import Pt

PENDING_EVIDENCE = '待核对 · 缺原文依据'

def _spoken(text):
    text = re.sub(r'\s*（?→）?\s*', '，接着是', text.strip()).replace('；', '。')
    text = re.sub(r'[\r\n]+', ' ', text)
    return text if text.endswith(('。', '？', '！', '.', '?', '!', '”')) else text + '。'


def _section_speech(section, plan, number, total):
    if plan.speech:
        return plan.speech
    if plan.layout == 'compare':
        first, second = plan.labels
        start = f'把{first}和{second}放在一起看，它们有什么区别？'
    elif plan.layout == 'cycle':
        start = f'我们从“{plan.labels[0]}”开始，看看这个循环是怎么运转的。'
    elif plan.layout == 'process':
        start = f'这个过程可以分成{len(plan.labels)}步。我们顺着流程来看。'
    elif plan.layout == 'parallel':
        start = f'讲到{section.title.rstrip("。！？")}，有{len(plan.labels)}点值得留意。'
    elif plan.layout == 'quote':
        start = f'我们回到原文，看看“{section.title}”这一点。'
    elif number == 1:
        start = f'先来看{_spoken(section.title)}'
    elif number == total:
        start = f'最后，我们来谈谈{_spoken(section.title)}'
    else:
        start = f'接下来，看看{_spoken(section.title)}'
    return start + '\n' + _spoken(section.body)


def add_script(deck, draft, directions, groups, appendix, locations, *, sources_by_page=None):
    """Map each real slide to a cue. Keep evidence separate from spoken text."""
    pages = []

    def record(index, title, speech, sources='', ai=False, pending_evidence=False):
        page = {'number': index+1, 'title': title, 'speech': speech, 'ai': ai}
        if pending_evidence:
            page['pending_evidence'] = True
        pages.append(page)
        if sources_by_page is not None:
            sources_by_page.append(sources)
        write_notes(deck.slides[index], page, sources)

    record(0, draft.title, f'大家好，今天我们来聊一聊《{draft.title}》。')
    summary_given = False
    for index in range(1, groups[0][0]):
        slide = deck.slides[index]
        topics = [s.text.replace('\v', '') for s in slide.shapes if s.name == 'Branch']
        if not topics:
            record(index, '内容概述', _spoken(slide.notes_slide.notes_text_frame.text))
            summary_given = True
            continue
        lead = '' if summary_given else _spoken(draft.summary) + '\n'
        summary_given = True
        if len(topics) == 1:
            lead += f'我们重点看“{topics[0]}”。'
        else:
            lead += f'我们从“{topics[0]}”讲起，最后谈到“{topics[-1]}”。'
        record(index, '重点目录', lead)

    for number, ((start, end), section, plan) in enumerate(
            zip(groups, draft.sections, directions, strict=True), 1):
        sources = '\n'.join(f'{locations[e.unit_id]}  {e.quote}' for e in section.evidence)
        for index in range(start, end):
            slide = deck.slides[index]
            title = section.title
            if end == start + 1:
                speech = _section_speech(section, plan, number, len(groups))
            else:
                # Never repeat the model's whole-section speech across split pages.
                title += f'（{index-start+1}/{end-start}）'
                body = next((s.text for s in slide.shapes if s.name == 'Body'), None)
                if body is None:
                    body = next((s.text for s in slide.shapes if s.has_text_frame and s.text.strip() and s.name != 'Title'), section.body)
                body = re.sub(r'(?<=[a-zA-Z])\v(?=[a-zA-Z])', ' ', body).replace('\v', '')
                speech = (f'接下来看{_spoken(section.title)}\n' if index == start else '') + body
            record(index, title, speech, sources, bool(plan.speech and end == start+1),
                   pending_evidence=not section.evidence)

    for index in range(appendix, len(deck.slides)):
        slide = deck.slides[index]
        points = list(dict.fromkeys(s.text for s in slide.shapes if s.name == 'Reference'))
        source = next((s.text.replace('\v', '') for s in slide.shapes if s.name == 'Location'), '')
        if points and source:
            numbers = '、'.join(str(int(point.rsplit(' ', 1)[-1])) for point in points)
            speech = f'这里是第 {numbers} 条重点的原文依据，可以从 {source} 开始核对。'
        else:
            speech = '这里是本份资料的原文依据附录，方便随时回溯核对。'
        record(index, '原文依据', speech)
    return pages


def write_notes(slide, page, sources, *, confirmed=False):
    origin = '逐页口播稿' if confirmed else '口播初稿'
    if page['ai']:
        origin = 'AI 辅助口播稿' if confirmed else 'AI 口播初稿，请核对'
    if page.get('edited'):
        origin += ' · 已编辑'
    notes = f"{origin}\n{page['speech']}"
    if sources:
        notes += '\n\n原文依据\n' + sources
    elif page.get('pending_evidence'):
        notes += '\n\n' + PENDING_EVIDENCE
    slide.notes_slide.notes_text_frame.text = notes


def script_document(title, pages, *, confirmed=False):
    document = Document()
    document.core_properties.author = document.core_properties.last_modified_by = ''
    document.core_properties.comments = ''
    document.styles['Normal'].font.size = Pt(12)
    document.add_heading(title, 0)
    document.add_paragraph('逐页口播稿' if confirmed else '逐页口播初稿 · 使用前请核对')
    for page in pages:
        origin = ' · AI 辅助，已编辑' if page['ai'] and page.get('edited') else ' · AI 初稿' if page['ai'] else ''
        if page.get('pending_evidence'):
            origin += ' · ' + PENDING_EVIDENCE
        document.add_heading(f"第 {page['number']} 页 · {page['title']}{origin}", 2)
        document.add_paragraph(page['speech'])
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()
