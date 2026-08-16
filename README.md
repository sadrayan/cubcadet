# Cub Cadet AI Maintenance Assistant

A conversational assistant that answers maintenance and troubleshooting questions
about Cub Cadet mowers, grounded in the official owner manuals and cited back to
the page they came from.

Ask *"what oil filter fits my XT2 LX46?"* and get the part number, the oil
capacity, and the procedure — with the manual section and page it came from,
instead of scrolling a 90-page trilingual PDF.

> Proof-of-concept. Manuals are scraped from the public
> [cubcadet.ca](https://www.cubcadet.ca) catalog; this project is not affiliated
> with or endorsed by Cub Cadet / MTD.

## How it works

```
cubcadet.ca ──scrape──> MySQL (catalog + manual URLs)
                │
                └─download──> PDFs ──preprocess──> English pages, Docling parse
                                          │
                                          └──chunk + embed──> Qdrant
                                                                 │
                       Gradio UI ──> FastAPI ──> LangGraph agent ─┘
```

**Ingestion** — Playwright walks the product catalog, records models and manual
links in MySQL, and downloads the PDFs. Cub Cadet manuals are trilingual, so
preprocessing extracts the English page range before handing off to
[Docling](https://github.com/DS4SD/docling) for structure-aware parsing.

**Retrieval** — chunks are indexed into Qdrant with hybrid search: dense vectors
(`BAAI/bge-base-en-v1.5`) and sparse BM25 run as independent queries and are
merged with Reciprocal Rank Fusion, filterable by model so an XT2 question never
answers from an XT1 manual.

**The agent** — a LangGraph state machine rather than a single RAG call:

| Node | Role |
|---|---|
| `classify_query` | maintenance, troubleshooting, or out of scope |
| `ask_clarification` | one targeted question when the model is unknown or the symptom is ambiguous |
| `retrieve_context` → `generate_response` | hybrid retrieval, then a cited answer |
| `troubleshooting_flow` | guided diagnostic branch for "won't start"-style problems |
| `find_accessories` | matches relevant parts from a separate accessories index |
| `assemble_message` | merges answer, citations, and accessory suggestions |

Conversation state is checkpointed, so the model you mention once is remembered
for the rest of the session.

## Quick start

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/), and a running MySQL.

```bash
uv sync
uv run playwright install chromium
cp .env.example .env        # set CUBCADET_ANTHROPIC_API_KEY
```

Build the index — takes a while on first run, it downloads and parses every
manual:

```bash
uv run cubcadet db init
uv run cubcadet pipeline     # scrape → download → preprocess → index
```

Check that retrieval works before bringing up the app:

```bash
uv run cubcadet search "oil filter part number" --model "XT2 LX46"
```

Then run the API and UI in two terminals:

```bash
uv run uvicorn cubcadet.api.app:app --reload   # http://localhost:8000
uv run python src/cubcadet/ui/app.py           # http://localhost:7860
```

### Docker

```bash
docker compose up --build
```

Brings up MySQL, Qdrant, the API, the Gradio UI, and nginx on port 80. The image
pre-bakes the embedding models so containers start without a ~200 MB download.
You still need to run the pipeline once to populate the index.

## CLI

```
cubcadet db init              Create database tables
cubcadet scrape               Scrape the mower catalog (incremental by default)
cubcadet download             Download owner manual PDFs
cubcadet preprocess           Extract English pages, parse with Docling
cubcadet index                Embed chunks into Qdrant
cubcadet search <query>       Test hybrid retrieval  [--model, --top-k]
cubcadet scrape-accessories   Scrape the accessories catalog
cubcadet index-accessories    Embed accessories into Qdrant
cubcadet pipeline             Run scrape → download → preprocess → index
```

Most commands take `--force` (or `--full` on `pipeline`) to bypass incremental
state, and the scrapers take `--visible` to watch the browser work.

## Configuration

All settings read from `.env` with the `CUBCADET_` prefix — see
`src/cubcadet/config.py` for the full list and defaults.

| Variable | Purpose |
|---|---|
| `CUBCADET_ANTHROPIC_API_KEY` | Required. Powers the agent. |
| `CUBCADET_DB_URL` | MySQL connection string. |
| `CUBCADET_QDRANT_URL` | Set for HTTP mode (Docker); otherwise embedded at `qdrant_data/`. |
| `CUBCADET_CRAWL_DELAY_SECONDS` | Politeness delay between scraped pages. Default `1.5`. |
| `LANGCHAIN_API_KEY` | Optional, enables LangSmith tracing. |

## Layout

```
src/cubcadet/
  ingestion/       catalog + accessory scrapers, PDF downloader, SQLAlchemy models
  preprocessing/   English-page extraction and Docling parsing
  rag/             chunking, indexing, hybrid retrieval
  agent/           LangGraph graph, nodes, state, prompts
  api/             FastAPI streaming chat endpoint
  ui/              Gradio chat interface
infra/             Terraform: EC2 + security group + elastic IP (ca-central-1)
scripts/deploy.sh  rsync + docker compose up on the EC2 host
_bmad-output/      PRD, architecture notes, epics
```

## Deployment

`infra/` provisions a `t3.medium` in `ca-central-1` with an elastic IP. Then:

```bash
DEPLOY_HOST=<elastic-ip> KEY=~/.ssh/mykey.pem ./scripts/deploy.sh
```

`data/` and `.env` are excluded from the sync — copy `.env` to the host yourself.

## Tests

```bash
uv run pytest
```
