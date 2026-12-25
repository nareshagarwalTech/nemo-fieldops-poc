"""Write each decision record's results table from the committed JSON.  cd backend && .venv/bin/python ../eval/lab/records.py"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from core.decisions import END, QUESTIONS, RECORDS, START, generated  # noqa: E402

for name, (_, file) in QUESTIONS.items():
    path = RECORDS / file
    if path.exists():
        text = path.read_text(encoding="utf-8")
        block = f"{START}\n{generated(name)}\n{END}"
        new = re.sub(re.escape(START) + ".*?" + re.escape(END), lambda _, b=block: b, text, flags=re.S)
        path.write_text(new, encoding="utf-8")
        print(path.name, "changed" if new != text else "already right")
