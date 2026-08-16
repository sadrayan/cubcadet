# Story 1.3: PDF Downloader

Status: done

## Story

As a developer building the data foundation,
I want a downloader that retrieves all owner manual PDFs listed in the database,
so that preprocessing has local copies of every manual without manual intervention.

## Acceptance Criteria

1. Downloader queries `manuals` table for all records where `downloaded = False` (skippable with `--force`).
2. For each manual, a direct HTTP download via `httpx` is attempted first — fast for un-gated CDN URLs on `apps.mtdproducts.com`.
3. If the direct download fails, Playwright is used as a fallback to handle safety/legal acknowledgment modals that gate some downloads.
4. Downloaded PDFs are saved to `settings.manuals_dir` with a stable filename: `{stem}_{8-char-url-hash}.pdf`.
5. If the destination file already exists, the download is skipped and the DB record is updated without re-downloading.
6. On success, `Manual.downloaded`, `Manual.local_path`, and `Manual.downloaded_at` are updated in the database.
7. A configurable crawl delay is applied between downloads.
8. `cubcadet download [--force] [--visible]` CLI command runs the downloader.

## Tasks / Subtasks

- [x] Implement `PDFDownloader` class with `run(force)` entry point (AC: 1, 7)
- [x] Implement `_direct_download()`: `httpx` async GET with `Referer` header and `follow_redirects=True` (AC: 2)
- [x] Implement `_download()`: try direct first, fall back to Playwright browser download event (AC: 3)
- [x] Implement `_accept_safety_modal()`: click I Agree / Accept / Continue / Download buttons (AC: 3)
- [x] Implement `_dest_path()`: stable filename with 8-char SHA-1 suffix (AC: 4)
- [x] File-exists check to skip already-downloaded PDFs (AC: 5)
- [x] Implement `_mark_downloaded()`: update Manual record in DB (AC: 6)
- [x] Wire `cubcadet download [--force] [--visible]` CLI command (AC: 8)

## Dev Notes

### Files Delivered

| File | Role |
|------|------|
| `src/cubcadet/ingestion/pdf_downloader.py` | `PDFDownloader` — direct + Playwright fallback downloader |
| `src/cubcadet/cli.py` (`download` command) | CLI entry point |

### Key Decisions

- Direct HTTP download is tried first because ~90% of PDF URLs are un-gated CDN links (`apps.mtdproducts.com`). Using Playwright for all downloads would be 10x slower.
- Playwright context is created with `accept_downloads=True` and uses `page.expect_download()` rather than intercepting network requests — more reliable across modal variants.
- 8-char SHA-1 of the URL appended to the filename prevents collisions when multiple products share the same PDF filename but reference different files.

### Config Dependencies

- `settings.manuals_dir` — local directory for downloaded PDFs
- `settings.crawl_delay_seconds` — pause between downloads

### References

- PRD features: F1.3
- Models: `src/cubcadet/ingestion/models.py` (`Manual`)
- Config: `src/cubcadet/config.py`

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Completion Notes List

Direct download handled all CDN-hosted PDFs. Playwright fallback exercised for safety-modal-gated downloads. All downloaded manuals confirmed present in `settings.manuals_dir`.

### File List

- `src/cubcadet/ingestion/pdf_downloader.py`
