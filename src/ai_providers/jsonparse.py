"""Robust extraction and validation of JSON produced by language models."""

from __future__ import annotations

import json
import re
import types
from datetime import datetime
from typing import Any, Literal, TypeVar, Union, get_args, get_origin

from pydantic import BaseModel, ValidationError

from src.ai_providers.base import strip_reasoning
from src.core.errors import AIInvalidOutput

T = TypeVar("T", bound=BaseModel)

_FENCE = re.compile(r"```(?:json|JSON)?\s*\n(.*?)\n?```", re.S)
_TRAILING_COMMA = re.compile(r",\s*([}\]])")
_SMART_QUOTES = str.maketrans({"“": '"', "”": '"'})
_MAX_BLOCK_STARTS = 60
_NOTHING = object()


def _match_block(text: str, start: int) -> int | None:
    """End index (exclusive) of the balanced block opening at ``start``, respecting strings."""
    stack = ["}" if text[start] == "{" else "]"]
    in_string = False
    escape = False
    for index in range(start + 1, len(text)):
        ch = text[index]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]":
            if stack[-1] != ch:
                return None
            stack.pop()
            if not stack:
                return index + 1
    return None


def _balanced_blocks(text: str) -> list[str]:
    """Every top-level balanced {...} / [...] block, in order (e.g. a "[S1]" in the preamble no
    longer hides the JSON object that follows it)."""
    blocks: list[str] = []
    index = 0
    starts = 0
    while index < len(text) and starts < _MAX_BLOCK_STARTS:
        if text[index] in "{[":
            starts += 1
            end = _match_block(text, index)
            if end is not None:
                blocks.append(text[index:end])
                index = end
                continue
        index += 1
    return blocks


def _balanced_slice(text: str) -> str | None:
    """Return the first balanced {...} or [...] block, respecting strings."""
    blocks = _balanced_blocks(text)
    return blocks[0] if blocks else None


def _loads(text: str) -> Any:
    # strict=False: chấp nhận ký tự điều khiển (xuống dòng thật) trong chuỗi — lỗi rất hay gặp ở model nhỏ.
    return json.loads(text, strict=False)


def extract_json(text: str) -> Any:
    """Parse JSON from a model reply (reasoning blocks, code fences, prose around it, trailing commas).

    Objects win over arrays: a reply like "Theo [1], ... {json}" yields the object, not ``[1]``.
    """
    if not text or not text.strip():
        raise AIInvalidOutput("Phản hồi rỗng, không có JSON")
    stripped = strip_reasoning(text.strip().lstrip(chr(0xFEFF))).strip()
    if not stripped:
        raise AIInvalidOutput("Phản hồi chỉ có phần suy luận, không có JSON")
    candidates: list[str] = [stripped]
    candidates.extend(m.group(1) for m in _FENCE.finditer(stripped))
    candidates.extend(_balanced_blocks(stripped))
    last_error: Exception | None = None
    fallback: Any = None
    for candidate in candidates:
        parsed = _NOTHING
        for variant in (candidate, _TRAILING_COMMA.sub(r"\1", candidate)):
            try:
                parsed = _loads(variant)
                break
            except json.JSONDecodeError as exc:
                last_error = exc
        # Ngoặc kép "thông minh" chỉ thay khi chúng đóng vai trò cú pháp (không có ngoặc thường)
        if parsed is _NOTHING and '"' not in candidate:
            try:
                parsed = _loads(candidate.translate(_SMART_QUOTES))
            except json.JSONDecodeError as exc:
                last_error = exc
        if parsed is _NOTHING:
            continue
        if isinstance(parsed, dict) or (isinstance(parsed, list) and parsed and all(isinstance(x, dict)
                                                                                    for x in parsed)):
            return parsed
        if fallback is None:
            fallback = parsed
    if fallback is not None:
        return fallback
    raise AIInvalidOutput(f"JSON không hợp lệ: {last_error}")


def parse_model(text: str, model: type[T]) -> T:
    data = extract_json(text)
    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict):
        data = data[0]
    if isinstance(data, dict) and len(data) == 1:
        # {"critical_review": {...}} — model bọc kết quả trong một khóa tên stage: trước đây mọi trường bị bỏ qua
        # (extra="ignore") và giá trị mặc định (verdict "pass") thắng.
        inner = next(iter(data.values()))
        fields = set(model.model_fields) | {f.alias for f in model.model_fields.values() if f.alias}
        if isinstance(inner, dict) and not (set(data) & fields) and set(inner) & fields:
            data = inner
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        errors = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:8])
        raise AIInvalidOutput(f"JSON sai schema {model.__name__}: {errors}") from exc


def schema_hint(model: type[BaseModel]) -> str:
    """Compact JSON schema used in prompts so models know the exact output shape."""
    schema = model.model_json_schema()
    return json.dumps(schema, ensure_ascii=False, separators=(",", ":"))


def _skeleton(annotation: Any) -> Any:
    origin = get_origin(annotation)
    args = get_args(annotation)
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        # Model nhỏ chép nguyên khuôn: cờ true/false lấy đúng giá trị mặc định an toàn (is_rewrite_of_source=false,
        # include_faq=false…) và trường tùy chọn là null — khuôn cũ ghi true/"..." cho mọi trường nên bản sao chép
        # thành "bài viết lại nguồn", "có kế hoạch code" (QA 02/12/2026).
        out: dict[str, Any] = {}
        for name, field in annotation.model_fields.items():
            if field.exclude:
                continue
            if field.annotation is bool:
                out[name] = field.default if isinstance(field.default, bool) else False
            elif get_origin(field.annotation) in (Union, types.UnionType) and type(None) in get_args(field.annotation) \
                    and field.default is None:
                out[name] = None
            else:
                out[name] = _skeleton(field.annotation)
        return out
    if origin is list:
        return [_skeleton(args[0])] if args else []
    if origin is dict:
        return {}
    if origin is Literal:
        return "|".join(str(a) for a in args)
    if origin in (Union, types.UnionType):
        options = [a for a in args if a is not type(None)]
        return _skeleton(options[0]) if options else None
    if annotation is bool:
        return True
    if annotation in (int, float):
        return 0
    if annotation is datetime:
        return "YYYY-MM-DDTHH:MM:SSZ"
    if annotation is str:
        return "..."
    return None


def json_template(model: type[BaseModel]) -> str:
    """Short example-shaped template — far easier for small/free models than a full JSON Schema."""
    return json.dumps(_skeleton(model), ensure_ascii=False, indent=1)
