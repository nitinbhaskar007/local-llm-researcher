import json
from typing import Any, Dict

def sse(event: str, data: Dict[str, Any]) -> bytes:
    payload = json.dumps(data, ensure_ascii=False)
    # SSE format: event + data + blank line
    return f"event: {event}\ndata: {payload}\n\n".encode("utf-8")
