from pydantic import BaseModel, Field
from typing import Literal, Any

Strategy = Literal["broad", "deep", "compare"]
OutFormat = Literal["markdown", "json", "html"]

class ResearchRequest(BaseModel):
    question: str = Field(..., min_length=5, max_length=5000)
    strategy: Strategy = "broad"
    depth: int = Field(1, ge=1, le=5)
    max_sources: int = Field(8, ge=3, le=20)
    format: OutFormat = "markdown"
    credibility: bool = False
    model: str | None = None
    llm_credibility: bool = False

class Source(BaseModel):
    title: str
    url: str
    snippet: str | None = None
    credibility: float | None = None
    notes: str | None = None

class ResearchResponse(BaseModel):
    question: str
    strategy: Strategy
    depth: int
    model: str
    output_format: OutFormat
    answer: str | dict[str, Any]
    sources: list[Source]
    meta: dict[str, Any] = {}
