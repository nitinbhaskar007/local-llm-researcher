import typer
import asyncio
import json as jsonlib
from rich import print
from app.models import ResearchRequest
from app.research.runner import run_research

app = typer.Typer(help="Local LLM Researcher (Ollama)")

@app.command()
def research(
    question: str = typer.Argument(..., help="Research question"),
    strategy: str = typer.Option("broad", help="broad | deep | compare"),
    depth: int = typer.Option(1, help="Iterations (1-5)"),
    max_sources: int = typer.Option(8, help="Max sources per iteration"),
    format: str = typer.Option("markdown", help="markdown | json | html"),
    credibility: bool = typer.Option(False, help="Include heuristic credibility scores"),
    model: str = typer.Option("", help="Ollama model name (e.g., llama3.1)"),
):
    req = ResearchRequest(
        question=question,
        strategy=strategy, depth=depth,
        max_sources=max_sources,
        format=format,
        credibility=credibility,
        model=model or None,
    )
    resp = asyncio.run(run_research(req))
    if format == "json":
        print(jsonlib.dumps(resp.answer, ensure_ascii=False, indent=2))
    else:
        print(resp.answer)
        if resp.sources:
            print("\n[bold]Sources:[/bold]")
            for i, s in enumerate(resp.sources, start=1):
                extra = f" (cred {s.credibility:.2f})" if s.credibility is not None else ""
                print(f"[{i}] {s.title} — {s.url}{extra}")
