"""Browser rendering of both locally generated and user-uploaded .pptx decks."""
from base64 import b64encode
from dataclasses import dataclass
from hashlib import sha1
from io import BytesIO
from math import cos, pi, sin
from xml.etree.ElementTree import Element, SubElement, tostring
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image
from pptx import Presentation
from pptx.enum.dml import MSO_COLOR_TYPE, MSO_FILL
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn

from .custom_template import compose_custom_presentation, extract_master_palette
from .errors import ProductError
from .presentation import THEMES, _lines, compose_presentation, save_deck
from .presentation_script import script_document, write_notes

EMU_PER_PT = 12700.0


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


def prepare_preview(project_id, revision, name, draft, locations, template, directions, classic, *,
                    is_draft=False, layout_overrides=None, footer_text='',
                    custom_template: tuple[dict, bytes] | None = None):
    sources = []
    img_cache: dict[str, str] = {}
    if custom_template is not None:
        meta, tpl_bytes = custom_template
        deck, pages = compose_custom_presentation(
            tpl_bytes, meta.get('palette', {}), draft, locations, directions,
            sources_by_page=sources, is_draft=is_draft, footer_text=footer_text,
        )
        theme = None
        palette = extract_master_palette(deck)
        fallback_bg = '#' + palette.get('bg1', palette.get('lt1', 'FFFFFF'))
        fallback_ink = '#' + palette.get('tx1', palette.get('dk1', '1A1D24'))
    else:
        deck, pages = compose_presentation(draft, locations, template, None if classic else directions,
                                           directions, sources_by_page=sources, is_draft=is_draft,
                                           layout_overrides=layout_overrides, footer_text=footer_text)
        theme = THEMES[template]
        palette = None
        fallback_bg = '#' + theme.paper
        fallback_ink = '#' + theme.ink
    visible = [dict(page, svg=slide_svg(slide, theme, page['title'], fallback_bg=fallback_bg,
                                        fallback_ink=fallback_ink, slide_w=deck.slide_width.pt,
                                        slide_h=deck.slide_height.pt, palette=palette, img_cache=img_cache))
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


# -----------------------------------------------------------------------------
# OOXML helpers for full-fidelity custom .pptx preview rendering
# -----------------------------------------------------------------------------
def _apply_color_mods(hex_color: str, clr_el) -> tuple[str, float]:
    """Apply OOXML tint, shade, lumMod, lumOff, and alpha modifiers to an RGB hex color."""
    try:
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
    except Exception:
        return '#' + hex_color, 1.0
    opacity = 1.0
    for mod in clr_el:
        tag = mod.tag.split('}')[-1]
        try:
            val = int(mod.attrib.get('val', '100000')) / 100000.0
        except ValueError:
            continue
        if tag == 'alpha':
            opacity = max(0.0, min(1.0, val))
        elif tag == 'tint':
            r = int(r * val + 255 * (1 - val))
            g = int(g * val + 255 * (1 - val))
            b = int(b * val + 255 * (1 - val))
        elif tag == 'shade':
            r = int(r * val)
            g = int(g * val)
            b = int(b * val)
        elif tag == 'lumMod':
            r = min(255, int(r * val))
            g = min(255, int(g * val))
            b = min(255, int(b * val))
        elif tag == 'lumOff':
            off = int(255 * val)
            r = max(0, min(255, r + off))
            g = max(0, min(255, g + off))
            b = max(0, min(255, b + off))
    return f'#{r:02X}{g:02X}{b:02X}', opacity


def _resolve_color_node(parent_el, palette: dict[str, str], default: str = 'none') -> tuple[str, float]:
    """Resolve srgbClr / schemeClr / sysClr inside a solidFill or ln node."""
    if parent_el is None:
        return default, 1.0
    for child in parent_el:
        tag = child.tag.split('}')[-1]
        if tag == 'srgbClr' and child.attrib.get('val'):
            return _apply_color_mods(child.attrib['val'].upper(), child)
        if tag == 'schemeClr' and child.attrib.get('val'):
            key = child.attrib['val']
            raw = palette.get(key) or palette.get('dk1', '1A1D24')
            return _apply_color_mods(raw, child)
        if tag == 'sysClr' and child.attrib.get('lastClr'):
            return _apply_color_mods(child.attrib['lastClr'].upper(), child)
        if tag == 'prstClr':
            val = child.attrib.get('val', '').lower()
            presets = {'white': 'FFFFFF', 'black': '000000', 'red': 'FF0000', 'blue': '0000FF', 'gray': '808080'}
            if val in presets:
                return _apply_color_mods(presets[val], child)
    return default, 1.0


def _encode_image_uri(blob: bytes, img_cache: dict[str, str]) -> str | None:
    """Encode an embedded PPTX image as a compact cached data URI for browser SVG preview."""
    digest = sha1(blob).hexdigest()
    if digest in img_cache:
        return img_cache[digest]
    try:
        with Image.open(BytesIO(blob)) as im:
            max_side = 1080
            if max(im.size) > max_side:
                im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            out = BytesIO()
            has_alpha = im.mode in ('RGBA', 'LA') or (im.mode == 'P' and 'transparency' in im.info)
            if has_alpha:
                im.convert('RGBA').save(out, format='PNG', optimize=True)
                mime = 'image/png'
            else:
                im.convert('RGB').save(out, format='JPEG', quality=82, optimize=True)
                mime = 'image/jpeg'
            uri = f'data:{mime};base64,{b64encode(out.getvalue()).decode("ascii")}'
            img_cache[digest] = uri
            return uri
    except Exception:
        return None


def _register_linear_gradient(root, grad_el, palette: dict[str, str], grad_id: str) -> str | None:
    """Create an SVG <linearGradient> inside <defs> from an OOXML <a:gradFill>."""
    gs_lst = grad_el.find(qn('a:gsLst'))
    if gs_lst is None:
        return None
    stops = gs_lst.findall(qn('a:gs'))
    if not stops:
        return None
    lin = grad_el.find(qn('a:lin'))
    ang_deg = (int(lin.attrib.get('ang', 0)) / 60000.0) if (lin is not None and lin.attrib.get('ang')) else 0.0
    rad = ang_deg * pi / 180.0
    x1, y1 = 50.0 - 50.0 * cos(rad), 50.0 - 50.0 * sin(rad)
    x2, y2 = 50.0 + 50.0 * cos(rad), 50.0 + 50.0 * sin(rad)
    defs = root.find('defs')
    if defs is None:
        defs = SubElement(root, 'defs')
    lg = svg_element(defs, 'linearGradient', id=grad_id, x1=f'{x1:.1f}%', y1=f'{y1:.1f}%', x2=f'{x2:.1f}%', y2=f'{y2:.1f}%')
    parsed_stops = []
    for gs in stops:
        try:
            pos = int(gs.attrib.get('pos', '0')) / 1000.0
        except ValueError:
            pos = 0.0
        clr, op = _resolve_color_node(gs, palette, '#FFFFFF')
        parsed_stops.append((pos, clr, op))
    parsed_stops.sort(key=lambda item: item[0])
    for pos, clr, op in parsed_stops:
        attrs = {'offset': f'{pos:.1f}%', 'stop_color': clr}
        if op < 0.999:
            attrs['stop_opacity'] = op
        svg_element(lg, 'stop', **attrs)
    return f'url(#{grad_id})'


def _draw_ooxml_bg(root, slide, palette: dict[str, str], slide_w: float, slide_h: float,
                   fallback_bg: str, img_cache: dict[str, str]) -> None:
    """Render effective slide -> layout -> master background (solid, gradient, or picture)."""
    bg_color = fallback_bg
    bg_opacity = 1.0
    bg_img_uri = None
    for owner in (slide, slide.slide_layout, slide.slide_layout.slide_master):
        try:
            c_sld = owner._element.find(qn('p:cSld'))
            bg_el = c_sld.find(qn('p:bg')) if c_sld is not None else None
            if bg_el is None:
                continue
            bg_pr = bg_el.find(qn('p:bgPr'))
            if bg_pr is not None:
                blip_fill = bg_pr.find(qn('a:blipFill'))
                if blip_fill is not None:
                    blip = blip_fill.find(qn('a:blip'))
                    rid = blip.attrib.get(qn('r:embed')) if blip is not None else None
                    if rid and rid in owner.part.rels:
                        bg_img_uri = _encode_image_uri(owner.part.rels[rid].target_part.blob, img_cache)
                        break
                solid = bg_pr.find(qn('a:solidFill'))
                if solid is not None:
                    bg_color, bg_opacity = _resolve_color_node(solid, palette, fallback_bg)
                    break
                grad = bg_pr.find(qn('a:gradFill'))
                if grad is not None:
                    grad_url = _register_linear_gradient(root, grad, palette, 'bg-grad')
                    if grad_url:
                        bg_color = grad_url
                        break
            bg_ref = bg_el.find(qn('p:bgRef'))
            if bg_ref is not None:
                bg_color, bg_opacity = _resolve_color_node(bg_ref, palette, fallback_bg)
                break
        except Exception:
            continue

    attrs = {'width': slide_w, 'height': slide_h, 'fill': bg_color}
    if bg_opacity < 0.999 and not bg_color.startswith('url('):
        attrs['fill_opacity'] = bg_opacity
    svg_element(root, 'rect', **attrs)
    if bg_img_uri:
        svg_element(root, 'image', x=0, y=0, width=slide_w, height=slide_h,
                    href=bg_img_uri, preserveAspectRatio='none')


def _parse_xfrm(xfrm_el):
    if xfrm_el is None:
        return None
    off = xfrm_el.find(qn('a:off'))
    ext = xfrm_el.find(qn('a:ext'))
    if off is None or ext is None:
        return None
    x = int(off.attrib.get('x', 0)) / EMU_PER_PT
    y = int(off.attrib.get('y', 0)) / EMU_PER_PT
    w = int(ext.attrib.get('cx', 0)) / EMU_PER_PT
    h = int(ext.attrib.get('cy', 0)) / EMU_PER_PT
    rot = int(xfrm_el.attrib.get('rot', 0)) / 60000.0
    flip_h = xfrm_el.attrib.get('flipH') in ('1', 'true')
    flip_v = xfrm_el.attrib.get('flipV') in ('1', 'true')
    return x, y, w, h, rot, flip_h, flip_v


def _cust_geom_paths(sp_pr, w: float, h: float) -> list[tuple[str, float, float]]:
    """Extract OOXML <a:custGeom> path commands as SVG path `d` strings with coordinate extents."""
    cg = sp_pr.find(qn('a:custGeom'))
    if cg is None:
        return []
    path_lst = cg.find(qn('a:pathLst'))
    if path_lst is None:
        return []
    out = []
    for p_el in path_lst.findall(qn('a:path')):
        pw = float(p_el.attrib.get('w', 0) or (w * EMU_PER_PT) or 1)
        ph = float(p_el.attrib.get('h', 0) or (h * EMU_PER_PT) or 1)
        cmds = []
        for step in p_el:
            tag = step.tag.split('}')[-1]
            if tag == 'moveTo':
                pt = step.find(qn('a:pt'))
                if pt is not None:
                    cmds.append(f"M{pt.attrib['x']} {pt.attrib['y']}")
            elif tag == 'lnTo':
                pt = step.find(qn('a:pt'))
                if pt is not None:
                    cmds.append(f"L{pt.attrib['x']} {pt.attrib['y']}")
            elif tag == 'cubicBezTo':
                pts = step.findall(qn('a:pt'))
                if len(pts) == 3:
                    cmds.append(
                        f"C{pts[0].attrib['x']} {pts[0].attrib['y']} "
                        f"{pts[1].attrib['x']} {pts[1].attrib['y']} "
                        f"{pts[2].attrib['x']} {pts[2].attrib['y']}"
                    )
            elif tag == 'quadBezTo':
                pts = step.findall(qn('a:pt'))
                if len(pts) == 2:
                    cmds.append(
                        f"Q{pts[0].attrib['x']} {pts[0].attrib['y']} "
                        f"{pts[1].attrib['x']} {pts[1].attrib['y']}"
                    )
            elif tag == 'close':
                cmds.append('Z')
        if cmds:
            out.append((''.join(cmds), pw, ph))
    return out


def _shape_fill_stroke(sp_pr, sp_el, palette: dict[str, str]):
    """Read solid fill + stroke color/opacity/width from OOXML spPr (and style fallbacks)."""
    fill, fill_op = 'none', 1.0
    if sp_pr is not None:
        if sp_pr.find(qn('a:noFill')) is not None:
            fill = 'none'
        else:
            solid = sp_pr.find(qn('a:solidFill'))
            if solid is not None:
                fill, fill_op = _resolve_color_node(solid, palette, 'none')
            else:
                grad = sp_pr.find(qn('a:gradFill'))
                if grad is not None:
                    gs = grad.find('.//' + qn('a:gs'))
                    if gs is not None:
                        fill, fill_op = _resolve_color_node(gs, palette, 'none')
    if fill == 'none' and sp_pr is not None and sp_pr.find(qn('a:noFill')) is None:
        style_el = sp_el.find(qn('p:style'))
        if style_el is not None:
            fill_ref = style_el.find(qn('a:fillRef'))
            if fill_ref is not None and fill_ref.attrib.get('idx', '0') != '0':
                fill, fill_op = _resolve_color_node(fill_ref, palette, 'none')

    stroke, stroke_op, stroke_w = 'none', 1.0, 0.8
    ln = sp_pr.find(qn('a:ln')) if sp_pr is not None else None
    if ln is not None and ln.find(qn('a:noFill')) is None:
        ln_solid = ln.find(qn('a:solidFill'))
        if ln_solid is not None:
            stroke, stroke_op = _resolve_color_node(ln_solid, palette, 'none')
        if ln.attrib.get('w'):
            try:
                stroke_w = max(0.4, int(ln.attrib['w']) / EMU_PER_PT)
            except ValueError:
                pass
    return fill, fill_op, stroke, stroke_op, stroke_w


def _find_matching_ph_element(container, ph_idx: str | None, ph_type: str | None):
    sp_tree = container.shapes._spTree
    for sp in sp_tree.findall(qn('p:sp')):
        ph = sp.find('.//' + qn('p:ph'))
        if ph is None:
            continue
        if ph_idx is not None and ph.attrib.get('idx') == ph_idx:
            return sp
        if ph_type is not None and ph.attrib.get('type') == ph_type:
            return sp
    return None


def _inherited_ph_xfrm(slide, sp_el):
    ph = sp_el.find('.//' + qn('p:ph'))
    if ph is None:
        return None
    ph_idx = ph.attrib.get('idx')
    ph_type = ph.attrib.get('type')
    for container in (slide.slide_layout, slide.slide_layout.slide_master):
        match = _find_matching_ph_element(container, ph_idx, ph_type)
        if match is not None:
            sp_pr = match.find(qn('p:spPr'))
            xfrm = _parse_xfrm(sp_pr.find(qn('a:xfrm')) if sp_pr is not None else None)
            if xfrm is not None:
                return xfrm
    return None


def _inherited_text_defaults(slide, sp_el, palette: dict[str, str], fallback_ink: str):
    """Walk slide -> layout placeholder -> master txStyles to recover inherited font size, color, bold, align."""
    size_pt = None
    color = None
    bold = False
    align = 'l'
    v_anchor = 't'
    family = 'Microsoft YaHei, PingFang SC, system-ui, sans-serif'

    def read_tx_body(tx_el):
        nonlocal size_pt, color, bold, align, v_anchor, family
        if tx_el is None:
            return
        bpr = tx_el.find(qn('a:bodyPr'))
        if bpr is not None and bpr.attrib.get('anchor') and v_anchor == 't':
            v_anchor = bpr.attrib['anchor']
        lst = tx_el.find(qn('a:lstStyle'))
        lvl1 = lst.find(qn('a:lvl1pPr')) if lst is not None else None
        if lvl1 is not None:
            if lvl1.attrib.get('algn') and align == 'l':
                align = lvl1.attrib['algn']
            def_rpr = lvl1.find(qn('a:defRPr'))
            if def_rpr is not None:
                if size_pt is None and def_rpr.attrib.get('sz'):
                    size_pt = int(def_rpr.attrib['sz']) / 100.0
                if not bold and def_rpr.attrib.get('b') in ('1', 'true'):
                    bold = True
                if color is None:
                    sf = def_rpr.find(qn('a:solidFill'))
                    if sf is not None:
                        c, _ = _resolve_color_node(sf, palette, '')
                        if c:
                            color = c
                latin = def_rpr.find(qn('a:latin'))
                if latin is not None and latin.attrib.get('typeface'):
                    tf_name = latin.attrib['typeface'].lower()
                    if any(k in tf_name for k in ('serif', 'merriweather', 'playfair', 'georgia', 'garamond', 'song', 'times', 'libre baskerville', 'abril', 'cinzel')):
                        family = 'Songti SC, SimSun, Georgia, serif'

    read_tx_body(sp_el.find(qn('p:txBody')))
    ph = sp_el.find('.//' + qn('p:ph'))
    if ph is not None:
        ph_idx = ph.attrib.get('idx')
        ph_type = ph.attrib.get('type')
        for container in (slide.slide_layout, slide.slide_layout.slide_master):
            match = _find_matching_ph_element(container, ph_idx, ph_type)
            if match is not None:
                read_tx_body(match.find(qn('p:txBody')))
        tx_styles = slide.slide_layout.slide_master._element.find(qn('p:txStyles'))
        if tx_styles is not None:
            style_tag = 'p:titleStyle' if ph_type in ('title', 'ctrTitle') else 'p:bodyStyle'
            st = tx_styles.find(qn(style_tag))
            if st is not None:
                lvl1 = st.find(qn('a:lvl1pPr'))
                if lvl1 is not None:
                    if lvl1.attrib.get('algn') and align == 'l':
                        align = lvl1.attrib['algn']
                    def_rpr = lvl1.find(qn('a:defRPr'))
                    if def_rpr is not None:
                        if size_pt is None and def_rpr.attrib.get('sz'):
                            size_pt = int(def_rpr.attrib['sz']) / 100.0
                        if not bold and def_rpr.attrib.get('b') in ('1', 'true'):
                            bold = True
                        if color is None:
                            sf = def_rpr.find(qn('a:solidFill'))
                            if sf is not None:
                                c, _ = _resolve_color_node(sf, palette, '')
                                if c:
                                    color = c
    return size_pt or 20.0, color or fallback_ink, bold, align, v_anchor, family


def _draw_ooxml_text(root, sp_el, x: float, y: float, w: float, h: float, slide,
                     palette: dict[str, str], fallback_ink: str) -> None:
    tx_body = sp_el.find(qn('p:txBody'))
    if tx_body is None:
        return
    def_size, def_color, def_bold, def_align, v_anchor, def_family = _inherited_text_defaults(
        slide, sp_el, palette, fallback_ink
    )
    rendered_lines: list[tuple[str, float, str, bool, str, str]] = []
    safe_w = max(40.0, w - 12.0)

    for p_el in tx_body.findall(qn('a:p')):
        ppr = p_el.find(qn('a:pPr'))
        algn = (ppr.attrib.get('algn') if ppr is not None and ppr.attrib.get('algn') else def_align)
        runs = p_el.findall(qn('a:r'))
        if not runs:
            continue
        p_text = ''.join((r.find(qn('a:t')).text or '') for r in runs if r.find(qn('a:t')) is not None)
        if not p_text.strip():
            rendered_lines.append(('', def_size * 0.55, def_color, False, algn, def_family))
            continue
        # Use first non-empty run's styling as paragraph style
        rpr = next((r.find(qn('a:rPr')) for r in runs if r.find(qn('a:rPr')) is not None), None)
        sz = def_size
        clr = def_color
        is_bold = def_bold
        fam = def_family
        if rpr is not None:
            if rpr.attrib.get('sz'):
                sz = int(rpr.attrib['sz']) / 100.0
            if rpr.attrib.get('b') in ('1', 'true'):
                is_bold = True
            elif rpr.attrib.get('b') in ('0', 'false'):
                is_bold = False
            sf = rpr.find(qn('a:solidFill'))
            if sf is not None:
                c, _ = _resolve_color_node(sf, palette, '')
                if c:
                    clr = c
            latin = rpr.find(qn('a:latin'))
            if latin is not None and latin.attrib.get('typeface'):
                tf_name = latin.attrib['typeface'].lower()
                if any(k in tf_name for k in ('serif', 'merriweather', 'playfair', 'georgia', 'garamond', 'song', 'times', 'alatsi')):
                    fam = 'Songti SC, SimSun, Georgia, serif'
        wrapped = _lines(p_text, safe_w, sz) or [p_text]
        for ln in wrapped:
            rendered_lines.append((ln, sz, clr, is_bold, algn, fam))

    if not rendered_lines:
        return

    # Auto-shrink slightly inside preview if wrapped text exceeds box height (mirrors PowerPoint normAutofit)
    total_h = sum(item[1] * 1.35 for item in rendered_lines)
    scale = 1.0
    if h > 24 and total_h > h * 1.05:
        scale = max(0.5, (h * 0.96) / total_h)
        total_h *= scale

    if v_anchor == 'ctr':
        cursor_y = y + max(0.0, (h - total_h) / 2.0)
    elif v_anchor == 'b':
        cursor_y = y + max(0.0, h - total_h)
    else:
        cursor_y = y + 4.0

    for text, sz, clr, is_bold, algn, fam in rendered_lines:
        eff_sz = sz * scale
        if not text:
            cursor_y += eff_sz
            continue
        if algn == 'ctr':
            tx, anchor = x + w / 2.0, 'middle'
        elif algn == 'r':
            tx, anchor = x + w - 4.0, 'end'
        else:
            tx, anchor = x + 4.0, 'start'
        row = svg_element(
            root, 'text', x=tx, y=cursor_y + eff_sz * 1.02, text_anchor=anchor,
            font_family=fam, font_size=eff_sz, font_weight=700 if is_bold else 400,
            fill=clr, style='white-space:pre',
        )
        row.text = text
        cursor_y += eff_sz * 1.35


def _draw_ooxml_element(root, el, part, slide, palette: dict[str, str], img_cache: dict[str, str],
                        fallback_ink: str, *, skip_placeholders: bool = False) -> None:
    """Recursively render arbitrary OOXML slide/layout/master element (pic, grpSp, sp, cxnSp)."""
    tag = el.tag.split('}')[-1]

    if tag == 'grpSp':
        grp_pr = el.find(qn('p:grpSpPr'))
        xfrm_el = grp_pr.find(qn('a:xfrm')) if grp_pr is not None else None
        xfrm = _parse_xfrm(xfrm_el)
        target = root
        if xfrm is not None:
            x, y, w, h, rot, flip_h, flip_v = xfrm
            ch_off = xfrm_el.find(qn('a:chOff'))
            ch_ext = xfrm_el.find(qn('a:chExt'))
            cx = int(ch_off.attrib.get('x', 0)) / EMU_PER_PT if ch_off is not None else 0.0
            cy = int(ch_off.attrib.get('y', 0)) / EMU_PER_PT if ch_off is not None else 0.0
            cw = int(ch_ext.attrib.get('cx', 0)) / EMU_PER_PT if ch_ext is not None else w
            ch = int(ch_ext.attrib.get('cy', 0)) / EMU_PER_PT if ch_ext is not None else h
            sx = (w / cw) if cw else 1.0
            sy = (h / ch) if ch else 1.0
            parts_t = [f'translate({x:.3f} {y:.3f})']
            if rot:
                parts_t.append(f'rotate({rot:.3f} {w/2:.3f} {h/2:.3f})')
            if flip_h or flip_v:
                parts_t.append(f'translate({w if flip_h else 0:.3f} {h if flip_v else 0:.3f}) scale({-1 if flip_h else 1} {-1 if flip_v else 1})')
            parts_t.append(f'scale({sx:.5f} {sy:.5f}) translate({-cx:.3f} {-cy:.3f})')
            target = svg_element(root, 'g', transform=' '.join(parts_t))
        for child in el:
            if child.tag.split('}')[-1] in ('sp', 'pic', 'grpSp', 'cxnSp'):
                _draw_ooxml_element(target, child, part, slide, palette, img_cache, fallback_ink,
                                    skip_placeholders=skip_placeholders)
        return

    if tag == 'pic':
        sp_pr = el.find(qn('p:spPr'))
        xfrm = _parse_xfrm(sp_pr.find(qn('a:xfrm')) if sp_pr is not None else None)
        blip = el.find('.//' + qn('a:blip'))
        rid = blip.attrib.get(qn('r:embed')) if blip is not None else None
        if xfrm is None or not rid or rid not in part.rels:
            return
        uri = _encode_image_uri(part.rels[rid].target_part.blob, img_cache)
        if not uri:
            return
        x, y, w, h, rot, flip_h, flip_v = xfrm
        layer = root
        if rot or flip_h or flip_v:
            t = [f'translate({x:.3f} {y:.3f})']
            if rot:
                t.append(f'rotate({rot:.3f} {w/2:.3f} {h/2:.3f})')
            if flip_h or flip_v:
                t.append(f'translate({w if flip_h else 0:.3f} {h if flip_v else 0:.3f}) scale({-1 if flip_h else 1} {-1 if flip_v else 1})')
            layer = svg_element(root, 'g', transform=' '.join(t))
            x, y = 0.0, 0.0
        svg_element(layer, 'image', x=x, y=y, width=w, height=h, href=uri, preserveAspectRatio='none')
        return

    if tag == 'cxnSp':
        sp_pr = el.find(qn('p:spPr'))
        xfrm = _parse_xfrm(sp_pr.find(qn('a:xfrm')) if sp_pr is not None else None)
        if xfrm is None:
            return
        x, y, w, h, _rot, flip_h, flip_v = xfrm
        _, _, stroke, stroke_op, stroke_w = _shape_fill_stroke(sp_pr, el, palette)
        if stroke == 'none':
            stroke = '#' + palette.get('dk1', '1A1D24')
        x1, x2 = (x + w, x) if flip_h else (x, x + w)
        y1, y2 = (y + h, y) if flip_v else (y, y + h)
        attrs = {'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2, 'stroke': stroke, 'stroke_width': stroke_w}
        if stroke_op < 0.999:
            attrs['stroke_opacity'] = stroke_op
        svg_element(root, 'line', **attrs)
        return

    if tag == 'sp':
        is_ph = el.find('.//' + qn('p:ph')) is not None
        if skip_placeholders and is_ph:
            return
        sp_pr = el.find(qn('p:spPr'))
        xfrm = _parse_xfrm(sp_pr.find(qn('a:xfrm')) if sp_pr is not None else None)
        if xfrm is None and is_ph:
            xfrm = _inherited_ph_xfrm(slide, el)
        if xfrm is None:
            return
        x, y, w, h, rot, flip_h, flip_v = xfrm
        fill, fill_op, stroke, stroke_op, stroke_w = _shape_fill_stroke(sp_pr, el, palette)

        # Draw vector geometry (custom paths or preset shapes)
        if fill != 'none' or stroke != 'none':
            t = [f'translate({x:.3f} {y:.3f})']
            if rot:
                t.append(f'rotate({rot:.3f} {w/2:.3f} {h/2:.3f})')
            if flip_h or flip_v:
                t.append(f'translate({w if flip_h else 0:.3f} {h if flip_v else 0:.3f}) scale({-1 if flip_h else 1} {-1 if flip_v else 1})')
            layer = svg_element(root, 'g', transform=' '.join(t))
            style = {'fill': fill, 'stroke': stroke, 'stroke_width': stroke_w, 'stroke_linejoin': 'round'}
            if fill_op < 0.999:
                style['fill_opacity'] = fill_op
            if stroke_op < 0.999:
                style['stroke_opacity'] = stroke_op

            cust = _cust_geom_paths(sp_pr, w, h) if sp_pr is not None else []
            if cust:
                for d_str, pw, ph in cust:
                    sx = (w / pw) if pw else 1.0
                    sy = (h / ph) if ph else 1.0
                    unit = svg_element(layer, 'g', transform=f'scale({sx:.6f} {sy:.6f})')
                    p_style = dict(style, vector_effect='non-scaling-stroke')
                    svg_element(unit, 'path', d=d_str, **p_style)
            else:
                prst_el = sp_pr.find(qn('a:prstGeom')) if sp_pr is not None else None
                prst = prst_el.attrib.get('prst', 'rect') if prst_el is not None else 'rect'
                if prst == 'ellipse':
                    svg_element(layer, 'ellipse', cx=w/2, cy=h/2, rx=w/2, ry=h/2, **style)
                elif prst == 'roundRect':
                    svg_element(layer, 'rect', width=w, height=h, rx=min(w, h) * 0.12, **style)
                elif prst in ('line', 'straightConnector1'):
                    svg_element(layer, 'line', x1=0, y1=0, x2=w, y2=h, stroke=stroke if stroke != 'none' else fill, stroke_width=stroke_w)
                elif prst == 'triangle':
                    svg_element(layer, 'polygon', points=f'{w/2:.2f},0 {w:.2f},{h:.2f} 0,{h:.2f}', **style)
                else:
                    svg_element(layer, 'rect', width=w, height=h, **style)

        # Draw text content (skip non-slide decorative placeholder prompts on master/layout)
        if not skip_placeholders:
            _draw_ooxml_text(root, el, x, y, w, h, slide, palette, fallback_ink)


def _custom_slide_svg(slide, title, palette: dict[str, str], fallback_bg: str, fallback_ink: str,
                      slide_w: float, slide_h: float, img_cache: dict[str, str]) -> str:
    root = Element('svg', {'xmlns': 'http://www.w3.org/2000/svg', 'viewBox': f'0 0 {slide_w:.0f} {slide_h:.0f}',
                           'role': 'img', 'aria-label': title})
    _draw_ooxml_bg(root, slide, palette, slide_w, slide_h, fallback_bg, img_cache)

    # Layer 1: Master decorative shapes (unless slide layout explicitly hides master shapes)
    show_master = slide.slide_layout._element.attrib.get('showMasterSp', '1') != '0'
    if show_master:
        for child in slide.slide_layout.slide_master.shapes._spTree:
            if child.tag.split('}')[-1] in ('sp', 'pic', 'grpSp', 'cxnSp'):
                _draw_ooxml_element(root, child, slide.slide_layout.slide_master.part, slide, palette, img_cache,
                                    fallback_ink, skip_placeholders=True)

    # Layer 2: Layout decorative shapes (e.g., Antonio's 4-color bar, Knight's 70 education doodles!)
    for child in slide.slide_layout.shapes._spTree:
        if child.tag.split('}')[-1] in ('sp', 'pic', 'grpSp', 'cxnSp'):
            _draw_ooxml_element(root, child, slide.slide_layout.part, slide, palette, img_cache,
                                fallback_ink, skip_placeholders=True)

    # Layer 3: Slide shapes (user text + cloned Canva artwork/images/lines)
    for child in slide.shapes._spTree:
        if child.tag.split('}')[-1] in ('sp', 'pic', 'grpSp', 'cxnSp'):
            _draw_ooxml_element(root, child, slide.part, slide, palette, img_cache,
                                fallback_ink, skip_placeholders=False)

    return tostring(root, encoding='unicode')


def slide_svg(slide, theme, title, *, fallback_bg='#FFFFFF', fallback_ink='#1A1D24',
              slide_w=960, slide_h=540, palette=None, img_cache=None):
    if theme is None:
        return _custom_slide_svg(
            slide, title, palette or extract_master_palette(slide.part.package.presentation_part.presentation) if hasattr(slide.part, 'package') else {},
            fallback_bg, fallback_ink, slide_w, slide_h, img_cache if img_cache is not None else {},
        )
    root = Element('svg', {'xmlns': 'http://www.w3.org/2000/svg', 'viewBox': f'0 0 {slide_w:.0f} {slide_h:.0f}',
                           'role': 'img', 'aria-label': title})
    try:
        bg_fill = rgb(slide.background.fill.fore_color, fallback_bg) if slide.background.fill.type == MSO_FILL.SOLID else fallback_bg
    except Exception:
        bg_fill = fallback_bg
    svg_element(root, 'rect', width=slide_w, height=slide_h, fill=bg_fill)
    art = {layout.art for layout in (theme.cover, *theme.panels, theme.ending)} if theme is not None else set()
    for shape in slide.shapes:
        draw_shape(root, shape, art, fallback_ink=fallback_ink)
    return tostring(root, encoding='unicode')


def draw_shape(root, shape, art, *, fallback_ink='#1A1D24'):
    kind = shape.shape_type
    if kind == MSO_SHAPE_TYPE.GROUP:
        for member in shape.shapes:
            draw_shape(root, member, art, fallback_ink=fallback_ink)
        return
    if shape.left is None or shape.top is None or shape.width is None or shape.height is None:
        return
    x, y, width, height = (shape.left.pt, shape.top.pt, shape.width.pt, shape.height.pt)
    if kind == MSO_SHAPE_TYPE.PICTURE and shape.name in art:
        svg_element(root, 'image', x=x, y=y, width=width, height=height,
                    href='/zhiframe/static/ppt/' + shape.name + '.jpg?v=6')
    elif kind == MSO_SHAPE_TYPE.LINE:
        svg_element(root, 'line', x1=shape.begin_x.pt, y1=shape.begin_y.pt,
                    x2=shape.end_x.pt, y2=shape.end_y.pt, stroke=rgb(shape.line.color),
                    stroke_width=shape.line.width.pt or .8)
    elif kind in (MSO_SHAPE_TYPE.TEXT_BOX, MSO_SHAPE_TYPE.PLACEHOLDER) and shape.has_text_frame:
        draw_text(root, shape, x, y, width, fallback_ink=fallback_ink)
    elif kind == MSO_SHAPE_TYPE.AUTO_SHAPE:
        draw_icon_part(root, shape, x, y, width, height)


def draw_text(root, shape, x, y, width, *, fallback_ink='#1A1D24'):
    cursor_y = y
    for paragraph in shape.text_frame.paragraphs:
        centered = paragraph.alignment == PP_ALIGN.CENTER
        right_aligned = paragraph.alignment == PP_ALIGN.RIGHT
        runs = list(paragraph.runs)
        if not runs and paragraph.text:
            size = (paragraph.font.size.pt if paragraph.font.size else 20)
            row = svg_element(root, 'text', x=x + width / 2 if centered else x,
                              y=cursor_y + size * 1.03, text_anchor='middle' if centered else 'start',
                              font_family='Microsoft YaHei, PingFang SC, system-ui, sans-serif',
                              font_size=size, font_weight=400, fill=fallback_ink, style='white-space:pre')
            row.text = paragraph.text
            cursor_y += size * 1.4
            continue
        for i, run in enumerate(runs):
            font = run.font
            size = font.size.pt if font.size else 20
            family = ('SimSun, Songti SC, serif' if font.name == 'SimSun'
                      else 'Georgia, serif' if font.name == 'Georgia'
                      else 'Microsoft YaHei, PingFang SC, system-ui, sans-serif')
            tx = x + width / 2 if centered else (x + width if right_aligned else x)
            anchor = 'middle' if centered else ('end' if right_aligned else 'start')
            fill = rgb(font.color, fallback_ink) if font.color is not None else fallback_ink
            row = svg_element(root, 'text', x=tx,
                              y=cursor_y + size * 1.03 + i * size * 1.4, text_anchor=anchor,
                              font_family=family, font_size=size, font_weight=700 if font.bold else 400,
                              fill=fill, style='white-space:pre')
            row.text = run.text
        if runs:
            last_size = runs[-1].font.size.pt if runs[-1].font.size else 20
            cursor_y += len(runs) * last_size * 1.4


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
        adj = shape.adjustments[0] if (preset == 'ROUNDED_RECTANGLE' and len(shape.adjustments)) else 0.19
        svg_element(layer, 'rect', width=width, height=height,
                    rx=min(width, height) * adj if preset == 'ROUNDED_RECTANGLE' else 0, **style)
    elif preset == 'GEAR_6' or preset in PATHS:
        unit = svg_element(layer, 'g', transform=f'scale({width/100:.4f} {height/100:.4f})')
        if preset == 'GEAR_6':
            svg_element(unit, 'polygon', points=GEAR_POINTS, **style)
        else:
            svg_element(unit, 'path', d=PATHS[preset], **style)
