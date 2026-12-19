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
TemplateName = Literal['swiss', 'pine', 'tech', 'edu']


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
    card_bg: str = 'FFFFFF'
    card_border: str = 'D8E0CE'
    cover_centered: bool = False
    cover_top: int = 48
    cover_show_bar: bool = True
    cover_ink: str = ''
    cover_accent: str = ''
    badge_fill: str = ''
    badge_ink: str = ''
    quote_bg: str = ''
    quote_ink: str = ''
    quote_accent: str = ''
    editorial_style: str = 'classic'
    card_radius: float = 0.06
    palette: tuple[str, ...] = ()
    dark_art: tuple[str, ...] = ()
    dark_ink: str = 'FFFFFF'
    dark_accent: str = '67D4FF'
    dark_muted: str = 'CBD8E8'
    light_art: tuple[str, ...] = ()
    light_ink: str = '211C6A'
    light_accent: str = '4338CA'
    light_muted: str = '5A5885'


# Text-safe regions in points on the 960 x 540 artwork. Only bundled artwork
# is addressable. User content always lives in native PowerPoint text boxes.
THEMES = {
    'tech': Theme('彩带极简', 'FFFFFF', '182230', '1A73B5', '5A6B7C', 'DCE5EE', FONT,
                  Layout('tech-cover', 82, 530, 404),
                  (Layout('tech-wave', 430, 474), Layout('tech-cube', 64, 476),
                   Layout('tech-pages', 416, 484)), Layout('tech-end', 72, 520, 446),
                  card_bg='F7FAFD', card_border='DCE6F0',
                  cover_centered=False, cover_top=140, cover_show_bar=False,
                  cover_ink='182230', cover_accent='1A73B5',
                  badge_fill='1A73B5', badge_ink='FFFFFF',
                  quote_bg='15629C', quote_ink='FFFFFF', quote_accent='F49D1A',
                  editorial_style='ribbon', card_radius=0.02,
                  palette=('1A73B5', '0EA5A4', 'F49D1A', 'E62B5C'),
                  dark_art=('tech-pages',), dark_ink='FFFFFF', dark_accent='56C2F0', dark_muted='D4E6F6'),
    'swiss': Theme('曜紫策略', '2B2582', 'FFFFFF', 'FFB8BC', 'C8C6EE', '4A44A6', FONT,
                   Layout('swiss-cover', 58, 530, 446),
                   (Layout('swiss-grid', 426, 476), Layout('swiss-axis', 58, 476),
                    Layout('swiss-frames', 58, 476)), Layout('swiss-end', 58, 476, 448),
                   card_bg='373198', card_border='524BB8',
                   cover_centered=False, cover_top=108, cover_show_bar=False,
                   cover_ink='FFFFFF', cover_accent='FFB8BC',
                   badge_fill='FFB8BC', badge_ink='211C6A',
                   quote_bg='FFB8BC', quote_ink='211C6A', quote_accent='2D2785',
                   editorial_style='saas', card_radius=0.03,
                   palette=('FFB8BC', '7CE8FF', 'D8D4FF', 'FFE3B3'),
                   light_art=('swiss-frames',), light_ink='211C6A', light_accent='4338CA', light_muted='5A5885'),
    'edu': Theme('课堂手札', 'FCFBF7', '273F68', '2A9D8F', '647692', 'CFDCEB', 'SimSun',
                 Layout('edu-cover', 130, 700, 440),
                 (Layout('edu-look', 426, 478), Layout('edu-folder', 68, 466),
                  Layout('edu-bot', 68, 480)), Layout('edu-end', 68, 480, 452),
                 card_bg='FFFFFF', card_border='CFDCEB',
                 cover_centered=True, cover_top=90, cover_show_bar=False,
                 cover_ink='FFFFFF', cover_accent='F4F7FC',
                 badge_fill='273F68', badge_ink='FFFFFF',
                 quote_bg='273F68', quote_ink='FFFFFF', quote_accent='FFD166',
                 editorial_style='linen', card_radius=0.03,
                 palette=('38B2AC', '4C8EDA', 'F3805C', 'E5A910'),
                 dark_art=('edu-bot', 'edu-end'), dark_ink='FFFFFF', dark_accent='FFD166', dark_muted='D8E3F2'),
    'pine': Theme('松间读本', 'F7F2E7', '123F34', 'AD4228', '426055', 'A1B39D', 'SimSun',
                  Layout('pine-cover', 60, 440, 310),
                  (Layout('pine-window', 438, 472), Layout('pine-folder', 56, 452),
                   Layout('pine-light', 56, 425)), Layout('pine-end', 56, 421, 354),
                  card_bg='FFFDF7', card_border='D5DFCA',
                  badge_fill='FFFDF7', badge_ink='AD4228',
                  quote_bg='FFFDF7', quote_ink='123F34', quote_accent='AD4228',
                  editorial_style='classic', card_radius=0.06),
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


def _decorate_slide(slide, theme):
    """Apply lightweight theme-signature framing on non-artwork content slides."""
    if theme.editorial_style == 'ribbon':
        # 4-segment Antonio-inspired editorial top accent bar
        _accent_bar(slide, 'Chrome ribbon 1', 0, 0, 108, 5, '56C2F0')
        _accent_bar(slide, 'Chrome ribbon 2', 112, 0, 624, 5, '1A73B5')
        _accent_bar(slide, 'Chrome ribbon 3', 740, 0, 108, 5, 'F49D1A')
        _accent_bar(slide, 'Chrome ribbon 4', 852, 0, 108, 5, 'E62B5C')
    elif theme.editorial_style == 'saas':
        # B2B SaaS strategy deck chrome: coral status dot + subtle top divider line
        dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Pt(56), Pt(12), Pt(11), Pt(11))
        dot.name = 'Chrome dot'
        dot.shadow.inherit = False
        dot.fill.solid()
        dot.fill.fore_color.rgb = RGBColor.from_string('FFB8BC')
        dot.line.fill.background()
        _accent_bar(slide, 'Chrome hairline top', 56, 30, 848, 0.8, theme.rule)
    elif theme.editorial_style == 'linen':
        # Authentic ruled classroom notebook lines + classic coral-red vertical margin line
        for ry in range(60, 510, 44):
            _accent_bar(slide, 'Notebook line', 0, ry, 960, 0.6, 'E3EBF4')
        _accent_bar(slide, 'Notebook margin', 44, 0, 1.5, 540, 'F2ACA0')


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
    else:
        _decorate_slide(slide, theme)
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
    cover_ink = theme.cover_ink or theme.ink
    cover_accent = theme.cover_accent or theme.accent
    text = ' '.join(title.split())
    # A short subtitle may be typeset separately, without rewriting the title.
    parts = re.split(r'(?<=[：:])(?=\S)', text, maxsplit=1)
    subtitle = None
    top_pad = theme.cover_top
    available = region.bottom - top_pad
    if len(parts) == 2 and len(parts[0]) <= 15 and len(parts[1]) <= 17:
        sub_budget = min(102, max(44, int(available * 0.42)))
        subtitle, sub_size = _fit(parts[1], region.width, sub_budget, (34, 30, 26, 22, 19, 17))
        available -= len(subtitle) * sub_size * 1.4 + 12
        text = parts[0]
    lines, size = _fit(text, region.width, available, (74, 66, 58, 50, 44, 38, 32, 27, 23, 20, 18, 16, 14))
    total_h = size * 1.4 * len(lines) + (len(subtitle) * sub_size * 1.4 + 12 if subtitle else 0)
    if theme.cover_centered:
        y = (540 - total_h) / 2
    else:
        y = top_pad + max(0, (region.bottom - top_pad - total_h) / 2)
    y = max(top_pad if not theme.cover_centered else 48, y)
    bar_x = region.x + (region.width - 72) / 2 if theme.cover_centered else region.x
    if theme.cover_show_bar and y >= 34:
        _accent_bar(slide, 'Cover accent', bar_x, y - 24, 72 if theme.cover_centered else 56, 5, cover_accent)
    box = _text(slide, 'Title', lines, region.x, y, region.width, size, cover_ink, True, theme.heading)
    if theme.cover_centered:
        box.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    if subtitle:
        sub_box = _text(slide, 'Subtitle', subtitle, region.x, y + size * 1.4 * len(lines) + 10,
                        region.width, sub_size, cover_accent, theme.editorial_style == 'classic', theme.heading)
        if theme.cover_centered:
            sub_box.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    slide.notes_slide.notes_text_frame.text = summary


def _rule(slide, theme, x, y, width, weight=1):
    edge = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Pt(x), Pt(y), Pt(x + width), Pt(y))
    edge.shadow.inherit = False
    edge.line.color.rgb = RGBColor.from_string(theme.accent if weight > 1 else theme.rule)
    edge.line.width = Pt(weight)


def _card(slide, name, x, y, width, height, fill_hex, border_hex=None, radius=0.06):
    box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Pt(x), Pt(y), Pt(width), Pt(height))
    box.name = name
    box.shadow.inherit = False
    box.adjustments[0] = radius
    box.fill.solid()
    box.fill.fore_color.rgb = RGBColor.from_string(fill_hex)
    if border_hex:
        box.line.color.rgb = RGBColor.from_string(border_hex)
        box.line.width = Pt(1)
    else:
        box.line.fill.background()
    return box


def _accent_bar(slide, name, x, y, width, height, color_hex):
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Pt(x), Pt(y), Pt(width), Pt(height))
    bar.name = name
    bar.shadow.inherit = False
    bar.fill.solid()
    bar.fill.fore_color.rgb = RGBColor.from_string(color_hex)
    bar.line.fill.background()
    return bar


def _overview(deck, draft, theme):
    # Theme-specific TOC architectures so each template has a distinct spatial layout.
    if theme.editorial_style == 'ribbon':
        return _overview_ribbon(deck, draft, theme)
    if theme.editorial_style == 'saas':
        return _overview_saas(deck, draft, theme)
    if theme.editorial_style == 'linen':
        return _overview_notebook(deck, draft, theme)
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
            _accent_bar(slide, 'Overview accent', 56, y + 6, 5, 34, theme.accent)
            _text(slide, 'Title', '内容概述', 72, y, 304, 34, theme.ink, True, theme.heading)
            _text(slide, 'Overview', summary, 56, y + 70, 320, 22, theme.muted)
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


def _overview_ribbon(deck, draft, theme):
    """Antonio-inspired top cobalt banner + 2-column numbered keynote directory."""
    summary = _lines(draft.summary, 610, 18)
    if len(summary) > 4:
        for chunk in _pages(_lines(draft.summary, 826, 22), 10):
            slide = _slide(deck, theme)
            _text(slide, 'Title', '内容概述', 60, 42, 840, 34, theme.ink, True, theme.heading)
            _rule(slide, theme, 60, 102, 72, 4)
            _text(slide, 'Overview', chunk, 60, 130, 826, 22, theme.ink)
            slide.notes_slide.notes_text_frame.text = '\n'.join(chunk)
        summary = None

    # Pack into 2 columns per slide (up to 6 items per slide, respecting tall titles).
    groups = [[]]
    col_used = [0, 0]
    for i, section in enumerate(draft.sections, 1):
        rows = _lines(' '.join(section.title.split()), 336, 18)
        height = max(62, 25.2 * len(rows) + 22)
        col = 0 if len(groups[-1]) % 2 == 0 else 1
        if col_used[col] + height > 304 or len(groups[-1]) >= 8:
            groups.append([])
            col_used = [0, 0]
            col = 0
        groups[-1].append((i, rows, height, col))
        col_used[col] += height

    links = {}
    for group in groups:
        slide = _slide(deck, theme)
        _accent_bar(slide, 'Overview banner', 0, 5, 960, 146, '15629C')
        _text(slide, 'Title', '内容概述', 56, 36, 210, 32, 'FFFFFF', True, theme.heading)
        _accent_bar(slide, 'Banner accent', 56, 86, 54, 4, '56C2F0')
        if summary:
            sy = 78 - (len(summary) * 25.2) / 2
            _text(slide, 'Overview', summary, 286, max(24, sy), 618, 18, 'E4EFF9')
        else:
            t_lines, t_size = _fit(' '.join(draft.title.split()), 618, 126, (24, 20, 17, 14, 12, 10))
            _text(slide, 'Title', t_lines, 286, max(12, 78 - len(t_lines) * t_size * 0.7), 618, t_size, 'E4EFF9', True)

        col_y = [184, 184]
        for index, rows, height, col in group:
            cx = 56 if col == 0 else 504
            y = col_y[col]
            accent = theme.palette[(index - 1) % len(theme.palette)]
            _text(slide, 'Number', f'{index:02}', cx, y + 6, 42, 20, accent, True)
            links[index] = _text(slide, 'Branch', rows, cx + 48, y + 6, 336, 18, theme.ink, True)
            col_y[col] += height
            _rule(slide, theme, cx, col_y[col] - 8, 396)
        slide.notes_slide.notes_text_frame.text = '\n'.join(
            draft.sections[i - 1].title for i, _, _, _ in group)
    return links


def _overview_saas(deck, draft, theme):
    """B2B SaaS strategy pitch-deck TOC: 3-column coral-square badge grid on deep royal indigo."""
    summary = _lines(draft.summary, 600, 17)
    if len(summary) > 3:
        for chunk in _pages(_lines(draft.summary, 820, 21), 10):
            slide = _slide(deck, theme)
            _text(slide, 'Title', '内容概述', 56, 46, 840, 32, theme.ink, True, theme.heading)
            _accent_bar(slide, 'Overview rule', 56, 98, 72, 4, theme.accent)
            _text(slide, 'Overview', chunk, 56, 126, 820, 21, theme.ink)
            slide.notes_slide.notes_text_frame.text = '\n'.join(chunk)
        summary = None

    # Pack into 3-column × 2-row grids (up to 6 items per slide, scaling safely for extra-long titles).
    groups = [[]]
    for i, section in enumerate(draft.sections, 1):
        rows = _lines(' '.join(section.title.split()), 248, 17)
        if len(rows) > 4:
            # Extremely long title gets its own full-row slot cleanly
            if groups[-1]:
                groups.append([])
            groups[-1].append((i, _lines(' '.join(section.title.split()), 780, 17), True))
            groups.append([])
            continue
        if len(groups[-1]) >= 6:
            groups.append([])
        groups[-1].append((i, rows, False))
    groups = [g for g in groups if g]

    links = {}
    for group in groups:
        slide = _slide(deck, theme)
        _text(slide, 'Title', '内容目录', 56, 46, 210, 32, theme.ink, True, theme.heading)
        if summary:
            _text(slide, 'Overview', summary, 290, 50, 610, 17, theme.muted)
        else:
            t_lines, t_size = _fit(' '.join(draft.title.split()), 610, 74, (22, 18, 15, 13, 11, 10))
            _text(slide, 'Title', t_lines, 290, 48, 610, t_size, theme.muted, True)
        for pos, (index, rows, is_wide) in enumerate(group):
            badge_bg = theme.palette[(index - 1) % len(theme.palette)]
            if is_wide:
                cx, cy, rw = 56, 156, 780
                _card(slide, 'Index tile', cx, cy, 42, 42, badge_bg, None, radius=0.08)
                nb = _text(slide, 'Number', f'{index:02}', cx, cy + 8, 42, 18, '211C6A', True, theme.heading)
                nb.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
                links[index] = _text(slide, 'Branch', rows, cx + 56, cy + 4, rw, 17, theme.ink, True)
                _rule(slide, theme, cx, min(504, cy + max(58, len(rows) * 24 + 16)), 848)
            else:
                col = pos % 3
                row_i = pos // 3
                cx = 56 + col * 296
                cy = 158 + row_i * 178
                _card(slide, 'Index tile', cx, cy, 44, 44, badge_bg, None, radius=0.08)
                nb = _text(slide, 'Number', f'{index:02}', cx, cy + 9, 44, 19, '211C6A', True, theme.heading)
                nb.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
                links[index] = _text(slide, 'Branch', rows, cx, cy + 56, 256, 17, theme.ink, True)
                _rule(slide, theme, cx, cy + 152, 256)
        slide.notes_slide.notes_text_frame.text = '\n'.join(
            draft.sections[i - 1].title for i, _, _ in group)
    return links


def _overview_notebook(deck, draft, theme):
    """Knight-inspired centered course syllabus laid out on ruled notebook paper."""
    summary = _lines(draft.summary, 680, 17)
    if len(summary) > 3:
        for chunk in _pages(_lines(draft.summary, 760, 21), 10):
            slide = _slide(deck, theme)
            hdr = _text(slide, 'Title', '课程导览', 100, 36, 760, 32, theme.ink, True, theme.heading)
            hdr.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
            _rule(slide, theme, 420, 88, 120, 3)
            _text(slide, 'Overview', chunk, 100, 118, 760, 21, theme.ink)
            slide.notes_slide.notes_text_frame.text = '\n'.join(chunk)
        summary = None

    groups = [[]]
    used = 0
    for i, section in enumerate(draft.sections, 1):
        rows = _lines(' '.join(section.title.split()), 640, 18)
        height = max(46, 25.2 * len(rows) + 16)
        if used + height > 300:
            groups.append([])
            used = 0
        groups[-1].append((i, rows, height))
        used += height

    links = {}
    for group in groups:
        slide = _slide(deck, theme)
        hdr = _text(slide, 'Title', '课程导览', 100, 30, 760, 32, theme.ink, True, theme.heading)
        hdr.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        _accent_bar(slide, 'Syllabus underline', 432, 78, 96, 3, theme.accent)
        if summary:
            ov = _text(slide, 'Overview', summary, 140, 92, 680, 17, theme.muted)
            ov.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        start_y = 178 if summary else 120
        y = start_y + max(0, (318 - sum(item[2] for item in group)) / 2)
        for index, rows, height in group:
            accent = theme.palette[(index - 1) % len(theme.palette)]
            _text(slide, 'Number', f'{index:02}', 116, y + 6, 46, 18, accent, True, theme.heading)
            links[index] = _text(slide, 'Branch', rows, 174, y + 6, 640, 18, theme.ink, True)
            y += height
            _rule(slide, theme, 116, y - 4, 718)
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
    if region.art == 'pine-end':
        ink, accent, muted = 'FFFAE8', 'FFDC88', 'FFFAE8'
    elif region.art in theme.dark_art:
        ink, accent, muted = theme.dark_ink, theme.dark_accent, theme.dark_muted
    elif region.art in theme.light_art:
        ink, accent, muted = theme.light_ink, theme.light_accent, theme.light_muted
    y = 92 + (region.bottom - 92 - height) / 2
    _text(slide, 'Number', f'{index:02}', x, 36, 46, 22, accent, True)
    _accent_bar(slide, 'Section accent', x + 46, 50, 36, 4, accent)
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
    """Feature a short, verbatim source with theme-distinct editorial composition."""
    if theme.editorial_style == 'ribbon':
        # Full-width dramatic Cobalt pull-quote banner below clean top header
        quote = _lines(section.evidence[0].quote, 736, 24)
        title = _lines(' '.join(section.title.split()), 740, 30)
        body = _lines(section.body, 740, 19)
        if len(quote) > 4 or len(title) > 1 or len(body) > 4 or len(_lines(location, 736, 13)) > 1:
            return None
        slide = _slide(deck, theme)
        _text(slide, 'Number', f'{index:02}', 56, 36, 56, 26, theme.accent, True)
        _text(slide, 'Title', title, 126, 34, 740, 30, theme.ink, True, theme.heading)
        _text(slide, 'Body', body, 126, 92, 740, 19, theme.muted)
        banner_top = 248
        banner_h = 236
        _accent_bar(slide, 'Quote banner', 0, banner_top, 960, banner_h, theme.quote_bg or '15629C')
        _accent_bar(slide, 'Quote bar', 0, banner_top, 10, banner_h, theme.quote_accent or 'F49D1A')
        _text(slide, 'Quotation mark', '“', 56, banner_top + 18, 64, 60, theme.quote_accent or 'F49D1A', True, 'Georgia')
        qy = banner_top + max(36, (banner_h - 33.6 * len(quote) - 36) / 2)
        _text(slide, 'Quote', quote, 126, qy, 736, 24, theme.quote_ink or 'FFFFFF', True, theme.heading)
        _text(slide, 'Source location', location, 126, banner_top + banner_h - 36, 736, 13, 'CBE0F4')
        return slide

    if theme.editorial_style == 'saas':
        # B2B SaaS dark-indigo left analysis + solid blush-coral high-contrast right callout block
        quote = _lines(section.evidence[0].quote, 344, 24)
        title = _lines(' '.join(section.title.split()), 402, 30)
        body = _lines(section.body, 402, 20)
        height = 42 * len(title) + 24 + 28 * len(body)
        if len(quote) > 6 or height > 346 or len(_lines(location, 344, 13)) > 1:
            return None
        slide = _slide(deck, theme)
        _card(slide, 'Index tile', 56, 48, 44, 44, theme.accent, None, radius=0.08)
        nb = _text(slide, 'Number', f'{index:02}', 56, 57, 44, 19, '211C6A', True, theme.heading)
        nb.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        y = max(112, 286 - height / 2)
        _text(slide, 'Title', title, 56, y, 402, 30, theme.ink, True, theme.heading)
        _text(slide, 'Body', body, 56, y + 42 * len(title) + 24, 402, 20, theme.muted)
        _card(slide, 'Quote card', 492, 52, 412, 440, theme.quote_bg or 'FFB8BC', None, radius=0.04)
        _text(slide, 'Quotation mark', '“', 520, 68, 68, 60, theme.quote_accent or '2D2785', True, 'Georgia')
        qy = max(136, 272 - (33.6 * len(quote) + 34) / 2)
        _text(slide, 'Quote', quote, 524, qy, 344, 24, theme.quote_ink or '211C6A', True, theme.heading)
        _text(slide, 'Source location', location, 524, qy + 33.6 * len(quote) + 22, 344, 13, '43388A')
        return slide

    if theme.editorial_style == 'linen':
        # Classroom chalkboard callout centered at top + structured notebook commentary below
        quote = _lines(section.evidence[0].quote, 710, 22)
        title = _lines(' '.join(section.title.split()), 780, 28)
        body = _lines(section.body, 780, 19)
        if len(quote) > 4 or len(title) > 1 or len(body) > 4 or len(_lines(location, 710, 13)) > 1:
            return None
        slide = _slide(deck, theme)
        _card(slide, 'Quote card', 72, 36, 816, 218, theme.quote_bg or '273F68', None, radius=0.04)
        _accent_bar(slide, 'Quote accent', 392, 36, 176, 5, theme.quote_accent or 'FFD166')
        _text(slide, 'Quotation mark', '“', 96, 48, 56, 52, theme.quote_accent or 'FFD166', True, 'Georgia')
        qy = 36 + max(38, (218 - 30.8 * len(quote) - 34) / 2)
        qbox = _text(slide, 'Quote', quote, 125, qy, 710, 22, theme.quote_ink or 'FFFFFF', True, theme.heading)
        qbox.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        sbox = _text(slide, 'Source location', location, 125, 220, 710, 13, 'CBD8EC')
        sbox.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        _text(slide, 'Number', f'{index:02}', 76, 284, 52, 24, theme.accent, True, theme.heading)
        _text(slide, 'Title', title, 132, 282, 750, 28, theme.ink, True, theme.heading)
        _text(slide, 'Body', body, 76, 344, 804, 19, theme.ink)
        return slide

    quote = _lines(section.evidence[0].quote, 344, 26)
    title = _lines(' '.join(section.title.split()), 405, 30)
    body = _lines(section.body, 405, 21)
    height = 42 * len(title) + 22 + 29.4 * len(body)
    if len(quote) > 6 or height > 341 or len(_lines(location, 344, 14)) > 1:
        return None
    slide = _slide(deck, theme)
    _text(slide, 'Number', f'{index:02}', 56, 36, 54, 24, theme.accent, True)
    y = 270 - height / 2
    _text(slide, 'Title', title, 56, y, 405, 30, theme.ink, True, theme.heading)
    _text(slide, 'Body', body, 56, y + 42 * len(title) + 22, 405, 21, theme.ink)
    q_bg = theme.quote_bg or theme.card_bg
    q_ink = theme.quote_ink or theme.ink
    q_accent = theme.quote_accent or theme.accent
    q_muted = 'CBD5E8' if q_bg in ('0F172B', '162436', '111318', '1032C6', '151B3A', '15629C', '26201B', '273F68') else theme.muted
    card_top = max(52, 270 - (36.4 * len(quote) + 136) / 2)
    card_height = min(436, 36.4 * len(quote) + 136)
    _card(slide, 'Quote card', 498, card_top, 412, card_height, q_bg,
          None if q_bg != theme.card_bg else theme.card_border, radius=theme.card_radius)
    _accent_bar(slide, 'Quote accent', 498, card_top + 18, 5, card_height - 36, q_accent)
    _text(slide, 'Quotation mark', '“', 526, card_top + 8, 80, 58, q_accent, True, 'Georgia')
    quote_y = card_top + 68
    _text(slide, 'Quote', quote, 532, quote_y, 344, 26, q_ink, True, theme.heading)
    _text(slide, 'Source location', location, 532, quote_y + 36.4 * len(quote) + 18, 344, 14, q_muted)
    return slide


def _diagram(deck, theme, index, section, plan, location):
    labels = plan.labels
    n = len(labels)
    total_w = 840
    gutter = 42 if plan.layout in ('process', 'cycle') else 36 if plan.layout == 'compare' else 18
    card_w = (total_w - gutter * (n - 1)) / n
    heading = _lines(' '.join(section.title.split()), 750, 32)
    body = _lines(section.body, 804, 20)
    words = [_lines(label, card_w - 24, 21) for label in labels]
    if len(heading) > 1 or len(body) > 5 or any(len(lines) > 2 for lines in words):
        return None
    slide = _slide(deck, theme)
    _text(slide, 'Number', f'{index:02}', 60, 38, 65, 26, theme.accent, True)
    _text(slide, 'Title', heading, 124, 33, 750, 32, theme.ink, True, theme.heading)
    card_top = 122 if plan.layout == 'cycle' else 108
    card_h = 178 if plan.layout == 'cycle' else 186
    lefts = [60 + i * (card_w + gutter) for i in range(n)]
    centers = [left + card_w / 2 for left in lefts]
    if plan.layout == 'cycle':
        # Close the loop with a return arrow above the sequence.
        left, right = centers[0], centers[-1]
        for x in (left, right):
            edge = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Pt(x), Pt(94), Pt(x), Pt(card_top))
            edge.line.color.rgb = RGBColor.from_string(theme.accent)
            edge.shadow.inherit = False
        _rule(slide, theme, left, 94, right - left, 2)
        pointer = slide.shapes.add_shape(MSO_SHAPE.LEFT_ARROW, Pt(463), Pt(84), Pt(34), Pt(20))
        pointer.fill.solid()
        pointer.fill.fore_color.rgb = RGBColor.from_string(theme.accent)
        pointer.line.fill.background()
        pointer.shadow.inherit = False
    previous = None
    pastel_notes = ('E8F7F7', 'EAF1FB', 'FEF0EB', 'FEF8E3')
    if theme.editorial_style == 'ribbon' and n >= 2:
        # Clean horizontal stepper track connecting circular step badges (no boxy card walls!)
        _accent_bar(slide, 'Stepper track', centers[0], card_top + 48, centers[-1] - centers[0], 3, theme.rule)
    for i, (left, center, lines) in enumerate(zip(lefts, centers, words)):
        col_accent = theme.palette[i % len(theme.palette)] if theme.palette else theme.accent
        if theme.editorial_style == 'ribbon':
            # Open-air keynote stepper column: crisp circular node + clean label underneath
            circle = slide.shapes.add_shape(MSO_SHAPE.OVAL, Pt(center - 40), Pt(card_top + 8), Pt(80), Pt(80))
            circle.name = 'Diagram node'
            circle.shadow.inherit = False
            circle.fill.solid()
            circle.fill.fore_color.rgb = RGBColor.from_string(col_accent)
            circle.line.fill.background()
            motif = match_motif(labels[i])
            if motif == 'auto' or motif == previous:
                badge = _text(slide, 'Diagram marker', f'{i+1:02}', center - 38, card_top + 28,
                              76, 30, 'FFFFFF', True, theme.heading)
                badge.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
            else:
                icon(slide, theme, motif, center - 24, card_top + 24, 48)
            previous = motif
            label = _text(slide, 'Diagram label', lines, left + 8, card_top + 104,
                          card_w - 16, 21, theme.ink, True)
            label.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        elif theme.editorial_style == 'linen':
            # Classroom pastel index card with centered colored washi-tape tab on top
            note_bg = pastel_notes[i % len(pastel_notes)]
            _card(slide, 'Diagram card', left, card_top + 8, card_w, card_h - 8, note_bg, theme.card_border, radius=0.04)
            _accent_bar(slide, 'Card tape', center - 34, card_top, 68, 14, col_accent)
            motif = match_motif(labels[i])
            if motif == 'auto' or motif == previous:
                badge = _text(slide, 'Diagram marker', f'{i+1:02}', center - 50, card_top + 26,
                              100, 40, col_accent, True, theme.heading)
                badge.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
            else:
                icon(slide, theme, motif, center - 28, card_top + 26, 56)
            previous = motif
            label = _text(slide, 'Diagram label', lines, left + 12, card_top + 104,
                          card_w - 24, 20, theme.ink, True)
            label.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        elif theme.editorial_style == 'saas':
            # B2B SaaS high-contrast pastel solid objective tiles on deep royal indigo canvas
            _card(slide, 'Diagram card', left, card_top, card_w, card_h, col_accent, None, radius=0.04)
            motif = match_motif(labels[i])
            if motif == 'auto' or motif == previous:
                badge = _text(slide, 'Diagram marker', f'{i+1:02}', center - 50, card_top + 22,
                              100, 44, '211C6A', True, theme.heading)
                badge.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
            else:
                icon(slide, theme, motif, center - 28, card_top + 22, 56)
            previous = motif
            label = _text(slide, 'Diagram label', lines, left + 12, card_top + 106,
                          card_w - 24, 20, '211C6A', True)
            label.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        else:
            _card(slide, 'Diagram card', left, card_top, card_w, card_h, theme.card_bg, theme.card_border, radius=theme.card_radius)
            _accent_bar(slide, 'Card accent', left, card_top, card_w, 5, col_accent)
            motif = match_motif(labels[i])
            if motif == 'auto' or motif == previous:
                badge = _text(slide, 'Diagram marker', f'{i+1:02}', center - 50, card_top + 24,
                              100, 44, col_accent, True, theme.heading)
                badge.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
            else:
                icon(slide, theme, motif, center - 30, card_top + 24, 60)
            previous = motif
            label = _text(slide, 'Diagram label', lines, left + 12, card_top + 106,
                          card_w - 24, 21, theme.ink, True)
            label.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        if i < n - 1 and plan.layout in ('process', 'cycle') and theme.editorial_style != 'ribbon':
            arrow = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW,
                                           Pt(left + card_w + 5), Pt(card_top + card_h / 2 - 10),
                                           Pt(gutter - 10), Pt(20))
            arrow.shadow.inherit = False
            arrow.fill.solid()
            arrow.fill.fore_color.rgb = RGBColor.from_string(theme.accent)
            arrow.line.fill.background()
        if i == 0 and plan.layout == 'compare':
            vs_badge = slide.shapes.add_shape(MSO_SHAPE.OVAL, Pt(459), Pt(card_top + card_h / 2 - 21), Pt(42), Pt(42))
            vs_badge.name = 'Compare badge'
            vs_badge.shadow.inherit = False
            vs_badge.fill.solid()
            vs_badge.fill.fore_color.rgb = RGBColor.from_string(theme.accent)
            vs_badge.line.fill.background()
            vs_text = _text(slide, 'Compare label', 'VS', 459, card_top + card_h / 2 - 11, 42, 16, theme.paper, True)
            vs_text.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    body_top = card_top + card_h + 22
    body_h = max(84, min(156, len(body) * 28 + 24))
    if theme.editorial_style == 'classic':
        _card(slide, 'Body card', 60, body_top, 840, body_h, theme.card_bg, theme.card_border, radius=theme.card_radius)
    elif theme.editorial_style == 'minimal':
        _accent_bar(slide, 'Body rule', 60, body_top, 840, 1, theme.ink)
    if theme.editorial_style != 'minimal':
        _accent_bar(slide, 'Body accent', 60, body_top + 10, 4, body_h - 20, theme.accent)
    _text(slide, 'Body', body, 78 if theme.editorial_style != 'minimal' else 60,
          body_top + (body_h - len(body) * 28) / 2, 804, 20, theme.ink)
    label = f'原文依据    {location}' if location is not None else PENDING_EVIDENCE
    _text(slide, 'Source location', label, 62, 488, 836, 14,
          theme.muted if location is not None else theme.accent, location is None)
    return slide


def _override_labels(section, layout):
    """Extract verbatim short labels when user explicitly selects a diagram layout."""
    limit = 2 if layout == 'compare' else 4
    parts = [p.strip(' ：:。！？，,') for p in re.split(r'[；;\n→]|->|、', section.body) if p.strip()]
    labels = []
    for part in parts:
        head = re.split(r'[：:，,]', part)[0].strip()
        if head and len(head) <= 16 and head not in labels and (head in section.body or head in section.title):
            labels.append(head)
        if len(labels) >= limit:
            break
    if len(labels) < 2:
        clauses = [c.strip(' ：:。！？') for c in re.split(r'[，。！？；;\n]', section.body) if c.strip()]
        for clause in clauses:
            cand = clause[:14].strip()
            if cand and cand not in labels and cand in section.body:
                labels.append(cand)
            if len(labels) >= limit:
                break
    return labels if (len(labels) == 2 if layout == 'compare' else 2 <= len(labels) <= 4) else []


def _smart_page(deck, theme, index, section, plan, location, override=None):
    if override == 'wide':
        return None
    effective = plan
    if override and override != 'auto':
        if override in ('parallel', 'compare', 'process', 'cycle'):
            labels = plan.labels if (plan.labels and (len(plan.labels) == 2 if override == 'compare' else True)) else _override_labels(section, override)
            if labels:
                effective = plan.model_copy(update={'layout': override, 'labels': labels})
                page = _diagram(deck, theme, index, section, effective, location)
                if page is not None:
                    return page
        elif override == 'quote' and location is not None:
            page = _quotation(deck, theme, index, section, location)
            if page is not None:
                return page
        elif override == 'picture':
            region = (*theme.panels, theme.ending)[(index - 1) % (len(theme.panels) + 1)]
            page = _illustrated(deck, theme, region, index, section, location)
            if page is not None:
                return page
            return None
    if effective.labels:
        page = _diagram(deck, theme, index, section, effective, location)
        if page is not None:
            return page
    if location is not None and (effective.layout == 'quote' or effective.motif == 'auto'):
        return _quotation(deck, theme, index, section, location)
    if effective.motif == 'auto':
        return None

    # Full-page artwork has fixed text-safe regions. Other motifs use a
    # theme-native editorial layout with a compact 50pt emblem (never a giant 298pt clip-art circle).
    matches = {
        'swiss': {'document': 1, 'verify': 0, 'goal': 3, 'technology': 2},
        'pine': {'document': 1, 'verify': 2, 'goal': 3, 'study': 0},
        'tech': {'document': 2, 'technology': 1, 'signal': 0, 'verify': 3},
        'edu': {'verify': 0, 'document': 1, 'technology': 2, 'communication': 3},
    }
    key = theme.cover.art.split('-')[0]
    slot = matches[key].get(effective.motif)
    if slot is not None:
        region = (*theme.panels, theme.ending)[slot]
        page = _illustrated(deck, theme, region, index, section, location)
        if page is not None:
            return page
    return _themed_motif_page(deck, theme, index, section, effective.motif, location)


def _themed_motif_page(deck, theme, index, section, motif, location):
    """Render a theme-distinct editorial slide with a compact motif emblem."""
    heading = ' '.join(section.title.split())
    if len(heading) > 36 or len(section.body) > 340:
        return None
    label = f'原文依据    {location}' if location is not None else PENDING_EVIDENCE
    if len(section.evidence) > 1:
        label += f' 等 {len(section.evidence)} 处'

    if theme.editorial_style == 'ribbon':
        # Antonio-style asymmetric split: left soft-blue giant index rail + wide open right text
        for t_sz, b_sz in ((36, 22), (32, 20), (28, 19)):
            title = _lines(heading, 588, t_sz)
            body = _lines(section.body, 588, b_sz)
            h = len(title) * t_sz * 1.4 + 26 + len(body) * b_sz * 1.4
            if len(title) <= 2 and h <= 346:
                break
        else:
            return None
        slide = _slide(deck, theme)
        col_accent = theme.palette[(index - 1) % len(theme.palette)]
        _accent_bar(slide, 'Index rail', 0, 5, 248, 535, 'F2F7FC')
        _accent_bar(slide, 'Index bar', 248, 5, 4, 535, col_accent)
        num = _text(slide, 'Number', f'{index:02}', 24, 128, 200, 76, col_accent, True, theme.heading)
        num.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        icon(slide, theme, motif, 96, 268, 56)
        y = 76 + (370 - h) / 2
        _accent_bar(slide, 'Title ribbon 1', 298, y - 20, 48, 4, '56C2F0')
        _accent_bar(slide, 'Title ribbon 2', 350, y - 20, 120, 4, col_accent)
        _text(slide, 'Title', title, 298, y, 588, t_sz, theme.ink, True, theme.heading)
        _text(slide, 'Body', body, 298, y + len(title) * t_sz * 1.4 + 26, 588, b_sz, theme.ink)
        if len(_lines(label, 588, 13)) > 1:
            label = f'原文依据见附录 · 重点 {index:02}'
        _text(slide, 'Source location', label, 298, 488, 588, 13, theme.muted if location else theme.accent, location is None)
        return slide

    if theme.editorial_style == 'saas':
        # B2B SaaS strategy concept layout: coral square index block + crisp white headline + top-right emblem
        for t_sz, b_sz in ((34, 22), (30, 20), (27, 19)):
            title = _lines(heading, 636, t_sz)
            body = _lines(section.body, 780, b_sz)
            if len(title) <= 2 and len(body) * b_sz * 1.4 <= 250:
                break
        else:
            return None
        slide = _slide(deck, theme)
        col_accent = theme.palette[(index - 1) % len(theme.palette)]
        _card(slide, 'Index tile', 56, 58, 56, 56, col_accent, None, radius=0.08)
        nb = _text(slide, 'Number', f'{index:02}', 56, 70, 56, 24, '211C6A', True, theme.heading)
        nb.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        _text(slide, 'Title', title, 134, 60, 636, t_sz, theme.ink, True, theme.heading)
        icon(slide, theme, motif, 848, 58, 54)
        rule_y = 66 + max(62, len(title) * t_sz * 1.4 + 14)
        _accent_bar(slide, 'SaaS divider', 56, rule_y, 848, 1.5, theme.rule)
        _accent_bar(slide, 'SaaS divider accent', 56, rule_y, 96, 3, col_accent)
        by = rule_y + 28
        _text(slide, 'Body', body, 56, by, 780, b_sz, theme.ink)
        if len(_lines(label, 780, 13)) > 1:
            label = f'原文依据见附录 · 重点 {index:02}'
        _text(slide, 'Source location', label, 56, 488, 780, 13, theme.muted if location else theme.accent, location is None)
        return slide

    if theme.editorial_style == 'linen':
        # Knight-inspired classroom notebook concept sheet: centered header + taped white study card
        for t_sz, b_sz in ((32, 21), (28, 20), (26, 18)):
            title = _lines(heading, 720, t_sz)
            body = _lines(section.body, 664, b_sz)
            if len(title) <= 1 and len(body) * b_sz * 1.4 <= 220:
                break
        else:
            return None
        slide = _slide(deck, theme)
        col_accent = theme.palette[(index - 1) % len(theme.palette)]
        num = _text(slide, 'Number', f'第 {index:02} 讲', 380, 32, 200, 16, col_accent, True, theme.heading)
        num.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        hdr = _text(slide, 'Title', title, 120, 62, 720, t_sz, theme.ink, True, theme.heading)
        hdr.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        _accent_bar(slide, 'Header rule', 428, 118, 104, 3, col_accent)
        _card(slide, 'Study card', 96, 152, 768, 294, 'FFFFFF', theme.card_border, radius=0.04)
        _accent_bar(slide, 'Card tape', 432, 144, 96, 14, col_accent)
        icon(slide, theme, motif, 788, 174, 52)
        by = 166 + (266 - len(body) * b_sz * 1.4) / 2
        _text(slide, 'Body', body, 136, by, 636, b_sz, theme.ink)
        if len(_lines(label, 740, 13)) > 1:
            label = f'原文依据见附录 · 重点 {index:02}'
        sbox = _text(slide, 'Source location', label, 110, 480, 740, 13, theme.muted if location else theme.accent, location is None)
        sbox.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        return slide

    page = _illustrated(deck, theme, Layout('', 56, 514), index, section, location)
    if page is not None:
        icon(page, theme, motif, 680, 190, 160)
    return page


def _section(deck, theme, index, section, locations, link, last, plan=None, override=None):
    sources = [f'{locations[e.unit_id]}  {e.quote}' for e in section.evidence]
    quote = section.evidence[0] if section.evidence else None
    slot = (index - 1) % (len(theme.panels) + 1)
    location = locations[quote.unit_id] if quote is not None else None
    if override == 'wide':
        page = None
    elif plan is not None:
        page = _smart_page(deck, theme, index, section, plan, location, override=override)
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
    top = 96 + len(title) * size * 1.4
    full = _lines(section.body, 718, 22)
    pages = _pages(full, max(1, int((458 - top) // 30.8)))
    for part, chunk in enumerate(pages, 1):
        slide = _slide(deck, theme)
        if part == 1:
            link.click_action.target_slide = slide
        if theme.editorial_style == 'classic':
            _card(slide, 'Number badge', 48, 34, 96, 78, theme.badge_fill or theme.card_bg, theme.card_border, radius=0.14)
            num = _text(slide, 'Number', f'{index:02}', 48, 42, 96, 46, theme.badge_ink or theme.accent, True)
            num.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
            _text(slide, 'Title', title, 168, 44, 728, size, theme.ink, True, theme.heading)
            _rule(slide, theme, 168, top - 16, 728, 2)
            chunk_h = len(chunk) * 30.8
            _card(slide, 'Body card', 168, top, 728, min(370, chunk_h + 28), theme.card_bg, theme.card_border, radius=0.05)
            _text(slide, 'Body', chunk, 182, top + 14, 704, 22, theme.ink)
        elif theme.editorial_style == 'saas':
            col_accent = theme.palette[(index - 1) % len(theme.palette)]
            _card(slide, 'Index tile', 56, 48, 52, 52, col_accent, None, radius=0.08)
            nb = _text(slide, 'Number', f'{index:02}', 56, 59, 52, 22, '211C6A', True, theme.heading)
            nb.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
            _text(slide, 'Title', title, 128, 48, 768, size, theme.ink, True, theme.heading)
            _accent_bar(slide, 'Title rule', 128, top - 16, 768, 1.5, theme.rule)
            _accent_bar(slide, 'Title rule accent', 128, top - 16, 88, 3, col_accent)
            chunk_h = len(chunk) * 30.8
            _text(slide, 'Body', chunk, 128, top + 8, 748, 22, theme.ink)
        else:
            # Clean typographic layout: oversized editorial index + crisp divider + open whitespace
            num_color = theme.palette[(index - 1) % len(theme.palette)] if theme.palette else theme.accent
            _text(slide, 'Number', f'{index:02}', 56, 36, 86, 44, num_color, True, theme.heading)
            _text(slide, 'Title', title, 154, 42, 742, size, theme.ink, True, theme.heading)
            if theme.editorial_style == 'ribbon':
                _accent_bar(slide, 'Title ribbon 1', 154, top - 18, 72, 3, '0EA5A4')
                _accent_bar(slide, 'Title ribbon 2', 230, top - 18, 520, 3, '1A73B5')
                _accent_bar(slide, 'Title ribbon 3', 754, top - 18, 68, 3, 'F49D1A')
                _accent_bar(slide, 'Title ribbon 4', 826, top - 18, 70, 3, 'E62B5C')
            else:
                _accent_bar(slide, 'Title rule', 154, top - 18, 742, 3, num_color)
            chunk_h = len(chunk) * 30.8
            _text(slide, 'Body', chunk, 154, top + 8, 718, 22, theme.ink)
        if len(pages) > 1:
            _text(slide, 'Continuation', f'{part} / {len(pages)}', 58, 122, 76, 15, theme.muted)
        # Show a complete excerpt only when it fits. All sources follow in the appendix.
        if quote is None:
            _text(slide, 'Source location', PENDING_EVIDENCE, 154 if theme.editorial_style != 'classic' else 168, 488, 728, 14, theme.accent, True)
        elif len(pages) == 1:
            excerpt = _lines(quote.quote, 704, 16)
            bottom = 468 - 22.4 * len(excerpt)
            if bottom - 44 >= top + chunk_h + 28:
                qx = 154 if theme.editorial_style != 'classic' else 168
                _text(slide, 'Source location', '原文摘录    ' + location,
                      qx, bottom - 30, 728, 14, theme.accent, True)
                _text(slide, 'Quote', excerpt, qx, bottom, 704, 16, theme.muted)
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


def build_smart_presentation(draft, locations, template, directions, *,
                             layout_overrides=None, footer_text=''):
    deck, pages = compose_presentation(draft, locations, template, directions, directions,
                                       layout_overrides=layout_overrides, footer_text=footer_text)
    return save_deck(deck), pages, script_document(draft.title, pages)


def save_deck(deck):
    stream = BytesIO()
    deck.save(stream)
    return stream.getvalue()


def _apply_footer(deck, theme, footer_text):
    clean = ' '.join(str(footer_text or '').split())[:60]
    if not clean:
        return
    total = len(deck.slides)
    for num, slide in enumerate(deck.slides, 1):
        if num == 1:
            continue
        _text(slide, 'Custom footer', clean, 56, 514, 720, 11, theme.muted)
        badge = _text(slide, 'Slide number', f'{num:02} / {total:02}', 810, 514, 96, 11, theme.muted)
        badge.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT


def compose_presentation(draft, locations, template, layout_directions, script_directions, *,
                         sources_by_page=None, is_draft=False, layout_overrides=None, footer_text=''):
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(960), Pt(540)
    metadata = deck.core_properties
    metadata.author = metadata.last_modified_by = metadata.comments = ''
    metadata.created = metadata.modified = datetime.now(timezone.utc)
    theme = THEMES[template]
    overrides = layout_overrides or {}
    _cover(deck, draft.title, draft.summary, theme)
    if is_draft:
        _text(deck.slides[0], 'Draft label', 'PPT 初稿 · 内容待确认', theme.cover.x,
              12, theme.cover.width, 15, theme.cover_ink or theme.ink, True)
    links = _overview(deck, draft, theme)
    groups = []
    for index, section in enumerate(draft.sections, 1):
        start = len(deck.slides)
        plan = layout_directions[index-1] if layout_directions is not None else None
        override = overrides.get(index)
        _section(deck, theme, index, section, locations, links[index], index == len(draft.sections),
                 plan, override=override)
        groups.append((start, len(deck.slides)))
    appendix = len(deck.slides)
    _references(deck, draft.sections, locations, theme)
    _apply_footer(deck, theme, footer_text)
    pages = add_script(deck, draft, script_directions, groups, appendix, locations,
                       sources_by_page=sources_by_page) if script_directions is not None else []
    if pages:
        slide_to_section = {}
        for idx, (start, end) in enumerate(groups, 1):
            for s in range(start, end):
                slide_to_section[s] = idx
        for s_idx, page in enumerate(pages):
            sec_idx = slide_to_section.get(s_idx)
            page['section_index'] = sec_idx
            page['layout_override'] = overrides.get(sec_idx, 'auto') if sec_idx else None
    return deck, pages
