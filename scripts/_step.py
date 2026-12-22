#!/usr/bin/env python3
"""Shared helpers for the batched Lorn pipeline steps (private module).

Contract: ``docs/pipeline-contract.md`` section 1.  Every new pipeline script
(``bootstrap.py``, ``fetch_sources.py``, ``extract_facts.py``, ``explore.py``,
``pipeline.py``) imports this module.  It is never run directly.

What lives here, once:

* ``emit(script, status, counts, warnings, artifacts, duration_s)`` — prints the
  single ``@@lorn-step`` marker line on stdout and returns the process exit code
  (0 ok, 4 partial, 3 gate failed; bad input passes ``exit_code=2``).
* ``cache_key(*parts)`` — sha256 hex, first 16 characters.  The only cache key
  format used by pipeline scripts.
* ``get_json(path, default)`` / ``write_json(path, obj)`` — UTF-8 JSON, atomic
  write (temp file in the same folder + ``os.replace``), ``sort_keys=True``.
* ``polite_get(url, ...)`` — HTTP GET with a contact ``User-Agent``, a 10 req/s
  cap per host, and backoff on 429/503.  Returns a ``FetchResult``
  (``content`` bytes + ``headers``), raises ``FetchError`` after the last try.
* ``source_fingerprint`` / ``build_manifest`` / ``write_manifest`` /
  ``load_manifest`` — the bundle seal (``bundle_manifest.json``): a SHA-256 of
  analysis.json, the recalculated values and the generator files, plus a hash
  and size for every deliverable.  ``pipeline.py docs`` writes it and
  ``check_outputs.py`` verifies it.

Human-readable progress always goes to stderr; stdout carries only the marker.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CONTRACT = "lorn.step/1"
MARKER_PREFIX = "@@lorn-step "
STATUS_EXIT = {"ok": 0, "partial": 4, "failed": 3}


def _force_utf8_streams() -> None:
    """Emit UTF-8 on stdout/stderr even when Windows pipes them with a legacy code page.

    The marker line is JSON (ensure_ascii=False) and the human log quotes document text
    (ellipsis, arrows, non-breaking spaces).  Under cp1252 a piped stdout would raise
    UnicodeEncodeError or hand the caller bytes it cannot decode as UTF-8.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            enc = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
            if enc != "utf8" and hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # pragma: no cover - detached / replaced streams
            pass


_force_utf8_streams()

#: Contact string sent as User-Agent (SEC asks for a way to reach the caller).
#: Override with the LORN_USER_AGENT environment variable (e.g. your own name and
#: e-mail) if you run this at scale.  Keep it to "name/version contact": SEC
#: rejects generic browser strings and User-Agents that advertise a code host URL.
USER_AGENT = os.environ.get(
    "LORN_USER_AGENT",
    "LornEquityResearch/1.0 research@lorn.example",
)


class FetchError(RuntimeError):
    """A polite_get request failed after all retries (or with a non-retryable status)."""

    def __init__(self, message: str, status: int | None = None, url: str = ""):
        super().__init__(message)
        self.status = status
        self.url = url


@dataclass
class FetchResult:
    content: bytes
    headers: dict = field(default_factory=dict)
    status: int = 200
    url: str = ""

    def header(self, name: str, default: str | None = None) -> str | None:
        return self.headers.get(name.lower(), default)


# --------------------------------------------------------------------------- marker
def emit(script: str, status: str, counts: dict | None = None, warnings: list | None = None,
         artifacts: list | None = None, duration_s: float = 0.0, *, exit_code: int | None = None) -> int:
    """Print the one ``@@lorn-step`` marker line to stdout and return the exit code.

    ``status`` is ``ok | partial | failed``; the return code is 0 / 4 / 3 and
    must agree with it.  Bad input is ``status="failed", exit_code=2`` (a gate
    did not run, the input was unusable).
    """
    if status not in STATUS_EXIT:
        raise ValueError(f"status must be one of {sorted(STATUS_EXIT)}, got {status!r}")
    code = STATUS_EXIT[status] if exit_code is None else int(exit_code)
    if code not in (0, 2, 3, 4):
        raise ValueError(f"exit code must be 0, 2, 3 or 4, got {code}")
    if (code == 0) != (status == "ok") or (code == 4) != (status == "partial"):
        raise ValueError(f"status {status!r} disagrees with exit code {code}")
    try:
        dur = round(float(duration_s), 2)
    except (TypeError, ValueError):
        dur = 0.0
    marker = {
        "contract": CONTRACT,
        "script": script,
        "status": status,
        "counts": _jsonable(counts or {}),
        "warnings": [str(w) for w in (warnings or [])],
        "artifacts": [str(a) for a in (artifacts or [])],
        "duration_s": dur,
    }
    sys.stdout.write(MARKER_PREFIX + json.dumps(marker, ensure_ascii=False, sort_keys=True) + "\n")
    sys.stdout.flush()
    return code


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


def log(script: str, message: str = "") -> None:
    """Human progress: stderr only, never stdout."""
    if message:
        print(f"[{script}] {message}", file=sys.stderr)
    else:
        print(file=sys.stderr)
    sys.stderr.flush()


def parse_marker(stdout: str) -> dict | None:
    """Return the parsed marker from captured stdout, or None if absent/corrupt."""
    for line in reversed((stdout or "").splitlines()):
        if line.startswith(MARKER_PREFIX):
            try:
                data = json.loads(line[len(MARKER_PREFIX):])
            except ValueError:
                return None
            return data if isinstance(data, dict) and data.get("contract") == CONTRACT else None
    return None


# --------------------------------------------------------------------------- cache key
def cache_key(*parts: Any) -> str:
    """``sha256`` of the joined parts, hex, 16 characters."""
    if not parts:
        raise ValueError("cache_key needs at least one part")
    joined = "\x1f".join("" if p is None else str(p) for p in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path | str, *, normalize_eol: bool = False) -> str:
    """SHA-256 of a file.

    ``normalize_eol=True`` hashes text as if it had LF line endings, so the same
    checkout gives the same hash on Windows (CRLF) and Linux (LF). Binary files
    are always hashed byte for byte.
    """
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            if normalize_eol:
                chunk = chunk.replace(b"\r\n", b"\n")
            h.update(chunk)
    return h.hexdigest()


def sha256_sealed(path: Path | str) -> str:
    """Hash a sealed deliverable: text is line-ending neutral, binary is exact."""
    return sha256_file(path, normalize_eol=Path(path).suffix in SEAL_TEXT_SUFFIXES)


# --------------------------------------------------------------------------- atomic JSON
def get_json(path: Path | str, default: Any = None) -> Any:
    """Read UTF-8 JSON; return ``default`` when the file is missing or unreadable."""
    try:
        with open(Path(path), "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def write_json(path: Path | str, obj: Any) -> Path:
    """Atomic UTF-8 JSON write (temp file in the same folder + os.replace), sorted keys."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


# --------------------------------------------------------------------------- bundle seal
#: The seal written by ``pipeline.py docs`` and checked by ``check_outputs.py``.
SEAL_NAME = "bundle_manifest.json"
SEAL_SCHEMA = "lorn.bundle/1"
#: Bumped when the seal format or the fingerprint inputs change.
GENERATOR_VERSION = "1"
#: The standard chart pack. A bundle with one of these missing is incomplete.
EXPECTED_CHARTS = (
    "01_revenue_trend.png",
    "02_margin_trend.png",
    "03_unlevered_fcf.png",
    "04_scenario_valuation.png",
    "05_comps_ev_ebitda.png",
    "06_dcf_sensitivity.png",
    "07_valuation_football_field.png",
)
#: Scripts and inputs whose hash is part of the generator fingerprint.
GENERATOR_FILES = ("scripts/build_charts.py", "scripts/render_pdf.py", "requirements.txt")
#: Files sealed in the ``files`` map (by name pattern or folder).
SEAL_DOC_SUFFIXES = (".md", ".pdf", ".xlsx")
SEAL_CHART_DIRS = ("charts",)
#: Sealed files that are text: hashed with LF line endings so a CRLF checkout
#: and an LF checkout of the same commit agree.
SEAL_TEXT_SUFFIXES = (".md", ".json")


def canonical_json(obj: Any) -> bytes:
    """Compact, sorted UTF-8 JSON: the bytes that are hashed."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def generator_fingerprint(root: Path | str | None = None) -> dict:
    """SHA-256 of each generator file, keyed by its repository-relative path.

    Text files are hashed with LF line endings, so a CRLF Windows checkout and an
    LF Linux checkout of the same commit give the same fingerprint.
    """
    base = Path(root) if root else Path(__file__).resolve().parents[1]
    out = {}
    for rel in GENERATOR_FILES:
        p = base / rel
        out[rel] = sha256_file(p, normalize_eol=True) if p.is_file() else "missing"
    return out


def calc_values(calc: dict | None) -> dict:
    """The recalculated ``values`` map, without volatile fields such as ``recalculated_at``."""
    values = (calc or {}).get("values")
    return values if isinstance(values, dict) else {}


def source_fingerprint(analysis: dict, calc: dict | None, root: Path | str | None = None) -> str:
    """SHA-256 over analysis.json, the recalculated values and the generator files.

    Any change to a declared number, a recalculated number, or a generator script
    changes the fingerprint, so an old seal no longer matches a new output.
    """
    payload = {
        "analysis": analysis,
        "calc_values": calc_values(calc),
        "generator": generator_fingerprint(root),
        "generator_version": GENERATOR_VERSION,
        "schema": SEAL_SCHEMA,
    }
    return hashlib.sha256(canonical_json(payload)).hexdigest()


def seal_files(run_dir: Path | str) -> list[Path]:
    """The deliverables that the seal covers, relative to ``run_dir`` (sorted)."""
    run_dir = Path(run_dir)
    out: list[Path] = []
    if not run_dir.is_dir():
        return out
    for p in sorted(run_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(run_dir)
        if any(part in (".lorn", "__pycache__") for part in rel.parts):
            continue
        if rel.name == SEAL_NAME or rel.suffix in (".tmp",) or rel.name.endswith(".recalc.xlsx"):
            continue
        in_charts = rel.parts[0] in SEAL_CHART_DIRS
        if (len(rel.parts) == 1 and rel.suffix in SEAL_DOC_SUFFIXES) or in_charts:
            out.append(rel)
    return out


def build_manifest(run_dir: Path | str, analysis: dict, calc: dict | None, root: Path | str | None = None) -> dict:
    """The seal object: schema, ticker, run date, source fingerprint and file hashes."""
    run_dir = Path(run_dir)
    files = {}
    for rel in seal_files(run_dir):
        p = run_dir / rel
        files[rel.as_posix()] = {"sha256": sha256_sealed(p), "bytes": p.stat().st_size}
    run = analysis.get("run") or {}
    company = analysis.get("company") or {}
    return {
        "schema": SEAL_SCHEMA,
        "generatorVersion": GENERATOR_VERSION,
        "ticker": company.get("ticker"),
        "runDate": run.get("date"),
        "sourceFingerprint": source_fingerprint(analysis, calc, root),
        "generator": generator_fingerprint(root),
        "files": files,
    }


def write_manifest(run_dir: Path | str, manifest: dict) -> Path:
    """Write the seal atomically (temp file + os.replace)."""
    return write_json(Path(run_dir) / SEAL_NAME, manifest)


def load_manifest(run_dir: Path | str) -> tuple[dict | None, str]:
    """Return ``(seal, error)``; ``seal`` is None when it is missing or malformed."""
    path = Path(run_dir) / SEAL_NAME
    if not path.is_file():
        return None, f"{SEAL_NAME} is missing"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"{SEAL_NAME} is unreadable: {exc}"
    if not isinstance(data, dict) or data.get("schema") != SEAL_SCHEMA or not isinstance(data.get("files"), dict):
        return None, f"{SEAL_NAME} is malformed (expected schema {SEAL_SCHEMA} with a files map)"
    return data, ""


def cache_path(run_dir: Path | str) -> Path:
    return Path(run_dir) / ".lorn" / "cache.json"


def load_cache(run_dir: Path | str) -> dict:
    """Disposable per-run cache: ``{cache_key: entry}``.  Missing/corrupt -> ``{}``."""
    data = get_json(cache_path(run_dir), {})
    return data if isinstance(data, dict) else {}


def save_cache(run_dir: Path | str, cache: dict) -> Path:
    return write_json(cache_path(run_dir), cache)


# --------------------------------------------------------------------------- polite HTTP
_RATE_LOCK = threading.Lock()
_HOST_NEXT: dict[str, float] = {}
_POLITE_DEBUG = bool(os.environ.get("LORN_POLITE_DEBUG"))


def _wait_turn(host: str, rate: float) -> None:
    """Reserve this thread a slot for ``host`` at most ``rate`` requests per second."""
    interval = (1.0 / rate) if rate and rate > 0 else 0.0
    with _RATE_LOCK:
        now = time.monotonic()
        start = max(now, _HOST_NEXT.get(host, 0.0))
        _HOST_NEXT[host] = start + interval
    delay = start - time.monotonic()
    # time.sleep may wake early on some platforms (Windows timer granularity); never send before the slot
    while delay > 0:
        time.sleep(delay)
        delay = start - time.monotonic()


def _host_of(url: str) -> str:
    return (urllib.parse.urlsplit(url).hostname or "").lower()


def _sleep(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)


def polite_get(url: str, headers: dict | None = None, *, timeout: float = 30.0, attempts: int = 3,
               backoff: float = 1.0, rate: float = 10.0, method: str = "GET", data: bytes | None = None,
               max_retry_after: float = 30.0, accept_encoding: str = "gzip, identity") -> FetchResult:
    """Rate-limited, polite HTTP GET.

    * at most ``rate`` requests per second per host (default 10),
    * a contact ``User-Agent`` unless the caller overrides it,
    * ``429`` / ``503`` (and transient 5xx / network errors) are retried with
      exponential backoff (``backoff * 2**try``, or ``Retry-After`` when given),
    * other 4xx fail immediately,
    * returns ``FetchResult`` with raw bytes (gzip decoded when needed) and
      lower-cased response headers.  Raises ``FetchError`` when all tries fail.
    """
    req_headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    if accept_encoding:
        req_headers["Accept-Encoding"] = accept_encoding
    if headers:
        req_headers.update({k: v for k, v in headers.items() if v is not None})
    host = _host_of(url)
    last_err: Exception | None = None
    last_status: int | None = None
    tries = max(1, int(attempts))
    for attempt in range(tries):
        if host:
            _wait_turn(host, rate)
        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        status = None
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                status = int(getattr(resp, "status", None) or resp.getcode() or 200)
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                enc = (hdrs.get("content-encoding") or "").lower()
                if enc == "gzip" and raw[:2] == b"\x1f\x8b":
                    raw = gzip.decompress(raw)
                final_url = resp.geturl() or url
            return FetchResult(content=raw, headers=hdrs, status=status, url=final_url)
        except urllib.error.HTTPError as exc:
            last_status = int(exc.code)
            last_err = exc
            try:
                exc.read()
            except Exception:  # pragma: no cover - best effort drain
                pass
            if last_status == 304:
                # not an error: the caller's ETag / If-Modified-Since validators matched
                hdrs = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
                return FetchResult(content=b"", headers=hdrs, status=304, url=url)
            retryable = last_status in (429, 503) or 500 <= last_status < 600
            if not retryable or attempt == tries - 1:
                raise FetchError(f"HTTP {last_status} for {url}", status=last_status, url=url) from None
            wait = backoff * (2 ** attempt)
            ra = exc.headers.get("Retry-After") if exc.headers else None
            if ra:
                try:
                    wait = max(wait, float(ra))
                except ValueError:
                    pass
            wait = min(wait, max_retry_after)
            if _POLITE_DEBUG:
                print(f"[_step] HTTP {last_status} {url} -> retry in {wait:.2f}s", file=sys.stderr)
            _sleep(wait)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = exc
            last_status = None
            if attempt == tries - 1:
                raise FetchError(f"network error for {url}: {exc}", status=None, url=url) from None
            wait = min(backoff * (2 ** attempt), max_retry_after)
            if _POLITE_DEBUG:
                print(f"[_step] network error {url} ({exc}) -> retry in {wait:.2f}s", file=sys.stderr)
            _sleep(wait)
    raise FetchError(f"request failed for {url}: {last_err}", status=last_status, url=url)


if __name__ == "__main__":  # pragma: no cover - private helper, never invoked for real work
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print("usage: _step.py [-h]\n\nShared helpers for the Lorn pipeline scripts: marker emission, cache keys, atomic JSON,\nrate-limited HTTP (polite_get) and the bundle seal (bundle_manifest.json). Private module; import it, do not run it.\nThe pipeline entry points are bootstrap.py, fetch_sources.py, extract_facts.py,\nexplore.py and pipeline.py. Each answers --help on stdout with exit 0.")
        raise SystemExit(0)
    print("scripts/_step.py is a private helper imported by the pipeline scripts; do not run it directly. Use --help for details.", file=sys.stderr)
    raise SystemExit(2)
