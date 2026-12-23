"""Choose the prompt mix for bake-off D from recorded Exception Desk traffic.

    cd backend && .venv/bin/python ../eval/lab/serving/prompts.py bodies.jsonl

`bodies.jsonl` holds the full requests the replay model received (REPLAY_KEEP_BODIES, see docs/GPU_SESSION.md). Takes
64 of them, evenly spread over prompt length, so short and long requests appear as often as they do in real work.
Every case is synthetic.
"""

import gzip
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[3] / "data" / "recordings" / "serving_prompts.jsonl.gz"

lines = {line for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if line}
bodies = sorted((json.loads(line) for line in lines), key=lambda b: (len(json.dumps(b["messages"])), json.dumps(b)))
picked = [bodies[round(i * (len(bodies) - 1) / 63)] for i in range(64)]
with open(OUT, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as f:
    for body in picked:
        f.write((json.dumps(body) + "\n").encode())
print(f"{len(picked)} of {len(bodies)} different requests -> {OUT.name}, {OUT.stat().st_size // 1024} KB")
