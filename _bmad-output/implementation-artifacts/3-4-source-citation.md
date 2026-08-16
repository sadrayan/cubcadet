---
baseline_commit: NO_VCS
---

# Story 3.4: Source Citation

Status: done

## Story

As a Cub Cadet equipment owner,
I want every answer to cite the specific manual page it came from,
so that I can verify the information and read the full procedure myself.

## Acceptance Criteria

1. `generate_response` in `agent/nodes.py` builds a deduplicated citation index from `retrieved_chunks` — unique `(source_pdf, page_start)` pairs are numbered `[1]`, `[2]`, etc.
2. Each chunk passed to the synthesis prompt is prefixed with its citation number `[N]` so Claude can cite inline.
3. `SYNTHESIS_SYSTEM` instructs the model to cite every factual claim inline using `[N]` and never fabricate specs or part numbers.
4. A `**References**` block is appended to the response after the LLM output, listing each citation as `[N] source_pdf, p.page` — hyperlinked to the PDF URL with a `#page=N` fragment when the URL is available in the `_PDF_URL_MAP`.
5. `_PDF_URL_MAP` is built at module load from the `manuals` MySQL table (`english_path` → `pdf_url`), falling back to an empty dict if the DB is unreachable.
6. The references block is streamed as a single non-token suffix after the LLM output via the `on_chain_end` handler in `api/app.py`.
7. The Gradio UI renders the markdown reference links as clickable hyperlinks.

## Tasks / Subtasks

- [x] Build `_PDF_URL_MAP` at module load in `agent/nodes.py` from `Manual.english_path` + `Manual.pdf_url`
- [x] Add deduplication logic in `generate_response`: track `seen: dict[tuple[str, int], int]` and `citation_index`
- [x] Prefix each context chunk with `[N]` before passing to synthesis prompt
- [x] Append `**References**` block to answer string after LLM response
- [x] Hyperlink citations with `#page=N` fragment when `_PDF_URL_MAP` has a URL for the source
- [x] `SYNTHESIS_SYSTEM` updated with inline citation and no-fabrication rules
- [x] `on_chain_end` in `api/app.py` detects the reference suffix (content beyond streamed token length) and emits it as a final token event

## Dev Notes

The reference block is not streamed token-by-token — the LLM output is streamed, then the suffix (pre-built from `citation_index`) is sent as one final `{"token": ref_block}` event via the `on_chain_end` handler in `event_stream()`. This avoids the reference block being broken mid-link during streaming.

`_PDF_URL_MAP` is keyed by `Path(english_path).stem` (filename without extension) to match `source_pdf` payloads stored in Qdrant.
