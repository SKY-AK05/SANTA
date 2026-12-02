"""CLI runner for santa-2026-arithmetic-program-optimization-engin (6).ipynb (local & GitHub Actions)."""

import argparse
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notebook", default="santa-2026-arithmetic-program-optimization-engin (6).ipynb")
    parser.add_argument("--run-mode", default="smoke_20", choices=["smoke_20", "bench_100", "single_1", "full_1000"])
    parser.add_argument("--target-pid", default=None)
    parser.add_argument("--exp-mode", default=None, choices=["A_B_C_D_E", "E_ONLY"])
    parser.add_argument("--puzzles-csv", default="data/puzzles.csv")
    args = parser.parse_args()

    os.environ["SANTA_RUN_MODE"] = args.run_mode
    if args.target_pid:
        os.environ["SANTA_TARGET_PID"] = args.target_pid
    else:
        os.environ.pop("SANTA_TARGET_PID", None)
    if args.exp_mode:
        os.environ["SANTA_EXP_MODE"] = args.exp_mode
    else:
        os.environ["SANTA_EXP_MODE"] = "A_B_C_D_E" if args.run_mode in ("smoke_20", "single_1") else "E_ONLY"

    nb_path = Path(args.notebook)
    with nb_path.open("r", encoding="utf-8") as f:
        nb = json.load(f)

    ns = {"__name__": "__main__"}
    for i, cell in enumerate(nb["cells"]):
        if cell.get("cell_type") != "code":
            continue
        src = "".join(cell.get("source", []))
        if i == 2 and args.puzzles_csv != "data/puzzles.csv":
            src = src.replace('Path("data/puzzles.csv")', f'Path("{args.puzzles_csv}")')
        lines = [ln if not ln.lstrip().startswith(("!", "%")) else "pass" for ln in src.splitlines()]
        exec(compile("\n".join(lines), f"<cell_{i}>", "exec"), ns, ns)
        if i == 1 and "plt" in ns:
            ns["plt"].show = lambda *a, **kw: None

    return 0


if __name__ == "__main__":
    sys.exit(main())
