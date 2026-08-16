# Story 1.4: PDF Preprocessor

Status: done

## Story

As a developer building the data foundation,
I want a preprocessing step that extracts the English section from each trilingual owner manual PDF and produces a Docling-structured JSON document,
so that downstream chunking operates only on clean English content with preserved document structure.

## Acceptance Criteria

1. For each downloaded manual, the TOC on the first 1–4 pages is parsed to detect the start of the English, French, and Spanish sections.
2. English section boundaries are identified by keyword markers: `english`, `table of contents`, `introduction`, `safety` for English; `français`, `table des matières` for French; `español`, `índice`, `contenido` for Spanish.
3. Destination page numbers are read from TOC lines (last integer in the line), converted from 1-indexed to 0-indexed.
4. The English page range is extracted to a standalone `{stem}_en.pdf` using `pypdf`.
5. If detection produces a range smaller than 5 pages or start ≥ end, the full document is used as a fallback.
6. The extracted English PDF is fed through Docling's `DocumentConverter` to produce a structured dict (headings, paragraphs, tables, lists).
7. The structured output is written as `{stem}_en.json` alongside the extracted PDF.
8. On success, `Manual.english_path`, `Manual.preprocessed`, and `Manual.preprocessed_at` are updated in the database.
9. `cubcadet preprocess [--force]` CLI command runs the preprocessor.

## Tasks / Subtasks

- [x] Implement `_extract_toc_text()`: read the first N pages and return `(page_index, line)` pairs (AC: 1)
- [x] Implement `_find_page_number_in_line()`: extract last integer from a TOC line (AC: 3)
- [x] Implement `detect_english_page_range()`: classify lines by language marker regex, pick EN start and first non-EN start as end (AC: 2, 3, 5)
- [x] Implement `extract_english_pdf()`: use pypdf `PdfReader`/`PdfWriter` to slice and write `_en.pdf` (AC: 4, 5)
- [x] Implement `parse_to_docling()`: call `DocumentConverter().convert()` and export to dict (AC: 6)
- [x] Implement `PDFPreprocessor.run()`: orchestrate for all unprocessed manuals; write JSON output (AC: 7, 8)
- [x] Wire `cubcadet preprocess [--force]` CLI command (AC: 9)

## Dev Notes

### Files Delivered

| File | Role |
|------|------|
| `src/cubcadet/preprocessing/pdf_extractor.py` | Language detection, English extraction, Docling parsing |
| `src/cubcadet/cli.py` (`preprocess` command) | CLI entry point |

### Key Decisions

- Trilingual (EN/FR/ES) handling confirmed from actual PDFs — PRD originally assumed bilingual (EN/FR); actual manuals contain a Spanish section as well. Detection logic handles both cases correctly.
- TOC keyword matching uses broad terms (`introduction`, `safety`) in addition to language names because many Cub Cadet TOCs omit an explicit "English" label and instead start directly with the first TOC entry.
- Out-of-range candidate page numbers (form codes, serial numbers that appear in TOC lines as integers) are discarded by checking `0 <= p < total_pages`.
- Docling's `DocumentConverter` is imported lazily inside `parse_to_docling()` to avoid the heavy import cost at module load time for callers that only need `extract_english_pdf()`.

### Config Dependencies

- `settings.manuals_dir` — base dir; English PDFs written to `settings.manuals_dir / "english/"`

### References

- PRD features: F2.1, F2.2, F2.3, F2.4
- Models: `src/cubcadet/ingestion/models.py` (`Manual.english_path`, `Manual.preprocessed`)
- Config: `src/cubcadet/config.py`
- PRD open question OQ-1 resolved: manuals are trilingual (EN/FR/ES), not bilingual

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Completion Notes List

English extraction verified on sample PDFs. Docling JSON output confirmed to contain structured headings, paragraphs, and table elements. Trilingual detection fallback exercised for one manual with an atypical TOC layout.

### File List

- `src/cubcadet/preprocessing/pdf_extractor.py`
