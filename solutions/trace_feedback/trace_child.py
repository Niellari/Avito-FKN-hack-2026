"""Run one pinned Python stdin program and emit a bounded line/local trace as JSON."""

from __future__ import annotations

import io
import json
from pathlib import Path
import runpy
import sys


source = Path(sys.argv[1]).resolve()
original_stdout = sys.stdout
captured = io.StringIO()
hits = {}
last_locals = {}
events = 0
truncated = False


def trace(frame, event, arg):
    global events, truncated
    if event != "line" or frame.f_code.co_filename != str(source):
        return trace
    events += 1
    if events > 5000:
        truncated = True
        sys.settrace(None)
        return None
    line = str(frame.f_lineno)
    hits[line] = hits.get(line, 0) + 1
    values = {name: value[:80] if isinstance(value, str) else value
              for name, value in frame.f_locals.items()
              if not name.startswith("__") and type(value) in (int, bool, str)}
    if values:
        last_locals[line] = dict(list(values.items())[:10])
    return trace


status, error = "ok", None
try:
    sys.stdout = captured
    sys.settrace(trace)
    runpy.run_path(str(source), run_name="__main__")
except Exception as exc:
    status, error = "exception", type(exc).__name__
finally:
    sys.settrace(None)
    sys.stdout = original_stdout

print(json.dumps({"status": status, "error_type": error, "stdout": captured.getvalue(),
                  "events": events, "truncated": truncated, "line_hits": hits,
                  "last_locals": last_locals}, ensure_ascii=False))
