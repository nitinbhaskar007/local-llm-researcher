import httpx
from bs4 import BeautifulSoup
from app.settings import settings

def _clean_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    # remove script/style/nav/footer
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav", "aside"]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)
    # collapse excessive blank lines
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return "\n".join(lines)

async def fetch_page(url: str) -> dict:
    headers = {"User-Agent": settings.USER_AGENT}
    timeout = httpx.Timeout(settings.HTTP_TIMEOUT_S)
    async with httpx.AsyncClient(timeout=timeout, headers=headers, follow_redirects=True) as client:
        r = await client.get(url)
        r.raise_for_status()
        html = r.text
    text = _clean_text(html)
    text = text[: settings.MAX_FETCH_CHARS]
    return {"url": url, "text": text}
