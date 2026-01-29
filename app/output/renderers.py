import json
from jinja2 import Template

HTML_TEMPLATE = Template("""
<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>Research Report</title>
  <style>
    body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; margin: 24px; line-height: 1.4; }
    .meta { color: #555; margin-bottom: 12px; }
    .sources { margin-top: 18px; }
    li { margin: 6px 0; }
    code, pre { background: #f6f6f6; padding: 2px 6px; border-radius: 6px; }
    pre { padding: 12px; overflow: auto; }
  </style>
</head>
<body>
  <h1>{{ title }}</h1>
  <div class="meta">
    <div><b>Strategy:</b> {{ strategy }} | <b>Depth:</b> {{ depth }} | <b>Model:</b> {{ model }}</div>
  </div>
  <div class="content">
    {{ content | safe }}
  </div>

  <h2>Sources</h2>
  <ol class="sources">
    {% for s in sources %}
      <li>
        <a href="{{ s.url }}">{{ s.title }}</a>
        {% if s.credibility is not none %}
          — <i>credibility:</i> {{ "%.2f"|format(s.credibility) }}
        {% endif %}
      </li>
    {% endfor %}
  </ol>
</body>
</html>
""")

def render_markdown(answer_md: str) -> str:
    return answer_md

def render_json(payload: dict) -> dict:
    return payload

def render_html(title: str, content_html: str, meta: dict, sources: list[dict]) -> str:
    return HTML_TEMPLATE.render(
        title=title,
        content=content_html,
        strategy=meta.get("strategy"),
        depth=meta.get("depth"),
        model=meta.get("model"),
        sources=sources,
    )
