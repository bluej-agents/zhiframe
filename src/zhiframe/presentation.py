"""Editable, offline 16:9 PowerPoint export of one confirmed revision."""
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
import re
from typing import Literal
import unicodedata

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt

from .config import ROOT
from .distillation import validate_evidence
from .errors import ProductError
from .models import ContentDraft, ParsedSource
from .presentation_art import icon
from .presentation_plan import match_motif
from .presentation_script import PENDING_EVIDENCE, add_script, script_document

MIME = 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
FONT = 'Microsoft YaHei'
TemplateName = Literal['pine', 'tech', 'edu']


@dataclass(frozen=True)
class Layout:
    art: str
    x: int
    width: int
    bottom: int = 450


@dataclass(frozen=True)
class Theme:
    name: str
    paper: str
    ink: str
    accent: str
    muted: str
    rule: str
    heading: str
    cover: Layout
    panels: tuple[Layout, ...]
    ending: Layout


# Text-safe regions in points on the 960 x 540 artwork. Only bundled artwork
# is addressable. User content always lives in native PowerPoint text boxes.
THEMES = {
    'pine': Theme('松间读本', 'F8F3E3', '123F34', 'AD4228', '426055', 'A1B39D', 'SimSun',
                  Layout('pine-cover', 60, 440, 310),
                  (Layout('pine-window', 438, 472), Layout('pine-folder', 56, 452),
                   Layout('pine-light', 56, 425)), Layout('pine-end', 56, 421, 354)),
    'tech': Theme('信号流', '060D20', 'F5F8FF', '69F5EE', 'BED1F1', '40659B', FONT,
                  Layout('tech-cover', 60, 428),
                  (Layout('tech-wave', 464, 444), Layout('tech-cube', 56, 455),
                   Layout('tech-pages', 402, 506)), Layout('tech-end', 56, 415)),
    'edu': Theme('探究课堂', 'FFF9E9', '182749', '214AC4', '3E526F', 'B3BED5', FONT,
                 Layout('edu-cover', 60, 465),
                 (Layout('edu-look', 430, 478), Layout('edu-folder', 56, 447),
                  Layout('edu-bot', 56, 544)), Layout('edu-end', 56, 436)),
}


def _width(char):
    # Em estimates allow room for font substitution without requiring local fonts.
    if unicodedata.east_asian_width(char) in ('W', 'F') or not char.isascii():
        return 1
    if char in 'MWmw@%&':
        return 1
    return .78 if char.isupper() else .64


def _lines(text, width, size):
    """Break at words or Chinese punctuation. Hard-wrap even unbroken identifiers."""
    limit = width * .91 / size
    rows = []
    paragraphs = re.split(r'[\r\n]+', text.strip())
    for paragraph in paragraphs:
        rest = re.sub(r'\s+', ' ', paragraph).strip()
        while rest:
            used = 0
            end = 0
            for char in rest:
                if used + _width(char) > limit:
                    break
                used += _width(char)
                end += 1
            end = max(1, end)
            if end < len(rest):
                if rest[end] in '，。！？：、；”）》,.!?;:':
                    end += 1
                elif rest[end - 1] in '“（《(' and end > 1:
                    end -= 1
                else:
                    # Favor breaks between phrases over splitting a Chinese word.
                    boundary = next((i for i in range(end, int(.76 * end), -1)
                                     if rest[i - 1] in '，。！？：、； '), None)
                    if boundary:
                        end = boundary
                    elif rest[end].isascii() and rest[end].isalnum():
                        word = re.search(r'[a-zA-Z0-9]+$', rest[:end])
                        if word and word.start() > end // 2:
                            end = word.start()
            rows.append(rest[:end].rstrip())
            rest = rest[end:].lstrip()
    return rows


def _fit(text, width, height, sizes):
    for size in sizes:
        lines = _lines(text, width, size)
        if len(lines) * size * 1.4 <= height:
            # Balance two short Chinese title lines, keeping trailing punctuation
            # with the word before it. Never split an English word for symmetry.
            if len(lines) == 2 and re.fullmatch(r'[\u3400-\u9fff]+[：？！。]?', text):
                split = (len(text.rstrip('：？！。')) + 1) // 2
                balanced = [text[:split], text[split:]]
                if max(map(len, balanced)) * size <= width:
                    return balanced, size
            return lines, size
    raise ValueError('Title cannot fit slide')


def _pages(lines, count):
    # Balance continuation pages so the final page never contains just one stray line.
    total = (len(lines) + count - 1) // count
    return [lines[i * len(lines) // total:(i + 1) * len(lines) // total] for i in range(total)]


def _slide(deck, theme, layout=None):
    if len(deck.slides) >= 200:
        raise ProductError("内容排版超过 200 页，请减少换行或拆分资料后重试。没有截断导出。",
                           code="presentation_too_long", status=422)
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = RGBColor.from_string(theme.paper)
    if layout and layout.art:
        asset = ROOT / 'web' / 'ppt' / (layout.art + '.jpg')
        try:
            image = slide.shapes.add_picture(str(asset), 0, 0, deck.slide_width, deck.slide_height)
        except OSError:
            raise ProductError("模板插画无法读取，请检查本机安装文件或换一套模板。",
                               code="presentation_asset_missing", status=500) from None
        image.name = layout.art
    return slide


def _text(slide, role, lines, x, y, width, size, color, bold=False, font=FONT):
    if isinstance(lines, str):
        lines = [lines]
    height = len(lines) * size * 1.4
    box = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(width), Pt(height))
    box.name = role
    frame = box.text_frame
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = False
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.margin_top = frame.margin_bottom = frame.margin_left = frame.margin_right = 0
    paragraph = frame.paragraphs[0]
    paragraph.line_spacing = Pt(size * 1.4)
    paragraph.space_before = paragraph.space_after = 0
    paragraph.text = '\v'.join(lines)
    for run in paragraph.runs:
        run.font.name = font
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = RGBColor.from_string(color)
        # python-pptx's font.name sets only the Latin font.
        east_asian = OxmlElement('a:ea')
        east_asian.set('typeface', font)
        run._r.get_or_add_rPr().append(east_asian)
    return box


def _cover(deck, title, summary, theme):
    region = theme.cover
    slide = _slide(deck, theme, region)
    text = ' '.join(title.split())
    # A short subtitle may be typeset separately, without rewriting the title.
    parts = re.split(r'(?<=[：:])(?=\S)', text, maxsplit=1)
    subtitle = None
    available = region.bottom - 38
    if len(parts) == 2 and len(parts[0]) <= 15 and len(parts[1]) <= 17:
        subtitle, sub_size = _fit(parts[1], region.width, 102, (35, 31, 28, 24))
        available -= len(subtitle) * sub_size * 1.4 + 12
        text = parts[0]
    lines, size = _fit(text, region.width, available, (78, 69, 61, 53, 45, 38, 32, 27, 23, 20, 18, 16))
    y = 38 + (available - size * 1.4 * len(lines)) / 2
    box = _text(slide, 'Title', lines, region.x, y, region.width, size, theme.ink, True, theme.heading)
    if len(lines) == 2 and theme.heading == FONT:
        box.text_frame.paragraphs[0].runs[-1].font.color.rgb = RGBColor.from_string(theme.accent)
    if subtitle:
        _text(slide, 'Subtitle', subtitle, region.x, y + size * 1.4 * len(lines) + 12,
              region.width, sub_size, theme.accent, True, theme.heading)
    slide.notes_slide.notes_text_frame.text = summary


def _rule(slide, theme, x, y, width, weight=1):
    edge = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Pt(x), Pt(y), Pt(x + width), Pt(y))
    edge.shadow.inherit = False
    edge.line.color.rgb = RGBColor.from_string(theme.accent if weight > 1 else theme.rule)
    edge.line.width = Pt(weight)


def _overview(deck, draft, theme):
    summary = _lines(draft.summary, 320, 24)
    if len(summary) > 9:
        for chunk in _pages(_lines(draft.summary, 826, 23), 10):
            slide = _slide(deck, theme)
            _text(slide, 'Title', '内容概述', 60, 42, 840, 34, theme.ink, True, theme.heading)
            _rule(slide, theme, 62, 107, 72, 4)
            _text(slide, 'Overview', chunk, 62, 135, 826, 23, theme.ink)
            slide.notes_slide.notes_text_frame.text = '\n'.join(chunk)
        summary = None

    # Variable row heights support manually edited titles up to 120 characters.
    groups = [[]]
    used = 0
    for i, section in enumerate(draft.sections, 1):
        rows = _lines(' '.join(section.title.split()), 418, 20)
        height = max(64, 28 * len(rows) + 16)
        if used + height > 438:
            groups.append([])
            used = 0
        groups[-1].append((i, rows, height))
        used += height

    links = {}
    for group in groups:
        slide = _slide(deck, theme)
        if summary:
            y = 260 - (70 + 33.6 * len(summary)) / 2
            _text(slide, 'Title', '内容概述', 56, y, 320, 34, theme.ink, True, theme.heading)
            _text(slide, 'Overview', summary, 56, y + 70, 320, 24, theme.muted)
        else:
            lines, size = _fit(' '.join(draft.title.split()), 320, 400, (30, 26, 22, 19, 17, 15))
            _text(slide, 'Title', lines, 56, 265 - .7 * size * len(lines), 320, size,
                  theme.ink, True, theme.heading)
        y = 270 - sum(item[2] for item in group) / 2
        _rule(slide, theme, 448, y, 456, 3)
        for index, rows, height in group:
            center = y + height / 2
            _text(slide, 'Number', f'{index:02}', 451, center - 14, 38, 19, theme.accent, True)
            links[index] = _text(slide, 'Branch', rows, 493, center - 14 * len(rows), 418, 20,
                                 theme.ink, True)
            y += height
            _rule(slide, theme, 448, y, 456)
        slide.notes_slide.notes_text_frame.text = '\n'.join(
            draft.sections[i - 1].title for i, _, _ in group)
    return links


def _illustrated(deck, theme, region, index, section, location):
    """Return a single illustrated page only if both text blocks fit comfortably."""
    heading = ' '.join(section.title.split())
    if len(heading) > 32 or len(section.body) > 330:
        return None
    x, width = region.x, region.width
    for title_size, body_size in ((38, 23), (34, 22), (31, 21), (28, 19)):
        title = _lines(heading, width, title_size)
        if len(title) == 2 and len(title[1]) <= 3 and title_size > 28:
            continue
        body = _lines(section.body, width, body_size)
        height = len(title) * title_size * 1.4 + 22 + len(body) * body_size * 1.4
        if len(title) <= 2 and height <= region.bottom - 92:
            break
    else:
        return None

    slide = _slide(deck, theme, region)
    ink, accent, muted = theme.ink, theme.accent, theme.muted
    if region == theme.ending and region.art != 'tech-end':
        ink, accent, muted = 'FFFAE8', 'FFDC88', 'FFFAE8'
    y = 92 + (region.bottom - 92 - height) / 2
    _text(slide, 'Number', f'{index:02}', x, 36, 54, 24, accent, True)
    _text(slide, 'Title', title, x, y, width, title_size, ink, True, theme.heading)
    _text(slide, 'Body', body, x, y + len(title) * title_size * 1.4 + 22,
          width, body_size, ink)
    label = f'原文依据    {location}' if location is not None else PENDING_EVIDENCE
    if len(section.evidence) > 1:
        label += f' 等 {len(section.evidence)} 处'
    if len(_lines(label, width, 14)) > 1:
        label = f'原文依据见附录 · 重点 {index:02}'
    _text(slide, 'Source location', label, x, 487, width, 14,
          muted if location is not None else accent, location is None)
    return slide


def _quotation(deck, theme, index, section, location):
    """Feature a short, verbatim source alongside the confirmed explanation."""
    quote = _lines(section.evidence[0].quote, 367, 28)
    title = _lines(' '.join(section.title.split()), 405, 30)
    body = _lines(section.body, 405, 21)
    height = 42 * len(title) + 22 + 29.4 * len(body)
    if len(quote) > 6 or height > 341 or len(_lines(location, 367, 14)) > 1:
        return None
    slide = _slide(deck, theme)
    _text(slide, 'Number', f'{index:02}', 56, 36, 54, 24, theme.accent, True)
    y = 270 - height / 2
    _text(slide, 'Title', title, 56, y, 405, 30, theme.ink, True, theme.heading)
    _text(slide, 'Body', body, 56, y + 42 * len(title) + 22, 405, 21, theme.ink)
    y = 270 - 19.6 * len(quote)
    _text(slide, 'Quotation mark', '“', 528, y - 94, 120, 66, theme.accent, True, 'Georgia')
    _text(slide, 'Quote', quote, 536, y, 367, 28, theme.accent, True, theme.heading)
    _text(slide, 'Source location', location, 536, y + 39.2 * len(quote) + 23, 367, 14, theme.muted)
    return slide


def _diagram(deck, theme, index, section, plan, location):
    labels = plan.labels
    n = len(labels)
    gap = 840 / n
    heading = _lines(' '.join(section.title.split()), 750, 32)
    body = _lines(section.body, 836, 21)
    words = [_lines(label, gap - 30, 22) for label in labels]
    if len(heading) > 1 or len(body) > 5 or any(len(lines) > 2 for lines in words):
        return None
    slide = _slide(deck, theme)
    _text(slide, 'Number', f'{index:02}', 60, 40, 65, 26, theme.accent, True)
    _text(slide, 'Title', heading, 124, 35, 750, 32, theme.ink, True, theme.heading)
    centers = [60 + gap * (i + .5) for i in range(n)]
    if plan.layout == 'cycle':
        # Close the loop with a return arrow above the sequence.
        left, right = centers[0], centers[-1]
        for x in (left, right):
            edge = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Pt(x), Pt(104), Pt(x), Pt(128))
            edge.line.color.rgb = RGBColor.from_string(theme.accent)
            edge.shadow.inherit = False
        _rule(slide, theme, left, 104, right-left, 2)
        pointer = slide.shapes.add_shape(MSO_SHAPE.LEFT_ARROW, Pt(463), Pt(94), Pt(34), Pt(20))
        pointer.fill.solid()
        pointer.fill.fore_color.rgb = RGBColor.from_string(theme.accent)
        pointer.line.fill.background()
        pointer.shadow.inherit = False
    previous = None
    for i, (center, lines) in enumerate(zip(centers, words)):
        motif = match_motif(labels[i])
        if motif == 'auto' or motif == previous:
            # Use an ordinal rather than suggest an unrelated concept.
            badge = _text(slide, 'Diagram marker', f'{i+1:02}', center-54, 135,
                          108, 52, theme.accent, True, theme.heading)
            badge.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        else:
            icon(slide, theme, motif, center-43, 133, 86)
        previous = motif
        label = _text(slide, 'Diagram label', lines, center-gap/2+15, 229,
                      gap-30, 22, theme.ink, True)
        label.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        if i < n-1 and plan.layout in ('process', 'cycle'):
            arrow = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Pt(center+gap/2-26), Pt(165),
                                           Pt(52), Pt(22))
            arrow.shadow.inherit = False
            arrow.fill.solid()
            arrow.fill.fore_color.rgb = RGBColor.from_string(theme.accent)
            arrow.line.fill.background()
        if i == 0 and plan.layout == 'compare':
            line = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Pt(480), Pt(125), Pt(480), Pt(277))
            line.line.color.rgb = RGBColor.from_string(theme.rule)
            line.shadow.inherit = False
    _rule(slide, theme, 62, 307, 836)
    _text(slide, 'Body', body, 62, 324, 836, 21, theme.ink)
    label = f'原文依据    {location}' if location is not None else PENDING_EVIDENCE
    _text(slide, 'Source location', label, 62, 491, 836, 14,
          theme.muted if location is not None else theme.accent, location is None)
    return slide


def _smart_page(deck, theme, index, section, plan, location):
    if plan.labels:
        page = _diagram(deck, theme, index, section, plan, location)
        if page is not None:
            return page
    if location is not None and (plan.layout == 'quote' or plan.motif == 'auto'):
        return _quotation(deck, theme, index, section, location)
    if plan.motif == 'auto':
        return None

    # Full-page artwork has fixed text-safe regions. Other topics use a
    # theme-coloured native vector illustration in the right column.
    matches = {
        'pine': {'document': 1, 'verify': 2, 'goal': 3, 'study': 0},
        'tech': {'document': 2, 'technology': 1, 'signal': 0, 'verify': 3},
        'edu': {'verify': 0, 'document': 1, 'technology': 2, 'communication': 3},
    }
    key = theme.cover.art.split('-')[0]
    slot = matches[key].get(plan.motif)
    if slot is not None:
        region = (*theme.panels, theme.ending)[slot]
        page = _illustrated(deck, theme, region, index, section, location)
        if page is not None:
            return page
    page = _illustrated(deck, theme, Layout('', 56, 514), index, section, location)
    if page is not None:
        icon(page, theme, plan.motif, 613, 121, 298)
    return page


def _section(deck, theme, index, section, locations, link, last, plan=None):
    sources = [f'{locations[e.unit_id]}  {e.quote}' for e in section.evidence]
    quote = section.evidence[0] if section.evidence else None
    slot = (index - 1) % (len(theme.panels) + 1)
    location = locations[quote.unit_id] if quote is not None else None
    if plan is not None:
        page = _smart_page(deck, theme, index, section, plan, location)
    elif quote is not None and not last and slot == len(theme.panels):
        page = _quotation(deck, theme, index, section, location)
    else:
        region = theme.ending if last else theme.panels[slot % len(theme.panels)]
        page = _illustrated(deck, theme, region, index, section, location)
    if page:
        link.click_action.target_slide = page
        page.notes_slide.notes_text_frame.text = (
            f'{section.title}\n{section.body}\n\n原文依据\n' + '\n'.join(sources))
        return

    # Wide layout also handles unusually long headings and manual line breaks.
    title, size = _fit(' '.join(section.title.split()), 728, 158, (35, 30, 26, 22, 19))
    top = 82 + len(title) * size * 1.4
    full = _lines(section.body, 728, 23)
    pages = _pages(full, int((480 - top) // 32.2))
    for part, chunk in enumerate(pages, 1):
        slide = _slide(deck, theme)
        if part == 1:
            link.click_action.target_slide = slide
        _text(slide, 'Number', f'{index:02}', 53, 28, 106, 65, theme.accent, True)
        _text(slide, 'Title', title, 170, 53, 728, size, theme.ink, True, theme.heading)
        _text(slide, 'Body', chunk, 170, top, 728, 23, theme.ink)
        if len(pages) > 1:
            _text(slide, 'Continuation', f'{part} / {len(pages)}', 63, 128, 91, 15, theme.muted)
        # Show a complete excerpt only when it fits. All sources follow in the appendix.
        if quote is None:
            _text(slide, 'Source location', PENDING_EVIDENCE, 170, 491, 728, 14, theme.accent, True)
        elif len(pages) == 1:
            excerpt = _lines(quote.quote, 728, 17)
            bottom = 470 - 23.8 * len(excerpt)
            if bottom - 48 >= top + len(chunk) * 32.2:
                _text(slide, 'Source location', '原文摘录    ' + location,
                      170, bottom - 33, 728, 14, theme.accent, True)
                _text(slide, 'Quote', excerpt, 170, bottom, 728, 17, theme.muted)
        cue = section.body if len(pages) == 1 else '\n'.join(chunk)
        slide.notes_slide.notes_text_frame.text = f'{section.title}\n{cue}\n\n原文依据\n' + '\n'.join(sources)


def _references(deck, sections, locations, theme):
    y = 540
    for index, section in enumerate(sections, 1):
        for evidence in section.evidence:
            lines = _lines(evidence.quote, 640, 17)
            for chunk in _pages(lines, 14):
                location = _lines(locations[evidence.unit_id], 163, 13)
                height = max(48 + 18.2 * len(location), len(chunk) * 23.8 + 25)
                if y + height > 512:
                    slide = _slide(deck, theme)
                    _text(slide, 'Title', '原文依据', 55, 36, 845, 32, theme.ink, True, theme.heading)
                    _rule(slide, theme, 57, 95, 828)
                    y = 114
                _text(slide, 'Reference', f'重点 {index:02}', 57, y, 163, 16, theme.accent, True)
                _text(slide, 'Location', location, 57, y + 25, 163, 13, theme.muted)
                _text(slide, 'Evidence', chunk, 245, y, 640, 17, theme.ink)
                y += height


def confirmed_input(snapshot, source, *, allow_missing=False):
    draft = ContentDraft.model_validate(snapshot['draft'])
    parsed = ParsedSource.model_validate(source)
    validate_evidence(draft, parsed, allow_missing=allow_missing)
    return draft, {unit.id: unit.location for unit in parsed.units}


def build_presentation(snapshot, source, template: TemplateName = 'pine'):
    """Classic download stays offline and compatible with existing clients."""
    draft, locations = confirmed_input(snapshot, source)
    deck, _ = compose_presentation(draft, locations, template, None, None)
    return save_deck(deck)


def build_smart_presentation(draft, locations, template, directions):
    deck, pages = compose_presentation(draft, locations, template, directions, directions)
    return save_deck(deck), pages, script_document(draft.title, pages)


def save_deck(deck):
    stream = BytesIO()
    deck.save(stream)
    return stream.getvalue()


def compose_presentation(draft, locations, template, layout_directions, script_directions, *,
                         sources_by_page=None, is_draft=False):
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(960), Pt(540)
    metadata = deck.core_properties
    metadata.author = metadata.last_modified_by = metadata.comments = ''
    metadata.created = metadata.modified = datetime.now(timezone.utc)
    theme = THEMES[template]
    _cover(deck, draft.title, draft.summary, theme)
    if is_draft:
        _text(deck.slides[0], 'Draft label', 'PPT 初稿 · 内容待确认', theme.cover.x,
              12, theme.cover.width, 15, theme.ink, True)
    links = _overview(deck, draft, theme)
    groups = []
    for index, section in enumerate(draft.sections, 1):
        start = len(deck.slides)
        plan = layout_directions[index-1] if layout_directions is not None else None
        _section(deck, theme, index, section, locations, links[index], index == len(draft.sections), plan)
        groups.append((start, len(deck.slides)))
    appendix = len(deck.slides)
    _references(deck, draft.sections, locations, theme)
    pages = add_script(deck, draft, script_directions, groups, appendix, locations,
                       sources_by_page=sources_by_page) if script_directions is not None else []
    return deck, pages
