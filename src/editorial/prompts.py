"""Prompt library: one Markdown file per stage, rendered with a sandboxed Jinja2 env.

File format::

    ---
    stage: expert_writer
    output: markdown | json
    schema: ModelName          # optional
    max_output_tokens: 9000
    temperature: 0.7
    ---
    <!-- system -->
    ...system prompt template...
    <!-- user -->
    ...user prompt template...

Untrusted data is only ever passed as *variables*; Jinja never re-renders variable
contents, so "{{ ... }}" inside collected text is inert.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from jinja2 import StrictUndefined
from jinja2.sandbox import SandboxedEnvironment

from src.core.errors import ConfigError

STAGE_FILES = {
    "topic_analyst": "topic-analyst.md",
    "researcher": "researcher.md",
    "editorial_strategist": "editorial-strategist.md",
    "expert_writer": "expert-writer.md",
    "critical_reviewer": "critical-reviewer.md",
    "seo_editor": "seo-editor.md",
    "quality_reviewer": "quality-reviewer.md",
}
_FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)
_SPLIT = re.compile(r"^<!--\s*(system|user)\s*-->\s*$", re.M | re.I)


@dataclass
class PromptTemplate:
    name: str
    meta: dict[str, Any]
    system: str
    user: str

    @property
    def output(self) -> str:
        return str(self.meta.get("output", "json"))

    @property
    def max_output_tokens(self) -> int:
        return int(self.meta.get("max_output_tokens", 4000))

    @property
    def temperature(self) -> float | None:
        value = self.meta.get("temperature")
        return float(value) if value is not None else None


@dataclass
class RenderedPrompt:
    system: str
    user: str
    meta: dict[str, Any] = field(default_factory=dict)


def parse_prompt_file(path: Path) -> PromptTemplate:
    raw = path.read_text(encoding="utf-8")
    meta: dict[str, Any] = {}
    match = _FRONT.match(raw)
    if match:
        meta = yaml.safe_load(match.group(1)) or {}
        raw = raw[match.end():]
    parts = _SPLIT.split(raw)
    sections: dict[str, str] = {}
    # parts = [preamble, "system", text, "user", text]
    for index in range(1, len(parts) - 1, 2):
        sections[parts[index].lower()] = parts[index + 1].strip()
    if "system" not in sections or "user" not in sections:
        raise ConfigError(f"Prompt {path.name} thiếu phần <!-- system --> hoặc <!-- user -->")
    return PromptTemplate(name=path.stem, meta=meta, system=sections["system"], user=sections["user"])


class PromptLibrary:
    def __init__(self, prompts_dir: Path):
        self.dir = Path(prompts_dir)
        self.env = SandboxedEnvironment(
            undefined=StrictUndefined, autoescape=False, trim_blocks=False, lstrip_blocks=False,
            keep_trailing_newline=False,
        )
        self.templates: dict[str, PromptTemplate] = {}
        for stage, filename in STAGE_FILES.items():
            path = self.dir / filename
            if not path.exists():
                raise ConfigError(f"Thiếu tệp prompt bắt buộc: {path}")
            self.templates[stage] = parse_prompt_file(path)
        persona_path = self.dir / "editorial-persona.md"
        if not persona_path.exists():
            raise ConfigError(f"Thiếu hồ sơ biên tập: {persona_path}")
        self.persona = persona_path.read_text(encoding="utf-8").strip()
        rules_path = self.dir / "shared-rules.md"
        self.shared_rules = rules_path.read_text(encoding="utf-8").strip() if rules_path.exists() else ""

    def template(self, stage: str) -> PromptTemplate:
        return self.templates[stage]

    def _render(self, source: str, context: dict[str, Any]) -> str:
        text = self.env.from_string(source).render(**context)
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    def base_context(self, extra: dict[str, Any]) -> dict[str, Any]:
        return {"persona": self.persona, "shared_rules": self.shared_rules, **extra}

    def render(self, stage: str, context: dict[str, Any]) -> RenderedPrompt:
        tpl = self.templates[stage]
        ctx = self.base_context(context)
        return RenderedPrompt(self._render(tpl.system, ctx), self._render(tpl.user, ctx), dict(tpl.meta))

    def render_combined(self, stages: list[str], context: dict[str, Any], *, combined_schema: str,
                        user_stage: str, extra_user: str = "") -> RenderedPrompt:
        """Economy mode: several stages answered in ONE request, each keeping its own
        structured output under its stage key (validated separately afterwards)."""
        ctx = self.base_context({**context, "shared_rules": ""})
        blocks = [self.shared_rules,
                  "Bạn thực hiện lần lượt nhiều giai đoạn biên tập trong cùng một lượt trả lời. "
                  "Mỗi giai đoạn có tiêu chuẩn riêng; kết quả của giai đoạn trước là đầu vào của giai "
                  "đoạn sau."]
        for number, stage in enumerate(stages, start=1):
            blocks.append(f"# GIAI ĐOẠN {number}: {stage}\n\n" + self._render(self.templates[stage].system, ctx))
        user = self._render(self.templates[user_stage].user, {**ctx, "schema": combined_schema})
        if extra_user:
            user += "\n\n" + extra_user.strip()
        user += (
            "\n\n## Định dạng đầu ra cho chế độ gộp (thay thế yêu cầu đầu ra ở trên)\n"
            "Trả về MỘT đối tượng JSON có đúng các khóa: " + ", ".join(f'"{s}"' for s in stages)
            + ". Giá trị của mỗi khóa là đối tượng JSON theo đúng mẫu \"Định dạng đầu ra\" của giai đoạn tương "
            "ứng (đã nêu trong phần chỉ dẫn), đồng thời tuân thủ mọi quy tắc và danh sách tự kiểm tra của giai "
            "đoạn đó. Mẫu tổng thể:\n" + combined_schema
        )
        meta = {
            "output": "json",
            "max_output_tokens": sum(self.templates[s].max_output_tokens for s in stages),
            "temperature": min((self.templates[s].temperature or 0.3) for s in stages),
        }
        return RenderedPrompt("\n\n".join(b for b in blocks if b), user, meta)


def load_samples(samples_dir: Path, max_chars: int) -> str:
    """Concatenate owner-provided style samples up to ``max_chars``."""
    folder = Path(samples_dir)
    if not folder.exists() or max_chars <= 0:
        return ""
    chunks: list[str] = []
    budget = max_chars
    for path in sorted(folder.glob("*")):
        if path.suffix.lower() not in (".md", ".txt") or path.name.startswith("_") or \
                path.name.lower() == "readme.md":
            continue
        text = path.read_text(encoding="utf-8", errors="replace").strip()
        if not text:
            continue
        piece = text[: max(0, budget)]
        chunks.append(f"### Mẫu: {path.stem}\n{piece}")
        budget -= len(piece)
        if budget <= 200:
            break
    return "\n\n".join(chunks)
