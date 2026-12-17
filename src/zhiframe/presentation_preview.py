"""Browser rendering of the shapes used by locally generated decks."""
from dataclasses import dataclass
from io import BytesIO
from math import cos, pi, sin
from xml.etree.ElementTree import Element, SubElement, tostring
from zipfile import ZIP_DEFLATED, ZipFile

from pptx import Presentation
from pptx.enum.dml import MSO_COLOR_TYPE, MSO_FILL
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.enum.text import PP_ALIGN

from .errors import ProductError
from .presentation import THEMES, compose_presentation, save_deck
from .presentation_script import script_document, write_notes


@dataclass
class Preview:
    project_id: str
    revision: int
    name: str
    title: str
    pptx: bytes
    pages: list
    sources: list
    is_draft: bool = False


def prepare_preview(project_id, revision, name, draft, locations, template, directions, classic, *, is_draft=False):
    sources = []
    deck, pages = compose_presentation(draft, locations, template, None if classic else directions,
                                       directions, sources_by_page=sources, is_draft=is_draft)
    theme = THEMES[template]
    visible = [dict(page, svg=slide_svg(slide, theme, page['title']))
               for page, slide in zip(pages, deck.slides, strict=True)]
    preview = Preview(project_id, revision, name, draft.title, save_deck(deck), pages, sources, is_draft)
    return preview, visible


def export_preview(preview: Preview, scripts):
    if len(scripts) != len(preview.pages):
        raise ProductError('口播稿页数与预览不一致，请重新打开预览。',
                           code='presentation_pages_changed', status=409)
    deck = Presentation(BytesIO(preview.pptx))
    pages = []
    for page, slide, speech, sources in zip(preview.pages, deck.slides, scripts, preview.sources, strict=True):
        speech = speech.replace('\r\n', '\n').replace('\r', '\n')
        edited = speech != page['speech']
        page = dict(page, speech=speech, edited=edited)
        write_notes(slide, page, sources, confirmed=not preview.is_draft)
        pages.append(page)
    buffer = BytesIO()
    with ZipFile(buffer, 'w', ZIP_DEFLATED) as output:
        output.writestr(preview.name + '.pptx', save_deck(deck))
        output.writestr(preview.name + '-逐页口播稿.docx',
                        script_document(preview.title, pages, confirmed=not preview.is_draft))
    return buffer.getvalue()


def svg_element(parent, tag, **attributes):
    values = {key.replace('_', '-'): f'{value:.3f}' if isinstance(value, float) else str(value)
              for key, value in attributes.items()}
    return SubElement(parent, tag, values)


def rgb(color, default='none'):
    return '#' + str(color.rgb) if color.type == MSO_COLOR_TYPE.RGB else default


# These are the native silhouettes used by presentation_art.py and the diagram
# renderer. All positions, rotations, text, and colours come from the deck.
PATHS = {
    'LEFT_ARROW': 'M0 50L48 0V24H100V76H48V100Z',
    'RIGHT_ARROW': 'M100 50L52 0V24H0V76H52V100Z',
    'CHEVRON': 'M8 0H53L95 50L53 100H8L50 50Z',
    'REGULAR_PENTAGON': 'M50 0L100 36L81 100H19L0 36Z',
    'FOLDED_CORNER': 'M0 0H70L100 26V100H0ZM70 0V26H100',
    'LIGHTNING_BOLT': 'M49 0L82 0L56 37H91L28 100L43 56H12Z',
    'ROUNDED_RECTANGULAR_CALLOUT': 'M0 18Q0 0 15 0H85Q100 0 100 18V71Q100 88 85 88H45L21 100L25 88H15Q0 88 0 71Z',
}
GEAR_POINTS = ' '.join(
    f'{50 + radius*cos(angle):.2f},{50 + radius*sin(angle):.2f}'
    for i in range(24)
    for angle, radius in [(i*pi/12, 49 if i % 4 in (1, 2) else 39)]
)


def slide_svg(slide, theme, title):
    root = Element('svg', {'xmlns': 'http://www.w3.org/2000/svg', 'viewBox': '0 0 960 540',
                           'role': 'img', 'aria-label': title})
    svg_element(root, 'rect', width=960, height=540, fill=rgb(slide.background.fill.fore_color))
    art = {layout.art for layout in (theme.cover, *theme.panels, theme.ending)}
    for shape in slide.shapes:
        draw_shape(root, shape, art)
    return tostring(root, encoding='unicode')


def draw_shape(root, shape, art):
    kind = shape.shape_type
    if kind == MSO_SHAPE_TYPE.GROUP:
        for member in shape.shapes:
            draw_shape(root, member, art)
        return
    x, y, width, height = (shape.left.pt, shape.top.pt, shape.width.pt, shape.height.pt)
    if kind == MSO_SHAPE_TYPE.PICTURE and shape.name in art:
        svg_element(root, 'image', x=x, y=y, width=width, height=height,
                    href='/zhiframe/static/ppt/' + shape.name + '.jpg')
    elif kind == MSO_SHAPE_TYPE.LINE:
        svg_element(root, 'line', x1=shape.begin_x.pt, y1=shape.begin_y.pt,
                    x2=shape.end_x.pt, y2=shape.end_y.pt, stroke=rgb(shape.line.color),
                    stroke_width=shape.line.width.pt or .8)
    elif kind == MSO_SHAPE_TYPE.TEXT_BOX:
        draw_text(root, shape, x, y, width)
    elif kind == MSO_SHAPE_TYPE.AUTO_SHAPE:
        draw_icon_part(root, shape, x, y, width, height)


def draw_text(root, shape, x, y, width):
    for paragraph in shape.text_frame.paragraphs:
        centered = paragraph.alignment == PP_ALIGN.CENTER
        for i, run in enumerate(paragraph.runs):
            font = run.font
            size = font.size.pt
            family = ('SimSun, Songti SC, serif' if font.name == 'SimSun'
                      else 'Georgia, serif' if font.name == 'Georgia'
                      else 'Microsoft YaHei, PingFang SC, system-ui, sans-serif')
            row = svg_element(root, 'text', x=x + width/2 if centered else x,
                              y=y + size*1.03 + i*size*1.4, text_anchor='middle' if centered else 'start',
                              font_family=family, font_size=size, font_weight=700 if font.bold else 400,
                              fill=rgb(font.color), style='white-space:pre')
            row.text = run.text


def draw_icon_part(root, shape, x, y, width, height):
    preset = shape.auto_shape_type.name
    fill = rgb(shape.fill.fore_color) if shape.fill.type == MSO_FILL.SOLID else 'none'
    angle = shape.rotation or 0
    layer = svg_element(root, 'g', transform=f'translate({x:.3f} {y:.3f}) rotate({angle:.3f} {width/2:.3f} {height/2:.3f})')
    stroke = rgb(shape.line.color) if shape.line.fill.type == MSO_FILL.SOLID else 'none'
    style = dict(fill=fill, stroke=stroke, stroke_width=shape.line.width.pt or .8,
                 stroke_linejoin='round', vector_effect='non-scaling-stroke')
    if preset == 'OVAL':
        svg_element(layer, 'ellipse', cx=width/2, cy=height/2, rx=width/2, ry=height/2, **style)
    elif preset in ('RECTANGLE', 'ROUNDED_RECTANGLE'):
        svg_element(layer, 'rect', width=width, height=height,
                    rx=min(width, height)*.19 if preset == 'ROUNDED_RECTANGLE' else 0, **style)
    elif preset == 'GEAR_6' or preset in PATHS:
        unit = svg_element(layer, 'g', transform=f'scale({width/100:.4f} {height/100:.4f})')
        if preset == 'GEAR_6':
            svg_element(unit, 'polygon', points=GEAR_POINTS, **style)
        else:
            svg_element(unit, 'path', d=PATHS[preset], **style)
