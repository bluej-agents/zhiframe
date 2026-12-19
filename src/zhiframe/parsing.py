"""Bounded local document parsing; uploaded material is data, never executable input."""
from __future__ import annotations

from io import BytesIO
from pathlib import PureWindowsPath
import re
import unicodedata
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

from .errors import ProductError
from .models import ParsedSource, SourceUnit

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_PDF_PAGES = 100
MAX_EXTRACTED_CHARACTERS = 80_000
MAX_UNIT_CHARACTERS = 2_000
MAX_DOCX_UNCOMPRESSED_BYTES = 32 * 1024 * 1024
MAX_DOCX_ENTRIES = 2_000


class _Units:
    def __init__(self) -> None:
        self.units: list[SourceUnit] = []
        self.character_count = 0

    def add(self, text: str, location: str) -> None:
        text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not text:
            return
        self.character_count += len(text)
        if self.character_count > MAX_EXTRACTED_CHARACTERS:
            raise ProductError(
                "提取的正文超过 80,000 字符，请拆分资料后上传；不会截断资料后继续处理。",
                code="text_too_long", status=422,
            )
        count = (len(text) + MAX_UNIT_CHARACTERS - 1) // MAX_UNIT_CHARACTERS
        for index in range(count):
            chunk = text[index * MAX_UNIT_CHARACTERS:(index + 1) * MAX_UNIT_CHARACTERS]
            if not chunk.strip():
                continue
            part_location = f"{location}（片段 {index + 1}/{count}）" if count > 1 else location
            self.units.append(SourceUnit(
                id=f"unit-{len(self.units) + 1:04d}", location=part_location, text=chunk,
            ))


def _paragraphs(text: str) -> list[str]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.split(r"\n[ \t]*\n+", text)


def _decode_text_bytes(content: bytes, warnings: list[str], label: str = "TXT") -> str:
    binary_signatures = (b"%PDF-", b"PK\x03\x04", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"\x1f\x8b", b"\xd0\xcf\x11\xe0")
    if b"\x00" in content or content.startswith(binary_signatures):
        raise ProductError(f"{label} 文件包含二进制内容，请上传真实的纯文本文件。", code="binary_txt", status=422)
    try:
        text = content.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError:
        try:
            text = content.decode("gb18030", errors="strict")
        except UnicodeDecodeError as error:
            raise ProductError(
                f"{label} 编码无法识别，请另存为 UTF-8 后上传。", code="txt_encoding", status=422,
            ) from error
        warnings.append(f"{label} 不是 UTF-8，已按 GB18030 解码。")
    if any(unicodedata.category(character) == "Cc" and character not in "\n\r\t" for character in text):
        raise ProductError(f"{label} 文件包含二进制控制字符，请上传纯文本文件。", code="binary_txt", status=422)
    return text


def _parse_txt(content: bytes, units: _Units, warnings: list[str]) -> None:
    text = _decode_text_bytes(content, warnings, "TXT")
    for number, paragraph in enumerate(_paragraphs(text), 1):
        units.add(paragraph, f"TXT 第 {number} 段")


def _parse_markdown_text(text: str, units: _Units, prefix: str = "Markdown") -> None:
    heading = ""
    section_index = 0
    for block in _paragraphs(text):
        stripped = block.strip()
        if not stripped:
            continue
        lines = stripped.splitlines()
        first = lines[0].strip()
        match = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", first)
        if match:
            heading = match.group(2).strip()[:40]
            section_index = 0
            rest = "\n".join(lines[1:]).strip()
            if rest:
                section_index += 1
                units.add(rest, f"{prefix}「{heading}」第 {section_index} 段")
            else:
                units.add(heading, f"{prefix}标题「{heading}」")
            continue
        section_index += 1
        loc = f"{prefix}「{heading}」第 {section_index} 段" if heading else f"{prefix} 第 {section_index} 段"
        units.add(stripped, loc)


def _parse_markdown(content: bytes, units: _Units, warnings: list[str]) -> None:
    text = _decode_text_bytes(content, warnings, "Markdown")
    _parse_markdown_text(text, units, "Markdown")


def _parse_pdf(
    content: bytes,
    units: _Units,
    warnings: list[str],
    *,
    page_start: int | None = None,
    page_end: int | None = None,
) -> None:
    if b"%PDF-" not in content[:1024]:
        raise ProductError("文件内容与 PDF 格式不符，请重新导出 PDF 后上传。", code="invalid_pdf", status=422)
    try:
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted:
            raise ProductError("暂不支持加密或有密码的 PDF，请解除保护后上传。", code="encrypted_pdf", status=422)
        total_pages = len(reader.pages)
        if page_start is not None or page_end is not None:
            start = 1 if page_start is None else page_start
            end = total_pages if page_end is None else page_end
            if start < 1 or end < start or end > total_pages:
                raise ProductError(
                    f"PDF 页码范围无效：文件共 {total_pages} 页，请填写 1 到 {total_pages} 之间的起始和结束页。",
                    code="invalid_page_range", status=422,
                )
            if end - start + 1 > MAX_PDF_PAGES:
                raise ProductError(
                    f"所选页码共 {end - start + 1} 页，单次最多支持 {MAX_PDF_PAGES} 页，请缩小页码范围后重试。",
                    code="too_many_pdf_pages", status=422,
                )
            selected_pages = list(enumerate(reader.pages[start - 1:end], start))
            if start > 1 or end < total_pages:
                warnings.append(f"本次仅读取 PDF 第 {start}–{end} 页（原文件共 {total_pages} 页）。")
        else:
            if total_pages > MAX_PDF_PAGES:
                raise ProductError(
                    f"PDF 共 {total_pages} 页，超过单次 {MAX_PDF_PAGES} 页上限，可指定页码范围后重试。",
                    code="too_many_pdf_pages", status=422,
                )
            selected_pages = list(enumerate(reader.pages, 1))
        for page_number, page in selected_pages:
            try:
                text = page.extract_text() or ""
            except Exception as error:
                raise ProductError(
                    f"PDF 第 {page_number} 页的文字无法读取，请重新导出该文件。",
                    code="pdf_extraction_failed", status=422,
                ) from error
            if not text.strip():
                warnings.append(f"PDF 第 {page_number} 页没有可提取文字，该页未进入提炼；当前版本不支持 OCR。")
                continue
            for paragraph_number, paragraph in enumerate(_paragraphs(text), 1):
                units.add(paragraph, f"PDF 第 {page_number} 页，第 {paragraph_number} 段")
    except ProductError:
        raise
    except Exception as error:
        raise ProductError("PDF 文件无法读取，可能已损坏，请重新导出后上传。", code="invalid_pdf", status=422) from error
    if not units.units:
        raise ProductError(
            "PDF 中没有可提取的文字，可能是扫描件或空文件。当前版本不支持 OCR，请上传有文字层的 PDF、DOCX 或 TXT。",
            code="pdf_no_text", status=422,
        )


def _check_docx_package(content: bytes) -> None:
    if content.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        raise ProductError("文件可能是加密 Word 或旧版 .doc，请解除保护并另存为 .docx 后上传。", code="encrypted_docx", status=422)
    if not content.startswith(b"PK\x03\x04"):
        raise ProductError("文件内容与 DOCX 格式不符，请在 Word 中另存为 .docx 后上传。", code="invalid_docx", status=422)
    try:
        with ZipFile(BytesIO(content)) as package:
            entries = package.infolist()
            if len(entries) > MAX_DOCX_ENTRIES:
                raise ProductError("Word 文件内部项目过多，请简化文档或另存为 TXT 后上传。", code="docx_too_many_entries", status=422)
            if any(entry.flag_bits & 1 for entry in entries):
                raise ProductError("暂不支持加密或有密码的 Word 文件，请解除保护后上传。", code="encrypted_docx", status=422)
            if sum(entry.file_size for entry in entries) > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise ProductError("Word 文件解压后超过 32 MiB，请移除大型附件或拆分文档。", code="docx_too_large", status=413)
            names = {entry.filename for entry in entries}
            if not {"[Content_Types].xml", "word/document.xml"}.issubset(names):
                raise ProductError("这不是有效的 Word DOCX 文件，请重新另存后上传。", code="invalid_docx", status=422)
    except ProductError:
        raise
    except (BadZipFile, OSError, ValueError) as error:
        raise ProductError("Word DOCX 文件无法读取，可能已损坏。", code="invalid_docx", status=422) from error


def _parse_docx(content: bytes, units: _Units, warnings: list[str]) -> None:
    _check_docx_package(content)
    try:
        document = Document(BytesIO(content))

        def read_blocks(container: object, prefix: str) -> None:
            paragraph_number = table_number = 0
            for block in container.iter_inner_content():
                if isinstance(block, Paragraph):
                    paragraph_number += 1
                    units.add(block.text, f"{prefix}第 {paragraph_number} 段")
                elif isinstance(block, Table):
                    table_number += 1
                    seen_cells: set[object] = set()
                    for row_number, row in enumerate(block.rows, 1):
                        for column_number, cell in enumerate(row.cells, 1):
                            # A merged cell can appear at multiple grid positions; read it once.
                            if cell._tc in seen_cells:
                                continue
                            seen_cells.add(cell._tc)
                            read_blocks(cell, f"{prefix}第 {table_number} 表，第 {row_number} 行，第 {column_number} 列，")

        read_blocks(document, "Word ")
    except ProductError:
        raise
    except Exception as error:
        raise ProductError("Word DOCX 正文无法读取，请重新另存为 .docx 或 TXT 后上传。", code="invalid_docx", status=422) from error
    warnings.append("Word 当前读取正文和表格；页眉、页脚、文本框及图片中的文字不在本次解析范围内。")


def parse_document(
    filename: str,
    content: bytes,
    *,
    page_start: int | None = None,
    page_end: int | None = None,
) -> ParsedSource:
    """Parse a single supported file without writing or executing the upload."""
    if not isinstance(filename, str) or not filename.strip() or "\x00" in filename:
        raise ProductError("文件名无效，请重新选择资料。", code="invalid_filename", status=422)
    basename = PureWindowsPath(filename.replace("\\", "/").strip()).name
    if not basename:
        raise ProductError("文件名无效，请重新选择资料。", code="invalid_filename", status=422)
    suffix = PureWindowsPath(basename).suffix.lower()
    if suffix == ".doc":
        raise ProductError("暂不支持旧版 .doc 格式，请在 Word 中另存为 .docx 后上传。", code="unsupported_doc", status=415)
    media_types = {
        ".txt": "text/plain",
        ".md": "text/markdown",
        ".markdown": "text/markdown",
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
    if suffix not in media_types:
        raise ProductError("仅支持 PDF、DOCX、TXT 和 Markdown (.md) 文件。", code="unsupported_file", status=415)
    if len(content) > MAX_FILE_BYTES:
        raise ProductError("文件超过 8 MiB，请拆分资料后上传。", code="upload_too_large", status=413)
    if not content:
        raise ProductError("文件为空，请重新选择资料。", code="empty_file", status=422)
    units, warnings = _Units(), []
    if suffix == ".pdf":
        _parse_pdf(content, units, warnings, page_start=page_start, page_end=page_end)
    elif suffix in {".md", ".markdown"}:
        _parse_markdown(content, units, warnings)
    elif suffix == ".docx":
        _parse_docx(content, units, warnings)
    else:
        _parse_txt(content, units, warnings)
    if not units.units:
        raise ProductError("资料中没有可提取的正文，请检查文件；图片中的文字暂不支持识别。", code="no_text", status=422)
    return ParsedSource(filename=basename, media_type=media_types[suffix], units=units.units, warnings=warnings)


def parse_pasted_text(title: str, text: str) -> ParsedSource:
    """Parse directly pasted plain text or Markdown without touching the filesystem."""
    if not isinstance(text, str) or not text.strip():
        raise ProductError("粘贴的内容为空，请输入需要整理的文字。", code="empty_file", status=422)
    if any(unicodedata.category(character) == "Cc" and character not in "\n\r\t" for character in text):
        raise ProductError("粘贴内容包含无效控制字符，请清理后再试。", code="binary_txt", status=422)
    clean_title = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", (title or "").strip()).strip()[:80] or "粘贴资料"
    has_markdown_headings = bool(re.search(r"(?m)^#{1,6}\s+\S", text))
    units, warnings = _Units(), []
    if has_markdown_headings:
        _parse_markdown_text(text, units, "粘贴文本")
        filename = clean_title if clean_title.lower().endswith((".md", ".markdown")) else f"{clean_title}.md"
        media_type = "text/markdown"
    else:
        for number, paragraph in enumerate(_paragraphs(text), 1):
            units.add(paragraph, f"粘贴文本 第 {number} 段")
        filename = clean_title if clean_title.lower().endswith(".txt") else f"{clean_title}.txt"
        media_type = "text/plain"
    if not units.units:
        raise ProductError("粘贴的内容中没有可提取的正文。", code="no_text", status=422)
    return ParsedSource(filename=filename, media_type=media_type, units=units.units, warnings=warnings)
