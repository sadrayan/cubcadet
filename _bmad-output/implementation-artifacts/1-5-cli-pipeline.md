# Story 1.5: CLI and Pipeline Orchestration

Status: done

## Story

As a developer operating the data pipeline,
I want a unified `cubcadet` CLI that exposes each pipeline step as a subcommand and provides a single `pipeline` command that runs all steps in sequence,
so that I can run the full data foundation in one command or re-run individual steps during development.

## Acceptance Criteria

1. `cubcadet db init` creates all database tables via `create_tables()`.
2. `cubcadet scrape [--full] [--visible]` runs the catalog scraper; `--full` disables incremental mode, `--visible` runs the browser non-headless.
3. `cubcadet download [--force] [--visible]` downloads all pending manual PDFs.
4. `cubcadet preprocess [--force]` extracts English pages and runs Docling on all unprocessed manuals.
5. `cubcadet index [--force]` embeds chunks and upserts to Qdrant (Phase 2 step, wired here for pipeline completeness).
6. `cubcadet search <query> [--top-k N] [--model M]` runs a live hybrid retrieval query and prints ranked results with score, section, models, and a text preview.
7. `cubcadet pipeline [--full] [--visible]` runs steps 1–4 in sequence: scrape → download → preprocess → index.
8. All commands configure structured logging via `structlog` and print Rich-formatted status panels.

## Tasks / Subtasks

- [x] Set up Typer app with `db` sub-app for database commands (AC: 1)
- [x] Implement `db_init` command wired to `create_tables()` (AC: 1)
- [x] Implement `scrape` command with `--full` and `--visible` options (AC: 2)
- [x] Implement `download` command with `--force` and `--visible` options (AC: 3)
- [x] Implement `preprocess` command with `--force` option (AC: 4)
- [x] Implement `index` command with `--force` option (AC: 5)
- [x] Implement `search` command with `<query>`, `--top-k`, `--model` arguments (AC: 6)
- [x] Implement `pipeline` command orchestrating all four steps (AC: 7)
- [x] Configure `structlog` logging in `_configure_logging()` with level from settings (AC: 8)

## Dev Notes

### Files Delivered

| File | Role |
|------|------|
| `src/cubcadet/cli.py` | Full Typer CLI — all commands listed above |

### Key Decisions

- All heavy imports (scraper, downloader, preprocessor, indexer) are deferred inside each command function to keep startup time fast; `cubcadet --help` remains instant.
- `pipeline` runs all four steps synchronously in one process rather than spawning subprocesses — simpler and sufficient for a single-operator demo-prep context.
- `search` command is a developer convenience tool for smoke-testing retrieval without writing code; output format mirrors what the agent sees at inference time.

### Config Dependencies

- `settings.log_level` — controls structlog filter level

### References

- PRD features: F1.5 (incremental support exposed via `--full` flag)
- All ingestion and RAG modules are imported lazily within each command

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Completion Notes List

All commands verified end-to-end. `cubcadet pipeline` completed a full run from empty database to indexed Qdrant collection in a single invocation.

### File List

- `src/cubcadet/cli.py`
