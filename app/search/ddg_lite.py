import httpx
from bs4 import BeautifulSoup
from urllib.parse import quote_plus
from app.settings import settings

DDG_LITE = "https://lite.duckduckgo.com/lite/"

async def ddg_search(query: str, max_results: int = 8) -> list[dict]:
    """DuckDuckGo Lite HTML search (no API keys)."""
    params = {"q": query}
    headers = {"User-Agent": settings.USER_AGENT}
    timeout = httpx.Timeout(settings.HTTP_TIMEOUT_S)

    async with httpx.AsyncClient(timeout=timeout, headers=headers, follow_redirects=True) as client:
        r = await client.get(DDG_LITE, params=params)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "lxml")

        results = []
        # DDG lite uses result links in <a class="result-link"> (may change; keep simple)
        for a in soup.select("a.result-link"):
            url = a.get("href")
            title = a.get_text(" ", strip=True)
            if not url or not title:
                continue
            results.append({"title": title, "url": url})
            if len(results) >= max_results:
                break

        # fallback selector if DDG changes
        if not results:
            for a in soup.find_all("a"):
                href = a.get("href", "")
                txt = a.get_text(" ", strip=True)
                if href.startswith("http") and txt and len(txt) > 12:
                    results.append({"title": txt[:200], "url": href})
                if len(results) >= max_results:
                    break

        return results
