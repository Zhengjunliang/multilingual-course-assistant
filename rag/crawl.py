"""Scoped crawler for the campus web source: seed sections -> snapshot + registry.

Discovery is sitemap-first (the site's own page inventory) with link-BFS as the
fallback, filtered through a deterministic scope-rule table — the LLM relevance
gate exists only on the live/autogrow path, never here (design owned by
docs/unifi-web-source.md). Politeness is non-negotiable and lives in code, not
in a convention: robots.txt honored, per host at most one request started per
second and two in flight (the hosts crawl in parallel), a hard page cap, an
honest User-Agent, attachments size-capped.

Every fetch lands in two artifacts with opposite lifecycles:
- `<out>/<run_id>/` — immutable snapshot (raw bytes + `manifest.json`), the
  corpus identity M3 evaluations cite;
- `<out>/registry.jsonl` — append-only global ledger (one row per fetch, last
  row per URL wins) serving the outlink graph, incremental refresh and
  rollback grouping. Single-process writer for the thesis phase; readers skip
  corrupt lines with a warning.

The real crawl is run by the user, never by the agent:

    uv run python -m rag.crawl --out data\\webcorpus
    uv run python -m rag.crawl --out data\\webcorpus --max-pages 10000
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import re
import time
from collections import Counter, deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING, Protocol
from urllib import robotparser
from urllib.parse import urldefrag, urljoin, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field

from rag.probe import configure_cli_logging

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence
    from concurrent.futures import Future

logger = logging.getLogger(__name__)

USER_AGENT = (
    "multilingual-course-assistant/0.1 (UniFi bachelor thesis, retrieval index, not model training)"
)
REQUEST_INTERVAL_SECONDS = 1.0
MAX_IN_FLIGHT_PER_HOST = 2
# A fetch that got no reply, or one of these statuses, may pass on a later try
# (Scrapy's RETRY_TIMES and RETRY_HTTP_CODES defaults).
RETRIES = 2
RETRIED_STATUSES = frozenset({408, 429, 500, 502, 503, 504, 522, 524})
DEFAULT_MAX_PAGES = 500
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
FETCH_TIMEOUT_SECONDS = 30.0

# Attachments are PDF-only: office files on these sites are blank fill-in
# templates (moduli), not content — links to them are never followed.
SKIPPED_EXTENSIONS = (".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".rtf", ".odt", ".zip")
HTML_MEDIA_TYPES = frozenset({"text/html", "application/xhtml+xml"})


class ScopeRule(BaseModel):
    """One row of the scope table (docs/unifi-web-source.md owns the table).

    Deliberately host+path based, not domain-locked: student-critical hosts
    outside unifi.it (DSU, CISIA...) enter as explicit rows.
    """

    model_config = ConfigDict(frozen=True)

    section: str
    host: str
    path_prefix: str = "/"
    # Path prefixes under the row that hold no page of their own: a crawl that
    # followed them would never drain.
    excluded: tuple[str, ...] = ()


# Seed sections, kept in sync with the table in docs/unifi-web-source.md.
# Each path_prefix must be a real page: it doubles as the link-BFS seed URL
# (calibrated against the live site).
DEFAULT_SCOPE = (
    ScopeRule(
        section="ingegneria",
        host="www.ingegneria.unifi.it",
        excluded=("/index.php/", "/stat/"),
    ),
    ScopeRule(section="servizi", host="www.unifi.it", path_prefix="/it/studia-con-noi"),
    ScopeRule(section="mobilita", host="www.unifi.it", path_prefix="/it/ateneo/nel-mondo"),
    ScopeRule(section="international", host="www.unifi.it", path_prefix="/en/"),
)


def rules_for_sections(
    names: Iterable[str], rules: Sequence[ScopeRule] = DEFAULT_SCOPE
) -> tuple[ScopeRule, ...]:
    """Subset of the scope table by section slug; unknown slugs are an error —
    a typo silently crawling nothing would read as an empty site."""
    wanted = set(names)
    unknown = wanted - {rule.section for rule in rules}
    if unknown:
        raise ValueError(f"unknown sections: {sorted(unknown)}")
    return tuple(rule for rule in rules if rule.section in wanted)


class Outlink(BaseModel):
    model_config = ConfigDict(frozen=True)

    url: str
    text: str


class RegistryEntry(BaseModel):
    """One append-only ledger row; field semantics shared with the chunk
    payload contract (docs/rag-pipeline.md 3.6)."""

    model_config = ConfigDict(frozen=True)

    url: str
    content_hash: str
    fetch_date: str
    ingest_run_id: str
    ingest_source: str = "crawl"
    trigger: str | None = None
    referrer_url: str | None = None
    section: str | None = None
    outlinks: list[Outlink] = Field(default_factory=list[Outlink])


class Response(BaseModel):
    model_config = ConfigDict(frozen=True)

    url: str
    status: int
    content_type: str
    body: bytes


class Fetcher(Protocol):
    """The one network surface: tests substitute an in-memory stub, the CLI
    builds the httpx-backed real thing."""

    def get(self, url: str) -> Response: ...


class HttpxFetcher:
    def __init__(self) -> None:
        import httpx

        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=FETCH_TIMEOUT_SECONDS,
            follow_redirects=True,
        )

    def get(self, url: str) -> Response:
        reply = self._client.get(url)
        return Response(
            url=str(reply.url),
            status=reply.status_code,
            content_type=reply.headers.get("content-type", ""),
            body=reply.content,
        )


def is_pdf(url: str, content_type: str) -> bool:
    """PDF by declared type or by extension: an extensionless download URL and
    a server that types everything `application/octet-stream` each need the
    other half. Shared with the live ingest path, which routes on the same
    judgment."""
    return "pdf" in content_type or url.lower().endswith(".pdf")


def supported_content(url: str, content_type: str) -> bool:
    """The second net after the link filter: an office file at an extensionless
    URL and an image a page links both slip past it, and the declared type is
    what stops them — only a PDF or an HTML page is stored. Shared with the live
    ingest path — a student can paste the same kind of URL the crawler stumbles
    on."""
    if is_pdf(url, content_type):
        return True
    media_type = content_type.partition(";")[0].strip().lower()
    return media_type in HTML_MEDIA_TYPES


def _site(host: str | None) -> str:
    return (host or "").removeprefix("www.")


def rule_for(url: str, rules: Sequence[ScopeRule]) -> ScopeRule | None:
    """A host and its `www.` twin are one site: either spelling is in scope."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return None
    site = _site(parts.hostname)
    for rule in rules:
        if (
            site == _site(rule.host)
            and parts.path.startswith(rule.path_prefix)
            and not parts.path.startswith(rule.excluded)
        ):
            return rule
    return None


def as_in_table(url: str, rules: Sequence[ScopeRule]) -> str:
    """An in-scope URL in its one spelling, `https://` and the host as its row
    writes it; any other URL unchanged. The scope table's sites serve https and
    redirect one of the two host spellings to the other, so every spelling
    names the same page: folding them keeps one URL per page, where pages that
    hard-code another spelling would otherwise make the whole site crawl twice."""
    rule = rule_for(url, rules)
    if rule is None:
        return url
    return urlunsplit(urlsplit(url)._replace(scheme="https", netloc=rule.host))


class _LinkParser(HTMLParser):
    """Anchor extraction on stdlib only: bs4 belongs to the parse step, and a
    crawler needs hrefs plus anchor text, nothing more."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []  # (href, anchor text)
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join("".join(self._text).split())))
            self._href = None


def extract_links(base_url: str, html: str) -> list[tuple[str, str]]:
    """Absolute, fragment-free outlinks with their anchor text; self-links
    (fragment-only anchors resolve to the page itself) are noise in the
    outlink graph and are dropped."""
    parser = _LinkParser()
    parser.feed(html)
    self_url = urldefrag(base_url).url
    seen: dict[str, str] = {}
    for href, text in parser.links:
        absolute = urldefrag(urljoin(base_url, href)).url
        if (
            absolute.startswith(("http://", "https://"))
            and absolute != self_url
            and absolute not in seen
        ):
            seen[absolute] = text
    return list(seen.items())


# Sitemaps in the wild (sitemap.php included) are not always valid XML, so the
# parse is a lenient regex for <loc> entries rather than an XML tree.
_LOC = re.compile(r"<loc>\s*(.*?)\s*</loc>", re.IGNORECASE | re.DOTALL)


def sitemap_urls(xml_text: str) -> list[str]:
    return [match.strip() for match in _LOC.findall(xml_text) if match.strip()]


class RobotsCache:
    """One robots.txt fetch per host; unreachable robots means allow (the
    standard's own default), a parseable one is honored strictly."""

    def __init__(self, fetcher: Fetcher) -> None:
        self._fetcher = fetcher
        # None = no reachable robots.txt for the host -> allow, the standard's
        # own default.
        self._parsers: dict[str, robotparser.RobotFileParser | None] = {}

    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if host not in self._parsers:
            parser: robotparser.RobotFileParser | None = None
            try:
                reply = self._fetcher.get(f"{parts.scheme}://{host}/robots.txt")
                if reply.status == 200:
                    parser = robotparser.RobotFileParser()
                    parser.parse(reply.body.decode("utf-8", errors="replace").splitlines())
            except Exception:  # unreachable robots stays None -> allow
                parser = None
            self._parsers[host] = parser
        cached = self._parsers[host]
        return True if cached is None else cached.can_fetch(USER_AGENT, url)


class Throttle:
    """Minimum interval between any two requests; injectable clock/sleep so
    tests run instantly."""

    def __init__(self, interval: float = REQUEST_INTERVAL_SECONDS) -> None:
        self._interval = interval
        self._last = 0.0

    def wait(self) -> None:
        now = time.monotonic()
        remaining = self._interval - (now - self._last)
        if remaining > 0:
            time.sleep(remaining)
        self._last = time.monotonic()


def append_registry(path: Path, entry: RegistryEntry) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(entry.model_dump_json() + "\n")


def read_registry(path: Path) -> list[RegistryEntry]:
    """Corrupt lines are skipped with a warning, never fatal: the ledger must
    survive an interrupted append."""
    if not path.is_file():
        return []
    entries: list[RegistryEntry] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            entries.append(RegistryEntry.model_validate_json(line))
        except ValueError:
            logger.warning("%s:%d: corrupt registry line skipped", path.name, number)
    return entries


def latest_by_url(entries: Iterable[RegistryEntry]) -> dict[str, RegistryEntry]:
    latest: dict[str, RegistryEntry] = {}
    for entry in entries:
        latest[entry.url] = entry
    return latest


def artifact_name(url: str, suffix: str) -> str:
    """Stable per-URL artifact stem: URL paths across a site collide on
    basenames (`index.html` everywhere), hashes never do. Shared with the live
    ingest path so the same URL keeps one identity whichever way it arrived."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16] + suffix


class _Run:
    """One crawl run's state. Only the scheduling thread touches it: the fetch
    threads return replies and nothing else, so no lock is needed and the
    registry keeps a single writer."""

    def __init__(self, rules: Sequence[ScopeRule], out_dir: Path) -> None:
        self.rules = rules
        self.run_id = "crawl-" + datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        self.snapshot = out_dir / self.run_id
        self.snapshot.mkdir(parents=True, exist_ok=True)
        self.registry_path = out_dir / "registry.jsonl"
        # One FIFO per host of (url, referrer): the hosts crawl side by side.
        self.queues: dict[str, deque[tuple[str, str | None]]] = {
            rule.host: deque() for rule in rules
        }
        self.seen: set[str] = set()
        self.stored: set[str] = set()
        self.pages: list[dict[str, object]] = []
        self.attempts: Counter[str] = Counter()
        self.failed: list[str] = []

    def enqueue(self, url: str, referrer: str | None) -> None:
        """`url` is in scope and spelled as its row spells it, so its host has a queue."""
        if url not in self.seen:
            self.seen.add(url)
            self.queues[urlsplit(url).hostname or ""].append((url, referrer))

    def retry(self, url: str, referrer: str | None, why: str) -> None:
        """A failed fetch goes back to the end of its host's queue, `RETRIES`
        times; a URL that fails every time is named in the manifest, since a
        page the run could not get is not a page the site lacks."""
        self.attempts[url] += 1
        if self.attempts[url] > RETRIES:
            logger.warning("%s: %s on each of %d tries, given up", url, why, RETRIES + 1)
            self.failed.append(url)
            return
        logger.info("%s: %s, queued again", url, why)
        self.queues[urlsplit(url).hostname or ""].append((url, referrer))

    def unvisited(self) -> int:
        return sum(len(queue) for queue in self.queues.values())

    def land(self, url: str, referrer: str | None, reply: Response) -> None:
        """Store one 200 reply under the URL its redirects landed on."""
        final = as_in_table(reply.url, self.rules)
        rule = rule_for(final, self.rules)
        if rule is None:
            logger.info("%s: redirected out of scope to %s, skipping", url, final)
            return
        if final in self.stored:
            logger.info("%s: redirected to %s, already stored", url, final)
            return
        self.seen.add(final)
        pdf = is_pdf(final, reply.content_type)
        if pdf and len(reply.body) > MAX_ATTACHMENT_BYTES:
            logger.warning("%s: attachment over %d bytes, skipped", final, MAX_ATTACHMENT_BYTES)
            return
        if not supported_content(final, reply.content_type):
            logger.info("%s: unsupported content type %s, skipped", final, reply.content_type)
            return
        name = artifact_name(final, ".pdf" if pdf else ".html")
        (self.snapshot / name).write_bytes(reply.body)
        self.stored.add(final)

        outlinks: list[Outlink] = []
        if not pdf:
            html = reply.body.decode("utf-8", errors="replace")
            linked: set[str] = set()
            for href, text in extract_links(final, html):
                link = as_in_table(href, self.rules)
                if link == final or link in linked:
                    continue
                linked.add(link)
                outlinks.append(Outlink(url=link, text=text))
                if (
                    not link.lower().endswith(SKIPPED_EXTENSIONS)
                    and rule_for(link, self.rules) is not None
                ):
                    self.enqueue(link, final)

        fetch_date = datetime.now(UTC).date().isoformat()
        content_hash = hashlib.sha256(reply.body).hexdigest()
        append_registry(
            self.registry_path,
            RegistryEntry(
                url=final,
                content_hash=content_hash,
                fetch_date=fetch_date,
                ingest_run_id=self.run_id,
                referrer_url=referrer,
                section=rule.section,
                outlinks=outlinks,
            ),
        )
        self.pages.append(
            {"url": final, "file": name, "content_hash": content_hash, "fetch_date": fetch_date}
        )


def crawl(
    fetcher: Fetcher,
    out_dir: Path,
    rules: Sequence[ScopeRule] = DEFAULT_SCOPE,
    max_pages: int = DEFAULT_MAX_PAGES,
    interval: float = REQUEST_INTERVAL_SECONDS,
) -> Path:
    """BFS within the scope table; returns the snapshot directory.

    HTML pages enqueue their in-scope outlinks, and an in-scope PDF is
    downloaded as a leaf attachment (never expanded); any other link stays in
    the page's outlinks, where the deepening loop can reach it. A fetch is
    judged by the URL its redirects land on: scope, identity, the base of its
    relative links and duplicate detection all use it, since the requested URL
    may be an alias of a page stored already or of a host outside the table.
    Each host has its own queue and the hosts crawl in parallel: a host has at
    most `MAX_IN_FLIGHT_PER_HOST` requests in flight, started at least
    `interval` seconds apart, while a slow server is still answering.
    The page cap is a hard stop, logged and recorded as the manifest's
    `unvisited` count — a silently truncated crawl would read as full coverage.
    """
    run = _Run(rules, out_dir)
    robots = RobotsCache(fetcher)
    throttle = Throttle(interval)

    sitemap_hosts: set[str] = set()
    for rule in rules:
        if rule.host not in sitemap_hosts:
            sitemap_hosts.add(rule.host)
            for name in ("sitemap.xml", "sitemap.php"):
                try:
                    throttle.wait()
                    reply = fetcher.get(f"https://{rule.host}/{name}")
                except Exception:  # a host without this sitemap flavor, not an error
                    logger.info("https://%s/%s: not available", rule.host, name)
                    continue
                if reply.status != 200:
                    continue
                for listed in sitemap_urls(reply.body.decode("utf-8", errors="replace")):
                    url = as_in_table(listed, rules)
                    if rule_for(url, rules) and not url.lower().endswith(SKIPPED_EXTENSIONS):
                        run.enqueue(url, None)
        # The link-BFS fallback seed when sitemaps are missing.
        run.enqueue(f"https://{rule.host}{rule.path_prefix}", None)

    in_flight = dict.fromkeys(run.queues, 0)
    last_start = dict.fromkeys(run.queues, time.monotonic())
    pending: dict[Future[Response], tuple[str, str | None, str]] = {}
    fetched = 0
    with ThreadPoolExecutor(max_workers=MAX_IN_FLIGHT_PER_HOST * len(run.queues)) as pool:
        while True:
            next_start = math.inf
            for host, queue in run.queues.items():
                while (
                    queue
                    and in_flight[host] < MAX_IN_FLIGHT_PER_HOST
                    and fetched + len(pending) < max_pages
                ):
                    start_at = last_start[host] + interval
                    if start_at > time.monotonic():
                        next_start = min(next_start, start_at)
                        break
                    url, referrer = queue.popleft()
                    if url in run.stored or not robots.allowed(url):
                        continue
                    last_start[host] = time.monotonic()
                    in_flight[host] += 1
                    pending[pool.submit(fetcher.get, url)] = (url, referrer, host)
            if not pending:
                if next_start == math.inf:
                    break
                time.sleep(max(0.0, next_start - time.monotonic()))
                continue
            timeout = None if next_start == math.inf else max(0.0, next_start - time.monotonic())
            done, _ = wait(pending, timeout=timeout, return_when=FIRST_COMPLETED)
            for future in done:
                url, referrer, host = pending.pop(future)
                in_flight[host] -= 1
                try:
                    reply = future.result()
                except Exception:  # one dead URL must not end the run
                    run.retry(url, referrer, "no reply")
                    continue
                if reply.status in RETRIED_STATUSES:
                    run.retry(url, referrer, f"HTTP {reply.status}")
                    continue
                if reply.status != 200:
                    logger.info("%s: HTTP %d, skipping", url, reply.status)
                    continue
                fetched += 1
                run.land(url, referrer, reply)

    if run.unvisited():
        logger.warning(
            "page cap %d reached with %d URLs still queued — coverage is partial",
            max_pages,
            run.unvisited(),
        )
    manifest = {
        "run_id": run.run_id,
        "created_at": datetime.now(UTC).isoformat(),
        "rules": [rule.model_dump() for rule in rules],
        "max_pages": max_pages,
        "unvisited": run.unvisited(),
        "failed": run.failed,
        "pages": run.pages,
    }
    (run.snapshot / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    logger.info("%s: %d artifacts -> %s", run.run_id, len(run.pages), run.snapshot)
    return run.snapshot


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="webcorpus root directory")
    parser.add_argument(
        "--max-pages",
        type=int,
        default=DEFAULT_MAX_PAGES,
        help="hard page cap; the manifest's `unvisited` is 0 when the run drained its scope",
    )
    parser.add_argument(
        "--sections",
        default=None,
        help="comma-separated subset of the scope table (default: all sections); "
        "lets a follow-up run spend the page cap on new sections only",
    )
    args = parser.parse_args(argv)

    configure_cli_logging()
    rules = rules_for_sections(args.sections.split(",")) if args.sections else DEFAULT_SCOPE
    snapshot = crawl(HttpxFetcher(), args.out, rules=rules, max_pages=args.max_pages)
    print(f"snapshot: {snapshot}")


if __name__ == "__main__":
    main()
