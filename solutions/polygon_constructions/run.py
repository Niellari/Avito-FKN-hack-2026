"""Construct task-10 polygons and verify answer divergences independently."""

from __future__ import annotations

import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import sys
import time


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))
from checks import ValidatingRunner  # noqa: E402
from core import load_target  # noqa: E402

PROTOCOL = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))


class PolygonRunner(ValidatingRunner):
    def _compile_cpp(self, source: Path) -> Path:
        if source.name != "10-1.cpp" or not self.compiler or Path(self.compiler).name.lower() != "cl.exe":
            return super()._compile_cpp(source)
        code = source.read_text(encoding="utf-8")
        before = "return {a.x / lenght(a), a.y / lenght(a)};"
        after = "return Vector{static_cast<long long>(a.x / lenght(a)), static_cast<long long>(a.y / lenght(a))};"
        if code.count("Norm_Vector(") != 1 or code.count(before) != 1:
            raise RuntimeError("Unexpected task-10 source; refuse local compiler adaptation")
        private = (self.cache_dir / "10-1-msvc-only.cpp").resolve()
        private.parent.mkdir(parents=True, exist_ok=True)
        patched = code.replace(before, after)
        if not private.exists() or private.read_text(encoding="utf-8") != patched:
            private.write_text(patched, encoding="utf-8")
        return super()._compile_cpp(private)
SHAPES = {
    "rectangle": ([(-4, -3), (4, -3), (4, 3), (-4, 3)],
                  [(0, 0), (-6, 0), (6, 0), (0, 5), (0, -5), (5, 2)]),
    "triangle": ([(-5, -3), (6, -2), (0, 5)],
                 [(0, 0), (-6, 0), (6, 0), (0, 6), (3, 3), (-3, 1)]),
    "diamond": ([(0, -5), (5, 0), (0, 5), (-5, 0)],
                [(0, 0), (3, 3), (-3, 3), (6, 0), (-6, 0), (0, 6)]),
    "l_shape": ([(-4, -4), (4, -4), (4, -1), (-1, -1), (-1, 4), (-4, 4)],
                [(-2, -2), (0, -2), (-2, 2), (1, 1), (5, 0), (-5, 0)]),
    "u_shape": ([(-5, -4), (5, -4), (5, 4), (2, 4), (2, -1), (-2, -1), (-2, 4), (-5, 4)],
                [(0, -3), (-4, 0), (4, 0), (0, 0), (0, 5), (-6, 0)]),
}


def cross(a, b, c) -> int:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def on_segment(p, a, b) -> bool:
    return cross(a, b, p) == 0 and min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def segments_intersect(a, b, c, d) -> bool:
    x, y, z, w = cross(a, b, c), cross(a, b, d), cross(c, d, a), cross(c, d, b)
    if x == 0 and on_segment(c, a, b) or y == 0 and on_segment(d, a, b):
        return True
    if z == 0 and on_segment(a, c, d) or w == 0 and on_segment(b, c, d):
        return True
    return (x > 0) != (y > 0) and (z > 0) != (w > 0)


def parse(data: bytes):
    try:
        lines = data.decode("ascii").splitlines()
        first = list(map(int, lines[0].split()))
        if len(first) != 3:
            return None
        n, px, py = first
        if not 3 <= n <= 90000 or n > 100 or len(lines) != n + 1:
            return None
        points = []
        for line in lines[1:]:
            xy = list(map(int, line.split()))
            if len(xy) != 2:
                return None
            points.append(tuple(xy))
        if any(abs(v) > 10000 for xy in [*points, (px, py)] for v in xy):
            return None
        if len(set(points)) != n:
            return None
        area2 = sum(points[i][0] * points[(i + 1) % n][1] - points[(i + 1) % n][0] * points[i][1] for i in range(n))
        if area2 == 0:
            return None
        for i in range(n):
            for j in range(i + 1, n):
                if (j == i + 1 or (i == 0 and j == n - 1)):
                    continue
                if segments_intersect(points[i], points[(i + 1) % n], points[j], points[(j + 1) % n]):
                    return None
        return (px, py), points
    except (IndexError, ValueError, UnicodeDecodeError):
        return None


def location_evenodd(p, points):
    crossings = 0
    for a, b in zip(points, points[1:] + points[:1]):
        if on_segment(p, a, b):
            return "boundary"
        if (a[1] > p[1]) != (b[1] > p[1]):
            intersection = Fraction((b[0] - a[0]) * (p[1] - a[1]), b[1] - a[1]) + a[0]
            crossings += intersection > p[0]
    return "inside" if crossings % 2 else "outside"


def location_winding(p, points):
    winding = 0
    for a, b in zip(points, points[1:] + points[:1]):
        if on_segment(p, a, b):
            return "boundary"
        if a[1] <= p[1] < b[1] and cross(a, b, p) > 0:
            winding += 1
        elif b[1] <= p[1] < a[1] and cross(a, b, p) < 0:
            winding -= 1
    return "inside" if winding else "outside"


def render(p, points) -> bytes:
    return (f"{len(points)} {p[0]} {p[1]}\n" + "".join(f"{x} {y}\n" for x, y in points)).encode("ascii")


def transform(p, rotate, reflect, scale, offset):
    x, y = p
    if reflect:
        x = -x
    for _ in range(rotate):
        x, y = -y, x
    return x * scale + offset[0], y * scale + offset[1]


def candidates(template):
    points, queries = SHAPES[template]
    seen = set()
    for scale in PROTOCOL["scales"]:
        offsets = [(0, 0), (19, -11)] if scale == 1 else [(0, 0)]
        for offset in offsets:
            for reflect in (False, True):
                for rotate in range(4):
                    poly = [transform(v, rotate, reflect, scale, offset) for v in points]
                    for reverse in (False, True):
                        ordered = poly[::-1] if reverse else poly
                        for label, query in enumerate(queries):
                            p = transform(query, rotate, reflect, scale, offset)
                            data = render(p, ordered)
                            if data in seen:
                                continue
                            seen.add(data)
                            yield {"template": template, "scale": scale, "offset": offset,
                                   "reflect": reflect, "rotate": rotate, "reverse": reverse,
                                   "query": label}, data


def answer(execution) -> str | None:
    if execution.status != "ok" or execution.truncated_stdout:
        return None
    values = execution.stdout.split()
    if len(values) != 1 or values[0] not in (b"YES", b"NO"):
        return None
    return values[0].decode("ascii")


def check(data: bytes, reference: Path, wrong: Path, runner: PolygonRunner) -> dict:
    parsed = parse(data)
    row = {"sha256": hashlib.sha256(data).hexdigest(), "valid": parsed is not None}
    if parsed is None:
        return row
    p, points = parsed
    a, b = location_evenodd(p, points), location_winding(p, points)
    row.update(oracle=a, secondary_oracle=b)
    if a != b or a == "boundary":
        row["valid"] = False
        return row
    expected = "YES" if a == "inside" else "NO"
    ref = runner.run(reference, data)
    row["reference"] = ref.record()
    row["oracle_agrees"] = answer(ref) == expected
    if not row["oracle_agrees"]:
        return row
    trial = runner.run(wrong, data)
    row["checked"] = trial.record()
    row["checked_answer"] = answer(trial)
    if row["checked_answer"] is not None and row["checked_answer"] != expected:
        repeat = runner.run(wrong, data)
        row["repeat"] = repeat.record()
        row["confirmed_answer_divergence"] = answer(repeat) == row["checked_answer"]
    return row


def run(wrong_id: int, template: str):
    dest = HERE / "results" / f"local-10-{wrong_id}-{template}.json"
    if dest.exists():
        raise FileExistsError(dest)
    target = load_target(ROOT / "official" / "problems", 10, wrong_id)
    runner = PolygonRunner(HERE / ".runs" / "cache")
    started = time.perf_counter()
    rows = []
    saved = None
    for recipe, data in candidates(template):
        row = check(data, target.reference, target.wrong, runner)
        row["recipe"] = recipe
        rows.append(row)
        if row.get("confirmed_answer_divergence"):
            path = HERE / "countertests" / f"10-{wrong_id}.in"
            if path.exists():
                raise FileExistsError(path)
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
            saved = path.relative_to(ROOT).as_posix()
            row["saved_input"] = saved
            break
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps({"schema_version": 1, "target": target.pair,
                                "source_hashes": target.source_hashes(),
                                "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                                "protocol_sha256": hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest(),
                                "local_compiler_adaptation": "unused Norm_Vector narrowing cast in 10-1 private MSVC copy only" if wrong_id == 1 else None,
                                "template": template, "candidates": rows, "saved_input": saved,
                                "seconds": round(time.perf_counter() - started, 4)},
                               ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"pair": target.pair, "template": template, "checked": len(rows),
                      "valid": sum(r["valid"] for r in rows),
                      "oracle_agrees": sum(bool(r.get("oracle_agrees")) for r in rows),
                      "saved_input": saved, "seconds": round(time.perf_counter() - started, 4)}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wrong-id", type=int, choices=PROTOCOL["targets"], required=True)
    parser.add_argument("--template", choices=PROTOCOL["templates"], required=True)
    args = parser.parse_args()
    run(args.wrong_id, args.template)
