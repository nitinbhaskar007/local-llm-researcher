# Local LLM Researcher (Ollama, no external API keys)

A **fully local** research assistant that:
- runs an LLM via **Ollama**
- performs **iterative research loops** (identify gaps → generate follow-up queries → search again)
- does **parallel** web search + page fetch
- produces **Markdown / JSON / HTML**
- includes **proper citations (URLs)**
- optionally does **credibility scoring**

> ✅ No external LLM API keys required.  
> 🌐 It still uses the public web for sources (DuckDuckGo lite + page fetch), but **no search API keys**.

---

## 1) Prereqs

### Install Ollama + pull a model
- Install: https://ollama.com
- Pull a model (example):
```bash
ollama pull llama3.1
```

Make sure Ollama is running:
```bash
curl http://localhost:11434/api/tags
```

---

## 2) Run (FastAPI server)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate

pip install -U pip
pip install -e .

uvicorn app.main:app --reload --port 8080
```

Open docs:
- http://localhost:8080/docs

---

## 3) Try it

### Simple JSON response
```bash
curl -s http://localhost:8080/v1/research \
  -H "Content-Type: application/json" \
  -d '{
    "question": "Compare vLLM vs TGI for self-hosting LLMs.",
    "strategy": "compare",
    "depth": 2,
    "max_sources": 8,
    "format": "markdown",
    "credibility": true,
    "model": "llama3.1"
  }'
```

### Streaming progress (Server-Sent Events)
```bash
curl -N "http://localhost:8080/v1/research/stream?question=What%20is%20RAG%20and%20how%20to%20evaluate%20it%3F&strategy=deep&depth=2&format=markdown&model=llama3.1"
```

---

## 4) CLI

```bash
llmr research "What is RAG and how do you evaluate it?" --strategy deep --depth 2 --format markdown --model llama3.1
```

---

## 5) Configuration

Env vars (optional):
- `OLLAMA_BASE_URL` (default: `http://localhost:11434`)
- `OLLAMA_MODEL` (default: `llama3.1`)
- `HTTP_TIMEOUT_S` (default: 25)
- `MAX_FETCH_CHARS` (default: 25000)

---

## Notes / limitations
- DuckDuckGo lite HTML parsing can occasionally change; if that happens, update `app/search/ddg_lite.py` selectors.
- Credibility scoring is heuristic by default; you can also enable LLM-based scoring.



Below is the **end-to-end flow** of the project and what **each component does**, starting from the main entry (`app/main.py`) and going all the way down to the search/fetch/LLM/outputs.

---

## 0) Big picture: what happens in one request

**Input:** a research question + knobs (strategy, depth, max sources, output format, credibility).
**Output:** a final report (Markdown/JSON/HTML) + a list of sources (URLs) + optional credibility scores.

Core loop (iterative research):

1. LLM generates a **plan + search queries**
2. For each iteration (depth):

   * run **web searches** (DuckDuckGo lite) for those queries
   * **fetch pages** in parallel and extract clean text
   * (optional) **score source credibility**
   * LLM **synthesizes** an answer using only fetched source text + adds citations like `[1]`
   * if strategy is deep/compare and more iterations remain:
     LLM identifies **gaps** and generates **follow-up queries**
3. Render output in the requested format

---

# 1) Main entry: `app/main.py`

### What it contains

* Creates the FastAPI app: `app = FastAPI(...)`
* Defines API endpoints:

  * `GET /healthz`
  * `POST /v1/research`
  * `GET /v1/research/stream` (SSE streaming)

### Request flow (non-streaming)

**`POST /v1/research`** receives a JSON payload that matches `ResearchRequest`:

```json
{
  "question": "...",
  "strategy": "broad|deep|compare",
  "depth": 1..5,
  "max_sources": 3..20,
  "format": "markdown|json|html",
  "credibility": true/false,
  "model": "llama3.1",
  "llm_credibility": true/false
}
```

Then it calls:

* `run_research(req)` from `app/research/runner.py`

It returns:

* `ResearchResponse` (answer + sources + meta)

### Request flow (streaming)

**`GET /v1/research/stream`** is a streaming version:

* It calls `stream_research(...)` from `runner.py`
* It returns **Server-Sent Events (SSE)** chunks with events like:

  * `start`, `plan`, `step`, `search_done`, `fetch_done`, `draft`, `gaps`, `final`, `done`

---

# 2) Data contracts: `app/models.py`

This defines all your request/response shapes.

### Key models

* `ResearchRequest`: what the client sends
* `ResearchResponse`: what the server returns
* `Source`: represents one result source (title, url, credibility score, notes)

Why this matters:

* Keeps the API stable
* Lets FastAPI auto-generate `/docs` swagger UI

---

# 3) Configuration: `app/settings.py`

This is where runtime config comes from (env vars optional).

### Important settings

* `OLLAMA_BASE_URL` (default `http://localhost:11434`)
* `OLLAMA_MODEL` (default `llama3.1`)
* `HTTP_TIMEOUT_S`
* `MAX_FETCH_CHARS` (caps how much text is fed into the LLM per page)
* `MAX_PARALLEL_FETCH` (limits concurrency)
* `USER_AGENT` (used for HTTP calls)

---

# 4) Orchestration brain: `app/research/runner.py`

This is the **core pipeline**.

## 4.1 `run_research(req)`

This is used by `POST /v1/research`.

### Step-by-step internal flow

1. **Initialize**

   * `llm = OllamaClient()`
   * choose model: `req.model or settings.OLLAMA_MODEL`

2. **Query generation**

   * Calls `_generate_queries(...)`
   * LLM returns JSON like:

     ```json
     { "queries": ["..."], "plan": "..." }
     ```

3. **Iterate for `depth` steps**
   For each iteration `step = 1..depth`:

   **A) Choose queries for this step**

   * Step 1 uses initial queries
   * Next steps mix initial + follow-up queries (generated from gaps)

   **B) Parallel web search**

   * Runs multiple `ddg_search(query)` concurrently

   **C) Dedup + cap**

   * `_dedup_by_url()` removes duplicates
   * slice to `req.max_sources`

   **D) Parallel page fetch**

   * `_fetch_sources()` fetches pages concurrently using `fetch_page(url)`
   * output is a list of `{title, url, text}`

   **E) Credibility scoring (optional)**

   * Always computes heuristic score for internal storage
   * If `req.llm_credibility` is true:

     * calls `_llm_score_source()` (LLM returns `{score, notes}`)

   **F) Synthesis**

   * Calls `_synthesize(...)`
   * It builds a “corpus” of source texts:

     ```
     SOURCE [1] URL... TEXT...
     SOURCE [2] ...
     ```
   * LLM is instructed to:

     * use only provided sources
     * cite using `[1] [2] ...`

   **G) Gap finding (deep/compare strategies)**

   * If not last iteration and strategy is `deep` or `compare`
   * Calls `_find_gaps(...)`
   * LLM returns JSON:

     ```json
     { "gaps": [...], "followup_queries": [...] }
     ```

4. **Final rendering**
   Based on `req.format`:

   * `markdown`: returns the markdown string
   * `json`: returns a dict payload
   * `html`: wraps answer into a simple HTML template

5. **Return `ResearchResponse`**
   Includes:

   * `answer` (format-specific)
   * `sources` list (with optional credibility)
   * `meta`: plan, gaps, queries used, total sources collected

---

## 4.2 `stream_research(...)`

Same pipeline as `run_research`, but yields progress events.

### How SSE output is constructed

Uses `app/utils/sse.py`:

* `sse(event, data)` → converts to:

  ```
  event: plan
  data: {"queries":[...],"plan":"..."}
  ```

### Useful events for UI

* `plan`: shows initial plan + generated queries
* `step`: which iteration + queries being used
* `search_done`: number of results found
* `fetch_done`: number of pages fetched successfully
* `draft`: answer draft length
* `gaps`: shows gaps + follow-up queries
* `final`: returns full final output + sources + meta

---

# 5) LLM integration: `app/llm/ollama.py`

### `OllamaClient.chat(...)`

Calls Ollama endpoint:

* `POST {OLLAMA_BASE_URL}/api/chat`

Supports:

* non-streaming: returns parsed JSON
* streaming: yields each line as it arrives

### `complete_text(...)`

Convenience wrapper:

* takes `system` prompt + `user` message
* returns the final text output (string)

This is what `runner.py` uses everywhere.

---

# 6) Web search: `app/search/ddg_lite.py`

### `ddg_search(query, max_results)`

* Queries DuckDuckGo Lite: `https://lite.duckduckgo.com/lite/?q=...`
* Parses HTML using BeautifulSoup
* Extracts links + titles

**Important:** DDG lite HTML can change.
The code includes:

* primary selector: `a.result-link`
* fallback: generic scan of all `<a>` tags

Returns:

```python
[{"title": "...", "url": "https://..."}]
```

---

# 7) Page fetching + text extraction: `app/fetcher/pages.py`

### `fetch_page(url)`

* Uses httpx to fetch URL
* `_clean_text(html)` removes:

  * script/style/noscript/header/footer/nav/aside
* Converts to plain text lines
* Cuts to `MAX_FETCH_CHARS`

Returns:

```python
{"url": url, "text": "cleaned text..."}
```

This is what becomes the “evidence” the LLM is allowed to use.

---

# 8) Credibility scoring: `app/credibility/scorer.py`

### `heuristic_score(url, title)`

Simple scoring (0..1) based on:

* HTTPS
* domain heuristics (github.com, arxiv.org, docs sites, etc.)
* platforms with mixed quality reduce score slightly

Returns:

* `(score, notes)`

There’s also **LLM credibility scoring** in `runner.py` if you turn on `llm_credibility`.

---

# 9) Output renderers: `app/output/renderers.py`

### Markdown

* returned as-is

### JSON

* returns a structured dict (useful for UIs)

### HTML

* a simple Jinja2 template:

  * report content
  * sources list at bottom
  * shows credibility score if present

(HTML output is intentionally basic; you can upgrade later to real Markdown→HTML.)

---

# 10) Prompts: `app/research/prompts.py`

Defines system prompts used by the LLM:

* `SYSTEM_QUERY_GEN`: generate queries + plan (JSON only)
* `SYSTEM_SYNTHESIS`: write report grounded in sources, cite `[n]`
* `SYSTEM_GAP_FINDER`: identify gaps + follow-up queries (JSON only)
* `SYSTEM_COMPARE`: comparative analysis with table + recommendation
* `SYSTEM_CREDIBILITY_LLM`: strict credibility scoring output as JSON

These prompts control behavior across the entire pipeline.

---

# 11) CLI: `app/cli.py`

Adds a local CLI:

* `llmr research "question" --strategy deep --depth 2 ...`

Internally:

* builds `ResearchRequest`
* calls `run_research(req)`
* prints answer + sources

---

# 12) Docker (optional)

* `Dockerfile` builds the API container
* `docker-compose.yml` runs API and expects Ollama on host:

  * `OLLAMA_BASE_URL=http://host.docker.internal:11434`

---

## One concrete example flow (depth=2, strategy=deep)

1. `/v1/research` receives request
2. `runner.run_research`:

   * `_generate_queries` → 5–8 web queries
3. Step 1:

   * DDG search in parallel
   * fetch top pages in parallel
   * synthesize answer with citations
   * find gaps → follow-up queries
4. Step 2:

   * search follow-up queries
   * fetch more pages
   * synthesize improved final answer
5. render output + return response

---

If you want, paste one of your intended “research modes” (broad/deep/compare) and I’ll tell you **exactly which functions execute in which order** with the expected SSE events and what a UI would show at each step.
