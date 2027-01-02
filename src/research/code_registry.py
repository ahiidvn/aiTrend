"""Code / prompt sample registry of a dossier: ``ResearchDossier.code_samples`` (C1..Cn).

Every sample extracted from a usable source (verified, not excluded for prompt injection) gets:

* ``id`` C1..Cn (unique within the dossier), ``sid`` (S#), publisher/title/URL of the source;
* the exact ``code`` (never modified), ``language``, ``kind`` (code | prompt | structure | output),
  ``truncated``;
* ``license`` + ``license_basis`` — the most specific licence that applies to the CODE, in this order:
  SPDX header inside the sample > the page's own statement about its code samples > documented
  per-site code policy (``CODE_LICENSE_BY_HOST``) > repository licence (GitHub API) > page licence;
* ``reusable`` / ``reuse_reason`` — conservative decision (``code_reuse_decision``) plus safety
  vetoes: truncated, dangerous/secret-bearing code, Unicode bidi controls ("Trojan Source");
* ``attribution`` — the plain-text credit line shown under a verbatim insertion.

The writer inserts a reusable sample with a line containing only ``[[CODE:Cn]]``; non-reusable
samples are reference material only (src/editorial/postprocess.py resolves the placeholders).
"""

from __future__ import annotations

import re

from src.core.models import CodeSnippet, ResearchDossier, ResearchSource
from src.extractors.license import code_reuse_decision, host_code_license, normalize_license
from src.research.sanitize import clean_title, is_high_risk
from src.utils.urls import hostname

MAX_SAMPLES = 120  # toàn dossier (registry đầy đủ cho chủ website; ngữ cảnh AI tự giới hạn theo ký tự)
_BIDI = re.compile("[\u202a-\u202e\u2066-\u2069]")
_KIND_WORD = {"code": "Mã mẫu", "prompt": "Prompt mẫu", "structure": "Cấu trúc mẫu", "output": "Kết quả mẫu"}


def kind_word(kind: str) -> str:
    return _KIND_WORD.get(kind, "Mã mẫu")


def plain_label(text: str | None, limit: int = 140) -> str:
    """Single-line, neutralised page text safe to put inside Markdown emphasis/link text."""
    value = clean_title(text or "", limit)
    value = re.sub(r"[\[\]*_`<>|\\]", " ", value).replace("(", " ").replace(")", " ")
    return re.sub(r"\s+", " ", value).strip()


def _code_license(snippet: CodeSnippet, src: ResearchSource) -> tuple[str | None, str | None]:
    if snippet.license:
        return snippet.license, snippet.license_basis or "khai báo trên trang"
    host_license, basis = host_code_license(hostname(src.canonical_url or src.url))
    if host_license:
        return host_license, basis
    if src.license:
        if src.source_type == "repository" or src.via == "github_search" or "github.com" in (src.domain or ""):
            return src.license, "giấy phép của repository (GitHub API)"
        return src.license, "giấy phép nội dung của trang"
    return None, None


def _safety_veto(code: str) -> str | None:
    from src.validation.code_validator import DANGEROUS, SECRET, is_placeholder_secret

    if _BIDI.search(code):
        return "chứa ký tự điều khiển hướng văn bản (Unicode bidi) — nguy cơ 'Trojan Source'"
    for pattern, label in DANGEROUS:
        if pattern.search(code):
            return f"mã có mẫu nguy hiểm ({label})"
    if any(not is_placeholder_secret(m.group(0)) for m in SECRET.finditer(code)):
        return "mã chứa chuỗi giống khóa bí mật thật"
    return None


def attribution_text(sample: CodeSnippet) -> str:
    title = plain_label(sample.title) or sample.publisher or ""
    licence = sample.license or "không rõ"
    return (f"{kind_word(sample.kind)} trích nguyên văn từ {plain_label(sample.publisher, 80)} — {title} "
            f"({sample.sid}), giấy phép {licence}.")


def build_code_registry(dossier: ResearchDossier, *, max_samples: int = MAX_SAMPLES) -> list[CodeSnippet]:
    """Number every usable source sample C1..Cn (source order = registry rank, then page order)."""
    samples: list[CodeSnippet] = []
    seen: set[str] = set()
    for src in dossier.sources:
        if not src.code_snippets or not src.verified or is_high_risk(src.injection_flags):
            continue
        for snippet in src.code_snippets:
            if snippet.code in seen or len(samples) >= max_samples:
                continue
            seen.add(snippet.code)  # cùng một mẫu trên nhiều trang -> giữ ở nguồn xếp hạng cao hơn
            license_id, basis = _code_license(snippet, src)
            license_id = normalize_license(license_id) if license_id else None
            reusable, reason = code_reuse_decision(license_id)
            veto = "mẫu đã bị cắt ngắn vì quá dài — không chèn bản không đầy đủ" if snippet.truncated \
                else _safety_veto(snippet.code)
            if reusable and veto:
                reusable, reason = False, veto
            sample = snippet.model_copy(update={
                "id": f"C{len(samples) + 1}", "sid": src.sid, "publisher": src.publisher,
                "title": src.title or src.domain, "source_url": src.canonical_url or src.url,
                "license": license_id, "license_basis": basis, "reusable": reusable, "reuse_reason": reason,
            })
            sample.attribution = attribution_text(sample)
            samples.append(sample)
    return samples


def ensure_code_registry(dossier: ResearchDossier) -> list[CodeSnippet]:
    """Registry of the dossier, built on demand for dossiers cached before the registry existed."""
    if not dossier.code_samples and any(s.code_snippets for s in dossier.sources):
        dossier.code_samples = build_code_registry(dossier)
    return dossier.code_samples


def registry_summary(samples: list[CodeSnippet]) -> str:
    """One-line note for the dossier / owner."""
    if not samples:
        return ""
    reusable = [s.id for s in samples if s.reusable]
    kinds: dict[str, int] = {}
    for sample in samples:
        kinds[sample.kind] = kinds.get(sample.kind, 0) + 1
    detail = ", ".join(f"{count} {kind}" for kind, count in kinds.items())
    sids = sorted({s.sid or "" for s in samples}, key=lambda x: int(x[1:] or 0))
    truncated = [s.id for s in samples if s.truncated]
    note = (f"Thu thập {len(samples)} mẫu code/prompt ({detail}) từ {', '.join(sids)}; được phép chèn nguyên văn: "
            f"{', '.join(reusable) if reusable else 'không có'} — các mẫu còn lại chỉ để tham khảo.")
    if truncated:
        note += f" Mẫu bị cắt ngắn do quá dài: {', '.join(truncated)}."
    return note
