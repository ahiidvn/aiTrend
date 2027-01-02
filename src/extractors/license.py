"""Licence detection for collected content and the conservative reuse policy for code samples.

Page licences (JSON-LD / ``rel=license``) are normalised to SPDX-like ids. Code on documentation
sites often has its OWN licence, different from the prose — e.g. Google developer sites (prose
CC-BY-4.0, code Apache-2.0), MDN (prose CC-BY-SA-2.5, code CC0), Python docs (code 0BSD).

Reuse policy for code/prompt samples (``code_reuse_decision``): a sample may be reproduced verbatim
ONLY when a known permissive licence applies — CC0 / public domain, MIT, Apache-2.0, BSD family, ISC,
0BSD, Unlicense, Zlib, CC-BY (attribution given) — or an explicitly documented site policy
(``CODE_LICENSE_BY_HOST``). Unknown, proprietary, copyleft (GPL/AGPL/LGPL/MPL/EPL, CC-BY-SA) and
NC/ND licences are NOT reusable verbatim: the writer must build an equivalent example instead.
"""

from __future__ import annotations

import html as htmllib
import re

_CC = re.compile(r"creativecommons\.org/(licenses|publicdomain)/([a-z\-]+)/([\d.]+)?", re.I)
_SPDX_NAMES = {
    "mit": "MIT", "apache-2.0": "Apache-2.0", "gpl-3.0": "GPL-3.0", "gpl-2.0": "GPL-2.0",
    "bsd-3-clause": "BSD-3-Clause", "bsd-2-clause": "BSD-2-Clause", "mpl-2.0": "MPL-2.0",
    "agpl-3.0": "AGPL-3.0", "lgpl-3.0": "LGPL-3.0", "unlicense": "Unlicense", "isc": "ISC",
    "cc0-1.0": "CC0-1.0", "0bsd": "0BSD", "zlib": "Zlib", "bsl-1.0": "BSL-1.0", "cc-by-4.0": "CC-BY-4.0",
    "cc-by-sa-4.0": "CC-BY-SA-4.0", "psf-2.0": "PSF-2.0", "apache 2.0": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "mit license": "MIT", "public domain": "Public Domain", "cc0": "CC0-1.0", "zero-clause bsd": "0BSD",
    "zero clause bsd": "0BSD",
}
PERMISSIVE = {"MIT", "Apache-2.0", "BSD-3-Clause", "BSD-2-Clause", "ISC", "Unlicense", "CC0-1.0",
              "CC-BY-4.0", "CC-BY-SA-4.0"}


def normalize_license(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip()
    if text.upper() in {"NOASSERTION", "NONE", "OTHER", "UNKNOWN", "UNLICENSED"}:
        return None  # GitHub: "NOASSERTION"/"other" = không xác định được giấy phép
    match = _CC.search(text)
    if match:
        kind, code, version = match.groups()
        if kind.lower() == "publicdomain":
            return "CC0-1.0" if "zero" in code.lower() else "Public Domain"
        return f"CC-{code.upper()}-{version or '4.0'}".replace("--", "-")
    spdx = _SPDX_NAMES.get(text.lower())
    return spdx or text[:120]


def license_allows_reuse(license_id: str | None) -> bool:
    """Whether code/text may be reproduced with attribution (permissive/CC BY family)."""
    if not license_id:
        return False
    return license_id in PERMISSIVE or license_id.startswith(("CC-BY-4", "CC-BY-SA", "CC-BY-3"))


# =========================================================================== code licences
# Giấy phép dễ dãi cho phép chèn nguyên văn mã/prompt vào bài (kèm ghi nguồn).
PERMISSIVE_CODE = frozenset({
    "MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "0BSD", "ISC", "Unlicense", "CC0-1.0", "Public Domain",
    "Zlib", "BSL-1.0", "PSF-2.0", "CC-BY-4.0", "CC-BY-3.0", "CC-BY-2.5", "CC-BY-2.0", "CSS-Tricks-License",
})
_RESTRICTIVE = re.compile(r"^(?:A?GPL|LGPL|MPL|EPL|EUPL|CDDL|OSL|SSPL|BUSL|CC-BY-(?:SA|NC|ND))", re.I)
_GOOGLE_DEVSITE = ("Apache-2.0", "Google Developers Site Policies: \"code samples are licensed under the Apache 2.0 "
                                 "License\" — https://developers.google.com/site-policies")
# Chính sách mã của từng trang — CHỈ những nơi có tuyên bố công khai rõ ràng (đã kiểm tra 11/2026).
CODE_LICENSE_BY_HOST: dict[str, tuple[str, str]] = {
    "developer.mozilla.org": ("CC0-1.0", "MDN: code samples added on or after 2010-08-20 are public domain (CC0), "
                                         "older ones MIT — https://developer.mozilla.org/en-US/docs/MDN/"
                                         "Writing_guidelines/Attrib_copyright_license#code_samples"),
    "web.dev": _GOOGLE_DEVSITE,
    "developer.chrome.com": _GOOGLE_DEVSITE,
    "developers.google.com": _GOOGLE_DEVSITE,
    "developer.android.com": _GOOGLE_DEVSITE,
    "firebase.google.com": _GOOGLE_DEVSITE,
    "cloud.google.com": _GOOGLE_DEVSITE,
    "ai.google.dev": _GOOGLE_DEVSITE,
    "docs.python.org": ("0BSD", "Python docs: \"Examples, recipes, and other code in the documentation are "
                                "additionally licensed under the Zero Clause BSD License\" — "
                                "https://docs.python.org/3/license.html"),
    "css-tricks.com": ("CSS-Tricks-License", "CSS-Tricks License: \"Take whatever code, design, and demos you find "
                                             "on this site\" — https://css-tricks.com/license/"),
}
_SPDX_IN_CODE = re.compile(r"SPDX-License-Identifier:\s*([A-Za-z0-9.+-]+(?:\s+(?:OR|AND|WITH)\s+[A-Za-z0-9.+-]+)*)")
_LICENSE_WORDS = (r"(Apache(?: License)?,? (?:Version )?2\.0|MIT(?: License)?|BSD[- ]\d-Clause|Zero[- ]Clause BSD|"
                  r"0BSD|CC0(?: 1\.0)?|public domain|ISC(?: License)?|Unlicense)")
_CODE_LICENSE_STATEMENTS = [
    # Google devsite (EN): "...and code samples are licensed under the Apache 2.0 License."
    re.compile(r"code samples are licensed under (?:the )?" + _LICENSE_WORDS, re.I),
    # Google devsite (VI): "...và các mẫu mã lập trình được cấp phép theo Giấy phép Apache 2.0"
    re.compile(r"mẫu mã(?: lập trình| nguồn)? được cấp phép theo (?:Giấy phép )?" + _LICENSE_WORDS, re.I),
    # Python docs: "Examples, recipes, and other code in the documentation are additionally licensed under the
    # Zero Clause BSD License."
    re.compile(r"other code in the documentation (?:is|are) (?:additionally |also )?licensed under (?:the )?"
               + _LICENSE_WORDS, re.I),
    # Generic: "All code examples/snippets on this site are released under the MIT license / in the public domain"
    re.compile(r"(?:all |the )?code (?:examples|samples|snippets)(?: on this (?:site|page|blog))? (?:are|is) "
               r"(?:released |licensed |available |dedicated )?(?:under|in(?:to)?|to) (?:the )?" + _LICENSE_WORDS,
               re.I),
]


def spdx_in_code(code: str | None) -> str | None:
    """Licence declared inside the sample itself ("SPDX-License-Identifier: MIT")."""
    match = _SPDX_IN_CODE.search(code or "")
    return normalize_license(match.group(1).strip()) if match else None


def detect_code_license(page_html: str | None) -> tuple[str | None, str | None]:
    """(licence id, quoted statement) when the page says how its CODE samples are licensed."""
    if not page_html:
        return None, None
    text = re.sub(r"<(script|style)\b.*?</\1\s*>", " ", page_html, flags=re.S | re.I)
    text = re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", text)))
    for pattern in _CODE_LICENSE_STATEMENTS:
        match = pattern.search(text)
        if match:
            name = match.group(1).strip().lower()
            name = re.sub(r",? (?:version )?2\.0$", " 2.0", name).replace("apache license 2.0", "apache 2.0")
            license_id = _SPDX_NAMES.get(name) or _SPDX_NAMES.get(name.removesuffix(" license")) or \
                normalize_license(match.group(1))
            if name.startswith("bsd"):
                license_id = "BSD-3-Clause" if "3" in name else "BSD-2-Clause"
            if name.startswith("cc0"):
                license_id = "CC0-1.0"
            start = max(0, match.start() - 60)
            return license_id, text[start: match.end() + 1].strip()
    return None, None


def host_code_license(host: str | None) -> tuple[str | None, str | None]:
    """Documented per-site code licence (exact host, ``www.`` ignored)."""
    key = (host or "").lower().removeprefix("www.")
    return CODE_LICENSE_BY_HOST.get(key, (None, None))


def code_reuse_decision(license_id: str | None) -> tuple[bool, str]:
    """(may be reproduced verbatim with attribution, reason in Vietnamese)."""
    if not license_id:
        return False, "không xác định được giấy phép của mã — không chép nguyên văn, chỉ tham khảo"
    if license_id in PERMISSIVE_CODE:
        return True, f"giấy phép {license_id} cho phép sao chép kèm ghi nguồn"
    if _RESTRICTIVE.match(license_id):
        return False, f"giấy phép {license_id} có điều kiện chia sẻ tương tự/hạn chế — không chép nguyên văn vào bài"
    return False, f"giấy phép '{license_id}' không nằm trong danh sách cho phép chép nguyên văn"
