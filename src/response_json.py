"""Validate complete Gemini JSON without inventing missing content.

The SDK may expose a parsed object, text, or a candidate's text parts. Never
log raw provider responses, thought parts, or exception strings.
"""
import json
import re
from pydantic import BaseModel


class ResponseError(ValueError):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _get(value, key, default=None):
    try:
        return value.get(key, default) if isinstance(value, dict) else getattr(value, key, default)
    except (ValueError, TypeError, AttributeError):
        return default


def _enum(value):
    if value is None:
        return ''
    value = _get(value, 'name', value)
    value = str(value).rsplit('.', 1)[-1].upper()
    return value if re.fullmatch(r'[A-Z0-9_]{1,64}', value) else 'UNKNOWN'


def wire_schema(schema):
    """Remove annotation-only keywords; strict Pydantic still checks everything.

    Do not remove required, enum, bounds, references or additionalProperties.
    Walk schema nodes, not arbitrary property-name maps.
    """
    def visit(node):
        if not isinstance(node, dict):
            return node
        result = {}
        for key, value in node.items():
            if key in ('title', 'default', 'examples', '$comment'):
                continue
            if key in ('properties', '$defs', 'definitions', 'patternProperties') and isinstance(value, dict):
                result[key] = {name: visit(child) for name, child in value.items()}
            elif key in ('items', 'additionalProperties', 'not') and isinstance(value, dict):
                result[key] = visit(value)
            elif key in ('anyOf', 'oneOf', 'allOf', 'prefixItems') and isinstance(value, list):
                result[key] = [visit(child) for child in value]
            else:
                result[key] = value
        return result
    return visit(schema.model_json_schema())


def read_response(response, schema, diagnostic):
    feedback = _get(response, 'prompt_feedback')
    block = _enum(_get(feedback, 'block_reason'))
    candidates = _get(response, 'candidates') or []
    # generate_content uses one candidate unless requested otherwise. Never join
    # across candidates. Do not accept a safety-blocked or truncated candidate.
    first = candidates[0] if candidates else None
    finish = _enum(_get(first, 'finish_reason'))
    diagnostic['finish_reason'] = finish or 'NOT_REPORTED'
    diagnostic['block_reason'] = block or 'NOT_REPORTED'
    if block and block not in ('BLOCK_REASON_UNSPECIFIED', 'UNSPECIFIED', '0'):
        raise ResponseError('prompt_blocked')
    if finish and finish not in ('STOP', 'FINISH_REASON_UNSPECIFIED', 'UNSPECIFIED', '0'):
        raise ResponseError('truncated_output' if finish == 'MAX_TOKENS' else 'nonstop_finish')
    parsed = _get(response, 'parsed')
    if isinstance(parsed, BaseModel):
        parsed = parsed.model_dump()
    if isinstance(parsed, dict):
        diagnostic['response_format'] = 'sdk_parsed'
        return schema.model_validate(parsed)
    raw = _get(response, 'text')
    if not isinstance(raw, str) or not raw.strip():
        parts = _get(_get(first, 'content'), 'parts') or []
        raw = ''.join(text for part in parts if not _get(part, 'thought', False)
                      if isinstance((text := _get(part, 'text')), str))
        diagnostic['response_format'] = 'candidate_text_parts'
    else:
        diagnostic['response_format'] = 'text'
    diagnostic['response_bytes'] = len(raw.encode('utf-8'))
    text = raw.strip().lstrip('\ufeff').strip()
    if not text:
        raise ResponseError('empty_response')
    # A complete outer code fence is a harmless format error. Do not extract
    # arbitrary substrings, guess brackets, or repair truncated JSON.
    fenced = re.fullmatch(r'```(?:json)?[ \t]*\r?\n(.*?)\r?\n```', text, flags=re.I | re.S)
    if fenced:
        text = fenced.group(1).strip()
        diagnostic['response_format'] = 'complete_json_fence'
    return schema.model_validate_json(text)
