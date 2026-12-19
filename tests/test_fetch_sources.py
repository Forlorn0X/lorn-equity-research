"""Offline tests for scripts/fetch_sources.py (no network: _step.polite_get is monkeypatched)."""
from __future__ import annotations

import gzip
import json
import threading

import pytest

import _step
import fetch_sources as fs
from conftest import run_script


def _html(pages: list[str], footer_prefix: str = "ACME Corp 2025 Form 10-K") -> bytes:
    """Three-page-ish SEC-style HTML: each page ends with its printed number where requested."""
    body = ["<html><head><style>.x{}</style><script>var leak='SCRIPTJUNK';</script></head><body>"]
    for i, p in enumerate(pages, 1):
        body.append(f'<div><p>{p}</p><p>{footer_prefix} {i}</p></div>')
        if i < len(pages):
            body.append('<hr style="page-break-after:always"/>')
    body.append("</body></html>")
    return "".join(body).encode("utf-8")


@pytest.fixture
def run(tmp_path):
    r = tmp_path / "run"
    (r / "sources").mkdir(parents=True)
    return r


@pytest.fixture
def fake_http(monkeypatch):
    """A tiny in-memory server: url -> (bytes, headers).  Counts calls and records headers sent."""
    state = {"routes": {}, "calls": [], "lock": threading.Lock(), "fail": set()}

    def polite_get(url, headers=None, **kw):
        with state["lock"]:
            state["calls"].append({"url": url, "headers": dict(headers or {})})
        if url in state["fail"]:
            raise _step.FetchError(f"network error for {url}: offline", status=None, url=url)
        if url not in state["routes"]:
            raise _step.FetchError(f"HTTP 404 for {url}", status=404, url=url)
        content, hdrs = state["routes"][url]
        h = {k.lower(): v for k, v in hdrs.items()}
        if headers and headers.get("If-None-Match") and headers["If-None-Match"] == h.get("etag"):
            return _step.FetchResult(content=b"", headers=h, status=304, url=url)
        return _step.FetchResult(content=content, headers=h, status=200, url=url)

    monkeypatch.setattr(_step, "polite_get", polite_get)
    return state


def _write_cfg(run, text):
    (run / "sources.yaml").write_text(text, encoding="utf-8")


# --------------------------------------------------------------------------- yaml subset
def test_parse_yaml_subset_shapes():
    cfg = fs.parse_yaml_subset(
        "run: 2026-12-19\n"
        "sources:\n"
        "  - id: S1\n"
        "    url: https://www.sec.gov/a.htm   # trailing comment\n"
        "    filename: A_10K.htm\n"
        "    kind: annual_report\n"
        "    page_split: true\n"
        "  - id: S2\n"
        "    url: 'https://query1.finance.yahoo.com/x?q=NVDA'\n"
        "    filename: mkt.json\n"
        "    kind: market_data\n"
        "    market_date: 2026-12-19\n"
    )
    assert cfg["run"] == "2026-12-19"  # dashes keep a date-like scalar a string
    assert len(cfg["sources"]) == 2
    assert cfg["sources"][0] == {"id": "S1", "url": "https://www.sec.gov/a.htm", "filename": "A_10K.htm", "kind": "annual_report", "page_split": True}
    assert cfg["sources"][1]["url"] == "https://query1.finance.yahoo.com/x?q=NVDA"


def test_parse_yaml_subset_rejects_tabs_and_bad_lines():
    with pytest.raises(fs.BadInput):
        fs.parse_yaml_subset("sources:\n\t- id: S1\n")
    with pytest.raises(fs.BadInput):
        fs.parse_yaml_subset("sources:\n  - id: S1\n  junk line without colon\n")
    with pytest.raises(fs.BadInput):
        fs.parse_yaml_subset("  - id: S1\n")  # indented item with no list key


def test_source_entries_validation():
    with pytest.raises(fs.BadInput):
        fs._source_entries({"sources": []})
    with pytest.raises(fs.BadInput):
        fs._source_entries({"sources": [{"id": "S1", "url": "ftp://x/a", "filename": "a"}]})
    with pytest.raises(fs.BadInput):
        fs._source_entries({"sources": [{"id": "S1", "url": "https://x/a", "filename": "../escape"}]})
    with pytest.raises(fs.BadInput):
        fs._source_entries({"sources": [{"id": "S1", "url": "https://x/a", "filename": "a"}, {"id": "S1", "url": "https://x/b", "filename": "b"}]})
    ok = fs._source_entries({"sources": {"S1": {"url": "https://x/a", "filename": "a.htm"}}})
    assert ok[0]["id"] == "S1" and ok[0]["filename"] == "a.htm"


# --------------------------------------------------------------------------- html -> text
def test_html_to_text_strips_script_style_and_keeps_words():
    raw = _html(["Revenue was $1,210 million.", "Cost of revenue was $700 million."])
    txt = fs.html_to_text(raw)
    assert "Revenue was $1,210 million." in txt and "Cost of revenue was $700 million." in txt
    assert "SCRIPTJUNK" not in txt and ".x{}" not in txt
    assert "\f" in txt, "page-break <hr> must become a form feed so pages can be split"
    assert "&amp;" in fs.html_to_text(b"<p>A &amp; B</p>") or "&" in fs.html_to_text(b"<p>A &amp; B</p>")
    assert "A & B" in fs.html_to_text(b"<p>A &amp; B</p>")


def test_html_to_text_drops_hidden_inline_xbrl_header():
    raw = b"<html><body><ix:header><ix:hidden><x>42.0000 junk</x></ix:hidden></ix:header><p>Real line</p></body></html>"
    txt = fs.html_to_text(raw)
    assert "Real line" in txt and "junk" not in txt


# --------------------------------------------------------------------------- page splitting
def test_split_pages_verifies_printed_numbers():
    txt = fs.html_to_text(_html(["Page one body", "Page two body", "Page three body"]))
    pages = fs.split_pages(txt)
    assert [p["index"] for p in pages] == [1, 2, 3]
    assert [p["printed"] for p in pages] == ["1", "2", "3"]
    assert all(p["verified"] for p in pages)
    assert "Page two body" in pages[1]["text"]
    assert "ACME Corp 2025 Form 10-K 2" in pages[1]["text"]  # the footer sentence stays; only a bare number line is stripped


def test_split_pages_marks_unverified_when_number_missing_or_wrong():
    good = "Body one\nACME 1"
    bad = "Body without footer"
    wrong = "Body three\nACME 7"
    pages = fs.split_pages("\f".join([good, bad, wrong]))
    assert len(pages) == 3
    assert [p["verified"] for p in pages] == [True, False, False]
    assert pages[1]["printed"] is None and not pages[1]["verified"]
    # a bare trailing number that disagrees with the sequence ("ACME 7" on page 3) is never verified
    assert not pages[2]["verified"] and pages[2]["printed"] in (None, "7")


def test_split_pages_accepts_legacy_markers_and_strips_bare_footer():
    txt = "===== PAGE 1 =====\nFirst page body\n1\n===== PAGE 2 =====\nSecond page body\n2\n"
    pages = fs.split_pages(txt)
    assert [p["verified"] for p in pages] == [True, True]
    assert pages[0]["printed"] == "1" and pages[0]["text"].strip() == "First page body"


def test_split_pages_rejects_sentence_ending_in_number_as_footer():
    # a page whose tail line is "revenue was 12" is not a printed page number
    pages = fs.split_pages("\f".join(["Total revenue was\n12", "Next page\nACME 2"]))
    assert pages[0]["printed"] is None and not pages[0]["verified"] and pages[1]["verified"]


# --------------------------------------------------------------------------- download / cache / extract
def test_fetch_downloads_extracts_and_rerun_downloads_nothing(run, fake_http):
    raw = _html(["Revenue was $1,210 million.", "Cash was $500 million."])
    fake_http["routes"]["https://www.sec.gov/a.htm"] = (raw, {"ETag": '"v1"', "Last-Modified": "Wed, 25 Feb 2026 21:42:44 GMT"})
    _write_cfg(run, "run: 2026-12-19\nsources:\n  - id: S1\n    url: https://www.sec.gov/a.htm\n    filename: A_10K.htm\n    kind: annual_report\n")
    res = fs.fetch_sources(run)
    assert res["status"] == "ok" and not res["partial"], res["partial"]
    c = res["counts"]
    assert c["sources"] == 1 and c["downloaded"] == 1 and c["extracted"] == 1 and c["failed"] == 0
    assert c["pages"] == 2 and c["pages_verified"] == 2
    # bytes exactly as served, index entry shape, derived files
    assert (run / "sources" / "A_10K.htm").read_bytes() == raw
    idx = json.loads((run / "sources" / "index.json").read_text(encoding="utf-8"))
    rec = idx["sources"][0]
    for key in ("id", "url", "filename", "sha256", "bytes", "fetched_at", "etag", "status"):
        assert key in rec, key
    assert rec["sha256"] == _step.sha256_bytes(raw) and rec["bytes"] == len(raw) and rec["status"] == "ok" and rec["etag"] == '"v1"'
    ex = run / "sources" / "extract" / "S1"
    assert (ex / "A_10K.txt").is_file() and (ex / "A_10K.pages.json").is_file() and (ex / "A_10K.pages.text.json").is_file()
    ptext = json.loads((ex / "A_10K.pages.text.json").read_text(encoding="utf-8"))
    assert [p["verified"] for p in ptext["pages"]] == [True, True] and "Revenue was $1,210 million." in ptext["pages"][0]["text"]
    # disposable cache keyed by cache_key(url)
    cache = json.loads((run / ".lorn" / "cache.json").read_text(encoding="utf-8"))
    assert cache[_step.cache_key("https://www.sec.gov/a.htm")]["sha256"] == rec["sha256"]

    # ---- second run: revalidation via ETag gives 304, nothing downloaded, extraction reused
    fake_http["calls"].clear()
    res2 = fs.fetch_sources(run)
    assert res2["status"] == "ok" and res2["counts"]["downloaded"] == 0 and res2["counts"]["cached"] == 1
    assert len(fake_http["calls"]) == 1  # only the conditional revalidation request
    assert fake_http["calls"][0]["headers"].get("If-None-Match") == '"v1"'
    assert fake_http["calls"][0]["headers"].get("If-Modified-Since") == "Wed, 25 Feb 2026 21:42:44 GMT"


def test_rerun_without_validators_downloads_nothing_when_sha_matches(run, fake_http, monkeypatch):
    raw = b"%PDF-1.4 fake bytes for sha matching only"
    fake_http["routes"]["https://x.test/doc.pdf"] = (raw, {})
    _write_cfg(run, "sources:\n  - id: S1\n    url: https://x.test/doc.pdf\n    filename: doc.pdf\n    page_split: false\n")
    r1 = fs.fetch_sources(run)
    assert r1["status"] == "ok" and r1["counts"]["downloaded"] == 1
    calls = {"n": 0}
    real_get = _step.polite_get

    def counting(url, headers=None, **kw):
        calls["n"] += 1
        return real_get(url, headers=headers, **kw)

    monkeypatch.setattr(_step, "polite_get", counting)
    r2 = fs.fetch_sources(run)
    # no ETag/Last-Modified in index: cached object is reused without any request
    assert calls["n"] == 0 and r2["counts"]["downloaded"] == 0 and r2["counts"]["cached"] == 1
    # tamper with the file on disk -> sha no longer matches -> refetch
    (run / "sources" / "doc.pdf").write_bytes(b"corrupted")
    r3 = fs.fetch_sources(run)
    assert calls["n"] == 1 and r3["counts"]["downloaded"] == 1 and (run / "sources" / "doc.pdf").read_bytes() == raw


def test_changed_content_is_redownloaded_and_reextracted(run, fake_http):
    url = "https://x.test/page.htm"
    fake_http["routes"][url] = (_html(["Old body", "Old page two"]), {"ETag": '"v1"'})
    _write_cfg(run, "sources:\n  - id: S1\n    url: https://x.test/page.htm\n    filename: page.htm\n")
    fs.fetch_sources(run)
    fake_http["routes"][url] = (_html(["New body", "New page two"]), {"ETag": '"v2"'})
    r = fs.fetch_sources(run)
    assert r["status"] == "ok" and r["counts"]["downloaded"] == 1 and r["counts"]["extracted"] == 1
    assert "New body" in (run / "sources" / "extract" / "S1" / "page.txt").read_text(encoding="utf-8")


def test_extractor_version_change_invalidates_derived_cache(run, fake_http, monkeypatch):
    fake_http["routes"]["https://x.test/d.json"] = (b'{"a": 1}', {})
    _write_cfg(run, "sources:\n  - id: S1\n    url: https://x.test/d.json\n    filename: d.json\n    page_split: false\n")
    r1 = fs.fetch_sources(run)
    assert r1["counts"]["extracted"] == 1 and r1["results"][0]["text"]
    meta0 = json.loads((run / "sources" / "extract" / "S1" / "d.pages.json").read_text(encoding="utf-8"))
    assert meta0["extractor_version"] == fs.EXTRACTOR_VERSION
    # simulate an older extractor: cache entry and metadata carry an old version
    meta = dict(meta0)
    meta["extractor_version"] = "0.9"
    (run / "sources" / "extract" / "S1" / "d.pages.json").write_text(json.dumps(meta), encoding="utf-8")
    monkeypatch.setattr(fs, "EXTRACTOR_VERSION", "1.2")
    r2 = fs.fetch_sources(run, log=lambda m: print("LOGX", m))
    # index entry has extractor 1.1 -> the source is re-checked, derived files rebuilt under the new version
    meta2 = json.loads((run / "sources" / "extract" / "S1" / "d.pages.json").read_text(encoding="utf-8"))
    assert meta2["extractor_version"] == "1.2"
    assert any("extractor version changed" in w for w in r2["warnings"])


def test_network_failure_reuses_cache_and_is_partial_exit_4(run, fake_http, capsys, monkeypatch):
    url = "https://x.test/doc.htm"
    fake_http["routes"][url] = (_html(["Served body", "Served page two"]), {})
    _write_cfg(run, "sources:\n  - id: S1\n    url: https://x.test/doc.htm\n    filename: doc.htm\n")
    assert fs.fetch_sources(run)["status"] == "ok"
    # now the network is down and we ask for a forced refresh of the same file
    fake_http["fail"].add(url)
    res = fs.fetch_sources(run, force=True)
    assert res["status"] == "partial" and res["counts"]["stale_cache"] == 1 and res["counts"]["failed"] == 0
    assert any("reused cached copy" in w for w in res["warnings"]) and res["partial"]
    assert (run / "sources" / "doc.htm").is_file()
    # index keeps the good sha and still says ok; the marker carries the partial reason
    idx = json.loads((run / "sources" / "index.json").read_text(encoding="utf-8"))
    assert idx["sources"][0]["status"] == "ok" and idx["sources"][0]["sha256"] == _step.sha256_file(run / "sources" / "doc.htm")


def test_unfetchable_source_without_cache_is_named_partial_exit_4(run, fake_http, capsys):
    fake_http["routes"]["https://x.test/ok.json"] = (b'{"ok": true}', {})
    _write_cfg(run, "sources:\n  - id: S1\n    url: https://x.test/ok.json\n    filename: ok.json\n    page_split: false\n"
                    "  - id: S2\n    url: https://x.test/gone.json\n    filename: gone.json\n    page_split: false\n")
    code = fs.main(["--run", str(run)])
    out = capsys.readouterr()
    assert code == 4, out.err
    marker = _step.parse_marker(out.out)
    assert marker["status"] == "partial"
    assert any("S2" in w and "404" in w for w in marker["warnings"]), marker["warnings"]
    assert not any("S1" in w for w in marker["warnings"])
    assert marker["counts"]["failed"] == 1 and marker["counts"]["downloaded"] == 1
    idx = json.loads((run / "sources" / "index.json").read_text(encoding="utf-8"))
    by = {s["id"]: s for s in idx["sources"]}
    assert by["S2"]["status"] == "failed" and by["S2"]["http_status"] == 404 and by["S1"]["status"] == "ok"
    # a failed download is never written as a 0-byte file and never cached as a good entry
    assert not (run / "sources" / "gone.json").exists()
    cache = json.loads((run / ".lorn" / "cache.json").read_text(encoding="utf-8"))
    assert _step.cache_key("https://x.test/gone.json") not in cache


def test_market_data_filename_is_dated_and_old_date_warns(run, fake_http):
    url = "https://query1.finance.yahoo.com/quote.json"
    fake_http["routes"][url] = (b'{"price": 141.22}', {})
    _write_cfg(run, "sources:\n  - id: S2\n    url: https://query1.finance.yahoo.com/quote.json\n    filename: S2_market-data.json\n"
                    "    kind: market_data\n    market_date: 2026-12-19\n    page_split: false\n")
    r1 = fs.fetch_sources(run)
    assert r1["status"] == "ok", r1["warnings"]
    assert (run / "sources" / "S2_market-data-2026-12-19.json").is_file()
    assert not (run / "sources" / "S2_market-data.json").exists()
    # asking again for the same date is a cache hit
    r2 = fs.fetch_sources(run)
    assert r2["counts"]["downloaded"] == 0 and r2["counts"]["cached"] == 1
    # a different date gets its own file and the old date is named, never silently reused
    cfg = (run / "sources.yaml").read_text(encoding="utf-8").replace("2026-12-19", "2026-12-22")
    (run / "sources.yaml").write_text(cfg, encoding="utf-8")
    r3 = fs.fetch_sources(run)
    assert r3["status"] == "ok" and r3["counts"]["downloaded"] == 1
    assert (run / "sources" / "S2_market-data-2026-12-22.json").is_file()
    assert any("2026-12-19" in w and "not reused" in w for w in r3["warnings"]), r3["warnings"]


def test_auto_today_date_for_market_data(run, fake_http):
    from datetime import date

    fake_http["routes"]["https://x.test/q.json"] = (b"{}", {})
    _write_cfg(run, "sources:\n  - id: S2\n    url: https://x.test/q.json\n    filename: S2_market-data.json\n    kind: market_data\n    page_split: false\n")
    r = fs.fetch_sources(run)
    assert r["status"] == "ok" and (run / "sources" / f"S2_market-data-{date.today().isoformat()}.json").is_file()


def test_concurrent_download_of_many_sources_keeps_order_and_index(run, fake_http):
    lines = ["sources:"]
    for i in range(1, 9):
        fake_http["routes"][f"https://x.test/s{i}.json"] = (json.dumps({"i": i}).encode(), {})
        lines += [f"  - id: S{i}", f"    url: https://x.test/s{i}.json", f"    filename: s{i}.json", "    page_split: false"]
    _write_cfg(run, "\n".join(lines) + "\n")
    r = fs.fetch_sources(run)
    assert r["status"] == "ok" and r["counts"]["downloaded"] == 8 and r["counts"]["extracted"] == 8
    assert [x["id"] for x in r["results"]] == [f"S{i}" for i in range(1, 9)]
    idx = json.loads((run / "sources" / "index.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in idx["sources"]] == [f"S{i}" for i in range(1, 9)]
    for i in range(1, 9):
        assert json.loads((run / "sources" / f"s{i}.json").read_text(encoding="utf-8")) == {"i": i}


def test_pages_not_verifiable_majority_is_partial(run, fake_http, capsys):
    # one page, no printed number -> 0% verified -> partial, named in marker
    fake_http["routes"]["https://x.test/n.htm"] = (b"<html><body><p>No footer number here</p></body></html>", {})
    _write_cfg(run, "sources:\n  - id: S1\n    url: https://x.test/n.htm\n    filename: n.htm\n")
    code = fs.main(["--run", str(run)])
    out = capsys.readouterr()
    assert code == 4
    m = _step.parse_marker(out.out)
    assert m["status"] == "partial" and any("could not be verified" in w for w in m["warnings"])
    assert any(w.startswith("S1") for w in m["warnings"])


def test_one_unverified_cover_page_is_warning_not_partial(run, fake_http, capsys):
    # page 1 has no printed number (cover), pages 2-5 are verified -> 80% -> ok with a warning
    pages = ["Cover page without number"] + [f"Body page {i}" for i in range(2, 6)]
    html = ["<html><body>"]
    html.append(f"<p>{pages[0]}</p><hr style='page-break-after:always'/>")
    for i, p in enumerate(pages[1:], 2):
        html.append(f"<p>{p}</p><p>ACME 10-K {i}</p>" + ("<hr style='page-break-after:always'/>" if i < 5 else ""))
    html.append("</body></html>")
    fake_http["routes"]["https://x.test/f.htm"] = ("".join(html).encode(), {})
    _write_cfg(run, "sources:\n  - id: S1\n    url: https://x.test/f.htm\n    filename: f.htm\n")
    code = fs.main(["--run", str(run)])
    out = capsys.readouterr()
    assert code == 0, out.err
    m = _step.parse_marker(out.out)
    assert m["status"] == "ok" and m["counts"]["pages"] == 5 and m["counts"]["pages_verified"] == 4
    assert any("1 of 5 pages" in w for w in m["warnings"])


def test_bad_inputs_exit_2(run, tmp_path, capsys):
    # no sources.yaml
    assert fs.main(["--run", str(run)]) == 2
    assert _step.parse_marker(capsys.readouterr().out)["status"] == "failed"
    # missing run folder
    assert fs.main(["--run", str(tmp_path / "nope")]) == 2
    capsys.readouterr()
    # --only unknown id
    _write_cfg(run, "sources:\n  - id: S1\n    url: https://x.test/a\n    filename: a\n    page_split: false\n")
    assert fs.main(["--run", str(run), "--only", "S9"]) == 2
    m = _step.parse_marker(capsys.readouterr().out)
    assert m["status"] == "failed" and any("S9" in w for w in m["warnings"])
    # --help exit 0
    p = run_script("fetch_sources.py", "--help")
    assert p.returncode == 0 and "sources.yaml" in p.stdout


def test_only_filter_keeps_other_index_records(run, fake_http):
    fake_http["routes"]["https://x.test/1.json"] = (b"1", {})
    fake_http["routes"]["https://x.test/2.json"] = (b"2", {})
    _write_cfg(run, "sources:\n  - id: S1\n    url: https://x.test/1.json\n    filename: 1.json\n    page_split: false\n"
                    "  - id: S2\n    url: https://x.test/2.json\n    filename: 2.json\n    page_split: false\n")
    fs.fetch_sources(run)
    r = fs.fetch_sources(run, only=["S1"])
    assert r["status"] == "ok" and r["counts"]["sources"] == 1
    idx = json.loads((run / "sources" / "index.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in idx["sources"]] == ["S1", "S2"]
    assert idx["sources"][1]["sha256"] == _step.sha256_bytes(b"2")


def test_tampered_disk_file_is_refetched_even_when_offline_marks_partial(run, fake_http):
    url = "https://x.test/t.json"
    fake_http["routes"][url] = (b'{"v": 1}', {})
    _write_cfg(run, "sources:\n  - id: S1\n    url: https://x.test/t.json\n    filename: t.json\n    page_split: false\n")
    fs.fetch_sources(run)
    (run / "sources" / "t.json").write_bytes(b"tampered")
    fake_http["fail"].add(url)
    r = fs.fetch_sources(run)
    assert r["status"] == "partial" and r["counts"]["failed"] == 1
    assert any("S1" in w for w in r["partial"])
