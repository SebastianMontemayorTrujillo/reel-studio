"""Compare forced renders against a separate checkout on the same recording."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import time

CURRENT = Path(__file__).resolve().parents[1] / "scripts/render.py"
CASES = {
    "late": [[157.1, 160.1]],
    "separated": [[10.1, 11.1], [86.7, 88.2], [165.1, 167.1]],
}


def run(script, plan, out, force=True):
    cmd = [sys.executable, str(script), "--plan", str(plan), "-o", str(out)]
    if force:
        cmd.append("--force")
    start = time.perf_counter()
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    elapsed = time.perf_counter() - start
    if result.returncode or (not force and "Reused verified export" not in result.stderr):
        raise SystemExit(result.stderr)
    return round(elapsed, 4)


def measure(source, baseline, path):
    plan = path / "plan.json"
    for name, keep in CASES.items():
        plan.write_text(json.dumps({"clips": [{"file": str(source), "keep": keep}],
                                    "quality": "draft"}), encoding="utf-8")
        hashes = set()
        before, after = [], []
        outputs = [path / "before.mp4", path / "after.mp4"]
        for order in [(0, 1), (1, 0), (0, 1)]:
            for i in order:
                elapsed = run((baseline, CURRENT)[i], plan, outputs[i])
                (before, after)[i].append(elapsed)
                hashes.add(hashlib.sha256(outputs[i].read_bytes()).hexdigest())
        reuse = [run(CURRENT, plan, outputs[1], force=False) for _ in range(3)]
        print(json.dumps(dict(case=name, before=before, after=after, reuse=reuse,
                              median_ratio=round(median(before)/median(after), 2),
                              size=outputs[1].stat().st_size, sha256=sorted(hashes))), flush=True)
        if len(hashes) != 1:
            raise SystemExit("Output bytes differ. Compare decoded frames and audio before drawing conclusions.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="path to the previous scripts/render.py")
    parser.add_argument("source", type=Path, help="at least 168 seconds of constant-rate video")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        measure(args.source.resolve(), args.baseline.resolve(), Path(temp))
