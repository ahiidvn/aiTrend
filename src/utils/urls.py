"""URL canonicalisation, domain helpers and SSRF protection."""

from __future__ import annotations

import ipaddress
import re
import socket
from functools import lru_cache
from urllib.parse import parse_qsl, quote, unquote, urlencode, urljoin, urlsplit, urlunsplit

TRACKING_PARAMS = {
    "fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "mc_cid", "mc_eid", "igshid",
    "ref", "ref_src", "ref_url", "referrer", "source", "ocid", "cmpid", "_hsenc", "_hsmi",
    "mkt_tok", "spm", "share", "s_cid", "yclid", "guccounter", "guce_referrer",
    "guce_referrer_sig", "smid", "partner", "taid", "rss",
}
TRACKING_PREFIXES = ("utm_", "pk_", "mtm_", "at_", "hmb_", "vero_")
# Tham số chọn ngôn ngữ giao diện của trang tài liệu Google ("?hl=vi" = bản dịch máy): cùng một tài liệu
# gốc -> bỏ khỏi URL chuẩn để nguồn tham khảo trỏ về bản gốc và khóa so trùng không tách đôi.
_LANG_PARAM_HOSTS = ("developer.chrome.com", "developers.google.com", "web.dev", "ai.google.dev",
                     "cloud.google.com", "firebase.google.com", "support.google.com", "developer.android.com",
                     "blog.google", "policies.google.com")
_LANG_PARAMS = {"hl"}
_SECOND_LEVEL = {
    "com.vn", "net.vn", "org.vn", "edu.vn", "gov.vn", "id.vn", "info.vn", "biz.vn", "name.vn", "pro.vn",
    "ac.vn", "int.vn", "health.vn", "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk", "com.au", "net.au",
    "org.au", "edu.au", "co.jp", "ne.jp", "or.jp", "ac.jp", "co.kr", "or.kr", "com.br", "com.cn", "net.cn",
    "org.cn", "com.sg", "edu.sg", "co.in", "net.in", "org.in", "com.tw", "org.tw", "com.hk", "org.hk",
    "co.nz", "co.za", "com.my", "com.ph", "co.id", "or.id", "co.th", "in.th", "com.mx", "com.ar", "com.tr",
}
# Hậu tố "riêng" (Public Suffix List, phần PRIVATE): mỗi subdomain là một website/tác giả độc lập
# (user.github.io, blog.blogspot.com...) — không được gộp tất cả thành một "domain" khi đếm nguồn.
_PRIVATE_SUFFIXES = {
    "github.io", "gitlab.io", "blogspot.com", "wordpress.com", "substack.com", "medium.com", "netlify.app",
    "vercel.app", "pages.dev", "workers.dev", "web.app", "firebaseapp.com", "herokuapp.com", "readthedocs.io",
    "hashnode.dev", "bearblog.dev", "tumblr.com", "glitch.me", "fly.dev", "onrender.com", "notion.site",
    "framer.website", "webflow.io", "wixsite.com", "weebly.com", "neocities.org", "sourceforge.io",
    "codeberg.page", "bsky.social", "itch.io",
}


def canonicalize_url(url: str, base: str | None = None) -> str:
    """Normalise a URL for storage and comparison (scheme/host case, tracking params...)."""
    if not url:
        return ""
    url = url.strip()
    if base:
        url = urljoin(base, url)
    parts = urlsplit(url)
    scheme = (parts.scheme or "https").lower()
    if scheme not in ("http", "https"):
        return url
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        return url
    port = parts.port
    netloc = host
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    path = quote(unquote(path), safe="/%:@!$&'()*+,;=-._~")
    lang_host = any(host == h or host.endswith("." + h) for h in _LANG_PARAM_HOSTS)
    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() not in TRACKING_PARAMS and not k.lower().startswith(TRACKING_PREFIXES)
        and not (lang_host and k.lower() in _LANG_PARAMS)
    ]
    query = urlencode(sorted(query_pairs), doseq=True)
    return urlunsplit((scheme, netloc, path, query, ""))


def url_key(url: str) -> str:
    """Comparison key: canonical URL without scheme, ``www.`` and trailing slash."""
    canon = canonicalize_url(url)
    parts = urlsplit(canon)
    host = (parts.hostname or "").removeprefix("www.").removeprefix("m.")
    path = parts.path.rstrip("/") or "/"
    for suffix in ("/amp", ".amp"):
        if path.endswith(suffix):
            path = path[: -len(suffix)] or "/"
    key = f"{host}{path}"
    if parts.query:
        key += "?" + parts.query
    return key.lower()


def hostname(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().rstrip(".")


def registrable_domain(url_or_host: str) -> str:
    """eTLD+1 using a small built-in suffix list (ccTLD second levels + common hosting suffixes)."""
    host = hostname(url_or_host) if "://" in url_or_host else url_or_host.lower().rstrip(".")
    host = host.removeprefix("www.")
    labels = host.split(".")
    if len(labels) <= 2:
        return host
    suffix = ".".join(labels[-2:])
    if suffix in _PRIVATE_SUFFIXES or suffix in _SECOND_LEVEL:
        return ".".join(labels[-3:])
    return suffix


def domain_matches(url_or_host: str, domain: str) -> bool:
    host = hostname(url_or_host) if "://" in url_or_host else url_or_host.lower()
    domain = domain.lower().removeprefix("www.")
    return host == domain or host.endswith("." + domain)


def is_http_url(url: str) -> bool:
    parts = urlsplit(url or "")
    return parts.scheme in ("http", "https") and bool(parts.hostname)


@lru_cache(maxsize=512)
def _resolve(host: str) -> tuple[str, ...]:
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return tuple(sorted({info[4][0] for info in infos}))


def _ip_is_public(value: str) -> bool:
    ip = ipaddress.ip_address(value.split("%")[0])
    return not (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
        or ip.is_reserved or ip.is_unspecified or not ip.is_global
    )


def is_public_http_url(url: str, *, resolve: bool = True) -> bool:
    """SSRF guard for URLs that originate from untrusted (collected) content."""
    if not is_http_url(url):
        return False
    host = hostname(url)
    if host in ("localhost",) or host.endswith((".localhost", ".local", ".internal")):
        return False
    try:
        return _ip_is_public(host)
    except ValueError:
        pass  # not an IP literal
    if not resolve:
        return True
    try:
        addresses = _resolve(host)
    except OSError:
        return False
    return bool(addresses) and all(_ip_is_public(addr) for addr in addresses)
