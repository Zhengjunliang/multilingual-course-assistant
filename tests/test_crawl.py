"""The crawler's politeness and boundaries are code, not convention: robots
disallow, the page cap, the attachment size cap and scope filtering must all
hold against an in-memory fetcher — no test ever touches the network."""

import json
import threading
import time
from itertools import pairwise
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from rag.crawl import (
    DEFAULT_SCOPE,
    MAX_IN_FLIGHT_PER_HOST,
    RETRIES,
    Outlink,
    RegistryEntry,
    Response,
    ScopeRule,
    append_registry,
    crawl,
    extract_links,
    latest_by_url,
    read_registry,
    rule_for,
    rules_for_sections,
    sitemap_urls,
)

RULES = (ScopeRule(section="ingegneria", host="ingegneria.unifi.it"),)
WALLED = (ScopeRule(section="ingegneria", host="ingegneria.unifi.it", excluded=("/index.php/",)),)

SITEMAP = """<?xml version="1.0"?>
<urlset><url><loc>https://ingegneria.unifi.it/vp-185-per-laurearsi.html</loc></url>
<url><loc> https://ingegneria.unifi.it/vp-1-home.html </loc></url>
<url><loc>https://elsewhere.example.org/out-of-scope.html</loc></url></urlset>"""

LAUREARSI = """<html><body>
<a href="/vp-1-home.html">Home</a>
<a href="modulo_tesi.pdf">Modulo richiesta tesi</a>
<a href="https://www.unifi.it/sites/default/files/tasse.pdf">Tasse</a>
<a href="/upload/Lista%20accordi.xlsx">Lista accordi</a>
<a href="/upload/domanda_semp.rtf">Domanda SEMP</a>
<a href="https://elsewhere.example.org/out.html">Fuori scope</a>
<a href="#section">Anchor only</a>
</body></html>"""


class StubFetcher:
    def __init__(self, pages: dict[str, Response]) -> None:
        self.pages = pages
        self.requested: list[str] = []

    def get(self, url: str) -> Response:
        self.requested.append(url)
        if url not in self.pages:
            raise ConnectionError(url)
        return self.pages[url]


def page(url: str, body: bytes, content_type: str = "text/html") -> Response:
    return Response(url=url, status=200, content_type=content_type, body=body)


def site(robots: str = "User-agent: *\nAllow: /\n") -> dict[str, Response]:
    base = "https://ingegneria.unifi.it"
    return {
        f"{base}/robots.txt": page(f"{base}/robots.txt", robots.encode(), "text/plain"),
        f"{base}/sitemap.xml": page(f"{base}/sitemap.xml", SITEMAP.encode(), "text/xml"),
        f"{base}/vp-185-per-laurearsi.html": page(
            f"{base}/vp-185-per-laurearsi.html", LAUREARSI.encode()
        ),
        f"{base}/vp-1-home.html": page(f"{base}/vp-1-home.html", b"<html>home</html>"),
        f"{base}/modulo_tesi.pdf": page(
            f"{base}/modulo_tesi.pdf", b"%PDF-1.4 fake", "application/pdf"
        ),
    }


def test_rule_for_matches_host_and_prefix() -> None:
    assert rule_for("https://ingegneria.unifi.it/vp-1.html", RULES) is not None
    assert rule_for("https://www.ingegneria.unifi.it/vp-1.html", RULES) is not None
    assert rule_for("https://phdday.ingegneria.unifi.it/", RULES) is None
    assert rule_for("https://elsewhere.example.org/x", RULES) is None
    assert rule_for("mailto:segreteria@unifi.it", RULES) is None
    assert rule_for("https://ingegneria.unifi.it/index.php/it/stat/vp-1.html", WALLED) is None
    assert rule_for("https://ingegneria.unifi.it/index.php?pageid=1", WALLED) is not None


def test_sitemap_parse_is_lenient() -> None:
    """Sitemaps in the wild are not always valid XML; an XML parser would lose
    every URL of one to a single stray character."""
    # An unclosed <url>, a bare `&`, an upper-case <LOC> padded with whitespace,
    # and an entry after the root element has closed.
    broken = """<urlset>
<url><loc>https://ingegneria.unifi.it/vp-1.html?a=1&b=2</loc>
<url><LOC>
  https://ingegneria.unifi.it/vp-2.html
</LOC></url>
</urlset>
<url><loc>https://ingegneria.unifi.it/vp-3.html</loc></url>"""

    assert sitemap_urls(broken) == [
        "https://ingegneria.unifi.it/vp-1.html?a=1&b=2",
        "https://ingegneria.unifi.it/vp-2.html",
        "https://ingegneria.unifi.it/vp-3.html",
    ]


def test_extract_links_absolutizes_and_drops_fragments() -> None:
    links = dict(extract_links("https://ingegneria.unifi.it/vp-185.html", LAUREARSI))
    assert links["https://ingegneria.unifi.it/modulo_tesi.pdf"] == "Modulo richiesta tesi"
    assert "https://ingegneria.unifi.it/vp-185.html" not in links  # the bare fragment
    assert all(not url.endswith("#section") for url in links)


def test_crawl_stays_in_scope_and_downloads_pdf_attachments(tmp_path: Path) -> None:
    fetcher = StubFetcher(site())
    snapshot = crawl(fetcher, tmp_path, rules=RULES, interval=0.0)

    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    fetched = {entry["url"] for entry in manifest["pages"]}
    assert "https://ingegneria.unifi.it/vp-185-per-laurearsi.html" in fetched
    assert "https://ingegneria.unifi.it/modulo_tesi.pdf" in fetched  # attachment followed
    assert all("elsewhere.example.org" not in url for url in fetcher.requested)
    tasse = "https://www.unifi.it/sites/default/files/tasse.pdf"
    assert tasse not in fetcher.requested  # a PDF outside every scope row
    assert manifest["unvisited"] == 0

    entries = read_registry(tmp_path / "registry.jsonl")
    by_url = latest_by_url(entries)
    pdf = by_url["https://ingegneria.unifi.it/modulo_tesi.pdf"]
    assert pdf.referrer_url == "https://ingegneria.unifi.it/vp-185-per-laurearsi.html"
    assert pdf.ingest_source == "crawl"
    page_entry = by_url["https://ingegneria.unifi.it/vp-185-per-laurearsi.html"]
    modulo = Outlink(
        url="https://ingegneria.unifi.it/modulo_tesi.pdf", text="Modulo richiesta tesi"
    )
    assert modulo in page_entry.outlinks
    assert Outlink(url=tasse, text="Tasse") in page_entry.outlinks


def test_crawl_honors_robots_disallow(tmp_path: Path) -> None:
    fetcher = StubFetcher(site(robots="User-agent: *\nDisallow: /vp-185-per-laurearsi.html\n"))
    snapshot = crawl(fetcher, tmp_path, rules=RULES, interval=0.0)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    fetched = {entry["url"] for entry in manifest["pages"]}
    assert "https://ingegneria.unifi.it/vp-185-per-laurearsi.html" not in fetched
    assert "https://ingegneria.unifi.it/vp-1-home.html" in fetched


def test_crawl_stops_hard_at_the_page_cap(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    fetcher = StubFetcher(site())
    with caplog.at_level("WARNING"):
        snapshot = crawl(fetcher, tmp_path, rules=RULES, max_pages=1, interval=0.0)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["pages"]) == 1
    assert manifest["unvisited"] > 0
    assert any("page cap" in record.message for record in caplog.records)


def test_oversized_attachment_is_skipped(tmp_path: Path) -> None:
    pages = site()
    url = "https://ingegneria.unifi.it/modulo_tesi.pdf"
    pages[url] = Response(
        url=url, status=200, content_type="application/pdf", body=b"x" * (20 * 1024 * 1024 + 1)
    )
    fetcher = StubFetcher(pages)
    snapshot = crawl(fetcher, tmp_path, rules=RULES, interval=0.0)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    assert all(entry["url"] != url for entry in manifest["pages"])


def test_office_links_are_recorded_as_outlinks_but_never_fetched(tmp_path: Path) -> None:
    fetcher = StubFetcher(site())
    snapshot = crawl(fetcher, tmp_path, rules=RULES, interval=0.0)
    assert all(not url.lower().endswith((".xlsx", ".rtf")) for url in fetcher.requested)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    page_entry = latest_by_url(read_registry(tmp_path / "registry.jsonl"))[
        "https://ingegneria.unifi.it/vp-185-per-laurearsi.html"
    ]
    outlink_urls = {outlink.url for outlink in page_entry.outlinks}
    assert "https://ingegneria.unifi.it/upload/Lista%20accordi.xlsx" in outlink_urls
    assert all(not entry["url"].endswith(".xlsx") for entry in manifest["pages"])


@pytest.mark.parametrize(
    ("path", "body", "content_type"),
    [
        pytest.param(
            "/download?id=42", b"PK\x03\x04 fake xlsx", "application/vnd.ms-excel", id="office"
        ),
        pytest.param(
            "/upload/locandina.png", b"\x89PNG\r\n\x1a\n fake png", "image/png", id="image"
        ),
    ],
)
def test_a_body_neither_html_nor_pdf_is_never_stored(
    tmp_path: Path, path: str, body: bytes, content_type: str
) -> None:
    pages = site()
    base = "https://ingegneria.unifi.it"
    url = f"{base}{path}"
    pages[f"{base}/vp-1-home.html"] = page(
        f"{base}/vp-1-home.html", f'<html><a href="{path}">Modulo</a></html>'.encode()
    )
    pages[url] = page(url, body, content_type)
    fetcher = StubFetcher(pages)
    snapshot = crawl(fetcher, tmp_path, rules=RULES, interval=0.0)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    assert url in fetcher.requested  # the link filter let it through, so it was fetched...
    assert all(entry["url"] != url for entry in manifest["pages"])  # ...but never stored


def test_a_redirect_out_of_scope_is_not_stored_and_its_links_are_not_followed(
    tmp_path: Path,
) -> None:
    pages = site()
    base = "https://ingegneria.unifi.it"
    alias = f"{base}/cercachi-per-1.html"
    pages[f"{base}/vp-1-home.html"] = page(
        f"{base}/vp-1-home.html", b'<html><a href="/cercachi-per-1.html">Chi</a></html>'
    )
    pages[alias] = page(
        "https://cercachi.unifi.it/cercachi-per-1.html", b'<html><a href="a31.html">x</a></html>'
    )
    fetcher = StubFetcher(pages)
    snapshot = crawl(fetcher, tmp_path, rules=RULES, interval=0.0)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    stored = {entry["url"] for entry in manifest["pages"]}
    assert alias in fetcher.requested
    assert all("cercachi" not in url for url in stored)
    assert all("a31" not in url for url in fetcher.requested)


def test_aliases_redirecting_to_one_page_store_it_once_under_its_own_url(
    tmp_path: Path,
) -> None:
    pages = site()
    base = "https://ingegneria.unifi.it"
    target = f"{base}/vp-9-target.html"
    pages[f"{base}/vp-1-home.html"] = page(
        f"{base}/vp-1-home.html",
        b'<html><a href="/old-a.html">A</a><a href="/old-b.html">B</a></html>',
    )
    pages[f"{base}/old-a.html"] = page(target, b"<html>target</html>")
    pages[f"{base}/old-b.html"] = page(target, b"<html>target</html>")
    snapshot = crawl(StubFetcher(pages), tmp_path, rules=RULES, interval=0.0)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    stored = [entry["url"] for entry in manifest["pages"]]
    assert stored.count(target) == 1
    assert f"{base}/old-a.html" not in stored
    assert f"{base}/old-b.html" not in stored


@pytest.mark.parametrize(
    "spelling",
    [
        "http://ingegneria.unifi.it/vp-185-per-laurearsi.html",
        "https://www.ingegneria.unifi.it/vp-185-per-laurearsi.html",
        "http://www.ingegneria.unifi.it/vp-185-per-laurearsi.html",
    ],
)
def test_a_link_spelled_with_http_or_the_www_twin_is_crawled_once_as_the_table_spells_it(
    tmp_path: Path, spelling: str
) -> None:
    pages = site()
    base = "https://ingegneria.unifi.it"
    pages[f"{base}/vp-1-home.html"] = page(
        f"{base}/vp-1-home.html", f'<html><a href="{spelling}">Laurearsi</a></html>'.encode()
    )
    fetcher = StubFetcher(pages)
    snapshot = crawl(fetcher, tmp_path, rules=RULES, interval=0.0)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    in_table = f"{base}/vp-185-per-laurearsi.html"
    assert spelling not in fetcher.requested
    assert [entry["url"] for entry in manifest["pages"]].count(in_table) == 1
    home = latest_by_url(read_registry(tmp_path / "registry.jsonl"))[f"{base}/vp-1-home.html"]
    assert [outlink.url for outlink in home.outlinks] == [in_table]


def test_a_site_that_redirects_to_its_www_twin_is_stored_under_the_table_host(
    tmp_path: Path,
) -> None:
    pages = {
        url: reply.model_copy(
            update={"url": reply.url.replace("//ingegneria.", "//www.ingegneria.")}
        )
        for url, reply in site().items()
    }
    fetcher = StubFetcher(pages)
    snapshot = crawl(fetcher, tmp_path, rules=RULES, interval=0.0)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    base = "https://ingegneria.unifi.it"
    assert {entry["url"] for entry in manifest["pages"]} == {
        f"{base}/vp-185-per-laurearsi.html",
        f"{base}/vp-1-home.html",
        f"{base}/modulo_tesi.pdf",
    }
    assert all(urlsplit(url).hostname == "ingegneria.unifi.it" for url in fetcher.requested)


def test_a_path_its_row_excludes_is_never_fetched_and_stays_in_the_outlink_graph(
    tmp_path: Path,
) -> None:
    pages = site()
    base = "https://ingegneria.unifi.it"
    copy = f"{base}/index.php/it/stat/vp-1-home.html"
    pages[f"{base}/vp-1-home.html"] = page(
        f"{base}/vp-1-home.html", f'<html><a href="{copy}">Home</a></html>'.encode()
    )
    pages[copy] = page(copy, b'<html><a href="stat/vp-1-home.html">Home</a></html>')
    fetcher = StubFetcher(pages)
    snapshot = crawl(fetcher, tmp_path, rules=WALLED, interval=0.0)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    assert all("/index.php/" not in url for url in fetcher.requested)
    assert manifest["unvisited"] == 0
    home = latest_by_url(read_registry(tmp_path / "registry.jsonl"))[f"{base}/vp-1-home.html"]
    assert [outlink.url for outlink in home.outlinks] == [copy]


def test_every_host_of_the_table_is_crawled(tmp_path: Path) -> None:
    pages = site()
    www = "https://www.unifi.it"
    pages[f"{www}/robots.txt"] = page(
        f"{www}/robots.txt", b"User-agent: *\nAllow: /\n", "text/plain"
    )
    pages[f"{www}/it/studia-con-noi"] = page(
        f"{www}/it/studia-con-noi", b'<html><a href="/it/studia-con-noi/tasse">Tasse</a></html>'
    )
    pages[f"{www}/it/studia-con-noi/tasse"] = page(
        f"{www}/it/studia-con-noi/tasse", b"<html>tasse</html>"
    )
    servizi = ScopeRule(section="servizi", host="www.unifi.it", path_prefix="/it/studia-con-noi")
    snapshot = crawl(StubFetcher(pages), tmp_path, rules=(*RULES, servizi), interval=0.0)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    stored = {entry["url"] for entry in manifest["pages"]}
    assert f"{www}/it/studia-con-noi/tasse" in stored
    assert "https://ingegneria.unifi.it/vp-185-per-laurearsi.html" in stored
    assert manifest["unvisited"] == 0


class FailsFirst(StubFetcher):
    """Answers the first request for one URL with an exception or an HTTP
    status, and serves its page from the second request on."""

    def __init__(self, pages: dict[str, Response], url: str, first: Exception | int) -> None:
        super().__init__(pages)
        self._url = url
        self._first = first

    def get(self, url: str) -> Response:
        if url != self._url or url in self.requested:
            return super().get(url)
        self.requested.append(url)
        if isinstance(self._first, Exception):
            raise self._first
        return Response(url=url, status=self._first, content_type="text/html", body=b"")


@pytest.mark.parametrize("first", [ConnectionError("reset"), 503], ids=["no reply", "HTTP 503"])
def test_a_fetch_that_fails_once_is_tried_again_and_stored(
    tmp_path: Path, first: Exception | int
) -> None:
    url = "https://ingegneria.unifi.it/vp-1-home.html"
    fetcher = FailsFirst(site(), url, first)
    snapshot = crawl(fetcher, tmp_path, rules=RULES, interval=0.0)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    assert url in {entry["url"] for entry in manifest["pages"]}
    assert fetcher.requested.count(url) == 2
    assert url not in manifest["failed"]


def test_a_fetch_that_keeps_failing_is_given_up_and_named_in_the_manifest(tmp_path: Path) -> None:
    pages = site()
    base = "https://ingegneria.unifi.it"
    dead = f"{base}/vp-1-home.html"
    del pages[dead]
    gone = f"{base}/modulo_tesi.pdf"
    pages[gone] = Response(url=gone, status=404, content_type="text/html", body=b"")
    fetcher = StubFetcher(pages)
    snapshot = crawl(fetcher, tmp_path, rules=RULES, interval=0.0)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    assert fetcher.requested.count(dead) == 1 + RETRIES
    assert dead in manifest["failed"]
    assert fetcher.requested.count(gone) == 1  # a missing page is not a failed fetch
    assert gone not in manifest["failed"]
    assert f"{base}/vp-185-per-laurearsi.html" in {entry["url"] for entry in manifest["pages"]}
    assert manifest["unvisited"] == 0


class ConcurrencyProbe(StubFetcher):
    """Holds every fetch briefly and records when each request to a host
    started and the most requests a host ever had in flight at once."""

    def __init__(self, pages: dict[str, Response]) -> None:
        super().__init__(pages)
        self._lock = threading.Lock()
        self._in_flight: dict[str, int] = {}
        self.peak: dict[str, int] = {}
        self.starts: dict[str, list[float]] = {}

    def get(self, url: str) -> Response:
        host = urlsplit(url).hostname or ""
        with self._lock:
            if not url.endswith("/robots.txt"):  # fetched once, outside the request pacing
                self.starts.setdefault(host, []).append(time.perf_counter())
            self._in_flight[host] = self._in_flight.get(host, 0) + 1
            self.peak[host] = max(self.peak.get(host, 0), self._in_flight[host])
        try:
            time.sleep(0.02)
            return super().get(url)
        finally:
            with self._lock:
                self._in_flight[host] -= 1


def test_a_host_has_at_most_two_requests_in_flight(tmp_path: Path) -> None:
    pages = site()
    base = "https://ingegneria.unifi.it"
    children = [f"{base}/vp-{n}.html" for n in range(2, 10)]
    links = "".join(f'<a href="{url}">{url}</a>' for url in children)
    pages[f"{base}/vp-1-home.html"] = page(
        f"{base}/vp-1-home.html", f"<html>{links}</html>".encode()
    )
    for url in children:
        pages[url] = page(url, b"<html>leaf</html>")
    fetcher = ConcurrencyProbe(pages)
    snapshot = crawl(fetcher, tmp_path, rules=RULES, interval=0.0)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    assert set(children) <= {entry["url"] for entry in manifest["pages"]}
    assert fetcher.peak["ingegneria.unifi.it"] == MAX_IN_FLIGHT_PER_HOST


def test_requests_to_a_host_start_at_least_the_interval_apart(tmp_path: Path) -> None:
    interval = 0.1
    fetcher = ConcurrencyProbe(site())
    crawl(fetcher, tmp_path, rules=RULES, interval=interval)
    starts = fetcher.starts["ingegneria.unifi.it"]
    assert len(starts) >= 4
    gaps = [later - earlier for earlier, later in pairwise(starts)]
    assert min(gaps) >= interval - 0.02  # thread start-up and clock-tick jitter


def test_rules_for_sections_subsets_the_table_and_rejects_typos() -> None:
    subset = rules_for_sections(["servizi", "international"])
    assert {rule.section for rule in subset} == {"servizi", "international"}
    assert rules_for_sections([rule.section for rule in DEFAULT_SCOPE]) == DEFAULT_SCOPE
    with pytest.raises(ValueError, match="ingegneira"):
        rules_for_sections(["ingegneira"])


def test_registry_reader_skips_corrupt_lines(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "registry.jsonl"
    good = RegistryEntry(
        url="https://ingegneria.unifi.it/a.html",
        content_hash="ab" * 32,
        fetch_date="2026-08-22",
        ingest_run_id="crawl-x",
    )
    append_registry(path, good)
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"url": "https://truncated\n')
    append_registry(path, good.model_copy(update={"content_hash": "cd" * 32}))

    with caplog.at_level("WARNING"):
        entries = read_registry(path)
    assert len(entries) == 2
    assert latest_by_url(entries)[good.url].content_hash == "cd" * 32
    assert any("corrupt registry line" in record.message for record in caplog.records)
