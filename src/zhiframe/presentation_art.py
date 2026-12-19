"""Theme-coloured, editable illustrations using built-in PowerPoint shapes."""
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE as Shape
from pptx.util import Pt


def icon(slide, theme, motif, x, y, size):
    group = slide.shapes.add_group_shape()
    group.name = 'Icon ' + motif
    ink, accent, paper = theme.ink, theme.accent, theme.paper
    tint = {
        '彩带极简': 'E3EFF9',
        '曜紫策略': '3D36A6',
        '课堂手札': 'E2EAF5',
        '松间读本': 'E4D9B8',
    }.get(theme.name, theme.card_border)
    unit = size / 100

    def part(kind, left, top, width, height, fill, border=None, angle=0):
        shape = group.shapes.add_shape(kind, Pt(x + left * unit), Pt(y + top * unit),
                                       Pt(width * unit), Pt(height * unit))
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string(fill)
        shape.shadow.inherit = False
        if border:
            shape.line.color.rgb = RGBColor.from_string(border)
            shape.line.width = Pt(unit * 1.8)
        else:
            shape.line.fill.background()
        if angle:
            shape.rotation = angle
        return shape

    def circle(cx, cy, r, fill, outline=None):
        part(Shape.OVAL, cx-r, cy-r, 2*r, 2*r, fill, outline)

    def bar(x1, y1, w, h, fill, angle=0):
        part(Shape.RECTANGLE, x1, y1, w, h, fill, angle=angle)

    circle(50, 50, 49, tint)
    if motif == 'security':
        part(Shape.REGULAR_PENTAGON, 22, 20, 56, 63, paper, ink, 180)
        circle(50, 43, 10, paper, accent)
        part(Shape.ROUNDED_RECTANGLE, 34, 43, 32, 23, accent)
        circle(50, 53, 3, paper)
        bar(49, 53, 2, 7, paper)
    elif motif == 'goal':
        for r, color in [(31, ink), (26, paper), (20, accent), (14, paper), (8, accent)]:
            circle(47, 53, r, color)
        bar(42, 35, 43, 3, ink, -45)
        part(Shape.CHEVRON, 67, 16, 16, 19, ink, angle=135)
    elif motif == 'idea':
        circle(50, 42, 21, paper, ink)
        part(Shape.LIGHTNING_BOLT, 42, 29, 16, 28, accent)
        for i in range(3):
            bar(40 + i*2, 63 + i*5, 20-i*4, 3.5, ink)
        for a, b, angle in [(50, 12, 0), (20, 43, 90), (80, 43, 90), (27, 20, -45), (73, 20, 45)]:
            bar(a-1.5, b-4, 3, 8, accent, angle)
    elif motif == 'study':
        for left, top, color in [(18, 61, accent), (24, 43, ink), (16, 25, accent)]:
            part(Shape.ROUNDED_RECTANGLE, left, top, 60, 17, color, ink)
            bar(left+14, top+3, 45, 11, paper)
            bar(left+6, top+2, 2, 13, paper)
    elif motif == 'communication':
        part(Shape.ROUNDED_RECTANGULAR_CALLOUT, 14, 22, 50, 35, paper, ink)
        bar(23, 32, 27, 3, ink)
        bar(23, 40, 12, 3, ink)
        part(Shape.ROUNDED_RECTANGULAR_CALLOUT, 38, 42, 47, 30, accent, ink)
        for cx in (51, 61, 71):
            circle(cx, 57, 2.6, paper)
    elif motif == 'growth':
        for left, h in [(22, 18), (42, 32), (62, 50)]:
            part(Shape.ROUNDED_RECTANGLE, left, 76-h, 14, h, accent if h == 50 else paper, ink)
        bar(16, 76, 68, 3, ink)
        part(Shape.RIGHT_ARROW, 16, 28, 40, 15, accent, angle=-34)
    elif motif == 'document':
        part(Shape.FOLDED_CORNER, 27, 16, 48, 68, paper, ink)
        for i, w in enumerate([18, 32, 28, 31, 17]):
            bar(35, 29 + i*9, w, 3, accent if i == 0 else ink)
    elif motif == 'signal':
        for i, h in enumerate([12, 27, 45, 21, 62, 33, 15]):
            part(Shape.ROUNDED_RECTANGLE, 16+i*10, 50-h/2, 6, h, ink if i % 2 else accent)
    elif motif == 'technology':
        part(Shape.GEAR_6, 17, 17, 66, 66, paper, ink)
        circle(50, 50, 15, accent, ink)
        circle(50, 50, 7, paper)
    else:
        bar(60, 52, 9, 36, ink, -45)
        circle(42, 42, 24, paper, ink)
        bar(29, 43, 13, 4, accent, 45)
        bar(35, 40, 23, 4, accent, -45)
    return group
