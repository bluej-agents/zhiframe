"""Local user-uploaded .pptx master template storage and style-preserving composition."""
from __future__ import annotations

from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path, PureWindowsPath
import re
import tempfile
from uuid import uuid4
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Pt

from .errors import ProductError
from .presentation import FONT, _lines, _pages, _text, _apply_footer, save_deck
from .presentation_script import PENDING_EVIDENCE, add_script
from .storage import now

MAX_TEMPLATE_BYTES = 32 * 1024 * 1024
MAX_TEMPLATE_UNCOMPRESSED = 128 * 1024 * 1024
MAX_TEMPLATE_ENTRIES = 4_000
MAX_CUSTOM_TEMPLATES = 20

DRAWINGML_NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
UTILITY_SLIDE_PATTERNS = (
    "instructions for use",
    "credits",
    "this presentation template",
    "editable icons",
    "don't forget to delete",
    "fonts used",
    "free for everyone",
    "slidescarnival.com/extra",
    "contact us",
    "anywhere st",
    "meet the team",
)


def _validate_pptx_bytes(filename: str, content: bytes) -> str:
    if not isinstance(filename, str) or not filename.strip() or "\x00" in filename:
        raise ProductError("模板文件名无效。", code="invalid_template_filename", status=422)
    basename = PureWindowsPath(filename.replace("\\", "/").strip()).name
    if not basename.lower().endswith(".pptx"):
        raise ProductError("请上传标准的 PowerPoint 模板文件（.pptx）。", code="unsupported_template", status=415)
    if not content:
        raise ProductError("模板文件为空，请重新选择。", code="empty_template", status=422)
    if len(content) > MAX_TEMPLATE_BYTES:
        raise ProductError("PPTX 模板超过 32 MiB，请精简后再上传。", code="template_too_large", status=413)
    if not content.startswith(b"PK\x03\x04"):
        raise ProductError("文件内容不是有效的 .pptx 格式。", code="invalid_template", status=422)
    try:
        with ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_TEMPLATE_ENTRIES:
                raise ProductError("PPTX 模板内部条目过多，无法安全读取。", code="invalid_template", status=422)
            if any(entry.flag_bits & 1 for entry in entries):
                raise ProductError("暂不支持加密或受密码保护的 PPTX 模板。", code="encrypted_template", status=422)
            if sum(entry.file_size for entry in entries) > MAX_TEMPLATE_UNCOMPRESSED:
                raise ProductError("PPTX 模板解压后过大（超过 128 MiB）。", code="template_too_large", status=413)
            names = {entry.filename for entry in entries}
            if not {"[Content_Types].xml", "ppt/presentation.xml"}.issubset(names):
                raise ProductError("这不是有效的 PowerPoint (.pptx) 模板文件。", code="invalid_template", status=422)
    except ProductError:
        raise
    except (BadZipFile, OSError, ValueError):
        raise ProductError("无法读取该 PPTX 模板，文件可能已损坏。", code="invalid_template", status=422) from None
    return basename


def extract_master_palette(deck: Presentation) -> dict[str, str]:
    """Read the active theme color scheme actually linked to slide_master (not blindly theme1.xml)."""
    palette = {
        "dk1": "1A1D24", "lt1": "FFFFFF", "dk2": "244E40", "lt2": "F3F4F6",
        "accent1": "244E40", "accent2": "AD4228", "accent3": "E69F00",
        "accent4": "0072B2", "accent5": "56B4E9", "accent6": "009E73",
    }
    try:
        master = deck.slide_master
        theme_part = None
        for rel in master.part.rels.values():
            if rel.reltype == RT.THEME:
                theme_part = rel.target_part
                break
        if theme_part is not None:
            root = ET.fromstring(theme_part.blob)
            scheme = root.find(".//a:clrScheme", DRAWINGML_NS)
            if scheme is not None:
                for child in scheme:
                    key = child.tag.split("}")[-1]
                    srgb = child.find("a:srgbClr", DRAWINGML_NS)
                    sys_clr = child.find("a:sysClr", DRAWINGML_NS)
                    val = (srgb.attrib.get("val") if srgb is not None else None) or (
                        sys_clr.attrib.get("lastClr") if sys_clr is not None else None
                    )
                    if val and re.fullmatch(r"[0-9A-Fa-f]{6}", val):
                        palette[key] = val.upper()
        clr_map = master._element.find(qn("p:clrMap"))
        if clr_map is not None:
            for alias in ("bg1", "bg2", "tx1", "tx2"):
                mapped = clr_map.attrib.get(alias)
                if mapped and mapped in palette:
                    palette[alias] = palette[mapped]
    except Exception:
        pass
    palette.setdefault("bg1", palette["lt1"])
    palette.setdefault("bg2", palette["lt2"])
    palette.setdefault("tx1", palette["dk1"])
    palette.setdefault("tx2", palette["dk2"])
    return palette


def extract_theme_palette(content: bytes) -> dict[str, str]:
    """Extract active theme palette from raw .pptx bytes."""
    try:
        return extract_master_palette(Presentation(BytesIO(content)))
    except Exception:
        return {"dk1": "1A1D24", "lt1": "FFFFFF", "accent1": "244E40", "accent2": "AD4228"}


def _is_dark(hex_color: str) -> bool:
    try:
        r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
        return (0.299 * r + 0.587 * g + 0.114 * b) < 128
    except Exception:
        return False


def inspect_pptx_template(filename: str, content: bytes) -> dict:
    basename = _validate_pptx_bytes(filename, content)
    try:
        deck = Presentation(BytesIO(content))
    except Exception:
        raise ProductError("无法解析该 PPTX 模板结构，请确认文件可用 PowerPoint 打开。", code="invalid_template", status=422) from None
    palette = extract_master_palette(deck)
    stem = Path(basename).stem.strip()[:48] or "自定义模板"
    return {
        "name": stem,
        "filename": basename,
        "layout_count": len(deck.slide_layouts),
        "sample_slides": len(deck.slides),
        "palette": palette,
    }


class CustomTemplateStore:
    """Stores user-uploaded .pptx master templates locally under data_dir."""

    def __init__(self, data_dir: Path):
        self.root = Path(data_dir) / "custom-templates"
        self.index_path = self.root / "index.json"

    def _read_index(self) -> list[dict]:
        if not self.index_path.is_file():
            return []
        try:
            items = json.loads(self.index_path.read_text(encoding="utf-8"))
            return [item for item in items if (self.root / f"{item['id']}.pptx").is_file()]
        except Exception:
            return []

    def _write_index(self, items: list[dict]) -> None:
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, tmp = tempfile.mkstemp(prefix=".tpl-", dir=self.root)
        try:
            Path(tmp).write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
            Path(tmp).replace(self.index_path)
        finally:
            try:
                os.close(fd)
            except OSError:
                pass
            Path(tmp).unlink(missing_ok=True)

    def list(self) -> list[dict]:
        return self._read_index()

    def add(self, filename: str, content: bytes) -> dict:
        meta = inspect_pptx_template(filename, content)
        items = self._read_index()
        if len(items) >= MAX_CUSTOM_TEMPLATES:
            raise ProductError(f"最多保存 {MAX_CUSTOM_TEMPLATES} 套自定义模板，请先删除不需要的模板。", code="too_many_templates", status=422)
        template_id = uuid4().hex[:16]
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        (self.root / f"{template_id}.pptx").write_bytes(content)
        record = {"id": template_id, **meta, "created_at": now()}
        items.insert(0, record)
        self._write_index(items)
        return record

    def get(self, template_id: str) -> tuple[dict, bytes]:
        if not re.fullmatch(r"[a-f0-9]{16}", template_id or ""):
            raise ProductError("找不到该自定义模板。", code="template_not_found", status=404)
        for item in self._read_index():
            if item["id"] == template_id:
                file_path = self.root / f"{template_id}.pptx"
                if file_path.is_file():
                    return item, file_path.read_bytes()
        raise ProductError("找不到该自定义模板，可能已被删除。", code="template_not_found", status=404)

    def delete(self, template_id: str) -> None:
        items = self._read_index()
        remaining = [item for item in items if item["id"] != template_id]
        if len(remaining) == len(items):
            raise ProductError("找不到该自定义模板。", code="template_not_found", status=404)
        (self.root / f"{template_id}.pptx").unlink(missing_ok=True)
        self._write_index(remaining)


def _drop_slides_by_count(deck: Presentation, count: int) -> None:
    """Remove the first `count` starter slides safely while keeping cloned/new slides intact."""
    sld_id_lst = deck.slides._sldIdLst
    for sld_id in list(sld_id_lst)[:count]:
        r_id = sld_id.rId
        deck.part.drop_rel(r_id)
        sld_id_lst.remove(sld_id)


def _layout_ph_types(layout) -> set:
    return {ph.placeholder_format.type for ph in layout.placeholders}


def _has_real_layout_placeholders(deck: Presentation) -> bool:
    """True for Master/Layout-based decks (SlidesCarnival Antonio/Knight, Office); False for Canva BLANK decks."""
    # Many Canva exports bundle leftover unused PowerPoint layouts even though every actual
    # starter slide uses a BLANK layout with 0 title/body placeholders. Inspect starter slides first!
    slides = list(deck.slides)
    if len(slides) >= 2:
        content_ph_types = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT}
        ph_slides = sum(
            1 for s in slides
            if any(ph.placeholder_format.type in content_ph_types for ph in s.placeholders)
        )
        if ph_slides / len(slides) < 0.30:
            return False

    has_title = False
    has_body = False
    for lay in deck.slide_layouts:
        types = _layout_ph_types(lay)
        if PP_PLACEHOLDER.TITLE in types or PP_PLACEHOLDER.CENTER_TITLE in types:
            has_title = True
        if PP_PLACEHOLDER.BODY in types or PP_PLACEHOLDER.OBJECT in types:
            has_body = True
    return has_title and has_body


def _pick_layout(deck: Presentation, kind: str):
    """Select the exact cover / content / quote layout, honoring starter slide 0's real cover layout."""
    layouts = list(deck.slide_layouts)
    if not layouts:
        raise ProductError("该 PPTX 模板没有可用的幻灯片版式。", code="invalid_template", status=422)

    if kind == "cover":
        # Honor Slide 0's actual layout if it carries a real title placeholder (e.g. Knight & Antonio TITLE!).
        if len(deck.slides) > 0:
            s0_lay = deck.slides[0].slide_layout
            s0_types = _layout_ph_types(s0_lay)
            if PP_PLACEHOLDER.CENTER_TITLE in s0_types or PP_PLACEHOLDER.TITLE in s0_types:
                return s0_lay
        for lay in layouts:
            types = _layout_ph_types(lay)
            if (PP_PLACEHOLDER.CENTER_TITLE in types or PP_PLACEHOLDER.TITLE in types) and PP_PLACEHOLDER.SUBTITLE in types:
                return lay
        for lay in layouts:
            types = _layout_ph_types(lay)
            if PP_PLACEHOLDER.CENTER_TITLE in types or PP_PLACEHOLDER.TITLE in types:
                return lay
        return layouts[0]

    if kind == "quote":
        for lay in layouts:
            name = (lay.name or "").lower()
            types = _layout_ph_types(lay)
            if (PP_PLACEHOLDER.BODY in types and PP_PLACEHOLDER.TITLE not in types
                    and PP_PLACEHOLDER.CENTER_TITLE not in types
                    and ("1_1" in name or "quote" in name or "caption" in name)):
                return lay
        return None

    # Content layout: prefer single-body TITLE_AND_BODY (avoid 2- or 3-column layouts when possible)
    single_body = []
    multi_body = []
    for lay in layouts:
        types = _layout_ph_types(lay)
        if PP_PLACEHOLDER.TITLE in types and (PP_PLACEHOLDER.BODY in types or PP_PLACEHOLDER.OBJECT in types):
            body_count = sum(1 for ph in lay.placeholders if ph.placeholder_format.type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT))
            (single_body if body_count == 1 else multi_body).append(lay)
    if single_body:
        return single_body[0]
    if multi_body:
        return multi_body[0]
    for lay in layouts:
        if PP_PLACEHOLDER.TITLE in _layout_ph_types(lay):
            return lay
    return layouts[min(1, len(layouts) - 1)]


def _set_text_preserve_style(shape, text: str, *, scale_shrink: float | None = None,
                             sample_rpr=None, sample_ppr=None) -> None:
    """Replace text inside a placeholder or text box WITHOUT destroying font/color/size/alignment."""
    tf = shape.text_frame
    tf.word_wrap = True
    tx_body = tf._txBody

    # Ensure PowerPoint enables shrink-to-fit rather than clipping when Chinese text is denser.
    body_pr = tx_body.find(qn("a:bodyPr"))
    if body_pr is not None:
        for tag in ("a:noAutofit", "a:spAutoFit"):
            el = body_pr.find(qn(tag))
            if el is not None:
                body_pr.remove(el)
        if body_pr.find(qn("a:normAutofit")) is None:
            etree.SubElement(body_pr, qn("a:normAutofit"))

    existing_ps = tx_body.findall(qn("a:p"))
    proto_ppr = deepcopy(sample_ppr) if sample_ppr is not None else None
    proto_rpr = deepcopy(sample_rpr) if sample_rpr is not None else None

    for p_el in existing_ps:
        if proto_ppr is None:
            ppr = p_el.find(qn("a:pPr"))
            if ppr is not None:
                proto_ppr = deepcopy(ppr)
        if proto_rpr is None:
            for r_el in p_el.findall(qn("a:r")):
                rpr = r_el.find(qn("a:rPr"))
                if rpr is not None and (rpr.attrib or len(rpr)):
                    proto_rpr = deepcopy(rpr)
                    break
            if proto_rpr is None:
                end_rpr = p_el.find(qn("a:endParaRPr"))
                if end_rpr is not None and (end_rpr.attrib or len(end_rpr)):
                    proto_rpr = deepcopy(end_rpr)
                    proto_rpr.tag = qn("a:rPr")
        if proto_ppr is not None and proto_rpr is not None:
            break

    if scale_shrink is not None and proto_rpr is not None and "sz" in proto_rpr.attrib:
        try:
            old_sz = int(proto_rpr.attrib["sz"])
            new_sz = max(1200, int(old_sz * scale_shrink))
            proto_rpr.attrib["sz"] = str(new_sz)
        except ValueError:
            pass

    # Remove old <a:p> elements while keeping <a:bodyPr> and <a:lstStyle> untouched!
    for p_el in existing_ps:
        tx_body.remove(p_el)

    lines = [ln for ln in text.split("\n")] or [""]
    for line in lines:
        p_el = etree.SubElement(tx_body, qn("a:p"))
        if proto_ppr is not None:
            p_el.append(deepcopy(proto_ppr))
        r_el = etree.SubElement(p_el, qn("a:r"))
        if proto_rpr is not None:
            rpr = deepcopy(proto_rpr)
            r_el.append(rpr)
        t_el = etree.SubElement(r_el, qn("a:t"))
        t_el.text = line


def _capture_sample_styles(deck: Presentation) -> dict[tuple[str, int], tuple]:
    """Capture actual run/paragraph XML styles from starter slides keyed by (layout_name, ph_idx)."""
    styles: dict[tuple[str, int], tuple] = {}
    for slide in deck.slides:
        lname = slide.slide_layout.name or ""
        for shape in slide.placeholders:
            if not shape.has_text_frame:
                continue
            key = (lname, shape.placeholder_format.idx)
            if key in styles:
                continue
            tx = shape.text_frame._txBody
            ppr = None
            rpr = None
            for p_el in tx.findall(qn("a:p")):
                if ppr is None:
                    found_p = p_el.find(qn("a:pPr"))
                    if found_p is not None:
                        ppr = deepcopy(found_p)
                if rpr is None:
                    for r_el in p_el.findall(qn("a:r")):
                        found_r = r_el.find(qn("a:rPr"))
                        if found_r is not None and (
                            any(k != "lang" for k in found_r.attrib) or len(found_r)
                        ):
                            rpr = deepcopy(found_r)
                            break
                if ppr is not None and rpr is not None:
                    break
            if ppr is not None or rpr is not None:
                styles[key] = (rpr, ppr)
    return styles


def _fill_placeholder(slide, ph_types: tuple, text: str, sample_styles: dict | None = None) -> bool:
    lname = slide.slide_layout.name or ""
    for shape in slide.placeholders:
        if shape.placeholder_format.type in ph_types and shape.has_text_frame:
            rpr, ppr = (sample_styles or {}).get((lname, shape.placeholder_format.idx), (None, None))
            _set_text_preserve_style(shape, text, sample_rpr=rpr, sample_ppr=ppr)
            return True
    return False


def _remove_empty_content_placeholders(slide) -> None:
    """Remove unused content placeholders while preserving decorative slide-number/footer/date slots."""
    keep_types = {PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.DATE}
    for shape in list(slide.placeholders):
        if shape.placeholder_format.type in keep_types:
            continue
        if shape.has_text_frame and not shape.text_frame.text.strip():
            sp = shape._element
            sp.getparent().remove(sp)


# -----------------------------------------------------------------------------
# Canva / Slide-Driven Template Cloning Engine (preserves ALL images & shapes!)
# -----------------------------------------------------------------------------
def _clone_slide(deck: Presentation, src_slide):
    """Deep-clone a real starter slide inside `deck`, preserving bg, shapes, and image rels."""
    new_slide = deck.slides.add_slide(src_slide.slide_layout)

    # Clear any auto-generated placeholder nodes on new_slide before copying exact source spTree.
    dst_sp_tree = new_slide.shapes._spTree
    for child in list(dst_sp_tree):
        tag = child.tag.split("}")[-1]
        if tag not in ("nvGrpSpPr", "grpSpPr"):
            dst_sp_tree.remove(child)

    # Remap all non-notes, non-layout relationships (images, media, charts, external links).
    rid_map: dict[str, str] = {}
    for rel in src_slide.part.rels.values():
        if rel.reltype in (RT.SLIDE_LAYOUT, RT.NOTES_SLIDE):
            continue
        if rel.is_external:
            new_rid = new_slide.part.rels.get_or_add_ext_rel(rel.reltype, rel.target_ref)
        else:
            new_rid = new_slide.part.relate_to(rel.target_part, rel.reltype)
        rid_map[rel.rId] = new_rid

    def remap_rids(elem) -> None:
        for node in elem.iter():
            for attr_key in list(node.attrib):
                if attr_key.endswith("}embed") or attr_key.endswith("}link") or attr_key.endswith("}id"):
                    old_val = node.attrib[attr_key]
                    if old_val in rid_map:
                        node.attrib[attr_key] = rid_map[old_val]

    # Copy explicit slide-level background (<p:bg>) if present.
    src_bg = src_slide._element.cSld.find(qn("p:bg"))
    dst_bg = new_slide._element.cSld.find(qn("p:bg"))
    if dst_bg is not None:
        new_slide._element.cSld.remove(dst_bg)
    if src_bg is not None:
        bg_copy = deepcopy(src_bg)
        remap_rids(bg_copy)
        new_slide._element.cSld.insert(0, bg_copy)

    # Copy all visual shapes in exact Z-order.
    for child in src_slide.shapes._spTree:
        tag = child.tag.split("}")[-1]
        if tag in ("nvGrpSpPr", "grpSpPr"):
            continue
        el_copy = deepcopy(child)
        remap_rids(el_copy)
        dst_sp_tree.append(el_copy)

    return new_slide


def _shape_font_size_pt(shape) -> float:
    """Return the largest explicit run font size in points on a text shape."""
    best = 0.0
    if not shape.has_text_frame:
        return best
    for p in shape.text_frame.paragraphs:
        for r in p.runs:
            if r.font.size is not None:
                best = max(best, r.font.size.pt)
    return best


def _slide_text_boxes(slide) -> list:
    """Return visible top-level text shapes on a slide (excluding pure slide-number tokens)."""
    boxes = []
    for sh in slide.shapes:
        if sh.has_text_frame and sh.shape_type in (MSO_SHAPE_TYPE.TEXT_BOX, MSO_SHAPE_TYPE.PLACEHOLDER, MSO_SHAPE_TYPE.AUTO_SHAPE):
            txt = sh.text_frame.text.strip()
            if not txt or txt in ("‹#›", "#"):
                continue
            boxes.append(sh)
    return boxes


def _is_utility_slide(slide) -> bool:
    joined = " ".join(sh.text_frame.text.strip().lower() for sh in slide.shapes if sh.has_text_frame)
    return any(pat in joined for pat in UTILITY_SLIDE_PATTERNS)


def _pick_slide_prototypes(deck: Presentation) -> tuple[object, list]:
    """Choose cover + spacious, readable content slide prototypes from a Canva / slide-based template."""
    slides = list(deck.slides)
    cover_proto = slides[0]
    sw, sh = deck.slide_width.pt, deck.slide_height.pt
    slide_area = max(1.0, sw * sh)
    candidates = []
    for s in slides[1:]:
        if _is_utility_slide(s):
            continue
        tboxes = _slide_text_boxes(s)
        if len(tboxes) < 2:
            continue
        title_box = max(tboxes, key=lambda b: (_shape_font_size_pt(b), b.width.pt * b.height.pt))
        others = [b for b in tboxes if b is not title_box]
        body_box = max(others, key=lambda b: b.width.pt * b.height.pt)
        bw_ratio = body_box.width.pt / sw
        bh_ratio = body_box.height.pt / sh
        body_area = (body_box.width.pt * body_box.height.pt) / slide_area
        orig_body_chars = len(body_box.text_frame.text.strip())
        # Skip chapter dividers / badge slides whose secondary box is a tiny label ("chapter one").
        if bw_ratio < 0.22 or bh_ratio < 0.14 or orig_body_chars < 30:
            continue
        score = body_area * 40.0
        if len(tboxes) == 2:
            score += 6.0
        elif len(tboxes) <= 4:
            score += 3.0
        if orig_body_chars >= 120:
            score += 3.0
        candidates.append((score, s))
    candidates.sort(key=lambda item: item[0], reverse=True)
    chosen = [s for _, s in candidates[:4]]
    if not chosen:
        # Fallback if a deck has only 1-box or minimal slides
        fallback = [s for s in slides[1:] if not _is_utility_slide(s) and _slide_text_boxes(s)]
        chosen = fallback[:2] or [cover_proto]
    return cover_proto, chosen


def _compute_fit_shrink(box, text: str, orig_pt: float) -> float | None:
    """Compute gentle shrink factor ONLY when `text` would actually overflow `box` height."""
    if orig_pt <= 12 or not text.strip():
        return None
    w = max(40.0, box.width.pt - 10.0)
    h = max(24.0, box.height.pt - 6.0)
    lines = _lines(text, w, orig_pt)
    needed = len(lines) * orig_pt * 1.35
    if needed <= h:
        return None
    return max(0.45, min(0.95, (h / needed) ** 0.65))


def _populate_cloned_slide(slide, title: str, body: str, *, subtitle_fallback: str = "") -> None:
    """Replace title + body text in-place on a cloned Canva slide while keeping ALL visuals & fonts."""
    tboxes = _slide_text_boxes(slide)
    if not tboxes:
        return
    title_box = max(tboxes, key=lambda b: (_shape_font_size_pt(b), b.width.pt * b.height.pt))
    title_shrink = _compute_fit_shrink(title_box, title, _shape_font_size_pt(title_box) or 36.0)
    _set_text_preserve_style(title_box, title, scale_shrink=title_shrink)

    remaining = [b for b in tboxes if b is not title_box]
    body_box = None
    if remaining and body:
        body_box = max(remaining, key=lambda b: b.width.pt * b.height.pt)
        body_shrink = _compute_fit_shrink(body_box, body, _shape_font_size_pt(body_box) or 20.0)
        _set_text_preserve_style(body_box, body, scale_shrink=body_shrink)

    for extra in remaining:
        if extra is body_box:
            continue
        if subtitle_fallback and extra.shape_type == MSO_SHAPE_TYPE.TEXT_BOX:
            _set_text_preserve_style(extra, subtitle_fallback)
            subtitle_fallback = ""
        else:
            _set_text_preserve_style(extra, "")


def _compose_slide_cloned(
    deck: Presentation,
    draft,
    locations: dict[str, str],
    script_directions,
    *,
    sources_by_page=None,
    is_draft: bool = False,
    footer_text: str = "",
):
    """Compose by cloning real starter slides — preserves 100% of Canva/graphic template artwork."""
    original_count = len(deck.slides)
    cover_proto, content_protos = _pick_slide_prototypes(deck)

    # 1. Cover slide cloned from real cover
    cover = _clone_slide(deck, cover_proto)
    cover_title = draft.title + ("\n（PPT 初稿）" if is_draft else "")
    _populate_cloned_slide(cover, cover_title, draft.summary[:90], subtitle_fallback="知象")
    cover.notes_slide.notes_text_frame.text = draft.summary

    # 2. Agenda slide(s)
    agenda_lines = [f"{i:02d}  {s.title}" for i, s in enumerate(draft.sections, 1)]
    for chunk in _pages(agenda_lines, 8):
        slide = _clone_slide(deck, content_protos[0])
        _populate_cloned_slide(slide, "内容目录", "\n".join(chunk))
        slide.notes_slide.notes_text_frame.text = "\n".join(chunk)

    # 3. Section slides cycling through clean visual prototypes from the user's deck
    groups = []
    for index, section in enumerate(draft.sections, 1):
        start_idx = len(deck.slides) - original_count
        quote = section.evidence[0] if section.evidence else None
        location = locations[quote.unit_id] if quote is not None else None
        sources = [f"{locations[e.unit_id]}  {e.quote}" for e in section.evidence]
        loc_line = f"原文依据：{location}" if location else PENDING_EVIDENCE
        proto = content_protos[index % len(content_protos)]

        chunks = _pages(_lines(section.body, 520, 20), 7) or [[section.body]]
        for part, chunk in enumerate(chunks, 1):
            slide = _clone_slide(deck, proto)
            heading = f"{index:02d}  {section.title}" + (f" ({part}/{len(chunks)})" if len(chunks) > 1 else "")
            body_text = "\n".join(chunk) + "\n\n" + loc_line
            _populate_cloned_slide(slide, heading, body_text)
            cue = section.body if len(chunks) == 1 else "\n".join(chunk)
            slide.notes_slide.notes_text_frame.text = f"{section.title}\n{cue}\n\n原文依据\n" + "\n".join(sources)
        groups.append((start_idx, len(deck.slides) - original_count))

    # 4. Appendix slide(s)
    appendix = len(deck.slides) - original_count
    ref_lines = []
    for index, section in enumerate(draft.sections, 1):
        for ev in section.evidence:
            ref_lines.append(f"重点 {index:02d}（{locations[ev.unit_id]}）：{ev.quote}")
    for chunk in _pages(ref_lines, 7):
        slide = _clone_slide(deck, content_protos[0])
        _populate_cloned_slide(slide, "原文依据", "\n".join(chunk))

    # Drop starter slides now that all cloned slides own independent copies & relationships.
    _drop_slides_by_count(deck, original_count)

    if footer_text:
        from .presentation import THEMES
        _apply_footer(deck, THEMES["swiss"], footer_text)

    pages = add_script(
        deck, draft, script_directions, groups, appendix, locations,
        sources_by_page=sources_by_page,
    ) if script_directions is not None else []
    if pages:
        slide_to_section = {}
        for idx, (start, end) in enumerate(groups, 1):
            for s in range(start, end):
                slide_to_section[s] = idx
        for s_idx, page in enumerate(pages):
            page["section_index"] = slide_to_section.get(s_idx)
            page["layout_override"] = None
    return deck, pages


def compose_custom_presentation(
    template_bytes: bytes,
    palette: dict[str, str],
    draft,
    locations: dict[str, str],
    script_directions,
    *,
    sources_by_page=None,
    is_draft: bool = False,
    footer_text: str = "",
):
    """Build a native editable PPTX directly on top of a user-uploaded .pptx template."""
    deck = Presentation(BytesIO(template_bytes))
    live_palette = extract_master_palette(deck)
    merged_palette = {**palette, **live_palette}

    # Canva / graphic templates store all design artwork on starter slides with BLANK layouts.
    if not _has_real_layout_placeholders(deck) and len(deck.slides) > 0:
        return _compose_slide_cloned(
            deck, draft, locations, script_directions,
            sources_by_page=sources_by_page, is_draft=is_draft, footer_text=footer_text,
        )

    # Master/Layout-driven templates (SlidesCarnival Antonio/Knight, Office/WPS corporate decks).
    sample_styles = _capture_sample_styles(deck)
    cover_layout = _pick_layout(deck, "cover")
    content_layout = _pick_layout(deck, "content")
    quote_layout = _pick_layout(deck, "quote")

    _drop_slides_by_count(deck, len(deck.slides))

    width_pt = deck.slide_width.pt
    height_pt = deck.slide_height.pt
    scale = width_pt / 960.0
    dk = merged_palette.get("tx1") or merged_palette.get("dk1", "1A1D24")
    lt = merged_palette.get("bg1") or merged_palette.get("lt1", "FFFFFF")
    bg_dark = False
    try:
        bg_fill = deck.slide_master.background.fill
        if bg_fill.type is not None and bg_fill.fore_color and bg_fill.fore_color.rgb:
            bg_dark = _is_dark(str(bg_fill.fore_color.rgb))
    except Exception:
        pass
    ink = lt if bg_dark else dk
    muted = "C5CEDE" if bg_dark else "5C6675"

    # 1. Cover slide (uses starter cover layout, preserving 100% of master bars/doodles/backgrounds!)
    cover = deck.slides.add_slide(cover_layout)
    cover_title = draft.title + ("\n（PPT 初稿 · 内容待确认）" if is_draft else "")
    has_title = _fill_placeholder(cover, (PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.TITLE), cover_title, sample_styles)
    has_sub = _fill_placeholder(cover, (PP_PLACEHOLDER.SUBTITLE, PP_PLACEHOLDER.BODY), draft.summary, sample_styles)
    if not has_title:
        sz = max(24, int(40 * scale))
        _text(cover, "Title", _lines(draft.title, width_pt * 0.78, sz), width_pt * 0.1, height_pt * 0.28, width_pt * 0.8, sz, ink, True, FONT)
    # Only inject a fallback subtitle box if the cover layout had NO title placeholder at all;
    # clean title-only covers like Antonio & Knight intentionally showcase just the bold title!
    if not has_title and not has_sub:
        sz = max(14, int(20 * scale))
        _text(cover, "Overview", _lines(draft.summary, width_pt * 0.78, sz), width_pt * 0.1, height_pt * 0.56, width_pt * 0.8, sz, muted, False, FONT)
    _remove_empty_content_placeholders(cover)
    cover.notes_slide.notes_text_frame.text = draft.summary

    # 2. Overview / Agenda slide(s)
    agenda_lines = [f"{i:02d}  {s.title}" for i, s in enumerate(draft.sections, 1)]
    for chunk in _pages(agenda_lines, 8):
        slide = deck.slides.add_slide(content_layout)
        t_ok = _fill_placeholder(slide, (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE), "内容目录", sample_styles)
        b_ok = _fill_placeholder(slide, (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT), "\n".join(chunk), sample_styles)
        if not t_ok:
            sz = max(20, int(30 * scale))
            _text(slide, "Title", "内容目录", width_pt * 0.08, height_pt * 0.08, width_pt * 0.84, sz, ink, True, FONT)
        if not b_ok:
            sz = max(14, int(19 * scale))
            _text(slide, "Body", chunk, width_pt * 0.08, height_pt * 0.24, width_pt * 0.84, sz, ink, False, FONT)
        _remove_empty_content_placeholders(slide)
        slide.notes_slide.notes_text_frame.text = "\n".join(chunk)

    # 3. Section slides (mixing in template's own quote layout every 4th short-quote slide if present!)
    groups = []
    for index, section in enumerate(draft.sections, 1):
        start_idx = len(deck.slides)
        quote = section.evidence[0] if section.evidence else None
        location = locations[quote.unit_id] if quote is not None else None
        sources = [f"{locations[e.unit_id]}  {e.quote}" for e in section.evidence]
        loc_line = f"原文依据：{location}" if location else PENDING_EVIDENCE
        use_quote_layout = (
            quote_layout is not None
            and quote is not None
            and index % 4 == 0
            and len(quote.quote) <= 95
        )
        if use_quote_layout:
            slide = deck.slides.add_slide(quote_layout)
            q_text = f"“{quote.quote}”\n\n— {section.title}（{location}）"
            _fill_placeholder(slide, (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE), q_text, sample_styles)
            _remove_empty_content_placeholders(slide)
            slide.notes_slide.notes_text_frame.text = f"{section.title}\n{section.body}\n\n原文依据\n" + "\n".join(sources)
            groups.append((start_idx, len(deck.slides)))
            continue

        body_sz = max(14, int(19 * scale))
        chunks = _pages(_lines(section.body, width_pt * 0.78, body_sz), 8) or [[section.body]]
        for part, chunk in enumerate(chunks, 1):
            slide = deck.slides.add_slide(content_layout)
            heading = f"{index:02d}  {section.title}" + (f" ({part}/{len(chunks)})" if len(chunks) > 1 else "")
            body_text = "\n".join(chunk) + "\n\n" + loc_line
            t_ok = _fill_placeholder(slide, (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE), heading, sample_styles)
            b_ok = _fill_placeholder(slide, (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT), body_text, sample_styles)
            if not t_ok:
                sz = max(18, int(28 * scale))
                _text(slide, "Title", _lines(heading, width_pt * 0.82, sz), width_pt * 0.08, height_pt * 0.08, width_pt * 0.84, sz, ink, True, FONT)
            if not b_ok:
                _text(slide, "Body", _lines(body_text, width_pt * 0.82, body_sz), width_pt * 0.08, height_pt * 0.25, width_pt * 0.84, body_sz, ink, False, FONT)
            _remove_empty_content_placeholders(slide)
            cue = section.body if len(chunks) == 1 else "\n".join(chunk)
            slide.notes_slide.notes_text_frame.text = f"{section.title}\n{cue}\n\n原文依据\n" + "\n".join(sources)
        groups.append((start_idx, len(deck.slides)))

    # 4. Appendix / evidence slide(s)
    appendix = len(deck.slides)
    ref_lines = []
    for index, section in enumerate(draft.sections, 1):
        for ev in section.evidence:
            ref_lines.append(f"重点 {index:02d}（{locations[ev.unit_id]}）：{ev.quote}")
    for chunk in _pages(ref_lines, 8):
        slide = deck.slides.add_slide(content_layout)
        t_ok = _fill_placeholder(slide, (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE), "原文依据", sample_styles)
        b_ok = _fill_placeholder(slide, (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT), "\n".join(chunk), sample_styles)
        if not t_ok:
            sz = max(18, int(28 * scale))
            _text(slide, "Title", "原文依据", width_pt * 0.08, height_pt * 0.08, width_pt * 0.84, sz, ink, True, FONT)
        if not b_ok:
            sz = max(12, int(15 * scale))
            _text(slide, "Body", chunk, width_pt * 0.08, height_pt * 0.24, width_pt * 0.84, sz, ink, False, FONT)
        _remove_empty_content_placeholders(slide)

    if footer_text:
        from .presentation import THEMES
        _apply_footer(deck, THEMES["swiss"], footer_text)

    pages = add_script(
        deck, draft, script_directions, groups, appendix, locations,
        sources_by_page=sources_by_page,
    ) if script_directions is not None else []
    if pages:
        slide_to_section = {}
        for idx, (start, end) in enumerate(groups, 1):
            for s in range(start, end):
                slide_to_section[s] = idx
        for s_idx, page in enumerate(pages):
            page["section_index"] = slide_to_section.get(s_idx)
            page["layout_override"] = None
    return deck, pages
