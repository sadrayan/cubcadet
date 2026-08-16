---
title: Cub Cadet AI Maintenance Assistant
status: draft
created: 2026-06-19
updated: 2026-06-19
---

# Cub Cadet AI Maintenance Assistant — PRD

## Vision

A conversational AI assistant that helps Cub Cadet mower owners — from weekend homeowners to small landscaping businesses — get instant, accurate answers about their equipment's maintenance and troubleshooting, sourced directly from official Cub Cadet documentation.

## Problem Statement

Cub Cadet owners must currently navigate lengthy PDF owner manuals or run generic web searches to answer questions like "what oil filter fits my XT2 LX46?" or "why won't my mower start?" The documentation exists but is not conversational, not model-specific at query time, and not cross-referenced. Owners waste time, make incorrect part choices, and may skip critical maintenance steps.

## Goals

- **User goal**: Deliver accurate, model-specific maintenance and troubleshooting guidance in seconds via natural conversation.
- **Technology goal**: Demonstrate state-of-the-art hybrid RAG and agentic AI capability to the Cub Cadet team.
- **Business goal**: Produce a demo-quality proof-of-concept suitable for presentation to the Cub Cadet Canada team as a candidate product.

## Non-Goals (Phase 1)

- Ecommerce or purchasing integration
- French or Spanish language responses (English only in Phase 1)
- Mobile app or native desktop client
- Integration with Cub Cadet CRM, dealer, or inventory systems
- Real-time parts availability or pricing

---

## Users

### U1 — DIY Homeowner
A residential Cub Cadet owner who handles their own maintenance. Knows their model, wants step-by-step guidance, and may lack technical vocabulary. Primary concern: doing maintenance correctly and safely without a dealer visit.

### U2 — Fleet Operator (Small Landscaping Business)
Manages 2–10 Cub Cadet machines. Needs fast lookups of specs, maintenance intervals, and troubleshooting steps across multiple models. Time is money; precision matters more than hand-holding.

---

## User Journeys

### UJ-1: Homeowner Maintenance Query
**Protagonist**: Mike, homeowner, owns an XT2 LX46 purchased last year.

1. Mike opens the chat interface and sees a "What equipment do you have?" prompt.
2. He types "XT2 LX46." The session remembers his model for the rest of the conversation.
3. He asks: "What oil filter do I need?"
4. The assistant returns the specific part number, oil capacity, and a step-by-step oil change procedure — citing the manual section and page.
5. Mike follows up: "How often should I change it?"
6. The assistant answers in context, pulling the maintenance schedule for his specific model.

### UJ-2: Troubleshooting Flow
**Protagonist**: Mike (same session, different day).

1. Mike types: "My mower won't start."
2. The assistant asks one clarifying question: "Does the engine crank but not fire, or does nothing happen when you turn the key?"
3. Based on his answer, it presents the relevant diagnostic checklist from the manual.
4. Mike identifies the issue — fuel shutoff valve was closed. Problem solved in under two minutes.

### UJ-3: Fleet Operator Cross-Model Lookup
**Protagonist**: Carlos, runs a 5-machine landscaping crew.

1. Carlos opens the interface and enters his two primary models: XT2 LX46 and Ultima ZT1 54.
2. He asks: "What's the blade sharpening interval for all my machines?"
3. The assistant retrieves maintenance schedules for both models and presents a consolidated side-by-side summary.
4. Carlos copies the information to share with his crew.

---

## Features

### F1 — Data Ingestion Pipeline

**F1.1** The system shall discover and catalogue all mower product pages on cubcadet.ca, covering the full lawn and garden tractor and riding mower catalog.

**F1.2** For each product page, the system shall extract: model name, model number, product description, full specifications, and maintenance information.

**F1.3** The system shall detect and download linked owner manual PDFs from each product page's Specs and Maintenance section.

**F1.4** All structured product data (page content, metadata, manual links) shall be persisted to a relational data store for traceability and re-use.

**F1.5** The pipeline shall support incremental re-runs to capture newly listed models or updated manuals without full re-scraping.

**F1.6** [ASSUMPTION: Scraping is permitted under cubcadet.ca's terms of service and robots.txt. See OQ-2.]

### F2 — Document Preprocessing

**F2.1** The system shall parse each downloaded PDF to identify language boundaries within the document.

**F2.2** The system shall use the Table of Contents on the first page to determine the page range corresponding to the English-language section.

**F2.3** The system shall extract the English pages and produce a clean, standalone English document per manual.

**F2.4** The system shall output structured document representations (text, headings, tables, figures) from the English content, suitable for downstream chunking.

**F2.5** [ASSUMPTION: Owner manuals are bilingual (EN/FR) based on site research showing "BILING" form codes. The user originally stated trilingual — confirm with actual PDFs. See OQ-1. The preprocessing design handles both; English extraction logic is the same regardless.]

### F3 — Knowledge Indexing

**F3.1** The system shall chunk preprocessed English documents using hierarchical chunking that preserves document structure: chapters, sections, subsections, and numbered procedures.

**F3.2** The system shall generate dense vector embeddings for each chunk.

**F3.3** The system shall index chunks for both semantic retrieval (embedding similarity) and keyword retrieval (BM25), stored in a unified vector store.

**F3.4** Each indexed chunk shall carry metadata: source document, product model number, section title, and source page reference.

**F3.5** The system shall support hybrid retrieval: combining semantic and keyword scores into a unified ranked result set.

**F3.6** The system shall also index structured product page content (specs, maintenance tables) for factual lookups that benefit from structured retrieval.

### F4 — AI Chat Assistant

**F4.1** Users shall interact with the assistant via a conversational chat interface supporting multi-turn dialogue.

**F4.2** The assistant shall accept natural-language questions about maintenance procedures, troubleshooting, specifications, parts, and maintenance schedules.

**F4.3** The assistant shall retrieve relevant documentation chunks and synthesize a grounded, accurate answer — never fabricating part numbers, torque specs, or maintenance intervals.

**F4.4** Every factual answer shall include a citation: document name, section, and page number.

**F4.5** When a user's question is ambiguous (model not specified, question too broad), the assistant shall ask one targeted clarifying question before answering.

**F4.6** The assistant shall gracefully decline out-of-scope questions (purchasing, dealer locations, warranty claims) with a clear redirect message rather than an unhelpful refusal.

### F5 — Equipment Context and Session Memory

**F5.1** At session start, the user shall be prompted to specify their equipment model (model name or number).

**F5.2** The system shall persist equipment context within the session and automatically scope all subsequent queries to the specified model.

**F5.3** Fleet operators shall be able to register multiple models per session and query across them.

**F5.4** [ASSUMPTION: Cross-session persistence (returning user auto-recognized with saved model preferences) is deferred to Phase 4. Phase 1–3 scope is within-session memory only. See OQ-5.]

### F6 — Chat Interface and UX

**F6.1** The interface shall present a conversational chat UI with scrollable message history, user and assistant turn distinction, and a text input field.

**F6.2** The interface shall offer quick-start prompt chips at session open to reduce cold-start friction (e.g., "How do I change my oil?", "Show maintenance schedule", "My mower won't start").

**F6.3** The interface shall apply a dark theme with yellow accent colors consistent with the Cub Cadet brand palette.

**F6.4** [ASSUMPTION: Cub Cadet brand yellow is approximately #F5B800 based on visual inspection of cubcadet.ca. Exact hex values to be confirmed from site stylesheet during implementation.]

**F6.5** The interface shall be usable on desktop browsers (Chrome, Firefox, Safari) at standard resolutions.

### F7 — Agentic Orchestration

**F7.1** The assistant shall use multi-step reasoning for queries that require synthesizing information across multiple sections or documents (e.g., a maintenance plan that draws from both the engine section and the deck section).

**F7.2** The assistant shall support structured troubleshooting flows with conditional branching, adapting follow-up questions based on the user's previous answer.

**F7.3** The assistant shall maintain full conversational context across turns within a session, so the user never needs to re-state their model or problem.

---

## Non-Functional Requirements

### NFR-1: Answer Accuracy
- All factual claims (part numbers, specs, intervals, torque values) shall be grounded in retrieved documentation.
- Hallucinated specifications are a critical failure. Citation is non-negotiable.

### NFR-2: Response Latency
- Target P90 response time under 5 seconds for standard single-model queries in demo conditions. [ASSUMPTION: Not a hard SLA; calibrated for demo acceptability.]

### NFR-3: Catalog Coverage
- The data pipeline shall successfully index ≥95% of Cub Cadet Canada's mower catalog (riding mowers, lawn and garden tractors, zero-turn mowers).
- [ASSUMPTION: Estimated 50–200 models based on site structure; exact count confirmed by scraping run.]

### NFR-4: Observability
- The system shall log all queries, retrieved chunks (with scores), and assistant responses for demo-time review and post-demo quality analysis.

### NFR-5: Data Privacy
- No user PII beyond within-session equipment preferences shall be stored in Phase 1–3.
- Session data shall not be retained after session end unless cross-session persistence is explicitly activated (Phase 4+).

---

## Phased Delivery

### Phase 1 — Data Foundation
**Goal**: A complete, reliable knowledge base. Everything downstream depends on this.

**Scope**:
- Web scraper for cubcadet.ca mower catalog (dynamic JS handling, incremental support)
- PDF downloader for all owner manual links
- Preprocessing pipeline: language boundary detection via TOC, English extraction, structured document output
- Relational storage of all product metadata, manual links, and extracted content
- Data quality verification: spot-check of ≥20 models

**Exit criteria**: All mower product pages scraped; English manual content parsed, structured, and stored; spot-check passes.

---

### Phase 2 — RAG Core
**Goal**: A retrieval system that returns the right chunks for real questions.

**Scope**:
- Hierarchical chunking pipeline applied to Phase 1 output
- Embedding generation and vector indexing
- BM25 index alongside vector index
- Hybrid retrieval endpoint
- Evaluation harness: 20 hand-crafted test queries with expected answers

**Exit criteria**: Hybrid retrieval returns correct supporting chunks for >80% of test queries.

---

### Phase 3 — Chat MVP
**Goal**: A working, demo-able conversational assistant with grounded answers.

**Scope**:
- LangGraph orchestration agent: query → retrieve → synthesize → respond
- Source citation in every answer
- Equipment context at session start (single model)
- Gradio chat UI: dark/yellow theme, message history, input field
- Quick-start prompt chips
- Graceful out-of-scope handling

**Exit criteria**: UJ-1 and UJ-2 pass end-to-end without errors.

---

### Phase 4 — Agentic Flows and Fleet Support
**Goal**: Multi-turn troubleshooting, cross-model queries, fleet operator support.

**Scope**:
- Conditional troubleshooting flows (multi-step, branching)
- Multi-model session context (fleet operators, UJ-3)
- [ASSUMPTION: Cross-session persistence evaluated here; decision deferred to OQ-5]
- Answer re-ranking and fallback handling for edge queries
- UI enhancements based on Phase 3 review

**Exit criteria**: UJ-1, UJ-2, and UJ-3 all pass end-to-end.

---

### Phase 5 — Demo Polish and AWS Deployment
**Goal**: A polished, deployed system ready for Cub Cadet team presentation.

**Scope**:
- AWS infrastructure provisioning (Terraform)
- Deployment of all services (API, vector store, UI, database)
- Logging and observability for demo review
- UI polish: branding fidelity, responsiveness, error states
- Demo script and curated sample Q&A pack
- Stakeholder access / shareable URL

**Exit criteria**: Live deployed URL; full demo run without errors; 15-minute presentation script ready.

---

## Success Metrics

| Metric | Target | Counter-metric |
|--------|--------|----------------|
| Retrieval precision on test set | >80% | Hallucination rate (answers unsupported by retrieved chunks) |
| Answer accuracy (manual review of 30 queries) | >85% | Incorrect spec or part number citations |
| Demo audience positive reaction | ≥3 of 5 Cub Cadet reviewers engaged | Number of "I don't know" or empty-answer failures in demo |
| Catalog coverage | ≥95% of mower models indexed | Scrape or parse failure rate |
| P90 response time in demo | <5 seconds | Queries exceeding 10 seconds |

---

## Open Questions

| # | Question | Owner | Blocks |
|---|----------|-------|--------|
| OQ-1 | Are owner manuals bilingual (EN/FR) or trilingual (EN/FR/ES)? Site research suggests bilingual. Affects preprocessing design. | Sadra | Phase 1 |
| OQ-2 | Does cubcadet.ca's robots.txt and terms of service permit automated scraping for this purpose? | Sadra | Phase 1 |
| OQ-3 | Is the demo audience internal Cub Cadet team only, or broader (investors, press, public)? Affects security posture and polish scope. | Sadra | Phase 5 |
| OQ-4 | Should the assistant route parts-purchasing queries to cubcadet.ca, or strictly decline? | Sadra | Phase 3 |
| OQ-5 | Cross-session persistence: should returning users be recognized with saved model preferences? | Sadra | Phase 4 |
