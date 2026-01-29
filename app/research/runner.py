import asyncio
import json
from typing import Any, AsyncGenerator
from app.models import ResearchRequest, ResearchResponse, Source
from app.settings import settings
from app.llm.ollama import OllamaClient
from app.search.ddg_lite import ddg_search
from app.fetcher.pages import fetch_page
from app.credibility.scorer import heuristic_score
from app.output.renderers import render_markdown, render_html, render_json
from app.research.prompts import (
    SYSTEM_QUERY_GEN, SYSTEM_SYNTHESIS, SYSTEM_GAP_FINDER, SYSTEM_COMPARE, SYSTEM_CREDIBILITY_LLM
)
from app.utils.sse import sse

def _safe_json(s: str) -> dict:
    try:
        return json.loads(s)
    except Exception:
        # try to extract JSON object
        start = s.find("{")
        end = s.rfind("}")
        if start != -1 and end != -1 and end > start:
            return json.loads(s[start:end+1])
        raise

async def _llm_score_source(llm: OllamaClient, model: str, title: str, url: str, snippet: str | None) -> tuple[float, str]:
    user = f"""Assess credibility for this source.
TITLE: {title}
URL: {url}
SNIPPET: {snippet or ""}
"""
    out = await llm.complete_text(model=model, system=SYSTEM_CREDIBILITY_LLM, user=user, temperature=0.0)
    data = _safe_json(out)
    score = float(data.get("score", 0.5))
    notes = str(data.get("notes", "")).strip()
    score = max(0.0, min(1.0, score))
    return score, notes

async def _generate_queries(llm: OllamaClient, model: str, question: str, strategy: str, depth: int) -> tuple[list[str], str]:
    user = f"""QUESTION: {question}
STRATEGY: {strategy}
DEPTH: {depth}
Generate queries and a brief plan."""
    out = await llm.complete_text(model=model, system=SYSTEM_QUERY_GEN, user=user, temperature=0.2)
    data = _safe_json(out)
    queries = [q.strip() for q in data.get("queries", []) if isinstance(q, str) and q.strip()]
    plan = str(data.get("plan", "")).strip()
    if not queries:
        queries = [question]
    return queries[:8], plan

async def _fetch_sources(results: list[dict], max_parallel: int) -> list[dict]:
    sem = asyncio.Semaphore(max_parallel)

    async def one(res):
        async with sem:
            page = await fetch_page(res["url"])
            return {"title": res.get("title",""), "url": res["url"], "text": page["text"]}

    tasks = [asyncio.create_task(one(r)) for r in results]
    out = await asyncio.gather(*tasks, return_exceptions=True)
    pages = []
    for item in out:
        if isinstance(item, Exception):
            continue
        if item.get("text"):
            pages.append(item)
    return pages

def _sources_to_block(sources: list[dict]) -> str:
    lines = []
    for i, s in enumerate(sources, start=1):
        title = s.get("title") or s.get("url")
        lines.append(f"[{i}] {title} — {s.get('url')}")
    return "\n".join(lines)

def _build_corpus(sources: list[dict]) -> str:
    chunks = []
    for i, s in enumerate(sources, start=1):
        t = (s.get("text") or "").strip()
        if not t:
            continue
        chunks.append(f"SOURCE [{i}]\nURL: {s.get('url')}\nTITLE: {s.get('title')}\nTEXT:\n{t}\n")
    return "\n\n".join(chunks)

async def _synthesize(llm: OllamaClient, model: str, question: str, strategy: str, sources: list[dict]) -> str:
    corpus = _build_corpus(sources)
    src_list = _sources_to_block(sources)
    sys = SYSTEM_COMPARE if strategy == "compare" else SYSTEM_SYNTHESIS
    user = f"""QUESTION: {question}

SOURCES (for citations):
{src_list}

SOURCE TEXTS:
{corpus}

Write the answer now."""
    return await llm.complete_text(model=model, system=sys, user=user, temperature=0.2)

async def _find_gaps(llm: OllamaClient, model: str, question: str, current_answer: str, sources: list[dict]) -> tuple[list[str], list[str]]:
    src_list = _sources_to_block(sources)
    user = f"""QUESTION: {question}

CURRENT ANSWER:
{current_answer}

SOURCES:
{src_list}

Identify gaps and propose follow-up queries."""
    out = await llm.complete_text(model=model, system=SYSTEM_GAP_FINDER, user=user, temperature=0.2)
    data = _safe_json(out)
    gaps = [g.strip() for g in data.get("gaps", []) if isinstance(g, str) and g.strip()]
    fq = [q.strip() for q in data.get("followup_queries", []) if isinstance(q, str) and q.strip()]
    return gaps[:8], fq[:8]

def _dedup_by_url(items: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for it in items:
        u = it.get("url","")
        if not u or u in seen:
            continue
        seen.add(u)
        out.append(it)
    return out

async def run_research(req: ResearchRequest) -> ResearchResponse:
    llm = OllamaClient()
    model = req.model or settings.OLLAMA_MODEL

    queries, plan = await _generate_queries(llm, model, req.question, req.strategy, req.depth)

    all_sources: list[dict] = []
    answer = ""
    gaps: list[str] = []

    for step in range(1, req.depth + 1):
        # pick queries per step
        step_queries = queries if step == 1 else (queries[:2] + followup_queries)  # type: ignore[name-defined]

        # search in parallel
        search_tasks = [asyncio.create_task(ddg_search(q, max_results=max(3, req.max_sources // len(step_queries)))) for q in step_queries]
        results_nested = await asyncio.gather(*search_tasks, return_exceptions=True)

        results = []
        for rn in results_nested:
            if isinstance(rn, Exception):
                continue
            results.extend(rn)

        results = _dedup_by_url(results)[: req.max_sources]

        pages = await _fetch_sources(results, max_parallel=settings.MAX_PARALLEL_FETCH)
        pages = _dedup_by_url(pages)

        # score credibility
        src_objs: list[Source] = []
        for p in pages:
            hscore, hnotes = heuristic_score(p["url"], p.get("title",""))
            p["credibility"] = hscore
            p["notes"] = hnotes
            src_objs.append(Source(title=p.get("title") or p["url"], url=p["url"], credibility=hscore, notes=hnotes))

        # optionally LLM credibility scoring
        if req.llm_credibility:
            for p in pages:
                score, notes = await _llm_score_source(llm, model, p.get("title",""), p["url"], None)
                p["credibility"] = score
                p["notes"] = notes

        # keep sources across steps
        all_sources.extend(pages)
        all_sources = _dedup_by_url(all_sources)[: max(10, req.max_sources * req.depth)]

        # synthesize using only current sources (or all_sources)
        answer = await _synthesize(llm, model, req.question, req.strategy, all_sources)

        if step < req.depth and req.strategy in ("deep", "compare"):
            gaps, followup_queries = await _find_gaps(llm, model, req.question, answer, all_sources)

    # final source list for response
    final_sources = []
    for s in all_sources[: req.max_sources * req.depth]:
        score = s.get("credibility")
        final_sources.append(Source(
            title=s.get("title") or s.get("url"),
            url=s.get("url"),
            snippet=None,
            credibility=score if req.credibility else None,
            notes=s.get("notes") if req.credibility else None,
        ))

    meta = {
        "plan": plan,
        "gaps": gaps,
        "queries_used": queries,
        "sources_collected": len(all_sources),
    }

    # format output
    if req.format == "json":
        payload = {
            "question": req.question,
            "answer_markdown": answer,
            "sources": [s.model_dump() for s in final_sources],
            "meta": meta,
        }
        out = render_json(payload)
    elif req.format == "html":
        # minimal md -> html conversion (very basic). For richer output you can add markdown-it.
        content_html = "<pre>" + answer.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;") + "</pre>"
        out = render_html(
            title=req.question,
            content_html=content_html,
            meta={"strategy": req.strategy, "depth": req.depth, "model": model},
            sources=[s.model_dump() for s in final_sources],
        )
    else:
        out = render_markdown(answer)

    return ResearchResponse(
        question=req.question,
        strategy=req.strategy,
        depth=req.depth,
        model=model,
        output_format=req.format,
        answer=out,
        sources=final_sources,
        meta=meta,
    )

async def stream_research(
    question: str,
    strategy: str,
    depth: int,
    max_sources: int,
    out_format: str,
    credibility: bool,
    model: str | None,
) -> AsyncGenerator[bytes, None]:
    req = ResearchRequest(
        question=question,
        strategy=strategy, depth=depth,
        max_sources=max_sources,
        format=out_format, credibility=credibility,
        model=model,
    )
    yield sse("start", {"question": question, "strategy": strategy, "depth": depth})

    llm = OllamaClient()
    use_model = req.model or settings.OLLAMA_MODEL

    queries, plan = await _generate_queries(llm, use_model, req.question, req.strategy, req.depth)
    yield sse("plan", {"plan": plan, "queries": queries})

    all_sources: list[dict] = []
    answer = ""
    gaps: list[str] = []
    followup_queries: list[str] = []

    for step in range(1, req.depth + 1):
        step_queries = queries if step == 1 else (queries[:2] + followup_queries)
        yield sse("step", {"step": step, "queries": step_queries})

        # parallel search
        search_tasks = [asyncio.create_task(ddg_search(q, max_results=max(3, req.max_sources // len(step_queries)))) for q in step_queries]
        results_nested = await asyncio.gather(*search_tasks, return_exceptions=True)

        results = []
        for rn in results_nested:
            if isinstance(rn, Exception):
                continue
            results.extend(rn)
        results = _dedup_by_url(results)[: req.max_sources]
        yield sse("search_done", {"step": step, "results": len(results)})

        pages = await _fetch_sources(results, max_parallel=settings.MAX_PARALLEL_FETCH)
        pages = _dedup_by_url(pages)
        yield sse("fetch_done", {"step": step, "pages": len(pages)})

        for p in pages:
            hscore, hnotes = heuristic_score(p["url"], p.get("title",""))
            p["credibility"] = hscore
            p["notes"] = hnotes

        all_sources.extend(pages)
        all_sources = _dedup_by_url(all_sources)[: max(10, req.max_sources * req.depth)]
        yield sse("sources", {"total_sources": len(all_sources)})

        answer = await _synthesize(llm, use_model, req.question, req.strategy, all_sources)
        yield sse("draft", {"step": step, "chars": len(answer)})

        if step < req.depth and req.strategy in ("deep", "compare"):
            gaps, followup_queries = await _find_gaps(llm, use_model, req.question, answer, all_sources)
            yield sse("gaps", {"step": step, "gaps": gaps, "followup_queries": followup_queries})

    # final payload
    final_sources = []
    for s in all_sources[: req.max_sources * req.depth]:
        final_sources.append({
            "title": s.get("title") or s.get("url"),
            "url": s.get("url"),
            "credibility": s.get("credibility") if credibility else None,
            "notes": s.get("notes") if credibility else None,
        })

    meta = {"plan": plan, "queries_used": queries, "gaps": gaps, "sources_collected": len(all_sources)}

    if out_format == "json":
        answer_out: Any = {"answer_markdown": answer, "sources": final_sources, "meta": meta}
    elif out_format == "html":
        answer_out = "<pre>" + answer.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;") + "</pre>"
    else:
        answer_out = answer

    yield sse("final", {
        "question": req.question,
        "strategy": req.strategy,
        "depth": req.depth,
        "model": use_model,
        "format": out_format,
        "answer": answer_out,
        "sources": final_sources,
        "meta": meta,
    })
    yield sse("done", {"ok": True})
