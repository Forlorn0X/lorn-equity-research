"""Tests for the shared pipeline helper ``scripts/_step.py`` (contract section 1-3)."""
from __future__ import annotations

import io
import json
import threading
import time
import urllib.error
import urllib.request

import pytest

import _step


# --------------------------------------------------------------------------- marker / exit codes
def _run_main_marker(capsys, **kw):
    code = _step.emit(**kw)
    out = capsys.readouterr()
    lines = [ln for ln in out.out.splitlines() if ln.strip()]
    assert len(lines) == 1, "stdout must carry exactly one marker line"
    assert lines[0].startswith("@@lorn-step ")
    return code, json.loads(lines[0][len("@@lorn-step "):]), out


def test_emit_ok_marker_shape(capsys):
    code, marker, out = _run_main_marker(capsys, script="fetch_sources", status="ok", counts={"sources": 3, "downloaded": 1},
                                         warnings=["careful"], artifacts=["sources/index.json"], duration_s=1.234)
    assert code == 0
    assert marker == {"contract": "lorn.step/1", "script": "fetch_sources", "status": "ok",
                      "counts": {"sources": 3, "downloaded": 1}, "warnings": ["careful"],
                      "artifacts": ["sources/index.json"], "duration_s": 1.23}
    assert out.err == "", "emit writes to stdout only (progress goes to log/stderr)"


@pytest.mark.parametrize("status,code", [("ok", 0), ("partial", 4), ("failed", 3)])
def test_emit_exit_code_follows_status(capsys, status, code):
    got, marker, _ = _run_main_marker(capsys, script="x", status=status)
    assert got == code and marker["status"] == status


def test_emit_bad_input_is_failed_with_exit_2_and_must_agree(capsys):
    code, marker, _ = _run_main_marker(capsys, script="x", status="failed", exit_code=2, warnings=["bad flag"])
    assert code == 2 and marker["status"] == "failed" and marker["warnings"] == ["bad flag"]
    with pytest.raises(ValueError):
        _step.emit("x", "ok", exit_code=3)
    with pytest.raises(ValueError):
        _step.emit("x", "partial", exit_code=3)
    with pytest.raises(ValueError):
        _step.emit("x", "failed", exit_code=0)
    with pytest.raises(ValueError):
        _step.emit("x", "weird")
    with pytest.raises(ValueError):
        _step.emit("x", "ok", exit_code=5)


def test_marker_is_last_line_even_after_other_prints(capsys):
    print("human chatter on stdout from a careless caller")
    code = _step.emit("x", "ok", {}, [], [], 0)
    lines = capsys.readouterr().out.splitlines()
    assert code == 0 and lines[-1].startswith("@@lorn-step ")
    assert _step.parse_marker("\n".join(lines))["status"] == "ok"
    assert _step.parse_marker("no marker here") is None
    assert _step.parse_marker("@@lorn-step {broken") is None
    assert _step.parse_marker('@@lorn-step {"contract":"other"}') is None


def test_marker_survives_non_ascii_and_paths(capsys):
    _code, marker, _ = _run_main_marker(capsys, script="x", status="ok", counts={"note": "café — 53.37"}, artifacts=[], duration_s=None)
    assert marker["counts"]["note"] == "café — 53.37" and marker["duration_s"] == 0.0


def test_log_goes_to_stderr_only(capsys):
    _step.log("demo", "progress line")
    out = capsys.readouterr()
    assert out.out == "" and "progress line" in out.err


# --------------------------------------------------------------------------- cache key
def test_cache_key_format_and_stability():
    k = _step.cache_key("https://www.sec.gov/x.htm")
    assert len(k) == 16 and all(c in "0123456789abcdef" for c in k)
    assert k == _step.cache_key("https://www.sec.gov/x.htm")
    assert k != _step.cache_key("https://www.sec.gov/y.htm")
    # parts are joined with a separator, so ("ab", "c") and ("a", "bc") differ
    assert _step.cache_key("ab", "c") != _step.cache_key("a", "bc")
    assert _step.cache_key("sha", "1.0") != _step.cache_key("sha", "1.1")
    with pytest.raises(ValueError):
        _step.cache_key()


# --------------------------------------------------------------------------- json helpers
def test_write_json_is_sorted_utf8_and_atomic(tmp_path):
    p = tmp_path / "sub" / "x.json"
    _step.write_json(p, {"b": 1, "a": "café"})
    raw = p.read_text(encoding="utf-8")
    assert raw.index('"a"') < raw.index('"b"')  # sort_keys
    assert "café" in raw  # ensure_ascii=False
    assert raw.endswith("\n")
    assert _step.get_json(p) == {"a": "café", "b": 1}
    # no temp files left behind and an overwrite does not corrupt the old content on failure
    assert list(p.parent.iterdir()) == [p]
    _step.write_json(p, {"a": [1, 2, 3]})
    assert _step.get_json(p) == {"a": [1, 2, 3]}


def test_get_json_missing_or_corrupt_returns_default(tmp_path):
    assert _step.get_json(tmp_path / "nope.json", {"d": 1}) == {"d": 1}
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert _step.get_json(bad, []) == []


def test_cache_roundtrip(tmp_path):
    cache = _step.load_cache(tmp_path)
    assert cache == {}
    cache[_step.cache_key("u")] = {"sha256": "abc"}
    _step.save_cache(tmp_path, cache)
    assert (tmp_path / ".lorn" / "cache.json").is_file()
    assert _step.load_cache(tmp_path)[_step.cache_key("u")]["sha256"] == "abc"


def test_sha_helpers(tmp_path):
    p = tmp_path / "f.bin"
    p.write_bytes(b"hello")
    assert _step.sha256_file(p) == _step.sha256_bytes(b"hello") == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"


# --------------------------------------------------------------------------- polite_get
class _FakeResp:
    def __init__(self, body: bytes, status=200, headers=None, url="https://example.test/x"):
        self._body, self.status, self.headers, self._url = body, status, headers or {}, url

    def read(self):
        return self._body

    def getcode(self):
        return self.status

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _http_error(url, code, headers=None):
    return urllib.error.HTTPError(url, code, f"HTTP {code}", headers or {}, io.BytesIO(b""))


def test_polite_get_sets_contact_user_agent_and_returns_bytes(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout=30):
        seen["ua"] = req.get_header("User-agent")
        seen["url"] = req.full_url
        return _FakeResp(b"<html>ok</html>", headers={"ETag": '"v1"', "Last-Modified": "Wed, 01 Jan 2026 00:00:00 GMT"})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(_step, "_sleep", lambda s: None)
    res = _step.polite_get("https://example.test/x", {"If-None-Match": '"v0"'})
    assert res.content == b"<html>ok</html>" and res.status == 200
    assert res.header("etag") == '"v1"' and res.header("ETag") == '"v1"' and res.header("missing", "d") == "d"
    assert "Lorn" in seen["ua"] and "@" in seen["ua"], "User-Agent must carry a contact"
    assert seen["url"].startswith("https://example.test/")


def test_polite_get_429_then_success_with_backoff(monkeypatch):
    calls = {"n": 0, "sleeps": []}

    def fake_urlopen(req, timeout=30):
        calls["n"] += 1
        if calls["n"] < 3:
            raise _http_error(req.full_url, 429 if calls["n"] == 1 else 503, {"Retry-After": "0"})
        return _FakeResp(b"third time")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(_step, "_sleep", lambda s: calls["sleeps"].append(s))
    res = _step.polite_get("https://example.test/retry", backoff=0.5)
    assert res.content == b"third time" and calls["n"] == 3
    assert calls["sleeps"] == [0.5, 1.0], "exponential backoff between tries"


def test_polite_get_gives_up_after_three_attempts(monkeypatch):
    calls = {"n": 0}

    def fake_urlopen(req, timeout=30):
        calls["n"] += 1
        raise _http_error(req.full_url, 429)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(_step, "_sleep", lambda s: None)
    with pytest.raises(_step.FetchError) as ei:
        _step.polite_get("https://example.test/down")
    assert calls["n"] == 3 and ei.value.status == 429


def test_polite_get_404_is_not_retried(monkeypatch):
    calls = {"n": 0}

    def fake_urlopen(req, timeout=30):
        calls["n"] += 1
        raise _http_error(req.full_url, 404)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(_step, "_sleep", lambda s: None)
    with pytest.raises(_step.FetchError) as ei:
        _step.polite_get("https://example.test/missing")
    assert calls["n"] == 1 and ei.value.status == 404


def test_polite_get_network_error_retries_then_raises(monkeypatch):
    calls = {"n": 0}

    def fake_urlopen(req, timeout=30):
        calls["n"] += 1
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(_step, "_sleep", lambda s: None)
    with pytest.raises(_step.FetchError):
        _step.polite_get("https://example.test/offline", attempts=2)
    assert calls["n"] == 2


def test_polite_get_gzip_is_decoded(monkeypatch):
    import gzip

    body = gzip.compress(b"compressed filing text")
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=30: _FakeResp(body, headers={"Content-Encoding": "gzip"}))
    res = _step.polite_get("https://example.test/gz")
    assert res.content == b"compressed filing text"


def test_polite_get_rate_limiter_caps_requests_per_host(monkeypatch):
    """Six requests to one host at 20 req/s must be spaced >= 0.05s apart (first is immediate)."""
    stamps: list[float] = []
    lock = threading.Lock()

    def fake_urlopen(req, timeout=30):
        with lock:
            stamps.append(time.monotonic())
        return _FakeResp(b"ok")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(_step, "_HOST_NEXT", {})
    real_sleep = time.sleep
    monkeypatch.setattr(_step, "_sleep", lambda s: real_sleep(min(s, 0.2)))
    t0 = time.monotonic()
    for _ in range(6):
        _step.polite_get("https://rate.test/a", rate=20.0)
    elapsed = time.monotonic() - t0
    assert len(stamps) == 6
    # 6 requests at 20/s: five intervals of 0.05 s after the first
    assert elapsed >= 0.25 - 0.02, f"rate limiter did not throttle: {elapsed:.3f}s"
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    assert min(gaps) >= 0.04, f"requests closer than the cap: {gaps}"


def test_polite_get_rate_limit_is_per_host(monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=30: _FakeResp(b"ok"))
    monkeypatch.setattr(_step, "_HOST_NEXT", {})
    _step.polite_get("https://a.test/1", rate=1.0)
    t0 = time.monotonic()
    _step.polite_get("https://b.test/1", rate=0.001)  # a different host must not wait for a.test
    assert time.monotonic() - t0 < 0.2
    _step._HOST_NEXT.clear()
