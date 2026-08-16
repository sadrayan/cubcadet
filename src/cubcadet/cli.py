"""
CLI entry points for the Cub Cadet AI pipeline.

Usage:
  cubcadet db init                  # Create database tables
  cubcadet scrape                   # Run catalog scraper
  cubcadet download                 # Download manual PDFs
  cubcadet preprocess               # Extract English pages + Docling parse
  cubcadet index [--force]          # Embed chunks and upsert to Qdrant
  cubcadet search <query>           # Test hybrid retrieval
  cubcadet pipeline                 # Run all steps in sequence
"""
import asyncio
import logging

import structlog
import typer
from rich.console import Console
from rich.panel import Panel

from cubcadet.config import settings

app = typer.Typer(name="cubcadet", help="Cub Cadet AI Maintenance Assistant pipeline")
db_app = typer.Typer(help="Database management commands")
app.add_typer(db_app, name="db")

console = Console()


def _configure_logging() -> None:
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    structlog.configure(
        wrapper_class=structlog.make_filtering_bound_logger(level),
        processors=[
            structlog.stdlib.add_log_level,
            structlog.dev.ConsoleRenderer(),
        ],
    )


@db_app.command("init")
def db_init() -> None:
    """Create all database tables."""
    _configure_logging()
    from cubcadet.ingestion.database import create_tables
    console.print(Panel("Initializing database...", style="bold yellow"))
    create_tables()
    console.print("[green]Database tables created.[/green]")


@app.command()
def scrape(
    full: bool = typer.Option(False, "--full", help="Ignore incremental state and re-scrape all"),
    visible: bool = typer.Option(False, "--visible", help="Run browser in non-headless mode"),
) -> None:
    """Scrape the cubcadet.ca mower catalog."""
    _configure_logging()
    from cubcadet.ingestion.scraper import CubCadetScraper
    console.print(Panel("Starting catalog scraper...", style="bold yellow"))
    scraper = CubCadetScraper(headless=not visible)
    asyncio.run(scraper.run(incremental=not full))
    console.print("[green]Scraping complete.[/green]")


@app.command()
def download(
    force: bool = typer.Option(False, "--force", help="Re-download already-downloaded PDFs"),
    visible: bool = typer.Option(False, "--visible", help="Run browser in non-headless mode"),
) -> None:
    """Download owner manual PDFs."""
    _configure_logging()
    from cubcadet.ingestion.pdf_downloader import PDFDownloader
    console.print(Panel("Downloading PDFs...", style="bold yellow"))
    downloader = PDFDownloader(headless=not visible)
    asyncio.run(downloader.run(force=force))
    console.print("[green]PDF download complete.[/green]")


@app.command()
def preprocess(
    force: bool = typer.Option(False, "--force", help="Re-process already-preprocessed PDFs"),
) -> None:
    """Extract English pages from trilingual PDFs and run Docling parsing."""
    _configure_logging()
    from cubcadet.preprocessing.pdf_extractor import PDFPreprocessor
    console.print(Panel("Preprocessing PDFs...", style="bold yellow"))
    PDFPreprocessor().run(force=force)
    console.print("[green]Preprocessing complete.[/green]")


@app.command()
def index(
    force: bool = typer.Option(False, "--force", help="Delete and rebuild the Qdrant collection"),
) -> None:
    """Embed manual chunks and upsert to local Qdrant collection."""
    _configure_logging()
    from cubcadet.rag.indexer import RAGIndexer
    console.print(Panel("Indexing chunks into Qdrant...", style="bold yellow"))
    RAGIndexer().index_all(force=force)
    console.print("[green]Indexing complete.[/green]")


@app.command()
def search(
    query: str = typer.Argument(..., help="Search query"),
    top_k: int = typer.Option(6, "--top-k", "-k", help="Number of results"),
    model: str = typer.Option("", "--model", "-m", help="Filter by model name"),
) -> None:
    """Test hybrid retrieval against the Qdrant index."""
    _configure_logging()
    from cubcadet.rag.retriever import RAGRetriever
    retriever = RAGRetriever()
    results = retriever.search(query, top_k=top_k, model_filter=model or None)
    console.print(f"\n[bold]Top {len(results)} results for:[/bold] [yellow]{query!r}[/yellow]\n")
    for i, r in enumerate(results, 1):
        console.print(f"[bold cyan]#{i}[/bold cyan] [{r.source_pdf}] p.{r.page_start}  score={r.score:.4f}")
        console.print(f"    [dim]Section:[/dim] {r.section}")
        console.print(f"    [dim]Models:[/dim]  {', '.join(r.model_names[:3])}")
        console.print(f"    {r.text[:300]}\n")


@app.command("index-accessories")
def index_accessories() -> None:
    """Embed scraped accessories and upsert to Qdrant collection."""
    _configure_logging()
    from cubcadet.rag.accessory_indexer import AccessoryIndexer
    console.print(Panel("Indexing accessories into Qdrant...", style="bold yellow"))
    indexer = AccessoryIndexer()
    indexer.create_collection()
    count = indexer.index_all()
    console.print(f"[green]Indexed {count} accessories.[/green]")


@app.command("scrape-accessories")
def scrape_accessories() -> None:
    """Scrape Cub Cadet accessories catalog and persist to database."""
    _configure_logging()
    from cubcadet.ingestion.accessory_scraper import AccessoryScraper
    console.print(Panel("Scraping accessories catalog...", style="bold yellow"))
    count = AccessoryScraper().run()
    console.print(f"[green]Scraped {count} accessories.[/green]")


@app.command()
def pipeline(
    full: bool = typer.Option(False, "--full", help="Ignore all incremental state"),
    visible: bool = typer.Option(False, "--visible", help="Run browser in non-headless mode"),
) -> None:
    """Run the full pipeline: scrape → download → preprocess → index."""
    _configure_logging()
    console.print(Panel("Running full pipeline", style="bold yellow"))

    from cubcadet.ingestion.scraper import CubCadetScraper
    from cubcadet.ingestion.pdf_downloader import PDFDownloader
    from cubcadet.preprocessing.pdf_extractor import PDFPreprocessor
    from cubcadet.rag.indexer import RAGIndexer

    console.print("[bold]Step 1/4:[/bold] Scraping catalog...")
    asyncio.run(CubCadetScraper(headless=not visible).run(incremental=not full))

    console.print("[bold]Step 2/4:[/bold] Downloading PDFs...")
    asyncio.run(PDFDownloader(headless=not visible).run(force=full))

    console.print("[bold]Step 3/4:[/bold] Preprocessing PDFs...")
    PDFPreprocessor().run(force=full)

    console.print("[bold]Step 4/4:[/bold] Indexing into Qdrant...")
    RAGIndexer().index_all(force=full)

    console.print(Panel("[green]Pipeline complete.[/green]", style="bold green"))
