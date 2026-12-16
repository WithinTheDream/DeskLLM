"""Local document validation, sanitization, text cleaning, and PDF/DOCX/TXT parsing."""

from __future__ import annotations

import re
from pathlib import Path

from app.schemas.rag import ExtractedSection

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".csv", ".json"}
MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB default safety limit


class DocumentParseError(ValueError):
    """Raised when an uploaded/local document cannot be validated or parsed."""


def sanitize_filename(raw_name: str) -> str:
    """Strip directory components and unsafe characters to prevent path traversal."""
    basename = Path(raw_name).name
    cleaned = re.sub(r"[^A-Za-z0-9._\- ]+", "_", basename).strip(" .")
    if not cleaned:
        raise DocumentParseError(f"Invalid filename after sanitization: {raw_name!r}")
    return cleaned


def clean_text(raw: str) -> str:
    """Normalize line endings, remove null bytes, and collapse excessive whitespace."""
    text = raw.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    # Collapse runs of horizontal spaces/tabs per line
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    joined = "\n".join(lines)
    # Collapse 3+ consecutive newlines into paragraph breaks
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()


def validate_document_file(file_path: Path, max_size_bytes: int = MAX_FILE_SIZE_BYTES) -> str:
    """Validate file existence, extension, and size; return normalized lowercase extension."""
    if not file_path.is_file():
        raise FileNotFoundError(f"Document file not found: {file_path}")
    ext = file_path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise DocumentParseError(
            f"Unsupported document type '{ext}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}"
        )
    size = file_path.stat().st_size
    if size == 0:
        raise DocumentParseError(f"Document file is empty: {file_path.name}")
    if size > max_size_bytes:
        raise DocumentParseError(
            f"Document '{file_path.name}' ({size} bytes) exceeds limit ({max_size_bytes} bytes)."
        )
    return ext


def _parse_pdf(file_path: Path) -> tuple[list[ExtractedSection], int]:
    import pymupdf

    try:
        doc = pymupdf.open(str(file_path))
    except Exception as exc:  # pragma: no cover - PyMuPDF raises RuntimeError/FileDataError
        raise DocumentParseError(f"Failed to open PDF '{file_path.name}': {exc}") from exc

    try:
        if doc.is_encrypted:
            raise DocumentParseError(f"PDF '{file_path.name}' is encrypted and cannot be parsed.")
        page_count = doc.page_count
        sections: list[ExtractedSection] = []
        for idx in range(page_count):
            raw_text = doc.load_page(idx).get_text("text") or ""
            cleaned = clean_text(raw_text)
            if cleaned:
                sections.append(ExtractedSection(text=cleaned, page_number=idx + 1))
        if not sections:
            raise DocumentParseError(
                f"No extractable text found in PDF '{file_path.name}' "
                "(scanned/image-only PDFs require OCR, which is outside current scope)."
            )
        return sections, page_count
    finally:
        doc.close()


def _parse_docx(file_path: Path) -> tuple[list[ExtractedSection], int]:
    import docx

    try:
        document = docx.Document(str(file_path))
    except Exception as exc:
        raise DocumentParseError(f"Failed to open DOCX '{file_path.name}': {exc}") from exc

    sections: list[ExtractedSection] = []
    current_heading: str | None = None
    buffer: list[str] = []

    def _flush() -> None:
        if buffer:
            merged = clean_text("\n\n".join(buffer))
            if merged:
                sections.append(ExtractedSection(text=merged, section_title=current_heading))
            buffer.clear()

    for para in document.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style_name = (para.style.name or "").lower() if para.style else ""
        if style_name.startswith("heading"):
            _flush()
            current_heading = text
        else:
            buffer.append(text)

    # Also capture table rows (common in Indonesian academic regulations & credit tables)
    for table in document.tables:
        rows_text: list[str] = []
        for row in table.rows:
            cells = [clean_text(cell.text) for cell in row.cells]
            row_line = " | ".join(c for c in cells if c)
            if row_line:
                rows_text.append(row_line)
        if rows_text:
            buffer.append("\n".join(rows_text))

    _flush()

    if not sections:
        raise DocumentParseError(f"No extractable text found in DOCX '{file_path.name}'.")
    return sections, 1


def _parse_text_or_markdown(file_path: Path) -> tuple[list[ExtractedSection], int]:
    try:
        raw = file_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        try:
            raw = file_path.read_text(encoding="latin-1")
        except Exception as exc:
            raise DocumentParseError(f"Cannot decode text file '{file_path.name}': {exc}") from exc

    cleaned = clean_text(raw)
    if not cleaned:
        raise DocumentParseError(f"Text file '{file_path.name}' contains no readable text.")

    # Split Markdown/plain-text files on '#' headings if present so section metadata is preserved.
    sections: list[ExtractedSection] = []
    current_heading: str | None = None
    buffer: list[str] = []

    for line in cleaned.split("\n"):
        heading_match = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading_match:
            if buffer:
                body = clean_text("\n".join(buffer))
                if body:
                    sections.append(ExtractedSection(text=body, section_title=current_heading))
                buffer.clear()
            current_heading = heading_match.group(2).strip()
        else:
            buffer.append(line)

    if buffer:
        body = clean_text("\n".join(buffer))
        if body:
            sections.append(ExtractedSection(text=body, section_title=current_heading))

    if not sections:
        sections.append(ExtractedSection(text=cleaned, section_title=current_heading))
    return sections, 1


def parse_document(
    file_path: Path,
    max_size_bytes: int = MAX_FILE_SIZE_BYTES,
) -> tuple[list[ExtractedSection], int]:
    """Parse a PDF, DOCX, TXT, or MD file into cleaned sections with page/heading metadata."""
    ext = validate_document_file(file_path, max_size_bytes=max_size_bytes)
    if ext == ".pdf":
        return _parse_pdf(file_path)
    if ext == ".docx":
        return _parse_docx(file_path)
    return _parse_text_or_markdown(file_path)
