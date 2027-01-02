"""Official/public API collectors: Hacker News (Algolia), DEV, GitHub Search, Reddit, Product Hunt."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from src.collectors.base import BaseCollector
from src.core.errors import CollectorError
from src.core.models import CollectedItem, Engagement
from src.ranking.quality import README_TAG
from src.utils.log import get_logger
from src.utils.text import collapse_ws, count_words, html_to_text
from src.utils.timeutil import isoformat, parse_iso

log = get_logger(__name__)

# Mẫu repo mồi nhử phổ biến (phần mềm bẻ khóa, cheat, "free download" kèm sao ảo) —
# thường là kênh phát tán mã độc, tuyệt đối không giới thiệu cho độc giả.
DEFAULT_REPO_SPAM = [
    # "cheat sheet", "code executor for AI agents", "dependency injector", "jailbreak bypass detection" và
    # "Minecraft server … free and open source" là repo thật (QA 02/12/2026): executor/injector/bypass chỉ là dấu hiệu
    # khi đi kèm tên game; "free" của game chỉ khi là "free robux/skins/download…".
    r"\b(crack(ed)?|keygen|serial key|activator|license key|product key|warez|nulled)\b",
    r"\b(cheat(?!\s*-?sheet)s?|aimbot|wallhack|esp hack|spoofer|mod menu|unlocker)\b",
    r"\bfree (download|windows|robux|v-?bucks|premium)\b",
    r"\b(roblox|fortnite|valorant|cs2|gta|minecraft)\b.*\b(script hub|hack|cheat|executor|injector|bypass|"
    r"free (?:robux|v-?bucks|skins?|accounts?|download))\b",
    r"\b(windows (10|11)|office 365|adobe|photoshop)\b.*\b(free|activat(?:e|or|ion)?|customi[sz]er)\b",
]

# --------------------------------------------------------------------------- GitHub star-farm heuristics
# Quan sát thực tế 30/11/2026: ba repo "Free poker …" của ba tài khoản tên ngẫu nhiên (CyanMillerSaw,
# CacheTherapistGrow, PierSocialAwaken) tạo trong 17 phút, cùng Rust, ~150 sao, 10 topic, đẩy code một lần rồi bỏ;
# một repo 97 sao / 96 fork, 30 KB, 20 topic. Mỗi tín hiệu đơn lẻ có thể vô hại — chỉ cộng dồn >= ngưỡng mới loại.
SPAM_SCORE_THRESHOLD = 3
README_MIN_WORDS = 80  # README ngắn hơn -> không coi là có toàn văn để nghiên cứu
_GENERIC_REPO_TOKENS = {"app", "apps", "tool", "tools", "bot", "api", "cli", "web", "the", "free", "pro", "lite",
                        "plus", "kit", "js", "py", "rs", "go", "ai", "lib", "sdk", "demo", "test", "project", "new",
                        "for", "and", "github", "awesome", "list", "template", "starter", "config"}
_DOWNLOAD_BAIT = re.compile(r"\.(?:zip|rar|7z|exe|msi|dmg|apk|scr|bat)\b|releases/download/", re.I)
_DOWNLOAD_WORDS = re.compile(r"\b(?:download|tải về|password|mật khẩu|setup\.exe|installer)\b", re.I)


def _repo_tokens(repo: dict) -> set[str]:
    """Niche tokens of the repo NAME, plus one token for a long identical topic list. Single topics are not used:
    three unrelated owners tagging "python"/"mcp"/"llm" within 90 minutes is normal on GitHub, and that +2 plus one
    weak signal dropped real repos (QA 02/12/2026)."""
    name = (repo.get("name") or (repo.get("full_name") or "").split("/")[-1]).lower()
    tokens = {t for t in re.split(r"[^a-z0-9]+", name) if len(t) >= 3} - _GENERIC_REPO_TOKENS
    topics = sorted({str(t).lower() for t in (repo.get("topics") or [])})
    if len(topics) >= 5:
        tokens.add("topics:" + ",".join(topics))
    return tokens


def star_farm_rings(repos: list[dict], *, window_minutes: float = 90, min_size: int = 3) -> set[str]:
    """Repos of >= ``min_size`` different owners sharing a niche name/topic token and created within
    ``window_minutes`` of each other (a coordinated batch, e.g. three "poker-*" tools in 17 minutes)."""
    by_token: dict[str, list[tuple[datetime, str, str]]] = defaultdict(list)
    for repo in repos:
        created = parse_iso(repo.get("created_at"))
        full_name = repo.get("full_name") or ""
        owner = full_name.split("/")[0].lower()
        if created is None or not owner:
            continue
        for token in _repo_tokens(repo):
            by_token[token].append((created, owner, full_name))
    ring: set[str] = set()
    for members in by_token.values():
        members.sort()
        for start in range(len(members)):
            window = [m for m in members[start:]
                      if (m[0] - members[start][0]).total_seconds() <= window_minutes * 60]
            if len({owner for _, owner, _ in window}) >= min_size:
                ring.update(name for _, _, name in window)
    return ring


def repo_spam_signals(repo: dict, now: datetime, *, in_ring: bool = False) -> list[tuple[str, int]]:
    """Cheap signals from the search payload (no extra API call). (name, weight); weight 0 = only a hint
    that triggers the account-age check."""
    signals: list[tuple[str, int]] = []
    stars = int(repo.get("stargazers_count") or 0)
    forks = int(repo.get("forks_count") or 0)
    size_kb = int(repo.get("size") or 0)
    created = parse_iso(repo.get("created_at"))
    pushed = parse_iso(repo.get("pushed_at"))
    if in_ring:
        signals.append(("lô repo cùng chủ đề tạo cùng lúc bởi nhiều tài khoản", 2))
    if stars >= 30 and forks / max(1, stars) >= 0.5 and size_kb < 300:
        signals.append(("fork gần bằng sao trên repo rất nhỏ", 1))
    if len(repo.get("topics") or []) >= 15:
        signals.append(("nhồi topic", 1))
    if created and pushed and stars >= 50 and (pushed - created) < timedelta(hours=2) \
            and (now - pushed) > timedelta(hours=6):
        signals.append(("đẩy code một lần rồi bỏ nhưng sao tăng nhanh", 1))
    if created:
        hours = max(1.0, (now - created).total_seconds() / 3600)
        if stars / hours >= 6:
            signals.append(("sao tăng rất nhanh", 0))
    return signals


def readme_spam_signals(readme: str) -> list[tuple[str, int]]:
    text = readme[:20000]
    if _DOWNLOAD_BAIT.search(text) and _DOWNLOAD_WORDS.search(text):
        return [("README dụ tải tệp thực thi/nén", 2)]
    return []


def owner_age_signals(created: datetime | None, repo: dict, now: datetime) -> list[tuple[str, int]]:
    if created is None:
        return []
    age_days = (now - created).total_seconds() / 86400
    if age_days < 14:
        return [("tài khoản mới tạo < 14 ngày", 2)]
    repo_created = parse_iso(repo.get("created_at"))
    hours = max(1.0, (now - repo_created).total_seconds() / 3600) if repo_created else 24.0
    if age_days < 60 and int(repo.get("stargazers_count") or 0) / hours >= 6:
        return [("tài khoản < 60 ngày, sao tăng bất thường", 1)]
    return []


_MD_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_FENCE = re.compile(r"```.*?```", re.S)


def readme_excerpt(readme: str, limit: int = 700) -> str:
    """Readable first paragraphs of a README (no badges, images, code, HTML, link targets)."""
    if not readme:
        return ""
    text = _FENCE.sub(" ", readme[:20000])
    text = html_to_text(text) if "<" in text else text
    text = _MD_LINK.sub(r"\1", _MD_IMAGE.sub(" ", text))
    lines = []
    for line in text.splitlines():
        line = collapse_ws(line.strip().lstrip("#>*-|").strip())
        if len(line.split()) < 4:  # tiêu đề, badge, dòng trống
            continue
        lines.append(line)
        if sum(len(x) for x in lines) >= limit:
            break
    return collapse_ws(" ".join(lines))[:limit]


class HackerNewsCollector(BaseCollector):
    """Current HN front page via the Algolia HN Search API (robots.txt allows it).

    The Firebase API is disallowed by robots.txt for crawlers, so it is not used.
    """

    def collect(self) -> list[CollectedItem]:
        per_page = int(self.options.get("hits_per_page", 40))
        result = self.fetch(self.source.url, params={"tags": "front_page", "hitsPerPage": per_page},
                            cache_ttl_minutes=20)
        if not result.ok:
            raise CollectorError(result.describe())
        try:
            hits = result.json().get("hits", [])
        except ValueError as exc:
            raise CollectorError(f"JSON không hợp lệ: {exc}") from exc
        items: list[CollectedItem] = []
        for position, hit in enumerate(hits, start=1):
            object_id = hit.get("objectID")
            discussion = f"https://news.ycombinator.com/item?id={object_id}"
            url = hit.get("url") or discussion
            item = self.build_item(
                title=hit.get("title"),
                url=url,
                published=hit.get("created_at"),
                author=hit.get("author"),
                summary_html=hit.get("story_text"),  # HTML (có thể chứa liên kết tới nguồn gốc)
                tags=["hackernews"],
                engagement=Engagement(
                    platform="hackernews",
                    reactions=hit.get("points"),
                    comments=hit.get("num_comments"),
                    list_name="hn_front_page",
                    list_position=position,
                    list_size=len(hits),
                ),
                license="Liên kết tới bài gốc; điểm và số bình luận là dữ liệu công khai của Hacker News",
                raw={"discussion_url": discussion},
                extraction_method="api",
                # Tin trỏ ra trang khác: luồng bình luận HN là nguồn ý kiến đồng thuận/trái chiều riêng.
                discussion_url=discussion if hit.get("url") and object_id else None,
            )
            if item:
                items.append(item)
            if len(items) >= self.max_items:
                break
        return items


class DevToCollector(BaseCollector):
    """Top DEV Community articles of the last N days (Forem public API)."""

    def collect(self) -> list[CollectedItem]:
        params = {"top": int(self.options.get("top_days", 1)), "per_page": int(self.options.get("per_page", 30))}
        result = self.fetch(self.source.url, params=params, headers={"Accept": "application/json"},
                            cache_ttl_minutes=30)
        if not result.ok:
            raise CollectorError(result.describe())
        try:
            articles = result.json()
        except ValueError as exc:
            raise CollectorError(f"JSON không hợp lệ: {exc}") from exc
        if not isinstance(articles, list):
            raise CollectorError("Phản hồi DEV API không phải danh sách")
        items: list[CollectedItem] = []
        for position, art in enumerate(articles, start=1):
            tags = art.get("tag_list") or []
            if isinstance(tags, str):
                tags = [t.strip() for t in tags.split(",")]
            item = self.build_item(
                title=art.get("title"),
                url=art.get("url"),
                canonical=art.get("canonical_url") or art.get("url"),
                published=art.get("published_timestamp") or art.get("published_at"),
                updated=art.get("edited_at"),
                author=(art.get("user") or {}).get("name"),
                summary_text=art.get("description"),
                tags=tags,
                engagement=Engagement(
                    platform="devto",
                    reactions=art.get("public_reactions_count") or art.get("positive_reactions_count"),
                    comments=art.get("comments_count"),
                    list_name=f"devto_top_{params['top']}d",
                    list_position=position,
                    list_size=len(articles),
                ),
                raw={"reading_time": art.get("reading_time_minutes")},
                extraction_method="api",
            )
            if item:
                items.append(item)
            if len(items) >= self.max_items:
                break
        return items


class GitHubSearchCollector(BaseCollector):
    """Recently created repositories ranked by stars (GitHub REST Search API).

    GitHub does not offer an official API for the /trending page; repositories created in
    the run window (default: the last ``run.window_hours`` hours) sorted by stars is the
    closest verifiable, official signal. Quality filters (forks, not a fork, not archived)
    are part of the *query*: the top of the raw star ranking is dominated by star-farmed bait
    repositories with zero forks, so filtering only after fetching one page left nothing.

    With ``options.releases_repo: owner/name`` the collector instead reads that repository's
    releases from the REST API (the ``releases.atom`` feed is disallowed by github.com's
    robots.txt: ``Disallow: /*.atom$``).
    """

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        token = self.ctx.env("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def search_query(self) -> str:
        hours = float(self.options.get("created_within_hours", self.ctx.config.settings.run.window_hours))
        since = (self.ctx.now - timedelta(hours=hours)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        min_stars = int(self.options.get("min_stars", 50))
        min_forks = int(self.options.get("min_forks", 0))
        parts = [f"created:>={since}", f"stars:>={min_stars}"]
        if min_forks > 0:
            parts.append(f"forks:>={min_forks}")
        parts += ["fork:false", "archived:false"]
        return " ".join(parts)

    def collect(self) -> list[CollectedItem]:
        if self.options.get("releases_repo"):
            return self._collect_releases(str(self.options["releases_repo"]))
        params = {
            "q": self.search_query(),
            "sort": "stars",
            "order": "desc",
            "per_page": max(1, min(100, int(self.options.get("per_page", 100)))),
        }
        result = self.fetch(self.source.url, params=params, headers=self._headers(), cache_ttl_minutes=60)
        if not result.ok:
            raise CollectorError(result.describe())
        try:
            repos = result.json().get("items", [])
        except (ValueError, AttributeError) as exc:
            raise CollectorError(f"JSON không hợp lệ: {exc}") from exc
        spam = [re.compile(p, re.I) for p in self.options.get("exclude_patterns", DEFAULT_REPO_SPAM)]
        min_forks = int(self.options.get("min_forks", 0))
        rings = star_farm_rings(repos)
        readme_budget = int(self.options.get("readme_max", 12))
        owner_budget = int(self.options.get("owner_checks_max", 12))
        self._api_exhausted = False
        items: list[CollectedItem] = []
        dropped: list[str] = []
        for position, repo in enumerate(repos, start=1):
            description = repo.get("description") or ""
            full_name = repo.get("full_name") or ""
            haystack = f"{full_name} {description}"
            if any(p.search(haystack) for p in spam):
                dropped.append(f"{full_name} (tên/mô tả khớp mẫu repo mồi nhử)")  # repo mồi nhử thường kèm sao ảo
                continue
            if int(repo.get("forks_count") or 0) < min_forks:
                continue
            if repo.get("archived") or repo.get("disabled") or repo.get("fork"):
                continue
            signals = repo_spam_signals(repo, self.ctx.now, in_ring=full_name in rings)
            readme = ""
            if readme_budget > 0 and not self._api_exhausted and re.fullmatch(r"[\w.-]+/[\w.-]+", full_name):
                readme_budget -= 1
                readme = self._readme(full_name)
                signals += readme_spam_signals(readme)
            login = (repo.get("owner") or {}).get("login") or ""
            if owner_budget > 0 and not self._api_exhausted and login and signals \
                    and (repo.get("owner") or {}).get("type", "User") == "User":
                owner_budget -= 1
                signals += owner_age_signals(self._owner_created(login), repo, self.ctx.now)
            score = sum(weight for _, weight in signals)
            if score >= SPAM_SCORE_THRESHOLD:
                dropped.append(f"{full_name} ({', '.join(name for name, _ in signals)})")
                continue
            license_info = repo.get("license") or {}
            spdx = license_info.get("spdx_id")
            tags = list(repo.get("topics") or [])
            if repo.get("language"):
                tags.append(repo["language"])
            readme_text = readme_excerpt(readme)
            if count_words(readme_text) >= README_MIN_WORDS:
                tags.append(README_TAG)  # có README đủ dài -> bước nghiên cứu đọc được toàn văn (trang repo)
            summary = description
            if count_words(description) < 25 and readme_text:
                summary = f"{description} — {readme_text}" if description else readme_text
            item = self.build_item(
                title=f"{repo.get('full_name')}: {description}" if description else repo.get("full_name"),
                url=repo.get("html_url"),
                published=repo.get("created_at"),
                updated=repo.get("pushed_at"),
                author=(repo.get("owner") or {}).get("login"),
                summary_text=summary,
                tags=tags,
                engagement=Engagement(
                    platform="github",
                    stars=repo.get("stargazers_count"),
                    forks=repo.get("forks_count"),
                    list_name="github_new_repos_by_stars",
                    list_position=position,
                    list_size=len(repos),
                ),
                license=spdx if spdx and spdx != "NOASSERTION" else (license_info.get("name") or "Không rõ"),
                raw={"full_name": repo.get("full_name"), "language": repo.get("language"),
                     "spam_signals": [name for name, _ in signals]},
                extraction_method="api",
            )
            if item:
                items.append(item)
        if dropped:
            log.info("GitHub: loại %d repo có dấu hiệu sao ảo/spam: %s", len(dropped), "; ".join(dropped[:8]))
        return items

    # ------------------------------------------------------------------ enrichment (README, owner age)
    def _api_get(self, url: str, *, accept: str, ttl_minutes: float) -> Any:
        headers = {**self._headers(), "Accept": accept}
        result = self.http.get(url, headers=headers, cache_ttl_minutes=ttl_minutes)
        remaining = result.headers.get("x-ratelimit-remaining")
        if result.status in (403, 429) or (remaining is not None and remaining.isdigit() and int(remaining) <= 2):
            # Tôn trọng hạn mức REST API (60 request/giờ khi không có token): dừng làm giàu dữ liệu lần chạy này.
            self._api_exhausted = True
            log.info("GitHub API sắp hết hạn mức (%s) — dừng đọc README/tài khoản", remaining or result.status)
        return result if result.ok else None

    def _readme(self, full_name: str) -> str:
        result = self._api_get(f"https://api.github.com/repos/{full_name}/readme",
                               accept="application/vnd.github.raw", ttl_minutes=24 * 60)
        if result is None:
            return ""
        return result.text[:60000]

    def _owner_created(self, login: str) -> datetime | None:
        if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", login):
            return None
        result = self._api_get(f"https://api.github.com/users/{login}", accept="application/vnd.github+json",
                               ttl_minutes=7 * 24 * 60)
        if result is None:
            return None
        try:
            return parse_iso(result.json().get("created_at"))
        except (ValueError, AttributeError):
            return None

    def _collect_releases(self, repo: str) -> list[CollectedItem]:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            raise CollectorError(f"releases_repo không hợp lệ: {repo!r}")
        url = f"https://api.github.com/repos/{repo}/releases"
        result = self.fetch(url, params={"per_page": max(1, min(30, self.max_items))}, headers=self._headers(),
                            cache_ttl_minutes=60)
        if not result.ok:
            raise CollectorError(result.describe())
        try:
            releases = result.json()
        except ValueError as exc:
            raise CollectorError(f"JSON không hợp lệ: {exc}") from exc
        if not isinstance(releases, list):
            raise CollectorError("Phản hồi GitHub releases API không phải danh sách")
        items: list[CollectedItem] = []
        for release in releases:
            if not isinstance(release, dict) or release.get("draft"):
                continue
            name = (release.get("name") or release.get("tag_name") or "").strip()
            item = self.build_item(
                title=f"{repo} {name}" if name and repo.split("/")[-1].lower() not in name.lower() else name,
                url=release.get("html_url"),
                published=release.get("published_at") or release.get("created_at"),
                author=(release.get("author") or {}).get("login"),
                summary_text=(release.get("body") or "")[:1200],
                tags=["release", repo] + (["prerelease"] if release.get("prerelease") else []),
                raw={"tag_name": release.get("tag_name"), "repo": repo},
                extraction_method="api",
            )
            if item:
                items.append(item)
            if len(items) >= self.max_items:
                break
        return items


class RedditCollector(BaseCollector):
    """Top posts of selected subreddits via Reddit's OAuth API (app-only client credentials)."""

    TOKEN_URL = "https://www.reddit.com/api/v1/access_token"  # noqa: S105 - endpoint URL, not a secret

    def _token(self) -> str:
        client_id = self.ctx.env("REDDIT_CLIENT_ID")
        secret = self.ctx.env("REDDIT_CLIENT_SECRET")
        if not client_id or not secret:
            raise CollectorError("Thiếu REDDIT_CLIENT_ID/REDDIT_CLIENT_SECRET")
        result = self.http.request_json(
            "POST", self.TOKEN_URL, data={"grant_type": "client_credentials"}, auth=(client_id, secret)
        )
        if not result.ok:
            raise CollectorError(f"OAuth thất bại: {result.describe()}")
        token = result.json().get("access_token")
        if not token:
            raise CollectorError("Reddit không trả access_token")
        return token

    def collect(self) -> list[CollectedItem]:
        token = self._token()
        headers = {"Authorization": f"Bearer {token}"}
        time_filter = self.options.get("time_filter", "day")
        limit = int(self.options.get("limit", 15))
        items: list[CollectedItem] = []
        for sub in self.options.get("subreddits", []):
            url = f"{self.source.url.rstrip('/')}/r/{sub}/top"
            result = self.http.request_json("GET", f"{url}?t={time_filter}&limit={limit}", headers=headers)
            if not result.ok:
                continue
            try:
                payload = result.json()
            except ValueError:  # một subreddit trả HTML/trang lỗi không làm mất cả 7 subreddit
                log.warning("Reddit r/%s: phản hồi không phải JSON", sub)
                continue
            data = payload.get("data") if isinstance(payload, dict) else None
            children = (data or {}).get("children", []) if isinstance(data, dict) else []
            for position, child in enumerate(children, start=1):
                post = child.get("data") or {}
                if post.get("over_18") or post.get("stickied"):
                    continue
                permalink = f"https://www.reddit.com{post.get('permalink', '')}"
                link = post.get("url_overridden_by_dest") or post.get("url") or permalink
                created = post.get("created_utc")
                item = self.build_item(
                    title=post.get("title"),
                    url=link,
                    published=datetime.fromtimestamp(float(created), tz=UTC) if created else None,
                    author=post.get("author"),
                    summary_text=(post.get("selftext") or "")[:1200],
                    tags=[f"r/{sub}"] + ([post["link_flair_text"]] if post.get("link_flair_text") else []),
                    engagement=Engagement(
                        platform="reddit",
                        reactions=post.get("score"),
                        comments=post.get("num_comments"),
                        list_name=f"r/{sub} top {time_filter}",
                        list_position=position,
                        list_size=len(children),
                    ),
                    license="Nội dung thuộc người đăng trên Reddit; chỉ dùng tiêu đề và liên kết",
                    raw={"permalink": permalink, "subreddit": sub},
                    extraction_method="api",
                )
                if item:
                    items.append(item)
        return items


class ProductHuntCollector(BaseCollector):
    """Today's ranked launches via the Product Hunt API v2 (GraphQL, developer token)."""

    QUERY = """
    query($first: Int!, $after: DateTime!) {
      posts(first: $first, order: RANKING, postedAfter: $after) {
        edges { node { id name tagline description url website votesCount commentsCount createdAt
                       topics(first: 5) { edges { node { name } } } } }
      }
    }"""

    def collect(self) -> list[CollectedItem]:
        token = self.ctx.env("PRODUCTHUNT_TOKEN")
        if not token:
            raise CollectorError("Thiếu PRODUCTHUNT_TOKEN")
        after = isoformat(self.ctx.now - timedelta(hours=24))
        result = self.http.request_json(
            "POST",
            self.source.url,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            json_body={"query": self.QUERY, "variables": {"first": int(self.options.get("first", 20)),
                                                          "after": after}},
        )
        if not result.ok:
            raise CollectorError(result.describe())
        payload = result.json()
        if payload.get("errors"):
            raise CollectorError(f"GraphQL errors: {payload['errors'][:1]}")
        edges = (((payload.get("data") or {}).get("posts") or {}).get("edges")) or []
        items: list[CollectedItem] = []
        for position, edge in enumerate(edges, start=1):
            node = edge.get("node") or {}
            topics = [t["node"]["name"] for t in (node.get("topics") or {}).get("edges", []) if t.get("node")]
            item = self.build_item(
                title=f"{node.get('name')}: {node.get('tagline')}" if node.get("tagline") else node.get("name"),
                url=node.get("url"),
                published=node.get("createdAt"),
                summary_text=node.get("description") or node.get("tagline"),
                tags=topics,
                engagement=Engagement(
                    platform="producthunt",
                    reactions=node.get("votesCount"),
                    comments=node.get("commentsCount"),
                    list_name="producthunt_today_ranking",
                    list_position=position,
                    list_size=len(edges),
                ),
                raw={"website": node.get("website")},
                extraction_method="api",
            )
            if item:
                items.append(item)
        return items
