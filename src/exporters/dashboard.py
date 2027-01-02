"""Static editorial dashboard (output/dashboard.html).

The page reads ``index.json`` when served over HTTP (GitHub Pages / ``python -m
http.server``) and falls back to an embedded copy of the same data when opened from the
file system. Article HTML is embedded only after nh3 sanitisation and is previewed in a
``sandbox=""`` iframe (no scripts). No secrets or internal data are embedded.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.core.config import AppConfig
from src.exporters.dashboard_md import write_markdown_dashboard
from src.utils.fileio import atomic_write_text

TEMPLATE = Path(__file__).resolve().parent / "templates" / "dashboard.html"
PLACEHOLDER = "__EMBEDDED_DATA__"
MAX_EMBED_HTML_BYTES = 3_000_000


def safe_json_for_html(data: Any) -> str:
    """JSON that cannot break out of a <script type="application/json"> element."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return (text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def build_dashboard(config: AppConfig, index: dict[str, Any]) -> str:
    output = config.path("output_dir")
    html_map: dict[str, str] = {}
    budget = MAX_EMBED_HTML_BYTES
    for article in index.get("articles", []):
        rel = (article.get("files") or {}).get("article.html")
        if not rel:
            continue
        path = (output / rel).resolve()
        if output.resolve() not in path.parents or not path.exists():
            continue
        content = path.read_text(encoding="utf-8")
        if len(content.encode("utf-8")) > budget:
            break
        budget -= len(content.encode("utf-8"))
        html_map[article["id"]] = content
    template = TEMPLATE.read_text(encoding="utf-8")
    return template.replace(PLACEHOLDER, safe_json_for_html({"index": index, "html": html_map}))


def write_dashboard(config: AppConfig, index: dict[str, Any]) -> Path:
    """Write output/dashboard.html and the Markdown dashboard (output/README.md); return the HTML path."""
    path = config.path("dashboard_file")
    atomic_write_text(path, build_dashboard(config, index))
    write_markdown_dashboard(config, index)
    return path
