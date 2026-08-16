---
baseline_commit: NO_VCS
---

# Story 5.3: Demo Polish

Status: ready-for-dev

## Story

As a developer presenting to the Cub Cadet Canada team,
I want the deployed app to run end-to-end without errors and look production-quality,
so that the demo is compelling and no rough edges distract from the AI capability.

## Acceptance Criteria

### Deployment
1. `terraform apply` completes without errors; EC2 instance is reachable at the Elastic IP.
2. `./scripts/deploy.sh` completes and `http://<elastic-ip>` serves the Gradio UI through Nginx.
3. MySQL data (scraped products + manuals) is restored on the server; Qdrant vector store is mounted and serving.
4. All five Docker Compose services (`mysql`, `qdrant`, `api`, `ui`, `nginx`) are healthy (`docker compose ps` shows no restarts).

### Performance
5. P90 response time for a standard single-model query (classify → retrieve → generate) is under 5 seconds in demo conditions, measured manually across 5 representative queries.
6. The troubleshooting flow (4-1) completes both turns (probe + resolve) within 10 seconds total.

### UI / UX
7. No `⚠️` error messages appear during the demo flow (backend reachable, API responding).
8. Quick-start chips work: clicking each pre-populates the message box and sends correctly.
9. Model name persists visibly in the status line for the full session.
10. Citation reference links open the correct PDF page in a new tab (`#page=N` fragment).
11. Gradio dark/yellow theme is intact after Nginx proxying (no CSS asset failures in browser console).

### Error states
12. If the user submits an empty message, no crash occurs — the UI handles it gracefully.
13. If the user asks an out-of-scope question, the `OUT_OF_SCOPE_MSG` response appears cleanly without citations or references block.

### Presentation
14. A 15-minute demo script exists at `docs/demo-script.md` covering: intro, UJ-1 (homeowner oil change), UJ-2 (troubleshooting flow), and a closing Q&A prompt.

## Tasks / Subtasks

- [ ] Run `terraform apply` and verify EC2 + EIP provisioned
- [ ] Run `./scripts/deploy.sh` — verify all containers healthy
- [ ] Restore MySQL dump on server; verify `/models` API endpoint returns expected model list
- [ ] Verify `qdrant_data` volume is mounted and Qdrant returns results (test via `GET http://localhost:6333/collections`)
- [ ] Run 5 representative queries, measure response time, confirm P90 < 5s
- [ ] Browser test: dark theme intact, chips work, model status line visible
- [ ] Click a citation link — verify PDF opens at correct page
- [ ] Test out-of-scope query — no references block, clean redirect message
- [ ] Test empty message submit — no crash
- [ ] Test troubleshooting flow end-to-end ("my mower won't start" → probe question → answer → diagnosis)
- [ ] Write `docs/demo-script.md`

## Demo Script Outline (`docs/demo-script.md`)

**0:00 — Intro (2 min):** Problem statement. Homeowner + fleet persona. Show the UI cold.

**2:00 — UJ-1: Homeowner maintenance (5 min):**
- Set model: "XT1 LT42"
- Ask: "How do I change my oil?"
- Walk through streamed response + citations
- Click a citation link to show PDF grounding

**7:00 — UJ-2: Troubleshooting flow (5 min):**
- Ask: "My mower won't start"
- Show the diagnostic question (probe)
- Answer: "Just one click when I turn the key"
- Walk through targeted diagnosis with citations

**12:00 — Wrap + Q&A prompt (3 min):**
- Highlight: hybrid RAG (dense + BM25), LangGraph agent, LangSmith traces (show dashboard)
- Open for questions

## Dev Notes

**MySQL restore sequence:**
```bash
# local
mysqldump -u root cubcadet > cubcadet.sql
scp -i $KEY cubcadet.sql ubuntu@$DEPLOY_HOST:/opt/cubcadet/

# remote
ssh -i $KEY ubuntu@$DEPLOY_HOST
cd /opt/cubcadet
docker compose exec -T mysql mysql -u root -pcubcadet_dev cubcadet < cubcadet.sql
```

**LangSmith during demo:** set `LANGCHAIN_TRACING_V2=true` in `.env` on the server so every demo query is traced. Open smith.langchain.com on a second monitor to show the live trace as a talking point.
