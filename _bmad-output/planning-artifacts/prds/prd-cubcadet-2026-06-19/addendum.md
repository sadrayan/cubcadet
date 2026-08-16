# PRD Addendum — Cub Cadet AI Maintenance Assistant

This document captures technical depth, implementation decisions, and rejected alternatives that enrich downstream architecture and development work but are intentionally kept out of the PRD itself.

---

## Decided Tech Stack

| Layer | Technology | Rationale |
|-------|-----------|-----------|
| Language / Runtime | Python 3.12 | Modern async support; Docling and LangGraph compatibility |
| Package Management | UV | Fast, deterministic dependency resolution |
| Relational Store | MySQL | Structured product metadata, manual inventory, scrape state |
| Vector + BM25 Store | Qdrant | Native hybrid retrieval (dense + sparse); production-grade |
| API Layer | FastAPI | Async, type-safe; clean interface between RAG core and UI |
| Agentic Orchestration | LangGraph | Stateful multi-step agents; conditional branching for troubleshooting flows |
| LLM | Claude API (Anthropic) | High accuracy on technical Q&A; strong instruction-following |
| Chat UI | Gradio | Rapid prototyping; Python-native; adequate for demo |
| Cloud Provider | AWS | Production deployment target |
| Infrastructure-as-Code | Terraform | Reproducible AWS provisioning |

---

## PDF Parsing Approach

- **Library**: Docling (primary parser for structure extraction)
- **Language detection**: Parse Table of Contents on page 1; identify page ranges per language section
- **PDF splitting**: Extract English page range into a separate PDF using a suitable Python PDF library (e.g., pypdf or pdfplumber) before Docling ingestion
- **Output format**: Docling's structured document representation (headings, paragraphs, tables, lists) feeds directly into the chunking pipeline

---

## RAG Architecture Detail

### Chunking Strategy
- **Hierarchical chunking**: Preserve document hierarchy — chapter → section → subsection → paragraph
- **Chunk metadata**: Each chunk tagged with model number, document title, chapter, section, page range
- **Overlap**: Sliding window at section boundaries to avoid mid-procedure cuts

### Retrieval
- **Dense retrieval**: Embedding model (TBD — evaluate `text-embedding-3-large` or open-source equivalent) → Qdrant dense index
- **Sparse retrieval**: BM25 via Qdrant sparse vectors (SPLADE or BM25 tokenization)
- **Hybrid fusion**: Reciprocal Rank Fusion (RRF) or weighted score combination
- **Re-ranking**: Optional cross-encoder re-ranking pass for Phase 4

### LangGraph Agent Flow (Phase 3+)
```
User query
  → Equipment context injection
  → Query classification (maintenance / troubleshooting / spec lookup / out-of-scope)
  → Hybrid retrieval
  → Context assembly
  → LLM synthesis with citation
  → Response
```
Troubleshooting path adds:
```
  → Clarifying question generation
  → User answer → conditional branch selection
  → Diagnostic step retrieval
  → Next step or resolution
```

---

## Scraping Architecture Notes

- **Dynamic content**: cubcadet.ca uses JavaScript for "Load More" product pagination and dynamic filtering — requires a headless browser or JS-capable scraper (e.g., Playwright)
- **PDF download friction**: Manuals require a safety acknowledgment before download; programmatic download needs to simulate or bypass this interaction
- **Incremental scraping**: Track scraped URLs and `last_modified` signals in MySQL to support delta runs
- **Rate limiting**: Implement respectful crawl delays; check `robots.txt` before proceeding

---

## UI Brand Reference

- **Primary yellow**: ~#F5B800 (to be confirmed from cubcadet.ca stylesheet)
- **Dark background**: ~#1A1A1A or #111111
- **Typography**: Follow Cub Cadet's sans-serif convention
- **Logo usage**: Do not use Cub Cadet trademark assets without permission in any externally distributed demo

---

## AWS Architecture Sketch (Phase 5)

Candidate services (subject to architecture phase decision):
- **ECS Fargate** or **EC2** for FastAPI backend and Gradio UI
- **RDS MySQL** for relational store
- **Qdrant** self-hosted on EC2 or managed (Qdrant Cloud)
- **S3** for PDF and asset storage
- **CloudWatch** for logging and observability
- **ALB** for load balancing and HTTPS termination

Terraform modules to provision all of the above.
