from fastapi import FastAPI, Query
from fastapi.responses import StreamingResponse
from app.models import ResearchRequest, ResearchResponse
from app.research.runner import run_research, stream_research

app = FastAPI(title="Local LLM Researcher", version="0.1.0")

@app.get("/healthz")
def healthz():
    return {"ok": True}

@app.post("/v1/research", response_model=ResearchResponse)
async def research(req: ResearchRequest):
    return await run_research(req)

@app.get("/v1/research/stream")
async def research_stream(
    question: str = Query(..., min_length=5),
    strategy: str = Query("broad"),
    depth: int = Query(1, ge=1, le=5),
    max_sources: int = Query(8, ge=3, le=20),
    format: str = Query("markdown"),
    credibility: bool = Query(False),
    model: str | None = Query(None),
):
    async def gen():
        async for chunk in stream_research(
            question=question,
            strategy=strategy,
            depth=depth,
            max_sources=max_sources,
            out_format=format,
            credibility=credibility,
            model=model,
        ):
            yield chunk
    return StreamingResponse(gen(), media_type="text/event-stream")
