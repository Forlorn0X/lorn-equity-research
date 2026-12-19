#!/usr/bin/env python3
"""Download a run's sources, convert HTML to text and split pages in one call.

Input: a small ``sources.yaml`` in the run folder (or ``--config PATH``)::

    run: 2026-12-19
    sources:
      - id: S1
        url: https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm
        filename: NVDA_FY2026_10-K.htm
        kind: annual_report          # optional: annual_report | quarterly_report | filing | other | market_data
        title: ...                   # optional, copied into indexes
        page_split: true             # optional; HTML filings default to true, everything else false
        market_date: 2026-12-19      # optional; market data is dated in the filename and never silently reused

A YAML subset is parsed with a ~60-line reader, so PyYAML is not a new required
dependency (``requirements.txt`` stays unchanged).  Flat ``key: value`` entries
and ``- id: ...`` list items with scalar or inline ``[a, b]`` values are
supported; deeply nested YAML is rejected with a clear message.

For every source it:

1. downloads the bytes (SEC, Yahoo, Stock Analysis, anything) through
   ``_step.polite_get``: at most 10 requests per second per host, a contact
   ``User-Agent``, backoff on 429/503, at most 3 attempts.  Files are fetched
   concurrently (SEC requests still pass through the per-host limiter, so a
   burst of SEC filings is spread at <= 10 req/s);
2. skips the download when ``sources/index.json`` already records a file whose
   SHA-256 equals the bytes on disk and the extractor version matches.  When
   the server sent an ETag / Last-Modified, a conditional request is made; a
   ``304 Not Modified`` reuses the cached file.  An unchanged ``200`` response
   is left out of the download count (``unchanged`` instead) and the file is
   not rewritten;
3. on network failure reuses a cached copy when one exists and marks the run
   ``partial`` (exit 4, source named in the marker); when nothing is cached it
   is still ``partial`` — a requested source is never silently dropped;
4. keeps the original bytes untouched under ``sources/`` (as listed in
   ``index.json``), converts HTML to readable text, and splits the text into
   pages.  Each page's **printed** page number (its footer, or the last number
   on the page) is read and verified: the page is accepted only when the
   printed number agrees with the page index and the footer is not a running
   header / a number continuing a sentence or a dollar amount.  Pages that
   cannot be verified are kept in ``pages`` with ``verified: false`` and the
   run is marked ``partial`` with the count in the marker (never a hard fail);
5. writes ``sources/extract/<id>/<stem>.txt``, ``<stem>.pages.json`` and
   ``sources/index.json``; derived files are cached under the key
   ``sha256(original bytes) + extractor version``.

Usage:
    python scripts/fetch_sources.py --run RUN_DIR [--config sources.yaml]
        [--only S1,S2] [--force-extract] [--no-extract]

Exit codes (docs/pipeline-contract.md): 0 ok, 2 bad input, 4 partial.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import io
import json
import re
import sys
import threading
import time
from datetime import date as _date
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import _step  # noqa: E402

SCRIPT = "fetch_sources"
#: Bump when the HTML->text, pagination or YAML rules change: it invalidates derived caches.
EXTRACTOR_VERSION = "1.1"
MAX_WORKERS = 4
#: A page-split filing is still accepted when at least this share of pages carries the printed page number
#: (a cover page usually has none); below it the source is named in a ``partial`` (exit 4).
MIN_VERIFIED_FRACTION = 0.8
SEC_HOSTS = {"www.sec.gov", "sec.gov", "data.sec.gov"}
CONFIG_NAMES = ("sources.yaml", "sources.yml")


class BadInput(ValueError):
    """Missing/invalid sources.yaml or run folder (exit 2)."""


# =========================================================================== tiny YAML subset
def _strip_comment(line: str) -> str:
    out, quote = [], None
    for ch in line:
        if quote:
            if ch == quote:
                quote = None
            out.append(ch)
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif ch == "#" and (not out or out[-1] in (" ", "\t")):
            break
        else:
            out.append(ch)
    return "".join(out).rstrip()


def _scalar(text: str):
    t = text.strip()
    if t == "":
        return ""
    if len(t) >= 2 and t[0] == t[-1] and t[0] in ("'", '"'):
        return t[1:-1]
    if t.startswith("[") and t.endswith("]"):
        body = t[1:-1].strip()
        if not body:
            return []
        return [_scalar(x) for x in body.split(",")]
    low = t.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if low in ("null", "~"):
        return None
    try:
        return int(t)
    except ValueError:
        pass
    try:
        return float(t)
    except ValueError:
        pass
    return t


def parse_yaml_subset(text: str) -> dict:
    """Parse the flat sources.yaml shape (top-level scalars, one list of mappings).

    Raises BadInput on constructs outside the subset so a malformed file is
    reported, never half-understood.
    """
    root: dict = {}
    current_list: str | None = None
    current_item: dict | None = None
    for no, raw in enumerate(text.splitlines(), 1):
        if "\t" in raw[: len(raw) - len(raw.lstrip())]:
            raise BadInput(f"sources.yaml line {no}: indentation must use spaces, not tabs")
        line = _strip_comment(raw)
        if not line.strip() or line.strip() in ("---", "..."):
            continue
        indent = len(line) - len(line.lstrip(" "))
        body = line.strip()
        if indent == 0:
            if ":" not in body:
                raise BadInput(f"sources.yaml line {no}: expected 'key: value'")
            key, rest = body.split(":", 1)
            key, rest = key.strip(), rest.strip()
            if rest == "":
                root[key] = []
                current_list, current_item = key, None
            else:
                if key in root:
                    raise BadInput(f"sources.yaml line {no}: duplicate top-level key {key!r}")
                root[key] = _scalar(rest)
                current_list, current_item = None, None
            continue
        if current_list is None:
            raise BadInput(f"sources.yaml line {no}: indented line outside a list")
        if body.startswith("-"):
            if not isinstance(root[current_list], list):
                raise BadInput(f"sources.yaml line {no}: {current_list!r} is not a list")
            item_rest = body[1:].strip()
            current_item = {}
            root[current_list].append(current_item)
            if item_rest:
                if ":" not in item_rest:
                    raise BadInput(f"sources.yaml line {no}: list item must be a mapping with 'key: value'")
                k, v = item_rest.split(":", 1)
                current_item[k.strip()] = _scalar(v)
            continue
        if current_item is None or ":" not in body:
            raise BadInput(f"sources.yaml line {no}: expected '- key: value' or 'key: value'")
        k, v = body.split(":", 1)
        k, v = k.strip(), v.strip()
        if k in current_item:
            raise BadInput(f"sources.yaml line {no}: duplicate key {k!r} in list item")
        current_item[k] = _scalar(v)
    return root


def _source_entries(cfg: dict) -> list[dict]:
    raw = cfg.get("sources")
    if isinstance(raw, dict):
        # mapping form: sources: {S1: {url: ..., filename: ...}, ...}
        items = []
        for sid, val in raw.items():
            if not isinstance(val, dict):
                raise BadInput(f"sources.yaml: sources.{sid} must be a mapping with url and filename")
            items.append({"id": sid, **val})
    elif isinstance(raw, list):
        items = raw
    else:
        raise BadInput("sources.yaml: missing 'sources:' list")
    if not items:
        raise BadInput("sources.yaml: 'sources:' is empty")
    out, seen = [], set()
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            raise BadInput(f"sources.yaml: sources[{i}] must be a mapping with id, url, filename")
        sid = str(it.get("id") or "").strip()
        url = str(it.get("url") or "").strip()
        filename = str(it.get("filename") or "").strip()
        if not sid or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._\-]{0,40}", sid):
            raise BadInput(f"sources.yaml: source #{i} has a missing or invalid id {sid!r}")
        if sid in seen:
            raise BadInput(f"sources.yaml: duplicate source id {sid!r}")
        seen.add(sid)
        if not re.match(r"https?://", url):
            raise BadInput(f"sources.yaml: {sid} has a missing or non-http(s) url {url!r}")
        if "://" in filename or "/" in filename or "\\" in filename or ".." in filename or not filename:
            raise BadInput(f"sources.yaml: {sid} has a missing or unsafe filename {filename!r}")
        entry = {"id": sid, "url": url, "filename": filename}
        for opt in ("kind", "title", "market_date", "note"):
            if it.get(opt) not in (None, ""):
                entry[opt] = str(it[opt])
        if "page_split" in it and it["page_split"] not in (None, ""):
            if not isinstance(it["page_split"], bool):
                raise BadInput(f"sources.yaml: {sid} page_split must be true or false")
            entry["page_split"] = it["page_split"]
        out.append(entry)
    return out


# =========================================================================== HTTP with cache
def _host(url: str) -> str:
    from urllib.parse import urlsplit

    return (urlsplit(url).hostname or "").lower()


def fetch_entry(entry: dict, src_dir: Path, cached: dict | None, force: bool, timeout: float = 60.0) -> dict:
    """Fetch one source.  Returns a dict describing the outcome (never raises for network errors)."""
    sid, url, filename = entry["id"], entry["url"], entry["filename"]
    target = src_dir / filename
    headers: dict[str, str] = {}
    disk_sha = None
    disk_ok = False
    if cached and target.is_file():
        try:
            disk_sha = _step.sha256_file(target)
        except OSError:
            disk_sha = None
        disk_ok = bool(cached.get("sha256") and cached.get("sha256") == disk_sha)
    if not force and disk_ok:
        # conditional revalidation when the server gave us a validator
        etag, last_mod = cached.get("etag"), cached.get("last_modified")
        if etag or last_mod:
            if etag:
                headers["If-None-Match"] = etag
            if last_mod:
                headers["If-Modified-Since"] = last_mod
        else:
            return {"id": sid, "status": "cached", "path": str(target), "sha256": disk_sha, "bytes": target.stat().st_size,
                    "etag": cached.get("etag"), "last_modified": cached.get("last_modified"), "downloaded": False}
    elif not force and not disk_ok and target.is_file():
        disk_ok = False  # file on disk no longer matches the recorded sha256 (or no record): refetch
    try:
        res = _step.polite_get(url, headers or None, timeout=timeout)
    except _step.FetchError as exc:
        if cached and target.is_file() and disk_ok:
            return {"id": sid, "status": "stale-cache", "path": str(target), "sha256": disk_sha, "bytes": target.stat().st_size,
                    "etag": cached.get("etag"), "last_modified": cached.get("last_modified"), "downloaded": False,
                    "error": str(exc), "http_status": exc.status}
        return {"id": sid, "status": "failed", "path": None, "sha256": None, "bytes": 0, "downloaded": False, "error": str(exc),
                "http_status": exc.status}
    if res.status == 304 and cached and disk_ok:
        return {"id": sid, "status": "cached-304", "path": str(target), "sha256": disk_sha, "bytes": target.stat().st_size,
                "etag": res.header("etag", cached.get("etag")), "last_modified": res.header("last-modified", cached.get("last_modified")),
                "downloaded": False}
    data = res.content
    if not data:
        if cached and target.is_file() and disk_ok:
            return {"id": sid, "status": "stale-cache", "path": str(target), "sha256": disk_sha, "bytes": target.stat().st_size,
                    "etag": cached.get("etag"), "last_modified": cached.get("last_modified"), "downloaded": False,
                    "error": "server returned an empty body"}
        return {"id": sid, "status": "failed", "path": None, "sha256": None, "bytes": 0, "downloaded": False,
                "error": "server returned an empty body", "http_status": res.status}
    sha = _step.sha256_bytes(data)
    if not force and disk_ok and sha == cached.get("sha256"):
        return {"id": sid, "status": "unchanged", "path": str(target), "sha256": sha, "bytes": len(data), "downloaded": False,
                "etag": res.header("etag", cached.get("etag")), "last_modified": res.header("last-modified", cached.get("last_modified"))}
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".part")
    tmp.write_bytes(data)
    import os

    os.replace(tmp, target)
    changed = not (cached and disk_ok and sha == cached.get("sha256"))
    return {"id": sid, "status": "downloaded" if changed else "unchanged",
            "path": str(target), "sha256": sha, "bytes": len(data), "downloaded": changed, "changed": changed,
            "etag": res.header("etag", cached.get("etag") if cached else None),
            "last_modified": res.header("last-modified", cached.get("last_modified") if cached else None)}


# =========================================================================== HTML -> text
_SKIP_TAGS = {"script", "style", "head", "noscript", "svg", "template", "ix:header"}
_BLOCK_TAGS = {"p", "div", "br", "li", "tr", "table", "section", "article", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "hr", "dt", "dd", "figure", "figcaption", "center"}


def html_to_text(raw: bytes | str) -> str:
    """Convert an HTML filing (including inline-XBRL ``ix:*`` markup) to readable text.

    * ``<script>/<style>/<head>`` and inline-XBRL ``<ix:header>`` hidden blocks are dropped,
    * table cells are separated by single spaces, rows end with a newline,
    * block elements end a line, inline elements join their text,
    * ``<hr style="page-break-after:always">`` (the printed page boundary in SEC filings) becomes
      a form feed so :func:`split_pages` can split and verify page numbers,
    * only ``html.parser`` is used (standard library), entities are decoded.
    """
    return _HTMLToText.convert(raw)[0]


def _decode_html_bytes(raw: bytes) -> str:
    m = re.search(rb"charset\s*=\s*[\"']?([A-Za-z0-9_\-]+)", raw[:4096])
    enc = m.group(1).decode("ascii", "ignore") if m else "utf-8"
    try:
        return raw.decode(enc, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _tidy_text(s: str) -> str:
    """Collapse whitespace line by line.  Form-feed page breaks produced from HTML page-break rules survive."""
    lines = []
    for ln in s.replace("\r\n", "\n").replace("\r", "\n").replace("\x0c", "\f").split("\n"):
        # a form feed inside a line becomes its own line so pages are delimited cleanly
        parts = ln.split("\f")
        if len(parts) > 1:
            for k, part in enumerate(parts):
                if k:
                    lines.append("\f")
                lines.append(re.sub(r"[ \t\xa0]+", " ", part).strip())
            continue
        lines.append(re.sub(r"[ \t\xa0]+", " ", ln).strip())
    # collapse runs of blank lines (never across a form feed)
    out: list[str] = []
    blank = 0
    for ln in lines:
        if ln == "":
            blank += 1
            if blank > 1 or not out or out[-1] == "\f":
                continue
        else:
            blank = 0
        out.append(ln)
    # drop blank lines directly before a form feed
    cleaned: list[str] = []
    for ln in out:
        if ln == "\f" and cleaned and cleaned[-1] == "":
            cleaned[-1] = "\f"
            continue
        cleaned.append(ln)
    return "\n".join(cleaned).strip("\n") + "\n"


# =========================================================================== printed page splitting
PAGE_NUM_RE = re.compile(r"^[\s\-–—]*(?:page\s+)?(\d{1,4})(?:\s*(?:/|of)\s*\d{1,4})?[\s\-–—]*$", re.I)
#: A footer printed at the end of the last text line, e.g. "NVIDIA Corporation 2026 Form 10-K 51"
#: or "reserved.3".  The separator is whitespace after a word character, or punctuation
#: glued straight to the number (".3", ")51", "-51"); a plain letter-digit run ("10-K", "FY2026",
#: "Q2") is never a page number.
FOOTER_TAIL_RE = re.compile(r"(?:[\s\-–—]+|(?<=[A-Za-z0-9][.,;:)\]]))(\d{1,4})\s*$")


class _HTMLToText:
    """HTML -> text with its own page-break accounting so a glued footer stays detectable."""

    @staticmethod
    def convert(raw: bytes | str) -> tuple[str, int]:
        from html.parser import HTMLParser

        text = _decode_html_bytes(raw) if isinstance(raw, bytes) else raw

        class P(HTMLParser):
            def __init__(self):
                super().__init__(convert_charrefs=True)
                self.out: list[str] = []
                self.skip = 0
                self.breaks = 0

            def handle_starttag(self, tag, attrs):
                t = tag.lower()
                if t in _SKIP_TAGS or t.startswith("ix:header"):
                    self.skip += 1
                    return
                if t == "hr":
                    style = " ".join(str(v) for k, v in attrs if v and k.lower() in ("style", "class")).lower()
                    if "page-break" in style or "break-after" in style or "break-before" in style or "pagebreak" in style:
                        self.out.append("\f")
                        self.breaks += 1
                    else:
                        self.out.append("\n")
                    return
                if t in ("td", "th"):
                    self.out.append(" ")
                elif t in _BLOCK_TAGS or t in ("div", "p"):
                    self.out.append("\n")

            def handle_startendtag(self, tag, attrs):
                if tag.lower() == "hr":
                    self.handle_starttag(tag, attrs)
                elif tag.lower() == "br":
                    self.out.append("\n")

            def handle_endtag(self, tag):
                t = tag.lower()
                if t in _SKIP_TAGS or t.startswith("ix:header"):
                    if self.skip > 0:
                        self.skip -= 1
                    return
                if t in ("td", "th"):
                    self.out.append(" ")
                elif t in _BLOCK_TAGS or t in ("div", "p"):
                    self.out.append("\n")

            def handle_data(self, data):
                if self.skip:
                    return
                data = data.replace("\xa0", " ").replace("\u200b", "")
                data = re.sub(r"[\r\n\t]+", " ", data)
                data = re.sub(r" {2,}", " ", data)
                if data == "":
                    return
                self.out.append(data)

        p = P()
        try:
            p.feed(text)
            p.close()
        except Exception:
            plain = re.sub(r"<[^>]+>", " ", text)
            return _tidy_text(plain), 0
        return _tidy_text("".join(p.out)), p.breaks


def html_to_text(raw: bytes | str) -> str:
    """Convert an HTML filing (including inline-XBRL ``ix:*`` markup) to readable text.

    * ``<script>/<style>/<head>`` and inline-XBRL ``<ix:header>`` hidden blocks are dropped,
    * table cells are separated by single spaces, rows end with a line break,
    * block elements end a line, inline elements join their text,
    * ``<hr style="page-break-after:always">`` (the SEC's printed page boundary) becomes a
      form feed so :func:`split_pages` can split and verify page numbers,
    * only ``html.parser`` is used (standard library), entities are decoded.
    """
    return _HTMLToText.convert(raw)[0]
    head = raw[:2048].lstrip().lower()
    if name.lower().endswith((".htm", ".html", ".xhtml")):
        return True
    return head.startswith((b"<!doctype html", b"<html", b"<?xml")) and (b"<html" in raw[:4096].lower() or b"<document" in head or b"<xbrl" in raw[:65536].lower() or b"<ix:" in raw[:200000].lower())


def _looks_like_html(raw: bytes, name: str) -> bool:
    head = raw[:2048].lstrip().lower()
    if name.lower().endswith((".htm", ".html", ".xhtml")):
        return True
    return head.startswith((b"<!doctype html", b"<html", b"<?xml", b"<document")) and (b"<html" in raw[:8192].lower() or b"<document" in head or b"<xbrl" in raw[:65536].lower() or b"<ix:" in raw[:200000].lower())


def _printed_number(lines: list[str], index: int | None = None) -> tuple[str | None, int]:
    """Find the printed page number on a page.

    Two layouts are trusted from the text alone; a third is recovered only against the page sequence:

    1. its own line at the foot of the page (``12``, ``Page 12``, ``12 of 85``);
    2. printed at the end of the last text line, glued to punctuation (``reserved.3``, ``10-K.51``)
       or carried by an explicit running-footer phrase (``Form 10-K 51``, ``Annual Report 7``);
    3. glued to the last word with no separator at all (``...demand.12``, ``gnature572``) when
       text extraction merged the footer into the sentence: recovered by :func:`_glued_footer`,
       which only accepts a number equal to the page sequence.

    When ``index`` is given, a trailing number that disagrees with the page sequence and reads as
    the continuation of an amount (the line above ends in "was", "of", "total", ...) is not a page
    number at all.
    """
    nonempty = [ln.strip() for ln in lines if ln.strip()]
    if not nonempty:
        return None, 0
    _amount_lead = re.compile(r"(?:[$€£]|\b(?:was|were|is|are|of|at|in|to|by|for|from|than|approximately|about|total(?:ed)?|equals?|up|down)\b)\s*$", re.I)

    def _reads_as_amount(prev_line: str, found: int) -> bool:
        return index is not None and found != index and bool(_amount_lead.search(prev_line))

    for pos in range(len(nonempty) - 1, max(-1, len(nonempty) - 4), -1):
        ln = nonempty[pos]
        m = PAGE_NUM_RE.match(ln)
        if m and 0 < int(m.group(1)) <= 4000:
            if pos > 0 and _reads_as_amount(nonempty[pos - 1], int(m.group(1))):
                return None, 0
            return m.group(1), int(m.group(1))
    last = nonempty[-1]
    m = FOOTER_TAIL_RE.search(last)
    if m and 0 < int(m.group(1)) <= 4000:
        found = int(m.group(1))
        before = last[:m.start(1)]
        prev_char = before[-1] if before else ""
        prev2 = before[-2] if len(before) > 1 else ""
        # digits glued to punctuation ("reserved.3", "10-K.51", "(7)") count as a footer; "10-K 51" or "Form 10-K 12" too
        glued_to_punct = prev_char in ".,;:)]" and not prev2.isalnum()
        footer_like = bool(re.search(r"(?:\b10-[KQ]\b|form\s+10-[KQ]|annual\s+report|quarterly\s+report|\bpage\b|\bexhibit\b)", before, re.I))
        tail_is_amount = bool(_amount_lead.search(before)) or (len(nonempty) > 1 and bool(_amount_lead.search(nonempty[-2])))
        if len(last) <= 120 and not tail_is_amount:
            if glued_to_punct or footer_like:
                return m.group(1), found
            # a bare trailing number is only trusted when it equals the page sequence the document itself
            # gives us, and the line above does not read like the start of an amount ("Total revenue was")
            if index is not None and found == index:
                return m.group(1), found
    return None, 0


def _glued_footer(text: str, index: int) -> str | None:
    """Recover a page number that text extraction glued to a word or sentence (no separator at all).

    Only called when the page failed the separator-based checks.  Accepts a trailing
    ``<word><digits>`` or ``<punct><digits>`` when the digits equal ``index`` or are the last
    digit(s) of ``index`` (e.g. ``demand.12`` on page 12, ``gnature572`` on page 572).
    A number that is part of a year (``FY2026``) is not glued to a letter at its start: the
    digits must be the whole trailing token right after a lowercase letter, or after punctuation.
    """
    tail = text.rstrip()[-24:]
    m = re.search(r"([A-Za-z]{2,}|[.,;:)\]])(\d{1,4})\s*$", tail)
    if not m:
        return None
    digits = m.group(2)
    if int(digits) == index:
        return digits
    return None


def split_pages(text: str, expect: list[int] | None = None) -> list[dict]:
    """Split a filing's text (with form-feed or ``===== PAGE n =====`` markers) into printed pages.

    Returns ``[{index, printed, verified, method, text}]``.  ``index`` is the 1-based page
    sequence in the file; ``printed`` is the number printed on the page footer (or None);
    ``verified`` is True only when the printed number equals the page sequence (and, when
    given, ``expect`` contains the sequence).  ``method`` records how the number was read:
    ``line`` (its own footer line), ``tail`` (end of the last text line), ``glued`` (recovered
    after text extraction glued the footer to a word) or ``none``.
    """
    if "===== PAGE " in text[:2000] or "\n===== PAGE " in text:
        raw_pages = re.split(r"(?m)^===== PAGE \d+ =====\s*$", text)
        raw_pages = [p for p in raw_pages if p.strip()]
    elif "\f" in text:
        raw_pages = text.split("\f")
        while raw_pages and not raw_pages[-1].strip():
            raw_pages.pop()
    else:
        raw_pages = [text]
    out: list[dict] = []
    for i, ptxt in enumerate(raw_pages):
        lines = [ln for ln in ptxt.replace("\r\n", "\n").split("\n")]
        index = i + 1
        nonempty = [ln.strip() for ln in lines if ln.strip()]
        printed, printed_int = _printed_number(lines, index)
        method, cut = "none", None
        if printed is not None:
            # decide how the number was found (own line vs end of last text line)
            if any(PAGE_NUM_RE.match(ln) for ln in nonempty[-3:]):
                method = "line"
            else:
                method = "tail"
        else:
            glued = _glued_footer("\n".join(nonempty), index)
            if glued is not None:
                printed, printed_int, method = glued, int(glued), "glued"
        ok = printed is not None and printed_int == index and len([ln for ln in lines if ln.strip()]) > 1
        if ok and expect is not None:
            ok = index in expect
        # strip the pure-number footer line from the page body so citations do not trip on it
        body_lines = list(lines)
        if printed is not None and method == "line":
            for j in range(len(body_lines) - 1, max(-1, len(body_lines) - 6), -1):
                if body_lines[j].strip() == printed:
                    body_lines.pop(j)
                    break
        elif printed is not None and method == "glued":
            # drop the recovered digits from the end of the body; the word itself stays
            joined = "\n".join(body_lines).rstrip()
            if joined.endswith(printed):
                joined = joined[: -len(printed)]
            body_lines = joined.split("\n")
        out.append({"index": index, "printed": printed, "verified": ok, "method": method, "text": "\n".join(body_lines).strip()})
    return out



def extract_source(entry: dict, raw_path: Path, extract_root: Path, force_extract: bool = False) -> dict:
    """Write text + page JSON for one source under ``sources/extract/<id>/``."""
    raw = raw_path.read_bytes()
    sha = _step.sha256_bytes(raw)
    eid = entry["id"]
    out_dir = extract_root / eid
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = raw_path.stem
    key = _step.cache_key(sha, EXTRACTOR_VERSION, "extract")
    meta_path = out_dir / f"{stem}.pages.json"
    txt_path = out_dir / f"{stem}.txt"
    meta = _step.get_json(meta_path, None)
    if not force_extract and isinstance(meta, dict) and meta.get("cache_key") == key and txt_path.is_file():
        return {"id": eid, "cache_key": key, "text": str(txt_path), "pages": str(meta_path), "reused": True,
                "is_html": meta.get("is_html", False), "page_count": meta.get("page_count", 0), "verified_pages": meta.get("verified_pages", 0),
                "boundary_pages": meta.get("boundary_pages", 0),
                "page_split": meta.get("page_split", False), "sha256": sha}
    is_html = _looks_like_html(raw, raw_path.name)
    n_breaks = 0
    if is_html:
        text, n_breaks = _HTMLToText.convert(raw)
    else:
        text = _decode_html_bytes(raw).replace("\r\n", "\n").replace("\r", "\n")
        if not text.endswith("\n"):
            text += "\n"
    do_split = entry.get("page_split", True if is_html else False)
    pages = split_pages(text) if do_split else []
    n_pages = len(pages)
    n_verified = sum(1 for p in pages if p["verified"])
    n_boundary = 0
    if n_pages > 1 and n_breaks >= n_pages - 1:
        # The HTML carried an explicit page-break element for every boundary.  A page whose footer
        # could not be read (typically a cover page) is still correctly bounded by the document
        # itself: count it as boundary-verified, not as a printed-number verification.
        for p in pages:
            if not p["verified"] and p["printed"] is None and p["method"] == "none":
                p["method"] = "break"
                n_boundary += 1
    meta = {
        "cache_key": key, "extractor_version": EXTRACTOR_VERSION, "source_id": eid, "locator": raw_path.name,
        "sha256": sha, "is_html": is_html, "page_split": bool(do_split), "page_count": n_pages,
        "verified_pages": n_verified, "boundary_pages": n_boundary,
        "pages": [{"index": p["index"], "printed": p["printed"], "verified": p["verified"], "method": p["method"]} for p in pages],
        "text_file": txt_path.name,
    }
    txt_path.write_text(text, encoding="utf-8", newline="\n")
    _step.write_json(meta_path, meta)
    # keep the page bodies in a sidecar JSON for citation lookups (text itself stays the canonical reading copy)
    _step.write_json(out_dir / f"{stem}.pages.text.json", {"source_id": eid, "locator": raw_path.name, "cache_key": key,
                                                           "pages": [{"page": p["index"], "printed": p["printed"], "verified": p["verified"], "text": p["text"]} for p in pages]})
    return {"id": eid, "cache_key": key, "text": str(txt_path), "pages": str(meta_path), "reused": False, "is_html": is_html,
            "page_count": len(pages), "verified_pages": n_verified, "boundary_pages": n_boundary, "page_split": bool(do_split), "sha256": sha}


# =========================================================================== main
def load_config(run_dir: Path, config_path: Path | None) -> tuple[dict, Path]:
    if config_path is None:
        for name in CONFIG_NAMES:
            cand = run_dir / name
            if cand.is_file():
                config_path = cand
                break
    if config_path is None or not Path(config_path).is_file():
        raise BadInput(f"sources.yaml not found in {run_dir} (pass --config PATH)")
    try:
        text = Path(config_path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise BadInput(f"sources.yaml is unreadable: {exc}")
    cfg = parse_yaml_subset(text)
    if not isinstance(cfg, dict):
        raise BadInput("sources.yaml is not a mapping")
    return cfg, Path(config_path)


def fetch_sources(run_dir: Path, config_path: Path | None = None, only: list[str] | None = None, force: bool = False,
                  extract: bool = True, force_extract: bool = False, log=None) -> dict:
    """Programmatic entry point (also used by tests).  Returns a result dict; never sys.exit()s."""
    log = log or (lambda m="": None)
    run_dir = Path(run_dir)
    if not run_dir.is_dir():
        raise BadInput(f"run folder not found: {run_dir}")
    cfg, cfg_path = load_config(run_dir, config_path)
    entries = _source_entries(cfg)
    if only:
        wanted = {s.strip().upper() for s in only if s.strip()}
        unknown = wanted - {e["id"].upper() for e in entries}
        if unknown:
            raise BadInput(f"--only names unknown source id(s): {', '.join(sorted(unknown))}")
        entries = [e for e in entries if e["id"].upper() in wanted]
    src_dir = run_dir / "sources"
    src_dir.mkdir(parents=True, exist_ok=True)
    index_path = src_dir / "index.json"
    old_index = _step.get_json(index_path, [])
    if isinstance(old_index, dict):  # current shape: {"sources": [...]}; tolerate a bare list too
        old_index = old_index.get("sources", [])
    old_by_id = {e.get("id"): e for e in old_index if isinstance(e, dict)} if isinstance(old_index, list) else {}
    cache = _step.load_cache(run_dir)
    warnings: list[str] = []

    # dated market data: the filename carries the date, and a file from another date is never silently reused
    today = _date.today().isoformat()
    for e in entries:
        if e.get("market_date"):
            e["market_date"] = str(e["market_date"])
        elif e.get("kind") == "market_data":
            e["market_date"] = today
        if e.get("kind") == "market_data" or e.get("market_date"):
            md = e["market_date"]
            fn = Path(e["filename"])
            if not re.search(r"\d{4}-\d{2}-\d{2}", fn.stem):
                new_name = f"{fn.stem}-{md}{fn.suffix}"
                _step.log(SCRIPT, f"{e['id']}: market data filename dated -> {new_name}")
                e["filename"] = new_name
            # an earlier-dated copy on disk or in the index is named in a warning, never reused under today's name
            old_dates = sorted({str(v.get("marketDate") or "") for k, v in old_by_id.items()
                                if isinstance(v, dict) and v.get("id") == e["id"] and v.get("marketDate") and v.get("marketDate") != md}
                               | {m.group(0) for p in src_dir.glob(f"{e['id']}_*") if (m := re.search(r"\d{4}-\d{2}-\d{2}", p.name)) and m.group(0) != md})
            if old_dates:
                warnings.append(f"{e['id']} {e['filename']}: an earlier-dated market-data file exists ({', '.join(old_dates)}); "
                                f"it is not reused for {md} because price and beta move")
    # a cached entry from an older extractor version is refetched/extracted again
    for e in entries:
        prev = old_by_id.get(e["id"])
        if not prev:
            continue
        # newest copy: fetch_sources records the extractor version that produced the derived text
        ext = prev.get("extract") or {}
        if ext.get("extractor_version") not in (None, EXTRACTOR_VERSION):
            # raw bytes stay cached (their sha still matches the index); only the derived text is rebuilt
            e["_reextract"] = True
            warnings.append(f"{e['id']}: extractor version changed ({ext.get('extractor_version')} -> {EXTRACTOR_VERSION}); cached derivative will be rebuilt")

    results: list[dict] = []
    downloaded = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(entries))) as pool:
        futs = {pool.submit(fetch_entry, e, src_dir, old_by_id.get(e["id"]), force): e for e in entries}
        for fut in concurrent.futures.as_completed(futs):
            e = futs[fut]
            try:
                r = fut.result()
            except Exception as exc:  # defensive: a worker bug must not lose the other sources
                r = {"id": e["id"], "status": "failed", "path": None, "sha256": None, "bytes": 0, "downloaded": False,
                     "error": f"{type(exc).__name__}: {exc}"}
            r["entry"] = e
            results.append(r)
            log(f"{e['id']}: {r['status']} {e['filename']}" + (f" ({r.get('error')})" if r.get("error") else ""))
    order = {e["id"]: i for i, e in enumerate(entries)}
    results.sort(key=lambda r: order[r["id"]])

    ok_files = {r["id"]: r for r in results if r.get("path")}
    partial_reasons: list[str] = []
    for r in results:
        e = r["entry"]
        if r["status"] == "failed":
            partial_reasons.append(f"{e['id']} {e['filename']}: {r.get('error')}")
            continue
        if r["status"] == "stale-cache":
            msg = f"{e['id']} {e['filename']}: network failure ({r.get('error')}); reused cached copy from an earlier fetch"
            warnings.append(msg)
            partial_reasons.append(f"{e['id']} {e['filename']}: could not be revalidated; cached bytes reused")
        if r.get("downloaded"):
            downloaded += 1
        # dated market data check: an earlier-dated cached entry must be named
        md = e.get("market_date")
        if md and md != today and r["status"] in ("cached", "cached-304", "unchanged"):
            msg = f"{e['id']} {e['filename']}: market data is dated {md}, not {today}; price and beta move, refresh before publishing"
            warnings.append(msg)

    # ---- extraction
    extract_info: dict[str, dict] = {}
    extract_root = src_dir / "extract"
    if extract:
        for r in results:
            e = r["entry"]
            if not r.get("path"):
                continue
            try:
                info = extract_source(e, Path(r["path"]), extract_root, force_extract=force_extract or bool(e.get("_reextract")))
            except Exception as exc:
                info = {"id": e["id"], "error": f"{type(exc).__name__}: {exc}"}
                warnings.append(f"{e['id']}: extraction failed: {info['error']}")
                extract_info[e["id"]] = info
                continue
            extract_info[e["id"]] = info
            r["text"] = info.get("text")
            r["pages"] = info.get("pages")
            r["page_count"] = info.get("page_count", 0)
            r["verified_pages"] = info.get("verified_pages", 0)
            r["page_split"] = info.get("page_split", False)
            if force_extract and not info.get("reused"):
                pass
            if info.get("page_split"):
                n_pages, n_ok = info.get("page_count", 0), info.get("verified_pages", 0)
                n_bound = info.get("boundary_pages", 0)
                n_eff = n_ok + n_bound
                if n_pages == 0:
                    warnings.append(f"{e['id']} {e['filename']}: page split produced no pages")
                    partial_reasons.append(f"{e['id']} {e['filename']}: page split produced no pages")
                elif n_ok < n_pages:
                    gap = n_pages - n_ok
                    msg = f"{e['id']} {e['filename']}: {gap} of {n_pages} pages could not be verified against their printed page number"
                    if n_bound:
                        msg += f" ({n_bound} of them sit between explicit HTML page breaks, so their boundary is known but not their footer number)"
                    warnings.append(msg)
                    # a cover page with no printed number is normal; a filing where most pages fail is not
                    if n_eff == 0 or n_eff / n_pages < MIN_VERIFIED_FRACTION:
                        partial_reasons.append(msg)
            log(f"{e['id']}: {'reused' if info.get('reused') else 'extracted'} {Path(info['text']).name if info.get('text') else ''} pages {info.get('verified_pages', 0)}/{info.get('page_count', 0)} verified")

    # ---- index.json (merge with entries not requested this time so a targeted run never drops records)
    new_index = dict(old_by_id)
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    for r in results:
        e = r["entry"]
        prev = old_by_id.get(e["id"]) or {}
        if r.get("path"):
            rec = {
                "id": e["id"], "url": e["url"], "filename": e["filename"], "sha256": r["sha256"], "bytes": r["bytes"],
                "fetched_at": prev.get("fetched_at") if (r["status"] in ("cached", "cached-304") and prev.get("sha256") == r["sha256"]) else now,
                "checked_at": now, "etag": r.get("etag"), "last_modified": r.get("last_modified"), "status": "ok",
                "kind": e.get("kind"), "title": e.get("title"),
            }
            if e.get("market_date"):
                rec["marketDate"] = e["market_date"]
            info = extract_info.get(e["id"])
            if info and info.get("text"):
                rec["extract"] = {"dir": f"sources/extract/{e['id']}", "text": Path(info["text"]).name, "pages": Path(info["pages"]).name,
                                  "is_html": info.get("is_html"), "page_split": info.get("page_split"),
                                  "page_count": info.get("page_count", 0), "verified_pages": info.get("verified_pages", 0),
                                  "extractor_version": EXTRACTOR_VERSION}
            new_index[e["id"]] = rec
        else:
            rec = {
                "id": e["id"], "url": e["url"], "filename": e["filename"], "sha256": None, "bytes": 0, "fetched_at": prev.get("fetched_at"),
                "checked_at": now, "etag": prev.get("etag"), "last_modified": prev.get("last_modified"), "status": "failed",
                "error": r.get("error"), "http_status": r.get("http_status"),
            }
            if prev.get("sha256"):
                rec["sha256"] = prev.get("sha256")
                rec["note"] = "previous good copy remains on disk" if (src_dir / e["filename"]).is_file() else "previous copy not found on disk"
            new_index[e["id"]] = rec
        # disposable cache: record the URL -> sha mapping only for good results
        if r.get("sha256"):
            cache[_step.cache_key(e["url"])] = {"sha256": r["sha256"], "filename": e["filename"], "etag": r.get("etag"),
                                                 "last_modified": r.get("last_modified"), "checked_at": now,
                                                 "extractor_version": EXTRACTOR_VERSION}
    new_list = sorted(new_index.values(), key=lambda x: (x.get("id") or ""))
    _step.write_json(index_path, {"extractor_version": EXTRACTOR_VERSION, "checked_at": now, "sources": new_list})
    _step.save_cache(run_dir, cache)

    counts = {
        "sources": len(results),
        "downloaded": downloaded,
        "cached": sum(1 for r in results if r["status"] in ("cached", "cached-304", "unchanged") and r.get("path")),
        "failed": sum(1 for r in results if r["status"] == "failed"),
        "unchanged": sum(1 for r in results if r["status"] == "unchanged"),
        "stale_cache": sum(1 for r in results if r["status"] == "stale-cache"),
        "extracted": sum(1 for v in extract_info.values() if v.get("text")),
        "reextracted": sum(1 for v in extract_info.values() if v.get("text") and not v.get("reused")),
        "pages": sum(v.get("page_count", 0) for v in extract_info.values()),
        "pages_verified": sum(v.get("verified_pages", 0) for v in extract_info.values()),
    }
    partial = bool(partial_reasons)
    return {"status": "partial" if partial else "ok", "counts": counts, "warnings": warnings, "partial": partial_reasons,
            "results": results, "index": str(index_path)}


def main(argv: list[str] | None = None) -> int:
    t0 = time.time()
    ap = argparse.ArgumentParser(
        prog="fetch_sources.py",
        description="Download sources listed in sources.yaml concurrently (SEC <= 10 req/s, contact User-Agent), "
                    "skip unchanged files by SHA-256 / ETag, convert HTML to text and split pages with verified printed page numbers. "
                    "Writes sources/index.json, sources/extract/<id>/ and a thread-safe cache under .lorn/.")
    ap.add_argument("--run", required=True, help="run folder (sources.yaml lives here unless --config is given)")
    ap.add_argument("--config", default=None, help="path to sources.yaml (default: <run>/sources.yaml)")
    ap.add_argument("--only", default=None, help="comma-separated source ids to fetch (index records of other sources are kept)")
    ap.add_argument("--force", action="store_true", help="download even when the cached SHA-256 matches")
    ap.add_argument("--no-extract", action="store_true", help="download only; skip HTML->text and page splitting")
    ap.add_argument("--force-extract", action="store_true", help="ignore the derived-extraction cache")
    ap.add_argument("--timeout", type=float, default=60.0, help="per-request timeout in seconds (default 60)")
    args = ap.parse_args(argv)
    only = args.only.split(",") if args.only else None
    try:
        res = fetch_sources(Path(args.run), Path(args.config) if args.config else None, only, args.force,
                            extract=not args.no_extract, force_extract=args.force_extract, log=lambda m="": _step.log(SCRIPT, m))
    except BadInput as exc:
        _step.log(SCRIPT, f"ERROR: {exc}")
        return _step.emit(SCRIPT, "failed", {}, [str(exc)], [], time.time() - t0, exit_code=2)
    except Exception as exc:  # never leave without a marker
        _step.log(SCRIPT, f"ERROR: {type(exc).__name__}: {exc}")
        return _step.emit(SCRIPT, "failed", {}, [f"{type(exc).__name__}: {exc}"], [], time.time() - t0, exit_code=2)
    for w in res["warnings"]:
        _step.log(SCRIPT, f"WARN: {w}")
    if res["partial"]:
        _step.log(SCRIPT, "PARTIAL: " + "; ".join(res["partial"]))
    _step.log(SCRIPT, f"{res['counts']['sources']} sources: {res['counts']['downloaded']} downloaded, {res['counts']['cached']} cached, "
                      f"{res['counts']['failed']} failed; pages {res['counts']['pages_verified']}/{res['counts']['pages']} verified")
    status = "partial" if res["partial"] else "ok"
    return _step.emit(SCRIPT, status, res["counts"], res["warnings"] + res["partial"], [res["index"]], time.time() - t0, exit_code=4 if res["partial"] else 0)


if __name__ == "__main__":
    raise SystemExit(main())
