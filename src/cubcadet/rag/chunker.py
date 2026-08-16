"""
Hierarchical chunker for Docling-parsed operator manuals.

Docling exports a JSON with a flat `texts` array (each item has `label`,
`text`, `prov`[page_no]) and a `tables` array. Body children are `$ref`
pointers into those arrays — we reconstruct reading order by iterating
the body children in order, resolving refs.

Chunking strategy:
  - Walk body children in document order.
  - Track the current section_header as context.
  - Accumulate text items until the chunk would exceed `max_tokens` characters
    (approximation: 1 token ≈ 4 chars).
  - On a new section_header or overflow, flush the current chunk.
  - Tables are emitted as standalone chunks (Markdown-formatted).
  - page_headers, page_footers, footnotes are skipped.
  - Group/list containers are flattened — their children are visited in order.
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

SKIP_LABELS = {"page_header", "page_footer", "footnote"}
HEADER_LABELS = {"section_header"}
TEXT_LABELS = {"text", "list_item", "caption"}
TABLE_LABEL = "table"
GROUP_LABELS = {"list", "unordered_list", "ordered_list"}

CHARS_PER_TOKEN = 4


@dataclass
class Chunk:
    text: str
    section: str
    page_start: int
    page_end: int
    labels: list[str] = field(default_factory=list)
    source_pdf: str = ""
    manual_id: int = 0
    model_names: list[str] = field(default_factory=list)


def _resolve_ref(ref: str, data: dict) -> dict | None:
    """Resolve a $ref string like '#/texts/42' into the target dict."""
    if not ref.startswith("#/"):
        return None
    parts = ref[2:].split("/")
    node = data
    for p in parts:
        if isinstance(node, list):
            try:
                node = node[int(p)]
            except (IndexError, ValueError):
                return None
        elif isinstance(node, dict):
            node = node.get(p)
            if node is None:
                return None
        else:
            return None
    return node


def _table_to_markdown(table_node: dict) -> str:
    """Convert a Docling table node to a Markdown table string."""
    grid = table_node.get("data", {}).get("grid", [])
    if not grid:
        return ""
    rows = []
    for row in grid:
        cells = [cell.get("text", "") for cell in row]
        rows.append("| " + " | ".join(cells) + " |")
    if len(rows) >= 1:
        header_sep = "| " + " | ".join(["---"] * len(grid[0])) + " |"
        rows.insert(1, header_sep)
    return "\n".join(rows)


def _page_no(node: dict) -> int:
    """Extract page number (1-indexed) from a Docling text node's prov."""
    prov = node.get("prov", [])
    if prov:
        return prov[0].get("page_no", 0)
    return 0


def _iter_items(ref_nodes: list, data: dict):
    """Yield content nodes in document order, recursing into group containers."""
    for ref_node in ref_nodes:
        ref = ref_node.get("$ref", "")
        if not ref:
            continue
        node = _resolve_ref(ref, data)
        if not node:
            continue
        if node.get("label") in GROUP_LABELS:
            yield from _iter_items(node.get("children", []), data)
        else:
            yield node


def chunk_docling_json(
    json_path: Path,
    max_chars: int = 2048,
    manual_id: int = 0,
    model_names: list[str] | None = None,
) -> list[Chunk]:
    """
    Parse a Docling JSON file and return a list of Chunk objects.

    Args:
        json_path: Path to the exported Docling JSON.
        max_chars: Maximum characters per chunk (≈ max_chars/4 tokens).
        manual_id: DB id of the source manual row.
        model_names: List of product model names that use this manual.
    """
    data = json.loads(json_path.read_text(encoding="utf-8"))
    body_children = data.get("body", {}).get("children", [])

    chunks: list[Chunk] = []
    current_section = ""
    current_texts: list[str] = []
    current_labels: list[str] = []
    current_page_start = 0
    current_page_end = 0

    def flush() -> None:
        nonlocal current_texts, current_labels, current_page_start, current_page_end
        text = "\n".join(current_texts).strip()
        if text:
            chunks.append(
                Chunk(
                    text=text,
                    section=current_section,
                    page_start=current_page_start,
                    page_end=current_page_end,
                    labels=list(current_labels),
                    source_pdf=json_path.stem,
                    manual_id=manual_id,
                    model_names=list(model_names or []),
                )
            )
        current_texts = []
        current_labels = []
        current_page_start = 0
        current_page_end = 0

    for node in _iter_items(body_children, data):
        label = node.get("label", "unknown")
        page = _page_no(node)

        if label in SKIP_LABELS:
            continue

        if label in HEADER_LABELS:
            flush()
            current_section = node.get("text", "").strip()
            current_page_start = page
            current_page_end = page
            continue

        if label == TABLE_LABEL:
            flush()
            md = _table_to_markdown(node)
            if md:
                chunks.append(
                    Chunk(
                        text=md,
                        section=current_section,
                        page_start=page,
                        page_end=page,
                        labels=["table"],
                        source_pdf=json_path.stem,
                        manual_id=manual_id,
                        model_names=list(model_names or []),
                    )
                )
            continue

        if label in TEXT_LABELS:
            text = node.get("text", "").strip()
            if not text:
                continue

            # Flush if adding this item would exceed the chunk size
            projected = sum(len(t) for t in current_texts) + len(text)
            if current_texts and projected > max_chars:
                flush()
                current_page_start = page

            if not current_texts:
                current_page_start = page
            current_texts.append(text)
            current_labels.append(label)
            current_page_end = page

    flush()
    return chunks
