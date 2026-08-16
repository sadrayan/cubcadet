import json
import sys
from pathlib import Path

from cubcadet.rag.retriever import RAGRetriever

QUERIES_FILE = Path(__file__).parent / "eval_queries.json"
TOP_K = 5
PASS_THRESHOLD = 0.80


def _print_plain(results: list[dict]) -> None:
    header = f"{'ID':<5} {'STATUS':<6} {'CATEGORY':<16} {'QUERY':<50} {'MISSING'}"
    print(header)
    print("-" * len(header))
    for r in results:
        status = "PASS" if r["passed"] else "FAIL"
        missing = ", ".join(r["missing"]) if r["missing"] else "-"
        query_short = r["query"][:47] + "..." if len(r["query"]) > 50 else r["query"]
        print(f"{r['id']:<5} {status:<6} {r['category']:<16} {query_short:<50} {missing}")


def _print_rich(results: list[dict]) -> None:
    from rich.console import Console
    from rich.table import Table
    from rich import box

    console = Console()
    table = Table(box=box.SIMPLE_HEAVY, show_lines=False)
    table.add_column("ID", style="bold", width=5)
    table.add_column("Status", width=6)
    table.add_column("Category", width=16)
    table.add_column("Query", width=50)
    table.add_column("Missing Phrases")

    for r in results:
        status_text = "[green]PASS[/green]" if r["passed"] else "[red]FAIL[/red]"
        missing = ", ".join(r["missing"]) if r["missing"] else "[dim]-[/dim]"
        query_short = r["query"][:47] + "..." if len(r["query"]) > 50 else r["query"]
        table.add_row(r["id"], status_text, r["category"], query_short, missing)

    console.print(table)


def run_eval() -> None:
    queries = json.loads(QUERIES_FILE.read_text())
    retriever = RAGRetriever()
    eval_results = []

    for q in queries:
        hits = retriever.search(q["query"], top_k=TOP_K)
        combined = " ".join(h.text for h in hits).lower()
        missing = [p for p in q["required_phrases"] if p.lower() not in combined]
        eval_results.append({
            "id": q["id"],
            "category": q["category"],
            "passed": len(missing) == 0,
            "query": q["query"],
            "missing": missing,
            "required": q["required_phrases"],
        })

    try:
        import rich  # noqa: F401
        _print_rich(eval_results)
    except ImportError:
        _print_plain(eval_results)

    passed = sum(1 for r in eval_results if r["passed"])
    total = len(eval_results)
    recall = passed / total
    print(f"\nRecall@5: {passed}/{total} = {recall:.0%}")

    if recall < PASS_THRESHOLD:
        print(f"FAILED: Recall@5 {recall:.0%} is below the required {PASS_THRESHOLD:.0%} threshold.")
        sys.exit(1)


if __name__ == "__main__":
    run_eval()
