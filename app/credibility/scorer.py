from urllib.parse import urlparse

DEFAULT_TRUSTED = {
    "docs", "documentation", "developer", "blog",
}
HIGH_QUALITY_DOMAINS = {
    "arxiv.org", "acm.org", "ieee.org", "nature.com", "science.org",
    "openai.com", "huggingface.co", "pytorch.org", "kubernetes.io",
    "docs.vllm.ai", "github.com",
}

def heuristic_score(url: str, title: str = "") -> tuple[float, str]:
    """Return (score 0..1, notes). Simple heuristics; customize freely."""
    try:
        p = urlparse(url)
        host = (p.netloc or "").lower()
        score = 0.35
        notes = []

        if p.scheme == "https":
            score += 0.10
            notes.append("https")
        if any(host.endswith(d) for d in HIGH_QUALITY_DOMAINS):
            score += 0.35
            notes.append("high_quality_domain")
        if "wikipedia.org" in host:
            score += 0.15
            notes.append("reference_source")
        if any(k in (title or "").lower() for k in DEFAULT_TRUSTED):
            score += 0.05
            notes.append("doc_like_title")
        if any(bad in host for bad in ["blogspot", "medium.com"]):
            score -= 0.05
            notes.append("mixed_quality_platform")

        score = max(0.0, min(1.0, score))
        return score, ", ".join(notes) if notes else "heuristic"
    except Exception:
        return 0.3, "heuristic_fallback"
