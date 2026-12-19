"""Test helper: run build_model.main with the wall clock frozen.

openpyxl stamps docProps/core.xml with the current UTC time and zip entries with
the local time at save, so two ordinary builds never produce identical xlsx bytes
(even the untouched baseline differs from itself second to second). Freezing the
clock lets the tests compare real bytes: any difference is then a code difference.

Usage: python frozen_build.py BUILD_MODEL_PY ANALYSIS_JSON OUT_DIR [extra build_model args...]
"""
from __future__ import annotations

import datetime as _dt
import importlib.util
import sys
import time as _time
import types

FIXED_EPOCH = 1797638400  # 2026-12-19T00:00:00Z, a fixed instant for byte comparisons


class FrozenDateTime(_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        if tz is None:
            return cls.fromtimestamp(FIXED_EPOCH, tz=_dt.timezone.utc).replace(tzinfo=None)
        return cls.fromtimestamp(FIXED_EPOCH, tz=tz)


def freeze() -> None:
    import openpyxl.packaging.core as core
    import openpyxl.writer.excel as excel

    fake = types.SimpleNamespace(
        datetime=FrozenDateTime, timezone=_dt.timezone, timedelta=_dt.timedelta)
    core.datetime = fake
    excel.datetime = fake
    _time.time = lambda: float(FIXED_EPOCH)
    # openpyxl saves worksheets through temp files and zipfile stamps entries from
    # their mtime via time.localtime(st_mtime); ignore the argument so every entry
    # gets the same fixed timestamp.
    _time.localtime = lambda secs=None: _time.gmtime(FIXED_EPOCH)


def main() -> int:
    if len(sys.argv) < 4:
        print(__doc__, file=sys.stderr)
        return 2
    builder_path, analysis, out_dir = sys.argv[1], sys.argv[2], sys.argv[3]
    extra = sys.argv[4:]
    freeze()
    spec = importlib.util.spec_from_file_location("lorn_build_model_frozen", builder_path)
    if spec is None or spec.loader is None:
        print(f"cannot load builder: {builder_path}", file=sys.stderr)
        return 2
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main([analysis, "--out", out_dir, *extra])


if __name__ == "__main__":
    raise SystemExit(main())
