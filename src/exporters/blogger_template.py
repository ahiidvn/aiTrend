"""Analyse a Blogger template (XML backup or live page HTML) to learn which CSS classes
really exist, so config/blogger.yaml never relies on invented classes (spec §15)."""

from __future__ import annotations

import re
from typing import Any

from src.core.config import BloggerConfig

_STYLE = re.compile(r"<b:skin[^>]*>(.*?)</b:skin>|<style[^>]*>(.*?)</style>", re.S | re.I)
_SCRIPT = re.compile(r"<script[^>]*>(.*?)</script>", re.S | re.I)
_CLASS_SELECTOR = re.compile(r"(?<![\w-])\.([A-Za-z_][\w-]*)")
_COMPOUND = re.compile(r"\.([A-Za-z_][\w-]*)\.([A-Za-z_][\w-]*)")
_JS_MAP = re.compile(r"\b(LANG|PROMPT|TEXT)\s*=\s*\{([^}]*)\}")
_JS_KEYS = re.compile(r"['\"]?([A-Za-z0-9_+#-]+)['\"]?\s*:")
_CDATA = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.S)


def analyze_template(source: str) -> dict[str, Any]:
    text = _CDATA.sub(lambda m: m.group(1), source)
    css = "\n".join((a or b) for a, b in _STYLE.findall(text))
    css = re.sub(r"url\([^)]*\)", "", css)
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    scripts = "\n".join(_SCRIPT.findall(text))
    classes = set(_CLASS_SELECTOR.findall(css))
    classes |= set(re.findall(r"className\s*=\s*['\"]([\w -]+)['\"]", scripts))
    classes = {c for chunk in classes for c in chunk.split()}
    maps: dict[str, list[str]] = {}
    for name, body in _JS_MAP.findall(scripts):
        maps[name] = sorted(set(_JS_KEYS.findall(body)))
    compounds = sorted({f"{a} {b}" for a, b in _COMPOUND.findall(css)})
    callouts = [c for c in compounds if c.split()[0] in ("callout", "notification-box", "note", "alert")]
    return {
        "classes": sorted(classes),
        "class_count": len(classes),
        "code_languages": maps.get("LANG", []),
        "prompt_tokens": maps.get("PROMPT", []),
        "text_tokens": maps.get("TEXT", []),
        "callout_classes": callouts,
        "table_wrapper_auto": "table-wrap" in text and bool(re.search(r"\$\$\(['\"]table['\"]", scripts)),
        "internal_links_auto": "inlinks" in text and "insertAdjacentHTML" in scripts,
        "code_block_hint": (re.search(r"Code block:\s*([^*]+)\*/", scripts) or [None, None])[1],
    }


def compare_with_config(analysis: dict[str, Any], config: BloggerConfig) -> dict[str, Any]:
    template_classes = set(analysis["classes"]) | set(analysis["code_languages"]) | \
        set(analysis["prompt_tokens"]) | set(analysis["text_tokens"])
    used = config.used_classes()
    missing = sorted(c for c in used if c not in template_classes)
    suggestion = {
        "template": {"verified_classes": sorted(used - set(missing))},
        "code_blocks": {"languages": {lang: lang for lang in analysis["code_languages"]}},
        "callouts": {"mapping_candidates": analysis["callout_classes"]},
        "tables": {"wrapper_class": None if analysis["table_wrapper_auto"] else "table-wrap?"},
        "internal_links_block": {"insert": not analysis["internal_links_auto"]},
    }
    return {"classes_used_by_config": sorted(used), "missing_in_template": missing, "suggestion": suggestion}
