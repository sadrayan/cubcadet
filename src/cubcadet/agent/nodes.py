from __future__ import annotations

from pathlib import Path

import structlog
from langchain_anthropic import ChatAnthropic
from langgraph.types import interrupt

from cubcadet.agent.prompts import (
    CLARIFICATION_MSG,
    CLASSIFY_SYSTEM,
    OUT_OF_SCOPE_MSG,
    SYNTHESIS_SYSTEM,
    TROUBLESHOOT_PROBE_SYSTEM,
    TROUBLESHOOT_RESOLVE_SYSTEM,
)
from cubcadet.agent.state import AgentState, QueryClassification
from cubcadet.config import settings
from cubcadet.rag.accessory_retriever import AccessoryRetriever
from cubcadet.rag.retriever import RAGRetriever

log = structlog.get_logger()

CLASSIFY_MODEL = "claude-sonnet-4-6"
SYNTHESIS_MODEL = "claude-sonnet-4-6"

# Module-level singleton — RAGRetriever loads fastembed models on __init__ (~2s).
_retriever = RAGRetriever()

try:
    _accessory_retriever = AccessoryRetriever(client=_retriever.client)
except Exception as _e:
    log.warning("accessory_retriever_init_failed", error=str(_e))
    _accessory_retriever = None

def _build_pdf_url_map() -> dict[str, str]:
    """Return {source_pdf_stem: pdf_url} loaded from the manuals table."""
    try:
        from cubcadet.ingestion.database import get_session
        from cubcadet.ingestion.models import Manual
        with get_session() as session:
            rows = session.query(Manual.english_path, Manual.pdf_url).filter(
                Manual.english_path.isnot(None)
            ).all()
        return {
            Path(row.english_path).stem: row.pdf_url
            for row in rows
            if row.english_path and row.pdf_url
        }
    except Exception:
        return {}


_PDF_URL_MAP: dict[str, str] = _build_pdf_url_map()



def _last_user_query(state: AgentState) -> str:
    for msg in reversed(state["messages"]):
        if msg.get("role") == "user":
            return msg.get("content", "")
    return ""


def classify_query(state: AgentState) -> dict:
    llm = ChatAnthropic(
        model=CLASSIFY_MODEL,
        api_key=settings.anthropic_api_key,
        max_tokens=256,
    ).with_structured_output(QueryClassification)

    model_context = state.get("model_name") or "not specified"
    query = _last_user_query(state)

    result: QueryClassification = llm.invoke([
        {"role": "system", "content": CLASSIFY_SYSTEM},
        {"role": "user", "content": f"Model: {model_context}\nQuery: {query}"},
    ])
    return {
        "query_type": result.query_type,
        "needs_clarification": result.needs_clarification,
    }


def retrieve_context(state: AgentState) -> dict:
    query = _last_user_query(state)
    results = _retriever.search(query, top_k=5, model_filter=state.get("model_name"))
    return {
        "retrieved_chunks": [
            {
                "text": r.text,
                "section": r.section,
                "source_pdf": r.source_pdf,
                "page_start": r.page_start,
                "model_names": r.model_names,
            }
            for r in results
        ]
    }


def generate_response(state: AgentState) -> dict:
    # Build a deduplicated citation index: unique (source_pdf, page) pairs get a number.
    seen: dict[tuple[str, int], int] = {}
    citation_index: list[tuple[str, int, str]] = []  # (source_pdf, page, pdf_url)
    context_parts = []

    for chunk in state["retrieved_chunks"]:
        key = (chunk["source_pdf"], chunk["page_start"])
        if key not in seen:
            seen[key] = len(citation_index) + 1
            url = _PDF_URL_MAP.get(chunk["source_pdf"], "")
            citation_index.append((chunk["source_pdf"], chunk["page_start"], url))
        num = seen[key]
        context_parts.append(f"[{num}]\n{chunk['text']}")

    context = "\n\n---\n\n".join(context_parts)
    citation_guide = "\n".join(
        f"[{i + 1}] {src}, p.{page}"
        for i, (src, page, _) in enumerate(citation_index)
    )

    query = _last_user_query(state)
    llm = ChatAnthropic(
        model=SYNTHESIS_MODEL,
        api_key=settings.anthropic_api_key,
        max_tokens=1024,
        streaming=True,
    )

    response = llm.invoke([
        {"role": "system", "content": SYNTHESIS_SYSTEM},
        {
            "role": "user",
            "content": (
                f"Citation key:\n{citation_guide}\n\n"
                f"Documentation:\n{context}\n\n"
                f"Question: {query}"
            ),
        },
    ])
    answer = response.content if isinstance(response.content, str) else str(response.content)

    return {"answer_text": answer, "citation_index": citation_index}


def handle_out_of_scope(state: AgentState) -> dict:
    return {"messages": [{"role": "assistant", "content": OUT_OF_SCOPE_MSG}]}


def ask_clarification(state: AgentState) -> dict:
    return {"messages": [{"role": "assistant", "content": CLARIFICATION_MSG}]}


def troubleshooting_flow(state: AgentState) -> dict:
    complaint = _last_user_query(state)

    # Step 1 (probe): retrieve context and ask one diagnostic question.
    probe_chunks = _retriever.search(complaint, top_k=5, model_filter=state.get("model_name"))
    probe_context = "\n\n---\n\n".join(r.text for r in probe_chunks)

    probe_llm = ChatAnthropic(
        model=CLASSIFY_MODEL,
        api_key=settings.anthropic_api_key,
        max_tokens=256,
    )
    question_response = probe_llm.invoke([
        {"role": "system", "content": TROUBLESHOOT_PROBE_SYSTEM},
        {"role": "user", "content": f"Problem: {complaint}\n\nManual excerpts:\n{probe_context}"},
    ])
    question_text = (
        question_response.content
        if isinstance(question_response.content, str)
        else str(question_response.content)
    )

    # Pause graph — API streams question_text and emits thread_id.
    answer = interrupt(question_text)

    # Step 2 (resolve): re-query with complaint + answer and produce grounded response.
    combined = f"{complaint} {answer}"
    resolve_chunks = _retriever.search(combined, top_k=6, model_filter=state.get("model_name"))

    seen: dict[tuple[str, int], int] = {}
    citation_index: list[tuple[str, int, str]] = []
    context_parts = []

    for r in resolve_chunks:
        key = (r.source_pdf, r.page_start)
        if key not in seen:
            seen[key] = len(citation_index) + 1
            url = _PDF_URL_MAP.get(r.source_pdf, "")
            citation_index.append((r.source_pdf, r.page_start, url))
        num = seen[key]
        context_parts.append(f"[{num}]\n{r.text}")

    resolve_context = "\n\n---\n\n".join(context_parts)
    citation_guide = "\n".join(
        f"[{i + 1}] {src}, p.{page}"
        for i, (src, page, _) in enumerate(citation_index)
    )

    resolve_llm = ChatAnthropic(
        model=SYNTHESIS_MODEL,
        api_key=settings.anthropic_api_key,
        max_tokens=1024,
        streaming=True,
    )
    response = resolve_llm.invoke([
        {"role": "system", "content": TROUBLESHOOT_RESOLVE_SYSTEM},
        {
            "role": "user",
            "content": (
                f"Citation key:\n{citation_guide}\n\n"
                f"Documentation:\n{resolve_context}\n\n"
                f"Problem: {complaint}\nDiagnostic answer: {answer}"
            ),
        },
    ])
    answer_text = response.content if isinstance(response.content, str) else str(response.content)

    return {"answer_text": answer_text, "citation_index": citation_index}


_ACCESSORY_MIN_SCORE = 0.015  # RRF threshold (~top-4 in at least one retrieval list)


def find_accessories(state: AgentState) -> dict:
    if _accessory_retriever is None:
        return {"recommended_accessories": []}

    query = _last_user_query(state)
    if not query:
        return {"recommended_accessories": []}

    try:
        results = _accessory_retriever.search(query=query, top_k=3, min_score=_ACCESSORY_MIN_SCORE)
        return {
            "recommended_accessories": [
                {
                    "name": r.name,
                    "sku": r.sku,
                    "product_url": r.product_url,
                    "image_url": r.image_url,
                    "category": r.category,
                }
                for r in results
            ]
        }
    except Exception as e:
        log.warning("find_accessories_failed", error=str(e))
        return {"recommended_accessories": []}


def assemble_message(state: AgentState) -> dict:
    parts = [state.get("answer_text") or ""]

    accessories = state.get("recommended_accessories") or []
    if accessories:
        parts.append("\n\n---\n**Recommended Parts & Accessories**\n")
        for r in accessories:
            if r.get("category"):
                parts.append(f"- [{r['name']}]({r['product_url']}) — {r['category']}\n")
            else:
                parts.append(f"- [{r['name']}]({r['product_url']})\n")

    citation_index = state.get("citation_index") or []
    if citation_index:
        parts.append("\n---\n**References**")
        for i, (src, page, url) in enumerate(citation_index):
            if url:
                parts.append(f"\n[{i + 1}] [{src}, p.{page}]({url}#page={page})")
            else:
                parts.append(f"\n[{i + 1}] {src}, p.{page}")

    full_text = "".join(parts)
    return {"messages": [{"role": "assistant", "content": full_text}]}
