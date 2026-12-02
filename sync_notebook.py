"""
Sync `santa_engine.py` (delimited by `# %% === CELL N ===`) into `santa_engine_v11.ipynb`,
preserving markdown cells and cell metadata from `santa-2026-arithmetic-program-optimization-engin (7).ipynb`.

Usage:
    python sync_notebook.py
"""

import json
import re
from pathlib import Path

SRC_PY = Path("santa_engine.py")
BASE_NB = Path("santa_engine_v11.ipynb")
OUT_NB = Path("santa_engine_v11.ipynb")


def sync() -> None:
    py_text = SRC_PY.read_text(encoding="utf-8")
    nb = json.loads(BASE_NB.read_text(encoding="utf-8"))

    # Parse `# %% === CELL N ===` blocks
    pattern = re.compile(r"^# %% === CELL (\d+) ===\n", re.MULTILINE)
    matches = list(pattern.finditer(py_text))
    cell_sources = {}
    for i, m in enumerate(matches):
        cell_idx = int(m.group(1))
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(py_text)
        body = py_text[start:end].rstrip("\n") + "\n"
        # Strip the appended summary_footer from the last cell if present
        if i == len(matches) - 1 and '\nif __name__ == "__main__":' in body:
            body = body[: body.index('\nif __name__ == "__main__":')].rstrip("\n") + "\n"
        cell_sources[cell_idx] = body

    for idx, cell in enumerate(nb["cells"]):
        if idx in cell_sources:
            cell["source"] = cell_sources[idx].splitlines(keepends=True)
            cell["execution_count"] = None
            cell["outputs"] = []

    OUT_NB.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Synced {len(cell_sources)} code cells from {SRC_PY} -> {OUT_NB}")


if __name__ == "__main__":
    sync()
