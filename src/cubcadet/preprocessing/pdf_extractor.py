"""
Trilingual PDF preprocessor for Cub Cadet owner manuals.

Manuals are published in English / French / Spanish in a single PDF.
Strategy:
  1. Parse the Table of Contents on the first 1-3 pages.
  2. Identify the page range for the English section by looking for
     TOC entries that contain "english", "eng", "table of contents"
     and entries that signal the start of French ("français", "table des matières")
     and Spanish ("español", "índice").
  3. Extract those pages to a standalone PDF using pypdf.
  4. Feed the English PDF through Docling to produce a structured
     document (headings, paragraphs, tables, lists) for downstream chunking.
"""
import re
from datetime import datetime
from pathlib import Path

import structlog
from pypdf import PdfReader, PdfWriter

from cubcadet.config import settings
from cubcadet.ingestion.database import get_session
from cubcadet.ingestion.models import Manual

log = structlog.get_logger()

# Keywords that indicate the START of a language section in the TOC
_EN_MARKERS = re.compile(r"\b(english|table of contents|introduction|safety)\b", re.IGNORECASE)
_FR_MARKERS = re.compile(r"\b(fran[cç]ais|table des mati[eè]res|introduction|s[eé]curit[eé])\b", re.IGNORECASE)
_ES_MARKERS = re.compile(r"\b(espa[nñ]ol|[ií]ndice|contenido|seguridad)\b", re.IGNORECASE)


def _extract_toc_text(reader: PdfReader, max_pages: int = 3) -> list[tuple[int, str]]:
    """Return (page_index, line_text) pairs from the first max_pages pages."""
    lines: list[tuple[int, str]] = []
    for i in range(min(max_pages, len(reader.pages))):
        text = reader.pages[i].extract_text() or ""
        for line in text.splitlines():
            line = line.strip()
            if line:
                lines.append((i, line))
    return lines


def _find_page_number_in_line(line: str) -> int | None:
    """Extract the last integer in a TOC line (the destination page)."""
    nums = re.findall(r"\d+", line)
    return int(nums[-1]) if nums else None


def detect_english_page_range(pdf_path: Path) -> tuple[int, int]:
    """
    Return (start_page, end_page) — zero-indexed, inclusive — of the
    English section in a trilingual Cub Cadet owner manual.

    Falls back to the full document if detection fails.
    """
    reader = PdfReader(str(pdf_path))
    total = len(reader.pages)

    toc_lines = _extract_toc_text(reader, max_pages=4)

    # Collect candidate page numbers that mark the start of each language section
    en_candidates: list[int] = []
    fr_candidates: list[int] = []
    es_candidates: list[int] = []

    for _page_idx, line in toc_lines:
        dest = _find_page_number_in_line(line)
        if dest is None:
            continue
        dest_0 = dest - 1  # convert 1-indexed to 0-indexed

        if _EN_MARKERS.search(line):
            en_candidates.append(dest_0)
        elif _FR_MARKERS.search(line):
            fr_candidates.append(dest_0)
        elif _ES_MARKERS.search(line):
            es_candidates.append(dest_0)

    # Discard any candidate page numbers that are out of the document's range
    # (form numbers, serial numbers, etc. can appear in TOC lines)
    in_range = lambda p: 0 <= p < total  # noqa: E731
    en_candidates = [p for p in en_candidates if in_range(p)]
    fr_candidates = [p for p in fr_candidates if in_range(p)]
    es_candidates = [p for p in es_candidates if in_range(p)]

    # English typically starts first; French and/or Spanish follow
    en_start = min(en_candidates, default=0)

    # End of English = start of the next language section - 1, clamped to doc end
    non_en_starts = sorted(fr_candidates + es_candidates)
    en_end = min((non_en_starts[0] - 1) if non_en_starts else (total - 1), total - 1)

    # Sanity check: ensure we actually captured something meaningful
    if en_start >= en_end or en_end - en_start < 5:
        log.warning(
            "toc_detection_fallback",
            pdf=str(pdf_path),
            en_start=en_start,
            en_end=en_end,
        )
        return 0, total - 1

    log.info(
        "english_range_detected",
        pdf=pdf_path.name,
        start=en_start,
        end=en_end,
        total_pages=total,
    )
    return en_start, en_end


def extract_english_pdf(source_path: Path, out_dir: Path | None = None) -> Path:
    """
    Extract the English section from a trilingual PDF and write it as a
    new PDF. Returns the path to the extracted file.
    """
    out_dir = out_dir or (settings.manuals_dir / "english")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{source_path.stem}_en.pdf"

    if out_path.exists():
        log.info("english_pdf_exists", path=str(out_path))
        return out_path

    start, end = detect_english_page_range(source_path)
    reader = PdfReader(str(source_path))
    writer = PdfWriter()

    for i in range(start, end + 1):
        writer.add_page(reader.pages[i])

    with open(out_path, "wb") as f:
        writer.write(f)

    log.info("english_pdf_written", path=str(out_path), pages=end - start + 1)
    return out_path


def parse_to_docling(english_pdf_path: Path) -> dict:
    """
    Run Docling on the extracted English PDF and return the structured
    document representation (dict). Caller is responsible for persisting
    this to disk or DB as needed.
    """
    from docling.document_converter import DocumentConverter

    converter = DocumentConverter()
    result = converter.convert(str(english_pdf_path))
    doc = result.document
    return doc.export_to_dict()


class PDFPreprocessor:
    def run(self, force: bool = False) -> None:
        with get_session() as session:
            query = session.query(Manual).filter(Manual.downloaded == True)  # noqa: E712
            if not force:
                query = query.filter(Manual.preprocessed == False)  # noqa: E712
            manuals = query.all()
            manual_data = [(m.id, m.local_path) for m in manuals]

        log.info("manuals_to_preprocess", count=len(manual_data))

        for manual_id, local_path in manual_data:
            if not local_path:
                continue
            pdf_path = Path(local_path)
            if not pdf_path.exists():
                log.warning("pdf_not_found", path=local_path)
                continue
            self._process(manual_id, pdf_path)

    def _process(self, manual_id: int, pdf_path: Path) -> None:
        log.info("preprocessing_pdf", path=str(pdf_path))
        try:
            english_path = extract_english_pdf(pdf_path)
            structured = parse_to_docling(english_path)

            # Persist structured JSON alongside the PDF
            json_path = english_path.with_suffix(".json")
            import json
            json_path.write_text(json.dumps(structured, indent=2, ensure_ascii=False))
            log.info("structured_doc_written", path=str(json_path))

            with get_session() as session:
                manual = session.get(Manual, manual_id)
                if manual:
                    manual.english_path = str(english_path)
                    manual.preprocessed = True
                    manual.preprocessed_at = datetime.utcnow()

        except Exception as exc:
            log.error("preprocessing_failed", path=str(pdf_path), error=str(exc))
