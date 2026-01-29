import httpx
from app.settings import settings

class OllamaClient:
    def __init__(self, base_url: str | None = None, timeout_s: int | None = None):
        self.base_url = (base_url or settings.OLLAMA_BASE_URL).rstrip("/")
        self.timeout = httpx.Timeout(timeout_s or settings.HTTP_TIMEOUT_S)

    async def chat(self, model: str, messages: list[dict], temperature: float = 0.2, stream: bool = False):
        url = f"{self.base_url}/api/chat"
        payload = {
            "model": model,
            "messages": messages,
            "options": {"temperature": temperature},
            "stream": stream,
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            if stream:
                async with client.stream("POST", url, json=payload) as r:
                    r.raise_for_status()
                    async for line in r.aiter_lines():
                        if not line:
                            continue
                        yield line
            else:
                r = await client.post(url, json=payload)
                r.raise_for_status()
                return r.json()

    async def complete_text(self, model: str, system: str, user: str, temperature: float = 0.2) -> str:
        resp = await self.chat(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=temperature,
            stream=False,
        )
        return (resp.get("message") or {}).get("content", "").strip()
