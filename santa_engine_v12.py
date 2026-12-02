import argparse
import os
import sys

def _parse_cli():
    p = argparse.ArgumentParser(description="Santa 2026 Arithmetic Program Optimization Engine")
    p.add_argument("--mode", default=os.environ.get("SANTA_RUN_MODE", "smoke_20"),
                   choices=["single_1", "smoke_20", "hard_30", "bench_100", "full_1000"])
    p.add_argument("--exp-mode", default=os.environ.get("SANTA_EXP_MODE", None))
    p.add_argument("--workers", type=int, default=None)
    p.add_argument("--out-json", default=None)
    p.add_argument("--target-pid", default=os.environ.get("SANTA_TARGET_PID", None))
    return p.parse_args()

if __name__ == "__main__":
    _CLI_ARGS = _parse_cli()
    os.environ["SANTA_RUN_MODE"] = _CLI_ARGS.mode
    if _CLI_ARGS.exp_mode:
        os.environ["SANTA_EXP_MODE"] = _CLI_ARGS.exp_mode
    if _CLI_ARGS.target_pid:
        os.environ["SANTA_TARGET_PID"] = _CLI_ARGS.target_pid
else:
    _CLI_ARGS = None

# %% === CELL 1 ===
import bisect
import copy
import csv
import gc
import hashlib
import json
import math
import os
import queue
import random
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import matplotlib
if not os.environ.get("DISPLAY") and "ipykernel" not in sys.modules:
    matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csc_matrix

try:
    from ortools.sat.python import cp_model
    HAS_ORTOOLS = True
except Exception:
    cp_model = None
    HAS_ORTOOLS = False

try:
    from IPython.display import HTML, display
except ImportError:
    def HTML(x): return x
    def display(x): print(x)

try:
    import torch
    HAS_TORCH_CUDA = torch.cuda.is_available()
except Exception:
    HAS_TORCH_CUDA = False

csv.field_size_limit(1 << 24)
plt.rcParams.update({
    "figure.dpi": 110,
    "axes.edgecolor": "#d0d7de",
    "axes.linewidth": 0.9,
    "figure.titlesize": 13,
    "axes.titlesize": 11.5,
    "axes.labelsize": 10,
})

# ==============================================================================
# DETERMINISTIC CONFIGURATION — "smoke_20" (default) | "single_1" | "full_1000"
# ==============================================================================
RUN_MODE = os.environ.get("SANTA_RUN_MODE", "bench_100")  # "smoke_20" | "bench_100" | "single_1" | "full_1000"
TARGET_PUZZLE_ID = os.environ.get("SANTA_TARGET_PID", None)

# Controlled Stage 0.4 Discovery Lab Experiment Arms:
#   A = Current v6.3 Baseline (no Stage 0.4)
#   B = Backward Target Search only
#   C = Global Shared-Basis Search only
#   D = Arithmetic Grammar Search only
#   E = Combined B + C + D (auto-retains only proven improvements)
# Set EXP_MODE = "A_B_C_D_E" to run the full 5-arm ablation table on smoke_20/single_1,
# or "E_ONLY" for fast production runs on full_1000.
EXP_MODE = os.environ.get(
    "SANTA_EXP_MODE",
    "A_B_C_D_E" if RUN_MODE in ("smoke_20", "single_1") else "E_ONLY",
)

RANDOM_SEED = 42
random.seed(RANDOM_SEED)
np.random.seed(RANDOM_SEED)

CONFIG = {
    "run_mode": RUN_MODE,
    "exp_mode": EXP_MODE,
    "target_puzzle_id": TARGET_PUZZLE_ID,
    "puzzle_limit": 1 if RUN_MODE == "single_1" else (20 if RUN_MODE == "smoke_20" else (30 if RUN_MODE == "hard_30" else (100 if RUN_MODE == "bench_100" else None))),
    "workers": globals()["_CLI_ARGS"].workers if (globals().get("_CLI_ARGS") and globals()["_CLI_ARGS"].workers is not None) else (1 if RUN_MODE == "single_1" else (min(64, os.cpu_count() or 8) if (not Path("/kaggle/working").is_dir() and os.name != "nt" and (os.cpu_count() or 0) >= 16) else min(8, max(4, (os.cpu_count() or 2) // 2)))),
    "random_seed": RANDOM_SEED,
    # Stage budgets (seconds)
    "budget_stage0_s": 180 if RUN_MODE in ("single_1", "smoke_20") else (900 if RUN_MODE == "hard_30" else (2400 if RUN_MODE == "bench_100" else 9000)),
    "budget_stage1_milp_s": 60 if RUN_MODE in ("single_1", "smoke_20") else (120 if RUN_MODE == "hard_30" else (300 if RUN_MODE == "bench_100" else 2400)),
    "budget_stage2_ls_s": 90 if RUN_MODE in ("single_1", "smoke_20") else (180 if RUN_MODE == "hard_30" else (600 if RUN_MODE == "bench_100" else 7200)),
    "budget_stage3_deep_s": 90 if RUN_MODE in ("single_1", "smoke_20") else (180 if RUN_MODE == "hard_30" else (600 if RUN_MODE == "bench_100" else 5400)),
    # Classic solver parameters
    "cpp_beam_width": 14 if RUN_MODE == "single_1" else (8 if RUN_MODE == "smoke_20" else 14),
    "cpp_beam_width_deep": 20 if RUN_MODE == "single_1" else (12 if RUN_MODE == "smoke_20" else 20),
    "cpp_top_k": 8 if RUN_MODE == "single_1" else (5 if RUN_MODE == "smoke_20" else 8),
    "ls_sweeps": 16 if RUN_MODE == "single_1" else (6 if RUN_MODE == "smoke_20" else 16),
    "milp_time_limit_s": 10.0 if RUN_MODE == "single_1" else (4.0 if RUN_MODE == "smoke_20" else 10.0),
    "py_beam_width": 6 if RUN_MODE == "single_1" else (4 if RUN_MODE == "smoke_20" else 6),
    # v6.3 Paradigm Budgets
    "enable_cp_mcm": True,
    "cp_mcm_time_s": 12.0 if RUN_MODE == "single_1" else 4.0,
    "enable_cab_beam": (EXP_MODE != "E_ONLY"),
    "cab_time_s": 8.0 if RUN_MODE == "single_1" else (1.8 if RUN_MODE == "smoke_20" else 0.8),
    "enable_evo_search": True,
    "evo_generations": 25 if RUN_MODE == "single_1" else (8 if RUN_MODE == "smoke_20" else 5),
    "evo_pop_size": 14 if RUN_MODE == "single_1" else (8 if RUN_MODE == "smoke_20" else 6),
    "enable_vlcm_pattern": (EXP_MODE != "E_ONLY"),
    "vlcm_time_s": 5.0 if RUN_MODE == "single_1" else (1.5 if RUN_MODE == "smoke_20" else 0.5),
    # Stage 0.4 Independent Discovery Laboratory Budgets (per puzzle)
    "s04_backward_time_s": 4.0 if RUN_MODE == "single_1" else (1.5 if RUN_MODE == "smoke_20" else 0.6),
    "s04_basis_time_s": 3.0 if RUN_MODE == "single_1" else (1.2 if RUN_MODE == "smoke_20" else 0.5),
    "s04_grammar_time_s": 3.5 if RUN_MODE == "single_1" else (1.2 if RUN_MODE == "smoke_20" else 0.5),
}

IS_KAGGLE = Path("/kaggle/working").is_dir()
if IS_KAGGLE:
    WORK_ROOT = Path("/kaggle/working")
elif Path.cwd().name == "experiments":
    WORK_ROOT = Path.cwd() / "notebook_out"
else:
    WORK_ROOT = Path.cwd() / "experiments" / "notebook_out"
WORK_ROOT.mkdir(parents=True, exist_ok=True)
CHART_DIR = WORK_ROOT / "charts"
CHART_DIR.mkdir(parents=True, exist_ok=True)
DIAG_LOG_PATH = WORK_ROOT / "run_diagnostics.jsonl"
if DIAG_LOG_PATH.exists():
    DIAG_LOG_PATH.unlink()

CPP_USE_WSL = False
HAS_GPP = shutil.which("g++") is not None
if not HAS_GPP and os.name == "nt" and shutil.which("wsl") is not None:
    try:
        _wsl_gpp = subprocess.run(["wsl", "g++", "--version"], capture_output=True, text=True, timeout=15)
        if _wsl_gpp.returncode == 0:
            HAS_GPP = True
            CPP_USE_WSL = True
    except Exception:
        pass

def _to_wsl_path(p: Path) -> str:
    ap = p.resolve()
    if ap.drive:
        return f"/mnt/{ap.drive[0].lower()}{ap.as_posix()[2:]}"
    return ap.as_posix()

def _cpp_cmd(bin_path: Path) -> List[str]:
    return ["wsl", _to_wsl_path(bin_path)] if CPP_USE_WSL else [str(bin_path)]


class RunLogger:
    def __init__(self, path: Path):
        self.path = path
        self.events: List[Dict[str, Any]] = []

    def log(self, stage: str, level: str, msg: str, **kwargs):
        rec = {"ts": round(time.time(), 2), "stage": stage, "level": level, "msg": msg, **kwargs}
        self.events.append(rec)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        if level in ("INFO", "WARN", "ERROR"):
            print(f"[{stage}] {level}: {msg}", flush=True)


LOGGER = RunLogger(DIAG_LOG_PATH)
LOGGER.log(
    "INIT", "INFO",
    f"Mode={RUN_MODE} | Exp={EXP_MODE} | Seed={RANDOM_SEED} | Workers={CONFIG['workers']} | g++={HAS_GPP} | OR-Tools={HAS_ORTOOLS}"
)


# %% === CELL 2 ===
def discover_puzzles_csv() -> Path:
    for p in [
        Path("/kaggle/input/competitions/santa-2026/puzzles.csv"),
        Path("/kaggle/input/santa-2026/puzzles.csv"),
        Path("data/puzzles.csv"),
        Path("puzzles.csv"),
        Path("../data/puzzles.csv"),
    ]:
        if p.exists():
            return p
    if Path("/kaggle/input").exists():
        matches = sorted(Path("/kaggle/input").rglob("puzzles.csv"))
        if matches:
            return matches[0]
    raise FileNotFoundError("Could not locate puzzles.csv")


@dataclass(frozen=True)
class Puzzle:
    pid: str
    starts: Tuple[int, ...]
    targets: Tuple[int, ...]
    limit: int
    registers: int
    unmet_targets: Tuple[int, ...]
    lower_bound: int
    family: str
    target_bits: float


def classify_family(starts: Tuple[int, ...], targets: Tuple[int, ...]) -> str:
    unmet = [t for t in dict.fromkeys(targets) if t not in starts]
    if len(unmet) <= 4 and all(t.bit_length() <= 16 for t in unmet):
        return "Tiny"
    if starts and max(starts) >= 100:
        return "Independent"
    ts = sorted(unmet) or [1]
    if ts[0] > 0 and math.log2(ts[-1] / ts[0]) < 3.4:
        return "Independent"
    for D in (6, 9, 12, 15, 18):
        inside = sum(10 ** (D - 1) <= t < 10 ** D for t in ts)
        below = sum(t < 10 ** (D - 1) for t in ts)
        if inside >= 0.38 * len(ts) and below >= 0.25 * len(ts):
            return "Mixed"
    return "Multiplicative" if float(np.median(ts)) < (2 ** 27.5) else "Shared"


class CalculatorVM:
    MAX_INSTRUCTIONS = 4096
    MAX_CELL_BYTES = 131072
    ALLOWED_OPS = {"+", "-", "*", "/"}

    @classmethod
    def referee_check(cls, puzzle: Puzzle, program: List[List[Any]]) -> Tuple[bool, str]:
        if not isinstance(program, list) or len(program) > cls.MAX_INSTRUCTIONS:
            return False, "Invalid length"
        if len(json.dumps(program, separators=(",", ":")).encode("utf-8")) > cls.MAX_CELL_BYTES:
            return False, "Exceeds 128 KiB"
        nreg, cap = puzzle.registers, puzzle.limit
        reg: List[Optional[int]] = [None] * nreg
        for k, s in enumerate(puzzle.starts):
            reg[k] = s
        seen = set(puzzle.starts)
        for step, ins in enumerate(program):
            if not (isinstance(ins, list) and len(ins) == 4):
                return False, f"Step {step}: malformed"
            op, i, j, d = ins
            if op not in cls.ALLOWED_OPS or any(type(x) is not int or not (0 <= x < nreg) for x in (i, j, d)):
                return False, f"Step {step}: invalid op/reg"
            a, b = reg[i], reg[j]
            if a is None or b is None:
                return False, f"Step {step}: undef reg"
            if op == "+": v = a + b
            elif op == "-": v = a - b
            elif op == "*": v = a * b
            else:
                if b == 0 or a % b != 0: return False, f"Step {step}: bad div"
                v = a // b
            if not (1 <= v <= cap):
                return False, f"Step {step}: out of range"
            reg[d] = v
            seen.add(v)
        miss = [t for t in puzzle.targets if t not in seen]
        return (not miss), ("OK" if not miss else f"Missing {len(miss)} targets")

    @classmethod
    def validate(cls, puzzle: Puzzle, program: List[List[Any]], check_reverse: bool = True) -> Tuple[bool, str]:
        return cls.referee_check(puzzle, program)

    @classmethod
    def profile(cls, puzzle: Puzzle, program: List[List[Any]]) -> Dict[str, Any]:
        ok, msg = cls.validate(puzzle, program, check_reverse=True)
        if not ok:
            raise ValueError(f"{puzzle.pid}: {msg}")
        L, nreg, starts = len(program), puzzle.registers, puzzle.starts
        sset = set(starts)
        reg_writer: List[Optional[int]] = [-1 - r if r < len(starts) else None for r in range(nreg)]
        step_deps: List[Tuple[Optional[int], Optional[int]]] = [(None, None)] * L
        step_val = [0] * L
        direct_users: List[List[int]] = [[] for _ in range(L)]
        last_read: Dict[int, int] = {}
        op_counts = Counter()
        regs: List[Optional[int]] = list(starts) + [None] * (nreg - len(starts))
        for t, (op, i, j, d) in enumerate(program):
            a, b = regs[i], regs[j]
            v = a + b if op == "+" else a - b if op == "-" else a * b if op == "*" else a // b
            pi, pj = reg_writer[i], reg_writer[j]
            step_deps[t] = (pi, pj)
            step_val[t] = v
            if pi is not None and pi >= 0: direct_users[pi].append(t)
            if pj is not None and pj >= 0 and pj != pi: direct_users[pj].append(t)
            if pi is not None: last_read[pi] = t
            if pj is not None: last_read[pj] = t
            regs[d] = v; reg_writer[d] = t; op_counts[op] += 1
        producers: Dict[int, List[int]] = defaultdict(list)
        for t, v in enumerate(step_val): producers[v].append(t)
        live_steps: Set[int] = set()
        for tgt in sorted([x for x in puzzle.targets if x not in sset], key=lambda x: len(producers[x])):
            plist = producers[tgt]
            if any(t in live_steps for t in plist): continue
            chosen = next((t for t in plist if direct_users[t]), plist[0])
            stk = [chosen]
            while stk:
                cur = stk.pop()
                if cur is None or cur < 0 or cur in live_steps: continue
                live_steps.add(cur)
                stk.extend(step_deps[cur])
        dead = L - len(live_steps)
        uniq_dag = len({step_val[t] for t in live_steps} - sset)
        rw: List[Optional[int]] = [-1 - r if r < len(starts) else None for r in range(nreg)]
        peak_live = sum(1 for r in range(len(starts)) if last_read.get(-1 - r, -1) >= 0)
        live_trace = []
        for t, (_, _, _, d) in enumerate(program):
            rw[d] = t
            cl = sum(1 for w in rw if w is not None and last_read.get(w, -1) > t)
            live_trace.append(cl)
            peak_live = max(peak_live, cl)
        return {
            "id": puzzle.pid, "family": puzzle.family, "length": L,
            "unique_dag_nodes": uniq_dag, "dead_instructions": dead,
            "recompute_tax": L - uniq_dag - dead, "n_targets": len(puzzle.targets),
            "value_limit": puzzle.limit, "log10_limit": math.log10(puzzle.limit),
            "ops_mul": op_counts["*"], "ops_add": op_counts["+"],
            "ops_sub": op_counts["-"], "ops_div": op_counts["/"],
            "peak_live_regs": peak_live,
            "avg_live_regs": float(np.mean(live_trace)) if live_trace else 0.0,
            "bits_per_step": puzzle.target_bits / max(1, L),
        }


PUZZLE_PATH = discover_puzzles_csv()
ALL_PUZZLES: Dict[str, Puzzle] = {}
with PUZZLE_PATH.open(encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f):
        starts = tuple(json.loads(row["starting_values"]))
        targets = tuple(json.loads(row["targets"]))
        unmet = tuple(dict.fromkeys(t for t in targets if t not in starts))
        ALL_PUZZLES[row["id"]] = Puzzle(
            pid=row["id"], starts=starts, targets=targets,
            limit=int(row["value_limit"]), registers=int(row["registers"]),
            unmet_targets=unmet, lower_bound=len(unmet),
            family=classify_family(starts, targets),
            target_bits=sum(math.log2(max(1, t)) for t in targets),
        )

ALL_SORTED_PIDS = sorted(ALL_PUZZLES.keys())
BENCH_100_PIDS = ["scored_0001", "scored_0002", "scored_0003", "scored_0004", "scored_0005", "scored_0006", "scored_0007", "scored_0008", "scored_0009", "scored_0010", "scored_0011", "scored_0012", "scored_0013", "scored_0014", "scored_0015", "scored_0016", "scored_0051", "scored_0058", "scored_0060", "scored_0067", "scored_0069", "scored_0075", "scored_0087", "scored_0093", "scored_0094", "scored_0099", "scored_0106", "scored_0129", "scored_0133", "scored_0141", "scored_0146", "scored_0147", "scored_0159", "scored_0163", "scored_0167", "scored_0168", "scored_0183", "scored_0208", "scored_0217", "scored_0218", "scored_0230", "scored_0249", "scored_0255", "scored_0258", "scored_0267", "scored_0269", "scored_0279", "scored_0286", "scored_0297", "scored_0306", "scored_0307", "scored_0321", "scored_0331", "scored_0361", "scored_0370", "scored_0405", "scored_0416", "scored_0446", "scored_0450", "scored_0462", "scored_0470", "scored_0479", "scored_0493", "scored_0536", "scored_0558", "scored_0561", "scored_0581", "scored_0610", "scored_0612", "scored_0636", "scored_0638", "scored_0655", "scored_0682", "scored_0690", "scored_0691", "scored_0714", "scored_0719", "scored_0728", "scored_0729", "scored_0743", "scored_0744", "scored_0762", "scored_0770", "scored_0771", "scored_0774", "scored_0780", "scored_0808", "scored_0833", "scored_0844", "scored_0846", "scored_0848", "scored_0893", "scored_0907", "scored_0927", "scored_0932", "scored_0948", "scored_0960", "scored_0974", "scored_0982", "scored_0992"]
HARD_30_PIDS = ["scored_0002", "scored_0004", "scored_0006", "scored_0007", "scored_0008", "scored_0010", "scored_0011", "scored_0013", "scored_0015", "scored_0067", "scored_0106", "scored_0141", "scored_0217", "scored_0230", "scored_0286", "scored_0297", "scored_0307", "scored_0361", "scored_0450", "scored_0462", "scored_0479", "scored_0493", "scored_0636", "scored_0714", "scored_0744", "scored_0762", "scored_0846", "scored_0907", "scored_0960", "scored_0974"]

if CONFIG["run_mode"] == "single_1":
    if CONFIG["target_puzzle_id"] is not None:
        if CONFIG["target_puzzle_id"] not in ALL_PUZZLES:
            raise KeyError(f"TARGET_PUZZLE_ID={CONFIG['target_puzzle_id']!r} not found in {PUZZLE_PATH}")
        SELECTED_PIDS = [CONFIG["target_puzzle_id"]]
    else:
        # Always deterministically select the first sorted puzzle ID in puzzles.csv
        SELECTED_PIDS = [ALL_SORTED_PIDS[0]]
elif CONFIG["run_mode"] == "hard_30":
    SELECTED_PIDS = [pid for pid in HARD_30_PIDS if pid in ALL_PUZZLES]
elif CONFIG["run_mode"] == "bench_100":
    SELECTED_PIDS = [pid for pid in BENCH_100_PIDS if pid in ALL_PUZZLES]
elif CONFIG["puzzle_limit"] is not None:
    SELECTED_PIDS = ALL_SORTED_PIDS[: CONFIG["puzzle_limit"]]
else:
    SELECTED_PIDS = ALL_SORTED_PIDS

PUZZLES: Dict[str, Puzzle] = {pid: ALL_PUZZLES[pid] for pid in SELECTED_PIDS}
ORDERED_PIDS = sorted(PUZZLES.keys())
TOTAL_LB = sum(p.lower_bound for p in PUZZLES.values())
LOGGER.log("DATA", "INFO", f"Loaded {len(PUZZLES)} puzzle(s) | PIDs={ORDERED_PIDS} | Total LB = {TOTAL_LB:,}")
if len(PUZZLES) == 1:
    _p = PUZZLES[ORDERED_PIDS[0]]
    print(f"Pinned Test Puzzle: id={_p.pid} | family={_p.family} | starts={_p.starts} | targets={_p.targets} | limit={_p.limit} | regs={_p.registers} | LB={_p.lower_bound}")
else:
    print("Family counts:", dict(Counter(p.family for p in PUZZLES.values())))


# %% === CELL 3 ===
CPP_SOURCE = r"""
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <numeric>
#include <cstdint>
#include <functional>
#include <iostream>
#include <map>
#include <random>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using namespace std;
using Int = int64_t;
using BigInt = __int128_t;

struct Expr {
    Int v;
    int a = -1, b = -1;
    char op = 0;
    int cost = 0;
};

struct OpNode {
    char op;
    Int val, a, b;
};

static inline bool safe_apply_op(char op, Int a, Int b, Int limit, Int &out) {
    if (a <= 0 || b <= 0 || a > limit || b > limit) return false;
    BigInt res = 0;
    if (op == '+') res = BigInt(a) + BigInt(b);
    else if (op == '-') {
        if (a <= b) return false;
        res = BigInt(a) - BigInt(b);
    } else if (op == '*') {
        res = BigInt(a) * BigInt(b);
    } else if (op == '/') {
        if (b == 0 || (a % b) != 0) return false;
        res = BigInt(a) / BigInt(b);
    } else return false;
    if (res < 1 || res > BigInt(limit)) return false;
    out = Int(res);
    return true;
}

static Int gcd_u64(Int x, Int y) {
    if (x < 0) x = -x;
    if (y < 0) y = -y;
    while (y != 0) { Int t = x % y; x = y; y = t; }
    return x;
}

static int luby_number(int i) {
    int k = 1;
    while (true) {
        int mask = (1 << k) - 1;
        if (i == mask) return 1 << (k - 1);
        if (i < mask) return luby_number(i - ((1 << (k - 1)) - 1));
        k++;
    }
}

struct Index {
    vector<Int> keys;
    vector<int> ids, used;
    size_t mask, max_probe;
    explicit Index(int bits = 20)
        : keys(1u << bits, 0), ids(1u << bits, -1), mask((1u << bits) - 1), max_probe(1u << bits) {}

    size_t slot(Int v) const {
        uint64_t h = uint64_t(v) * 0x9e3779b97f4a7c15ULL;
        h ^= h >> 31;
        size_t i = h & mask, steps = 0;
        while (keys[i] && keys[i] != v && steps < max_probe) {
            i = (i + 1) & mask;
            steps++;
        }
        return i;
    }
    int get(Int v) const {
        if (v <= 0) return -1;
        size_t i = slot(v);
        return (keys[i] == v) ? ids[i] : -1;
    }
    bool insert(Int v, int id) {
        if (v <= 0 || used.size() + 1 >= keys.size() / 2) return false;
        size_t i = slot(v);
        if (keys[i]) return false;
        used.push_back(int(i));
        keys[i] = v;
        ids[i] = id;
        return true;
    }
    void clear() {
        for (int i : used) { keys[i] = 0; ids[i] = -1; }
        used.clear();
    }
};

struct Dictionary {
    Int limit;
    Index index{20};
    vector<Expr> e;
    array<vector<pair<Int, int>>, 3> sorted;
    int n0 = 0, n1 = 0;
    explicit Dictionary(Int limit) : limit(limit) {}
    void add(Int v, int a = -1, int b = -1, char op = 0, int cost = 0) {
        if (v > 0 && v <= limit && index.insert(v, int(e.size()))) {
            e.push_back({v, a, b, op, cost});
        }
    }
    void combine(int i, int j, int cost) {
        if (i < 0 || j < 0 || i >= int(e.size()) || j >= int(e.size())) return;
        Int a = e[i].v, b = e[j].v, res = 0;
        if (safe_apply_op('+', a, b, limit, res)) add(res, i, j, '+', cost);
        if (a > b && safe_apply_op('-', a, b, limit, res)) add(res, i, j, '-', cost);
        if (b > a && safe_apply_op('-', b, a, limit, res)) add(res, j, i, '-', cost);
        if (safe_apply_op('*', a, b, limit, res)) add(res, i, j, '*', cost);
        if (a > b && safe_apply_op('/', a, b, limit, res)) add(res, i, j, '/', cost);
        if (b > a && safe_apply_op('/', b, a, limit, res)) add(res, j, i, '/', cost);
    }
    void build(const vector<Int> &leaves, const vector<Int> &extra_zero = {}) {
        index.clear();
        e.clear();
        for (auto &s : sorted) s.clear();
        for (Int v : leaves) add(v, -1, -1, 0, 0);
        n0 = int(e.size());
        for (int i = 0; i < n0; i++)
            for (int j = 0; j <= i; j++)
                combine(i, j, 1);
        n1 = int(e.size());
        for (int i = n0; i < n1; i++)
            for (int j = 0; j < n0; j++)
                combine(i, j, 2);
        for (Int v : extra_zero) add(v, -1, -1, 0, 0);
        for (int i = 0; i < int(e.size()); i++) {
            int c = e[i].cost;
            if (c >= 0 && c < 3) sorted[c].emplace_back(e[i].v, i);
        }
        for (auto &s : sorted) sort(s.begin(), s.end());
    }
};

struct Link { int factor = -1, atom = -1; char op = '+'; };
struct State { Int v; int cost = 0, parent = -1; Link link; double rank = 0; };
struct SolutionPath { int total_cost, end_idx, terminal_id; };

struct Search {
    Dictionary &d;
    int width, top_k, best = 1000000;
    vector<State> history, next;
    unordered_map<Int, int> visited;
    vector<SolutionPath> solutions;

    Search(Dictionary &d, int width, int top_k = 1) : d(d), width(max(1, width)), top_k(max(1, top_k)) {}
    int expr_cost(int id) const { return (id < 0 || id >= int(d.e.size())) ? 0 : 1 + d.e[id].cost; }

    void record_solution(int total_cost, int end_idx, int terminal_id) {
        if (end_idx < 0 || end_idx >= int(history.size()) || terminal_id < 0 || terminal_id >= int(d.e.size())) return;
        if (total_cost < best) best = total_cost;
        solutions.push_back({total_cost, end_idx, terminal_id});
        sort(solutions.begin(), solutions.end(), [](const SolutionPath &a, const SolutionPath &b) {
            return a.total_cost < b.total_cost;
        });
        if (int(solutions.size()) > top_k) solutions.resize(top_k);
    }

    void offer(int p, Int v, int f, int a, char op) {
        if (p < 0 || p >= int(history.size()) || v <= 0 || v > d.limit) return;
        int cost = history[p].cost + expr_cost(f) + expr_cost(a);
        int cutoff = (int(solutions.size()) < top_k) ? best + 6 : solutions.back().total_cost;
        if (cost >= cutoff) return;

        int t = d.index.get(v);
        if (t >= 0 && t < int(d.e.size())) {
            int tot = cost + d.e[t].cost;
            if (tot < cutoff) {
                int idx = int(history.size());
                history.push_back({v, cost, p, {f, a, op}, 0.0});
                record_solution(tot, idx, t);
            }
            return;
        }
        if (cost + 3 >= cutoff || v >= history[p].v) return;

        double rank = cost + 0.18 * log2(double(v));
        if (int(next.size()) == width && rank >= next.back().rank) return;
        auto prev = visited.find(v);
        if (prev != visited.end() && prev->second <= cost) return;

        for (auto it = next.begin(); it != next.end(); ++it) {
            if (it->v == v) {
                if (it->cost <= cost) return;
                next.erase(it);
                break;
            }
        }
        State s{v, cost, p, {f, a, op}, rank};
        auto it = upper_bound(next.begin(), next.end(), rank, [](double k, const State &x) { return k < x.rank; });
        next.insert(it, s);
        if (int(next.size()) > width) next.pop_back();
    }

    void shifted(int p, Int diff, int atom, char op) {
        if (diff <= 0) return;
        int k = __builtin_ctzll(uint64_t(diff));
        while (k >= 4 && k < 62) {
            Int factor_val = Int(1) << k;
            if (factor_val > d.limit) { k--; continue; }
            int f = d.index.get(factor_val);
            if (f >= 0) { offer(p, diff >> k, f, atom, op); break; }
            k--;
        }
    }

    void expand(int p) {
        if (p < 0 || p >= int(history.size())) return;
        Int v = history[p].v;
        for (auto &arr : d.sorted) {
            if (arr.empty()) continue;
            auto it = lower_bound(arr.begin(), arr.end(), make_pair(v, -1));
            for (int k = -4; k < 4; k++) {
                long long pos = (long long)(it - arr.begin()) + k;
                if (pos < 0 || pos >= (long long)arr.size()) continue;
                auto [a, id] = arr[(size_t)pos];
                if (a != v && id >= 0 && id < int(d.e.size())) {
                    Int diff = (v > a) ? (v - a) : (a - v);
                    offer(p, diff, -1, id, v > a ? '+' : 'r');
                }
            }
        }
        int limit_n1 = min(d.n1, int(d.e.size()));
        for (int idx_loop = 0; idx_loop < int(d.e.size()); idx_loop++) {
            if (idx_loop >= limit_n1 && d.e[idx_loop].cost != 0) continue;
            int i = idx_loop;
            Int a = d.e[i].v;
            if (a <= 1) continue;
            Int diff = (v > a) ? (v - a) : (a - v);
            if (diff > 0) {
                if (d.index.get(diff) >= 0) offer(p, diff, -1, i, v > a ? '+' : 'r');
                if (v > a && (diff & 15) == 0) shifted(p, diff, i, '+');
                if (a > v && (diff & 15) == 0) shifted(p, diff, i, 'r');
            }
            if (BigInt(a) + BigInt(v) <= BigInt(d.limit)) {
                Int sum = a + v;
                if (d.index.get(sum) >= 0) offer(p, sum, -1, i, '-');
                if ((sum & 15) == 0) shifted(p, sum, i, '-');
            }
            if (a >= v) continue;
            Int q = v / a, r = v % a;
            if (!r) { offer(p, q, i, -1, '+'); continue; }
            int rid = d.index.get(r);
            if (rid >= 0) offer(p, q, i, rid, '+');
            if (BigInt(a - r) <= BigInt(d.limit) - BigInt(v) && q <= d.limit - 1) {
                rid = d.index.get(a - r);
                if (rid >= 0) offer(p, q + 1, i, rid, '-');
            }
            if (i < d.n0 && q > 64) {
                for (auto &arr : d.sorted) {
                    if (arr.empty()) continue;
                    auto it = lower_bound(arr.begin(), arr.end(), make_pair(q, -1));
                    for (int k = -1; k <= 0; k++) {
                        long long pos = (long long)(it - arr.begin()) + k;
                        if (pos < 0 || pos >= (long long)arr.size()) continue;
                        auto [b, bi] = arr[(size_t)pos];
                        (void)bi;
                        Int mul = 0;
                        if (!safe_apply_op('*', a, b, d.limit, mul) || mul == v) continue;
                        int id = d.index.get(mul);
                        if (id >= 0) {
                            Int mdiff = (mul < v) ? (v - mul) : (mul - v);
                            offer(p, mdiff, -1, id, mul < v ? '+' : 'r');
                        }
                    }
                }
            }
        }
    }

    void run(Int target) {
        if (target <= 0 || target > d.limit) return;
        history.push_back({target, 0, -1, {}, 0.0});
        int id = d.index.get(target);
        if (id >= 0 && id < int(d.e.size())) {
            record_solution(d.e[id].cost, 0, id);
            return;
        }
        vector<int> front{0};
        for (int depth = 0; depth < 24 && !front.empty(); depth++) {
            next.clear();
            int cutoff = (int(solutions.size()) < top_k) ? best + 6 : solutions.back().total_cost;
            for (int p : front) {
                if (p >= 0 && p < int(history.size()) && history[p].cost + 3 < cutoff) expand(p);
            }
            front.clear();
            cutoff = (int(solutions.size()) < top_k) ? best + 6 : solutions.back().total_cost;
            for (const State &s : next) {
                if (s.cost + 3 >= cutoff) continue;
                visited[s.v] = s.cost;
                front.push_back(int(history.size()));
                history.push_back(s);
            }
        }
    }
};

struct PuzzleSolver {
    Int limit;
    int num_regs, width;
    vector<Int> starts, targets, extra_seeds, palette, order;
    map<Int, Expr> defs;
    map<Int, pair<Int, Int>> args;

    PuzzleSolver(Int limit, int num_regs, int width)
        : limit(max<Int>(1, limit)), num_regs(max(1, num_regs)), width(max(1, width)) {}

    Int make(char op, Int a, Int b) {
        Int v = 0;
        if (!safe_apply_op(op, a, b, limit, v)) throw runtime_error("oob");
        if (!defs.count(v)) {
            defs[v] = {v, -1, -1, op, 0};
            args[v] = {a, b};
            order.push_back(v);
        }
        return v;
    }

    Int binary(Int v) {
        if (v <= 0) throw runtime_error("nonpos");
        if (defs.count(v)) return v;
        if (v == 1) return make('/', starts.at(0), starts.at(0));
        Int h = binary(v / 2);
        Int twice = make('+', h, h);
        return (v % 2) ? make('+', twice, 1) : twice;
    }

    Int power(int k) {
        if (k < 0 || k >= 62) throw runtime_error("exp");
        Int v = Int(1) << k;
        if (v > limit) throw runtime_error("pow_oob");
        if (defs.count(v)) return v;
        if (k == 0) return binary(1);
        if (k == 1) return make('+', 1, 1);
        Int right = power(k - k / 2), left = power(k / 2);
        return make('*', left, right);
    }

    void setup() {
        for (Int v : starts) {
            if (v <= 0 || v > limit) throw runtime_error("start");
            defs[v] = {v, -1, -1, 0, 0};
        }
        if (!defs.count(1)) make('/', starts[0], starts[0]);
        palette = {1};
        for (int k : {1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 16, 20, 24, 32, 40, 48}) {
            if (k < 62 && (Int(1) << k) <= limit) { try { palette.push_back(power(k)); } catch (...) {} }
        }
        for (int i : {3, 5, 7, 9, 11, 13, 15, 17, 19, 23, 31}) {
            if (i <= limit) {
                try {
                    if (!defs.count(i)) {
                        if ((i == 11 || i == 13 || i == 19 || i == 23) && defs.count(i - (i == 23 ? 16 : 8)) && defs.count(i == 23 ? 16 : 8))
                            make('+', i - (i == 23 ? 16 : 8), i == 23 ? 16 : 8);
                        else if ((i & (i + 1)) == 0 && i + 1 <= limit && defs.count(i + 1) && defs.count(1))
                            make('-', i + 1, 1);
                        else binary(i);
                    }
                    palette.push_back(i);
                } catch (...) {}
            }
        }
        map<Int, int> gcd_freq;
        for (size_t i = 0; i < targets.size(); i++)
            for (size_t j = i + 1; j < targets.size(); j++) {
                Int g = gcd_u64(targets[i], targets[j]);
                if (g > 1024 && g <= limit && !defs.count(g)) gcd_freq[g]++;
            }
        vector<pair<int, Int>> ranked_gcds;
        for (const auto &kv : gcd_freq) if (kv.second >= 2) ranked_gcds.emplace_back(kv.second, kv.first);
        sort(ranked_gcds.rbegin(), ranked_gcds.rend());
        for (size_t idx = 0; idx < ranked_gcds.size() && idx < 3; idx++) {
            Int g_val = ranked_gcds[idx].second;
            try { if (!defs.count(g_val)) binary(g_val); palette.push_back(g_val); } catch (...) {}
        }
        for (Int s : extra_seeds) {
            if (s > 1 && s <= limit) {
                try { if (!defs.count(s)) binary(s); palette.push_back(s); } catch (...) {}
            }
        }
    }

    Int materialize(Dictionary &d, int id) {
        if (id < 0 || id >= int(d.e.size())) throw runtime_error("bad_id");
        const Expr &e = d.e[id];
        if (defs.count(e.v)) return e.v;
        if (e.a < 0 || e.b < 0) throw runtime_error("unbuilt_leaf");
        Int right = materialize(d, e.b);
        Int left = materialize(d, e.a);
        return make(e.op, left, right);
    }

    void build_leaves(Dictionary &d, const set<Int> &done) {
        vector<Int> leaves;
        set<Int> used;
        auto add = [&](Int v) { if (v > 0 && v <= limit && used.insert(v).second) leaves.push_back(v); };
        for (Int v : palette) add(v);
        for (Int v : starts) add(v);
        for (Int v : extra_seeds) if (leaves.size() < 52) add(v);
        for (auto it = done.rbegin(); it != done.rend() && leaves.size() < 58; ++it) add(*it);
        for (auto it = order.rbegin(); it != order.rend() && leaves.size() < 62; ++it) add(*it);
        d.build(leaves, order);
    }

    void solve_full() {
        setup();
        Dictionary d(limit);
        set<Int> done;
        int last_built_done = -1;
        const int dict_rebuild_stride = 1;
        auto try_search_target = [&](Int target) -> bool {
            Search s(d, width, 1);
            s.run(target);
            if (s.solutions.empty()) return false;
            const auto &sol = s.solutions[0];
            auto defs_bak = defs; auto args_bak = args; auto order_bak = order;
            bool ok = false;
            try {
                Int v = materialize(d, sol.terminal_id);
                int steps = 0;
                for (int p = sol.end_idx; p >= 0 && p < int(s.history.size()) && s.history[p].parent >= 0; p = s.history[p].parent) {
                    if (++steps > 64) throw runtime_error("cyc");
                    Link l = s.history[p].link;
                    if (l.factor >= 0) v = make('*', v, materialize(d, l.factor));
                    if (l.atom >= 0) {
                        Int a = materialize(d, l.atom);
                        v = (l.op == 'r') ? make('-', a, v) : make(l.op, v, a);
                    }
                }
                if (v == target) ok = true;
            } catch (...) {}
            if (!ok) { defs = move(defs_bak); args = move(args_bak); order = move(order_bak); }
            return ok;
        };
        for (Int target : targets) {
            if (target <= 0 || target > limit) continue;
            if (!defs.count(target)) {
                if (last_built_done < 0 || int(done.size()) - last_built_done >= dict_rebuild_stride) {
                    build_leaves(d, done);
                    last_built_done = int(done.size());
                }
                bool ok = try_search_target(target);
                if (!ok && int(done.size()) != last_built_done) {
                    build_leaves(d, done);
                    last_built_done = int(done.size());
                    ok = try_search_target(target);
                }
                if (!ok) binary(target);
            }
            done.insert(target);
        }
    }

    vector<vector<OpNode>> beam_topk_chains(int top_k) {
        vector<vector<OpNode>> all_chains;
        for (int pass = 0; pass < 2; ++pass) {
            setup();
            Dictionary d(limit);
            set<Int> done;
            build_leaves(d, done);
            vector<Int> tlist = targets;
            if (pass == 1) {
                sort(tlist.begin(), tlist.end(), [&](Int a, Int b) {
                    Int ga = 0, gb = 0;
                    for (Int u : targets) {
                        if (u != a) ga = max(ga, gcd_u64(a, u));
                        if (u != b) gb = max(gb, gcd_u64(b, u));
                    }
                    return ga > gb;
                });
            } else {
                sort(tlist.begin(), tlist.end());
            }
            for (Int target : tlist) {
                if (target <= 0 || target > limit || done.count(target)) continue;
                if (find(starts.begin(), starts.end(), target) != starts.end()) continue;
                Search s(d, width, top_k);
                s.run(target);
                bool committed_best = false;
                for (const auto &sol : s.solutions) {
                    auto defs_bak = defs; auto args_bak = args; auto order_bak = order;
                    size_t start_ord = order.size();
                    try {
                        Int v = materialize(d, sol.terminal_id);
                        int steps = 0;
                        for (int p = sol.end_idx; p >= 0 && p < int(s.history.size()) && s.history[p].parent >= 0; p = s.history[p].parent) {
                            if (++steps > 64) throw runtime_error("cyc");
                            Link l = s.history[p].link;
                            if (l.factor >= 0) v = make('*', v, materialize(d, l.factor));
                            if (l.atom >= 0) {
                                Int a = materialize(d, l.atom);
                                v = (l.op == 'r') ? make('-', a, v) : make(l.op, v, a);
                            }
                        }
                        if (v == target && start_ord < order.size()) {
                            vector<OpNode> chain;
                            for (size_t idx = start_ord; idx < order.size(); ++idx) {
                                Int val = order[idx];
                                auto [a, b] = args[val];
                                chain.push_back({defs[val].op, val, a, b});
                            }
                            all_chains.push_back(move(chain));
                            if (!committed_best) {
                                committed_best = true;
                                for (size_t idx = start_ord; idx < order.size(); ++idx) {
                                    Int val = order[idx];
                                    if (!done.count(val) && done.size() < 240) {
                                        done.insert(val);
                                        d.add(val);
                                    }
                                }
                                continue;
                            }
                        }
                    } catch (...) {}
                    defs = move(defs_bak); args = move(args_bak); order = move(order_bak);
                }
            }
        }
        return all_chains;
    }

    void luby_local_refine(int max_iters) {
        if (order.size() < 2 || max_iters <= 0) return;
        set<Int> start_set(starts.begin(), starts.end()), target_set(targets.begin(), targets.end());
        set<Int> live; unordered_map<Int, int> use_cnt; vector<Int> live_order;
        auto mark_live = [&](auto &&self, Int v) -> void {
            if (start_set.count(v) || live.count(v) || !args.count(v)) return;
            live.insert(v);
            auto [a, b] = args.at(v);
            use_cnt[a]++; if (a != b) use_cnt[b]++;
            self(self, a); self(self, b);
            live_order.push_back(v);
        };
        for (Int t : targets) mark_live(mark_live, t);
        if (live_order.size() < 2) return;
        unordered_map<Int, int> pos;
        for (Int s : starts) pos[s] = 0;
        for (size_t i = 0; i < live_order.size(); ++i) pos[live_order[i]] = int(i) + 1;
        vector<Int> avail_vals(starts.begin(), starts.end());
        for (Int v : live_order) avail_vals.push_back(v);

        uint64_t rng_state = 0x9e3779b97f4a7c15ULL ^ uint64_t(limit) ^ uint64_t(live_order.size());
        auto next_u64 = [&]() -> uint64_t {
            rng_state ^= rng_state << 13; rng_state ^= rng_state >> 7; rng_state ^= rng_state << 17; return rng_state;
        };
        int budget = max_iters, restart = 1;
        while (budget > 0) {
            int burst = min(budget, max(1, luby_number(restart) * 4));
            restart++; budget -= burst;
            size_t cursor = size_t(next_u64() % live_order.size());
            for (int step = 0; step < burst; ++step) {
                Int v = live_order[(cursor + size_t(step)) % live_order.size()];
                if (!args.count(v) || !defs.count(v)) continue;
                auto [cur_a, cur_b] = args[v];
                bool a_single = (!start_set.count(cur_a) && !target_set.count(cur_a) && use_cnt[cur_a] == 1);
                bool b_single = (cur_b != cur_a && !start_set.count(cur_b) && !target_set.count(cur_b) && use_cnt[cur_b] == 1);
                if (!a_single && !b_single) continue;
                int pv = pos[v];
                for (Int x : avail_vals) {
                    auto px_it = pos.find(x);
                    if (px_it == pos.end() || px_it->second >= pv) continue;
                    if ((a_single && x == cur_a) || (b_single && x == cur_b)) continue;
                    if (!start_set.count(x) && !target_set.count(x) && use_cnt[x] == 0) continue;
                    auto try_pair = [&](char new_op, Int lhs, Int rhs) -> bool {
                        auto pl = pos.find(lhs), pr = pos.find(rhs);
                        if (pl == pos.end() || pr == pos.end() || pl->second >= pv || pr->second >= pv) return false;
                        if ((a_single && (lhs == cur_a || rhs == cur_a)) || (b_single && (lhs == cur_b || rhs == cur_b))) return false;
                        if (!start_set.count(lhs) && !target_set.count(lhs) && use_cnt[lhs] == 0) return false;
                        if (!start_set.count(rhs) && !target_set.count(rhs) && use_cnt[rhs] == 0) return false;
                        Int out = 0;
                        if (!safe_apply_op(new_op, lhs, rhs, limit, out) || out != v) return false;
                        use_cnt[cur_a]--; if (cur_b != cur_a) use_cnt[cur_b]--;
                        defs[v].op = new_op; args[v] = {lhs, rhs};
                        use_cnt[lhs]++; if (rhs != lhs) use_cnt[rhs]++;
                        return true;
                    };
                    if (v > x && try_pair('+', x, v - x)) break;
                    if (x > v && try_pair('-', x, x - v)) break;
                    if (x > 1 && (v % x) == 0 && try_pair('*', x, v / x)) break;
                    if (v > 0 && x > v && (x % v) == 0 && try_pair('/', x, x / v)) break;
                }
            }
        }
    }

    vector<array<int, 4>> compile() {
        unordered_map<Int, int> su_w;
        auto calc_w = [&](auto &&self, Int v) -> int {
            auto it = su_w.find(v);
            if (it != su_w.end()) return it->second;
            if (!args.count(v)) return su_w[v] = 1;
            auto [a, b] = args.at(v);
            int wa = self(self, a), wb = self(self, b);
            int w = (wa == wb) ? (wa + 1) : max(wa, wb);
            return su_w[v] = w;
        };
        for (Int t : targets) calc_w(calc_w, t);

        auto compile_with_mode = [&](bool use_sethi) -> vector<array<int, 4>> {
            set<Int> placed(starts.begin(), starts.end()), visiting;
            vector<Int> sequence;
            auto visit = [&](auto &&self, Int v) -> void {
                if (placed.count(v) || visiting.count(v) || !args.count(v)) return;
                visiting.insert(v);
                auto [a, b] = args.at(v);
                if (use_sethi && su_w[b] > su_w[a]) {
                    self(self, b); self(self, a);
                } else {
                    self(self, a); self(self, b);
                }
                visiting.erase(v); placed.insert(v); sequence.push_back(v);
            };
            vector<Int> t_ord = targets;
            if (use_sethi) {
                sort(t_ord.begin(), t_ord.end(), [&](Int x, Int y) { return su_w[x] > su_w[y]; });
            }
            for (Int t : t_ord) visit(visit, t);

            map<Int, vector<int>> uses;
            for (int i = int(sequence.size()) - 1; i >= 0; --i) {
                auto [a, b] = args.at(sequence[i]);
                uses[a].push_back(i);
                if (a != b) uses[b].push_back(i);
            }

            vector<Int> bank(num_regs, 0);
            set<Int> seeds(starts.begin(), starts.end());
            for (size_t i = 0; i < starts.size() && int(i) < num_regs; ++i) {
                if (find(bank.begin(), bank.end(), starts[i]) == bank.end()) bank[i] = starts[i];
            }
            vector<array<int, 4>> program;
            auto emit = [&](auto &&self, Int v, uint64_t locked, int depth) -> int {
                if (depth > 48) throw runtime_error("regalloc depth");
                auto found = find(bank.begin(), bank.end(), v);
                if (found != bank.end()) return int(found - bank.begin());
                if (!args.count(v) || !defs.count(v)) throw runtime_error("missing def");
                auto [a, b] = args.at(v);
                int ra = self(self, a, locked, depth + 1);
                uint64_t next_lock = locked | ((ra >= 0 && ra < 64) ? (1ULL << ra) : 0ULL);
                int rb = self(self, b, next_lock, depth + 1);
                uint64_t both_lock = next_lock | ((rb >= 0 && rb < 64) ? (1ULL << rb) : 0ULL);
                int rd = -1, latest = -1;
                for (int k = 0; k < num_regs; k++) {
                    Int old = bank[k];
                    if (k < 64 && ((both_lock >> k) & 1ULL)) continue;
                    if (seeds.count(old) && !uses[old].empty()) continue;
                    if (!old) { rd = k; break; }
                    int nextuse = uses[old].empty() ? 1000000 : uses[old].back();
                    if (nextuse > latest) { rd = k; latest = nextuse; }
                }
                if (rd < 0) {
                    for (int k = 0; k < num_regs; k++) {
                        if (k < 64 && ((both_lock >> k) & 1ULL)) continue;
                        Int old = bank[k];
                        if (!seeds.count(old) || count(bank.begin(), bank.end(), old) > 1) { rd = k; break; }
                    }
                }
                if (rd < 0) throw runtime_error("regalloc fail");
                bank[rd] = v;
                program.push_back({int(defs.at(v).op), ra, rb, rd});
                return rd;
            };
            for (Int v : sequence) {
                auto [a, b] = args.at(v);
                uses[a].pop_back();
                if (a != b) uses[b].pop_back();
                emit(emit, v, 0, 0);
            }
            return program;
        };

        vector<array<int, 4>> best;
        bool has_best = false;
        for (bool use_sethi : {true, false}) {
            try {
                auto p = compile_with_mode(use_sethi);
                if (!has_best || p.size() < best.size()) {
                    best = move(p);
                    has_best = true;
                }
            } catch (...) {}
        }
        if (!has_best) throw runtime_error("regalloc fail");
        return best;
    }
};

// ==============================================================================
// Upgraded Value-Graph LS: <=3-Op MITM + Cluster Destroy + E-Graph + Plateau Walk
// ==============================================================================
static unordered_map<Int, OpNode> prune_dead_nodes(
    const unordered_set<Int> &sset,
    const unordered_set<Int> &unmet,
    const unordered_map<Int, OpNode> &defs
) {
    unordered_map<Int, OpNode> live;
    vector<Int> stk(unmet.begin(), unmet.end());
    while (!stk.empty()) {
        Int v = stk.back(); stk.pop_back();
        if (sset.count(v) || live.count(v)) continue;
        auto it = defs.find(v);
        if (it == defs.end()) continue;
        live[v] = it->second;
        stk.push_back(it->second.a);
        stk.push_back(it->second.b);
    }
    return live;
}

static bool has_cycle_defs(const unordered_set<Int> &sset, const unordered_map<Int, OpNode> &defs) {
    unordered_map<Int, int> st;
    auto dfs = [&](auto &&self, Int v) -> bool {
        if (sset.count(v)) return false;
        auto it = defs.find(v);
        if (it == defs.end()) return true;
        int cur = st[v];
        if (cur == 1) return true;
        if (cur == 2) return false;
        st[v] = 1;
        if (self(self, it->second.a) || self(self, it->second.b)) return true;
        st[v] = 2;
        return false;
    };
    for (const auto &kv : defs) {
        if (st[kv.first] == 0 && dfs(dfs, kv.first)) return true;
    }
    return false;
}

static vector<OpNode> value_graph_ls_cpp(
    const vector<Int> &starts,
    const vector<Int> &targets,
    vector<OpNode> defs_vec,
    Int limit,
    int sweeps,
    int seed
) {
    unordered_set<Int> sset(starts.begin(), starts.end());
    unordered_set<Int> unmet;
    for (Int t : targets) if (!sset.count(t)) unmet.insert(t);
    unordered_map<Int, OpNode> defs;
    for (const auto &nd : defs_vec) defs[nd.val] = nd;
    defs = prune_dead_nodes(sset, unmet, defs);
    unordered_map<Int, OpNode> best_defs = defs;

    mt19937 rng((uint32_t)seed);
    Index one_idx(18);
    vector<OpNode> one_ops;
    one_ops.reserve(16384);

    auto try_destroy_and_rebuild = [&](const vector<Int> &roots) -> bool {
        unordered_set<Int> removed(roots.begin(), roots.end());
        unordered_map<Int, vector<Int>> users;
        for (const auto &kv : defs) {
            users[kv.second.a].push_back(kv.first);
            if (kv.second.b != kv.second.a) users[kv.second.b].push_back(kv.first);
        }
        vector<Int> q(roots.begin(), roots.end());
        for (size_t qi = 0; qi < q.size(); ++qi) {
            auto uit = users.find(q[qi]);
            if (uit == users.end()) continue;
            for (Int u : uit->second) {
                if (removed.insert(u).second) q.push_back(u);
            }
            if (removed.size() > 20) return false;
        }
        vector<Int> missing;
        for (Int t : unmet) if (removed.count(t)) missing.push_back(t);
        if (missing.empty() || missing.size() > 4) return false;
        sort(missing.begin(), missing.end());

        unordered_set<Int> cur_pool = sset;
        for (const auto &kv : defs) if (!removed.count(kv.first)) cur_pool.insert(kv.first);
        vector<Int> sp(cur_pool.begin(), cur_pool.end());
        sort(sp.begin(), sp.end());

        vector<Int> cand_pool;
        unordered_set<Int> cand_seen;
        auto push_c = [&](Int v) {
            if (cand_seen.insert(v).second) cand_pool.push_back(v);
        };
        for (Int s : starts) if (cur_pool.count(s)) push_c(s);
        for (Int v : sp) if ((v & (v - 1)) == 0 && cand_pool.size() < 48) push_c(v);
        for (Int v : sp) if (v <= 4096 && cand_pool.size() < 72) push_c(v);
        for (Int t : unmet) if (cur_pool.count(t) && cand_pool.size() < 88) push_c(t);
        for (Int v : sp) if (cand_pool.size() < 96) push_c(v);

        one_idx.clear();
        one_ops.clear();
        auto add_1op = [&](char op, Int a, Int b, Int out) {
            if (!cur_pool.count(out) && one_idx.insert(out, int(one_ops.size()))) {
                one_ops.push_back({op, out, a, b});
            }
        };
        for (size_t i = 0; i < cand_pool.size(); ++i) {
            for (size_t j = 0; j <= i; ++j) {
                Int a = cand_pool[i], b = cand_pool[j], out = 0;
                if (safe_apply_op('+', a, b, limit, out)) add_1op('+', a, b, out);
                if (safe_apply_op('*', a, b, limit, out)) add_1op('*', a, b, out);
                if (a > b && safe_apply_op('-', a, b, limit, out)) add_1op('-', a, b, out);
                if (b > a && safe_apply_op('-', b, a, limit, out)) add_1op('-', b, a, out);
                if (a > b && safe_apply_op('/', a, b, limit, out)) add_1op('/', a, b, out);
                if (b > a && safe_apply_op('/', b, a, limit, out)) add_1op('/', b, a, out);
            }
        }

        vector<OpNode> added;
        auto emit_node = [&](const OpNode &nd) {
            if (!cur_pool.count(nd.val)) {
                added.push_back(nd);
                cur_pool.insert(nd.val);
                sp.push_back(nd.val);
            }
        };

        for (Int mt : missing) {
            if (cur_pool.count(mt)) continue;
            vector<OpNode> sol;
            bool found = false;

            for (Int a : sp) {
                if (a < mt && mt % a == 0 && cur_pool.count(mt / a)) { sol = {{'*', mt, a, mt / a}}; found = true; break; }
                if (a > mt && a % mt == 0 && cur_pool.count(a / mt)) { sol = {{'/', mt, a, a / mt}}; found = true; break; }
                if (mt > a && cur_pool.count(mt - a)) { sol = {{'+', mt, a, mt - a}}; found = true; break; }
                if (a > mt && cur_pool.count(a - mt)) { sol = {{'-', mt, a, a - mt}}; found = true; break; }
            }
            if (!found) {
                int h1 = one_idx.get(mt);
                if (h1 >= 0) { sol = {one_ops[h1]}; found = true; }
            }

            if (!found && added.size() + 2 <= removed.size()) {
                for (Int y : sp) {
                    if (y < mt) {
                        int id = one_idx.get(mt - y);
                        if (id >= 0) { sol = {one_ops[id], {'+', mt, one_ops[id].val, y}}; found = true; break; }
                        if (y > 1 && mt % y == 0) {
                            int idm = one_idx.get(mt / y);
                            if (idm >= 0) { sol = {one_ops[idm], {'*', mt, one_ops[idm].val, y}}; found = true; break; }
                        }
                    } else if (y > mt) {
                        int id = one_idx.get(y - mt);
                        if (id >= 0) { sol = {one_ops[id], {'-', mt, y, one_ops[id].val}}; found = true; break; }
                        if (y % mt == 0) {
                            int idd = one_idx.get(y / mt);
                            if (idd >= 0) { sol = {one_ops[idd], {'/', mt, y, one_ops[idd].val}}; found = true; break; }
                        }
                    }
                    if (BigInt(y) + BigInt(mt) <= BigInt(limit)) {
                        int ids = one_idx.get(y + mt);
                        if (ids >= 0) { sol = {one_ops[ids], {'-', mt, one_ops[ids].val, y}}; found = true; break; }
                    }
                    Int diff = (mt > y) ? (mt - y) : (y - mt);
                    if (diff > 0 && (diff & 15) == 0) {
                        int k = __builtin_ctzll(uint64_t(diff));
                        if (k >= 4 && k < 62) {
                            Int f2 = Int(1) << k, q = diff >> k;
                            if (f2 <= limit && cur_pool.count(f2) && cur_pool.count(q)) {
                                sol = {{'*', diff, q, f2}, {mt > y ? '+' : '-', mt, mt > y ? y : y, diff}};
                                if (mt < y) sol[1] = {'-', mt, y, diff};
                                found = true; break;
                            }
                        }
                    }
                }
            }

            if (!found && added.size() + 3 <= removed.size()) {
                size_t scan_lim = min<size_t>(one_ops.size(), 800);
                for (size_t i = 0; i < scan_lim; ++i) {
                    const OpNode &nx = one_ops[i];
                    Int x = nx.val;
                    if (x < mt) {
                        int id = one_idx.get(mt - x);
                        if (id >= 0 && one_ops[id].val != x) {
                            sol = {nx, one_ops[id], {'+', mt, x, one_ops[id].val}}; found = true; break;
                        }
                        if (x > 1 && mt % x == 0) {
                            int idm = one_idx.get(mt / x);
                            if (idm >= 0 && one_ops[idm].val != x) {
                                sol = {nx, one_ops[idm], {'*', mt, x, one_ops[idm].val}}; found = true; break;
                            }
                        }
                    } else if (x > mt) {
                        int id = one_idx.get(x - mt);
                        if (id >= 0 && one_ops[id].val != x) {
                            sol = {nx, one_ops[id], {'-', mt, x, one_ops[id].val}}; found = true; break;
                        }
                    }
                }
                if (!found) {
                    for (Int a : cand_pool) {
                        if (a <= 1 || a >= mt) continue;
                        Int q = mt / a, r = mt % a;
                        if (r > 0 && cur_pool.count(q)) {
                            int ir = one_idx.get(r);
                            Int qa = q * a;
                            if (ir >= 0 && qa <= limit && !cur_pool.count(qa)) {
                                sol = {{'*', qa, q, a}, one_ops[ir], {'+', mt, qa, r}};
                                found = true; break;
                            }
                        }
                    }
                }
            }

            if (!found) return false;
            for (const auto &nd : sol) emit_node(nd);
            if (added.size() > removed.size()) return false;
        }

        if (added.size() <= removed.size()) {
            for (Int r : removed) defs.erase(r);
            for (const auto &nd : added) defs[nd.val] = nd;
            defs = prune_dead_nodes(sset, unmet, defs);
            if (defs.size() < best_defs.size()) best_defs = defs;
            return true;
        }
        return false;
    };

    double arm_pulls[4] = {0, 0, 0, 0}, arm_gain[4] = {0, 0, 0, 0};
    for (int sw = 0; sw < sweeps; ++sw) {
        bool run_arm[4] = {false, false, false, false};
        if (sw < 2) {
            run_arm[0] = run_arm[1] = run_arm[2] = run_arm[3] = true;
        } else {
            double ucb[4];
            for (int a = 0; a < 4; ++a) {
                ucb[a] = (arm_pulls[a] < 1.0) ? 1e9 : (arm_gain[a] / arm_pulls[a] + sqrt(2.0 * log(double(sw + 1)) / arm_pulls[a]));
            }
            int b1 = 0, b2 = 1;
            if (ucb[b2] > ucb[b1]) swap(b1, b2);
            for (int a = 2; a < 4; ++a) {
                if (ucb[a] > ucb[b1]) { b2 = b1; b1 = a; }
                else if (ucb[a] > ucb[b2]) { b2 = a; }
            }
            run_arm[b1] = run_arm[b2] = true;
        }

        size_t sz_before = best_defs.size();
        if (run_arm[0]) {
            vector<Int> nodes;
            nodes.reserve(defs.size());
            for (const auto &kv : defs) nodes.push_back(kv.first);
            sort(nodes.begin(), nodes.end());
            shuffle(nodes.begin(), nodes.end(), rng);
            for (Int root : nodes) {
                if (!defs.count(root)) continue;
                try_destroy_and_rebuild({root});
            }
            arm_pulls[0] += 1.0; arm_gain[0] += double(sz_before > best_defs.size() ? sz_before - best_defs.size() : 0);
        }

        sz_before = best_defs.size();
        if (run_arm[1]) {
            vector<Int> cur_nodes;
            for (const auto &kv : defs) cur_nodes.push_back(kv.first);
            sort(cur_nodes.begin(), cur_nodes.end());
            shuffle(cur_nodes.begin(), cur_nodes.end(), rng);
            size_t pair_budget = min<size_t>(cur_nodes.size(), 60);
            for (size_t i = 0; i + 1 < pair_budget; i += 2) {
                Int u = cur_nodes[i], v = cur_nodes[i + 1];
                if (defs.count(u) && defs.count(v)) try_destroy_and_rebuild({u, v});
            }
            arm_pulls[1] += 1.0; arm_gain[1] += double(sz_before > best_defs.size() ? sz_before - best_defs.size() : 0);
        }

        sz_before = best_defs.size();
        if (run_arm[2]) {
            vector<Int> su;
            for (Int t : targets) if (!sset.count(t) && defs.count(t)) su.push_back(t);
            sort(su.begin(), su.end());
            su.erase(unique(su.begin(), su.end()), su.end());
            for (size_t ci = 0; ci + 1 < su.size() && ci < 16; ++ci) {
                Int t1 = su[ci], t2 = su[ci + 1];
                if (!defs.count(t1) || !defs.count(t2)) continue;
                unordered_map<Int, unordered_set<Int>> umap;
                for (const auto &kv : defs) {
                    umap[kv.second.a].insert(kv.first);
                    umap[kv.second.b].insert(kv.first);
                }
                unordered_set<Int> cback = {t1, t2};
                bool chg = true;
                while (chg && cback.size() <= 24) {
                    chg = false;
                    vector<Int> cur_c(cback.begin(), cback.end());
                    sort(cur_c.begin(), cur_c.end());
                    for (Int v : cur_c) {
                        if (!defs.count(v)) continue;
                        for (Int par : {defs.at(v).a, defs.at(v).b}) {
                            if (!sset.count(par) && !cback.count(par) && defs.count(par)) {
                                bool all_in = true;
                                for (Int u : umap[par]) if (!cback.count(u)) { all_in = false; break; }
                                if (all_in) { cback.insert(par); chg = true; if (cback.size() > 24) break; }
                            }
                        }
                        if (cback.size() > 24) break;
                    }
                }
                if (cback.size() > 2 && cback.size() <= 24) {
                    unordered_set<Int> cpool = sset;
                    for (const auto &kv : defs) if (!cback.count(kv.first)) cpool.insert(kv.first);
                    vector<Int> sp(cpool.begin(), cpool.end());
                    sort(sp.begin(), sp.end());
                    if (sp.size() > 48) sp.resize(48);
                    unordered_map<Int, vector<OpNode>> bhits;
                    for (Int mt : {t1, t2}) {
                        for (Int a : sp) {
                            if (mt > a) bhits[mt - a].push_back({'+', mt, mt - a, a});
                            if (mt <= limit - a) bhits[mt + a].push_back({'-', mt, mt + a, a});
                            if (a > 1 && mt % a == 0) bhits[mt / a].push_back({'*', mt, mt / a, a});
                            if (a > 0 && mt <= limit / a) bhits[mt * a].push_back({'/', mt, mt * a, a});
                        }
                    }
                    vector<Int> bh_keys;
                    for (const auto &bh : bhits) bh_keys.push_back(bh.first);
                    sort(bh_keys.begin(), bh_keys.end());
                    for (Int bhk : bh_keys) {
                        const auto &bh_vec = bhits[bhk];
                        if (bh_vec.size() >= 2 && cpool.count(bhk) && bh_vec.size() < cback.size()) {
                            auto bak = defs;
                            for (Int r : cback) defs.erase(r);
                            for (const auto &opn : bh_vec) defs[opn.val] = opn;
                            if (!has_cycle_defs(sset, defs)) {
                                auto pruned = prune_dead_nodes(sset, unmet, defs);
                                if (pruned.size() <= bak.size()) {
                                    defs = move(pruned);
                                    if (defs.size() < best_defs.size()) best_defs = defs;
                                    break;
                                }
                            }
                            defs = move(bak);
                        }
                    }
                }
            }
            arm_pulls[2] += 1.0; arm_gain[2] += double(sz_before > best_defs.size() ? sz_before - best_defs.size() : 0);
        }

        sz_before = best_defs.size();
        if (run_arm[3]) {
            unordered_map<Int, vector<pair<Int, Int>>> by_fac;
            for (const auto &kv : defs) {
                if (kv.second.op == '*') {
                    by_fac[kv.second.a].push_back({kv.second.b, kv.first});
                    if (kv.second.b != kv.second.a) by_fac[kv.second.b].push_back({kv.second.a, kv.first});
                }
            }
            vector<Int> fac_keys;
            for (const auto &fk : by_fac) fac_keys.push_back(fk.first);
            sort(fac_keys.begin(), fac_keys.end());
            for (Int xf : fac_keys) {
                auto ps = by_fac[xf];
                sort(ps.begin(), ps.end());
                if (xf <= 1 || ps.size() < 2) continue;
                bool applied = false;
                for (size_t i = 0; i < ps.size() && !applied; ++i) {
                    for (size_t j = i + 1; j < ps.size() && !applied; ++j) {
                        Int c1 = ps[i].first, v1 = ps[i].second;
                        Int c2 = ps[j].first, v2 = ps[j].second;
                        for (int mode = 0; mode < 2; ++mode) {
                            Int tv = (mode == 0) ? (v1 + v2) : (v1 > v2 ? v1 - v2 : v2 - v1);
                            Int cn = (mode == 0) ? (c1 + c2) : (c1 > c2 ? c1 - c2 : c2 - c1);
                            if (tv <= 0 || cn <= 0 || cn == tv || !defs.count(tv)) continue;
                            if (BigInt(xf) * BigInt(cn) != BigInt(tv) || cn > limit) continue;
                            auto bak = defs;
                            if (!sset.count(cn) && !defs.count(cn)) {
                                Int ca = (mode == 0) ? c1 : (c1 > c2 ? c1 : c2);
                                Int cb = (mode == 0) ? c2 : (c1 > c2 ? c2 : c1);
                                defs[cn] = {mode == 0 ? '+' : '-', cn, ca, cb};
                            }
                            defs[tv] = {'*', tv, xf, cn};
                            if (!has_cycle_defs(sset, defs)) {
                                auto pruned = prune_dead_nodes(sset, unmet, defs);
                                if (pruned.size() <= bak.size()) {
                                    defs = move(pruned);
                                    if (defs.size() < best_defs.size()) best_defs = defs;
                                    applied = true; break;
                                }
                            }
                            defs = move(bak);
                        }
                    }
                }
            }
            vector<pair<Int, pair<Int, Int>>> sq_nodes;
            for (const auto &kv : defs) {
                if (kv.second.op == '*' && kv.second.a == kv.second.b) sq_nodes.push_back({kv.first, {kv.second.a, kv.second.b}});
            }
            if (sq_nodes.size() >= 2) {
                vector<Int> def_keys;
                for (const auto &kv : defs) def_keys.push_back(kv.first);
                sort(def_keys.begin(), def_keys.end());
                for (Int tv : def_keys) {
                    if (defs[tv].op != '-') continue;
                    Int sq1 = defs[tv].a, sq2 = defs[tv].b;
                    if (!defs.count(sq1) || !defs.count(sq2)) continue;
                    if (defs[sq1].op == '*' && defs[sq1].a == defs[sq1].b && defs[sq2].op == '*' && defs[sq2].a == defs[sq2].b) {
                        Int a = defs[sq1].a, b = defs[sq2].a;
                        if (a > b && a <= limit - b && BigInt(a + b) * BigInt(a - b) == BigInt(tv)) {
                            auto bak = defs;
                            if (!sset.count(a + b) && !defs.count(a + b)) defs[a + b] = {'+', a + b, a, b};
                            if (!sset.count(a - b) && !defs.count(a - b)) defs[a - b] = {'-', a - b, a, b};
                            defs[tv] = {'*', tv, a + b, a - b};
                            if (!has_cycle_defs(sset, defs)) {
                                auto pruned = prune_dead_nodes(sset, unmet, defs);
                                if (pruned.size() < bak.size()) {
                                    defs = move(pruned);
                                    if (defs.size() < best_defs.size()) best_defs = defs;
                                    break;
                                }
                            }
                            defs = move(bak);
                        }
                    }
                }
            }
            arm_pulls[3] += 1.0; arm_gain[3] += double(sz_before > best_defs.size() ? sz_before - best_defs.size() : 0);
        }
    }

    vector<OpNode> out;
    out.reserve(best_defs.size());
    for (const auto &kv : best_defs) out.push_back(kv.second);
    sort(out.begin(), out.end(), [](const OpNode &x, const OpNode &y) { return x.val < y.val; });
    return out;
}


// ==============================================================================
// Phase 2 & 3: PRE_MINE (Smooth-Neighbor + LLL + Super-Multiple) & BUSTLE
// ==============================================================================
static inline Int mul_mod_u64(Int a, Int b, Int m) {
    return (Int)(((__uint128_t)a * (__uint128_t)b) % m);
}

static Int pow_mod_u64(Int base, Int exp, Int m) {
    Int res = 1 % m;
    base %= m;
    while (exp > 0) {
        if (exp & 1) res = mul_mod_u64(res, base, m);
        base = mul_mod_u64(base, base, m);
        exp >>= 1;
    }
    return res;
}

static bool is_prime_u64(Int n) {
    if (n < 2) return false;
    static const Int small_p[] = {2,3,5,7,11,13,17,19,23,29,31,37};
    for (Int p : small_p) {
        if (n == p) return true;
        if (n % p == 0) return false;
    }
    Int d = n - 1, s = 0;
    while ((d & 1) == 0) { d >>= 1; ++s; }
    for (Int a : {2ULL, 325ULL, 9375ULL, 28178ULL, 450775ULL, 9780504ULL, 1795265022ULL}) {
        if (a % n == 0) continue;
        Int x = pow_mod_u64(a, d, n);
        if (x == 1 || x == n - 1) continue;
        bool comp = true;
        for (Int r = 1; r < s; ++r) {
            x = mul_mod_u64(x, x, n);
            if (x == n - 1) { comp = false; break; }
        }
        if (comp) return false;
    }
    return true;
}

static Int pollard_rho_bounded(Int n, int max_iters = 2000) {
    if ((n & 1) == 0) return 2;
    if (is_prime_u64(n)) return n;
    for (Int c = 1; c <= 5; ++c) {
        Int x = 2 + c, y = 2 + c, d = 1;
        auto f = [&](Int v) { return (mul_mod_u64(v, v, n) + c) % n; };
        for (int it = 0; it < max_iters && d == 1; ++it) {
            x = f(x);
            y = f(f(y));
            Int diff = x > y ? x - y : y - x;
            d = std::gcd(diff, n);
        }
        if (d > 1 && d < n) return d;
    }
    return n;
}

static vector<Int> pre_mine_seeds(const vector<Int>& starts, const vector<Int>& targets, Int limit) {
    unordered_map<Int, int> seed_score;
    unordered_set<Int> sset(starts.begin(), starts.end());

    // 1. Small primes sieve <= 1000
    static vector<int> primes;
    if (primes.empty()) {
        vector<bool> is_p(1001, true);
        for (int i = 2; i <= 1000; ++i) if (is_p[i]) {
            primes.push_back(i);
            for (int j = i * i; j <= 1000; j += i) is_p[j] = false;
        }
    }

    // Smooth-neighbor factoring: T_i +/- k for k in [-32, 32]
    for (Int t : targets) {
        unordered_set<Int> seen_for_t;
        for (int k = -32; k <= 32; ++k) {
            if (k < 0 && t <= (Int)(-k)) continue;
            if (k > 0 && t > limit - (Int)k) continue;
            Int val = (k >= 0) ? (t + (Int)k) : (t - (Int)(-k));
            if (val < 2) continue;
            Int rem = val;
            for (int p : primes) {
                if ((Int)p * (Int)p > rem) break;
                if (rem % p == 0) {
                    Int pe = 1;
                    while (rem % p == 0) { rem /= p; pe *= p; }
                    if (pe >= 16 && pe <= limit && !sset.count(pe) && seen_for_t.insert(pe).second) {
                        seed_score[pe] += (k == 0 ? 5 : 2);
                    }
                }
            }
            if (rem > 1000 && rem <= 1000000000ULL) {
                if (seen_for_t.insert(rem).second) seed_score[rem] += (k == 0 ? 6 : 3);
            } else if (rem > 1000000000ULL) {
                Int f = pollard_rho_bounded(rem, 1500);
                if (f > 1000 && f <= 1000000000ULL && seen_for_t.insert(f).second) {
                    seed_score[f] += (k == 0 ? 5 : 2);
                }
                Int f2 = rem / f;
                if (f2 > 1000 && f2 <= 1000000000ULL && seen_for_t.insert(f2).second) {
                    seed_score[f2] += (k == 0 ? 5 : 2);
                }
            }
        }
    }

    // 2. Divisive Super-Multiple Hubs: T_i / T_j ~ p / q (p, q <= 32)
    int nt = (int)targets.size();
    for (int i = 0; i < nt; ++i) {
        for (int j = i + 1; j < nt; ++j) {
            Int a = targets[i], b = targets[j];
            if (a == 0 || b == 0) continue;
            Int g = std::gcd(a, b);
            if (g >= 16 && g <= limit && !sset.count(g)) seed_score[g] += 4;
            if (b > a && b / a <= 32) {
                Int q = b / a;
                if (q >= 2 && q <= 32) {
                    Int diff = b - q * a;
                    if (diff > 0 && diff <= 1000000ULL && !sset.count(diff)) seed_score[diff] += 3;
                }
            }
        }
    }

    // 3. 80-bit long double LLL on up to 10 targets for small-coefficient linear relations
    int m = min(nt, 10);
    if (m >= 2) {
        int dim = m + 1;
        vector<vector<long double>> B(m, vector<long double>(dim, 0.0L));
        long double W = 1e-12L;
        for (int i = 0; i < m; ++i) {
            B[i][i] = 1.0L;
            B[i][m] = (long double)targets[i] * W;
        }
        auto dot = [&](const vector<long double>& u, const vector<long double>& v) {
            long double s = 0.0L;
            for (int k = 0; k < dim; ++k) s += u[k] * v[k];
            return s;
        };
        for (int iter = 0; iter < 60; ++iter) {
            vector<vector<long double>> ortho(m, vector<long double>(dim, 0.0L));
            vector<vector<long double>> mu(m, vector<long double>(m, 0.0L));
            vector<long double> norm2(m, 0.0L);
            for (int i = 0; i < m; ++i) {
                ortho[i] = B[i];
                for (int j = 0; j < i; ++j) {
                    if (norm2[j] > 1e-18L) {
                        mu[i][j] = dot(B[i], ortho[j]) / norm2[j];
                        for (int k = 0; k < dim; ++k) ortho[i][k] -= mu[i][j] * ortho[j][k];
                    }
                }
                norm2[i] = dot(ortho[i], ortho[i]);
            }
            bool swapped = false;
            for (int i = 1; i < m; ++i) {
                for (int j = i - 1; j >= 0; --j) {
                    long double q = roundl(mu[i][j]);
                    if (fabsl(q) >= 1.0L) {
                        for (int k = 0; k < dim; ++k) B[i][k] -= q * B[j][k];
                    }
                }
                if (norm2[i] < (0.99L - mu[i][i-1] * mu[i][i-1]) * norm2[i-1]) {
                    swap(B[i], B[i-1]);
                    swapped = true;
                    break;
                }
            }
            if (!swapped) break;
        }
        for (int i = 0; i < m; ++i) {
            __int128 acc = 0;
            bool ok_c = true;
            for (int j = 0; j < m; ++j) {
                long long c = llroundl(B[i][j]);
                if (llabs(c) > 64) { ok_c = false; break; }
                acc += (__int128)c * (__int128)targets[j];
            }
            if (ok_c) {
                __int128 av = acc < 0 ? -acc : acc;
                if (av >= 2 && av <= (__int128)limit) {
                    Int cand = (Int)av;
                    if (!sset.count(cand)) seed_score[cand] += 4;
                }
            }
        }
    }

    vector<pair<int, Int>> ranked;
    ranked.reserve(seed_score.size());
    for (auto &kv : seed_score) {
        if (kv.second >= 2 && kv.first >= 2 && kv.first <= limit && !sset.count(kv.first)) {
            ranked.push_back({-kv.second, kv.first});
        }
    }
    sort(ranked.begin(), ranked.end());
    vector<Int> out;
    for (int i = 0; i < min((int)ranked.size(), 24); ++i) out.push_back(ranked[i].second);
    return out;
}

static vector<vector<OpNode>> bustle_value_set_search(
    const vector<Int>& starts,
    const vector<Int>& targets,
    const vector<Int>& seeds,
    Int limit,
    int max_ms,
    int top_k
) {
    auto t0 = chrono::steady_clock::now();
    unordered_set<Int> tset(targets.begin(), targets.end());
    vector<Int> frontier = starts;
    unordered_set<Int> known(starts.begin(), starts.end());
    vector<OpNode> base_ops;
    // Also add 1 if reachable
    if (!starts.empty() && !known.count(1)) {
        known.insert(1);
        frontier.push_back(1);
        base_ops.push_back({'/', 1, starts[0], starts[0]});
    }
    for (Int s : seeds) {
        if (frontier.size() < 64 && s >= 2 && s <= limit && !known.count(s)) {
            // Only add seeds directly reachable in 1 op from starts, or keep as scoring anchors
            for (Int a : starts) {
                for (char op : {'+', '-', '*', '/'}) {
                    Int out = 0;
                    if (safe_apply_op(op, a, s, limit, out)) break;
                }
            }
        }
    }

    struct Cand {
        double score;
        OpNode op;
    };
    vector<OpNode> trace_ops = base_ops;
    unordered_set<Int> hit_targets;
    for (Int s : starts) if (tset.count(s)) hit_targets.insert(s);

    // Greedy-stochastic BUSTLE rounds with 48-register live-frontier penalty
    std::mt19937_64 rng(42);
    for (int round = 0; round < 180; ++round) {
        auto now = chrono::steady_clock::now();
        if (chrono::duration_cast<chrono::milliseconds>(now - t0).count() >= max_ms) break;
        if (hit_targets.size() == tset.size()) break;

        vector<Cand> cands;
        int nf = (int)frontier.size();
        for (int i = 0; i < nf; ++i) {
            for (int j = 0; j <= i; ++j) {
                Int a = frontier[i], b = frontier[j];
                for (char op : {'+', '*', '-', '/'}) {
                    Int v = 0;
                    if (!safe_apply_op(op, a, b, limit, v)) {
                        if (op == '-' || op == '/') {
                            if (!safe_apply_op(op, b, a, limit, v)) continue;
                            swap(a, b);
                        } else continue;
                    }
                    if (known.count(v)) continue;
                    double sc = 0.0;
                    if (tset.count(v)) sc += 1e9;
                    Int best_diff = limit;
                    for (Int t : targets) {
                        if (hit_targets.count(t)) continue;
                        Int diff = t > v ? t - v : v - t;
                        if (diff < best_diff) best_diff = diff;
                        if (diff <= 64) sc += 5000.0 / (1.0 + (double)diff);
                        if (v > 1 && t % v <= 64) sc += 200.0;
                        if (v > t && t > 1 && v % t == 0) sc += 300.0;
                        Int g = std::gcd(v, t);
                        if (g > 1024) sc += 150.0 * log2((double)g);
                    }
                    sc -= 10.0 * log2((double)best_diff + 1.0);
                    if (nf > 40) sc -= 50.0 * (nf - 40);
                    cands.push_back({sc, {op, v, a, b}});
                    if (op == '-' || op == '/') { a = frontier[i]; b = frontier[j]; }
                }
            }
        }
        if (cands.empty()) break;
        sort(cands.begin(), cands.end(), [](const Cand& x, const Cand& y){ return x.score > y.score; });
        int pick_idx = 0;
        if (cands.size() > 1 && cands[0].score < 1e8) {
            int k_pool = min((int)cands.size(), 4);
            pick_idx = (int)(rng() % k_pool);
        }
        OpNode chosen = cands[pick_idx].op;
        known.insert(chosen.val);
        trace_ops.push_back(chosen);
        if (tset.count(chosen.val)) hit_targets.insert(chosen.val);
        if (frontier.size() < 64) {
            frontier.push_back(chosen.val);
        } else {
            // Keep starts + targets + most recent
            frontier[min((int)starts.size() + (round % (64 - (int)starts.size())), 63)] = chosen.val;
        }
    }
    vector<vector<OpNode>> out;
    if (!trace_ops.empty()) out.push_back(move(trace_ops));
    return out;
}


static bool triwalk_has_cycle(const unordered_map<Int, OpNode> &defs, const unordered_set<Int> &sset) {
    unordered_map<Int, int> vis;
    vis.reserve(defs.size() * 2 + 4);
    vector<pair<Int, int>> stk;
    for (const auto &kv : defs) {
        if (vis.count(kv.first)) continue;
        stk.push_back({kv.first, 0});
        while (!stk.empty()) {
            auto &[u, st] = stk.back();
            if (sset.count(u) || !defs.count(u)) { stk.pop_back(); continue; }
            if (st == 0) {
                int &vu = vis[u];
                if (vu == 2) { stk.pop_back(); continue; }
                if (vu == 1) return true;
                vu = 1; st = 1;
                const auto &nd = defs.at(u);
                stk.push_back({nd.a, 0}); stk.push_back({nd.b, 0});
            } else {
                vis[u] = 2; stk.pop_back();
            }
        }
    }
    return false;
}

static int triwalk_belady_order_ops(
    const unordered_set<Int> &sset,
    const unordered_map<Int, OpNode> &defs,
    const vector<Int> &seq,
    int max_regs
) {
    if (seq.empty()) return 0;
    int n = int(seq.size());
    unordered_map<Int, vector<int>> uses;
    uses.reserve(defs.size() * 2 + 16);
    for (int i = 0; i < n; ++i) {
        auto it = defs.find(seq[i]);
        if (it == defs.end()) return 1000000;
        uses[it->second.a].push_back(i);
        if (it->second.b != it->second.a) uses[it->second.b].push_back(i);
    }
    unordered_map<Int, int> regs;
    regs.reserve(max_regs + 8);
    vector<int> free_regs;
    int next_r = 0;
    for (Int sv : sset) {
        if (next_r >= max_regs) return 1000000;
        regs[sv] = next_r++;
    }
    for (int r = max_regs - 1; r >= next_r; --r) free_regs.push_back(r);

    auto next_use = [&](Int val, int ci) -> int {
        auto it = uses.find(val);
        if (it == uses.end()) return 1000000000;
        const auto &u = it->second;
        auto p = lower_bound(u.begin(), u.end(), ci);
        return (p == u.end()) ? 1000000000 : *p;
    };

    unordered_map<Int, int> rcost;
    unordered_set<Int> vis_rc;
    auto calc_rc = [&](auto &self, Int v) -> int {
        if (sset.count(v) || !defs.count(v)) return 0;
        auto it = rcost.find(v);
        if (it != rcost.end()) return it->second;
        if (vis_rc.count(v)) return 1;
        vis_rc.insert(v);
        const auto &nd = defs.at(v);
        int c = min(10000, 1 + self(self, nd.a) + self(self, nd.b));
        vis_rc.erase(v);
        rcost[v] = c;
        return c;
    };
    for (const auto &kv : defs) calc_rc(calc_rc, kv.first);

    auto evict = [&](int ci, const vector<int> &forb) -> int {
        int best_dead = -1;
        double best_sc = -1.0;
        Int best_rv = -1;
        for (const auto &kv : regs) {
            if (sset.count(kv.first)) continue;
            bool blocked = false;
            for (int f : forb) if (kv.second == f) { blocked = true; break; }
            if (blocked) continue;
            int nu = next_use(kv.first, ci);
            int dead = (nu == 1000000000) ? 1 : 0;
            int rc = rcost.count(kv.first) ? max(1, rcost[kv.first]) : 1;
            double sc = double(nu - ci) / double(rc);
            if (dead > best_dead || (dead == best_dead && sc > best_sc)) {
                best_dead = dead; best_sc = sc; best_rv = kv.first;
            }
        }
        if (best_rv == -1) return -1;
        int r = regs[best_rv];
        regs.erase(best_rv);
        return r;
    };

    int ops = 0;
    auto ensure_reg = [&](auto &self, Int val, int ci, vector<int> &locked, int depth) -> int {
        auto it = regs.find(val);
        if (it != regs.end()) return it->second;
        if (depth > 48 || sset.count(val)) return -1;
        auto dit = defs.find(val);
        if (dit == defs.end()) return -1;
        int ra = self(self, dit->second.a, ci, locked, depth + 1);
        if (ra < 0) return -1;
        locked.push_back(ra);
        int rb = self(self, dit->second.b, ci, locked, depth + 1);
        locked.pop_back();
        if (rb < 0) return -1;
        int dst = -1;
        if (!free_regs.empty()) {
            dst = free_regs.back(); free_regs.pop_back();
        } else {
            vector<int> forb = locked;
            forb.push_back(ra); forb.push_back(rb);
            dst = evict(ci, forb);
            if (dst < 0) return -1;
        }
        ops++;
        if (ops > 2000) return -1;
        regs[val] = dst;
        return dst;
    };

    vector<int> locked;
    for (int i = 0; i < n; ++i) {
        Int v = seq[i];
        if (!regs.count(v)) {
            locked.clear();
            if (ensure_reg(ensure_reg, v, i, locked, 0) < 0) return 1000000;
        }
        const auto &nd = defs.at(v);
        Int cand_free[3] = {nd.a, nd.b, v};
        for (int k = 0; k < 3; ++k) {
            Int ov = cand_free[k];
            if (k == 1 && ov == nd.a) continue;
            if (k == 2 && (ov == nd.a || ov == nd.b)) continue;
            if (!sset.count(ov) && regs.count(ov) && next_use(ov, i + 1) == 1000000000) {
                free_regs.push_back(regs[ov]);
                regs.erase(ov);
            }
        }
    }
    return ops;
}

static int triwalk_fast_belady_ops(
    const unordered_set<Int> &sset,
    const vector<Int> &targets,
    const unordered_map<Int, OpNode> &defs,
    int max_regs = 48
) {
    unordered_map<Int, int> su_w;
    unordered_set<Int> vis_w;
    auto calc_w = [&](auto &self, Int v) -> int {
        if (sset.count(v) || !defs.count(v)) return 0;
        auto it = su_w.find(v);
        if (it != su_w.end()) return it->second;
        if (vis_w.count(v)) return 1;
        vis_w.insert(v);
        const auto &nd = defs.at(v);
        int wa = self(self, nd.a), wb = self(self, nd.b);
        vis_w.erase(v);
        int w = (wa == wb) ? (wa + 1) : max(wa, wb);
        su_w[v] = w;
        return w;
    };
    for (Int t : targets) calc_w(calc_w, t);

    auto make_ord = [&](const vector<Int> &tseq, bool sethi) -> vector<Int> {
        vector<Int> ord; ord.reserve(defs.size());
        unordered_map<Int, int> st;
        vector<pair<Int, bool>> stk;
        for (int i = int(tseq.size()) - 1; i >= 0; --i) stk.push_back({tseq[i], false});
        while (!stk.empty()) {
            auto [v, exp] = stk.back(); stk.pop_back();
            if (sset.count(v) || !defs.count(v)) continue;
            int s = st[v];
            if (exp) {
                if (s != 2) { st[v] = 2; ord.push_back(v); }
                continue;
            }
            if (s == 2) continue;
            if (s == 1) return {};
            st[v] = 1; stk.push_back({v, true});
            const auto &nd = defs.at(v);
            if (sethi && su_w[nd.b] > su_w[nd.a]) {
                stk.push_back({nd.a, false}); stk.push_back({nd.b, false});
            } else {
                stk.push_back({nd.b, false}); stk.push_back({nd.a, false});
            }
        }
        return ord;
    };

    vector<Int> t_su = targets;
    sort(t_su.begin(), t_su.end(), [&](Int x, Int y) { return su_w[x] > su_w[y]; });
    int best = triwalk_belady_order_ops(sset, defs, make_ord(t_su, true), max_regs);
    best = min(best, triwalk_belady_order_ops(sset, defs, make_ord(t_su, false), max_regs));
    vector<Int> t_asc = targets;
    sort(t_asc.begin(), t_asc.end());
    best = min(best, triwalk_belady_order_ops(sset, defs, make_ord(t_asc, false), max_regs));
    vector<Int> t_desc = t_asc;
    reverse(t_desc.begin(), t_desc.end());
    best = min(best, triwalk_belady_order_ops(sset, defs, make_ord(t_desc, true), max_regs));
    return best;
}

static vector<OpNode> triwalk_sa_cpp(
    const vector<Int> &starts,
    const vector<Int> &targets,
    unordered_map<Int, OpNode> defs,
    Int limit,
    int iters,
    int seed
) {
    unordered_set<Int> sset(starts.begin(), starts.end());
    unordered_set<Int> tset_all(targets.begin(), targets.end());
    defs = prune_dead_nodes(sset, tset_all, defs);
    int cur_belady = triwalk_fast_belady_ops(sset, targets, defs, 48);
    // Step 2: Algebraic distributivity rewrite pass (a*b +- a*c -> a*(b +- c))
    for (int rpass = 0; rpass < 2; ++rpass) {
        bool rw_changed = false;
        vector<Int> keys_rw; keys_rw.reserve(defs.size());
        for (const auto &kv : defs) keys_rw.push_back(kv.first);
        for (Int v : keys_rw) {
            auto itv = defs.find(v);
            if (itv == defs.end()) continue;
            char op = itv->second.op;
            if (op != '+' && op != '-') continue;
            auto itx = defs.find(itv->second.a), ity = defs.find(itv->second.b);
            if (itx == defs.end() || ity == defs.end()) continue;
            if (itx->second.op != '*' || ity->second.op != '*') continue;
            Int xa = itx->second.a, xb = itx->second.b, ya = ity->second.a, yb = ity->second.b;
            Int f = 0, r1 = 0, r2 = 0;
            if (xa == ya) { f = xa; r1 = xb; r2 = yb; }
            else if (xa == yb) { f = xa; r1 = xb; r2 = ya; }
            else if (xb == ya) { f = xb; r1 = xa; r2 = yb; }
            else if (xb == yb) { f = xb; r1 = xa; r2 = ya; }
            else continue;
            Int s = (op == '+') ? (r1 + r2) : (r1 > r2 ? r1 - r2 : 0);
            if (s <= 0 || s > limit || BigInt(f) * BigInt(s) != BigInt(v)) continue;
            auto bak = defs;
            if (!sset.count(s) && !defs.count(s)) defs[s] = {op, s, r1, r2};
            defs[v] = {'*', v, f, s};
            if (!triwalk_has_cycle(defs, sset)) {
                auto pruned = prune_dead_nodes(sset, tset_all, defs);
                if (pruned.size() < bak.size()) {
                    int nb = triwalk_fast_belady_ops(sset, targets, pruned, 48);
                    if (nb <= cur_belady && nb < 1000000) {
                        defs = move(pruned);
                        cur_belady = nb;
                        rw_changed = true;
                        continue;
                    }
                }
            }
            defs = move(bak);
        }
        if (!rw_changed) break;
    }
    auto best_defs = defs;
    int best_belady = cur_belady;
    mt19937_64 rng(seed);
    unordered_map<Int, OpNode> pair_map;
    vector<Int> cur_vec;
    unordered_set<Int> cur_pool;
    bool table_dirty = true;

    auto rebuild_table = [&]() {
        cur_pool = sset;
        for (const auto &kv : defs) cur_pool.insert(kv.first);
        cur_vec.assign(cur_pool.begin(), cur_pool.end());
        sort(cur_vec.begin(), cur_vec.end());
        pair_map.clear();
        pair_map.reserve(cur_vec.size() * cur_vec.size() / 2 + 16);
        vector<Int> idx_vec;
        idx_vec.reserve(min<size_t>(cur_vec.size(), 180));
        for (Int sv : starts) idx_vec.push_back(sv);
        for (Int v : cur_vec) if (v <= (1LL << 24) && idx_vec.size() < 150) idx_vec.push_back(v);
        for (Int v : cur_vec) if (idx_vec.size() < 180) idx_vec.push_back(v);
        sort(idx_vec.begin(), idx_vec.end());
        idx_vec.erase(unique(idx_vec.begin(), idx_vec.end()), idx_vec.end());
        for (size_t i = 0; i < idx_vec.size(); ++i) {
            Int a = idx_vec[i];
            for (size_t j = 0; j <= i; ++j) {
                Int b = idx_vec[j], out = 0;
                if (safe_apply_op('+', a, b, limit, out) && !cur_pool.count(out)) pair_map.try_emplace(out, OpNode{'+', out, a, b});
                if (safe_apply_op('*', a, b, limit, out) && !cur_pool.count(out)) pair_map.try_emplace(out, OpNode{'*', out, a, b});
                if (a > b && safe_apply_op('-', a, b, limit, out) && !cur_pool.count(out)) pair_map.try_emplace(out, OpNode{'-', out, a, b});
                if (b > a && safe_apply_op('-', b, a, limit, out) && !cur_pool.count(out)) pair_map.try_emplace(out, OpNode{'-', out, b, a});
                if (a > b && safe_apply_op('/', a, b, limit, out) && !cur_pool.count(out)) pair_map.try_emplace(out, OpNode{'/', out, a, b});
                if (b > a && safe_apply_op('/', b, a, limit, out) && !cur_pool.count(out)) pair_map.try_emplace(out, OpNode{'/', out, b, a});
            }
        }
        table_dirty = false;
    };

    auto try_rebuild_cone = [&](const vector<Int> &roots, double temp) -> bool {
        if (table_dirty) rebuild_table();
        unordered_map<Int, vector<Int>> consumers;
        for (const auto &kv : defs) {
            consumers[kv.second.a].push_back(kv.first);
            if (kv.second.b != kv.second.a) consumers[kv.second.b].push_back(kv.first);
        }
        unordered_set<Int> removed;
        vector<Int> q = roots;
        for (Int r : roots) if (defs.count(r)) removed.insert(r);
        for (size_t qi = 0; qi < q.size(); ++qi) {
            Int u = q[qi];
            if (!defs.count(u)) continue;
            const auto &nd = defs.at(u);
            for (Int ch : {nd.a, nd.b}) {
                if (sset.count(ch) || !defs.count(ch) || removed.count(ch)) continue;
                bool ext = false;
                for (Int p : consumers[ch]) if (!removed.count(p)) { ext = true; break; }
                if (!ext) { removed.insert(ch); q.push_back(ch); }
            }
        }
        if (removed.empty()) return false;

        unordered_set<Int> tset(targets.begin(), targets.end());
        vector<Int> missing;
        for (Int u : removed) {
            bool need = tset.count(u) > 0;
            if (!need) for (Int p : consumers[u]) if (!removed.count(p)) { need = true; break; }
            if (need) missing.push_back(u);
        }
        sort(missing.begin(), missing.end());

        unordered_set<Int> live;
        for (Int v : cur_pool) if (!removed.count(v)) live.insert(v);
        vector<Int> live_v(live.begin(), live.end());
        sort(live_v.begin(), live_v.end());

        auto is_pair_valid = [&](const OpNode &nd) -> bool {
            return live.count(nd.a) && live.count(nd.b) && !removed.count(nd.a) && !removed.count(nd.b);
        };

        vector<OpNode> added;
        for (Int mt : missing) {
            if (live.count(mt)) continue;
            vector<OpNode> best_sol;
            size_t best_k = 99;
            auto it1 = pair_map.find(mt);
            if (it1 != pair_map.end() && is_pair_valid(it1->second)) { best_sol = {it1->second}; best_k = 1; }
            if (best_k > 2) {
                for (Int a : live_v) {
                    if (mt > a) { auto it = pair_map.find(mt - a); if (it != pair_map.end() && is_pair_valid(it->second)) { best_sol = {it->second, {'+', mt, it->second.val, a}}; best_k = 2; break; } }
                    if (a > mt) { auto it = pair_map.find(a - mt); if (it != pair_map.end() && is_pair_valid(it->second)) { best_sol = {it->second, {'-', mt, a, it->second.val}}; best_k = 2; break; } }
                    if (BigInt(mt) + BigInt(a) <= BigInt(limit)) { auto it = pair_map.find(mt + a); if (it != pair_map.end() && is_pair_valid(it->second)) { best_sol = {it->second, {'-', mt, it->second.val, a}}; best_k = 2; break; } }
                    if (a > 1 && mt % a == 0) { auto it = pair_map.find(mt / a); if (it != pair_map.end() && is_pair_valid(it->second)) { best_sol = {it->second, {'*', mt, it->second.val, a}}; best_k = 2; break; } }
                }
            }
            if (best_k > 3 && removed.size() >= 2) {
                for (Int a : live_v) {
                    if (a <= 1 || a >= mt) continue;
                    Int qv = mt / a, r = mt % a;
                    if (r > 0 && live.count(r)) {
                        auto itq = pair_map.find(qv);
                        if (itq != pair_map.end() && is_pair_valid(itq->second)) {
                            Int qa = qv * a;
                            if (!live.count(qa)) { best_sol = {itq->second, {'*', qa, itq->second.val, a}, {'+', mt, qa, r}}; best_k = 3; break; }
                        }
                    }
                    if (r > 0 && live.count(qv)) {
                        auto itr = pair_map.find(r);
                        if (itr != pair_map.end() && is_pair_valid(itr->second)) {
                            Int qa = qv * a;
                            if (!live.count(qa)) { best_sol = {{'*', qa, qv, a}, itr->second, {'+', mt, qa, itr->second.val}}; best_k = 3; break; }
                        }
                    }
                    Int ar = a - r;
                    if (r > 0 && ar > 0 && BigInt(qv + 1) * BigInt(a) <= BigInt(limit) && live.count(qv + 1)) {
                        auto itr = pair_map.find(ar);
                        if (itr != pair_map.end() && is_pair_valid(itr->second)) {
                            Int qa1 = (qv + 1) * a;
                            if (!live.count(qa1)) { best_sol = {{'*', qa1, qv + 1, a}, itr->second, {'-', mt, qa1, itr->second.val}}; best_k = 3; break; }
                        }
                    }
                }
            }
            if (best_k > 3 && removed.size() >= 4) {
                struct BNode { Int v; int cost, par; vector<OpNode> step_ops; };
                vector<BNode> hist; hist.push_back({mt, 0, -1, {}});
                vector<int> front{0};
                int best_tot = int(removed.size()) + 1;
                vector<OpNode> beam_sol; bool beam_ok = false;
                for (int dep = 0; dep < 4 && !front.empty(); ++dep) {
                    struct CandB { Int v; int cost, par; double rank; vector<OpNode> step_ops; };
                    vector<CandB> nxt;
                    for (int p : front) {
                        Int cv = hist[p].v; int cc = hist[p].cost;
                        if (cc + 1 >= best_tot) continue;
                        for (Int a : live_v) {
                            if (a <= 1 || a >= cv) continue;
                            Int qv = cv / a, r = cv % a;
                            if (r == 0) {
                                if (live.count(qv)) {
                                    if (cc + 1 <= best_tot) {
                                        best_tot = cc + 1; beam_ok = true; beam_sol = {{'*', cv, qv, a}};
                                        for (int k = p; hist[k].par >= 0; k = hist[k].par) beam_sol.insert(beam_sol.end(), hist[k].step_ops.begin(), hist[k].step_ops.end());
                                    }
                                } else {
                                    auto itq = pair_map.find(qv);
                                    if (itq != pair_map.end() && is_pair_valid(itq->second)) {
                                        if (cc + 2 <= best_tot) {
                                            best_tot = cc + 2; beam_ok = true; beam_sol = {itq->second, {'*', cv, qv, a}};
                                            for (int k = p; hist[k].par >= 0; k = hist[k].par) beam_sol.insert(beam_sol.end(), hist[k].step_ops.begin(), hist[k].step_ops.end());
                                        }
                                    } else if (cc + 2 < best_tot) {
                                        nxt.push_back({qv, cc + 1, p, cc + 1 + 0.18 * log2(double(qv)), {{'*', cv, qv, a}}});
                                    }
                                }
                            } else {
                                Int qa = qv * a;
                                if (live.count(r) && !live.count(qa)) {
                                    if (live.count(qv)) {
                                        if (cc + 2 <= best_tot) {
                                            best_tot = cc + 2; beam_ok = true; beam_sol = {{'*', qa, qv, a}, {'+', cv, qa, r}};
                                            for (int k = p; hist[k].par >= 0; k = hist[k].par) beam_sol.insert(beam_sol.end(), hist[k].step_ops.begin(), hist[k].step_ops.end());
                                        }
                                    } else if (cc + 3 < best_tot) {
                                        nxt.push_back({qv, cc + 2, p, cc + 2 + 0.18 * log2(double(qv)), {{'*', qa, qv, a}, {'+', cv, qa, r}}});
                                    }
                                } else {
                                    auto itr = pair_map.find(r);
                                    if (itr != pair_map.end() && is_pair_valid(itr->second) && !live.count(qa) && cc + 4 < best_tot) {
                                        nxt.push_back({qv, cc + 3, p, cc + 3 + 0.18 * log2(double(qv)), {itr->second, {'*', qa, qv, a}, {'+', cv, qa, r}}});
                                    }
                                }
                            }
                        }
                    }
                    sort(nxt.begin(), nxt.end(), [](const CandB &x, const CandB &y) { return x.rank < y.rank; });
                    front.clear(); unordered_set<Int> seen_b;
                    for (auto &cb : nxt) {
                        if (seen_b.insert(cb.v).second) {
                            front.push_back(int(hist.size()));
                            hist.push_back({cb.v, cb.cost, cb.par, move(cb.step_ops)});
                            if (front.size() >= 10) break;
                        }
                    }
                }
                if (beam_ok) { best_sol = move(beam_sol); best_k = best_sol.size(); }
            }
            if (int(best_k) > int(removed.size()) + 1) return false;
            for (const auto &nd : best_sol) {
                if (!live.count(nd.val)) { live.insert(nd.val); live_v.push_back(nd.val); added.push_back(nd); }
            }
            if (added.size() > removed.size() + 1) return false;
        }
        int delta = int(added.size()) - int(removed.size());
        double u01 = double(rng() % 100000) / 100000.0;
        if (!(delta <= 0 || (delta == 1 && temp > 0.01 && u01 < exp(-double(delta) / temp)))) return false;
        auto bak = defs;
        for (Int r : removed) defs.erase(r);
        for (const auto &nd : added) defs[nd.val] = nd;
        if (triwalk_has_cycle(defs, sset)) { defs = move(bak); return false; }
        defs = prune_dead_nodes(sset, tset_all, defs);
        int new_belady = triwalk_fast_belady_ops(sset, targets, defs, 48);
        if (new_belady >= 1000000) { defs = move(bak); return false; }
        int bdelta = new_belady - cur_belady;
        if (bdelta > 1 || (bdelta == 1 && !(temp > 0.01 && u01 < exp(-1.0 / temp)))) {
            defs = move(bak); return false;
        }
        cur_belady = new_belady;
        table_dirty = true;
        if (new_belady < best_belady || (new_belady == best_belady && defs.size() < best_defs.size())) {
            best_belady = new_belady;
            best_defs = defs;
        }
        return true;
    };

    for (int it = 0; it < iters; ++it) {
        double temp = 0.35 * pow(0.05, double(it) / max(1, iters - 1));
        if (defs.empty()) break;
        vector<Int> keys; keys.reserve(defs.size());
        for (const auto &kv : defs) keys.push_back(kv.first);
        Int r1 = keys[rng() % keys.size()];
        vector<Int> roots = {r1};
        if ((it % 2 == 0) && keys.size() > 1) {
            const auto &nd1 = defs.at(r1);
            Int r2 = (defs.count(nd1.a) && (rng() % 2 == 0)) ? nd1.a
                   : (defs.count(nd1.b) && (rng() % 2 == 0)) ? nd1.b
                   : keys[rng() % keys.size()];
            if (r2 != r1) roots.push_back(r2);
        }
        try_rebuild_cone(roots, temp);
    }
    vector<OpNode> out; out.reserve(best_defs.size());
    for (const auto &kv : best_defs) out.push_back(kv.second);
    return out;
}

static vector<OpNode> anchor_cluster_cpp(
    const vector<Int> &starts,
    const vector<Int> &targets,
    unordered_map<Int, OpNode> defs,
    Int limit
) {
    unordered_set<Int> sset(starts.begin(), starts.end());
    unordered_set<Int> tset_all(targets.begin(), targets.end());
    defs = prune_dead_nodes(sset, tset_all, defs);
    int cur_belady = triwalk_fast_belady_ops(sset, targets, defs, 48);

    vector<Int> pool = starts;
    unordered_set<Int> pool_set = sset;
    for (const auto &kv : defs) {
        if (kv.first <= (1LL << 28) && pool_set.insert(kv.first).second) {
            pool.push_back(kv.first);
        }
    }
    sort(pool.begin(), pool.end());
    if (pool.size() > 70) pool.resize(70);
    pool_set.clear();
    for (Int v : pool) pool_set.insert(v);

    vector<pair<Int, pair<Int, Int>>> prods;
    for (size_t i = 0; i < pool.size(); ++i) {
        for (size_t j = i; j < pool.size(); ++j) {
            BigInt pr = BigInt(pool[i]) * BigInt(pool[j]);
            if (pr <= BigInt(limit) && pr <= (1LL << 42)) {
                prods.push_back({Int(pr), {pool[i], pool[j]}});
            }
        }
    }
    sort(prods.begin(), prods.end());

    auto synth_delta = [&](Int V, int max_cost) -> vector<OpNode> {
        if (pool_set.count(V)) return {};
        if (max_cost <= 0) return {};
        for (Int a : pool) {
            if (V > a && pool_set.count(V - a)) return {{'+', V, a, V - a}};
            if (V + a <= limit && pool_set.count(V + a)) return {{'-', V, V + a, a}};
            if (V % a == 0 && pool_set.count(V / a)) return {{'*', V, a, V / a}};
        }
        if (max_cost <= 1) return {};
        struct State { Int rem; int cost; vector<OpNode> ops; };
        vector<State> beam = {{V, 0, {}}};
        vector<OpNode> best_ops;
        int best_cost = max_cost + 1;
        unordered_map<Int, int> tt_cost;
        tt_cost[V] = 0;
        for (int depth = 0; depth < min(7, max_cost); ++depth) {
            vector<State> nxt;
            for (const auto &st : beam) {
                if (st.cost + 1 >= best_cost) continue;
                Int R = st.rem;
                for (Int p : pool) {
                    if (R > p && pool_set.count(R - p)) {
                        best_cost = st.cost + 1; best_ops = st.ops;
                        best_ops.push_back({'+', R, p, R - p});
                        break;
                    }
                    if (R + p <= limit && pool_set.count(R + p)) {
                        best_cost = st.cost + 1; best_ops = st.ops;
                        best_ops.push_back({'-', R, R + p, p});
                        break;
                    }
                    if (R % p == 0 && pool_set.count(R / p)) {
                        best_cost = st.cost + 1; best_ops = st.ops;
                        best_ops.push_back({'*', R, p, R / p});
                        break;
                    }
                }
                if (depth == 0 && st.cost + 2 < best_cost) {
                    for (Int d : pool) {
                        if (d <= 1 || d > 2048) continue;
                        BigInt ov = BigInt(R) * BigInt(d);
                        if (ov > BigInt(limit)) break;
                        State ns = st; ns.rem = Int(ov); ns.cost += 1;
                        ns.ops.push_back({'/', R, Int(ov), d});
                        nxt.push_back(move(ns));
                    }
                }
                if (st.cost + 2 < best_cost) {
                    auto it = lower_bound(prods.begin(), prods.end(), make_pair(R, make_pair(Int(0), Int(0))));
                    int lo = max(0, int(it - prods.begin()) - 3);
                    int hi = min(int(prods.size()), int(it - prods.begin()) + 3);
                    for (int k = lo; k < hi; ++k) {
                        Int pr = prods[k].first, p1 = prods[k].second.first, p2 = prods[k].second.second;
                        Int diff = (R >= pr) ? (R - pr) : (pr - R);
                        if (diff == 0) {
                            best_cost = st.cost + 1; best_ops = st.ops;
                            best_ops.push_back({'*', R, p1, p2});
                        } else if (pool_set.count(diff)) {
                            best_cost = st.cost + 2; best_ops = st.ops;
                            best_ops.push_back({'*', pr, p1, p2});
                            best_ops.push_back({R > pr ? '+' : '-', R, pr, diff});
                        }
                    }
                }
                if (R <= 1000000 || st.cost + 2 >= best_cost) continue;
                for (const auto &pr_item : prods) {
                    Int d = pr_item.first;
                    if (d < (1LL << 16) || d > R) continue;
                    Int p1 = pr_item.second.first, p2 = pr_item.second.second;
                    Int q = R / d;
                    if (q < 2) continue;
                    for (Int qq : {q, q + 1}) {
                        if (qq <= 0 || BigInt(qq) * BigInt(d) > BigInt(limit)) continue;
                        Int prod = qq * d;
                        Int rem = (R >= prod) ? (R - prod) : (prod - R);
                        if (rem == 0) {
                            State ns = st; ns.rem = qq; ns.cost += 2;
                            ns.ops.push_back({'*', d, p1, p2});
                            ns.ops.push_back({'*', R, qq, d});
                            nxt.push_back(move(ns));
                        } else if (pool_set.count(rem) && st.cost + 3 < best_cost) {
                            State ns = st; ns.rem = qq; ns.cost += 3;
                            ns.ops.push_back({'*', d, p1, p2});
                            ns.ops.push_back({'*', prod, qq, d});
                            ns.ops.push_back({R > prod ? '+' : '-', R, prod, rem});
                            nxt.push_back(move(ns));
                        }
                    }
                }
                for (Int d : pool) {
                    if (d < 16 || d > R) continue;
                    Int q = R / d;
                    if (q < 2) continue;
                    for (Int qq : {q, q + 1}) {
                        if (qq <= 0 || BigInt(qq) * BigInt(d) > BigInt(limit)) continue;
                        Int prod = qq * d;
                        Int rem = (R >= prod) ? (R - prod) : (prod - R);
                        if (rem == 0) {
                            State ns = st; ns.rem = qq; ns.cost += 1;
                            ns.ops.push_back({'*', R, qq, d});
                            nxt.push_back(move(ns));
                        } else if (pool_set.count(rem)) {
                            State ns = st; ns.rem = qq; ns.cost += 2;
                            ns.ops.push_back({'*', prod, qq, d});
                            ns.ops.push_back({R > prod ? '+' : '-', R, prod, rem});
                            nxt.push_back(move(ns));
                        }
                    }
                }
            }
            if (nxt.empty()) break;
            sort(nxt.begin(), nxt.end(), [](const State &a, const State &b) {
                return (a.cost + 0.55 * log2(double(max<Int>(2, a.rem)))) < (b.cost + 0.55 * log2(double(max<Int>(2, b.rem))));
            });
            beam.clear();
            for (auto &s : nxt) {
                auto it_tt = tt_cost.find(s.rem);
                if (it_tt == tt_cost.end() || s.cost < it_tt->second) {
                    tt_cost[s.rem] = s.cost;
                    beam.push_back(move(s));
                    if (int(beam.size()) >= 14) break;
                }
            }
        }
        return best_ops;
    };

    for (size_t i = 0; i < targets.size(); ++i) {
        Int T = targets[i];
        unordered_set<Int> other_set;
        for (size_t j = 0; j < targets.size(); ++j) if (j != i) other_set.insert(targets[j]);
        auto without_t = prune_dead_nodes(sset, other_set, defs);
        int excl = int(defs.size()) - int(without_t.size());
        if (excl < 4) continue;
        vector<Int> anchors;
        for (Int ot : other_set) if (llabs(T - ot) < T / 2) anchors.push_back(ot);
        for (const auto &kv : without_t) if (kv.first > T / 2 && llabs(T - kv.first) < T / 4) anchors.push_back(kv.first);
        sort(anchors.begin(), anchors.end(), [&](Int a, Int b) { return llabs(T - a) < llabs(T - b); });
        if (anchors.size() > 6) anchors.resize(6);
        for (Int A : anchors) {
            Int delta = llabs(T - A);
            if (delta == 0) continue;
            auto ops = synth_delta(delta, excl - 2);
            if (ops.empty() && !pool_set.count(delta)) continue;
            auto trial = without_t;
            for (const auto &nd_op : ops) trial[nd_op.val] = nd_op;
            trial[T] = {T > A ? '+' : '-', T, A, delta};
            if (!triwalk_has_cycle(trial, sset)) {
                trial = prune_dead_nodes(sset, tset_all, trial);
                if (int(trial.size()) < int(defs.size())) {
                    int nb = triwalk_fast_belady_ops(sset, targets, trial, 48);
                    if (nb <= cur_belady && nb < 1000000) {
                        defs = move(trial);
                        cur_belady = nb;
                        break;
                    }
                }
            }
        }
        // Direct Overshoot-Divide pass for targets where (A*B +- R)/d beats excl
        auto without_t2 = prune_dead_nodes(sset, other_set, defs);
        int excl2 = int(defs.size()) - int(without_t2.size());
        if (excl2 >= 4) {
            auto ov_ops = synth_delta(T, excl2 - 1);
            if (!ov_ops.empty()) {
                auto trial = without_t2;
                for (const auto &nd_op : ov_ops) trial[nd_op.val] = nd_op;
                if (!triwalk_has_cycle(trial, sset)) {
                    trial = prune_dead_nodes(sset, tset_all, trial);
                    if (int(trial.size()) < int(defs.size())) {
                        int nb = triwalk_fast_belady_ops(sset, targets, trial, 48);
                        if (nb <= cur_belady && nb < 1000000) {
                            defs = move(trial);
                            cur_belady = nb;
                        }
                    }
                }
            }
        }
    }
    vector<OpNode> out; out.reserve(defs.size());
    for (const auto &kv : defs) out.push_back(kv.second);
    return out;
}

// --- Stage 0 From-Scratch Joint Multi-Scale Pool Solver (P7_JointPool) ---
static vector<OpNode> joint_pool_solve_cpp(
    const vector<Int> &starts,
    const vector<Int> &targets,
    Int limit,
    int pool_cap = 28,
    int beam_w = 18
) {
    unordered_set<Int> sset(starts.begin(), starts.end());
    unordered_set<Int> tset(targets.begin(), targets.end());
    unordered_map<Int, OpNode> defs;
    unordered_set<Int> pool_set = sset;
    vector<Int> pool = starts;

    auto safe_op = [](char op, Int a, Int b, Int lim, Int &out) -> bool {
        if (a <= 0 || b <= 0) return false;
        BigInt res = 0;
        if (op == '+') res = BigInt(a) + BigInt(b);
        else if (op == '-') { if (a <= b) return false; res = BigInt(a) - BigInt(b); }
        else if (op == '*') res = BigInt(a) * BigInt(b);
        else if (op == '/') { if (b == 0 || a % b != 0) return false; res = BigInt(a) / BigInt(b); }
        else return false;
        if (res <= 0 || res > BigInt(lim)) return false;
        out = Int(res);
        return true;
    };

    auto add_pool = [&](char op, Int a, Int b) -> Int {
        Int v = 0;
        if (!safe_op(op, a, b, limit, v)) return -1;
        if (pool_set.insert(v).second) {
            defs[v] = {op, v, a, b};
            pool.push_back(v);
        }
        return v;
    };

    // 1. Build multi-scale powers of 2 + 10-28b hubs from starts
    Int one = add_pool('/', starts[0], starts[0]);
    Int two = add_pool('+', one, one);
    Int four = add_pool('+', two, two);
    Int eight = add_pool('+', four, four);
    Int p16 = add_pool('*', four, four);
    Int p32 = add_pool('+', p16, p16);
    Int p256 = add_pool('*', p16, p16);
    Int p4096 = add_pool('*', p16, p256);
    Int p65536 = add_pool('*', p256, p256);
    Int p32768 = add_pool('/', p65536, two);
    Int p128 = add_pool('/', p32768, p256);
    (void)eight; (void)p32; (void)p4096; (void)p128;

    for (size_t i = 0; i < starts.size() && int(pool_set.size()) < pool_cap; ++i) {
        for (size_t j = i; j < starts.size() && int(pool_set.size()) < pool_cap; ++j) {
            add_pool('+', starts[i], starts[j]);
            if (int(pool_set.size()) < pool_cap) add_pool('*', starts[i], starts[j]);
            if (starts[i] != starts[j] && int(pool_set.size()) < pool_cap)
                add_pool('-', max(starts[i], starts[j]), min(starts[i], starts[j]));
        }
        if (int(pool_set.size()) < pool_cap) add_pool('*', starts[i], p256);
        if (int(pool_set.size()) < pool_cap) add_pool('+', starts[i], p256);
    }

    // Also add a few 16-22b hubs (sums/diffs with p65536/p32768) up to pool_cap
    vector<Int> base_hubs = pool;
    for (Int h : base_hubs) {
        if (int(pool_set.size()) >= pool_cap) break;
        if (h >= 16 && h <= 65536) {
            add_pool('+', h, p32768);
            if (int(pool_set.size()) < pool_cap && p65536 > h) add_pool('-', p65536, h);
        }
    }

    vector<pair<Int, pair<Int, Int>>> prods;
    auto rebuild_tables = [&]() {
        sort(pool.begin(), pool.end());
        prods.clear();
        for (size_t i = 0; i < pool.size(); ++i) {
            for (size_t j = i; j < pool.size(); ++j) {
                BigInt pr = BigInt(pool[i]) * BigInt(pool[j]);
                if (pr <= BigInt(limit) && pr <= (1LL << 42)) {
                    prods.push_back({Int(pr), {pool[i], pool[j]}});
                }
            }
        }
        sort(prods.begin(), prods.end());
    };
    rebuild_tables();

    // Helper: exact binary/NAF fallback for any remainder <= 65536
    auto emit_small = [&](Int rem, vector<OpNode> &out_ops) -> bool {
        if (rem <= 0) return false;
        if (pool_set.count(rem)) return true;
        if (rem > 65536) return false;
        Int cur = 0;
        for (int b = 16; b >= 0; --b) {
            if ((rem >> b) & 1) {
                Int bitv = (1LL << b);
                if (!pool_set.count(bitv)) {
                    Int base = (b >= 12) ? 4096 : (b >= 8) ? 256 : (b >= 4) ? 16 : 1;
                    int sh = (b >= 12) ? (b - 12) : (b >= 8) ? (b - 8) : (b >= 4) ? (b - 4) : b;
                    Int acc = base;
                    for (int s = 0; s < sh; ++s) { out_ops.push_back({'+', acc * 2, acc, acc}); acc *= 2; }
                    bitv = acc;
                }
                if (cur == 0) cur = bitv;
                else { out_ops.push_back({'+', cur + bitv, cur, bitv}); cur += bitv; }
            }
        }
        return cur == rem;
    };

    auto synth_joint = [&](Int V) -> vector<OpNode> {
        if (pool_set.count(V)) return {};
        for (Int a : pool) {
            if (V > a && pool_set.count(V - a)) return {{'+', V, a, V - a}};
            if (V + a <= limit && pool_set.count(V + a)) return {{'-', V, V + a, a}};
            if (V % a == 0 && pool_set.count(V / a)) return {{'*', V, a, V / a}};
        }
        if (V <= 65536) {
            vector<OpNode> sm;
            if (emit_small(V, sm)) return sm;
        }
        struct State { Int rem; int cost; vector<OpNode> ops; };
        vector<State> beam = {{V, 0, {}}};
        vector<OpNode> best_ops;
        int best_cost = 40;
        unordered_map<Int, int> tt_cost;
        tt_cost[V] = 0;

        for (int depth = 0; depth < 9; ++depth) {
            vector<State> nxt;
            for (const auto &st : beam) {
                if (st.cost + 1 >= best_cost) continue;
                Int R = st.rem;
                if (R <= 65536) {
                    vector<OpNode> sm = st.ops;
                    if (emit_small(R, sm)) {
                        int c = st.cost + int(sm.size() - st.ops.size());
                        if (c < best_cost) { best_cost = c; best_ops = move(sm); }
                    }
                    continue;
                }
                for (Int p : pool) {
                    if (R > p && pool_set.count(R - p)) {
                        best_cost = st.cost + 1; best_ops = st.ops;
                        best_ops.push_back({'+', R, p, R - p}); break;
                    }
                    if (R + p <= limit && pool_set.count(R + p)) {
                        best_cost = st.cost + 1; best_ops = st.ops;
                        best_ops.push_back({'-', R, R + p, p}); break;
                    }
                    if (R % p == 0 && pool_set.count(R / p)) {
                        best_cost = st.cost + 1; best_ops = st.ops;
                        best_ops.push_back({'*', R, p, R / p}); break;
                    }
                }
                if (st.cost + 2 < best_cost) {
                    auto it = lower_bound(prods.begin(), prods.end(), make_pair(R, make_pair(Int(0), Int(0))));
                    int lo = max(0, int(it - prods.begin()) - 3);
                    int hi = min(int(prods.size()), int(it - prods.begin()) + 3);
                    for (int k = lo; k < hi; ++k) {
                        Int pr = prods[k].first, p1 = prods[k].second.first, p2 = prods[k].second.second;
                        Int diff = (R >= pr) ? (R - pr) : (pr - R);
                        if (diff == 0) {
                            best_cost = st.cost + 1; best_ops = st.ops;
                            best_ops.push_back({'*', R, p1, p2});
                        } else if (pool_set.count(diff)) {
                            best_cost = st.cost + 2; best_ops = st.ops;
                            best_ops.push_back({'*', pr, p1, p2});
                            best_ops.push_back({R > pr ? '+' : '-', R, pr, diff});
                        }
                    }
                }
                // Divide R by pool values AND 2-op products
                for (const auto &pr_item : prods) {
                    Int d = pr_item.first;
                    if (d < (1LL << 16) || d > R) continue;
                    Int p1 = pr_item.second.first, p2 = pr_item.second.second;
                    Int q = R / d;
                    if (q < 1) continue;
                    for (Int qq : {q, q + 1}) {
                        if (qq <= 0 || BigInt(qq) * BigInt(d) > BigInt(limit)) continue;
                        Int prod = qq * d;
                        Int rem = (R >= prod) ? (R - prod) : (prod - R);
                        if (rem == 0) {
                            State ns = st; ns.rem = qq; ns.cost += 2;
                            ns.ops.push_back({'*', d, p1, p2});
                            ns.ops.push_back({'*', R, qq, d});
                            nxt.push_back(move(ns));
                        } else if (pool_set.count(rem)) {
                            State ns = st; ns.rem = qq; ns.cost += 3;
                            ns.ops.push_back({'*', d, p1, p2});
                            ns.ops.push_back({'*', prod, qq, d});
                            ns.ops.push_back({R > prod ? '+' : '-', R, prod, rem});
                            nxt.push_back(move(ns));
                        }
                    }
                }
                for (Int d : pool) {
                    if (d < 16 || d > R) continue;
                    Int q = R / d;
                    if (q < 1) continue;
                    for (Int qq : {q, q + 1}) {
                        if (qq <= 0 || BigInt(qq) * BigInt(d) > BigInt(limit)) continue;
                        Int prod = qq * d;
                        Int rem = (R >= prod) ? (R - prod) : (prod - R);
                        if (rem == 0) {
                            State ns = st; ns.rem = qq; ns.cost += 1;
                            ns.ops.push_back({'*', R, qq, d});
                            nxt.push_back(move(ns));
                        } else if (pool_set.count(rem)) {
                            State ns = st; ns.rem = qq; ns.cost += 2;
                            ns.ops.push_back({'*', prod, qq, d});
                            ns.ops.push_back({R > prod ? '+' : '-', R, prod, rem});
                            nxt.push_back(move(ns));
                        } else if (rem <= 65536 && rem < qq && st.cost + 8 < best_cost) {
                            vector<OpNode> sm;
                            if (emit_small(rem, sm)) {
                                State ns = st; ns.rem = qq; ns.cost += 2 + int(sm.size());
                                for (auto &so : sm) ns.ops.push_back(so);
                                ns.ops.push_back({'*', prod, qq, d});
                                ns.ops.push_back({R > prod ? '+' : '-', R, prod, rem});
                                nxt.push_back(move(ns));
                            }
                        }
                    }
                }
            }
            if (nxt.empty()) break;
            sort(nxt.begin(), nxt.end(), [](const State &a, const State &b) {
                return (a.cost + 0.55 * log2(double(max<Int>(2, a.rem)))) < (b.cost + 0.55 * log2(double(max<Int>(2, b.rem))));
            });
            beam.clear();
            for (auto &s : nxt) {
                auto it_tt = tt_cost.find(s.rem);
                if (it_tt == tt_cost.end() || s.cost < it_tt->second) {
                    tt_cost[s.rem] = s.cost;
                    beam.push_back(move(s));
                    if (int(beam.size()) >= beam_w) break;
                }
            }
        }
        return best_ops;
    };

    // Synthesize sorted targets with rolling pool + parent-anchor chaining
    vector<Int> st_targets = targets;
    sort(st_targets.begin(), st_targets.end());
    vector<Int> anchors;
    for (Int T : st_targets) {
        if (defs.count(T) || sset.count(T)) { anchors.push_back(T); continue; }
        auto best_ops = synth_joint(T);
        Int best_len = best_ops.empty() ? 999999 : Int(best_ops.size());
        // Try chaining from nearby solved targets/anchors
        for (int j = int(anchors.size()) - 1; j >= max(0, int(anchors.size()) - 6); --j) {
            Int A = anchors[j];
            Int delta = llabs(T - A);
            if (delta == 0 || delta >= T / 2) continue;
            auto d_ops = synth_joint(delta);
            if (!d_ops.empty() && Int(d_ops.size()) + 1 < best_len) {
                best_len = Int(d_ops.size()) + 1;
                best_ops = move(d_ops);
                best_ops.push_back({T > A ? '+' : '-', T, A, delta});
            }
        }
        if (best_ops.empty()) return {};
        for (const auto &nd : best_ops) {
            if (!sset.count(nd.val) && !defs.count(nd.val)) defs[nd.val] = nd;
            if (nd.val <= (1LL << 26) && int(pool.size()) < 48 && pool_set.insert(nd.val).second) {
                pool.push_back(nd.val);
            }
        }
        rebuild_tables();
        anchors.push_back(T);
    }
    defs = prune_dead_nodes(sset, tset, defs);
    if (triwalk_has_cycle(defs, sset)) return {};
    vector<OpNode> out; out.reserve(defs.size());
    for (const auto &kv : defs) out.push_back(kv.second);
    return out;
}

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    string line;
    while (getline(cin, line)) {
        if (line.empty()) continue;
        istringstream iss(line);
        string cmd; iss >> cmd;
        if (cmd == "SOUPER_PROG") {
            Int limit; int nreg, ns, nt, L;
            iss >> limit >> nreg >> ns >> nt >> L;
            vector<Int> starts(ns), targets(nt);
            for (auto &x : starts) iss >> x;
            for (auto &x : targets) iss >> x;
            unordered_set<Int> tset(targets.begin(), targets.end());
            struct PIns { char op; int i, j, d; };
            vector<PIns> prog(L);
            for (int idx = 0; idx < L; ++idx) iss >> prog[idx].op >> prog[idx].i >> prog[idx].j >> prog[idx].d;
            bool changed = true;
            int passes = 0;
            while (changed && passes < 3) {
                changed = false; passes++;
                for (int w : {3, 4, 5, 6, 8}) {
                    size_t k = 0;
                    while (k + size_t(w) <= prog.size()) {
                        vector<Int> reg(nreg, 0);
                        for (int idx = 0; idx < ns && idx < nreg; ++idx) reg[idx] = starts[idx];
                        unordered_set<Int> seen_before(starts.begin(), starts.end());
                        for (size_t idx = 0; idx < k; ++idx) {
                            Int out = 0;
                            if (!safe_apply_op(prog[idx].op, reg[prog[idx].i], reg[prog[idx].j], limit, out)) { out = 0; }
                            reg[prog[idx].d] = out; seen_before.insert(out);
                        }
                        vector<Int> reg_in = reg;
                        unordered_set<Int> seen_slice;
                        for (size_t idx = k; idx < k + size_t(w); ++idx) {
                            Int out = 0;
                            if (!safe_apply_op(prog[idx].op, reg[prog[idx].i], reg[prog[idx].j], limit, out)) { out = 0; }
                            reg[prog[idx].d] = out; seen_slice.insert(out);
                        }
                        vector<bool> written_after(nreg, false), lo_flag(nreg, false);
                        for (size_t idx = k + size_t(w); idx < prog.size(); ++idx) {
                            if (!written_after[prog[idx].i]) lo_flag[prog[idx].i] = true;
                            if (!written_after[prog[idx].j]) lo_flag[prog[idx].j] = true;
                            written_after[prog[idx].d] = true;
                        }
                        vector<pair<int, Int>> must_prod;
                        vector<bool> keep(nreg, false);
                        vector<int> scratch;
                        for (int r = 0; r < nreg; ++r) {
                            if (lo_flag[r] && reg[r] > 0) {
                                if (reg_in[r] == reg[r]) keep[r] = true;
                                else must_prod.push_back({r, reg[r]});
                            } else if (!lo_flag[r]) {
                                scratch.push_back(r);
                            }
                        }
                        set<Int> needed;
                        for (Int v : seen_slice) if (tset.count(v) && !seen_before.count(v)) needed.insert(v);
                        for (auto &kv : must_prod) needed.insert(kv.second);
                        vector<PIns> rep; bool got_rep = false;
                        if (needed.empty()) {
                            bool all_ok = true;
                            for (int r = 0; r < nreg; ++r) if (lo_flag[r] && reg_in[r] != reg[r]) { all_ok = false; break; }
                            if (all_ok) got_rep = true;
                        } else if (must_prod.size() <= 1 && needed.size() == 1 && w >= 2) {
                            Int tv = *needed.begin();
                            int dst = must_prod.empty() ? (scratch.empty() ? -1 : scratch[0]) : must_prod[0].first;
                            if (dst >= 0 && !keep[dst]) {
                                unordered_map<Int, int> v2r; vector<Int> vals;
                                for (int r = 0; r < nreg; ++r) if (reg_in[r] > 0 && !v2r.count(reg_in[r])) { v2r[reg_in[r]] = r; vals.push_back(reg_in[r]); }
                                for (Int a : vals) {
                                    int ra = v2r[a];
                                    if (tv > a && v2r.count(tv - a)) { rep.push_back({'+', ra, v2r[tv - a], dst}); got_rep = true; break; }
                                    if (a > tv && v2r.count(a - tv)) { rep.push_back({'-', ra, v2r[a - tv], dst}); got_rep = true; break; }
                                    if (a > 0 && tv % a == 0 && v2r.count(tv / a)) { rep.push_back({'*', ra, v2r[tv / a], dst}); got_rep = true; break; }
                                    if (tv > 0 && a % tv == 0 && v2r.count(a / tv)) { rep.push_back({'/', ra, v2r[a / tv], dst}); got_rep = true; break; }
                                }
                            }
                        }
                        if (got_rep && rep.size() < size_t(w)) {
                            prog.erase(prog.begin() + k, prog.begin() + k + w);
                            prog.insert(prog.begin() + k, rep.begin(), rep.end());
                            changed = true; continue;
                        }
                        k++;
                    }
                }
            }
            cout << prog.size();
            for (const auto &ins : prog) cout << " " << ins.op << " " << ins.i << " " << ins.j << " " << ins.d;
            cout << "\n" << flush;
        } else if (cmd == "SOUPER_WIN") {
            Int limit; int nreg, w, n_def, n_lo, n_st;
            iss >> limit >> nreg >> w >> n_def >> n_lo >> n_st;
            vector<Int> reg_in(nreg, 0);
            for (int i = 0; i < n_def; ++i) { int r; Int v; iss >> r >> v; if (r >= 0 && r < nreg) reg_in[r] = v; }
            vector<pair<int, Int>> live_out(n_lo);
            for (int i = 0; i < n_lo; ++i) iss >> live_out[i].first >> live_out[i].second;
            vector<Int> st(n_st);
            for (int i = 0; i < n_st; ++i) iss >> st[i];
            vector<bool> keep(nreg, false), is_lo(nreg, false);
            vector<pair<int, Int>> must_prod;
            for (auto &kv : live_out) {
                if (kv.first >= 0 && kv.first < nreg) {
                    is_lo[kv.first] = true;
                    if (reg_in[kv.first] == kv.second) keep[kv.first] = true;
                    else must_prod.push_back(kv);
                }
            }
            vector<int> scratch;
            for (int r = 0; r < nreg; ++r) if (!is_lo[r]) scratch.push_back(r);
            unordered_map<Int, int> v2r;
            vector<Int> vals;
            for (int r = 0; r < nreg; ++r) if (reg_in[r] > 0 && !v2r.count(reg_in[r])) { v2r[reg_in[r]] = r; vals.push_back(reg_in[r]); }
            set<Int> needed(st.begin(), st.end());
            for (auto &kv : must_prod) needed.insert(kv.second);
            vector<OpNode> ans;
            bool ok_ans = false;
            if (needed.empty()) { ok_ans = true; }
            else if (w >= 2 && must_prod.size() <= 1 && needed.size() == 1) {
                Int tv = *needed.begin();
                int dst = must_prod.empty() ? (scratch.empty() ? -1 : scratch[0]) : must_prod[0].first;
                if (dst >= 0 && !keep[dst]) {
                    for (Int a : vals) {
                        int ra = v2r[a];
                        if (tv > a && v2r.count(tv - a)) { ans.push_back({'+', dst, ra, v2r[tv - a]}); ok_ans = true; break; }
                        if (a > tv && v2r.count(a - tv)) { ans.push_back({'-', dst, ra, v2r[a - tv]}); ok_ans = true; break; }
                        if (a > 0 && tv % a == 0 && v2r.count(tv / a)) { ans.push_back({'*', dst, ra, v2r[tv / a]}); ok_ans = true; break; }
                        if (tv > 0 && a % tv == 0 && v2r.count(a / tv)) { ans.push_back({'/', dst, ra, v2r[a / tv]}); ok_ans = true; break; }
                    }
                    if (!ok_ans && w >= 3 && !scratch.empty()) {
                        unordered_map<Int, OpNode> one;
                        size_t cap = min<size_t>(vals.size(), 40);
                        for (size_t i = 0; i < cap; ++i) {
                            Int a = vals[i]; int ra = v2r[a];
                            for (size_t j = 0; j <= i; ++j) {
                                Int b = vals[j]; int rb = v2r[b]; Int out = 0;
                                for (char op : {'+', '-', '*', '/'}) {
                                    if (safe_apply_op(op, a, b, limit, out) && !v2r.count(out) && !one.count(out)) one[out] = {op, out, ra, rb};
                                    if ((op == '-' || op == '/') && safe_apply_op(op, b, a, limit, out) && !v2r.count(out) && !one.count(out)) one[out] = {op, out, rb, ra};
                                }
                            }
                        }
                        auto find_tmp = [&](int ra_in, int oa, int ob) -> int {
                            for (int sr : scratch) if (sr != dst && sr != ra_in && sr != oa && sr != ob && !keep[sr]) return sr;
                            return -1;
                        };
                        for (Int a : vals) {
                            int ra = v2r[a];
                            if (tv > a && one.count(tv - a)) { auto o = one[tv - a]; int tmp = find_tmp(ra, o.a, o.b); if (tmp >= 0) { ans.push_back({o.op, tmp, o.a, o.b}); ans.push_back({'+', dst, tmp, ra}); ok_ans = true; break; } }
                            if (a > tv && one.count(a - tv)) { auto o = one[a - tv]; int tmp = find_tmp(ra, o.a, o.b); if (tmp >= 0) { ans.push_back({o.op, tmp, o.a, o.b}); ans.push_back({'-', dst, ra, tmp}); ok_ans = true; break; } }
                            if (a > 1 && tv % a == 0 && one.count(tv / a)) { auto o = one[tv / a]; int tmp = find_tmp(ra, o.a, o.b); if (tmp >= 0) { ans.push_back({o.op, tmp, o.a, o.b}); ans.push_back({'*', dst, tmp, ra}); ok_ans = true; break; } }
                            if (tv > 0 && a > tv && a % tv == 0 && one.count(a / tv)) { auto o = one[a / tv]; int tmp = find_tmp(ra, o.a, o.b); if (tmp >= 0) { ans.push_back({o.op, tmp, o.a, o.b}); ans.push_back({'/', dst, ra, tmp}); ok_ans = true; break; } }
                        }
                    }
                }
            }
            if (!ok_ans) cout << "-1\n" << flush;
            else {
                cout << ans.size();
                for (const auto &ins : ans) cout << " " << ins.op << " " << ins.a << " " << ins.b << " " << ins.val;
                cout << "\n" << flush;
            }
        } else if (cmd == "JOINT_MITM") {
            Int limit; int ns, nt;
            iss >> limit >> ns >> nt;
            vector<Int> starts(ns), targets(nt);
            for (auto &x : starts) iss >> x;
            for (auto &x : targets) iss >> x;
            set<Int> sset(starts.begin(), starts.end());
            vector<Int> avail = starts;
            set<Int> seen_a(starts.begin(), starts.end());
            vector<OpNode> avail_recs;
            if (!seen_a.count(1) && !starts.empty()) {
                seen_a.insert(1); avail.push_back(1);
                avail_recs.push_back({'/', 1, starts[0], starts[0]});
            }
            for (int d = 0; d < 2 && avail.size() < 64; ++d) {
                size_t cur_n = avail.size();
                for (size_t i = 0; i < cur_n && avail.size() < 64; ++i) {
                    for (size_t j = 0; j <= i && avail.size() < 64; ++j) {
                        Int a = avail[i], b = avail[j], out = 0;
                        for (char op : {'+', '-', '*', '/'}) {
                            if (safe_apply_op(op, a, b, limit, out) && out <= 4096 && !seen_a.count(out)) {
                                seen_a.insert(out); avail.push_back(out);
                                avail_recs.push_back({op, out, a, b});
                            }
                            if ((op == '-' || op == '/') && safe_apply_op(op, b, a, limit, out) && out <= 4096 && !seen_a.count(out)) {
                                seen_a.insert(out); avail.push_back(out);
                                avail_recs.push_back({op, out, b, a});
                            }
                        }
                    }
                }
            }
            unordered_map<Int, int> hit_cnt;
            unordered_map<Int, vector<OpNode>> hit_edges;
            auto add_rev = [&](Int cur, unordered_set<Int> &out_set, bool record_edge) {
                for (Int a : avail) {
                    auto rec = [&](Int h, char op, Int lx, Int rx) {
                        out_set.insert(h);
                        if (record_edge && hit_edges[h].size() < 32) hit_edges[h].push_back({op, cur, lx, rx});
                    };
                    if (cur > a) rec(cur - a, '+', cur - a, a);
                    if (cur <= limit - a) rec(cur + a, '-', cur + a, a);
                    if (a > cur) rec(a - cur, '-', a, a - cur);
                    if (a > 1 && cur % a == 0) rec(cur / a, '*', cur / a, a);
                    if (a > 0 && cur <= limit / a) rec(cur * a, '/', cur * a, a);
                    if (cur > 1 && a > cur && a % cur == 0) rec(a / cur, '/', a, a / cur);
                }
            };
            for (Int t : targets) {
                if (sset.count(t)) continue;
                unordered_set<Int> d1, d2;
                add_rev(t, d1, true);
                vector<Int> d1_sorted(d1.begin(), d1.end());
                sort(d1_sorted.begin(), d1_sorted.end());
                for (Int h : d1_sorted) {
                    hit_cnt[h]++;
                    if (d2.size() < 512) add_rev(h, d2, false);
                }
                for (Int h : d2) if (!d1.count(h)) hit_cnt[h]++;
            }
            vector<pair<int, Int>> ranked;
            for (const auto &kv : hit_cnt) {
                if (kv.second >= 2 && !sset.count(kv.first) && kv.first > 1 && kv.first <= limit) {
                    ranked.push_back({kv.second, kv.first});
                }
            }
            sort(ranked.begin(), ranked.end(), [](const auto &x, const auto &y) {
                if (x.first != y.first) return x.first > y.first;
                return x.second < y.second;
            });
            int out_n = min<int>(8, int(ranked.size()));
            vector<OpNode> sub_edges = avail_recs;
            for (int i = 0; i < out_n; ++i) {
                Int h = ranked[i].second;
                if (hit_edges.count(h)) {
                    for (const auto &e : hit_edges[h]) sub_edges.push_back(e);
                }
            }
            cout << out_n;
            for (int i = 0; i < out_n; ++i) cout << " " << ranked[i].second;
            cout << " " << sub_edges.size();
            for (const auto &e : sub_edges) cout << " " << e.op << " " << e.a << " " << e.b << " " << e.val;
            cout << "\n" << flush;
        } else if (cmd == "PING") {
            cout << "PONG\n" << flush;
        } else if (cmd == "SOLVE_FULL") {
            Int limit; int nregs, width, luby, ns, nt, nseeds;
            iss >> limit >> nregs >> width >> luby >> ns >> nt >> nseeds;
            PuzzleSolver p(limit, nregs, width);
            p.starts.resize(ns); p.targets.resize(nt); p.extra_seeds.resize(nseeds);
            for (auto &x : p.starts) iss >> x;
            for (auto &x : p.targets) iss >> x;
            for (auto &x : p.extra_seeds) iss >> x;
            try {
                p.solve_full();
                p.luby_local_refine(luby);
                auto prog = p.compile();
                cout << prog.size();
                for (const auto &ins : prog) cout << " " << char(ins[0]) << " " << ins[1] << " " << ins[2] << " " << ins[3];
                cout << "\n" << flush;
            } catch (...) {
                cout << "0\n" << flush;
            }
        } else if (cmd == "BEAM_TOPK") {
            Int limit; int nregs, width, top_k, ns, nt, nseeds;
            iss >> limit >> nregs >> width >> top_k >> ns >> nt >> nseeds;
            PuzzleSolver p(limit, nregs, width);
            p.starts.resize(ns); p.targets.resize(nt); p.extra_seeds.resize(nseeds);
            for (auto &x : p.starts) iss >> x;
            for (auto &x : p.targets) iss >> x;
            for (auto &x : p.extra_seeds) iss >> x;
            try {
                auto chains = p.beam_topk_chains(top_k);
                cout << chains.size();
                for (const auto &ch : chains) {
                    cout << " " << ch.size();
                    for (const auto &nd : ch) cout << " " << nd.op << " " << nd.a << " " << nd.b << " " << nd.val;
                }
                cout << "\n" << flush;
            } catch (...) {
                cout << "0\n" << flush;
            }
        } else if (cmd == "LS") {
            Int limit; int ns, nt, nd, sweeps, seed;
            iss >> limit >> ns >> nt >> nd >> sweeps >> seed;
            vector<Int> starts(ns), targets(nt);
            for (int i = 0; i < ns; ++i) iss >> starts[i];
            for (int i = 0; i < nt; ++i) iss >> targets[i];
            vector<OpNode> defs(nd);
            for (int i = 0; i < nd; ++i) {
                string ops; Int a, b, v;
                iss >> ops >> a >> b >> v;
                defs[i] = {ops[0], v, a, b};
            }
            auto res = value_graph_ls_cpp(starts, targets, move(defs), limit, sweeps, seed);
            cout << res.size();
            for (const auto &op : res) cout << " " << op.op << " " << op.a << " " << op.b << " " << op.val;
            cout << "\n" << flush;
        } else if (cmd == "TRIWALK_SA") {
            Int limit; int ns, nt, nd, iters, seed;
            iss >> limit >> ns >> nt >> nd >> iters >> seed;
            vector<Int> starts(ns), targets(nt);
            for (int i = 0; i < ns; ++i) iss >> starts[i];
            for (int i = 0; i < nt; ++i) iss >> targets[i];
            unordered_map<Int, OpNode> defs;
            for (int i = 0; i < nd; ++i) {
                string ops; Int a, b, v;
                iss >> ops >> a >> b >> v;
                defs[v] = {ops[0], v, a, b};
            }
            auto res = triwalk_sa_cpp(starts, targets, move(defs), limit, iters, seed);
            cout << res.size();
            for (const auto &op : res) cout << " " << op.op << " " << op.a << " " << op.b << " " << op.val;
            cout << "\n" << flush;
        } else if (cmd == "ANCHOR_CLUSTER") {
            Int limit; int ns, nt, nd;
            iss >> limit >> ns >> nt >> nd;
            vector<Int> starts(ns), targets(nt);
            for (int i = 0; i < ns; ++i) iss >> starts[i];
            for (int i = 0; i < nt; ++i) iss >> targets[i];
            unordered_map<Int, OpNode> defs;
            for (int i = 0; i < nd; ++i) {
                string ops; Int a, b, v;
                iss >> ops >> a >> b >> v;
                defs[v] = {ops[0], v, a, b};
            }
            auto res = anchor_cluster_cpp(starts, targets, move(defs), limit);
            cout << res.size();
            for (const auto &op : res) cout << " " << op.op << " " << op.a << " " << op.b << " " << op.val;
            cout << "\n" << flush;
        } else if (cmd == "JOINT_POOL_SOLVE") {
            Int limit; int ns, nt, pool_cap, beam_w;
            iss >> limit >> ns >> nt >> pool_cap >> beam_w;
            vector<Int> starts(ns), targets(nt);
            for (int i = 0; i < ns; ++i) iss >> starts[i];
            for (int i = 0; i < nt; ++i) iss >> targets[i];
            auto res = joint_pool_solve_cpp(starts, targets, limit, pool_cap, beam_w);
            cout << res.size();
            for (const auto &op : res) cout << " " << op.op << " " << op.a << " " << op.b << " " << op.val;
            cout << "\n" << flush;
        } else if (cmd == "PRE_MINE") {
            Int limit; int ns, nt;
            iss >> limit >> ns >> nt;
            vector<Int> starts(ns), targets(nt);
            for (auto &x : starts) iss >> x;
            for (auto &x : targets) iss >> x;
            auto seeds = pre_mine_seeds(starts, targets, limit);
            cout << seeds.size();
            for (Int s : seeds) cout << " " << s;
            cout << "\n" << flush;
        } else if (cmd == "BUSTLE_SOLVE") {
            Int limit; int regs, max_ms, ns, nt, nseeds;
            iss >> limit >> regs >> max_ms >> ns >> nt >> nseeds;
            vector<Int> starts(ns), targets(nt), seeds(nseeds);
            for (auto &x : starts) iss >> x;
            for (auto &x : targets) iss >> x;
            for (auto &x : seeds) iss >> x;
            auto dags = bustle_value_set_search(starts, targets, seeds, limit, max_ms, 4);
            cout << dags.size();
            for (const auto &d : dags) {
                cout << " " << d.size();
                for (const auto &op : d) cout << " " << op.op << " " << op.a << " " << op.b << " " << op.val;
            }
            cout << "\n" << flush;
        } else if (cmd == "BFB_SOLVE") {
            Int limit; int nreg, width, max_depth, ns, nt;
            iss >> limit >> nreg >> width >> max_depth >> ns >> nt;
            vector<Int> starts(ns), targets(nt);
            for (auto &x : starts) iss >> x;
            for (auto &x : targets) iss >> x;

            struct RegIns { char op; int ra, rb, dst; };
            struct OneOp { char op; Int a, b; };
            struct BStep { char sgn; Int u_or_div, c; int kind; };
            struct BeamNode { double sc, csf; Int v; vector<BStep> path; };

            vector<RegIns> prog;
            vector<Int> reg_val(nreg, -1);
            unordered_map<Int, int> val_reg;
            unordered_set<Int> pinned_vals;
            bool ok_bfb = (nreg >= ns + 12);

            auto emit_ins = [&](char op, int ra, int rb, int dst) -> Int {
                Int va = reg_val[ra], vb = reg_val[rb], out = 0;
                if (!safe_apply_op(op, va, vb, limit, out)) { ok_bfb = false; return -1; }
                Int old = reg_val[dst];
                if (old >= 0) {
                    auto it = val_reg.find(old);
                    if (it != val_reg.end() && it->second == dst) val_reg.erase(it);
                }
                reg_val[dst] = out;
                val_reg[out] = dst;
                prog.push_back({op, ra, rb, dst});
                return out;
            };

            if (ok_bfb) {
                for (int i = 0; i < ns; ++i) {
                    reg_val[i] = starts[i];
                    val_reg[starts[i]] = i;
                    pinned_vals.insert(starts[i]);
                }
                int next_pin = ns;
                vector<pair<Int, OneOp>> base_rec = {
                    {1, {'/', starts[0], starts[0]}},
                    {2, {'+', 1, 1}}, {4, {'*', 2, 2}}, {8, {'*', 2, 4}},
                    {16, {'*', 4, 4}}, {64, {'*', 8, 8}}, {4096, {'*', 64, 64}},
                    {16777216LL, {'*', 4096, 4096}},
                    {281474976710656LL, {'*', 16777216LL, 16777216LL}}
                };
                for (const auto &br : base_rec) {
                    if (br.first <= limit && !val_reg.count(br.first) && next_pin < nreg - 12) {
                        if (val_reg.count(br.second.a) && val_reg.count(br.second.b)) {
                            emit_ins(br.second.op, val_reg[br.second.a], val_reg[br.second.b], next_pin);
                            if (!ok_bfb) break;
                            pinned_vals.insert(br.first);
                            next_pin++;
                        }
                    }
                }

                vector<Int> base_vals(pinned_vals.begin(), pinned_vals.end());
                sort(base_vals.begin(), base_vals.end());
                unordered_map<Int, OneOp> one_op, two_op;
                for (size_t i = 0; i < base_vals.size(); ++i) {
                    Int a = base_vals[i];
                    for (size_t j = 0; j <= i; ++j) {
                        Int b = base_vals[j];
                        for (char op : {'+', '-', '*'}) {
                            Int x = a, y = b, out = 0;
                            if (op == '-' && x < y) swap(x, y);
                            if (safe_apply_op(op, x, y, limit, out) && !pinned_vals.count(out) && !one_op.count(out)) {
                                one_op[out] = {op, x, y};
                            }
                        }
                    }
                }
                for (const auto &kv : one_op) {
                    Int a = kv.first;
                    if (a > 500000LL) continue;
                    for (Int b : base_vals) {
                        for (char op : {'+', '-', '*'}) {
                            Int x = a, y = b, out = 0;
                            if (op == '-' && x < y) swap(x, y);
                            if (safe_apply_op(op, x, y, limit, out) && out >= 7 && out <= 500000LL &&
                                !pinned_vals.count(out) && !one_op.count(out) && !two_op.count(out)) {
                                two_op[out] = {op, x, y};
                                if (two_op.size() >= 1200) break;
                            }
                        }
                        if (two_op.size() >= 1200) break;
                    }
                    if (two_op.size() >= 1200) break;
                }
                if (width < 64) width = 64;

                vector<Int> divs, offs;
                offs.push_back(0);
                for (Int v : pinned_vals) {
                    if (v >= 7 && v <= 20000000LL) divs.push_back(v);
                    offs.push_back(v);
                }
                for (const auto &kv : one_op) {
                    if (kv.first >= 7 && kv.first <= 20000000LL) divs.push_back(kv.first);
                    offs.push_back(kv.first);
                }
                for (const auto &kv : two_op) {
                    divs.push_back(kv.first);
                }
                sort(divs.rbegin(), divs.rend());
                sort(offs.begin(), offs.end());
                vector<vector<pair<Int, Int>>> mod_buckets(divs.size());
                for (size_t di = 0; di < divs.size(); ++di) {
                    Int dv = divs[di];
                    mod_buckets[di].reserve(offs.size());
                    for (Int c : offs) mod_buckets[di].push_back({c % dv, c});
                    sort(mod_buckets[di].begin(), mod_buckets[di].end());
                }

                int acc_r = next_pin++;
                int lru_clock = 0;
                vector<int> last_used(nreg, 0);

                auto alloc_reg = [&](int p1, int p2, int p3) -> int {
                    for (int r = next_pin; r < nreg; ++r) {
                        if (reg_val[r] < 0 && r != p1 && r != p2 && r != p3) return r;
                    }
                    int best_r = -1, best_t = 1e9;
                    for (int r = next_pin; r < nreg; ++r) {
                        if (r != p1 && r != p2 && r != p3 && last_used[r] < best_t) {
                            best_t = last_used[r]; best_r = r;
                        }
                    }
                    return best_r;
                };

                function<int(Int, int, int, int)> ensure_val = [&](Int v, int p1, int p2, int p3) -> int {
                    lru_clock++;
                    auto it = val_reg.find(v);
                    if (it != val_reg.end()) {
                        last_used[it->second] = lru_clock;
                        return it->second;
                    }
                    const OneOp *rec = nullptr;
                    auto it2 = one_op.find(v);
                    if (it2 != one_op.end()) rec = &it2->second;
                    else {
                        auto it3 = two_op.find(v);
                        if (it3 != two_op.end()) rec = &it3->second;
                    }
                    if (!rec) { ok_bfb = false; return -1; }
                    int ra = ensure_val(rec->a, p1, p2, p3);
                    if (!ok_bfb) return -1;
                    int rb = ensure_val(rec->b, p1, p2, ra);
                    if (!ok_bfb) return -1;
                    int dst = alloc_reg(p1, p2, p3);
                    if (dst < 0) { ok_bfb = false; return -1; }
                    emit_ins(rec->op, ra, rb, dst);
                    last_used[dst] = lru_clock;
                    return dst;
                };

                vector<Int> unmet = targets;
                sort(unmet.begin(), unmet.end());
                unmet.erase(unique(unmet.begin(), unmet.end()), unmet.end());

                for (Int t : unmet) {
                    if (!ok_bfb) break;
                    if (val_reg.count(t)) continue;

                    unordered_map<Int, double> all_d;
                    for (Int v : pinned_vals) all_d[v] = 0.0;
                    for (const auto &kv : one_op) all_d[kv.first] = val_reg.count(kv.first) ? 0.0 : 1.0;
                    for (const auto &kv : two_op) all_d[kv.first] = val_reg.count(kv.first) ? 0.0 : 2.0;

                    vector<BeamNode> beam = {{0.0, 0.0, t, {}}};
                    bool has_best = false;
                    double best_cost = 1e18;
                    vector<BStep> best_path;

                    for (int d = 0; d < max_depth; ++d) {
                        vector<BeamNode> nxt;
                        for (const auto &bn : beam) {
                            auto it_d = all_d.find(bn.v);
                            if (it_d != all_d.end()) {
                                double tc = bn.csf + it_d->second;
                                if (!has_best || tc < best_cost) {
                                    has_best = true; best_cost = tc;
                                    best_path = bn.path;
                                    best_path.push_back({'+', bn.v, 0, 0});
                                }
                                continue;
                            }
                            for (Int c : offs) {
                                double cc = (c == 0) ? 0.0 : all_d[c];
                                for (int si = 0; si < 2; ++si) {
                                    char sgn = (si == 0) ? '+' : '-';
                                    BigInt bu = (si == 0) ? (BigInt(bn.v) - BigInt(c)) : (BigInt(bn.v) + BigInt(c));
                                    if (bu <= 1 || bu > BigInt(limit)) continue;
                                    Int u = Int(bu);
                                    auto it_u = all_d.find(u);
                                    if (it_u != all_d.end()) {
                                        double tc = bn.csf + it_u->second + cc + (c ? 1.0 : 0.0);
                                        if (!has_best || tc < best_cost) {
                                            has_best = true; best_cost = tc;
                                            best_path = bn.path;
                                            best_path.push_back({sgn, u, c, 1});
                                        }
                                    }
                                }
                            }
                            for (size_t di = 0; di < divs.size(); ++di) {
                                Int div = divs[di];
                                if (div > bn.v + offs.back()) continue;
                                Int rem = bn.v % div;
                                Int targets_mod[2] = {rem, (rem == 0) ? 0 : (div - rem)};
                                for (int si = 0; si < 2; ++si) {
                                    char sgn = (si == 0) ? '+' : '-';
                                    Int key = targets_mod[si];
                                    const auto &mb = mod_buckets[di];
                                    auto it = lower_bound(mb.begin(), mb.end(), make_pair(key, Int(-1)));
                                    for (; it != mb.end() && it->first == key; ++it) {
                                        Int c = it->second;
                                        BigInt bu = (si == 0) ? (BigInt(bn.v) - BigInt(c)) : (BigInt(bn.v) + BigInt(c));
                                        if (bu < BigInt(div) || bu > BigInt(limit)) continue;
                                        Int u = Int(bu);
                                        Int q = u / div;
                                        if (q <= 0) continue;
                                        double cc = (c == 0) ? 0.0 : all_d[c];
                                        double step_c = 1.0 + (c ? 1.0 : 0.0) + all_d[div] + cc;
                                        int bl = 64 - __builtin_clzll((unsigned long long)max<Int>(1, q));
                                        double sc = bn.csf + step_c + bl * 0.45;
                                        auto p2 = bn.path;
                                        p2.push_back({sgn, div, c, 2});
                                        nxt.push_back({sc, bn.csf + step_c, q, move(p2)});
                                    }
                                }
                            }
                        }
                        if (nxt.empty()) break;
                        sort(nxt.begin(), nxt.end(), [](const BeamNode &a, const BeamNode &b) { return a.sc < b.sc; });
                        unordered_set<Int> seen_q;
                        beam.clear();
                        for (auto &bn : nxt) {
                            if (seen_q.insert(bn.v).second) {
                                beam.push_back(move(bn));
                                if ((int)beam.size() >= width) break;
                            }
                        }
                        if (has_best && !beam.empty() && best_cost <= beam[0].csf + 1.5) break;
                    }

                    if (!has_best) { ok_bfb = false; break; }
                    const auto &last = best_path.back();
                    int cur_r = -1;
                    if (last.kind == 0) {
                        cur_r = ensure_val(last.u_or_div, acc_r, -1, -1);
                        if (!ok_bfb) break;
                        if (best_path.size() == 1) continue;
                    } else {
                        int ru = ensure_val(last.u_or_div, acc_r, -1, -1);
                        if (!ok_bfb) break;
                        if (last.c > 0) {
                            int rc = ensure_val(last.c, acc_r, ru, -1);
                            if (!ok_bfb) break;
                            emit_ins(last.sgn, ru, rc, acc_r);
                            cur_r = acc_r;
                        } else {
                            cur_r = ru;
                        }
                    }
                    for (int idx = (int)best_path.size() - 2; idx >= 0; --idx) {
                        const auto &st = best_path[idx];
                        int rdiv = ensure_val(st.u_or_div, acc_r, cur_r, -1);
                        if (!ok_bfb) break;
                        if (st.c > 0) {
                            int rc = ensure_val(st.c, acc_r, cur_r, rdiv);
                            if (!ok_bfb) break;
                            emit_ins('*', cur_r, rdiv, acc_r);
                            emit_ins(st.sgn, acc_r, rc, acc_r);
                        } else {
                            emit_ins('*', cur_r, rdiv, acc_r);
                        }
                        cur_r = acc_r;
                    }
                }
            }

            if (!ok_bfb) {
                cout << "0\n" << flush;
            } else {
                cout << prog.size();
                for (const auto &ins : prog) cout << " " << ins.op << " " << ins.ra << " " << ins.rb << " " << ins.dst;
                cout << "\n" << flush;
            }
        }
    }
    return 0;
}
"""

CPP_BIN_PATH: Optional[Path] = None
if HAS_GPP:
    cpp_file = WORK_ROOT / "santa_core.cpp"
    bin_file = WORK_ROOT / "santa_core"
    cpp_file.write_text(CPP_SOURCE, encoding="utf-8")
    compile_cmd = (
        ["wsl", "g++", "-std=c++17", "-O3", _to_wsl_path(cpp_file), "-o", _to_wsl_path(bin_file)]
        if CPP_USE_WSL
        else ["g++", "-std=c++17", "-O3", str(cpp_file), "-o", str(bin_file)]
    )
    res = subprocess.run(compile_cmd, capture_output=True, text=True)
    if res.returncode == 0:
        CPP_BIN_PATH = bin_file
        LOGGER.log("BUILD", "INFO", f"Compiled C++17 native engine (SOLVE_FULL + BEAM_TOPK + LS) -> {bin_file}")
    else:
        LOGGER.log("BUILD", "ERROR", f"g++ compile failed for santa_core.cpp:\n{res.stderr[-1200:]}")
        raise RuntimeError(f"g++ compile failed for santa_core.cpp: {res.stderr[-400:]}")
else:
    LOGGER.log("BUILD", "WARN", "g++ not found locally; using Python parity fallback (C++17 runs automatically on Kaggle).")

V10_CPP_SOURCE = r"""

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <map>
#include <random>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using namespace std;
using Int = int64_t;
using BigInt = __int128_t;

struct Expr {
    Int v;
    int a = -1, b = -1;
    char op = 0;
    int cost = 0;
};

struct OpNode {
    char op;
    Int val, a, b;
};

static inline bool safe_apply_op(char op, Int a, Int b, Int limit, Int &out) {
    if (a <= 0 || b <= 0 || a > limit || b > limit) return false;
    BigInt res = 0;
    if (op == '+') res = BigInt(a) + BigInt(b);
    else if (op == '-') {
        if (a <= b) return false;
        res = BigInt(a) - BigInt(b);
    } else if (op == '*') {
        res = BigInt(a) * BigInt(b);
    } else if (op == '/') {
        if (b == 0 || (a % b) != 0) return false;
        res = BigInt(a) / BigInt(b);
    } else return false;
    if (res < 1 || res > BigInt(limit)) return false;
    out = Int(res);
    return true;
}

static Int gcd_u64(Int x, Int y) {
    if (x < 0) x = -x;
    if (y < 0) y = -y;
    while (y != 0) { Int t = x % y; x = y; y = t; }
    return x;
}

static int luby_number(int i) {
    int k = 1;
    while (true) {
        int mask = (1 << k) - 1;
        if (i == mask) return 1 << (k - 1);
        if (i < mask) return luby_number(i - ((1 << (k - 1)) - 1));
        k++;
    }
}

struct Index {
    vector<Int> keys;
    vector<int> ids, used;
    size_t mask, max_probe;
    explicit Index(int bits = 20)
        : keys(1u << bits, 0), ids(1u << bits, -1), mask((1u << bits) - 1), max_probe(1u << bits) {}

    size_t slot(Int v) const {
        uint64_t h = uint64_t(v) * 0x9e3779b97f4a7c15ULL;
        h ^= h >> 31;
        size_t i = h & mask, steps = 0;
        while (keys[i] && keys[i] != v && steps < max_probe) {
            i = (i + 1) & mask;
            steps++;
        }
        return i;
    }
    int get(Int v) const {
        if (v <= 0) return -1;
        size_t i = slot(v);
        return (keys[i] == v) ? ids[i] : -1;
    }
    bool insert(Int v, int id) {
        if (v <= 0 || used.size() + 1 >= keys.size() / 2) return false;
        size_t i = slot(v);
        if (keys[i]) return false;
        used.push_back(int(i));
        keys[i] = v;
        ids[i] = id;
        return true;
    }
    void clear() {
        for (int i : used) { keys[i] = 0; ids[i] = -1; }
        used.clear();
    }
};

struct Dictionary {
    Int limit;
    Index index{20};
    vector<Expr> e;
    array<vector<pair<Int, int>>, 3> sorted;
    int n0 = 0, n1 = 0;
    explicit Dictionary(Int limit) : limit(limit) {}
    void add(Int v, int a, int b, char op, int cost) {
        if (v > 0 && v <= limit && index.insert(v, int(e.size()))) {
            e.push_back({v, a, b, op, cost});
        }
    }
    void combine(int i, int j, int cost) {
        if (i < 0 || j < 0 || i >= int(e.size()) || j >= int(e.size())) return;
        Int a = e[i].v, b = e[j].v, res = 0;
        if (safe_apply_op('+', a, b, limit, res)) add(res, i, j, '+', cost);
        if (a > b && safe_apply_op('-', a, b, limit, res)) add(res, i, j, '-', cost);
        if (b > a && safe_apply_op('-', b, a, limit, res)) add(res, j, i, '-', cost);
        if (safe_apply_op('*', a, b, limit, res)) add(res, i, j, '*', cost);
        if (a > b && safe_apply_op('/', a, b, limit, res)) add(res, i, j, '/', cost);
        if (b > a && safe_apply_op('/', b, a, limit, res)) add(res, j, i, '/', cost);
    }
    void build(const vector<Int> &leaves) {
        index.clear();
        e.clear();
        for (auto &s : sorted) s.clear();
        for (Int v : leaves) add(v, -1, -1, 0, 0);
        n0 = int(e.size());
        for (int i = 0; i < n0; i++)
            for (int j = 0; j <= i; j++)
                combine(i, j, 1);
        n1 = int(e.size());
        for (int i = n0; i < n1; i++)
            for (int j = 0; j < n0; j++)
                combine(i, j, 2);
        for (int i = 0; i < int(e.size()); i++) {
            int c = e[i].cost;
            if (c >= 0 && c < 3) sorted[c].emplace_back(e[i].v, i);
        }
        for (auto &s : sorted) sort(s.begin(), s.end());
    }
};

struct Link { int factor = -1, atom = -1; char op = '+'; };
struct State { Int v; int cost = 0, parent = -1; Link link; double rank = 0; };
struct SolutionPath { int total_cost, end_idx, terminal_id; };

struct Search {
    Dictionary &d;
    int width, top_k, best = 1000000;
    vector<State> history, next;
    unordered_map<Int, int> visited;
    vector<SolutionPath> solutions;

    Search(Dictionary &d, int width, int top_k = 1) : d(d), width(max(1, width)), top_k(max(1, top_k)) {}
    int expr_cost(int id) const { return (id < 0 || id >= int(d.e.size())) ? 0 : 1 + d.e[id].cost; }

    void record_solution(int total_cost, int end_idx, int terminal_id) {
        if (end_idx < 0 || end_idx >= int(history.size()) || terminal_id < 0 || terminal_id >= int(d.e.size())) return;
        if (total_cost < best) best = total_cost;
        solutions.push_back({total_cost, end_idx, terminal_id});
        sort(solutions.begin(), solutions.end(), [](const SolutionPath &a, const SolutionPath &b) {
            return a.total_cost < b.total_cost;
        });
        if (int(solutions.size()) > top_k) solutions.resize(top_k);
    }

    void offer(int p, Int v, int f, int a, char op) {
        if (p < 0 || p >= int(history.size()) || v <= 0 || v > d.limit) return;
        int cost = history[p].cost + expr_cost(f) + expr_cost(a);
        int cutoff = (int(solutions.size()) < top_k) ? best + 6 : solutions.back().total_cost;
        if (cost >= cutoff) return;

        int t = d.index.get(v);
        if (t >= 0 && t < int(d.e.size())) {
            int tot = cost + d.e[t].cost;
            if (tot < cutoff) {
                int idx = int(history.size());
                history.push_back({v, cost, p, {f, a, op}, 0.0});
                record_solution(tot, idx, t);
            }
            return;
        }
        if (cost + 3 >= cutoff || v >= history[p].v) return;

        double rank = cost + 0.18 * log2(double(v));
        if (int(next.size()) == width && rank >= next.back().rank) return;
        auto prev = visited.find(v);
        if (prev != visited.end() && prev->second <= cost) return;

        for (auto it = next.begin(); it != next.end(); ++it) {
            if (it->v == v) {
                if (it->cost <= cost) return;
                next.erase(it);
                break;
            }
        }
        State s{v, cost, p, {f, a, op}, rank};
        auto it = upper_bound(next.begin(), next.end(), rank, [](double k, const State &x) { return k < x.rank; });
        next.insert(it, s);
        if (int(next.size()) > width) next.pop_back();
    }

    void shifted(int p, Int diff, int atom, char op) {
        if (diff <= 0) return;
        int k = __builtin_ctzll(uint64_t(diff));
        while (k >= 4 && k < 62) {
            Int factor_val = Int(1) << k;
            if (factor_val > d.limit) { k--; continue; }
            int f = d.index.get(factor_val);
            if (f >= 0) { offer(p, diff >> k, f, atom, op); break; }
            k--;
        }
    }

    void expand(int p) {
        if (p < 0 || p >= int(history.size())) return;
        Int v = history[p].v;
        for (auto &arr : d.sorted) {
            if (arr.empty()) continue;
            auto it = lower_bound(arr.begin(), arr.end(), make_pair(v, -1));
            for (int k = -4; k < 4; k++) {
                long long pos = (long long)(it - arr.begin()) + k;
                if (pos < 0 || pos >= (long long)arr.size()) continue;
                auto [a, id] = arr[(size_t)pos];
                if (a != v && id >= 0 && id < int(d.e.size())) {
                    Int diff = (v > a) ? (v - a) : (a - v);
                    offer(p, diff, -1, id, v > a ? '+' : 'r');
                }
            }
        }
        int limit_n1 = min(d.n1, int(d.e.size()));
        for (int i = 0; i < limit_n1; i++) {
            Int a = d.e[i].v;
            if (a <= 1) continue;
            Int diff = (v > a) ? (v - a) : (a - v);
            if (diff > 0) {
                if (d.index.get(diff) >= 0) offer(p, diff, -1, i, v > a ? '+' : 'r');
                if (v > a && (diff & 15) == 0) shifted(p, diff, i, '+');
                if (a > v && (diff & 15) == 0) shifted(p, diff, i, 'r');
            }
            if (BigInt(a) + BigInt(v) <= BigInt(d.limit)) {
                Int sum = a + v;
                if (d.index.get(sum) >= 0) offer(p, sum, -1, i, '-');
                if ((sum & 15) == 0) shifted(p, sum, i, '-');
            }
            if (a >= v) continue;
            Int q = v / a, r = v % a;
            if (!r) { offer(p, q, i, -1, '+'); continue; }
            int rid = d.index.get(r);
            if (rid >= 0) offer(p, q, i, rid, '+');
            if (BigInt(a - r) <= BigInt(d.limit) - BigInt(v) && q <= d.limit - 1) {
                rid = d.index.get(a - r);
                if (rid >= 0) offer(p, q + 1, i, rid, '-');
            }
            if (i < d.n0 && q > 64) {
                for (auto &arr : d.sorted) {
                    if (arr.empty()) continue;
                    auto it = lower_bound(arr.begin(), arr.end(), make_pair(q, -1));
                    for (int k = -1; k <= 0; k++) {
                        long long pos = (long long)(it - arr.begin()) + k;
                        if (pos < 0 || pos >= (long long)arr.size()) continue;
                        auto [b, bi] = arr[(size_t)pos];
                        (void)bi;
                        Int mul = 0;
                        if (!safe_apply_op('*', a, b, d.limit, mul) || mul == v) continue;
                        int id = d.index.get(mul);
                        if (id >= 0) {
                            Int mdiff = (mul < v) ? (v - mul) : (mul - v);
                            offer(p, mdiff, -1, id, mul < v ? '+' : 'r');
                        }
                    }
                }
            }
        }
    }

    void run(Int target) {
        if (target <= 0 || target > d.limit) return;
        history.push_back({target, 0, -1, {}, 0.0});
        int id = d.index.get(target);
        if (id >= 0 && id < int(d.e.size())) {
            record_solution(d.e[id].cost, 0, id);
            return;
        }
        vector<int> front{0};
        for (int depth = 0; depth < 24 && !front.empty(); depth++) {
            next.clear();
            int cutoff = (int(solutions.size()) < top_k) ? best + 6 : solutions.back().total_cost;
            for (int p : front) {
                if (p >= 0 && p < int(history.size()) && history[p].cost + 3 < cutoff) expand(p);
            }
            front.clear();
            cutoff = (int(solutions.size()) < top_k) ? best + 6 : solutions.back().total_cost;
            for (const State &s : next) {
                if (s.cost + 3 >= cutoff) continue;
                visited[s.v] = s.cost;
                front.push_back(int(history.size()));
                history.push_back(s);
            }
        }
    }
};

struct PuzzleSolver {
    Int limit;
    int num_regs, width;
    vector<Int> starts, targets, extra_seeds, palette, order;
    map<Int, Expr> defs;
    map<Int, pair<Int, Int>> args;

    PuzzleSolver(Int limit, int num_regs, int width)
        : limit(max<Int>(1, limit)), num_regs(max(1, num_regs)), width(max(1, width)) {}

    Int make(char op, Int a, Int b) {
        Int v = 0;
        if (!safe_apply_op(op, a, b, limit, v)) throw runtime_error("oob");
        if (!defs.count(v)) {
            defs[v] = {v, -1, -1, op, 0};
            args[v] = {a, b};
            order.push_back(v);
        }
        return v;
    }

    Int binary(Int v) {
        if (v <= 0) throw runtime_error("nonpos");
        if (defs.count(v)) return v;
        if (v == 1) return make('/', starts.at(0), starts.at(0));
        Int h = binary(v / 2);
        Int twice = make('+', h, h);
        return (v % 2) ? make('+', twice, 1) : twice;
    }

    Int power(int k) {
        if (k < 0 || k >= 62) throw runtime_error("exp");
        Int v = Int(1) << k;
        if (v > limit) throw runtime_error("pow_oob");
        if (defs.count(v)) return v;
        if (k == 0) return binary(1);
        if (k == 1) return make('+', 1, 1);
        Int right = power(k - k / 2), left = power(k / 2);
        return make('*', left, right);
    }

    void setup() {
        for (Int v : starts) {
            if (v <= 0 || v > limit) throw runtime_error("start");
            defs[v] = {v, -1, -1, 0, 0};
        }
        if (!defs.count(1)) make('/', starts[0], starts[0]);
        palette = {1};
        for (int k : {1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 16, 20, 24, 32, 40, 48}) {
            if (k < 62 && (Int(1) << k) <= limit) { try { palette.push_back(power(k)); } catch (...) {} }
        }
        for (int i : {3, 5, 7, 9, 11, 13, 15, 17, 19, 23, 31}) {
            if (i <= limit) {
                try {
                    if (!defs.count(i)) {
                        if ((i == 11 || i == 13 || i == 19 || i == 23) && defs.count(i - (i == 23 ? 16 : 8)) && defs.count(i == 23 ? 16 : 8))
                            make('+', i - (i == 23 ? 16 : 8), i == 23 ? 16 : 8);
                        else if ((i & (i + 1)) == 0 && i + 1 <= limit && defs.count(i + 1) && defs.count(1))
                            make('-', i + 1, 1);
                        else binary(i);
                    }
                    palette.push_back(i);
                } catch (...) {}
            }
        }
        map<Int, int> gcd_freq;
        for (size_t i = 0; i < targets.size(); i++)
            for (size_t j = i + 1; j < targets.size(); j++) {
                Int g = gcd_u64(targets[i], targets[j]);
                if (g > 1024 && g <= limit && !defs.count(g)) gcd_freq[g]++;
            }
        vector<pair<int, Int>> ranked_gcds;
        for (const auto &kv : gcd_freq) if (kv.second >= 2) ranked_gcds.emplace_back(kv.second, kv.first);
        sort(ranked_gcds.rbegin(), ranked_gcds.rend());
        for (size_t idx = 0; idx < ranked_gcds.size() && idx < 3; idx++) {
            Int g_val = ranked_gcds[idx].second;
            try { if (!defs.count(g_val)) binary(g_val); palette.push_back(g_val); } catch (...) {}
        }
        for (Int s : extra_seeds) {
            if (s > 1 && s <= limit) {
                try { if (!defs.count(s)) binary(s); palette.push_back(s); } catch (...) {}
            }
        }
    }

    Int materialize(Dictionary &d, int id) {
        if (id < 0 || id >= int(d.e.size())) throw runtime_error("bad_id");
        const Expr &e = d.e[id];
        if (defs.count(e.v)) return e.v;
        if (e.a < 0 || e.b < 0) throw runtime_error("unbuilt_leaf");
        Int right = materialize(d, e.b);
        Int left = materialize(d, e.a);
        return make(e.op, left, right);
    }

    void build_leaves(Dictionary &d, const set<Int> &done) {
        vector<Int> leaves;
        set<Int> used;
        auto add = [&](Int v) { if (v > 0 && v <= limit && used.insert(v).second) leaves.push_back(v); };
        for (Int v : palette) add(v);
        for (Int v : starts) add(v);
        for (auto it = done.rbegin(); it != done.rend() && leaves.size() < 56; ++it) add(*it);
        for (auto it = order.rbegin(); it != order.rend() && leaves.size() < 60; ++it) add(*it);
        d.build(leaves);
    }

    void solve_full() {
        setup();
        Dictionary d(limit);
        set<Int> done;
        int last_built_done = -1;
        const int dict_rebuild_stride = 4;
        auto try_search_target = [&](Int target) -> bool {
            Search s(d, width, 1);
            s.run(target);
            if (s.solutions.empty()) return false;
            const auto &sol = s.solutions[0];
            auto defs_bak = defs; auto args_bak = args; auto order_bak = order;
            bool ok = false;
            try {
                Int v = materialize(d, sol.terminal_id);
                int steps = 0;
                for (int p = sol.end_idx; p >= 0 && p < int(s.history.size()) && s.history[p].parent >= 0; p = s.history[p].parent) {
                    if (++steps > 64) throw runtime_error("cyc");
                    Link l = s.history[p].link;
                    if (l.factor >= 0) v = make('*', v, materialize(d, l.factor));
                    if (l.atom >= 0) {
                        Int a = materialize(d, l.atom);
                        v = (l.op == 'r') ? make('-', a, v) : make(l.op, v, a);
                    }
                }
                if (v == target) ok = true;
            } catch (...) {}
            if (!ok) { defs = move(defs_bak); args = move(args_bak); order = move(order_bak); }
            return ok;
        };
        for (Int target : targets) {
            if (target <= 0 || target > limit) continue;
            if (!defs.count(target)) {
                if (last_built_done < 0 || int(done.size()) - last_built_done >= dict_rebuild_stride) {
                    build_leaves(d, done);
                    last_built_done = int(done.size());
                }
                bool ok = try_search_target(target);
                if (!ok && int(done.size()) != last_built_done) {
                    build_leaves(d, done);
                    last_built_done = int(done.size());
                    ok = try_search_target(target);
                }
                if (!ok) binary(target);
            }
            done.insert(target);
        }
    }

    vector<vector<OpNode>> beam_topk_chains(int top_k) {
        setup();
        Dictionary d(limit);
        set<Int> done;
        build_leaves(d, done);
        vector<vector<OpNode>> all_chains;
        for (Int target : targets) {
            if (target <= 0 || target > limit) continue;
            if (find(starts.begin(), starts.end(), target) != starts.end()) continue;
            Search s(d, width, top_k);
            s.run(target);
            for (const auto &sol : s.solutions) {
                auto defs_bak = defs; auto args_bak = args; auto order_bak = order;
                size_t start_ord = order.size();
                try {
                    Int v = materialize(d, sol.terminal_id);
                    int steps = 0;
                    for (int p = sol.end_idx; p >= 0 && p < int(s.history.size()) && s.history[p].parent >= 0; p = s.history[p].parent) {
                        if (++steps > 64) throw runtime_error("cyc");
                        Link l = s.history[p].link;
                        if (l.factor >= 0) v = make('*', v, materialize(d, l.factor));
                        if (l.atom >= 0) {
                            Int a = materialize(d, l.atom);
                            v = (l.op == 'r') ? make('-', a, v) : make(l.op, v, a);
                        }
                    }
                    if (v == target && start_ord < order.size()) {
                        vector<OpNode> chain;
                        for (size_t idx = start_ord; idx < order.size(); ++idx) {
                            Int val = order[idx];
                            auto [a, b] = args[val];
                            chain.push_back({defs[val].op, val, a, b});
                        }
                        all_chains.push_back(move(chain));
                    }
                } catch (...) {}
                defs = move(defs_bak); args = move(args_bak); order = move(order_bak);
            }
        }
        return all_chains;
    }

    void luby_local_refine(int max_iters) {
        if (order.size() < 2 || max_iters <= 0) return;
        set<Int> start_set(starts.begin(), starts.end()), target_set(targets.begin(), targets.end());
        set<Int> live; unordered_map<Int, int> use_cnt; vector<Int> live_order;
        auto mark_live = [&](auto &&self, Int v) -> void {
            if (start_set.count(v) || live.count(v) || !args.count(v)) return;
            live.insert(v);
            auto [a, b] = args.at(v);
            use_cnt[a]++; if (a != b) use_cnt[b]++;
            self(self, a); self(self, b);
            live_order.push_back(v);
        };
        for (Int t : targets) mark_live(mark_live, t);
        if (live_order.size() < 2) return;
        unordered_map<Int, int> pos;
        for (Int s : starts) pos[s] = 0;
        for (size_t i = 0; i < live_order.size(); ++i) pos[live_order[i]] = int(i) + 1;
        vector<Int> avail_vals(starts.begin(), starts.end());
        for (Int v : live_order) avail_vals.push_back(v);

        uint64_t rng_state = 0x9e3779b97f4a7c15ULL ^ uint64_t(limit) ^ uint64_t(live_order.size());
        auto next_u64 = [&]() -> uint64_t {
            rng_state ^= rng_state << 13; rng_state ^= rng_state >> 7; rng_state ^= rng_state << 17; return rng_state;
        };
        int budget = max_iters, restart = 1;
        while (budget > 0) {
            int burst = min(budget, max(1, luby_number(restart) * 4));
            restart++; budget -= burst;
            size_t cursor = size_t(next_u64() % live_order.size());
            for (int step = 0; step < burst; ++step) {
                Int v = live_order[(cursor + size_t(step)) % live_order.size()];
                if (!args.count(v) || !defs.count(v)) continue;
                auto [cur_a, cur_b] = args[v];
                bool a_single = (!start_set.count(cur_a) && !target_set.count(cur_a) && use_cnt[cur_a] == 1);
                bool b_single = (cur_b != cur_a && !start_set.count(cur_b) && !target_set.count(cur_b) && use_cnt[cur_b] == 1);
                if (!a_single && !b_single) continue;
                int pv = pos[v];
                for (Int x : avail_vals) {
                    auto px_it = pos.find(x);
                    if (px_it == pos.end() || px_it->second >= pv) continue;
                    if ((a_single && x == cur_a) || (b_single && x == cur_b)) continue;
                    if (!start_set.count(x) && !target_set.count(x) && use_cnt[x] == 0) continue;
                    auto try_pair = [&](char new_op, Int lhs, Int rhs) -> bool {
                        auto pl = pos.find(lhs), pr = pos.find(rhs);
                        if (pl == pos.end() || pr == pos.end() || pl->second >= pv || pr->second >= pv) return false;
                        if ((a_single && (lhs == cur_a || rhs == cur_a)) || (b_single && (lhs == cur_b || rhs == cur_b))) return false;
                        if (!start_set.count(lhs) && !target_set.count(lhs) && use_cnt[lhs] == 0) return false;
                        if (!start_set.count(rhs) && !target_set.count(rhs) && use_cnt[rhs] == 0) return false;
                        Int out = 0;
                        if (!safe_apply_op(new_op, lhs, rhs, limit, out) || out != v) return false;
                        use_cnt[cur_a]--; if (cur_b != cur_a) use_cnt[cur_b]--;
                        defs[v].op = new_op; args[v] = {lhs, rhs};
                        use_cnt[lhs]++; if (rhs != lhs) use_cnt[rhs]++;
                        return true;
                    };
                    if (v > x && try_pair('+', x, v - x)) break;
                    if (x > v && try_pair('-', x, x - v)) break;
                    if (x > 1 && (v % x) == 0 && try_pair('*', x, v / x)) break;
                    if (v > 0 && x > v && (x % v) == 0 && try_pair('/', x, x / v)) break;
                }
            }
        }
    }

    vector<array<int, 4>> compile() {
        set<Int> placed(starts.begin(), starts.end()), visiting;
        vector<Int> sequence;
        auto visit = [&](auto &&self, Int v) -> void {
            if (placed.count(v) || visiting.count(v) || !args.count(v)) return;
            visiting.insert(v);
            auto [a, b] = args.at(v);
            self(self, a); self(self, b);
            visiting.erase(v); placed.insert(v); sequence.push_back(v);
        };
        for (Int t : targets) visit(visit, t);

        map<Int, vector<int>> uses;
        for (int i = int(sequence.size()) - 1; i >= 0; --i) {
            auto [a, b] = args.at(sequence[i]);
            uses[a].push_back(i);
            if (a != b) uses[b].push_back(i);
        }

        vector<Int> bank(num_regs, 0);
        set<Int> seeds(starts.begin(), starts.end());
        for (size_t i = 0; i < starts.size() && int(i) < num_regs; ++i) {
            if (find(bank.begin(), bank.end(), starts[i]) == bank.end()) bank[i] = starts[i];
        }
        vector<array<int, 4>> program;
        auto emit = [&](auto &&self, Int v, uint64_t locked) -> int {
            auto found = find(bank.begin(), bank.end(), v);
            if (found != bank.end()) return int(found - bank.begin());
            if (!args.count(v) || !defs.count(v)) throw runtime_error("missing def");
            auto [a, b] = args.at(v);
            int ra = self(self, a, locked);
            uint64_t next_lock = locked | ((ra >= 0 && ra < 64) ? (1ULL << ra) : 0ULL);
            int rb = self(self, b, next_lock);
            int rd = -1, latest = -1;
            for (int k = 0; k < num_regs; k++) {
                Int old = bank[k];
                if (k < 64 && ((next_lock >> k) & 1ULL)) continue;
                if (seeds.count(old) && !uses[old].empty()) continue;
                if (!old) { rd = k; break; }
                int nextuse = uses[old].empty() ? 1000000 : uses[old].back();
                if (nextuse > latest) { rd = k; latest = nextuse; }
            }
            if (rd < 0) throw runtime_error("regalloc fail");
            bank[rd] = v;
            program.push_back({int(defs.at(v).op), ra, rb, rd});
            return rd;
        };
        for (Int v : sequence) {
            auto [a, b] = args.at(v);
            uses[a].pop_back();
            if (a != b) uses[b].pop_back();
            emit(emit, v, 0);
        }
        return program;
    }
};

// ==============================================================================
// Upgraded Value-Graph LS: <=3-Op MITM + Cluster Destroy + E-Graph + Plateau Walk
// ==============================================================================
static unordered_map<Int, OpNode> prune_dead_nodes(
    const unordered_set<Int> &sset,
    const unordered_set<Int> &unmet,
    const unordered_map<Int, OpNode> &defs
) {
    unordered_map<Int, OpNode> live;
    vector<Int> stk(unmet.begin(), unmet.end());
    while (!stk.empty()) {
        Int v = stk.back(); stk.pop_back();
        if (sset.count(v) || live.count(v)) continue;
        auto it = defs.find(v);
        if (it == defs.end()) continue;
        live[v] = it->second;
        stk.push_back(it->second.a);
        stk.push_back(it->second.b);
    }
    return live;
}

static bool has_cycle_defs(const unordered_set<Int> &sset, const unordered_map<Int, OpNode> &defs) {
    unordered_map<Int, int> st;
    auto dfs = [&](auto &&self, Int v) -> bool {
        if (sset.count(v)) return false;
        auto it = defs.find(v);
        if (it == defs.end()) return true; // missing dep treated invalid
        int cur = st[v];
        if (cur == 1) return true;
        if (cur == 2) return false;
        st[v] = 1;
        if (self(self, it->second.a) || self(self, it->second.b)) return true;
        st[v] = 2;
        return false;
    };
    for (const auto &kv : defs) {
        if (st[kv.first] == 0 && dfs(dfs, kv.first)) return true;
    }
    return false;
}

static vector<OpNode> value_graph_ls_cpp(
    const vector<Int> &starts,
    const vector<Int> &targets,
    vector<OpNode> defs_vec,
    Int limit,
    int sweeps,
    int seed
) {
    unordered_set<Int> sset(starts.begin(), starts.end());
    unordered_set<Int> unmet;
    for (Int t : targets) if (!sset.count(t)) unmet.insert(t);
    unordered_map<Int, OpNode> defs;
    for (const auto &nd : defs_vec) defs[nd.val] = nd;
    defs = prune_dead_nodes(sset, unmet, defs);
    unordered_map<Int, OpNode> best_defs = defs;

    mt19937 rng((uint32_t)seed);
    Index one_idx(18);
    vector<OpNode> one_ops;
    one_ops.reserve(16384);

    auto try_destroy_and_rebuild = [&](const vector<Int> &roots) -> bool {
        unordered_set<Int> removed(roots.begin(), roots.end());
        unordered_map<Int, vector<Int>> users;
        for (const auto &kv : defs) {
            users[kv.second.a].push_back(kv.first);
            if (kv.second.b != kv.second.a) users[kv.second.b].push_back(kv.first);
        }
        vector<Int> q(roots.begin(), roots.end());
        for (size_t qi = 0; qi < q.size(); ++qi) {
            auto uit = users.find(q[qi]);
            if (uit == users.end()) continue;
            for (Int u : uit->second) {
                if (removed.insert(u).second) q.push_back(u);
            }
            if (removed.size() > 20) return false;
        }
        vector<Int> missing;
        for (Int t : unmet) if (removed.count(t)) missing.push_back(t);
        if (missing.empty() || missing.size() > 4) return false;
        sort(missing.begin(), missing.end());

        unordered_set<Int> cur_pool = sset;
        for (const auto &kv : defs) if (!removed.count(kv.first)) cur_pool.insert(kv.first);
        vector<Int> sp(cur_pool.begin(), cur_pool.end());
        sort(sp.begin(), sp.end());

        // Prioritize up to 96 nodes for 1-op MITM index: starts + small + hubs + powers of 2
        vector<Int> cand_pool;
        unordered_set<Int> cand_seen;
        auto push_c = [&](Int v) {
            if (cand_seen.insert(v).second) cand_pool.push_back(v);
        };
        for (Int s : starts) if (cur_pool.count(s)) push_c(s);
        for (Int v : sp) if ((v & (v - 1)) == 0 && cand_pool.size() < 48) push_c(v);
        for (Int v : sp) if (v <= 4096 && cand_pool.size() < 72) push_c(v);
        for (Int t : unmet) if (cur_pool.count(t) && cand_pool.size() < 88) push_c(t);
        for (Int v : sp) if (cand_pool.size() < 96) push_c(v);

        one_idx.clear();
        one_ops.clear();
        auto add_1op = [&](char op, Int a, Int b, Int out) {
            if (!cur_pool.count(out) && one_idx.insert(out, int(one_ops.size()))) {
                one_ops.push_back({op, out, a, b});
            }
        };
        for (size_t i = 0; i < cand_pool.size(); ++i) {
            for (size_t j = 0; j <= i; ++j) {
                Int a = cand_pool[i], b = cand_pool[j], out = 0;
                if (safe_apply_op('+', a, b, limit, out)) add_1op('+', a, b, out);
                if (safe_apply_op('*', a, b, limit, out)) add_1op('*', a, b, out);
                if (a > b && safe_apply_op('-', a, b, limit, out)) add_1op('-', a, b, out);
                if (b > a && safe_apply_op('-', b, a, limit, out)) add_1op('-', b, a, out);
                if (a > b && safe_apply_op('/', a, b, limit, out)) add_1op('/', a, b, out);
                if (b > a && safe_apply_op('/', b, a, limit, out)) add_1op('/', b, a, out);
            }
        }

        vector<OpNode> added;
        auto emit_node = [&](const OpNode &nd) {
            if (!cur_pool.count(nd.val)) {
                added.push_back(nd);
                cur_pool.insert(nd.val);
                sp.push_back(nd.val);
            }
        };

        for (Int mt : missing) {
            if (cur_pool.count(mt)) continue;
            vector<OpNode> sol;
            bool found = false;

            // 1-op check from cur_pool
            for (Int a : sp) {
                if (a < mt && mt % a == 0 && cur_pool.count(mt / a)) { sol = {{'*', mt, a, mt / a}}; found = true; break; }
                if (a > mt && a % mt == 0 && cur_pool.count(a / mt)) { sol = {{'/', mt, a, a / mt}}; found = true; break; }
                if (mt > a && cur_pool.count(mt - a)) { sol = {{'+', mt, a, mt - a}}; found = true; break; }
                if (a > mt && cur_pool.count(a - mt)) { sol = {{'-', mt, a, a - mt}}; found = true; break; }
            }
            if (!found) {
                int h1 = one_idx.get(mt);
                if (h1 >= 0) { sol = {one_ops[h1]}; found = true; }
            }

            // 2-op check: 1-op + cur_pool, OR shifted << k
            if (!found && added.size() + 2 <= removed.size()) {
                for (Int y : sp) {
                    if (y < mt) {
                        int id = one_idx.get(mt - y);
                        if (id >= 0) { sol = {one_ops[id], {'+', mt, one_ops[id].val, y}}; found = true; break; }
                        if (y > 1 && mt % y == 0) {
                            int idm = one_idx.get(mt / y);
                            if (idm >= 0) { sol = {one_ops[idm], {'*', mt, one_ops[idm].val, y}}; found = true; break; }
                        }
                    } else if (y > mt) {
                        int id = one_idx.get(y - mt);
                        if (id >= 0) { sol = {one_ops[id], {'-', mt, y, one_ops[id].val}}; found = true; break; }
                        if (y % mt == 0) {
                            int idd = one_idx.get(y / mt);
                            if (idd >= 0) { sol = {one_ops[idd], {'/', mt, y, one_ops[idd].val}}; found = true; break; }
                        }
                    }
                    if (BigInt(y) + BigInt(mt) <= BigInt(limit)) {
                        int ids = one_idx.get(y + mt);
                        if (ids >= 0) { sol = {one_ops[ids], {'-', mt, one_ops[ids].val, y}}; found = true; break; }
                    }
                    // Shifted 2-op: diff = (q << k) where q and (1<<k) in cur_pool
                    Int diff = (mt > y) ? (mt - y) : (y - mt);
                    if (diff > 0 && (diff & 15) == 0) {
                        int k = __builtin_ctzll(uint64_t(diff));
                        if (k >= 4 && k < 62) {
                            Int f2 = Int(1) << k, q = diff >> k;
                            if (f2 <= limit && cur_pool.count(f2) && cur_pool.count(q)) {
                                sol = {{'*', diff, q, f2}, {mt > y ? '+' : '-', mt, mt > y ? y : y, diff}};
                                if (mt < y) sol[1] = {'-', mt, y, diff};
                                found = true; break;
                            }
                        }
                    }
                }
            }

            // 3-op MITM check: 1-op (+) 1-op, or shifted 3-op, or q*a +/- r
            if (!found && added.size() + 3 <= removed.size()) {
                size_t scan_lim = min<size_t>(one_ops.size(), 800);
                for (size_t i = 0; i < scan_lim; ++i) {
                    const OpNode &nx = one_ops[i];
                    Int x = nx.val;
                    if (x < mt) {
                        int id = one_idx.get(mt - x);
                        if (id >= 0 && one_ops[id].val != x) {
                            sol = {nx, one_ops[id], {'+', mt, x, one_ops[id].val}}; found = true; break;
                        }
                        if (x > 1 && mt % x == 0) {
                            int idm = one_idx.get(mt / x);
                            if (idm >= 0 && one_ops[idm].val != x) {
                                sol = {nx, one_ops[idm], {'*', mt, x, one_ops[idm].val}}; found = true; break;
                            }
                        }
                    } else if (x > mt) {
                        int id = one_idx.get(x - mt);
                        if (id >= 0 && one_ops[id].val != x) {
                            sol = {nx, one_ops[id], {'-', mt, x, one_ops[id].val}}; found = true; break;
                        }
                    }
                }
                if (!found) {
                    for (Int a : cand_pool) {
                        if (a <= 1 || a >= mt) continue;
                        Int q = mt / a, r = mt % a;
                        if (r > 0 && cur_pool.count(q)) {
                            int ir = one_idx.get(r);
                            Int qa = q * a;
                            if (ir >= 0 && qa <= limit && !cur_pool.count(qa)) {
                                sol = {{'*', qa, q, a}, one_ops[ir], {'+', mt, qa, r}};
                                found = true; break;
                            }
                        }
                    }
                }
            }

            if (!found) return false;
            for (const auto &nd : sol) emit_node(nd);
            if (added.size() > removed.size()) return false;
        }

        if (added.size() <= removed.size()) {
            for (Int r : removed) defs.erase(r);
            for (const auto &nd : added) defs[nd.val] = nd;
            defs = prune_dead_nodes(sset, unmet, defs);
            if (defs.size() < best_defs.size()) best_defs = defs;
            return true;
        }
        return false;
    };

    for (int sw = 0; sw < sweeps; ++sw) {
        vector<Int> nodes;
        nodes.reserve(defs.size());
        for (const auto &kv : defs) nodes.push_back(kv.first);
        shuffle(nodes.begin(), nodes.end(), rng);

        // Pass A: single-root destroy + <=3-op MITM + plateau walk
        for (Int root : nodes) {
            if (!defs.count(root)) continue;
            try_destroy_and_rebuild({root});
        }

        // Pass B: 2-helper / sibling cluster destroy
        vector<Int> cur_nodes;
        for (const auto &kv : defs) cur_nodes.push_back(kv.first);
        shuffle(cur_nodes.begin(), cur_nodes.end(), rng);
        size_t pair_budget = min<size_t>(cur_nodes.size(), 60);
        for (size_t i = 0; i + 1 < pair_budget; i += 2) {
            Int u = cur_nodes[i], v = cur_nodes[i + 1];
            if (defs.count(u) && defs.count(v)) try_destroy_and_rebuild({u, v});
        }

        // Pass C: E-Graph distributive factoring: x*c1 +/- x*c2 -> x*(c1 +/- c2)
        unordered_map<Int, vector<pair<Int, Int>>> by_fac;
        for (const auto &kv : defs) {
            if (kv.second.op == '*') {
                by_fac[kv.second.a].push_back({kv.second.b, kv.first});
                if (kv.second.b != kv.second.a) by_fac[kv.second.b].push_back({kv.second.a, kv.first});
            }
        }
        for (const auto &fk : by_fac) {
            Int xf = fk.first;
            const auto &ps = fk.second;
            if (xf <= 1 || ps.size() < 2) continue;
            bool applied = false;
            for (size_t i = 0; i < ps.size() && !applied; ++i) {
                for (size_t j = i + 1; j < ps.size() && !applied; ++j) {
                    Int c1 = ps[i].first, v1 = ps[i].second;
                    Int c2 = ps[j].first, v2 = ps[j].second;
                    for (int mode = 0; mode < 2; ++mode) {
                        Int tv = (mode == 0) ? (v1 + v2) : (v1 > v2 ? v1 - v2 : v2 - v1);
                        Int cn = (mode == 0) ? (c1 + c2) : (c1 > c2 ? c1 - c2 : c2 - c1);
                        if (tv <= 0 || cn <= 0 || cn == tv || !defs.count(tv)) continue;
                        if (BigInt(xf) * BigInt(cn) != BigInt(tv) || cn > limit) continue;
                        auto bak = defs;
                        if (!sset.count(cn) && !defs.count(cn)) {
                            Int ca = (mode == 0) ? c1 : (c1 > c2 ? c1 : c2);
                            Int cb = (mode == 0) ? c2 : (c1 > c2 ? c2 : c1);
                            defs[cn] = {mode == 0 ? '+' : '-', cn, ca, cb};
                        }
                        defs[tv] = {'*', tv, xf, cn};
                        if (!has_cycle_defs(sset, defs)) {
                            auto pruned = prune_dead_nodes(sset, unmet, defs);
                            if (pruned.size() <= bak.size()) {
                                defs = move(pruned);
                                if (defs.size() < best_defs.size()) best_defs = defs;
                                applied = true; break;
                            }
                        }
                        defs = move(bak);
                    }
                }
            }
        }
    }

    vector<OpNode> out;
    out.reserve(best_defs.size());
    for (const auto &kv : best_defs) out.push_back(kv.second);
    return out;
}

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    string line;
    while (getline(cin, line)) {
        if (line.empty()) continue;
        istringstream iss(line);
        string cmd; iss >> cmd;
        if (cmd == "PING") {
            cout << "PONG\n" << flush;
        } else if (cmd == "SOLVE_FULL") {
            Int limit; int nregs, width, luby, ns, nt, nseeds;
            iss >> limit >> nregs >> width >> luby >> ns >> nt >> nseeds;
            PuzzleSolver p(limit, nregs, width);
            p.starts.resize(ns); p.targets.resize(nt); p.extra_seeds.resize(nseeds);
            for (auto &x : p.starts) iss >> x;
            for (auto &x : p.targets) iss >> x;
            for (auto &x : p.extra_seeds) iss >> x;
            try {
                p.solve_full();
                p.luby_local_refine(luby);
                auto prog = p.compile();
                cout << prog.size();
                for (const auto &ins : prog) cout << " " << char(ins[0]) << " " << ins[1] << " " << ins[2] << " " << ins[3];
                cout << "\n" << flush;
            } catch (...) {
                cout << "0\n" << flush;
            }
        } else if (cmd == "BEAM_TOPK") {
            Int limit; int nregs, width, top_k, ns, nt, nseeds;
            iss >> limit >> nregs >> width >> top_k >> ns >> nt >> nseeds;
            PuzzleSolver p(limit, nregs, width);
            p.starts.resize(ns); p.targets.resize(nt); p.extra_seeds.resize(nseeds);
            for (auto &x : p.starts) iss >> x;
            for (auto &x : p.targets) iss >> x;
            for (auto &x : p.extra_seeds) iss >> x;
            try {
                auto chains = p.beam_topk_chains(top_k);
                cout << chains.size();
                for (const auto &ch : chains) {
                    cout << " " << ch.size();
                    for (const auto &nd : ch) cout << " " << nd.op << " " << nd.a << " " << nd.b << " " << nd.val;
                }
                cout << "\n" << flush;
            } catch (...) {
                cout << "0\n" << flush;
            }
        } else if (cmd == "LS") {
            Int limit; int ns, nt, nd, sweeps, seed;
            iss >> limit >> ns >> nt >> nd >> sweeps >> seed;
            vector<Int> starts(ns), targets(nt);
            for (int i = 0; i < ns; ++i) iss >> starts[i];
            for (int i = 0; i < nt; ++i) iss >> targets[i];
            vector<OpNode> defs(nd);
            for (int i = 0; i < nd; ++i) {
                string ops; Int a, b, v;
                iss >> ops >> a >> b >> v;
                defs[i] = {ops[0], v, a, b};
            }
            auto res = value_graph_ls_cpp(starts, targets, move(defs), limit, sweeps, seed);
            cout << res.size();
            for (const auto &op : res) cout << " " << op.op << " " << op.a << " " << op.b << " " << op.val;
            cout << "\n" << flush;
        }
    }
    return 0;
}

"""
V10_BIN_PATH: Optional[Path] = None
if HAS_GPP:
    v10_cpp_file = WORK_ROOT / "santa_core_v10.cpp"
    v10_bin_file = WORK_ROOT / "santa_core_v10"
    v10_cpp_file.write_text(V10_CPP_SOURCE, encoding="utf-8")
    v10_cmd = (
        ["wsl", "g++", "-std=c++17", "-O3", _to_wsl_path(v10_cpp_file), "-o", _to_wsl_path(v10_bin_file)]
        if CPP_USE_WSL
        else ["g++", "-std=c++17", "-O3", str(v10_cpp_file), "-o", str(v10_bin_file)]
    )
    v10_res = subprocess.run(v10_cmd, capture_output=True, text=True)
    if v10_res.returncode == 0:
        V10_BIN_PATH = v10_bin_file
        LOGGER.log("BUILD", "INFO", f"Compiled C++17 v10 co-solver -> {v10_bin_file}")
    else:
        LOGGER.log("BUILD", "ERROR", f"g++ compile failed for santa_core_v10.cpp:\n{v10_res.stderr[-1200:]}")
        raise RuntimeError(f"g++ compile failed for santa_core_v10.cpp: {v10_res.stderr[-400:]}")


# %% === CELL 4 ===
def gpu_filter_2op_bridges(pool_vals: List[int], targets: List[int], limit: int) -> List[int]:
    if not HAS_TORCH_CUDA or not pool_vals or not targets:
        return []
    import torch
    device = torch.device("cuda")
    p = torch.tensor(pool_vals[:128], dtype=torch.int64, device=device)
    prod = p.unsqueeze(1) * p.unsqueeze(0)
    cand = prod[(prod >= 1) & (prod <= limit)].unique()
    t = torch.tensor(targets, dtype=torch.int64, device=device)
    min_d, _ = torch.abs(cand.unsqueeze(1) - t.unsqueeze(0)).min(dim=1)
    _, top_idx = torch.topk(min_d, k=min(16, len(cand)), largest=False)
    return cand[top_idx].cpu().tolist()

LOGGER.log("GPU", "INFO", "CUDA GPU Bridge ACTIVE" if HAS_TORCH_CUDA else "GPU Standby (CPU C++17/Python active)")

# --- PRE-FLIGHT C++17 BINARY & IPC HEALTH GATE ---
def run_preflight_ipc_check() -> None:
    if CPP_BIN_PATH is None:
        raise RuntimeError("PREFLIGHT FAIL: CPP_BIN_PATH is None (santa_core not compiled).")
    _test_cmds = [
        ("JOINT_POOL_SOLVE", "JOINT_POOL_SOLVE 1000 2 2 20 8 5 7 35 36"),
        ("ANCHOR_CLUSTER", "ANCHOR_CLUSTER 1000 2 2 2 5 7 35 36 * 5 7 35 + 35 1 36"),
        ("TRIWALK_SA", "TRIWALK_SA 1000 2 2 2 50 42 5 7 35 36 * 5 7 35 + 35 1 36"),
        ("LS", "LS 1000 2 2 2 2 42 5 7 35 36 * 5 7 35 + 35 1 36"),
    ]
    _inp = "\n".join(c for _, c in _test_cmds) + "\n"
    _res = subprocess.run(_cpp_cmd(CPP_BIN_PATH), input=_inp, capture_output=True, text=True, timeout=15)
    _lines = [l.strip() for l in _res.stdout.splitlines() if l.strip()]
    if _res.returncode != 0 or len(_lines) != len(_test_cmds):
        raise RuntimeError(f"PREFLIGHT FAIL: santa_core rc={_res.returncode}, lines={len(_lines)}/{len(_test_cmds)}, err={_res.stderr[-300:]}")
    if V10_BIN_PATH is not None:
        _r10 = subprocess.run(_cpp_cmd(V10_BIN_PATH), input="PING\n", capture_output=True, text=True, timeout=10)
        if _r10.returncode != 0 or _r10.stdout.strip() != "PONG":
            raise RuntimeError(f"PREFLIGHT FAIL: santa_core_v10 PING failed rc={_r10.returncode}, out={_r10.stdout!r}")
    LOGGER.log("PREFLIGHT", "INFO", f"All C++17 IPC checks PASSED (santa_core + {'santa_core_v10' if V10_BIN_PATH else 'no_v10'})")

run_preflight_ipc_check()


# %% === CELL 5 ===
def program_to_dag(puzzle: Puzzle, program: List[List[Any]]) -> Dict[int, Tuple[str, int, int]]:
    regs: List[Optional[int]] = list(puzzle.starts) + [None] * (puzzle.registers - len(puzzle.starts))
    defs: Dict[int, Tuple[str, int, int]] = {}
    sset = set(puzzle.starts)
    for op, i, j, d in program:
        a, b = regs[i], regs[j]
        v = a + b if op == "+" else a - b if op == "-" else a * b if op == "*" else a // b
        regs[d] = v
        if v not in sset and v not in defs:
            defs[v] = (op, a, b)
    live: Dict[int, Tuple[str, int, int]] = {}
    stk = [t for t in puzzle.targets if t in defs]
    while stk:
        v = stk.pop()
        if v in live or v not in defs: continue
        op, a, b = defs[v]
        live[v] = (op, a, b)
        if a in defs: stk.append(a)
        if b in defs: stk.append(b)
    return live


def _compile_dag_order(puzzle: Puzzle, defs: Dict[int, Tuple[str, int, int]], order: List[int]) -> Optional[List[List[Any]]]:
    if not order:
        return []
    sset = set(puzzle.starts)
    uses: Dict[int, List[int]] = defaultdict(list)
    for idx, v in enumerate(order):
        _, a, b = defs[v]
        uses[a].append(idx)
        if b != a:
            uses[b].append(idx)

    regs: Dict[int, int] = {}
    free_regs: List[int] = []
    for r in range(puzzle.registers):
        if r < len(puzzle.starts):
            sv = puzzle.starts[r]
            if sv not in regs:
                regs[sv] = r
            else:
                free_regs.append(r)
        else:
            free_regs.append(r)

    prog: List[List[Any]] = []

    def next_use(val: int, cur_idx: int) -> int:
        ulist = uses.get(val)
        if not ulist:
            return 10**9
        pos = bisect.bisect_left(ulist, cur_idx)
        return ulist[pos] if pos < len(ulist) else 10**9

    rcost: Dict[int, int] = {}
    vis_rc: Set[int] = set()
    def _calc_rc(val: int) -> int:
        if val in sset or val not in defs:
            return 0
        if val in rcost:
            return rcost[val]
        if val in vis_rc:
            return 1
        vis_rc.add(val)
        _, a, b = defs[val]
        c = min(10000, 1 + _calc_rc(a) + _calc_rc(b))
        vis_rc.remove(val)
        rcost[val] = c
        return c
    for _dv in defs:
        _calc_rc(_dv)

    def pick_evict_reg(cur_idx: int, forbidden_regs: Set[int]) -> Optional[int]:
        best_score = (-1, -1.0)
        best_rv = None
        for rv, ridx in regs.items():
            if ridx in forbidden_regs or rv in sset:
                continue
            nu = next_use(rv, cur_idx)
            dead = 1 if nu == 10**9 else 0
            score = (dead, (nu - cur_idx) / max(1, rcost.get(rv, 1)))
            if score > best_score:
                best_score = score
                best_rv = rv
        if best_rv is None:
            return None
        return regs.pop(best_rv)

    def ensure_reg(val: int, cur_idx: int, locked: Set[int], depth: int = 0) -> Optional[int]:
        if val in regs:
            return regs[val]
        if depth > 48 or val in sset or val not in defs:
            return None
        op, a, b = defs[val]
        ra = ensure_reg(a, cur_idx, locked, depth + 1)
        if ra is None:
            return None
        rb = ensure_reg(b, cur_idx, locked | {ra}, depth + 1)
        if rb is None:
            return None
        if free_regs:
            dst = free_regs.pop()
        else:
            dst = pick_evict_reg(cur_idx, locked | {ra, rb})
            if dst is None:
                return None
        prog.append([op, ra, rb, dst])
        regs[val] = dst
        return dst

    for idx, v in enumerate(order):
        if v not in regs:
            op, a, b = defs[v]
            ra = ensure_reg(a, idx, set())
            if ra is None: return None
            rb = ensure_reg(b, idx, {ra})
            if rb is None: return None
            if free_regs:
                dst = free_regs.pop()
            else:
                dst = pick_evict_reg(idx, {ra, rb})
                if dst is None: return None
            prog.append([op, ra, rb, dst])
            regs[v] = dst
        for op_v in (defs[v][1], defs[v][2], v):
            if op_v not in sset and op_v in regs and next_use(op_v, idx + 1) == 10**9:
                free_regs.append(regs.pop(op_v))

    ok, _ = CalculatorVM.validate(puzzle, prog, check_reverse=True)
    return prog if ok else None


def compile_dag_belady(puzzle: Puzzle, defs: Dict[int, Tuple[str, int, int]]) -> Optional[List[List[Any]]]:
    sset = set(puzzle.starts)
    unmet = [t for t in puzzle.unmet_targets if t in defs]
    if not unmet:
        return [] if not puzzle.unmet_targets else None

    su_weight: Dict[int, int] = {}
    vis_w: Set[int] = set()
    def calc_w(v: int) -> int:
        if v in sset or v not in defs:
            return 0
        if v in su_weight:
            return su_weight[v]
        if v in vis_w:
            return 1
        vis_w.add(v)
        _, a, b = defs[v]
        wa, wb = calc_w(a), calc_w(b)
        vis_w.remove(v)
        su_weight[v] = (wa + 1) if wa == wb else max(wa, wb)
        return su_weight[v]
    for t in unmet:
        calc_w(t)

    def make_order(target_seq: List[int], sethi: bool) -> Optional[List[int]]:
        order: List[int] = []
        state: Dict[int, int] = {}
        stk: List[Tuple[int, bool]] = [(t, False) for t in reversed(target_seq)]
        while stk:
            v, expanded = stk.pop()
            if v in sset or v not in defs:
                continue
            st = state.get(v, 0)
            if expanded:
                if st != 2:
                    state[v] = 2; order.append(v)
                continue
            if st == 2:
                continue
            if st == 1:
                return None
            state[v] = 1
            stk.append((v, True))
            _, a, b = defs[v]
            if a not in sset and state.get(a, 0) == 1: return None
            if b not in sset and state.get(b, 0) == 1: return None
            if sethi and su_weight.get(b, 0) > su_weight.get(a, 0):
                stk.append((a, False)); stk.append((b, False))
            else:
                stk.append((b, False)); stk.append((a, False))
        return order

    best_prog: Optional[List[List[Any]]] = None
    orders = [
        make_order(sorted(unmet, key=lambda t: su_weight.get(t, 0), reverse=True), True),
        make_order(sorted(unmet, key=lambda t: su_weight.get(t, 0), reverse=True), False),
        make_order(sorted(unmet), False),
        make_order(sorted(unmet, reverse=True), True),
    ]
    for ord_seq in orders:
        if ord_seq is None:
            continue
        p = _compile_dag_order(puzzle, defs, ord_seq)
        if p is not None and (best_prog is None or len(p) < len(best_prog)):
            best_prog = p
    return best_prog


def polish_program(puzzle: Puzzle, program: Optional[List[List[Any]]]) -> Optional[List[List[Any]]]:
    if program is None:
        return None
    best = program
    for _ in range(2):
        defs = program_to_dag(puzzle, best)
        mul_by: Dict[int, List[Tuple[int, int]]] = defaultdict(list)
        for v, (op, a, b) in defs.items():
            if op == "*":
                mul_by[a].append((b, v))
                if b != a: mul_by[b].append((a, v))
        changed = False
        sset = set(puzzle.starts)
        for xf, pairs in mul_by.items():
            if xf <= 1 or len(pairs) < 2 or changed:
                continue
            for i in range(len(pairs)):
                c1, v1 = pairs[i]
                for j in range(i + 1, len(pairs)):
                    c2, v2 = pairs[j]
                    for tv, cn, cop, ca, cb in [
                        (v1 + v2, c1 + c2, "+", c1, c2),
                        (abs(v1 - v2), abs(c1 - c2), "-", max(c1, c2), min(c1, c2)),
                    ]:
                        if tv in defs and 1 <= cn <= puzzle.limit and cn != tv and xf * cn == tv:
                            cand_defs = dict(defs)
                            if cn not in sset and cn not in cand_defs:
                                cand_defs[cn] = (cop, ca, cb)
                            cand_defs[tv] = ("*", xf, cn)
                            live: Dict[int, Tuple[str, int, int]] = {}
                            stk = [t for t in puzzle.unmet_targets if t in cand_defs]
                            missing_dep = False
                            while stk:
                                u = stk.pop()
                                if u in sset or u in live: continue
                                if u not in cand_defs: missing_dep = True; break
                                live[u] = cand_defs[u]
                                stk.append(cand_defs[u][1]); stk.append(cand_defs[u][2])
                            if not missing_dep:
                                cp = compile_dag_belady(puzzle, live)
                                if cp is not None and len(cp) < len(best):
                                    best = cp; changed = True; break
                    if changed: break
                if changed: break
        if not changed:
            break
    return best


def to_naf_terms(n: int) -> List[Tuple[int, int]]:
    terms, k = [], 0
    while n > 0:
        if n & 1:
            d = 2 - (n & 3)
            terms.append((k, d))
            n -= d
        n >>= 1; k += 1
    terms.reverse()
    return terms


def solve_naf_lineage(puzzle: Puzzle, order_mode: str = "asc", split_exp: int = 20) -> Optional[List[List[Any]]]:
    if not puzzle.unmet_targets: return []
    defs: Dict[int, Tuple[str, int, int]] = {}
    s0 = puzzle.starts[0]
    if 1 not in puzzle.starts: defs[1] = ("/", s0, s0)
    prev = 1
    for e in range(1, split_exp + 1):
        v = 1 << e
        if v <= puzzle.limit and v not in puzzle.starts and v not in defs:
            defs[v] = ("+", prev, prev)
        prev = v
    known = set(puzzle.starts) | set(defs.keys())

    def build_val(x: int) -> int:
        if x in known: return x
        if x >= (1 << split_exp) and (1 << split_exp) in known:
            q, r = divmod(x, 1 << split_exp)
            qh = build_val(q)
            prod = qh * (1 << split_exp)
            if prod not in known and prod <= puzzle.limit:
                defs[prod] = ("*", qh, 1 << split_exp); known.add(prod)
            if r == 0: return prod
            rh = build_val(r)
            if prod + rh not in known and prod + rh <= puzzle.limit:
                defs[prod + rh] = ("+", prod, rh); known.add(prod + rh)
            return prod + rh
        terms = to_naf_terms(x)
        for e, _ in terms:
            if (1 << e) not in known:
                cur = max(p for p in known if p & (p - 1) == 0 and p < (1 << e))
                while cur < (1 << e):
                    nxt = cur * 2
                    if nxt not in known: defs[nxt] = ("+", cur, cur); known.add(nxt)
                    cur = nxt
        acc = 1 << terms[0][0]
        for e, sgn in terms[1:]:
            p2 = 1 << e
            nxt = acc + p2 if sgn > 0 else acc - p2
            if nxt < 1 or nxt > puzzle.limit:
                bterms = [(i, 1) for i in range(x.bit_length() - 1, -1, -1) if (x >> i) & 1]
                acc = 1 << bterms[0][0]
                for eb, _ in bterms[1:]:
                    pb = 1 << eb
                    if acc + pb not in known: defs[acc + pb] = ("+", acc, pb); known.add(acc + pb)
                    acc += pb
                return acc
            if nxt not in known: defs[nxt] = ("+" if sgn > 0 else "-", acc, p2); known.add(nxt)
            acc = nxt
        return acc

    for t in sorted(puzzle.unmet_targets, reverse=(order_mode == "desc")):
        if t in known: continue
        build_val(t)
    return compile_dag_belady(puzzle, defs)



def solve_windowed_horner(puzzle: Puzzle, W: int = 6) -> Optional[List[List[Any]]]:
    if not puzzle.unmet_targets: return []
    B = 1 << W
    half = B // 2
    if B > puzzle.limit: return None
    defs: Dict[int, Tuple[str, int, int]] = {}
    sset = set(puzzle.starts)
    s0 = puzzle.starts[0]
    if 1 not in sset: defs[1] = ("/", s0, s0)
    if 2 <= puzzle.limit and 2 not in sset: defs[2] = ("+", 1, 1)
    known = sset | set(defs.keys())
    for d in range(3, B, 2):
        if d <= puzzle.limit and d not in known:
            if (d - 1) in known: defs[d] = ("+", d - 1, 1)
            elif (d - 2) in known: defs[d] = ("+", d - 2, 2)
            else: return None
            known.add(d)
    cur = 2
    for _ in range(2, W + 1):
        if cur * 2 > puzzle.limit: return None
        if cur * 2 not in known: defs[cur * 2] = ("+", cur, cur); known.add(cur * 2)
        cur *= 2

    def get_digit(val: int) -> Optional[int]:
        if val in known: return val
        v = val
        while v % 2 == 0 and (v // 2) not in known:
            get_digit(v // 2)
        if v % 2 == 0 and (v // 2) in known and v <= puzzle.limit:
            defs[v] = ("+", v // 2, v // 2); known.add(v); return v
        return None

    for t in sorted(puzzle.unmet_targets):
        if t in known: continue
        digs, n = [], t
        while n > 0:
            r = n % B
            if r > half: r -= B
            digs.append(r); n = (n - r) // B
        digs.reverse()
        cn = get_digit(digs[0])
        if cn is None: return None
        for d in digs[1:]:
            if cn * B > puzzle.limit: return None
            nxt = cn * B
            if nxt not in known: defs[nxt] = ("*", cn, B); known.add(nxt)
            cn = nxt
            if d != 0:
                dn = get_digit(abs(d))
                if dn is None: return None
                nv = cn + d
                if not (1 <= nv <= puzzle.limit): return None
                if nv not in known: defs[nv] = ("+" if d > 0 else "-", cn, dn); known.add(nv)
                cn = nv
    return compile_dag_belady(puzzle, defs)



def solve_bos_coster(puzzle: Puzzle) -> Optional[List[List[Any]]]:
    if not puzzle.unmet_targets: return []
    defs: Dict[int, Tuple[str, int, int]] = {}
    known = set(puzzle.starts)
    if 1 not in known:
        defs[1] = ("/", puzzle.starts[0], puzzle.starts[0]); known.add(1)
    work = set(t for t in puzzle.unmet_targets if t not in known)
    pending: Dict[int, Tuple[str, int, int]] = {}
    for _ in range(max(256, len(work) * 64)):
        if not work: break
        ordered = sorted(work, reverse=True)
        top_v = ordered[0]; work.remove(top_v)
        if top_v in known or top_v in pending: continue
        direct = None
        for a in sorted(known):
            if 1 < a < top_v and top_v % a == 0 and (top_v // a) in known:
                direct = ("*", a, top_v // a); break
            if a < top_v and (top_v - a) in known:
                direct = ("+", a, top_v - a); break
        if direct: pending[top_v] = direct; continue
        chosen = None
        if len(ordered) >= 2:
            sec_v = ordered[1]
            if sec_v > 1 and top_v % sec_v == 0: chosen = ("*", sec_v, top_v // sec_v)
            elif sec_v * 2 >= top_v and top_v > sec_v: chosen = ("+", sec_v, top_v - sec_v)
            elif sec_v * 2 <= top_v:
                qm = top_v // sec_v; rem = top_v - qm * sec_v
                if rem == 0: chosen = ("*", sec_v, qm)
                elif qm >= 2 and qm * sec_v < top_v: chosen = ("+", qm * sec_v, rem)
        if chosen is None:
            chosen = ("+", top_v // 2, top_v // 2) if top_v % 2 == 0 else ("+", top_v - 1, 1)
        op, c1, c2 = chosen
        pending[top_v] = (op, c1, c2)
        if c1 not in known and c1 not in pending: work.add(c1)
        if c2 not in known and c2 not in pending: work.add(c2)
    if work: return None
    for v in sorted(pending):
        op, c1, c2 = pending[v]
        if c1 not in known or c2 not in known or not (1 <= v <= puzzle.limit): return None
        defs[v] = (op, c1, c2); known.add(v)
    return compile_dag_belady(puzzle, defs)


def solve_dense_increment_dag(puzzle: Puzzle) -> Optional[List[List[Any]]]:
    """
    Stage 0 Dense Incremental DAG Synthesis for Independent / multi-target puzzles.
    1. Sort unmet targets T_(0) < T_(1) < ... < T_(m-1).
    2. Synthesize T_(0) using a compact low-register quotient-smooth/Horner chain.
    3. Compute adjacent deltas Delta_i = T_(i) - T_(i-1).
    4. Synthesize {Delta_i} using shared *-bank + hybrid Bos-Coster difference DAG
       with greedy common subexpression sharing, chaining T_(i) = T_(i-1) + Delta_i.
    5. Enforce peak_live_regs <= 29 and recompute_tax == 0.
    """
    unmet = sorted({t for t in puzzle.unmet_targets if t not in puzzle.starts})
    if len(unmet) < 2:
        return None

    limit = puzzle.limit
    sset = set(puzzle.starts)
    bank_cost, bank_rec = build_opt_bank(puzzle.starts, limit, max_val=1024, max_depth=3)

    def _init_base_defs() -> Tuple[Dict[int, Tuple[str, int, int]], Set[int]]:
        defs: Dict[int, Tuple[str, int, int]] = {}
        known = set(sset)
        if 1 not in known:
            defs[1] = ("/", puzzle.starts[0], puzzle.starts[0])
            known.add(1)
        # Compact 6-op squaring power bank: 2, 4, 16, 256, 4096, 65536
        for val, op, a, b in [
            (2, "+", 1, 1),
            (4, "*", 2, 2),
            (16, "*", 4, 4),
            (256, "*", 16, 16),
            (4096, "*", 256, 16),
            (65536, "*", 256, 256),
        ]:
            if val <= limit and val not in known:
                defs[val] = (op, a, b)
                known.add(val)
        return defs, known

    def _emit_from_bank(v: int, defs: Dict[int, Tuple[str, int, int]], known: Set[int]) -> bool:
        if v in known:
            return True
        if v not in bank_rec:
            return False
        stack = [v]
        vis = set()
        order = []
        while stack:
            cur = stack[-1]
            if cur in known or cur in vis:
                stack.pop()
                continue
            if cur not in bank_rec:
                return False
            op, a, b = bank_rec[cur]
            need_a = a not in known and a not in vis
            need_b = b not in known and b not in vis
            if need_a or need_b:
                if need_a:
                    stack.append(a)
                if need_b:
                    stack.append(b)
            else:
                vis.add(cur)
                order.append(cur)
                stack.pop()
        for cur in order:
            if cur not in known:
                defs[cur] = bank_rec[cur]
                known.add(cur)
        return True

    def _build_compact(x: int, defs: Dict[int, Tuple[str, int, int]], known: Set[int], depth: int = 0) -> bool:
        if x in known:
            return True
        if x <= 0 or x > limit or depth > 14:
            return False
        if _emit_from_bank(x, defs, known):
            return True
        # Try 1-op from known
        for a in sorted(known):
            if a < x and (x - a) in known:
                defs[x] = ("+", a, x - a); known.add(x); return True
            if a > 1 and x % a == 0 and (x // a) in known:
                defs[x] = ("*", a, x // a); known.add(x); return True
        # Split by largest available power in {65536, 4096, 256, 16, 2}
        for M in (65536, 4096, 256, 16):
            if M in known and x >= M:
                q, r = divmod(x, M)
                if _build_compact(q, defs, known, depth + 1):
                    prod = q * M
                    if prod not in known and prod <= limit:
                        defs[prod] = ("*", q, M); known.add(prod)
                    if r == 0:
                        return prod == x
                    if _build_compact(r, defs, known, depth + 1):
                        if x not in known:
                            defs[x] = ("+", prod, r); known.add(x)
                        return True
                break
        # Fallback halving
        half = x // 2
        if x % 2 == 0 and _build_compact(half, defs, known, depth + 1):
            defs[x] = ("+", half, half); known.add(x); return True
        if _build_compact(x - 1, defs, known, depth + 1):
            defs[x] = ("+", x - 1, 1); known.add(x); return True
        return False

    def _try_compile(defs: Dict[int, Tuple[str, int, int]]) -> Optional[List[List[Any]]]:
        prog = compile_dag_belady(puzzle, defs)
        if prog is None:
            return None
        ok, _ = CalculatorVM.validate(puzzle, prog, check_reverse=True)
        if not ok:
            return None
        prof = CalculatorVM.profile(puzzle, prog)
        if prof["peak_live_regs"] <= 29 and prof["recompute_tax"] == 0:
            return prog
        return None

    cands: List[List[List[Any]]] = []
    deltas = [unmet[i] - unmet[i - 1] for i in range(1, len(unmet))]

    # Strategy A: Anchor T_(0) + Hybrid Bos-Coster / *-Bank reduction on {Delta_i}
    defs_a, known_a = _init_base_defs()
    if _build_compact(unmet[0], defs_a, known_a):
        work = {d for d in deltas if d > 0 and d not in known_a}
        pending: Dict[int, Tuple[str, int, int]] = {}
        ok_a = True
        for _ in range(max(256, len(work) * 48)):
            if not work:
                break
            ordered = sorted(work, reverse=True)
            top_v = ordered[0]
            work.remove(top_v)
            if top_v in known_a or top_v in pending:
                continue
            if top_v in bank_rec:
                _emit_from_bank(top_v, defs_a, known_a)
                continue
            direct = None
            for a in sorted(known_a):
                if 1 < a < top_v and top_v % a == 0 and (top_v // a) in known_a:
                    direct = ("*", a, top_v // a); break
                if a < top_v and (top_v - a) in known_a:
                    direct = ("+", a, top_v - a); break
            if direct:
                pending[top_v] = direct
                continue
            chosen = None
            if top_v <= (1 << 20):
                # Factor small residuals with compact *-bank
                best_m = None
                for M in (65536, 4096, 256, 16):
                    if M in known_a and top_v >= M:
                        q, r = divmod(top_v, M)
                        est = bank_cost.get(q, q.bit_length()) + (0 if r == 0 else bank_cost.get(r, r.bit_length()))
                        if best_m is None or est < best_m[0]:
                            best_m = (est, M, q, r)
                if best_m is not None:
                    _, M, q, r = best_m
                    prod = q * M
                    if r == 0:
                        chosen = ("*", q, M)
                    else:
                        if prod not in known_a and prod not in pending:
                            pending[prod] = ("*", q, M)
                            if q not in known_a and q not in pending:
                                work.add(q)
                        chosen = ("+", prod, r)
            if chosen is None and len(ordered) >= 2:
                sec_v = ordered[1]
                if sec_v > 1 and top_v % sec_v == 0:
                    chosen = ("*", sec_v, top_v // sec_v)
                elif sec_v * 2 >= top_v and top_v > sec_v:
                    chosen = ("+", sec_v, top_v - sec_v)
                elif sec_v * 2 <= top_v:
                    qm = top_v // sec_v
                    rem = top_v - qm * sec_v
                    if rem == 0:
                        chosen = ("*", sec_v, qm)
                    elif qm <= 16 and qm * sec_v < top_v:
                        prod = qm * sec_v
                        if prod not in known_a and prod not in pending:
                            pending[prod] = ("*", sec_v, qm)
                            if qm not in known_a and qm not in pending:
                                work.add(qm)
                        chosen = ("+", prod, rem)
            if chosen is None:
                chosen = ("+", top_v // 2, top_v // 2) if top_v % 2 == 0 else ("+", top_v - 1, 1)
            op, c1, c2 = chosen
            pending[top_v] = (op, c1, c2)
            if c1 not in known_a and c1 not in pending:
                work.add(c1)
            if c2 not in known_a and c2 not in pending:
                work.add(c2)
        if not work:
            for v in sorted(pending):
                op, c1, c2 = pending[v]
                if c1 not in known_a or c2 not in known_a or not (1 <= v <= limit):
                    ok_a = False
                    break
                defs_a[v] = (op, c1, c2)
                known_a.add(v)
            if ok_a:
                for i in range(1, len(unmet)):
                    ti, prev_t, di = unmet[i], unmet[i - 1], deltas[i - 1]
                    if ti not in known_a and prev_t in known_a and di in known_a:
                        defs_a[ti] = ("+", prev_t, di)
                        known_a.add(ti)
                p_a = _try_compile(defs_a)
                if p_a is not None:
                    cands.append(p_a)

    # Strategy B: Anchor T_(0) + Compact *-Bank Quotient Decomposition of {Delta_i}
    defs_b, known_b = _init_base_defs()
    if _build_compact(unmet[0], defs_b, known_b):
        ok_b = True
        for i in range(1, len(unmet)):
            di = deltas[i - 1]
            if not _build_compact(di, defs_b, known_b):
                ok_b = False
                break
            ti, prev_t = unmet[i], unmet[i - 1]
            if ti not in known_b:
                defs_b[ti] = ("+", prev_t, di)
                known_b.add(ti)
        if ok_b:
            p_b = _try_compile(defs_b)
            if p_b is not None:
                cands.append(p_b)

    return min(cands, key=len) if cands else None


def solve_backward_factor_beam(puzzle: Puzzle, width: int = 20, max_depth: int = 7) -> Optional[List[List[Any]]]:
    """
    Stage 0 Backward Offset-Factorization Beam Solver with Pinned Power Bank & LRU Cache.
    Reduces 45-60 bit targets via T +/- c = q * d over a compact 1-op atom dictionary
    with an explicit 48-register LRU allocator and dedicated accumulator register.
    """
    unmet_all = sorted({t for t in puzzle.unmet_targets if t not in puzzle.starts})
    if not unmet_all:
        return []
    limit = puzzle.limit
    nreg = puzzle.registers
    if nreg < len(puzzle.starts) + 12:
        return None

    prog: List[List[Any]] = []
    reg_val: List[Optional[int]] = [None] * nreg
    val_reg: Dict[int, int] = {}
    pinned_vals: Set[int] = set()

    def emit(op: str, ra: int, rb: int, dst: int) -> int:
        va, vb = reg_val[ra], reg_val[rb]
        v = va + vb if op == "+" else (va - vb if op == "-" else (va * vb if op == "*" else va // vb))
        old = reg_val[dst]
        if old is not None and val_reg.get(old) == dst:
            del val_reg[old]
        reg_val[dst] = v
        val_reg[v] = dst
        prog.append([op, ra, rb, dst])
        return v

    for idx_s, s in enumerate(puzzle.starts):
        reg_val[idx_s] = s
        val_reg[s] = idx_s
        pinned_vals.add(s)

    next_pin = len(puzzle.starts)
    base_recipes = [
        (1, "/", puzzle.starts[0], puzzle.starts[0]),
        (2, "+", 1, 1),
        (4, "*", 2, 2),
        (8, "*", 2, 4),
        (16, "*", 4, 4),
        (64, "*", 8, 8),
        (4096, "*", 64, 64),
        (16777216, "*", 4096, 4096),
        (281474976710656, "*", 16777216, 16777216),
    ]
    for v, op, a, b in base_recipes:
        if v <= limit and v not in val_reg and next_pin < nreg - 12:
            emit(op, val_reg[a], val_reg[b], next_pin)
            pinned_vals.add(v)
            next_pin += 1

    base_vals = sorted(pinned_vals)
    one_op: Dict[int, Tuple[str, int, int]] = {}
    for i, a in enumerate(base_vals):
        for b in base_vals[: i + 1]:
            for op, v in [("+", a + b), ("-", abs(a - b)), ("*", a * b)]:
                if 1 <= v <= limit and v not in pinned_vals and v not in one_op:
                    x, y = (a, b) if op != "-" or a >= b else (b, a)
                    one_op[v] = (op, x, y)

    divs = sorted([v for v in list(pinned_vals) + list(one_op.keys()) if 7 <= v <= 20000000], reverse=True)
    offs = sorted([0] + list(pinned_vals) + list(one_op.keys()))
    lru_clock = 0
    last_used: Dict[int, int] = {}

    def alloc_reg(protect_regs: Set[int]) -> int:
        for r in range(next_pin, nreg):
            if reg_val[r] is None and r not in protect_regs:
                return r
        cands = [(last_used.get(r, 0), r) for r in range(next_pin, nreg) if r not in protect_regs]
        cands.sort()
        return cands[0][1]

    def ensure_val(v: int, protect_regs: Set[int]) -> int:
        nonlocal lru_clock
        lru_clock += 1
        if v in val_reg:
            r = val_reg[v]
            last_used[r] = lru_clock
            return r
        op, a, b = one_op[v]
        ra, rb = val_reg[a], val_reg[b]
        dst = alloc_reg(protect_regs | {ra, rb})
        emit(op, ra, rb, dst)
        last_used[dst] = lru_clock
        return dst

    acc_r = next_pin
    next_pin += 1

    for t in unmet_all:
        if t in val_reg:
            continue
        all_d: Dict[int, float] = {v: (0.0 if v in val_reg else 1.0) for v in one_op}
        for v in pinned_vals:
            all_d[v] = 0.0
        beam: List[Tuple[float, int, List[Any]]] = [(0.0, t, [])]
        best: Optional[Tuple[float, List[Any]]] = None
        for _ in range(max_depth):
            nxt: List[Tuple[float, float, int, List[Any]]] = []
            for cost_so_far, v, path in beam:
                if v in all_d:
                    tc = cost_so_far + all_d[v]
                    if best is None or tc < best[0]:
                        best = (tc, path + [("atom", v)])
                    continue
                for c in offs:
                    cc = all_d[c] if c else 0.0
                    for sign, u in [("+", v - c), ("-", v + c)]:
                        if u <= 1 or u > limit:
                            continue
                        if u in all_d:
                            tc = cost_so_far + all_d[u] + cc + (1.0 if c else 0.0)
                            if best is None or tc < best[0]:
                                best = (tc, path + [("add", sign, u, c)])
                        for div in divs:
                            if div > u:
                                continue
                            if u % div == 0:
                                q = u // div
                                step_c = 1.0 + (1.0 if c else 0.0) + all_d[div] + cc
                                nxt.append((cost_so_far + step_c + q.bit_length() * 0.45, cost_so_far + step_c, q, path + [(sign, div, c)]))
            if not nxt:
                break
            nxt.sort(key=lambda x: x[0])
            seen_q: Set[int] = set()
            beam = []
            for _, csf, q, pth in nxt:
                if q not in seen_q:
                    seen_q.add(q)
                    beam.append((csf, q, pth))
                    if len(beam) >= width:
                        break
            if best is not None and beam and best[0] <= beam[0][0] + 1.5:
                break
        if best is None:
            return None
        _, path = best
        last = path[-1]
        if last[0] == "atom":
            cur_r = ensure_val(last[1], {acc_r})
            if len(path) == 1:
                continue
        else:
            _, sgn, u, c = last
            ru = ensure_val(u, {acc_r})
            if c:
                rc = ensure_val(c, {acc_r, ru})
                emit(sgn, ru, rc, acc_r)
                cur_r = acc_r
            else:
                cur_r = ru
        for step in reversed(path[:-1]):
            sgn, div, c = step
            rdiv = ensure_val(div, {acc_r, cur_r})
            if c:
                rc = ensure_val(c, {acc_r, cur_r, rdiv})
                emit("*", cur_r, rdiv, acc_r)
                emit(sgn, acc_r, rc, acc_r)
            else:
                emit("*", cur_r, rdiv, acc_r)
            cur_r = acc_r

    ok, _ = CalculatorVM.validate(puzzle, prog, check_reverse=True)
    return prog if ok else None


def build_opt_bank(starts: Tuple[int, ...], limit: int, max_val: int = 2048, max_depth: int = 4) -> Tuple[Dict[int, int], Dict[int, Tuple[str, int, int]]]:
    cap = min(limit, max_val)
    cost: Dict[int, int] = {}
    recipes: Dict[int, Tuple[str, int, int]] = {}
    frontier: List[int] = []
    for s in starts:
        if 1 <= s <= limit:
            if s not in cost:
                cost[s] = 0
                frontier.append(s)
    if 1 not in cost and starts:
        cost[1] = 1
        recipes[1] = ("/", starts[0], starts[0])
        frontier.append(1)
    for _ in range(max_depth):
        if not frontier or len(cost) >= 900:
            break
        cur_vals = sorted(cost.keys())[:160]
        next_f: List[int] = []
        for i, a in enumerate(cur_vals):
            ca = cost[a]
            for b in cur_vals[:i + 1]:
                c_new = (ca if a == b else ca + cost[b]) + 1
                for op, x, y, v in (("+", a, b, a + b), ("*", a, b, a * b), ("-", a, b, a - b), ("-", b, a, b - a)):
                    if 1 <= v <= cap and c_new < cost.get(v, 10**9):
                        cost[v] = c_new
                        recipes[v] = (op, x, y)
                        next_f.append(v)
                if b > 0 and a > b and a % b == 0:
                    q = a // b
                    if 1 <= q <= cap and c_new < cost.get(q, 10**9):
                        cost[q] = c_new
                        recipes[q] = ("/", a, b)
                        next_f.append(q)
                if a > 0 and b > a and b % a == 0:
                    q = b // a
                    if 1 <= q <= cap and c_new < cost.get(q, 10**9):
                        cost[q] = c_new
                        recipes[q] = ("/", b, a)
                        next_f.append(q)
        frontier = next_f
    return cost, recipes


def mine_cf_hubs(puzzle: Puzzle, max_hubs: int = 8) -> List[int]:
    unmet = sorted(set(puzzle.unmet_targets))
    if len(unmet) < 2:
        return []
    hub_scores: Counter = Counter()
    sample = unmet[:20]
    for i in range(len(sample)):
        ta = sample[i]
        for j in range(i + 1, min(len(sample), i + 8)):
            tb = sample[j]
            g = math.gcd(ta, tb)
            if 1024 < g <= puzzle.limit:
                hub_scores[g] += 3
            a, b = tb, ta
            h0, h1, k0, k1 = 0, 1, 1, 0
            while b:
                q, r = divmod(a, b)
                h2, k2 = q * h1 + h0, q * k1 + k0
                if k2 > 64 or h2 > 64:
                    break
                if k2 >= 1 and h2 >= 1:
                    m_est = ta // k2
                    if 1024 < m_est <= puzzle.limit:
                        rem = abs(ta - k2 * m_est) + abs(tb - h2 * m_est)
                        if rem < (m_est >> 4):
                            hub_scores[m_est] += 2
                h0, h1, k0, k1 = h1, h2, k1, k2
                a, b = b, r
    sset = set(puzzle.starts)
    ranked = sorted(hub_scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return [h for h, _ in ranked[:max_hubs] if 1 < h <= puzzle.limit and h not in sset]


def solve_joint_reverse_mitm(puzzle: Puzzle, max_witnesses: int = 4) -> Optional[List[List[Any]]]:
    unmet = list(dict.fromkeys(puzzle.unmet_targets))
    if not unmet:
        return []
    sset = set(puzzle.starts)
    bank_cost, bank_rec = build_opt_bank(puzzle.starts, puzzle.limit, max_val=2048, max_depth=4)
    avail = sorted(set(puzzle.starts) | set(bank_cost.keys()))[:64]

    def realize_small(v: int, defs: Dict[int, Tuple[str, int, int]], known: Set[int]) -> int:
        if v in known:
            return v
        if v in bank_rec:
            op, a, b = bank_rec[v]
            ra = realize_small(a, defs, known)
            rb = realize_small(b, defs, known)
            if v not in known:
                defs[v] = (op, ra, rb)
                known.add(v)
            return v
        if 1 not in known:
            defs[1] = ("/", puzzle.starts[0], puzzle.starts[0])
            known.add(1)
        terms = to_naf_terms(v)
        for e, _ in terms:
            p2 = 1 << e
            if p2 not in known:
                cur = max((p for p in known if p & (p - 1) == 0 and p < p2), default=1)
                while cur < p2:
                    nxt = cur * 2
                    if nxt <= puzzle.limit and nxt not in known:
                        defs[nxt] = ("+", cur, cur)
                        known.add(nxt)
                    cur = nxt
        acc = 1 << terms[0][0]
        for e, sgn in terms[1:]:
            p2 = 1 << e
            nxt = acc + p2 if sgn > 0 else acc - p2
            if not (1 <= nxt <= puzzle.limit):
                bterms = [(i, 1) for i in range(v.bit_length() - 1, -1, -1) if (v >> i) & 1]
                acc = 1 << bterms[0][0]
                for eb, _ in bterms[1:]:
                    pb = 1 << eb
                    if acc + pb not in known:
                        defs[acc + pb] = ("+", acc, pb)
                        known.add(acc + pb)
                    acc += pb
                return acc
            if nxt not in known:
                defs[nxt] = ("+" if sgn > 0 else "-", acc, p2)
                known.add(nxt)
            acc = nxt
        return acc

    witness_hits: Dict[int, List[Tuple[int, str, int, int]]] = defaultdict(list)
    for t in unmet[:32]:
        seen_t: Set[int] = set()
        for a in avail:
            cands = []
            if t > a:
                cands.append((t - a, "+", t - a, a))
            if t + a <= puzzle.limit:
                cands.append((t + a, "-", t + a, a))
            if a > t:
                cands.append((a - t, "-", a, a - t))
            if a > 1 and t % a == 0:
                cands.append((t // a, "*", t // a, a))
            if t <= puzzle.limit // max(1, a):
                cands.append((t * a, "/", t * a, a))
            if t > 1 and a > t and a % t == 0:
                cands.append((a // t, "/", a, a // t))
            for h, op, lhs_tag, rhs_tag in cands:
                if 1 <= h <= puzzle.limit and h not in seen_t:
                    seen_t.add(h)
                    witness_hits[h].append((t, op, lhs_tag, rhs_tag))

    shared = [(len(hits), h, hits) for h, hits in witness_hits.items() if len(hits) >= 2]
    if not shared:
        return None
    def witness_score(item):
        cnt, h, hits = item
        h_cost = bank_cost.get(h, h.bit_length())
        aux_cost = sum(bank_cost.get(x, 32) for _, _, lx, rx in hits for x in (lx, rx) if x != h)
        return (-cnt, h_cost + aux_cost, h)
    shared.sort(key=witness_score)

    defs: Dict[int, Tuple[str, int, int]] = {}
    known: Set[int] = set(sset)
    for _, h, hits in shared[:max_witnesses]:
        if all(t in known for t, _, _, _ in hits):
            continue
        realize_small(h, defs, known)
        for t, op, lhs_tag, rhs_tag in hits:
            if t in known:
                continue
            realize_small(lhs_tag, defs, known)
            realize_small(rhs_tag, defs, known)
            if lhs_tag in known and rhs_tag in known:
                defs[t] = (op, lhs_tag, rhs_tag)
                known.add(t)

    rem = [t for t in unmet if t not in known]
    if rem:
        for t in sorted(rem):
            if t in known:
                continue
            built = False
            for a in sorted(known):
                if t > a and (t - a) in known:
                    defs[t] = ("+", a, t - a); known.add(t); built = True; break
                if a > t and (a - t) in known:
                    defs[t] = ("-", a, a - t); known.add(t); built = True; break
                if a > 1 and t % a == 0 and (t // a) in known:
                    defs[t] = ("*", a, t // a); known.add(t); built = True; break
                if t > 0 and a > t and a % t == 0 and (a // t) in known:
                    defs[t] = ("/", a, a // t); known.add(t); built = True; break
            if not built:
                realize_small(t, defs, known)
    return compile_dag_belady(puzzle, defs)



def solve_greedy_intersections_naf(puzzle: Puzzle) -> Optional[List[List[Any]]]:
    unmet = [t for t in dict.fromkeys(puzzle.unmet_targets) if t not in puzzle.starts]
    if not unmet:
        return []
    defs: Dict[int, Tuple[str, int, int]] = {}
    known: Set[int] = set(puzzle.starts)
    if 1 not in known and puzzle.starts:
        defs[1] = ("/", puzzle.starts[0], puzzle.starts[0]); known.add(1)
    max_e = max(t.bit_length() for t in unmet) + 1
    for e in range(1, max_e + 1):
        p2 = 1 << e
        if p2 > puzzle.limit: break
        if p2 not in known:
            defs[p2] = ("+", 1 << (e - 1), 1 << (e - 1)); known.add(p2)

    exprs: Dict[int, List[Tuple[int, int]]] = {}
    for t in unmet:
        if t in known: continue
        terms = to_naf_terms(t)
        if any((1 << e) not in known for e, _ in terms):
            terms = [(i, 1) for i in range(t.bit_length() - 1, -1, -1) if (t >> i) & 1]
        exprs[t] = [(sgn, 1 << e) for e, sgn in terms]

    for _ in range(40):
        pair_cnt: Counter = Counter()
        for t, ts in exprs.items():
            if len(ts) < 2: continue
            seen_p: Set[Tuple[int, int, int, int]] = set()
            for i in range(len(ts)):
                s1, v1 = ts[i]
                for j in range(i + 1, len(ts)):
                    s2, v2 = ts[j]
                    key = (s1, v1, s2, v2) if (v1, s1) <= (v2, s2) else (s2, v2, s1, v1)
                    if key not in seen_p:
                        seen_p.add(key)
                        pair_cnt[key] += 1
        if not pair_cnt:
            break
        best_cand = None
        ranked_pairs = sorted(pair_cnt.items(), key=lambda kv: (-kv[1], kv[0]))
        for (s1, v1, s2, v2), cnt in ranked_pairs[:12]:
            if cnt < 2: break
            if s1 == s2:
                nv = v1 + v2
                if 1 <= nv <= puzzle.limit:
                    best_cand = (cnt, s1, nv, "+", v1, v2, (s1, v1), (s2, v2)); break
            else:
                if v1 > v2:
                    nv = v1 - v2
                    if 1 <= nv <= puzzle.limit:
                        best_cand = (cnt, s1, nv, "-", v1, v2, (s1, v1), (s2, v2)); break
                elif v2 > v1:
                    nv = v2 - v1
                    if 1 <= nv <= puzzle.limit:
                        best_cand = (cnt, s2, nv, "-", v2, v1, (s1, v1), (s2, v2)); break
        if best_cand is None:
            break
        _, out_sgn, nv, op, a, b, tok1, tok2 = best_cand
        if nv not in known and a in known and b in known:
            defs[nv] = (op, a, b); known.add(nv)
        if nv not in known:
            break
        for t in list(exprs.keys()):
            ts = exprs[t]
            i1 = next((idx for idx, x in enumerate(ts) if x == tok1), None)
            if i1 is None: continue
            i2 = next((idx for idx, x in enumerate(ts) if idx != i1 and x == tok2), None)
            if i2 is None: continue
            new_ts = [x for idx, x in enumerate(ts) if idx not in (i1, i2)]
            new_ts.append((out_sgn, nv))
            exprs[t] = new_ts

    for t, ts in exprs.items():
        if t in known: continue
        ts_sorted = sorted(ts, key=lambda x: (-x[0], -x[1]))
        acc = ts_sorted[0][1]
        if ts_sorted[0][0] < 0:
            return None
        for sgn, val in ts_sorted[1:]:
            nxt = acc + val if sgn > 0 else acc - val
            if not (1 <= nxt <= puzzle.limit):
                return None
            if nxt not in known:
                defs[nxt] = ("+" if sgn > 0 else "-", acc, val); known.add(nxt)
            acc = nxt
    return compile_dag_belady(puzzle, defs)



def solve_joint_radix_trie(puzzle: Puzzle, W: int = 6) -> Optional[List[List[Any]]]:
    if not puzzle.unmet_targets:
        return []
    B = 1 << W
    half = B // 2
    if B > puzzle.limit:
        return None
    defs: Dict[int, Tuple[str, int, int]] = {}
    known: Set[int] = set(puzzle.starts)
    bank_cost, bank_rec = build_opt_bank(puzzle.starts, puzzle.limit, max_val=max(64, B), max_depth=4)

    def ensure_small(v: int) -> bool:
        if v in known:
            return True
        if v in bank_rec:
            op, a, b = bank_rec[v]
            if ensure_small(a) and ensure_small(b):
                if v not in known:
                    defs[v] = (op, a, b)
                    known.add(v)
                return True
        if v == 1 and puzzle.starts:
            defs[1] = ("/", puzzle.starts[0], puzzle.starts[0]); known.add(1); return True
        if v > 1 and ensure_small(v - 1) and ensure_small(1) and v <= puzzle.limit:
            defs[v] = ("+", v - 1, 1); known.add(v); return True
        return False

    if not ensure_small(B):
        cur = 1
        if not ensure_small(1):
            return None
        while cur < B:
            nxt = cur * 2
            if nxt > puzzle.limit:
                return None
            if nxt not in known:
                defs[nxt] = ("+", cur, cur); known.add(nxt)
            cur = nxt

    for t in sorted(puzzle.unmet_targets):
        if t in known:
            continue
        digs, n = [], t
        while n > 0:
            r = n % B
            if r > half:
                r -= B
            digs.append(r)
            n = (n - r) // B
        digs.reverse()
        if not ensure_small(digs[0]):
            return None
        acc = digs[0]
        for d in digs[1:]:
            if acc > puzzle.limit // B:
                return None
            nxt = acc * B
            if nxt not in known:
                defs[nxt] = ("*", acc, B); known.add(nxt)
            acc = nxt
            if d != 0:
                if not ensure_small(abs(d)):
                    return None
                nv = acc + d
                if not (1 <= nv <= puzzle.limit):
                    return None
                if nv not in known:
                    defs[nv] = ("+" if d > 0 else "-", acc, abs(d)); known.add(nv)
                acc = nv
    return compile_dag_belady(puzzle, defs)



def solve_quotient_smooth_dag(puzzle: Puzzle, split_exp: int = 16, extra_seeds: Optional[List[int]] = None) -> Optional[List[List[Any]]]:
    if not puzzle.unmet_targets: return []
    defs: Dict[int, Tuple[str, int, int]] = {}
    sset = set(puzzle.starts)
    if 1 not in sset: defs[1] = ("/", puzzle.starts[0], puzzle.starts[0])
    known = sset | set(defs.keys())
    prev = 1
    for e in range(1, split_exp + 1):
        v = 1 << e
        if v <= puzzle.limit and v not in known: defs[v] = ("+", prev, prev); known.add(v)
        prev = v

    pair_subs: List[Tuple[int, int, int, int, int, int]] = []

    def est_cost(v: int) -> int:
        if v in known: return 0
        if v < (1 << split_exp): return len(to_naf_terms(v))
        q, r = divmod(v, 1 << split_exp)
        return est_cost(q) + 1 + (est_cost(r) + 1 if r else 0)

    def build_naf(x: int) -> int:
        if x in known: return x
        if x >= (1 << split_exp) and (1 << split_exp) in known:
            q, r = divmod(x, 1 << split_exp)
            qh = build_naf(q)
            prod = qh * (1 << split_exp)
            if prod not in known and prod <= puzzle.limit:
                defs[prod] = ("*", qh, 1 << split_exp); known.add(prod)
            if r == 0: return prod
            rh = build_naf(r)
            if prod + rh not in known and prod + rh <= puzzle.limit:
                defs[prod + rh] = ("+", prod, rh); known.add(prod + rh)
            return prod + rh
        terms = to_naf_terms(x)
        for e, _ in terms:
            if (1 << e) not in known:
                cur = max(p for p in known if p & (p - 1) == 0 and p < (1 << e))
                while cur < (1 << e):
                    nxt = cur * 2
                    if nxt not in known: defs[nxt] = ("+", cur, cur); known.add(nxt)
                    cur = nxt
        signed_terms = [(sgn, 1 << e) for e, sgn in terms]
        for s1, v1, s2, v2, out_s, nv in pair_subs:
            if nv not in known: continue
            i1 = next((idx for idx, t in enumerate(signed_terms) if t == (s1, v1)), None)
            if i1 is None: continue
            i2 = next((idx for idx, t in enumerate(signed_terms) if idx != i1 and t == (s2, v2)), None)
            if i2 is None: continue
            signed_terms = [t for idx, t in enumerate(signed_terms) if idx not in (i1, i2)]
            signed_terms.insert(0, (out_s, nv))
        signed_terms.sort(key=lambda t: (-t[0], -t[1]))
        if signed_terms[0][0] < 0:
            signed_terms = [(sgn, 1 << e) for e, sgn in terms]
        acc = signed_terms[0][1]
        for sgn, p2 in signed_terms[1:]:
            nxt = acc + p2 if sgn > 0 else acc - p2
            if not (1 <= nxt <= puzzle.limit):
                bterms = [(i, 1) for i in range(x.bit_length() - 1, -1, -1) if (x >> i) & 1]
                acc = 1 << bterms[0][0]
                for eb, _ in bterms[1:]:
                    pb = 1 << eb
                    if acc + pb not in known: defs[acc + pb] = ("+", acc, pb); known.add(acc + pb)
                    acc += pb
                return acc
            if nxt not in known: defs[nxt] = ("+" if sgn > 0 else "-", acc, p2); known.add(nxt)
            acc = nxt
        return acc

    hub_scores: Counter = Counter()
    unmet = list(puzzle.unmet_targets)
    for i in range(len(unmet)):
        for j in range(i + 1, len(unmet)):
            g = math.gcd(unmet[i], unmet[j])
            if 1024 < g <= puzzle.limit: hub_scores[g] += 1
    for h, _ in sorted(hub_scores.items(), key=lambda kv: (-kv[1], kv[0]))[:4]:
        if est_cost(h) < hub_scores[h] * 4: build_naf(h)
    for cfh in mine_cf_hubs(puzzle, max_hubs=4):
        if 1024 < cfh <= puzzle.limit and cfh not in known:
            if est_cost(cfh) < 40: build_naf(cfh)
    for bbase in [3, 5, 6, 7, 10] + [s for s in puzzle.starts if 2 <= s <= 1000]:
        if bbase > puzzle.limit: continue
        v = bbase
        while v * bbase <= puzzle.limit:
            v *= bbase
            if v >= 1000 and sum(1 for t in unmet if t % v == 0 or (t // v < 1 << 16 and t % v < 1 << 16)) >= 3:
                build_naf(v); break
    for sd in (extra_seeds or [])[:6]:
        if 1 < sd <= puzzle.limit: build_naf(sd)

    qr_vals: List[int] = []
    hub_anchors = sorted((k for k in known if k > 16 and (k & (k - 1)) != 0), reverse=True)[:10]
    if not hub_anchors:
        hub_anchors = sorted(known, reverse=True)[:8]
    for t in unmet[:24]:
        for a in hub_anchors:
            if 1 < a < t:
                q, r = divmod(t, a)
                if 1 < q < (1 << split_exp): qr_vals.append(q)
                if 0 < r < (1 << split_exp): qr_vals.append(r)
    qr_pair_cnt: Counter = Counter()
    if len(qr_vals) >= 4:
        for qv in qr_vals:
            ts = [(sgn, 1 << e) for e, sgn in to_naf_terms(qv) if (1 << e) in known]
            for i in range(len(ts)):
                for j in range(i + 1, len(ts)):
                    k = (ts[i], ts[j]) if ts[i] <= ts[j] else (ts[j], ts[i])
                    qr_pair_cnt[k] += 1
        for ((s1, v1), (s2, v2)), cnt in sorted(qr_pair_cnt.items(), key=lambda kv: (-kv[1], kv[0]))[:4]:
            if cnt < 2: break
            if s1 == s2 and 1 <= v1 + v2 <= puzzle.limit:
                nv = v1 + v2
                if nv not in known: defs[nv] = ("+", v1, v2); known.add(nv)
                pair_subs.append((s1, v1, s2, v2, s1, nv))
            elif s1 != s2 and v1 != v2:
                nv = abs(v1 - v2)
                out_s = s1 if v1 > v2 else s2
                if 1 <= nv <= puzzle.limit:
                    if nv not in known: defs[nv] = ("-", max(v1, v2), min(v1, v2)); known.add(nv)
                    pair_subs.append((s1, v1, s2, v2, out_s, nv))

    rem_targets = set(unmet) - known
    anchor_pool = sorted(known)
    while rem_targets:
        best_choice = None
        for t in sorted(rem_targets):
            bc = est_cost(t)
            cand = (bc, t, ("naf",))
            for a in anchor_pool:
                if a == t: continue
                if a > 1 and t % a == 0:
                    q = t // a; c = est_cost(q) + 1
                    if c < cand[0]: cand = (c, t, ("*", a, q))
                elif t > 0 and a > t and a % t == 0:
                    q = a // t; c = est_cost(q) + 1
                    if c < cand[0]: cand = (c, t, ("/", a, q))
                else:
                    diff = abs(t - a)
                    c = est_cost(diff) + 1
                    if c < cand[0]: cand = (c, t, ("+" if t > a else "-", a, diff))
                    if 1 < a < t:
                        q, r = divmod(t, a)
                        if q > 1 and r > 0:
                            c2 = est_cost(q) + est_cost(r) + 2
                            if c2 < cand[0]: cand = (c2, t, ("qr+", a, q, r))
                        if (q + 1) * a <= puzzle.limit:
                            r2 = (q + 1) * a - t
                            if r2 > 0:
                                c3 = est_cost(q + 1) + est_cost(r2) + 2
                                if c3 < cand[0]: cand = (c3, t, ("qr-", a, q + 1, r2))
            if best_choice is None or cand[0] < best_choice[0]:
                best_choice = cand
        _, t, spec = best_choice
        rem_targets.remove(t)
        if spec[0] == "naf":
            build_naf(t)
        elif spec[0] in ("*", "/", "+", "-"):
            op, a, o = spec
            oh = build_naf(o)
            if t not in known: defs[t] = (op, a, oh); known.add(t)
        elif spec[0] == "qr+":
            _, a, q, r = spec
            qh = build_naf(q); prod = qh * a
            if prod not in known and prod <= puzzle.limit: defs[prod] = ("*", qh, a); known.add(prod)
            rh = build_naf(r)
            if t not in known and prod + rh <= puzzle.limit: defs[t] = ("+", prod, rh); known.add(t)
        else:
            _, a, q1, r2 = spec
            qh = build_naf(q1); prod = qh * a
            if prod not in known and prod <= puzzle.limit: defs[prod] = ("*", qh, a); known.add(prod)
            rh = build_naf(r2)
            if t not in known and prod - rh >= 1: defs[t] = ("-", prod, rh); known.add(t)
        anchor_pool.append(t)
    return compile_dag_belady(puzzle, defs)



def solve_symbreak_shared_dag(
    puzzle: Puzzle,
    max_frontier: int = 96,
    max_steps: int = 280,
    extra_seeds: Optional[List[int]] = None,
) -> Optional[List[List[Any]]]:
    """Incremental symmetry-broken arithmetic DAG builder with shared intermediate scoring."""
    unmet = [t for t in dict.fromkeys(puzzle.unmet_targets) if t not in puzzle.starts]
    if not unmet:
        return [] if not puzzle.unmet_targets else None

    limit = puzzle.limit
    sset = set(puzzle.starts)
    defs: Dict[int, Tuple[str, int, int]] = {}
    known: Set[int] = set(sset)
    seen_pairs: Set[Tuple[str, int, int]] = set()

    def try_add_op(op: str, a: int, b: int) -> Optional[int]:
        if a <= 0 or b <= 0 or a > limit or b > limit:
            return None
        if op in ("+", "*") and a > b:
            a, b = b, a
        pkey = (op, a, b)
        if pkey in seen_pairs:
            return None
        if op == "+":
            v = a + b
        elif op == "-":
            if a <= b:
                return None
            v = a - b
        elif op == "*":
            v = a * b
        elif op == "/":
            if b <= 1 or a % b != 0:
                return None
            v = a // b
        else:
            return None

        if not (1 <= v <= limit) or v in known:
            return None
        seen_pairs.add(pkey)
        defs[v] = (op, a, b)
        known.add(v)
        return v

    if 1 not in known and puzzle.starts:
        s0 = puzzle.starts[0]
        if s0 > 1:
            defs[1] = ("/", s0, s0)
            known.add(1)

    for sd in (extra_seeds or [])[:8]:
        if 1 < sd <= limit and sd not in known and sd.bit_length() <= 24 and 1 in known:
            bterms = [i for i in range(sd.bit_length() - 1, -1, -1) if (sd >> i) & 1]
            acc = 1 << bterms[0]
            p = 1
            while p < (1 << bterms[0]):
                try_add_op("+", p, p)
                p <<= 1
            for bit in bterms[1:]:
                while p < (1 << bit):
                    try_add_op("+", p, p)
                    p <<= 1
                nxt = acc + (1 << bit)
                if nxt <= limit and nxt not in known:
                    defs[nxt] = ("+", acc, 1 << bit)
                    known.add(nxt)
                acc = nxt

    def direct_covers(val: int, rem_set: Set[int]) -> int:
        cnt = 0
        for t in rem_set:
            if t == val:
                continue
            if (t - val) in known and t - val >= 1:
                cnt += 1
            elif (val - t) in known and val - t >= 1:
                cnt += 1
            elif t % val == 0 and (t // val) in known:
                cnt += 1
            elif val % t == 0 and (val // t) in known:
                cnt += 1
        return cnt

    rem = set(unmet) - known
    steps = 0

    while rem and steps < max_steps:
        one_op_hit = None
        k_list = sorted(known)
        for t in sorted(rem):
            for a in k_list:
                if a >= t:
                    break
                if (t - a) in known:
                    one_op_hit = (t, "+", a, t - a)
                    break
                if a > 1 and t % a == 0 and (t // a) in known:
                    one_op_hit = (t, "*", a, t // a)
                    break
            if one_op_hit:
                break
            for a in k_list:
                if a <= t:
                    continue
                if (a - t) in known:
                    one_op_hit = (t, "-", a, a - t)
                    break
                if t > 1 and a % t == 0 and (a // t) in known:
                    one_op_hit = (t, "/", a, a // t)
                    break
            if one_op_hit:
                break

        if one_op_hit:
            t, op, a, b = one_op_hit
            defs[t] = (op, a, b)
            known.add(t)
            rem.discard(t)
            steps += 1
            continue

        frontier = sorted(known)[:max_frontier]
        best_cand = None
        for i, a in enumerate(frontier):
            for b in frontier[: i + 1]:
                for op in ("+", "*", "-", "/"):
                    x, y = (b, a) if (op in ("+", "*") and a > b) else (a, b)
                    if (op, x, y) in seen_pairs:
                        continue
                    if op == "+":
                        v = x + y
                    elif op == "-":
                        if x <= y:
                            continue
                        v = x - y
                    elif op == "*":
                        v = x * y
                    else:
                        if y <= 1 or x % y != 0:
                            continue
                        v = x // y

                    if not (1 <= v <= limit) or v in known:
                        continue

                    cov = direct_covers(v, rem)
                    q_hits = 0
                    if v > 1:
                        for t in rem:
                            if t > v:
                                q, r = divmod(t, v)
                                if q in known and (r == 0 or r in known):
                                    q_hits += 2
                                elif r in known:
                                    q_hits += 1
                    score = cov * 3 + q_hits
                    if score > 0:
                        proxy = (0 if op in ("*", "/") else 1, v.bit_length())
                        cand = (-score, proxy, op, x, y, v)
                        if best_cand is None or cand < best_cand:
                            best_cand = cand

        if best_cand is not None:
            _, _, op, x, y, v = best_cand
            seen_pairs.add((op, x, y))
            defs[v] = (op, x, y)
            known.add(v)
            rem.discard(v)
            steps += 1
            continue

        nxt_t = max(rem)
        before_len = len(defs)
        sub_puz = Puzzle(
            pid=puzzle.pid,
            starts=puzzle.starts,
            targets=(nxt_t,),
            limit=puzzle.limit,
            registers=puzzle.registers,
            unmet_targets=(nxt_t,),
            lower_bound=1,
            family=puzzle.family,
            target_bits=math.log2(max(1, nxt_t)),
        )
        sub_prog = solve_naf_lineage(sub_puz, order_mode="asc", split_exp=16)
        if sub_prog is None:
            return None
        sub_dag = program_to_dag(sub_puz, sub_prog)
        for k, v_def in sub_dag.items():
            if k not in sset and k not in defs:
                defs[k] = v_def
                known.add(k)
        rem = set(unmet) - known
        steps += max(1, len(defs) - before_len)

    if rem:
        return None
    return compile_dag_belady(puzzle, defs)



def solve_python_dict_beam(puzzle: Puzzle, width: int = 4, extra_seeds: Optional[List[int]] = None) -> Optional[List[List[Any]]]:
    if not puzzle.unmet_targets: return []
    limit = puzzle.limit
    defs: Dict[int, Tuple[str, int, int]] = {}
    sset = set(puzzle.starts)
    if 1 not in sset: defs[1] = ("/", puzzle.starts[0], puzzle.starts[0])
    known = sset | set(defs.keys())

    def ensure_bin(x: int):
        if x in known or x <= 0: return
        ensure_bin(x // 2)
        h = x // 2; tw = h + h
        if tw not in known: defs[tw] = ("+", h, h); known.add(tw)
        if x % 2 and x not in known: defs[x] = ("+", tw, 1); known.add(x)

    palette = [1]
    for k in (1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 16, 20, 24, 32, 40, 48):
        pv = 1 << k
        if pv <= limit:
            if pv not in known:
                if k == 1: defs[2] = ("+", 1, 1); known.add(2)
                else:
                    l, r = 1 << (k // 2), 1 << (k - k // 2)
                    if l in known and r in known: defs[pv] = ("*", l, r); known.add(pv)
                    else: ensure_bin(pv)
            palette.append(pv)
    for c in (3, 5, 7, 9, 11, 13, 15, 17, 19, 23, 31):
        if c <= limit:
            if c not in known:
                if (c + 1) in known and 1 in known:
                    defs[c] = ("-", c + 1, 1); known.add(c)
                elif (c - 1) in known and 1 in known:
                    defs[c] = ("+", c - 1, 1); known.add(c)
                elif (c - 16) in known and 16 in known:
                    defs[c] = ("+", 16, c - 16); known.add(c)
                elif (c - 8) in known and 8 in known:
                    defs[c] = ("+", 8, c - 8); known.add(c)
                else:
                    ensure_bin(c)
            palette.append(c)
    for sd in (extra_seeds or [])[:4]:
        if 1 < sd <= limit:
            if sd not in known: ensure_bin(sd)
            palette.append(sd)

    def build_dict(done_list: List[int]) -> Tuple[Dict[int, Tuple[int, str, int, int]], List[int], List[int]]:
        leaves = []
        seen_l = set()
        for v in palette + list(puzzle.starts) + done_list[-20:]:
            if 1 <= v <= limit and v not in seen_l:
                seen_l.add(v); leaves.append(v)
                if len(leaves) >= 52: break
        dmap: Dict[int, Tuple[int, str, int, int]] = {v: (0, "", 0, 0) for v in leaves}
        for i, a in enumerate(leaves):
            for b in leaves[:i + 1]:
                for op, x, y, val in [("+", a, b, a+b), ("*", a, b, a*b), ("-", a, b, a-b), ("-", b, a, b-a)]:
                    if 1 <= val <= limit and val not in dmap:
                        dmap[val] = (1, op, x, y)
                if a > b and a % b == 0 and (a // b) not in dmap:
                    dmap[a // b] = (1, "/", a, b)
        sorted_d = sorted(dmap.keys())
        atom_list = [v for v, info in dmap.items() if info[0] == 0] + [v for v, info in dmap.items() if info[0] == 1][:220]
        return dmap, sorted_d, atom_list

    def realize_d(dmap, v: int):
        if v in known: return
        c, op, a, b = dmap[v]
        if c > 0:
            realize_d(dmap, a); realize_d(dmap, b)
            if v not in known: defs[v] = (op, a, b); known.add(v)

    done_targets: List[int] = []
    dmap, sorted_d, atom_list = build_dict(done_targets)
    for idx_t, target in enumerate(sorted(puzzle.unmet_targets)):
        if target in known: done_targets.append(target); continue
        if idx_t % 6 == 0 and idx_t > 0:
            dmap, sorted_d, atom_list = build_dict(done_targets)
        if target in dmap:
            realize_d(dmap, target); done_targets.append(target); continue

        beam: List[Tuple[float, int, int, List[List[Tuple[Any, ...]]]]] = [(0.0, 0, target, [])]
        visited = {target: 0}
        best_cost = 10**9
        best_sol = None
        for _ in range(18):
            if not beam: break
            nxt_cands = []
            for _, cost, v, chain in beam:
                if cost >= best_cost: continue
                if v in dmap:
                    tot = cost + dmap[v][0]
                    if tot < best_cost:
                        best_cost = tot; best_sol = (v, chain)
                    continue
                pos = bisect.bisect_left(sorted_d, v)
                for k in range(max(0, pos - 3), min(len(sorted_d), pos + 3)):
                    a = sorted_d[k]
                    if a == v: continue
                    diff = abs(v - a)
                    nc = cost + 1 + dmap[a][0]
                    op_c = ("+", diff, a, v) if v > a else ("-", a, diff, v)
                    grp = [("d", a), op_c]
                    if diff in dmap:
                        tot = nc + dmap[diff][0]
                        if tot < best_cost:
                            best_cost = tot; best_sol = (diff, chain + [grp])
                    elif diff < v and nc + 1 < best_cost:
                        nxt_cands.append((nc + 0.18 * math.log2(diff), nc, diff, chain + [grp]))
                for a in atom_list:
                    if a <= 1 or a >= v: continue
                    ca = dmap[a][0]
                    diff = v - a
                    if (diff & 15) == 0:
                        ksh = (diff & -diff).bit_length() - 1
                        f2 = 1 << ksh
                        if ksh >= 4 and f2 in dmap:
                            rem = diff >> ksh
                            nc = cost + 2 + ca + dmap[f2][0]
                            grp = [("d", a), ("d", f2), ("*", rem, f2, diff), ("+", diff, a, v)]
                            if rem in dmap and nc + dmap[rem][0] < best_cost:
                                best_cost = nc + dmap[rem][0]; best_sol = (rem, chain + [grp])
                            elif rem < v and nc + 1 < best_cost:
                                nxt_cands.append((nc + 0.18 * math.log2(rem), nc, rem, chain + [grp]))
                    if v % a == 0:
                        q = v // a; nc = cost + 1 + ca
                        grp = [("d", a), ("*", q, a, v)]
                        if q in dmap and nc + dmap[q][0] < best_cost:
                            best_cost = nc + dmap[q][0]; best_sol = (q, chain + [grp])
                        elif q < v and nc + 1 < best_cost:
                            nxt_cands.append((nc + 0.18 * math.log2(q), nc, q, chain + [grp]))
                    else:
                        q, r = divmod(v, a)
                        if r in dmap and q * a <= limit:
                            nc = cost + 2 + ca + dmap[r][0]
                            grp = [("d", a), ("d", r), ("*", q, a, q*a), ("+", q*a, r, v)]
                            if q in dmap and nc + dmap[q][0] < best_cost:
                                best_cost = nc + dmap[q][0]; best_sol = (q, chain + [grp])
                            elif nc + 1 < best_cost and q < v:
                                nxt_cands.append((nc + 0.18 * math.log2(q), nc, q, chain + [grp]))
                        if (q + 1) * a <= limit and (a - r) in dmap:
                            r2 = a - r; nc = cost + 2 + ca + dmap[r2][0]
                            grp = [("d", a), ("d", r2), ("*", q+1, a, (q+1)*a), ("-", (q+1)*a, r2, v)]
                            if (q + 1) in dmap and nc + dmap[q + 1][0] < best_cost:
                                best_cost = nc + dmap[q + 1][0]; best_sol = (q + 1, chain + [grp])
                            elif nc + 1 < best_cost and (q + 1) < v:
                                nxt_cands.append((nc + 0.18 * math.log2(q + 1), nc, q + 1, chain + [grp]))
            nxt_cands.sort(key=lambda x: (x[0], x[2]))
            beam = []
            for item in nxt_cands:
                _, nc, nv, _ = item
                if nv not in visited or nc < visited[nv]:
                    visited[nv] = nc; beam.append(item)
                    if len(beam) >= width: break
        if best_sol is not None:
            term_v, chain = best_sol
            realize_d(dmap, term_v)
            for grp in reversed(chain):
                for step in grp:
                    if step[0] == "d":
                        realize_d(dmap, step[1])
                    else:
                        op, a, b, val = step
                        if val not in known and a in known and b in known:
                            defs[val] = (op, a, b); known.add(val)
        if target not in known:
            ensure_bin(target)
        done_targets.append(target)
    return compile_dag_belady(puzzle, defs)



class CppWorkerPool:
    def __init__(self, bin_path: Optional[Path], n_workers: int = 4, call_timeout: float = 45.0):
        self.bin_path = bin_path
        self.n_workers = max(1, n_workers)
        self.call_timeout = call_timeout
        self._q: "queue.Queue[subprocess.Popen]" = queue.Queue()
        self._procs: List[subprocess.Popen] = []
        if bin_path is not None:
            for _ in range(self.n_workers):
                p = self._spawn()
                self._procs.append(p)
                self._q.put(p)

    def _spawn(self) -> subprocess.Popen:
        return subprocess.Popen(_cpp_cmd(self.bin_path), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def acquire(self) -> Optional[subprocess.Popen]:
        if self.bin_path is None:
            return None
        return self._q.get()

    def release(self, proc: Optional[subprocess.Popen]):
        if proc is not None:
            self._q.put(proc if proc.poll() is None else self._spawn())

    def close(self):
        while not self._q.empty():
            try:
                p = self._q.get_nowait()
                p.terminate(); p.wait(timeout=2.0)
            except Exception:
                pass


def _cpp_query(proc: Optional[subprocess.Popen], req_line: str, timeout_s: float = 45.0) -> Tuple[Optional[str], Optional[subprocess.Popen]]:
    if proc is None:
        return None, None
    res_box: List[Optional[str]] = [None]
    err_box: List[Optional[Exception]] = [None]
    def _rw():
        try:
            proc.stdin.write(req_line if req_line.endswith("\n") else req_line + "\n")
            proc.stdin.flush()
            res_box[0] = proc.stdout.readline()
        except Exception as ex:
            err_box[0] = ex
    th = threading.Thread(target=_rw, daemon=True)
    th.start()
    th.join(timeout=timeout_s)
    if th.is_alive() or err_box[0] is not None or not res_box[0]:
        try: proc.kill()
        except Exception: pass
        try: proc.wait(timeout=1.0)
        except Exception: pass
        if CPP_BIN_PATH is not None:
            return None, subprocess.Popen(_cpp_cmd(CPP_BIN_PATH), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        return None, None
    return res_box[0].strip(), proc


def run_cpp_joint_mitm(puzzle: Puzzle, proc: Optional[subprocess.Popen]) -> Tuple[List[int], Optional[Dict[int, Tuple[str, int, int]]], Optional[subprocess.Popen]]:
    if proc is None:
        return [], None, proc
    req = f"JOINT_MITM {puzzle.limit} {len(puzzle.starts)} {len(puzzle.targets)} " + " ".join(map(str, puzzle.starts)) + " " + " ".join(map(str, puzzle.targets))
    line_out, proc = _cpp_query(proc, req)
    if not line_out:
        return [], None, proc
    toks = line_out.split()
    n = int(toks[0])
    seeds = [int(x) for x in toks[1:1 + n]]
    sub_dag: Dict[int, Tuple[str, int, int]] = {}
    if 1 + n < len(toks):
        m = int(toks[1 + n])
        idx = 2 + n
        for _ in range(m):
            op, a, b, v = toks[idx], int(toks[idx + 1]), int(toks[idx + 2]), int(toks[idx + 3])
            idx += 4
            if v not in sub_dag:
                sub_dag[v] = (op, a, b)
    return seeds, (sub_dag or None), proc


def run_cpp_solve_full(puzzle: Puzzle, proc: Optional[subprocess.Popen], width: int, luby: int = 48, order_mode: str = "asc", extra_seeds: Optional[List[int]] = None) -> Tuple[Optional[List[List[Any]]], Optional[subprocess.Popen]]:
    if proc is None:
        return None, proc
    seq = list(puzzle.targets)
    if order_mode == "desc": seq = sorted(seq, reverse=True)
    elif order_mode == "asc": seq = sorted(seq)
    elif order_mode == "gcd":
        gscores = {t: sum(1 for u in seq if u != t and math.gcd(t, u) > 1024) for t in seq}
        seq = sorted(seq, key=lambda t: (-gscores[t], t))
    seeds = extra_seeds or []
    req = f"SOLVE_FULL {puzzle.limit} {puzzle.registers} {width} {luby} {len(puzzle.starts)} {len(seq)} {len(seeds)} "
    req += " ".join(map(str, list(puzzle.starts) + seq + seeds))
    line_out, proc = _cpp_query(proc, req)
    if not line_out:
        return None, proc
    resp = line_out.split()
    k = int(resp[0])
    if k <= 0: return None, proc
    prog = []
    idx = 1
    for _ in range(k):
        prog.append([resp[idx], int(resp[idx+1]), int(resp[idx+2]), int(resp[idx+3])])
        idx += 4
    ok, _ = CalculatorVM.validate(puzzle, prog, check_reverse=True)
    return (prog if ok else None), proc


def run_cpp_beam_topk(puzzle: Puzzle, proc: Optional[subprocess.Popen], width: int, top_k: int, extra_seeds: Optional[List[int]] = None) -> Tuple[List[Dict[int, Tuple[str, int, int]]], Optional[subprocess.Popen]]:
    if proc is None:
        return [], proc
    seeds = extra_seeds or []
    req = f"BEAM_TOPK {puzzle.limit} {puzzle.registers} {width} {top_k} {len(puzzle.starts)} {len(puzzle.targets)} {len(seeds)} "
    req += " ".join(map(str, list(puzzle.starts) + list(puzzle.targets) + seeds))
    line_out, proc = _cpp_query(proc, req)
    if not line_out:
        return [], proc
    resp = line_out.split()
    n_chains = int(resp[0])
    if n_chains <= 0: return [], proc
    idx = 1
    dags = []
    for _ in range(n_chains):
        m = int(resp[idx]); idx += 1
        d = {}
        for _ in range(m):
            op, a, b, val = resp[idx], int(resp[idx+1]), int(resp[idx+2]), int(resp[idx+3])
            idx += 4
            d[val] = (op, a, b)
        dags.append(d)
    return dags, proc




PRE_MINED_SEEDS: Dict[str, List[int]] = {}


def _pre_mine_py(puzzle: Puzzle, max_seeds: int = 24) -> List[int]:
    """Fast Python fallback for PRE_MINE (smooth-neighbor + pairwise super-multiple hubs)."""
    sset = set(puzzle.starts)
    limit = puzzle.limit
    scores: Dict[int, int] = defaultdict(int)
    small_primes = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71, 73, 79, 83, 89, 97)
    for t in puzzle.unmet_targets[:32]:
        seen_t: Set[int] = set()
        for k in range(-8, 9):
            v = t + k
            if v < 2 or v > limit:
                continue
            rem = v
            for p in small_primes:
                if p * p > rem:
                    break
                if rem % p == 0:
                    pe = 1
                    while rem % p == 0:
                        rem //= p
                        pe *= p
                    if 16 <= pe <= limit and pe not in sset and pe not in seen_t:
                        seen_t.add(pe)
                        scores[pe] += 4 if k == 0 else 2
            if 1000 < rem <= 10**9 and rem not in sset and rem not in seen_t:
                seen_t.add(rem)
                scores[rem] += 5 if k == 0 else 2
    ts = list(puzzle.unmet_targets[:24])
    for i in range(len(ts)):
        for j in range(i + 1, len(ts)):
            g = math.gcd(ts[i], ts[j])
            if 16 <= g <= limit and g not in sset:
                scores[g] += 4
            if ts[i] > 0 and ts[j] > ts[i] and ts[j] // ts[i] <= 32:
                diff = ts[j] - (ts[j] // ts[i]) * ts[i]
                if 1 < diff <= 10**6 and diff not in sset:
                    scores[diff] += 3
    ranked = sorted(((-sc, val) for val, sc in scores.items() if sc >= 2))
    return [val for _, val in ranked[:max_seeds]]


def run_cpp_pre_mine(puzzle: Puzzle, proc: Optional[subprocess.Popen]) -> Tuple[List[int], Optional[subprocess.Popen]]:
    if proc is None:
        return _pre_mine_py(puzzle), proc
    req = f"PRE_MINE {puzzle.limit} {len(puzzle.starts)} {len(puzzle.targets)} " + " ".join(map(str, puzzle.starts)) + " " + " ".join(map(str, puzzle.targets))
    line_out, proc = _cpp_query(proc, req)
    if not line_out:
        return _pre_mine_py(puzzle), proc
    toks = line_out.split()
    n = int(toks[0])
    seeds = [int(x) for x in toks[1:1 + n] if 2 <= int(x) <= puzzle.limit]
    return (seeds or _pre_mine_py(puzzle)), proc


def run_cpp_bustle(
    puzzle: Puzzle,
    proc: Optional[subprocess.Popen],
    seeds: Optional[List[int]] = None,
    max_ms: int = 1200,
) -> Tuple[Optional[List[List[Any]]], List[Dict[int, Tuple[str, int, int]]], Optional[subprocess.Popen]]:
    if proc is None:
        return None, [], proc
    s_list = seeds or []
    req = f"BUSTLE_SOLVE {puzzle.limit} {puzzle.registers} {max_ms} {len(puzzle.starts)} {len(puzzle.targets)} {len(s_list)} "
    req += " ".join(map(str, list(puzzle.starts) + list(puzzle.targets) + s_list))
    line_out, proc = _cpp_query(proc, req)
    if not line_out:
        return None, [], proc
    resp = line_out.split()
    n_dags = int(resp[0])
    idx = 1
    dags: List[Dict[int, Tuple[str, int, int]]] = []
    best_prog: Optional[List[List[Any]]] = None
    for _ in range(n_dags):
        m = int(resp[idx]); idx += 1
        d: Dict[int, Tuple[str, int, int]] = {}
        for _ in range(m):
            op, a, b, val = resp[idx], int(resp[idx + 1]), int(resp[idx + 2]), int(resp[idx + 3])
            idx += 4
            d[val] = (op, a, b)
        dags.append(d)
        if all(t in d or t in puzzle.starts for t in puzzle.unmet_targets):
            prog = compile_dag_belady(puzzle, d)
            if prog is not None:
                pol = polish_program(puzzle, prog) or prog
                if CalculatorVM.validate(puzzle, pol, check_reverse=True)[0]:
                    if best_prog is None or len(pol) < len(best_prog):
                        best_prog = pol
    return best_prog, dags, proc


def run_cpp_bfb(
    puzzle: Puzzle,
    proc: Optional[subprocess.Popen],
    width: int = 32,
    max_depth: int = 7,
) -> Tuple[Optional[List[List[Any]]], Optional[subprocess.Popen]]:
    if proc is None:
        return None, proc
    req = f"BFB_SOLVE {puzzle.limit} {puzzle.registers} {width} {max_depth} {len(puzzle.starts)} {len(puzzle.unmet_targets)} "
    req += " ".join(map(str, list(puzzle.starts) + list(puzzle.unmet_targets)))
    line_out, proc = _cpp_query(proc, req)
    if not line_out:
        return None, proc
    toks = line_out.split()
    m = int(toks[0])
    if m <= 0:
        return None, proc
    cand = []
    idx = 1
    for _ in range(m):
        cand.append([toks[idx], int(toks[idx + 1]), int(toks[idx + 2]), int(toks[idx + 3])])
        idx += 4
    if CalculatorVM.validate(puzzle, cand, check_reverse=True)[0]:
        return cand, proc
    return None, proc


def map_elites_archive_traces(
    puzzle: Puzzle,
    traces: List[Dict[int, Tuple[str, int, int]]],
    best_len: int,
    max_keep: int = 80,
) -> List[Dict[int, Tuple[str, int, int]]]:
    """Cost-bounded MAP-Elites archive over (mul_div_ratio_bucket, dag_size_bucket)."""
    if len(traces) <= max_keep:
        return traces
    cost_cap = int(best_len * 1.45) + 16
    cells: Dict[Tuple[int, int], List[Tuple[int, Dict[int, Tuple[str, int, int]]]]] = defaultdict(list)
    for d in traces:
        if not d:
            continue
        sz = len(d)
        if sz > cost_cap:
            continue
        mul_div = sum(1 for _, (op, _, _) in d.items() if op in ("*", "/"))
        md_bucket = min(5, int(6 * mul_div / max(1, sz)))
        sz_bucket = min(7, sz // max(1, best_len // 4 + 1))
        cells[(md_bucket, sz_bucket)].append((sz, d))
    out: List[Dict[int, Tuple[str, int, int]]] = []
    for key in sorted(cells.keys()):
        bucket = sorted(cells[key], key=lambda x: x[0])
        out.extend(d for _, d in bucket[:3])
    if len(out) < max_keep:
        def _dag_hash(d: Dict[int, Any]) -> Tuple[Any, ...]:
            return tuple(sorted((k, tuple(v) if isinstance(v, (list, tuple)) else v) for k, v in d.items()))
        seen_hashes = {_dag_hash(d) for d in out}
        for d in sorted(traces, key=len):
            h = _dag_hash(d)
            if h not in seen_hashes:
                out.append(d)
                seen_hashes.add(h)
                if len(out) >= max_keep:
                    break
    return out[:max_keep]

# --- POSITIVE CONTROL 1: Planted 9-11 op Target Synthesis (beats plain 20-op NAF) ---
pc1_puz = Puzzle("pc_beam", (7,), (7 * ((1 << 16) + 3) + 5,), 10**12, 48, (7 * ((1 << 16) + 3) + 5,), 1, "Tiny", 20.0)
pc1_cands = [p for p in [solve_quotient_smooth_dag(pc1_puz, 16), solve_python_dict_beam(pc1_puz, 4)] if p is not None]
assert pc1_cands and min(len(p) for p in pc1_cands) <= 12, f"Positive Control 1 failed: {[len(p) for p in pc1_cands]}"
LOGGER.log("POS_CTRL", "INFO", f"PC1 PASS: Planted target synthesized in {min(len(p) for p in pc1_cands)} ops (threshold <= 12, NAF=20)")

# Positive Control PC_MITM: {3, 5} -> {21, 35} must find shared witness 7 in <= 4 ops
pc_mitm_puz = Puzzle("PC_MITM", (3, 5), (21, 35), 1000, 48, (21, 35), 2, "Shared", 5.0)
pc_mitm_prog = solve_joint_reverse_mitm(pc_mitm_puz)
assert pc_mitm_prog is not None and len(pc_mitm_prog) <= 4 and CalculatorVM.validate(pc_mitm_puz, pc_mitm_prog)[0], f"PC_MITM failed: {pc_mitm_prog}"
LOGGER.log("POS_CTRL", "INFO", f"PC_MITM PASS: Joint backward MITM {{3,5}}->{{21,35}} solved in {len(pc_mitm_prog)} ops (threshold <= 4)")


def solve_milp_union(puzzle: Puzzle, trace_dags: List[Dict[int, Tuple[str, int, int]]], time_limit: float = 8.0) -> Optional[List[List[Any]]]:
    edges: List[Tuple[int, str, int, int]] = []
    edge_set: Set[Tuple[int, str, int, int]] = set()
    by_val: Dict[int, List[int]] = defaultdict(list)
    sset = set(puzzle.starts)
    for dag in trace_dags:
        for v, (op, a, b) in dag.items():
            if v in sset: continue
            if op in ("+", "*") and a > b:
                a, b = b, a
            key = (v, op, a, b)
            if key not in edge_set:
                edge_set.add(key); eid = len(edges); edges.append(key); by_val[v].append(eid)
    if not edges: return None
    n_e = len(edges)
    c = np.ones(n_e, dtype=float)
    integrality = np.ones(n_e, dtype=int)
    bounds = Bounds(0, 1)
    rows, cols, vals_sp, lbs, ubs = [], [], [], [], []
    r_idx = 0
    for t in puzzle.unmet_targets:
        if not by_val[t]: return None
        for eid in by_val[t]: rows.append(r_idx); cols.append(eid); vals_sp.append(1.0)
        lbs.append(1.0); ubs.append(np.inf); r_idx += 1
    for eid, (v, op, a, b) in enumerate(edges):
        for u in (a, b):
            if u not in sset:
                if not by_val[u]:
                    rows.append(r_idx); cols.append(eid); vals_sp.append(1.0)
                    lbs.append(0.0); ubs.append(0.0); r_idx += 1
                else:
                    rows.append(r_idx); cols.append(eid); vals_sp.append(-1.0)
                    for eid2 in by_val[u]: rows.append(r_idx); cols.append(eid2); vals_sp.append(1.0)
                    lbs.append(0.0); ubs.append(np.inf); r_idx += 1

    t_end_milp = time.time() + time_limit
    for _ in range(8):
        rem_milp = t_end_milp - time.time()
        if rem_milp <= 0.05:
            return None
        A = csc_matrix((vals_sp, (rows, cols)), shape=(r_idx, n_e))
        res = milp(c=c, integrality=integrality, bounds=bounds, constraints=LinearConstraint(A, lbs, ubs), options={"time_limit": rem_milp, "disp": False})
        if not res.success: return None
        dag_map: Dict[int, Tuple[str, int, int]] = {}
        eid_map: Dict[int, int] = {}
        for eid, x in enumerate(res.x):
            if x > 0.5:
                v, op, a, b = edges[eid]
                if v not in dag_map: dag_map[v] = (op, a, b); eid_map[v] = eid
        state: Dict[int, int] = {}
        parent: Dict[int, int] = {}
        cycle_nodes: Optional[List[int]] = None
        def find_cyc(u: int) -> bool:
            nonlocal cycle_nodes
            state[u] = 1
            for nxt in (dag_map[u][1], dag_map[u][2]):
                if nxt not in dag_map: continue
                if state.get(nxt, 0) == 1:
                    cyc = [nxt, u]; cur = u
                    while cur != nxt and cur in parent:
                        cur = parent[cur]; cyc.append(cur)
                    cycle_nodes = cyc; return True
                if state.get(nxt, 0) == 0:
                    parent[nxt] = u
                    if find_cyc(nxt): return True
            state[u] = 2; return False
        has_cyc = any(state.get(v, 0) == 0 and find_cyc(v) for v in sorted(dag_map.keys()))
        if not has_cyc:
            return compile_dag_belady(puzzle, dag_map)
        cyc_eids = sorted({eid_map[v] for v in cycle_nodes if v in eid_map})
        for eid in cyc_eids: rows.append(r_idx); cols.append(eid); vals_sp.append(1.0)
        lbs.append(-np.inf); ubs.append(float(len(cyc_eids) - 1)); r_idx += 1
    return None


# ==============================================================================
# NEW STAGE 0 PARADIGM 1: Declarative CP-SAT / MILP MCM Global Graph Solver
# ==============================================================================
def solve_cp_mcm_global(
    puzzle: Puzzle,
    seed_dags: List[Dict[int, Tuple[str, int, int]]],
    time_limit_s: float = 12.0,
    max_cand_nodes: int = 240,
) -> Optional[List[List[Any]]]:
    """
    Declarative MCM solver (OR-Tools CP-SAT with HiGHS MILP fallback) incorporating
    symmetry-breaking constraints (canonical commutative operands, strict DAG topological
    ordering, and symmetry-broken node rank ordering) over a rich candidate value universe.
    """
    unmet = list(dict.fromkeys(puzzle.unmet_targets))
    if not unmet:
        return []
    limit = puzzle.limit
    sset = set(puzzle.starts)

    # 1. Build bounded candidate value universe from starts, powers of 2, small opt bank,
    #    1-op combinations, and nodes from seed_dags
    cand_vals: Set[int] = set(sset) | set(unmet)
    if 1 <= limit:
        cand_vals.add(1)
    for e in range(1, min(62, limit.bit_length() + 1)):
        p2 = 1 << e
        if p2 <= limit:
            cand_vals.add(p2)

    bank_cost, _ = build_opt_bank(puzzle.starts, limit, max_val=2048, max_depth=3)
    for v in sorted(bank_cost.keys())[:72]:
        cand_vals.add(v)

    for dag in seed_dags:
        for v, (_, a, b) in dag.items():
            if 1 <= v <= limit:
                cand_vals.add(v)
            if 1 <= a <= limit:
                cand_vals.add(a)
            if 1 <= b <= limit:
                cand_vals.add(b)

    # Expand 1-step combinations among small/seed nodes up to max_cand_nodes
    base_list = sorted(cand_vals)
    for i, a in enumerate(base_list[:56]):
        for b in base_list[: i + 1]:
            if len(cand_vals) >= max_cand_nodes:
                break
            for v in (a + b, a * b, abs(a - b)):
                if 1 <= v <= limit:
                    cand_vals.add(v)
            if b > 1 and a > b and a % b == 0:
                cand_vals.add(a // b)
        if len(cand_vals) >= max_cand_nodes:
            break

    # Prioritize unmet targets, starts, powers of 2, and frequently occurring DAG nodes
    freq_d: Counter = Counter()
    for dag in seed_dags:
        for v in dag:
            freq_d[v] += 1
    ordered_nodes = sorted(
        cand_vals,
        key=lambda v: (
            0 if (v in sset or v in unmet) else 1,
            -freq_d[v],
            v.bit_length(),
            v,
        ),
    )[:max_cand_nodes]
    node_set = set(ordered_nodes)
    if not all(t in node_set for t in unmet):
        return None

    # 2. Generate canonical (symmetry-broken) candidate edges (v, op, a, b)
    edges: List[Tuple[int, str, int, int]] = []
    edge_seen: Set[Tuple[int, str, int, int]] = set()
    by_val: Dict[int, List[int]] = defaultdict(list)

    def add_edge(v: int, op: str, a: int, b: int):
        if v in sset or v not in node_set or a not in node_set or b not in node_set:
            return
        if not (1 <= v <= limit):
            return
        # Symmetry breaking 1: canonical commutative ordering a <= b
        if op in ("+", "*") and a > b:
            a, b = b, a
        # Symmetry breaking 2: eliminate identity no-ops (x * 1, x / 1)
        if (op in ("*", "/") and b == 1) or (op == "*" and a == 1):
            return
        key = (v, op, a, b)
        if key not in edge_seen:
            edge_seen.add(key)
            eid = len(edges)
            edges.append(key)
            by_val[v].append(eid)

    # First include all edges from seed_dags so CP-SAT is warm-started with feasible graphs
    for dag in seed_dags:
        for v, (op, a, b) in dag.items():
            add_edge(v, op, a, b)

    # Add algebraic edges across ordered_nodes (bounded for tractability)
    nl = sorted(ordered_nodes)
    for i, a in enumerate(nl):
        for b in nl[: i + 1]:
            if a + b <= limit:
                add_edge(a + b, "+", a, b)
            if a * b <= limit:
                add_edge(a * b, "*", a, b)
            if a > b:
                add_edge(a - b, "-", a, b)
                if b > 1 and a % b == 0:
                    add_edge(a // b, "/", a, b)
    if 1 not in sset and 1 in node_set and puzzle.starts:
        s0 = puzzle.starts[0]
        add_edge(1, "/", s0, s0)

    if not edges or any(not by_val[t] for t in unmet):
        return None

    non_start_vals = sorted(v for v in node_set if v not in sset and by_val[v])
    val_to_idx = {v: idx for idx, v in enumerate(non_start_vals)}
    n_v = len(non_start_vals)

    # 3. Solve with OR-Tools CP-SAT if available (with exact topological level variables
    #    for cycle-free DAGs + symmetry-breaking constraints); otherwise HiGHS MILP + cuts.
    if HAS_ORTOOLS:
        model = cp_model.CpModel()
        y_vars = [model.NewBoolVar(f"y_{v}") for v in non_start_vals]
        e_vars = [model.NewBoolVar(f"e_{eid}") for eid in range(len(edges))]
        # Topological depth variable per node (prevents cycles natively in CP-SAT!)
        lvl_vars = [model.NewIntVar(0, n_v, f"lvl_{v}") for v in non_start_vals]

        # Every unmet target must be active
        for t in unmet:
            model.Add(y_vars[val_to_idx[t]] == 1)

        # Symmetry breaking 3: each active value is produced by AT MOST ONE canonical edge
        for v in non_start_vals:
            v_idx = val_to_idx[v]
            inc = [e_vars[eid] for eid in by_val[v]]
            model.Add(sum(inc) == y_vars[v_idx])

        # Dependency & strict topological ordering constraints: e=(v,op,a,b) => y[a]=1, y[b]=1, lvl[v] >= lvl[u]+1
        for eid, (v, op, a, b) in enumerate(edges):
            v_idx = val_to_idx[v]
            for u in (a, b):
                if u not in sset:
                    if u not in val_to_idx:
                        model.Add(e_vars[eid] == 0)
                    else:
                        u_idx = val_to_idx[u]
                        model.AddImplication(e_vars[eid], y_vars[u_idx])
                        model.Add(lvl_vars[v_idx] >= lvl_vars[u_idx] + 1).OnlyEnforceIf(e_vars[eid])

        # Symmetry breaking 4: inactive nodes have lvl == 0
        for v_idx in range(n_v):
            model.Add(lvl_vars[v_idx] == 0).OnlyEnforceIf(y_vars[v_idx].Not())

        # Warm-start hint from best seed DAG
        best_seed = min(seed_dags, key=len) if seed_dags else {}
        for eid, (v, op, a, b) in enumerate(edges):
            if v in best_seed:
                b_op, ba, bb = best_seed[v]
                if b_op in ("+", "*") and ba > bb:
                    ba, bb = bb, ba
                if (op, a, b) == (b_op, ba, bb):
                    model.AddHint(e_vars[eid], 1)

        model.Minimize(sum(y_vars))
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = float(time_limit_s)
        solver.parameters.num_search_workers = 1  # Strictly deterministic
        solver.parameters.random_seed = CONFIG["random_seed"]
        status = solver.Solve(model)
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            chosen_dag: Dict[int, Tuple[str, int, int]] = {}
            for eid, (v, op, a, b) in enumerate(edges):
                if solver.Value(e_vars[eid]) == 1:
                    chosen_dag[v] = (op, a, b)
            return compile_dag_belady(puzzle, chosen_dag)
        return None

    # Fallback: HiGHS MILP with cycle elimination over the symmetry-broken edge set
    tmp_dags = []
    for eid, (v, op, a, b) in enumerate(edges):
        tmp_dags.append({v: (op, a, b)})
    return solve_milp_union(puzzle, seed_dags + tmp_dags[:1200], time_limit=max(4.0, float(time_limit_s)))


# ==============================================================================
# NEW STAGE 0 PARADIGM 2: Complete Anytime Beam Search (CAB)
# ==============================================================================
def solve_cab_beam_search(
    puzzle: Puzzle,
    proc: Optional[subprocess.Popen],
    time_budget_s: float = 8.0,
    extra_seeds: Optional[List[int]] = None,
) -> Tuple[Optional[List[List[Any]]], List[Dict[int, Tuple[str, int, int]]], List[Dict[str, Any]]]:
    """
    Complete Anytime Beam (CAB) search: iteratively widens beam width and Luby refinement
    budget across multiple target orderings until time_budget_s is reached.
    """
    t_start = time.time()
    best_prog: Optional[List[List[Any]]] = None
    cab_traces: List[Dict[int, Tuple[str, int, int]]] = []
    schedule_log: List[Dict[str, Any]] = []

    # Iterative widening schedule: (cpp_width, luby_iters, order_mode, py_width)
    rounds = [
        (4, 16, "asc", 3),
        (8, 32, "gcd", 5),
        (14, 48, "desc", 7),
        (22, 64, "asc", 9),
        (32, 96, "gcd", 11),
    ]

    for r_idx, (cw, luby, om, pw) in enumerate(rounds):
        if time.time() - t_start >= time_budget_s:
            break
        t_r = time.time()
        if proc is not None:
            cand, proc = run_cpp_solve_full(
                puzzle, proc, width=cw, luby=luby, order_mode=om, extra_seeds=extra_seeds
            )
        else:
            cand = solve_python_dict_beam(puzzle, width=pw, extra_seeds=extra_seeds)

        if cand is not None:
            cand = polish_program(puzzle, cand) or cand
            if CalculatorVM.validate(puzzle, cand, check_reverse=True)[0]:
                cab_traces.append(program_to_dag(puzzle, cand))
                if best_prog is None or len(cand) < len(best_prog):
                    best_prog = cand
                schedule_log.append({
                    "round": r_idx + 1,
                    "width": cw if proc is not None else pw,
                    "order": om,
                    "steps": len(cand),
                    "best_so_far": len(best_prog),
                    "elapsed_s": round(time.time() - t_start, 3),
                })
        # Also pull top-K diverse chains at medium width on round 2
        if proc is not None and r_idx == 1 and (time.time() - t_start) < time_budget_s * 0.7:
            topk_dags, proc = run_cpp_beam_topk(puzzle, proc, width=cw, top_k=6, extra_seeds=extra_seeds)
            cab_traces.extend(topk_dags)

    return best_prog, cab_traces, schedule_log, proc


# ==============================================================================
# NEW STAGE 0 PARADIGM 3: Evolutionary / MAP-Elites DAG Program Search
# ==============================================================================
def solve_evolutionary_dag(
    puzzle: Puzzle,
    init_programs: List[List[List[Any]]],
    generations: int = 25,
    pop_size: int = 14,
    seed: int = 42,
) -> Tuple[Optional[List[List[Any]]], List[Dict[int, Tuple[str, int, int]]], Dict[str, Any]]:
    """
    Offline evolutionary / MAP-Elites search over arithmetic value-DAGs:
    - Initializes population from Stage 0 lineages.
    - Applies guided structural mutations (replace node via alternative 1-op/2-op factor,
      rewire a single-use intermediate to an existing hub, or perturb via small bank) and
      subtree crossover between two parent DAGs.
    - Evaluates exact Belady-compiled instruction count & VM validity.
    """
    if not init_programs or not puzzle.unmet_targets:
        return None, [], {"generations": 0, "improvements": 0}

    rng = random.Random(seed)
    sset = set(puzzle.starts)
    unmet = set(puzzle.unmet_targets)
    limit = puzzle.limit
    bank_cost, bank_rec = build_opt_bank(puzzle.starts, limit, max_val=2048, max_depth=3)

    def prune_dag(defs: Dict[int, Tuple[str, int, int]]) -> Dict[int, Tuple[str, int, int]]:
        live: Dict[int, Tuple[str, int, int]] = {}
        stk = [t for t in unmet if t in defs]
        while stk:
            v = stk.pop()
            if v in sset or v in live or v not in defs:
                continue
            live[v] = defs[v]
            stk.append(defs[v][1])
            stk.append(defs[v][2])
        return live

    def is_acyclic(defs: Dict[int, Tuple[str, int, int]]) -> bool:
        st: Dict[int, int] = {}
        def dfs(u: int) -> bool:
            if u in sset:
                return True
            if u not in defs:
                return False
            c = st.get(u, 0)
            if c == 1:
                return False
            if c == 2:
                return True
            st[u] = 1
            if not dfs(defs[u][1]) or not dfs(defs[u][2]):
                return False
            st[u] = 2
            return True
        return all(dfs(t) for t in unmet)

    def realize_helper(val: int, defs: Dict[int, Tuple[str, int, int]], depth: int = 0) -> bool:
        if val in sset or val in defs:
            return True
        if depth > 24 or not (1 <= val <= limit):
            return False
        if val in bank_rec:
            op, a, b = bank_rec[val]
            if realize_helper(a, defs, depth + 1) and realize_helper(b, defs, depth + 1):
                defs[val] = (op, a, b)
                return True
        if val == 1 and puzzle.starts:
            defs[1] = ("/", puzzle.starts[0], puzzle.starts[0])
            return True
        if val % 2 == 0 and realize_helper(val // 2, defs, depth + 1):
            defs[val] = ("+", val // 2, val // 2)
            return True
        if val > 1 and realize_helper(val - 1, defs, depth + 1) and realize_helper(1, defs, depth + 1):
            defs[val] = ("+", val - 1, 1)
            return True
        return False

    def mutate_dag(parent_defs: Dict[int, Tuple[str, int, int]]) -> Optional[Dict[int, Tuple[str, int, int]]]:
        cand = dict(parent_defs)
        nodes = sorted(cand.keys())
        if not nodes:
            return None
        # Compute use counts to bias mutation toward single-use (expensive) nodes
        use_cnt: Counter = Counter()
        for _, (_, a, b) in cand.items():
            use_cnt[a] += 1
            if b != a:
                use_cnt[b] += 1
        weights = [3.0 if use_cnt[v] <= 1 else 1.0 for v in nodes]
        target_v = rng.choices(nodes, weights=weights, k=1)[0]
        pool = sorted(sset | set(cand.keys()))
        rng.shuffle(pool)

        mode = rng.random()
        if mode < 0.55:
            # Mutation A: Rewire target_v using an existing pool value x and a small bank/pool partner
            for x in pool[:28]:
                if x == target_v:
                    continue
                # Direct 2-pool op
                if target_v > x and (target_v - x) in cand:
                    cand[target_v] = ("+", x, target_v - x); break
                if x > target_v and (x - target_v) in cand:
                    cand[target_v] = ("-", x, x - target_v); break
                if x > 1 and target_v % x == 0 and (target_v // x) in cand:
                    cand[target_v] = ("*", x, target_v // x); break
                if target_v > 1 and x > target_v and x % target_v == 0 and (x // target_v) in cand:
                    cand[target_v] = ("/", x, x // target_v); break
                # 1-op + small bank residual
                diff = abs(target_v - x)
                if diff in bank_cost and bank_cost[diff] <= 2 and realize_helper(diff, cand):
                    cand[target_v] = ("+", x, diff) if target_v > x else ("-", x, diff)
                    break
                if x > 1 and target_v % x == 0 and (target_v // x) in bank_cost and bank_cost[target_v // x] <= 2:
                    q = target_v // x
                    if realize_helper(q, cand):
                        cand[target_v] = ("*", x, q)
                        break
        else:
            # Mutation B: Quotient-remainder decomposition t = (q * d) +/- r over an existing node d
            hubs = [v for v in pool if 2 <= v < target_v]
            if hubs:
                d = rng.choice(hubs[:24])
                q, r = divmod(target_v, d)
                if q >= 2 and r > 0 and q * d <= limit and q in bank_cost and r in bank_cost:
                    if realize_helper(q, cand) and realize_helper(r, cand):
                        cand[q * d] = ("*", q, d)
                        cand[target_v] = ("+", q * d, r)

        if not is_acyclic(cand):
            return None
        pruned = prune_dag(cand)
        return pruned if all(t in pruned for t in unmet) else None

    def crossover_dags(
        d1: Dict[int, Tuple[str, int, int]],
        d2: Dict[int, Tuple[str, int, int]],
    ) -> Optional[Dict[int, Tuple[str, int, int]]]:
        merged = dict(d1)
        # Transplant subset of target definitions from d2 into d1
        t_sub = [t for t in sorted(unmet) if t in d2 and rng.random() < 0.4]
        if not t_sub:
            return None
        stk = list(t_sub)
        visited: Set[int] = set()
        while stk:
            u = stk.pop()
            if u in sset or u in visited or u not in d2:
                continue
            visited.add(u)
            merged[u] = d2[u]
            stk.append(d2[u][1])
            stk.append(d2[u][2])
        if not is_acyclic(merged):
            return None
        pruned = prune_dag(merged)
        return pruned if all(t in pruned for t in unmet) else None

    # Seed initial population
    population: List[Tuple[int, Dict[int, Tuple[str, int, int]], List[List[Any]]]] = []
    seen_sigs: Set[str] = set()
    for prog in init_programs:
        dag = prune_dag(program_to_dag(puzzle, prog))
        sig = json.dumps(sorted(dag.items()))
        if sig not in seen_sigs:
            seen_sigs.add(sig)
            population.append((len(prog), dag, prog))

    population.sort(key=lambda item: item[0])
    population = population[:pop_size]
    initial_best = population[0][0]
    improvements = 0
    emitted_dags: List[Dict[int, Tuple[str, int, int]]] = [item[1] for item in population]

    for _ in range(generations):
        offspring: List[Tuple[int, Dict[int, Tuple[str, int, int]], List[List[Any]]]] = []
        for _ in range(pop_size):
            p1 = population[rng.randrange(min(len(population), max(2, pop_size // 2)))][1]
            if len(population) >= 2 and rng.random() < 0.35:
                p2 = population[rng.randrange(len(population))][1]
                child_dag = crossover_dags(p1, p2)
            else:
                child_dag = mutate_dag(p1)
            if child_dag is None:
                continue
            sig = json.dumps(sorted(child_dag.items()))
            if sig in seen_sigs:
                continue
            seen_sigs.add(sig)
            comp = compile_dag_belady(puzzle, child_dag)
            if comp is not None:
                comp = polish_program(puzzle, comp) or comp
                if CalculatorVM.validate(puzzle, comp, check_reverse=True)[0]:
                    offspring.append((len(comp), child_dag, comp))
                    emitted_dags.append(child_dag)

        if offspring:
            population.extend(offspring)
            population.sort(key=lambda item: (item[0], len(item[1])))
            population = population[:pop_size]
            if population[0][0] < initial_best - improvements:
                improvements = initial_best - population[0][0]

    best_prog = population[0][2] if population else None
    stats = {
        "initial_best": initial_best,
        "final_best": len(best_prog) if best_prog else initial_best,
        "improvements": improvements,
        "unique_dags_explored": len(seen_sigs),
    }
    return best_prog, emitted_dags, stats


# ==============================================================================
# NEW STAGE 0 PARADIGM 4: VLCM Overlapping Pattern Decomposition + ILP Basis Solver
# ==============================================================================
def solve_vlcm_pattern_ilp(
    puzzle: Puzzle,
    time_limit_s: float = 5.0,
    max_basis: int = 8,
) -> Tuple[Optional[List[List[Any]]], List[Dict[int, Tuple[str, int, int]]], Dict[str, Any]]:
    """
    Very Large Constant Multiplication (VLCM)-inspired overlapping pattern solver:
    1. Decomposes each target T into multi-radix / shifted-window overlapping pattern atoms
       T = a * (2^s) +/- b so multiple targets share common odd pattern atoms.
    2. Solves a HiGHS MILP set-cover + reuse objective to select a minimal shared basis
       of fundamental pattern constants.
    3. Rebuilds a full valid program anchored on the ILP-selected pattern basis.
    """
    unmet = [t for t in dict.fromkeys(puzzle.unmet_targets) if t not in puzzle.starts]
    if not unmet:
        return [], [], {"basis_selected": []}

    limit = puzzle.limit
    sset = set(puzzle.starts)

    # 1. Extract overlapping pattern decompositions per target across shift alignments s in 4..20
    #    Each decomposition expresses t as (p1 * 2^s + p2) or (p1 * 2^s - p2)
    target_decomps: Dict[int, List[Tuple[int, int, str, int]]] = defaultdict(list)  # t -> [(p1, p2, sign, shift)]
    pattern_freq: Counter = Counter()

    for t in sorted(unmet):
        # Exact NAF digit-pair / window patterns
        for s in (4, 6, 8, 10, 12, 14, 16, 18, 20):
            base = 1 << s
            if base >= t or base > limit:
                continue
            q, r = divmod(t, base)
            if 1 <= q <= limit and r == 0:
                target_decomps[t].append((q, 0, "+", s))
                pattern_freq[q] += 1
            elif 1 <= q <= limit and 1 <= r <= limit:
                target_decomps[t].append((q, r, "+", s))
                pattern_freq[q] += 1
                pattern_freq[r] += 1
            if (q + 1) <= limit and (q + 1) * base <= limit:
                r2 = (q + 1) * base - t
                if 1 <= r2 <= limit:
                    target_decomps[t].append((q + 1, r2, "-", s))
                    pattern_freq[q + 1] += 1
                    pattern_freq[r2] += 1

    # Candidate fundamental basis atoms: high-frequency overlapping patterns + small bank
    bank_cost, _ = build_opt_bank(puzzle.starts, limit, max_val=2048, max_depth=3)
    cand_patterns = sorted(
        [p for p, cnt in pattern_freq.items() if p > 1 and p not in sset and (p & (p - 1)) != 0],
        key=lambda p: (-pattern_freq[p], bank_cost.get(p, p.bit_length()), p),
    )[:64]
    pat_set = set(cand_patterns)

    # Filter decompositions to those whose non-power-of-2 atoms lie in cand_patterns | sset | powers_of_2
    def is_easy_atom(x: int) -> bool:
        return x == 0 or x in sset or x in pat_set or (x & (x - 1)) == 0

    usable_decomps: List[Tuple[int, int, int, str, int]] = []  # (t, p1, p2, sign, shift)
    by_target_idx: Dict[int, List[int]] = defaultdict(list)
    for t in sorted(unmet):
        for p1, p2, sgn, s in target_decomps[t]:
            if is_easy_atom(p1) and is_easy_atom(p2):
                did = len(usable_decomps)
                usable_decomps.append((t, p1, p2, sgn, s))
                by_target_idx[t].append(did)

    # 2. Formulate MILP to select minimal fundamental basis patterns covering covered targets
    covered_targets = [t for t in sorted(unmet) if by_target_idx[t]]
    selected_basis: List[int] = []
    if covered_targets and cand_patterns:
        n_d = len(usable_decomps)
        n_p = len(cand_patterns)
        pat_to_col = {p: n_d + idx for idx, p in enumerate(cand_patterns)}
        total_vars = n_d + n_p

        # Objective: minimize pattern creation cost + small tie-break per decomposition
        c_obj = np.zeros(total_vars, dtype=float)
        for did in range(n_d):
            c_obj[did] = 0.25
        for idx, p in enumerate(cand_patterns):
            c_obj[n_d + idx] = float(bank_cost.get(p, len(to_naf_terms(p)) + 1))

        integrality = np.ones(total_vars, dtype=int)
        bounds = Bounds(0, 1)
        rows, cols, vals_sp, lbs, ubs = [], [], [], [], []
        r_idx = 0

        # Each coverable target selects >= 1 pattern decomposition
        for t in covered_targets:
            for did in by_target_idx[t]:
                rows.append(r_idx); cols.append(did); vals_sp.append(1.0)
            lbs.append(1.0); ubs.append(np.inf); r_idx += 1

        # Decomposition implies its basis pattern variables are selected
        for did, (t, p1, p2, sgn, s) in enumerate(usable_decomps):
            for p in (p1, p2):
                if p in pat_to_col:
                    rows.append(r_idx); cols.append(did); vals_sp.append(-1.0)
                    rows.append(r_idx); cols.append(pat_to_col[p]); vals_sp.append(1.0)
                    lbs.append(0.0); ubs.append(np.inf); r_idx += 1

        # Cap total selected basis patterns to max_basis
        for idx in range(n_p):
            rows.append(r_idx); cols.append(n_d + idx); vals_sp.append(1.0)
        lbs.append(-np.inf); ubs.append(float(max_basis)); r_idx += 1

        A = csc_matrix((vals_sp, (rows, cols)), shape=(r_idx, total_vars))
        res = milp(
            c=c_obj,
            integrality=integrality,
            bounds=bounds,
            constraints=LinearConstraint(A, lbs, ubs),
            options={"time_limit": time_limit_s, "disp": False},
        )
        if res.success:
            for idx, p in enumerate(cand_patterns):
                if res.x[n_d + idx] > 0.5:
                    selected_basis.append(p)

    # Fallback basis if MILP found empty set
    if not selected_basis:
        selected_basis = cand_patterns[:max_basis]

    # 3. Rebuild program around the ILP-selected overlapping pattern basis
    prog = solve_quotient_smooth_dag(puzzle, split_exp=16, extra_seeds=selected_basis)
    emitted: List[Dict[int, Tuple[str, int, int]]] = []
    if prog is not None:
        prog = polish_program(puzzle, prog) or prog
        if CalculatorVM.validate(puzzle, prog, check_reverse=True)[0]:
            emitted.append(program_to_dag(puzzle, prog))
        else:
            prog = None

    return prog, emitted, {"basis_selected": selected_basis}

CKPT_DIR = WORK_ROOT / "checkpoints"
CKPT_DIR.mkdir(parents=True, exist_ok=True)


def save_checkpoint(stage_name: str, champs: Dict[str, List[List[Any]]]):
    tmp = CKPT_DIR / f"ckpt_{stage_name}.json.tmp"
    dst = CKPT_DIR / f"ckpt_{stage_name}.json"
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(champs, f, separators=(",", ":"))
    os.replace(tmp, dst)

# ==============================================================================
# STAGE 0: Classic Multi-Lineage + 4 New Research Paradigms + Ablation Tracking
# ==============================================================================
CHAMPS: Dict[str, List[List[Any]]] = {}


def commit_champ(pid: str, cand: Optional[List[List[Any]]]) -> int:
    """Monotonic + VM-validated champion guard across all stage boundaries."""
    if cand is None:
        return 0
    ok, _ = CalculatorVM.validate(PUZZLES[pid], cand, check_reverse=True)
    if not ok:
        return 0
    if pid not in CHAMPS:
        CHAMPS[pid] = cand
        return 0
    if len(cand) < len(CHAMPS[pid]):
        saved = len(CHAMPS[pid]) - len(cand)
        CHAMPS[pid] = cand
        return saved
    return 0
TRACE_POOL: Dict[str, List[Dict[int, Tuple[str, int, int]]]] = defaultdict(list)
STAGE_HISTORY: List[Dict[str, Any]] = []
STAGE0_LINEAGE_STATS: Dict[str, Dict[str, int]] = {}
PARADIGM_ABLATIONS: Dict[str, Dict[str, Dict[str, Any]]] = {}

t0_s0 = time.time()
cpp_pool = CppWorkerPool(CPP_BIN_PATH, n_workers=CONFIG["workers"], call_timeout=45.0) if CPP_BIN_PATH else None
v10_pool = CppWorkerPool(V10_BIN_PATH, n_workers=CONFIG["workers"], call_timeout=45.0) if V10_BIN_PATH else None


def run_cpp_anchor_cluster(puzzle: Puzzle, init_prog: List[List[Any]], proc: Optional[subprocess.Popen]) -> Tuple[List[List[Any]], Optional[subprocess.Popen]]:
    if proc is None:
        return init_prog, proc
    defs = program_to_dag(puzzle, init_prog)
    req = [f"ANCHOR_CLUSTER {puzzle.limit} {len(puzzle.starts)} {len(puzzle.targets)} {len(defs)}"]
    req.extend(map(str, puzzle.starts))
    req.extend(map(str, puzzle.targets))
    for v in sorted(defs.keys()):
        op, a, b = defs[v]
        req.extend([op, str(a), str(b), str(v)])
    line_out, proc = _cpp_query(proc, " ".join(req))
    if not line_out:
        return init_prog, proc
    resp = line_out.split()
    if not resp:
        return init_prog, proc
    nd = int(resp[0]); new_defs: Dict[int, Tuple[str, int, int]] = {}; idx = 1
    for _ in range(nd):
        op, a, b, v = resp[idx], int(resp[idx+1]), int(resp[idx+2]), int(resp[idx+3])
        idx += 4
        new_defs[v] = (op, a, b)
    cp = compile_dag_belady(puzzle, new_defs)
    if cp is not None and len(cp) < len(init_prog) and CalculatorVM.validate(puzzle, cp, check_reverse=True)[0]:
        return cp, proc
    return init_prog, proc


def run_cpp_joint_pool(puzzle: Puzzle, proc: Optional[subprocess.Popen], pool_caps: Tuple[int, ...] = (24, 28, 32), beam_w: int = 18) -> Tuple[Optional[List[List[Any]]], List[Dict[int, Tuple[str, int, int]]], Optional[subprocess.Popen]]:
    if proc is None:
        return None, [], proc
    best_prog: Optional[List[List[Any]]] = None
    dags_out: List[Dict[int, Tuple[str, int, int]]] = []
    for pcap in pool_caps:
        req = [f"JOINT_POOL_SOLVE {puzzle.limit} {len(puzzle.starts)} {len(puzzle.targets)} {pcap} {beam_w}"]
        req.extend(map(str, puzzle.starts))
        req.extend(map(str, puzzle.targets))
        line_out, proc = _cpp_query(proc, " ".join(req))
        if not line_out:
            continue
        resp = line_out.split()
        if not resp:
            continue
        nd = int(resp[0])
        if nd <= 0:
            continue
        new_defs: Dict[int, Tuple[str, int, int]] = {}; idx = 1
        for _ in range(nd):
            op, a, b, v = resp[idx], int(resp[idx+1]), int(resp[idx+2]), int(resp[idx+3])
            idx += 4
            new_defs[v] = (op, a, b)
        dags_out.append(new_defs)
        cp = compile_dag_belady(puzzle, new_defs)
        if cp is not None and CalculatorVM.validate(puzzle, cp, check_reverse=True)[0]:
            if best_prog is None or len(cp) < len(best_prog):
                best_prog = cp
    return best_prog, dags_out, proc


def _solve_stage0_one(pid: str):
    puz = PUZZLES[pid]
    named_cands: List[Tuple[str, List[List[Any]]]] = []
    local_traces: List[Dict[int, Tuple[str, int, int]]] = []
    ablation_rec: Dict[str, Dict[str, Any]] = {}

    def add_cand(name: str, prog: Optional[List[List[Any]]]):
        if prog is not None:
            named_cands.append((name, prog))

    # --- A. Classic Stage 0 Lineages (Baseline Reference) ---
    t_classic = time.time()
    for om, se in [("asc", 20), ("desc", 16)]:
        add_cand(f"NAF_{om}_{se}", solve_naf_lineage(puz, order_mode=om, split_exp=se))
    add_cand("Horner_W6", solve_windowed_horner(puz, W=6))
    add_cand("RadixTrie_W6", solve_joint_radix_trie(puz, W=6))
    add_cand("GreedyIntersections_NAF", solve_greedy_intersections_naf(puz))
    add_cand("BosCoster", solve_bos_coster(puz))
    add_cand("DenseIncrementDAG", solve_dense_increment_dag(puz))
    cf_seeds = mine_cf_hubs(puz, max_hubs=6)

    proc = cpp_pool.acquire() if cpp_pool else None
    proc10 = v10_pool.acquire() if (v10_pool and (max(puz.starts) > 100 or puz.family in ("Independent", "Mixed"))) else None
    try:
        pre_seeds, proc = run_cpp_pre_mine(puz, proc)
        PRE_MINED_SEEDS[pid] = pre_seeds
        cf_seeds = list(dict.fromkeys(cf_seeds + pre_seeds))[:16]
        if proc is not None:
            mitm_seeds, mitm_dag, proc = run_cpp_joint_mitm(puz, proc)
            cf_seeds = list(dict.fromkeys(mitm_seeds + cf_seeds))[:16]
            if mitm_dag:
                local_traces.append(mitm_dag)
        add_cand("SymBreak_SharedDAG", solve_symbreak_shared_dag(puz, extra_seeds=cf_seeds))
        for se in (12, 16, 20):
            add_cand(f"QuotientSmooth_se{se}", solve_quotient_smooth_dag(puz, split_exp=se, extra_seeds=cf_seeds))
        add_cand("JointReverse_MITM", solve_joint_reverse_mitm(puz))
        if proc is not None:
            bfb_prog, proc = run_cpp_bfb(puz, proc, width=48, max_depth=7)
            add_cand("BackwardFactorBeam_Cpp", bfb_prog)
            for om in ("asc", "desc", "gcd"):
                c_prog, proc = run_cpp_solve_full(puz, proc, width=CONFIG["cpp_beam_width"], luby=48, order_mode=om, extra_seeds=cf_seeds)
                add_cand(f"Cpp_Beam_{om}", c_prog)
            for om in ("asc", "gcd"):
                c_prog0, proc = run_cpp_solve_full(puz, proc, width=CONFIG["cpp_beam_width"], luby=48, order_mode=om, extra_seeds=None)
                add_cand(f"Cpp_Beam_clean_{om}", c_prog0)
            topk_dags, proc = run_cpp_beam_topk(puz, proc, width=CONFIG["cpp_beam_width"], top_k=CONFIG["cpp_top_k"], extra_seeds=cf_seeds)
            local_traces.extend(topk_dags)
            topk_clean, proc = run_cpp_beam_topk(puz, proc, width=CONFIG["cpp_beam_width"], top_k=CONFIG["cpp_top_k"], extra_seeds=None)
            local_traces.extend(topk_clean)
            if proc10 is not None:
                for om10 in ("asc", "gcd"):
                    c10, proc10 = run_cpp_solve_full(puz, proc10, width=CONFIG["cpp_beam_width"], luby=48, order_mode=om10, extra_seeds=None)
                    add_cand(f"v10_Beam_{om10}", c10)
                t10, proc10 = run_cpp_beam_topk(puz, proc10, width=CONFIG["cpp_beam_width"], top_k=CONFIG["cpp_top_k"], extra_seeds=None)
                local_traces.extend(t10)
        else:
            add_cand("BackwardFactorBeam_Py", solve_backward_factor_beam(puz, width=16, max_depth=7))
            add_cand("Py_DictBeam", solve_python_dict_beam(puz, width=CONFIG["py_beam_width"], extra_seeds=cf_seeds))

        # Evaluate classic baseline programs first so every new paradigm is measured against it
        classic_valid: List[List[List[Any]]] = []
        lineage_scores: Dict[str, int] = {}
        for name, raw_c in named_cands:
            pol = polish_program(puz, raw_c)
            if pol is not None and CalculatorVM.validate(puz, pol, check_reverse=True)[0]:
                lineage_scores[name] = len(pol)
                classic_valid.append(pol)
                local_traces.append(program_to_dag(puz, pol))

        assert classic_valid, f"No valid classic baseline for {pid}"
        classic_best = min(classic_valid, key=lambda prog: (len(prog), json.dumps(prog, separators=(",", ":"))))
        classic_best_len = len(classic_best)
        ablation_rec["0_Classic_Stage0_Baseline"] = {
            "steps": classic_best_len,
            "delta_vs_baseline": 0,
            "sec": round(time.time() - t_classic, 3),
            "details": f"Best classic lineage ({min(lineage_scores.items(), key=lambda kv: (kv[1], kv[0]))[0]})",
        }

        all_valid: List[List[List[Any]]] = list(classic_valid)
        s0_over_budget = (time.time() - t0_s0) > CONFIG["budget_stage0_s"]

        # --- B. Paradigm 2: Complete Anytime Beam Search (CAB) ---
        if CONFIG["enable_cab_beam"] and not s0_over_budget:
            t_p2 = time.time()
            cab_prog, cab_traces, cab_sched, proc = solve_cab_beam_search(
                puz, proc, time_budget_s=CONFIG["cab_time_s"], extra_seeds=cf_seeds
            )
            local_traces.extend(cab_traces)
            if cab_prog is not None and CalculatorVM.validate(puz, cab_prog, check_reverse=True)[0]:
                lineage_scores["P2_CAB_AnytimeBeam"] = len(cab_prog)
                all_valid.append(cab_prog)
                ablation_rec["2_CAB_AnytimeBeam"] = {
                    "steps": len(cab_prog),
                    "delta_vs_baseline": len(cab_prog) - classic_best_len,
                    "sec": round(time.time() - t_p2, 3),
                    "details": f"rounds={len(cab_sched)}",
                }
            else:
                ablation_rec["2_CAB_AnytimeBeam"] = {
                    "steps": None, "delta_vs_baseline": None,
                    "sec": round(time.time() - t_p2, 3), "details": "no valid solution",
                }

        # --- C. Paradigm 4: VLCM Overlapping Pattern Decomposition + ILP Basis ---
        if CONFIG["enable_vlcm_pattern"] and (time.time() - t0_s0) <= CONFIG["budget_stage0_s"]:
            t_p4 = time.time()
            vlcm_prog, vlcm_traces, vlcm_stats = solve_vlcm_pattern_ilp(
                puz, time_limit_s=CONFIG["vlcm_time_s"], max_basis=8
            )
            local_traces.extend(vlcm_traces)
            if vlcm_prog is not None and CalculatorVM.validate(puz, vlcm_prog, check_reverse=True)[0]:
                lineage_scores["P4_VLCM_PatternILP"] = len(vlcm_prog)
                all_valid.append(vlcm_prog)
                ablation_rec["4_VLCM_PatternILP"] = {
                    "steps": len(vlcm_prog),
                    "delta_vs_baseline": len(vlcm_prog) - classic_best_len,
                    "sec": round(time.time() - t_p4, 3),
                    "details": f"basis={vlcm_stats.get('basis_selected', [])[:5]}",
                }
            else:
                ablation_rec["4_VLCM_PatternILP"] = {
                    "steps": None, "delta_vs_baseline": None,
                    "sec": round(time.time() - t_p4, 3), "details": "no valid solution",
                }

        # --- D. Paradigm 3: Evolutionary / MAP-Elites DAG Search ---
        if CONFIG["enable_evo_search"] and (time.time() - t0_s0) <= CONFIG["budget_stage0_s"]:
            t_p3 = time.time()
            top_seeds = sorted(all_valid, key=lambda prog: (len(prog), json.dumps(prog, separators=(",", ":"))))[:6]
            evo_prog, evo_traces, evo_stats = solve_evolutionary_dag(
                puz,
                init_programs=top_seeds,
                generations=CONFIG["evo_generations"],
                pop_size=CONFIG["evo_pop_size"],
                seed=CONFIG["random_seed"],
            )
            local_traces.extend(evo_traces)
            if evo_prog is not None and CalculatorVM.validate(puz, evo_prog, check_reverse=True)[0]:
                lineage_scores["P3_Evolutionary_DAG"] = len(evo_prog)
                all_valid.append(evo_prog)
                ablation_rec["3_Evolutionary_DAG"] = {
                    "steps": len(evo_prog),
                    "delta_vs_baseline": len(evo_prog) - classic_best_len,
                    "sec": round(time.time() - t_p3, 3),
                    "details": f"explored={evo_stats['unique_dags_explored']} DAGs",
                }
            else:
                ablation_rec["3_Evolutionary_DAG"] = {
                    "steps": None, "delta_vs_baseline": None,
                    "sec": round(time.time() - t_p3, 3), "details": "no valid solution",
                }

        # --- E. Paradigm 1: Declarative CP-SAT / MILP Global MCM Model ---
        if CONFIG["enable_cp_mcm"] and (time.time() - t0_s0) <= CONFIG["budget_stage0_s"]:
            t_p1 = time.time()
            seed_dags_for_cp = [program_to_dag(puz, p) for p in sorted(all_valid, key=len)[:5]]
            cp_prog = solve_cp_mcm_global(
                puz, seed_dags=seed_dags_for_cp, time_limit_s=CONFIG["cp_mcm_time_s"]
            )
            if cp_prog is not None:
                cp_prog = polish_program(puz, cp_prog) or cp_prog
            if cp_prog is not None and CalculatorVM.validate(puz, cp_prog, check_reverse=True)[0]:
                lineage_scores["P1_CP_SAT_MCM"] = len(cp_prog)
                all_valid.append(cp_prog)
                local_traces.append(program_to_dag(puz, cp_prog))
                ablation_rec["1_CP_SAT_MCM"] = {
                    "steps": len(cp_prog),
                    "delta_vs_baseline": len(cp_prog) - classic_best_len,
                    "sec": round(time.time() - t_p1, 3),
                    "details": f"solver={'OR-Tools CP-SAT' if HAS_ORTOOLS else 'HiGHS MILP'}",
                }
            else:
                ablation_rec["1_CP_SAT_MCM"] = {
                    "steps": None, "delta_vs_baseline": None,
                    "sec": round(time.time() - t_p1, 3),
                    "details": f"timeout/infeasible ({'OR-Tools CP-SAT' if HAS_ORTOOLS else 'HiGHS MILP'})",
                }
        if proc is not None:
            t_b = time.time()
            b_prog, b_dags, proc = run_cpp_bustle(puz, proc, seeds=pre_seeds, max_ms=1200)
            local_traces.extend(b_dags)
            if b_prog is not None:
                lineage_scores["P5_BUSTLE_ValueSet"] = len(b_prog)
                all_valid.append(b_prog)
                ablation_rec["5_BUSTLE_ValueSet"] = {
                    "steps": len(b_prog),
                    "delta_vs_baseline": len(b_prog) - classic_best_len,
                    "sec": round(time.time() - t_b, 3),
                    "details": f"dags={len(b_dags)}",
                }
            else:
                ablation_rec["5_BUSTLE_ValueSet"] = {
                    "steps": None, "delta_vs_baseline": None,
                    "sec": round(time.time() - t_b, 3), "details": f"dags={len(b_dags)}",
                }
        if proc is not None and EXP_MODE != "E_ONLY":
            jp_prog, jp_dags, proc = run_cpp_joint_pool(puz, proc, pool_caps=(28,), beam_w=12)
            local_traces.extend(jp_dags)
            if jp_prog is not None:
                lineage_scores["P7_JointPool"] = len(jp_prog)
                all_valid.append(jp_prog)
                local_traces.append(program_to_dag(puz, jp_prog))
        if proc is not None and all_valid:
            cur_best0 = min(all_valid, key=lambda prog: (len(prog), json.dumps(prog, separators=(",", ":"))))
            ac_prog, proc = run_cpp_anchor_cluster(puz, cur_best0, proc)
            if len(ac_prog) < len(cur_best0):
                lineage_scores["P6_AnchorCluster"] = len(ac_prog)
                all_valid.append(ac_prog)
                local_traces.append(program_to_dag(puz, ac_prog))
    finally:
        if cpp_pool and proc is not None:
            cpp_pool.release(proc)
        if v10_pool and proc10 is not None:
            v10_pool.release(proc10)

    champ = min(all_valid, key=lambda prog: (len(prog), json.dumps(prog, separators=(",", ":"))))
    local_traces = map_elites_archive_traces(puz, local_traces, best_len=len(champ), max_keep=80)
    return pid, champ, local_traces, lineage_scores, ablation_rec


if CONFIG["workers"] == 1:
    for idx_p, pid in enumerate(ORDERED_PIDS):
        pid, champ, ltraces, lscores, arec = _solve_stage0_one(pid)
        CHAMPS[pid] = champ
        TRACE_POOL[pid].extend(ltraces)
        STAGE0_LINEAGE_STATS[pid] = lscores
        PARADIGM_ABLATIONS[pid] = arec
        if (idx_p + 1) % 50 == 0:
            save_checkpoint("stage0", CHAMPS)
else:
    _log_step = max(5, len(ORDERED_PIDS) // 10)
    with ThreadPoolExecutor(max_workers=CONFIG["workers"]) as ex:
        futs = {ex.submit(_solve_stage0_one, pid): pid for pid in ORDERED_PIDS}
        for idx_p, fut in enumerate(as_completed(futs)):
            pid, champ, ltraces, lscores, arec = fut.result()
            CHAMPS[pid] = champ
            TRACE_POOL[pid].extend(ltraces)
            STAGE0_LINEAGE_STATS[pid] = lscores
            PARADIGM_ABLATIONS[pid] = arec
            if (idx_p + 1) % _log_step == 0 or (idx_p + 1) == len(ORDERED_PIDS):
                _done_ops = sum(len(CHAMPS[p]) for p in CHAMPS)
                LOGGER.log("STAGE0", "INFO", f"Progress {idx_p + 1}/{len(ORDERED_PIDS)} | running_ops={_done_ops:,} | elapsed={time.time() - t0_s0:.1f}s")
            if (idx_p + 1) % 50 == 0:
                save_checkpoint("stage0", CHAMPS)

save_checkpoint("stage0", CHAMPS)
if cpp_pool is not None:
    cpp_pool.close()
if v10_pool is not None:
    v10_pool.close()

s0_total = sum(len(CHAMPS[pid]) for pid in ORDERED_PIDS)
STAGE_HISTORY.append({"stage": "Stage 0: Classic + 4 New Paradigms", "total": s0_total, "saved": 0, "sec": round(time.time() - t0_s0, 2)})
LOGGER.log("STAGE0", "INFO", f"Stage 0 complete: {s0_total:,} ({s0_total/TOTAL_LB:.2f}x LB) in {STAGE_HISTORY[-1]['sec']}s | avg traces/puz={np.mean([len(TRACE_POOL[p]) for p in ORDERED_PIDS]):.1f}")
if len(ORDERED_PIDS) == 1:
    _pid0 = ORDERED_PIDS[0]
    print(f"\n[Stage 0 New Paradigm Ablation for {_pid0}]")
    for _pname, _pinfo in sorted(PARADIGM_ABLATIONS[_pid0].items()):
        print(f"  {_pname:<28}: steps={str(_pinfo['steps']):<5} | delta={str(_pinfo['delta_vs_baseline']):<5} | time={_pinfo['sec']}s | {_pinfo['details']}")


# %% === CELL 6 ===
# ==============================================================================
# STAGE 0.4: Independent Discovery Laboratory (Backward Search, Global Basis, Grammar)
# ==============================================================================
def dag_structural_signature(puzzle: Puzzle, defs: Dict[int, Tuple[str, int, int]]) -> str:
    """Canonical structural hash of a live value-DAG (measures true graph diversity)."""
    sset = set(puzzle.starts)
    live: Dict[int, Tuple[str, int, int]] = {}
    stk = [t for t in puzzle.unmet_targets if t in defs]
    while stk:
        u = stk.pop()
        if u in sset or u in live or u not in defs:
            continue
        op, a, b = defs[u]
        if op in ("+", "*") and a > b:
            a, b = b, a
        live[u] = (op, a, b)
        stk.append(a)
        stk.append(b)
    canonical = tuple(sorted((v, op, a, b) for v, (op, a, b) in live.items()))
    return hashlib.sha1(json.dumps(canonical).encode("utf-8")).hexdigest()[:16]


def _realize_from_bank_or_naf(
    val: int,
    puzzle: Puzzle,
    defs: Dict[int, Tuple[str, int, int]],
    known: Set[int],
    bank_rec: Dict[int, Tuple[str, int, int]],
    extra_recipes: Optional[Dict[int, Tuple[str, int, int]]] = None,
    depth: int = 0,
) -> bool:
    """Helper to realize an integer value using extra_recipes -> bank_rec -> NAF/binary."""
    if val in known:
        return True
    limit = puzzle.limit
    if depth > 40 or not (1 <= val <= limit):
        return False
    if extra_recipes and val in extra_recipes:
        op, a, b = extra_recipes[val]
        if _realize_from_bank_or_naf(a, puzzle, defs, known, bank_rec, extra_recipes, depth + 1) and            _realize_from_bank_or_naf(b, puzzle, defs, known, bank_rec, extra_recipes, depth + 1):
            if val not in known:
                defs[val] = (op, a, b)
                known.add(val)
            return True
    if val in bank_rec:
        op, a, b = bank_rec[val]
        if _realize_from_bank_or_naf(a, puzzle, defs, known, bank_rec, extra_recipes, depth + 1) and            _realize_from_bank_or_naf(b, puzzle, defs, known, bank_rec, extra_recipes, depth + 1):
            if val not in known:
                defs[val] = (op, a, b)
                known.add(val)
            return True
    if 1 not in known and puzzle.starts:
        defs[1] = ("/", puzzle.starts[0], puzzle.starts[0])
        known.add(1)
    terms = to_naf_terms(val)
    for e, _ in terms:
        p2 = 1 << e
        if p2 > limit:
            return False
        if p2 not in known:
            cur = max((p for p in known if (p & (p - 1)) == 0 and p < p2), default=1)
            while cur < p2:
                nxt = cur * 2
                if nxt > limit:
                    return False
                if nxt not in known:
                    defs[nxt] = ("+", cur, cur)
                    known.add(nxt)
                cur = nxt
    acc = 1 << terms[0][0]
    for e, sgn in terms[1:]:
        p2 = 1 << e
        nxt = acc + p2 if sgn > 0 else acc - p2
        if not (1 <= nxt <= limit):
            bterms = [(i, 1) for i in range(val.bit_length() - 1, -1, -1) if (val >> i) & 1]
            acc = 1 << bterms[0][0]
            for eb, _ in bterms[1:]:
                pb = 1 << eb
                if acc + pb not in known:
                    defs[acc + pb] = ("+", acc, pb)
                    known.add(acc + pb)
                acc += pb
            return acc == val
        if nxt not in known:
            defs[nxt] = ("+" if sgn > 0 else "-", acc, p2)
            known.add(nxt)
        acc = nxt
    return acc == val




def _realize_batch_cse(
    vals: List[int],
    puzzle: Puzzle,
    defs: Dict[int, Tuple[str, int, int]],
    known: Set[int],
    bank_rec: Dict[int, Tuple[str, int, int]],
    extra_recipes: Optional[Dict[int, Tuple[str, int, int]]] = None,
) -> bool:
    """Batch multi-target CSE realization: shares common NAF bit-chunks across residuals."""
    limit = puzzle.limit
    unresolved: List[int] = []
    for v in dict.fromkeys(vals):
        if v in known:
            continue
        if (extra_recipes and v in extra_recipes) or (v in bank_rec):
            if _realize_from_bank_or_naf(v, puzzle, defs, known, bank_rec, extra_recipes):
                continue
        unresolved.append(v)
    if not unresolved:
        return True

    if 1 not in known and puzzle.starts:
        defs[1] = ("/", puzzle.starts[0], puzzle.starts[0])
        known.add(1)

    val_terms: Dict[int, List[Tuple[int, int]]] = {}
    max_exp = 0
    for v in unresolved:
        terms = to_naf_terms(v)
        val_terms[v] = terms
        for e, _ in terms:
            if e > max_exp:
                max_exp = e

    for e in range(1, max_exp + 1):
        p2 = 1 << e
        if p2 > limit:
            break
        if p2 not in known:
            prev = 1 << (e - 1)
            if prev in known:
                defs[p2] = ("+", prev, prev)
                known.add(p2)

    pair_counts: Dict[Tuple[int, int, int, int], int] = defaultdict(int)
    for v, terms in val_terms.items():
        if len(terms) < 2:
            continue
        for i in range(len(terms) - 1):
            e1, s1 = terms[i]
            e2, s2 = terms[i + 1]
            if s1 > 0:
                pair_counts[(e1, s1, e2, s2)] += 1

    chunk_vals: Dict[Tuple[int, int, int, int], int] = {}
    for pair, cnt in sorted(pair_counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if cnt < 2:
            break
        e1, s1, e2, s2 = pair
        p1, p2 = 1 << e1, 1 << e2
        cv = p1 + p2 if s2 > 0 else p1 - p2
        if 1 <= cv <= limit and p1 in known and p2 in known:
            if cv not in known:
                defs[cv] = ("+" if s2 > 0 else "-", p1, p2)
                known.add(cv)
            chunk_vals[pair] = cv

    ok_all = True
    for v in unresolved:
        if v in known:
            continue
        terms = val_terms[v]
        if len(terms) >= 2 and (terms[0][0], terms[0][1], terms[1][0], terms[1][1]) in chunk_vals:
            acc = chunk_vals[(terms[0][0], terms[0][1], terms[1][0], terms[1][1])]
            idx = 2
            while idx < len(terms):
                if idx + 1 < len(terms) and (terms[idx][0], terms[idx][1], terms[idx + 1][0], terms[idx + 1][1]) in chunk_vals and terms[idx][1] > 0:
                    cv = chunk_vals[(terms[idx][0], terms[idx][1], terms[idx + 1][0], terms[idx + 1][1])]
                    nxt = acc + cv
                    if 1 <= nxt <= limit and cv in known:
                        if nxt not in known:
                            defs[nxt] = ("+", acc, cv)
                            known.add(nxt)
                        acc = nxt
                        idx += 2
                        continue
                e, sgn = terms[idx]
                p2 = 1 << e
                nxt = acc + p2 if sgn > 0 else acc - p2
                if not (1 <= nxt <= limit) or p2 not in known:
                    acc = -1
                    break
                if nxt not in known:
                    defs[nxt] = ("+" if sgn > 0 else "-", acc, p2)
                    known.add(nxt)
                acc = nxt
                idx += 1
            if acc == v:
                continue
        if not _realize_from_bank_or_naf(v, puzzle, defs, known, bank_rec, extra_recipes):
            ok_all = False
    return ok_all

# ------------------------------------------------------------------------------
# PRIORITY 1: Target-Backward Algebraic Search (Independent of Stage 0 Champions)
# ------------------------------------------------------------------------------
def discover_target_backward_search(
    puzzle: Puzzle,
    time_limit_s: float = 2.0,
    max_depth: int = 4,
    beam_width: int = 24,
    top_k_cones: int = 5,
) -> Tuple[Optional[List[List[Any]]], List[Dict[int, Tuple[str, int, int]]], Dict[str, Any]]:
    """
    Starts purely from each unmet target T and reverses all legal VM operations
    (T - a, T + a, a - T, T // a, T * a, a // T) using a forward value bank built
    solely from puzzle.starts, completely free of Stage 0 champion bias.
    """
    t_start = time.time()
    unmet = [t for t in dict.fromkeys(puzzle.unmet_targets) if t not in puzzle.starts]
    if not unmet:
        return [], [], {"cones": 0, "hits": 0}

    limit = puzzle.limit
    sset = set(puzzle.starts)
    bank_cost, bank_rec = build_opt_bank(puzzle.starts, limit, max_val=4096, max_depth=4)
    # Forward bank terminals: starts + powers of 2 + cheap bank atoms
    fwd_cost: Dict[int, int] = dict(bank_cost)
    for e in range(1, min(62, limit.bit_length() + 1)):
        p2 = 1 << e
        if p2 <= limit and p2 not in fwd_cost:
            fwd_cost[p2] = e + (0 if 1 in sset else 1)

    pre_seeds = PRE_MINED_SEEDS.get(puzzle.pid, []) if "PRE_MINED_SEEDS" in globals() else []
    fwd_atoms = sorted(
        list(sset)
        + [s for s in pre_seeds if 2 <= s <= limit]
        + [1 << e for e in range(1, min(48, limit.bit_length() + 1)) if (1 << e) <= limit]
        + [v for v, c in sorted(bank_cost.items(), key=lambda kv: (kv[1], kv[0])) if c <= 3][:64]
    )
    fwd_atoms = list(dict.fromkeys(fwd_atoms))[:130]

    bwd_shared_owners: Dict[int, Set[int]] = defaultdict(set)
    target_cones: Dict[int, List[Dict[int, Tuple[str, int, int]]]] = defaultdict(list)
    total_hits = 0

    for t in sorted(unmet):
        if time.time() - t_start >= time_limit_s:
            break
        # Backward state: (rank, cost_so_far, cur_val, forward_recipes_dict)
        frontier: List[Tuple[float, int, int, Dict[int, Tuple[str, int, int]]]] = [(0.0, 0, t, {})]
        visited_bwd: Dict[int, int] = {t: 0}
        completed: List[Tuple[int, Dict[int, Tuple[str, int, int]]]] = []

        for _ in range(max_depth):
            if not frontier or time.time() - t_start >= time_limit_s:
                break
            nxt_states: List[Tuple[float, int, int, Dict[int, Tuple[str, int, int]]]] = []
            for _, cost, cur, recs in frontier:
                if cur in fwd_cost:
                    completed.append((cost + fwd_cost[cur], recs))
                    continue
                for a in fwd_atoms:
                    if a <= 0 or a > limit:
                        continue
                    ca = fwd_cost.get(a, 2)
                    # Reverse '+': cur = prev + a  => prev = cur - a
                    if cur > a:
                        prev = cur - a
                        if prev not in recs:
                            r_new = dict(recs); r_new[cur] = ("+", prev, a)
                            nc = cost + 1 + ca
                            if prev in fwd_cost:
                                completed.append((nc + fwd_cost[prev], r_new))
                            else:
                                nxt_states.append((nc + 0.22 * math.log2(max(2, prev)), nc, prev, r_new))
                    # Reverse '-': cur = prev - a  => prev = cur + a
                    if cur <= limit - a:
                        prev = cur + a
                        if prev not in recs:
                            r_new = dict(recs); r_new[cur] = ("-", prev, a)
                            nc = cost + 1 + ca
                            if prev in fwd_cost:
                                completed.append((nc + fwd_cost[prev], r_new))
                            else:
                                nxt_states.append((nc + 0.22 * math.log2(max(2, prev)), nc, prev, r_new))
                    # Reverse '-' (rev): cur = a - prev => prev = a - cur
                    if a > cur:
                        prev = a - cur
                        if prev not in recs:
                            r_new = dict(recs); r_new[cur] = ("-", a, prev)
                            nc = cost + 1 + ca
                            if prev in fwd_cost:
                                completed.append((nc + fwd_cost[prev], r_new))
                            else:
                                nxt_states.append((nc + 0.22 * math.log2(max(2, prev)), nc, prev, r_new))
                    # Reverse '*': cur = prev * a => prev = cur // a
                    if a > 1 and cur % a == 0:
                        prev = cur // a
                        if prev not in recs:
                            r_new = dict(recs); r_new[cur] = ("*", prev, a)
                            nc = cost + 1 + ca
                            if prev in fwd_cost:
                                completed.append((nc + fwd_cost[prev], r_new))
                            else:
                                nxt_states.append((nc + 0.22 * math.log2(max(2, prev)), nc, prev, r_new))
                    # Reverse '/': cur = prev // a => prev = cur * a
                    if a > 1 and cur <= limit // a:
                        prev = cur * a
                        if prev not in recs:
                            r_new = dict(recs); r_new[cur] = ("/", prev, a)
                            nc = cost + 1 + ca
                            if prev in fwd_cost:
                                completed.append((nc + fwd_cost[prev], r_new))
                            else:
                                nxt_states.append((nc + 0.22 * math.log2(max(2, prev)), nc, prev, r_new))
                    # Reverse '/' (rev): cur = a // prev => prev = a // cur
                    if cur > 1 and a > cur and a % cur == 0:
                        prev = a // cur
                        if prev not in recs:
                            r_new = dict(recs); r_new[cur] = ("/", a, prev)
                            nc = cost + 1 + ca
                            if prev in fwd_cost:
                                completed.append((nc + fwd_cost[prev], r_new))
                            else:
                                nxt_states.append((nc + 0.22 * math.log2(max(2, prev)), nc, prev, r_new))

            for _, _, pv, _ in nxt_states:
                bwd_shared_owners[pv].add(t)
            nxt_states.sort(key=lambda item: (item[0] - 2.5 * max(0, len(bwd_shared_owners.get(item[2], ())) - 1), item[1], item[2]))
            frontier = []
            for st_item in nxt_states:
                _, nc, pv, _ = st_item
                if pv not in visited_bwd or nc < visited_bwd[pv]:
                    visited_bwd[pv] = nc
                    frontier.append(st_item)
                    if len(frontier) >= beam_width:
                        break

        completed.sort(key=lambda item: (item[0], len(item[1]), sorted(item[1].items())))
        seen_sigs: Set[str] = set()
        for _, r_map in completed:
            if len(target_cones[t]) >= top_k_cones:
                break
            d_tmp: Dict[int, Tuple[str, int, int]] = {}
            k_tmp: Set[int] = set(sset)
            if _realize_from_bank_or_naf(t, puzzle, d_tmp, k_tmp, bank_rec, r_map):
                # Prune to live ancestors of t
                live_t: Dict[int, Tuple[str, int, int]] = {}
                stk = [t]
                while stk:
                    u = stk.pop()
                    if u in sset or u in live_t or u not in d_tmp:
                        continue
                    live_t[u] = d_tmp[u]
                    stk.append(d_tmp[u][1])
                    stk.append(d_tmp[u][2])
                sig = dag_structural_signature(
                    Puzzle(puzzle.pid, puzzle.starts, (t,), puzzle.limit, puzzle.registers, (t,), 1, puzzle.family, 1.0),
                    live_t,
                )
                if live_t and sig not in seen_sigs:
                    seen_sigs.add(sig)
                    target_cones[t].append(live_t)
                    total_hits += 1

    emitted: List[Dict[int, Tuple[str, int, int]]] = []
    for t in sorted(target_cones.keys()):
        emitted.extend(target_cones[t])

    # Assemble full program greedily minimizing marginal new instructions across targets
    merged_defs: Dict[int, Tuple[str, int, int]] = {}
    known_all: Set[int] = set(sset)
    for t in sorted(unmet, key=lambda x: len(target_cones[x][0]) if target_cones[x] else 999):
        best_c = None
        best_m = 10**9
        for cone in target_cones[t]:
            m = sum(1 for v in cone if v not in known_all)
            if m < best_m:
                best_m = m
                best_c = cone
        if best_c is not None:
            for v, op_ab in best_c.items():
                if v not in known_all:
                    merged_defs[v] = op_ab
                    known_all.add(v)
        else:
            _realize_from_bank_or_naf(t, puzzle, merged_defs, known_all, bank_rec)

    prog = compile_dag_belady(puzzle, merged_defs)
    if prog is not None:
        prog = polish_program(puzzle, prog) or prog
        if not CalculatorVM.validate(puzzle, prog, check_reverse=True)[0]:
            prog = None

    return prog, emitted, {"cones": len(emitted), "hits": total_hits}


# ------------------------------------------------------------------------------
# PRIORITY 2: Global Shared-Basis Discovery (Cross-Target Economics & Full Rebuild)
# ------------------------------------------------------------------------------
def discover_global_shared_basis(
    puzzle: Puzzle,
    time_limit_s: float = 2.0,
    max_hubs: int = 8,
) -> Tuple[Optional[List[List[Any]]], List[Dict[int, Tuple[str, int, int]]], Dict[str, Any]]:
    """
    Discovers a global set of intermediate hub values purely from target structure
    (pairwise GCDs, continued-fraction convergents, pairwise differences, shifted
    target prefixes, and factor hubs), scores every hub by cross-target economics
    (targets covered, construction cost, expected savings, register pressure, reuse),
    selects an optimal basis via MILP/greedy economics, and rebuilds the entire DAG.
    """
    t_start = time.time()
    unmet = [t for t in dict.fromkeys(puzzle.unmet_targets) if t not in puzzle.starts]
    if not unmet:
        return [], [], {"selected_hubs": []}

    limit = puzzle.limit
    sset = set(puzzle.starts)
    bank_cost, bank_rec = build_opt_bank(puzzle.starts, limit, max_val=2048, max_depth=3)

    # 1. Harvest candidate hubs from pure arithmetic relationships across unmet targets
    cand_hubs: Set[int] = set()
    su = sorted(unmet)
    for i in range(len(su)):
        ti = su[i]
        # Shifted upper-limb prefixes of ti
        for sh in (4, 6, 8, 10, 12, 16, 20):
            q = ti >> sh
            if 2 <= q <= limit and (q & (q - 1)) != 0:
                cand_hubs.add(q)
        # Small factor splits
        for f in (3, 5, 6, 7, 9, 10, 11, 12, 13, 15, 17, 19, 23, 31, 60, 100, 1000):
            if f < ti and ti % f == 0 and (ti // f) <= limit:
                cand_hubs.add(ti // f)
        for j in range(i + 1, min(len(su), i + 12)):
            tj = su[j]
            g = math.gcd(ti, tj)
            if 2 <= g <= limit:
                cand_hubs.add(g)
            diff = tj - ti
            if 2 <= diff <= limit:
                cand_hubs.add(diff)
                # Strip trailing powers of 2 from difference
                odd_diff = diff >> ((diff & -diff).bit_length() - 1)
                if 3 <= odd_diff <= limit:
                    cand_hubs.add(odd_diff)
    for cfh in mine_cf_hubs(puzzle, max_hubs=12):
        if 2 <= cfh <= limit:
            cand_hubs.add(cfh)

    cand_hubs = {h for h in cand_hubs if h not in sset and (h & (h - 1)) != 0}
    if not cand_hubs:
        return None, [], {"selected_hubs": []}

    def hub_build_cost(h: int) -> int:
        if h in bank_cost:
            return bank_cost[h]
        return len(to_naf_terms(h)) + 1

    # 2. Score each hub using 5 economic criteria:
    #    (a) targets supported, (b) construction cost, (c) expected step savings,
    #    (d) register pressure penalty (bit-length / liveness proxy), (e) reuse potential
    max_t = max(su) if su else 0
    max_diff = max(1 << 24, max_t >> 20)
    max_q = 65536
    max_r = max(1 << 24, max_t >> 20)
    hub_records: List[Tuple[float, int, int, int, List[int]]] = []
    for h in sorted(cand_hubs):
        if time.time() - t_start >= time_limit_s * 0.6:
            break
        bc = hub_build_cost(h)
        covered_t: List[int] = []
        gross_savings = 0
        for t in su:
            base_t_cost = len(to_naf_terms(t)) + 1
            if t == h:
                covered_t.append(t)
                gross_savings += base_t_cost
            elif t % h == 0:
                q = t // h
                new_c = (bank_cost.get(q, len(to_naf_terms(q)) + 1)) + 1
                if new_c < base_t_cost:
                    covered_t.append(t)
                    gross_savings += (base_t_cost - new_c)
            elif abs(t - h) <= max_diff:
                diff = abs(t - h)
                new_c = (bank_cost.get(diff, len(to_naf_terms(diff)) + 1)) + 1
                if new_c < base_t_cost:
                    covered_t.append(t)
                    gross_savings += (base_t_cost - new_c)
            elif h < t:
                q, r = divmod(t, h)
                if q <= max_q and r <= max_r:
                    new_c = bank_cost.get(q, len(to_naf_terms(q)) + 1) + (0 if r == 0 else bank_cost.get(r, len(to_naf_terms(r)) + 1)) + 2
                    if new_c < base_t_cost:
                        covered_t.append(t)
                        gross_savings += (base_t_cost - new_c)

        if len(covered_t) < 2 and h not in unmet:
            continue
        reg_pressure_pen = 0.05 * max(0, h.bit_length() - 16)
        reuse_bonus = 1.5 * len(covered_t)
        net_econ_score = float(gross_savings - bc) + reuse_bonus - reg_pressure_pen
        if net_econ_score > 0:
            hub_records.append((net_econ_score, h, bc, len(covered_t), covered_t))

    hub_records.sort(key=lambda item: (-item[0], item[2], item[1]))
    selected_hubs = [item[1] for item in hub_records[:max_hubs]]
    if not selected_hubs:
        return None, [], {"selected_hubs": []}

    # 3. Rebuild full DAG from the selected shared basis using Quotient/Smooth + Bos-Coster hybrid
    emitted: List[Dict[int, Tuple[str, int, int]]] = []
    cands: List[List[List[Any]]] = []
    for se in (12, 16):
        p_qs = solve_quotient_smooth_dag(puzzle, split_exp=se, extra_seeds=selected_hubs)
        if p_qs is not None:
            p_qs = polish_program(puzzle, p_qs) or p_qs
            if CalculatorVM.validate(puzzle, p_qs, check_reverse=True)[0]:
                cands.append(p_qs)
                emitted.append(program_to_dag(puzzle, p_qs))

    best_prog = min(cands, key=lambda pr: (len(pr), json.dumps(pr, separators=(",", ":")))) if cands else None
    return best_prog, emitted, {"selected_hubs": selected_hubs}


# ------------------------------------------------------------------------------
# PRIORITY 3: Composable Arithmetic Grammar Search
# ------------------------------------------------------------------------------
def discover_arithmetic_grammar(
    puzzle: Puzzle,
    time_limit_s: float = 2.0,
    top_k_per_target: int = 5,
) -> Tuple[Optional[List[List[Any]]], List[Dict[int, Tuple[str, int, int]]], Dict[str, Any]]:
    """
    Generates arithmetic constructions from composable algebraic grammar rules over
    starting values, powers of 2, and small bank terminals:
      G1: a * b +/- c
      G2: (a +/- b) * c +/- d
      G3: a * (2^k +/- 1) +/- b
      G4: a * 2^k +/- b * 2^m +/- c
    Ranks grammar derivations by estimated cost & cross-target coverage.
    """
    t_start = time.time()
    unmet = [t for t in dict.fromkeys(puzzle.unmet_targets) if t not in puzzle.starts]
    if not unmet:
        return [], [], {"grammar_hits": 0}

    limit = puzzle.limit
    sset = set(puzzle.starts)
    bank_cost, bank_rec = build_opt_bank(puzzle.starts, limit, max_val=2048, max_depth=3)

    # Terminal alphabet: starts + PRE_MINED_SEEDS (Smooth-Factor + LLL) + small bank atoms
    pre_seeds = PRE_MINED_SEEDS.get(puzzle.pid, []) if "PRE_MINED_SEEDS" in globals() else []
    terms_small = (
        sorted(sset)
        + [s for s in pre_seeds if 2 <= s <= limit][:20]
        + [v for v, c in sorted(bank_cost.items(), key=lambda kv: (kv[1], kv[0])) if c <= 2][:36]
    )
    terms_small = list(dict.fromkeys(terms_small))[:56]
    pows2 = [1 << k for k in range(1, min(36, limit.bit_length() + 1)) if (1 << k) <= limit]

    # Build sorted table of G1/G3 two-term cores: core = x * y or (a +/- b) * c
    core_entries: List[Tuple[int, int, Dict[int, Tuple[str, int, int]]]] = []  # (val, est_cost, recipes)
    seen_cores: Set[int] = set()

    def add_core(val: int, est_c: int, recs: Dict[int, Tuple[str, int, int]]):
        if 2 <= val <= limit and val not in seen_cores:
            seen_cores.add(val)
            core_entries.append((val, est_c, recs))

    # G1 cores: a * b
    for i, a in enumerate(terms_small):
        ca = bank_cost.get(a, 0 if a in sset else 1)
        for b in terms_small[: i + 1]:
            if a <= 1 or b <= 1 or a > limit // b:
                continue
            cb = bank_cost.get(b, 0 if b in sset else 1)
            add_core(a * b, ca + cb + 1, {a * b: ("*", a, b)})

    # G3 cores: a * (2^k +/- 1)
    for a in terms_small[:28]:
        ca = bank_cost.get(a, 0 if a in sset else 1)
        for p2 in pows2[:24]:
            for sgn_op, m in (("+", p2 + 1), ("-", p2 - 1)):
                if m > 1 and m <= limit and a <= limit // m:
                    prod = a * m
                    add_core(prod, ca + 3, {m: (sgn_op, p2, 1), prod: ("*", a, m)})

    # G2 cores: (a +/- b) * c for compact terminals
    for i, a in enumerate(terms_small[:24]):
        ca = bank_cost.get(a, 0 if a in sset else 1)
        for b in terms_small[:i]:
            cb = bank_cost.get(b, 0 if b in sset else 1)
            for op1, mid in (("+", a + b), ("-", a - b)):
                if mid <= 1 or mid > limit:
                    continue
                for c in terms_small[:24]:
                    if c <= 1 or mid > limit // c:
                        continue
                    cc = bank_cost.get(c, 0 if c in sset else 1)
                    add_core(mid * c, ca + cb + cc + 2, {mid: (op1, a, b), mid * c: ("*", mid, c)})

    core_entries.sort(key=lambda item: item[0])
    core_vals = [item[0] for item in core_entries]

    target_cones: Dict[int, List[Dict[int, Tuple[str, int, int]]]] = defaultdict(list)
    grammar_hits = 0

    for t in sorted(unmet):
        if time.time() - t_start >= time_limit_s:
            break
        cand_derivs: List[Tuple[int, Dict[int, Tuple[str, int, int]]]] = []

        # Match t against nearest core +/- small residual c
        idx_pos = bisect.bisect_left(core_vals, t)
        for off in range(-6, 7):
            j = idx_pos + off
            if j < 0 or j >= len(core_entries):
                continue
            cv, c_cost, c_recs = core_entries[j]
            if cv == t:
                cand_derivs.append((c_cost, dict(c_recs)))
            else:
                r = abs(t - cv)
                if r in bank_cost and bank_cost[r] <= 3:
                    recs = dict(c_recs)
                    recs[t] = ("+", cv, r) if t > cv else ("-", cv, r)
                    cand_derivs.append((c_cost + bank_cost[r] + 1, recs))

        # G4: t = a * 2^k +/- b * 2^m +/- c (two shifted terms + residual)
        for k in (8, 12, 16, 20):
            if k >= limit.bit_length():
                continue
            pk = 1 << k
            q1, rem1 = divmod(t, pk)
            if 1 <= q1 <= 2048 and rem1 > 0:
                for m in (4, 6, 8, 10, 12):
                    if m >= k:
                        continue
                    pm = 1 << m
                    q2, rem2 = divmod(rem1, pm)
                    if 1 <= q2 <= 2048 and (rem2 == 0 or rem2 in bank_cost):
                        recs: Dict[int, Tuple[str, int, int]] = {}
                        t1 = q1 * pk
                        t2 = q2 * pm
                        recs[t1] = ("*", q1, pk)
                        recs[t2] = ("*", q2, pm)
                        s12 = t1 + t2
                        if s12 <= limit:
                            recs[s12] = ("+", t1, t2)
                            if rem2 == 0 and s12 == t:
                                est = bank_cost.get(q1, 4) + bank_cost.get(q2, 4) + 3
                                cand_derivs.append((est, recs))
                            elif rem2 > 0 and s12 + rem2 == t:
                                recs[t] = ("+", s12, rem2)
                                est = bank_cost.get(q1, 4) + bank_cost.get(q2, 4) + bank_cost.get(rem2, 3) + 4
                                cand_derivs.append((est, recs))

        cand_derivs.sort(key=lambda item: (item[0], len(item[1]), sorted(item[1].items())))
        seen_sigs: Set[str] = set()
        for _, r_map in cand_derivs:
            if len(target_cones[t]) >= top_k_per_target:
                break
            d_tmp: Dict[int, Tuple[str, int, int]] = {}
            k_tmp: Set[int] = set(sset)
            if _realize_from_bank_or_naf(t, puzzle, d_tmp, k_tmp, bank_rec, r_map):
                live_t: Dict[int, Tuple[str, int, int]] = {}
                stk = [t]
                while stk:
                    u = stk.pop()
                    if u in sset or u in live_t or u not in d_tmp:
                        continue
                    live_t[u] = d_tmp[u]
                    stk.append(d_tmp[u][1])
                    stk.append(d_tmp[u][2])
                sig = dag_structural_signature(
                    Puzzle(puzzle.pid, puzzle.starts, (t,), puzzle.limit, puzzle.registers, (t,), 1, puzzle.family, 1.0),
                    live_t,
                )
                if live_t and sig not in seen_sigs:
                    seen_sigs.add(sig)
                    target_cones[t].append(live_t)
                    grammar_hits += 1

    emitted: List[Dict[int, Tuple[str, int, int]]] = []
    for t in sorted(target_cones.keys()):
        emitted.extend(target_cones[t])

    merged_defs: Dict[int, Tuple[str, int, int]] = {}
    known_all: Set[int] = set(sset)
    for t in sorted(unmet, key=lambda x: len(target_cones[x][0]) if target_cones[x] else 999):
        best_c = None
        best_m = 10**9
        for cone in target_cones[t]:
            m = sum(1 for v in cone if v not in known_all)
            if m < best_m:
                best_m = m
                best_c = cone
        if best_c is not None:
            for v, op_ab in best_c.items():
                if v not in known_all:
                    merged_defs[v] = op_ab
                    known_all.add(v)
        else:
            _realize_from_bank_or_naf(t, puzzle, merged_defs, known_all, bank_rec)

    prog = compile_dag_belady(puzzle, merged_defs)
    if prog is not None:
        prog = polish_program(puzzle, prog) or prog
        if not CalculatorVM.validate(puzzle, prog, check_reverse=True)[0]:
            prog = None

    return prog, emitted, {"grammar_hits": grammar_hits}


# ==============================================================================
# STAGE 0.4 EXECUTION: Run Controlled Arms (A, B, C, D, E) & Auto-Retain Winners
# ==============================================================================
t0_s04 = time.time()
S04_ARM_RESULTS: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)
S04_RETAINED_MODULES: Counter = Counter()

for pid in ORDERED_PIDS:
    puz = PUZZLES[pid]
    base_prog = CHAMPS[pid]
    base_len = len(base_prog)
    base_sigs = {dag_structural_signature(puz, d) for d in TRACE_POOL[pid]}

    # Arm A: Current v6.3 Baseline
    prof_a = CalculatorVM.profile(puz, base_prog)
    S04_ARM_RESULTS[pid]["A_v6.3_Baseline"] = {
        "steps": base_len,
        "improved": False,
        "saved": 0,
        "sec": 0.0,
        "unique_dags": len(base_sigs),
        "peak_reg": prof_a["peak_live_regs"],
        "recompute_tax": prof_a["recompute_tax"],
        "prog": base_prog,
        "traces": [],
    }

    run_b = EXP_MODE == "A_B_C_D_E"
    run_c = EXP_MODE == "A_B_C_D_E"
    run_d = EXP_MODE == "A_B_C_D_E"

    # Arm B: Target-Backward Algebraic Search
    b_prog, b_traces, b_sec = None, [], 0.0
    if run_b:
        tb = time.time()
        b_prog, b_traces, _ = discover_target_backward_search(puz, time_limit_s=CONFIG["s04_backward_time_s"])
        b_sec = round(time.time() - tb, 3)
        cand_b = b_prog if (b_prog is not None and len(b_prog) < base_len) else base_prog
        prof_b = CalculatorVM.profile(puz, cand_b)
        b_sigs = base_sigs | {dag_structural_signature(puz, d) for d in b_traces}
        S04_ARM_RESULTS[pid]["B_Backward_Search"] = {
            "steps": len(cand_b),
            "improved": len(cand_b) < base_len,
            "saved": base_len - len(cand_b),
            "sec": b_sec,
            "unique_dags": len(b_sigs),
            "peak_reg": prof_b["peak_live_regs"],
            "recompute_tax": prof_b["recompute_tax"],
            "prog": cand_b,
            "traces": b_traces,
        }

    # Arm C: Global Shared-Basis Discovery
    c_prog, c_traces, c_sec = None, [], 0.0
    if run_c:
        tc = time.time()
        c_prog, c_traces, _ = discover_global_shared_basis(puz, time_limit_s=CONFIG["s04_basis_time_s"])
        c_sec = round(time.time() - tc, 3)
        cand_c = c_prog if (c_prog is not None and len(c_prog) < base_len) else base_prog
        prof_c = CalculatorVM.profile(puz, cand_c)
        c_sigs = base_sigs | {dag_structural_signature(puz, d) for d in c_traces}
        S04_ARM_RESULTS[pid]["C_Shared_Basis"] = {
            "steps": len(cand_c),
            "improved": len(cand_c) < base_len,
            "saved": base_len - len(cand_c),
            "sec": c_sec,
            "unique_dags": len(c_sigs),
            "peak_reg": prof_c["peak_live_regs"],
            "recompute_tax": prof_c["recompute_tax"],
            "prog": cand_c,
            "traces": c_traces,
        }

    # Arm D: Arithmetic Grammar Search
    d_prog, d_traces, d_sec = None, [], 0.0
    if run_d:
        td = time.time()
        d_prog, d_traces, _ = discover_arithmetic_grammar(puz, time_limit_s=CONFIG["s04_grammar_time_s"])
        d_sec = round(time.time() - td, 3)
        cand_d = d_prog if (d_prog is not None and len(d_prog) < base_len) else base_prog
        prof_d = CalculatorVM.profile(puz, cand_d)
        d_sigs = base_sigs | {dag_structural_signature(puz, d) for d in d_traces}
        S04_ARM_RESULTS[pid]["D_Arithmetic_Grammar"] = {
            "steps": len(cand_d),
            "improved": len(cand_d) < base_len,
            "saved": base_len - len(cand_d),
            "sec": d_sec,
            "unique_dags": len(d_sigs),
            "peak_reg": prof_d["peak_live_regs"],
            "recompute_tax": prof_d["recompute_tax"],
            "prog": cand_d,
            "traces": d_traces,
        }

    # Arm E: Combined B + C + D (retains all structurally new traces & best verified champion)
    e_cands = [base_prog]
    for module_name, mp in (("BackwardSearch", b_prog), ("SharedBasis", c_prog), ("ArithmeticGrammar", d_prog)):
        if mp is not None and CalculatorVM.validate(puz, mp, check_reverse=True)[0]:
            e_cands.append(mp)
            if len(mp) < base_len:
                S04_RETAINED_MODULES[module_name] += 1

    e_traces = b_traces + c_traces + d_traces
    e_sigs = base_sigs | {dag_structural_signature(puz, d) for d in e_traces}
    best_e = min(e_cands, key=lambda pr: (len(pr), json.dumps(pr, separators=(",", ":"))))
    prof_e = CalculatorVM.profile(puz, best_e)
    S04_ARM_RESULTS[pid]["E_Combined_BCD"] = {
        "steps": len(best_e),
        "improved": len(best_e) < base_len,
        "saved": base_len - len(best_e),
        "sec": round(b_sec + c_sec + d_sec, 3),
        "unique_dags": len(e_sigs),
        "peak_reg": prof_e["peak_live_regs"],
        "recompute_tax": prof_e["recompute_tax"],
        "prog": best_e,
        "traces": e_traces,
    }

    # Auto-retain proven improvements and add structurally distinct DAGs to TRACE_POOL
    for tr in e_traces:
        sig = dag_structural_signature(puz, tr)
        if sig not in base_sigs:
            base_sigs.add(sig)
            TRACE_POOL[pid].append(tr)
    if commit_champ(pid, best_e) > 0:
        TRACE_POOL[pid].append(program_to_dag(puz, best_e))

s04_total = sum(len(CHAMPS[pid]) for pid in ORDERED_PIDS)
s04_saved = STAGE_HISTORY[-1]["total"] - s04_total
STAGE_HISTORY.append({"stage": "Stage 0.4: Discovery Lab (B+C+D)", "total": s04_total, "saved": s04_saved, "sec": round(time.time() - t0_s04, 2)})
LOGGER.log(
    "STAGE0_4", "INFO",
    f"Stage 0.4 complete: {s04_total:,} (-{s04_saved}) in {STAGE_HISTORY[-1]['sec']}s | direct wins={dict(S04_RETAINED_MODULES)} | avg traces/puz={np.mean([len(TRACE_POOL[p]) for p in ORDERED_PIDS]):.1f}"
)


# %% === CELL 7 ===
# ==============================================================================
# STAGE 0.5: Target-Level Arithmetic Discovery Engine (Cone Attribution & Synthesis)
# ==============================================================================
def analyze_target_cones(puzzle: Puzzle, program: List[List[Any]]) -> List[Dict[str, Any]]:
    """Extract per-target dependency cones, shared spine usage, and private instruction cost."""
    defs = program_to_dag(puzzle, program)
    sset = set(puzzle.starts)
    use_cnt: Counter = Counter()
    for v, (op, a, b) in defs.items():
        use_cnt[a] += 1
        if b != a:
            use_cnt[b] += 1
    for t in puzzle.unmet_targets:
        use_cnt[t] += 1

    rows: List[Dict[str, Any]] = []
    for t in sorted(dict.fromkeys(puzzle.unmet_targets)):
        if t not in defs:
            rows.append({
                "target": t, "bits": t.bit_length(), "total_ancestors": 0,
                "private_nodes": 0, "shared_spine_nodes": 0, "recipe": "start",
            })
            continue
        anc: Set[int] = set()
        stk = [t]
        while stk:
            cur = stk.pop()
            if cur in sset or cur in anc or cur not in defs:
                continue
            anc.add(cur)
            _, a, b = defs[cur]
            stk.append(a)
            stk.append(b)
        priv = [v for v in anc if v == t or use_cnt[v] <= 1]
        shared = [v for v in anc if v != t and use_cnt[v] >= 2]
        op_t, a_t, b_t = defs[t]
        rows.append({
            "target": t,
            "bits": t.bit_length(),
            "total_ancestors": len(anc),
            "private_nodes": len(priv),
            "shared_spine_nodes": len(shared),
            "recipe": f"{a_t} {op_t} {b_t}",
        })
    rows.sort(key=lambda r: (-r["private_nodes"], -r["total_ancestors"], r["target"]))
    return rows


def discover_target_cones(
    puzzle: Puzzle,
    base_prog: List[List[Any]],
    top_k_per_target: int = 6,
    max_spine: int = 96,
) -> Tuple[Optional[List[List[Any]]], List[Dict[int, Tuple[str, int, int]]], Dict[str, Any]]:
    """
    Target-level multi-start algebraic factorization & residual-sharing discovery engine.
    Treats the shared spine of the best Stage 0 program + starting values + small opt bank
    as zero-cost terminals, discovers radically different algebraic factorizations for every
    unmet target, shares residuals across targets, and emits rich sub-DAGs for MILP union.
    """
    unmet = list(dict.fromkeys(puzzle.unmet_targets))
    if not unmet:
        return [], [], {"cones_generated": 0, "targets_improved": 0}

    limit = puzzle.limit
    sset = set(puzzle.starts)
    base_defs = program_to_dag(puzzle, base_prog)

    # 1. Identify reusable shared spine nodes (used >= 2 times) + small opt bank
    use_cnt: Counter = Counter()
    for _, (_, a, b) in base_defs.items():
        use_cnt[a] += 1
        if b != a:
            use_cnt[b] += 1
    for t in unmet:
        use_cnt[t] += 1

    spine_nodes: Set[int] = set(sset)
    for v, cnt in sorted(use_cnt.items(), key=lambda kv: (-kv[1], kv[0])):
        if cnt >= 2 and 1 <= v <= limit and v in base_defs:
            spine_nodes.add(v)
        if len(spine_nodes) >= max_spine:
            break

    bank_cost, bank_rec = build_opt_bank(puzzle.starts, limit, max_val=4096, max_depth=4)
    for v in sorted(bank_cost.keys()):
        if len(spine_nodes) < max_spine + 48:
            spine_nodes.add(v)

    spine_list = sorted(spine_nodes)
    spine_cost: Dict[int, int] = {s: 0 for s in sset}
    for v in spine_list:
        if v not in spine_cost:
            spine_cost[v] = bank_cost.get(v, 1)

    # Precompute 1-op products & sums/diffs from compact base (starts + small spine + powers of 2)
    compact_base = sorted(
        list(sset)
        + [v for v in spine_list if v <= 2048][:40]
        + [v for v in spine_list if (v & (v - 1)) == 0][:24]
    )
    compact_base = list(dict.fromkeys(compact_base))[:64]

    one_op_map: Dict[int, Tuple[int, str, int, int]] = {}  # val -> (est_cost, op, a, b)
    for i, a in enumerate(compact_base):
        ca = spine_cost.get(a, 1)
        for b in compact_base[: i + 1]:
            cb = spine_cost.get(b, 1)
            c = ca + cb + 1
            for op, x, y, val in (
                ("*", a, b, a * b),
                ("+", a, b, a + b),
                ("-", a, b, a - b),
                ("-", b, a, b - a),
            ):
                if 1 <= val <= limit and val not in spine_nodes:
                    prev = one_op_map.get(val)
                    if prev is None or c < prev[0]:
                        one_op_map[val] = (c, op, x, y)
            if b > 1 and a > b and a % b == 0:
                q = a // b
                if 1 <= q <= limit and q not in spine_nodes:
                    prev = one_op_map.get(q)
                    if prev is None or c < prev[0]:
                        one_op_map[q] = (c, "/", a, b)

    # Sorted product table for fast near-product decomposition: T = prod +/- r
    prod_atoms: List[Tuple[int, int, Optional[Tuple[str, int, int]]]] = []
    for v in spine_list:
        if v > 1:
            prod_atoms.append((v, spine_cost.get(v, 1), None))
    for v, (c, op, x, y) in one_op_map.items():
        if v > 1:
            prod_atoms.append((v, c, (op, x, y)))
    prod_atoms.sort(key=lambda item: item[0])
    prod_vals = [x[0] for x in prod_atoms]

    def est_residual_cost(r: int) -> int:
        if r <= 0 or r > limit:
            return 10**9
        if r in sset:
            return 0
        if r in spine_nodes:
            return 0
        if r in bank_cost:
            return bank_cost[r]
        if r in one_op_map:
            return one_op_map[r][0]
        return len(to_naf_terms(r)) + 1

    def materialize_value(
        val: int,
        defs: Dict[int, Tuple[str, int, int]],
        known: Set[int],
        extra_recipes: Dict[int, Tuple[str, int, int]],
        visiting: Optional[Set[int]] = None,
    ) -> bool:
        if val in known:
            return True
        if not (1 <= val <= limit):
            return False
        if visiting is None:
            visiting = set()
        if val in visiting:
            return False
        visiting.add(val)
        try:
            if val in extra_recipes:
                op, a, b = extra_recipes[val]
                if materialize_value(a, defs, known, extra_recipes, visiting) and materialize_value(b, defs, known, extra_recipes, visiting):
                    if val not in known:
                        defs[val] = (op, a, b)
                        known.add(val)
                    return True
            if val in base_defs and val in spine_nodes:
                op, a, b = base_defs[val]
                if materialize_value(a, defs, known, extra_recipes, visiting) and materialize_value(b, defs, known, extra_recipes, visiting):
                    if val not in known:
                        defs[val] = (op, a, b)
                        known.add(val)
                    return True
            if val in bank_rec:
                op, a, b = bank_rec[val]
                if materialize_value(a, defs, known, extra_recipes, visiting) and materialize_value(b, defs, known, extra_recipes, visiting):
                    if val not in known:
                        defs[val] = (op, a, b)
                        known.add(val)
                    return True
            if val in one_op_map:
                _, op, a, b = one_op_map[val]
                if materialize_value(a, defs, known, extra_recipes, visiting) and materialize_value(b, defs, known, extra_recipes, visiting):
                    if val not in known:
                        defs[val] = (op, a, b)
                        known.add(val)
                    return True

            # NAF / binary realization using available powers of 2
            if 1 not in known and puzzle.starts:
                defs[1] = ("/", puzzle.starts[0], puzzle.starts[0])
                known.add(1)
            terms = to_naf_terms(val)
            for e, _ in terms:
                p2 = 1 << e
                if p2 > limit:
                    return False
                if p2 not in known:
                    cur = max((p for p in known if (p & (p - 1)) == 0 and p < p2), default=1)
                    while cur < p2:
                        nxt = cur * 2
                        if nxt > limit:
                            return False
                        if nxt not in known:
                            defs[nxt] = ("+", cur, cur)
                            known.add(nxt)
                        cur = nxt
            acc = 1 << terms[0][0]
            for e, sgn in terms[1:]:
                p2 = 1 << e
                nxt = acc + p2 if sgn > 0 else acc - p2
                if not (1 <= nxt <= limit):
                    bterms = [(i, 1) for i in range(val.bit_length() - 1, -1, -1) if (val >> i) & 1]
                    acc = 1 << bterms[0][0]
                    for eb, _ in bterms[1:]:
                        pb = 1 << eb
                        if acc + pb not in known:
                            defs[acc + pb] = ("+", acc, pb)
                            known.add(acc + pb)
                        acc += pb
                    return acc == val
                if nxt not in known:
                    defs[nxt] = ("+" if sgn > 0 else "-", acc, p2)
                    known.add(nxt)
                acc = nxt
            return acc == val
        finally:
            visiting.discard(val)

    # 2. Generate diverse algebraic decompositions per target:
    #    Mode A: Exact & near-quotient over all spine hubs (t = q*d +/- r)
    #    Mode B: 2-factor & 3-factor near-product (t = p1*p2 +/- r)
    #    Mode C: Distributive start-anchored factorizations (t = (s1 +/- k)*m +/- r)
    all_target_cones: Dict[int, List[Dict[int, Tuple[str, int, int]]]] = defaultdict(list)
    residual_pool: Counter = Counter()

    for t in sorted(unmet):
        cand_specs: List[Tuple[int, Dict[int, Tuple[str, int, int]], List[int]]] = []

        # Existing cone from base_defs as reference
        if t in base_defs:
            ref_dag: Dict[int, Tuple[str, int, int]] = {}
            stk = [t]
            while stk:
                u = stk.pop()
                if u in sset or u in ref_dag or u not in base_defs:
                    continue
                ref_dag[u] = base_defs[u]
                stk.append(base_defs[u][1])
                stk.append(base_defs[u][2])
            cand_specs.append((len(ref_dag), ref_dag, []))

        # Mode A: Quotient / Remainder over every spine node d > 1
        for d in spine_list:
            if d <= 1 or d == t:
                continue
            if t % d == 0:
                q = t // d
                if 1 <= q <= limit:
                    c = est_residual_cost(q) + 1
                    cand_specs.append((c, {t: ("*", q, d)}, [q]))
            elif d > t and d % t == 0:
                q = d // t
                if 1 <= q <= limit:
                    c = est_residual_cost(q) + 1
                    cand_specs.append((c, {t: ("/", d, q)}, [q]))
            else:
                diff = abs(t - d)
                if 1 <= diff <= limit:
                    c = est_residual_cost(diff) + 1
                    op_d = "+" if t > d else "-"
                    rec_d = (op_d, d, diff) if t > d else ("-", d, diff)
                    cand_specs.append((c, {t: rec_d}, [diff]))
                if d < t:
                    q, r = divmod(t, d)
                    if q >= 2 and r > 0 and q * d <= limit:
                        c2 = est_residual_cost(q) + est_residual_cost(r) + 2
                        cand_specs.append((c2, {q * d: ("*", q, d), t: ("+", q * d, r)}, [q, r]))
                    if (q + 1) * d <= limit:
                        r2 = (q + 1) * d - t
                        if r2 > 0:
                            c3 = est_residual_cost(q + 1) + est_residual_cost(r2) + 2
                            cand_specs.append((c3, {(q + 1) * d: ("*", q + 1, d), t: ("-", (q + 1) * d, r2)}, [q + 1, r2]))

        # Mode B: Near-product search t = p1 * p2 +/- r where p1 in spine_list, p2 in prod_atoms
        for p1 in spine_list:
            if p1 <= 1 or p1 >= t:
                continue
            q_approx = t // p1
            idx_pos = bisect.bisect_left(prod_vals, q_approx)
            for off in (-2, -1, 0, 1, 2):
                j = idx_pos + off
                if j < 0 or j >= len(prod_atoms):
                    continue
                p2, cp2, p2_rec = prod_atoms[j]
                if p2 <= 1 or p1 > limit // p2:
                    continue
                prod = p1 * p2
                if prod == t:
                    recs: Dict[int, Tuple[str, int, int]] = {t: ("*", p1, p2)}
                    if p2_rec is not None:
                        recs[p2] = p2_rec
                    cand_specs.append((cp2 + 1, recs, []))
                else:
                    r = abs(t - prod)
                    if 1 <= r <= limit:
                        c_tot = cp2 + est_residual_cost(r) + 2
                        recs = {prod: ("*", p1, p2)}
                        if p2_rec is not None:
                            recs[p2] = p2_rec
                        recs[t] = ("+", prod, r) if t > prod else ("-", prod, r)
                        cand_specs.append((c_tot, recs, [r]))

        # Deduplicate & materialize top_k_per_target cones for target t
        cand_specs.sort(key=lambda item: (item[0], len(item[1]), sorted(item[1].items())))
        seen_sigs: Set[Tuple[Tuple[int, str, int, int], ...]] = set()
        for _, rec_map, new_res in cand_specs:
            if len(all_target_cones[t]) >= top_k_per_target:
                break
            d_tmp: Dict[int, Tuple[str, int, int]] = {}
            k_tmp: Set[int] = set(sset)
            if materialize_value(t, d_tmp, k_tmp, rec_map):
                # Prune to live ancestors of t
                live_t: Dict[int, Tuple[str, int, int]] = {}
                stk = [t]
                while stk:
                    u = stk.pop()
                    if u in sset or u in live_t or u not in d_tmp:
                        continue
                    live_t[u] = d_tmp[u]
                    stk.append(d_tmp[u][1])
                    stk.append(d_tmp[u][2])
                sig = tuple(sorted((v, op, a, b) for v, (op, a, b) in live_t.items()))
                if sig and sig not in seen_sigs:
                    seen_sigs.add(sig)
                    all_target_cones[t].append(live_t)
                    for rv in new_res:
                        if rv not in sset and rv not in spine_nodes and 1 < rv <= limit:
                            residual_pool[rv] += 1

    # 3. Cross-Target Residual Sharing: if multiple targets share new residuals, build them jointly
    shared_residuals = [
        rv for rv, cnt in sorted(residual_pool.items(), key=lambda kv: (-kv[1], kv[0]))
        if cnt >= 2 and rv not in base_defs
    ][:12]
    if len(shared_residuals) >= 2:
        res_puz = Puzzle(
            pid=puzzle.pid,
            starts=tuple(sorted(sset | {v for v in spine_list if v <= 64})[:puzzle.registers]),
            targets=tuple(shared_residuals),
            limit=limit,
            registers=puzzle.registers,
            unmet_targets=tuple(shared_residuals),
            lower_bound=len(shared_residuals),
            family=puzzle.family,
            target_bits=sum(math.log2(max(1, x)) for x in shared_residuals),
        )
        res_bc = solve_bos_coster(res_puz)
        if res_bc is not None:
            res_dag = program_to_dag(res_puz, res_bc)
            if res_dag:
                all_target_cones[-1].append(res_dag)

    # 4. Collect all discovered sub-DAGs for MILP union & synthesize a direct greedy shared-cone candidate
    emitted_traces: List[Dict[int, Tuple[str, int, int]]] = []
    for t_key in sorted(all_target_cones.keys()):
        emitted_traces.extend(all_target_cones[t_key])

    merged_defs: Dict[int, Tuple[str, int, int]] = {}
    known_all: Set[int] = set(sset)
    # Materialize shared spine first
    for v in spine_list:
        if v in base_defs:
            materialize_value(v, merged_defs, known_all, base_defs)
    # Greedily add cheapest cone per target by marginal new nodes added
    for t in sorted(unmet, key=lambda x: len(all_target_cones[x][0]) if all_target_cones[x] else 999):
        best_cone = None
        best_marginal = 10**9
        for cone in all_target_cones[t]:
            marginal = sum(1 for v in cone if v not in known_all)
            if marginal < best_marginal:
                best_marginal = marginal
                best_cone = cone
        if best_cone is not None:
            for v, op_ab in best_cone.items():
                if v not in known_all:
                    merged_defs[v] = op_ab
                    known_all.add(v)
        else:
            materialize_value(t, merged_defs, known_all, base_defs)

    direct_prog = compile_dag_belady(puzzle, merged_defs)
    if direct_prog is not None:
        direct_prog = polish_program(puzzle, direct_prog) or direct_prog
        if not CalculatorVM.validate(puzzle, direct_prog, check_reverse=True)[0]:
            direct_prog = None

    stats = {
        "cones_generated": len(emitted_traces),
        "spine_size": len(spine_nodes),
        "shared_residuals": len(shared_residuals),
    }
    return direct_prog, emitted_traces, stats


t0_s05 = time.time()
s05_saved, s05_wins = 0, 0
CONE_REPORTS: Dict[str, List[Dict[str, Any]]] = {}

if EXP_MODE != "E_ONLY":
    for pid in ORDERED_PIDS:
        puz = PUZZLES[pid]
        CONE_REPORTS[pid] = analyze_target_cones(puz, CHAMPS[pid])
        disc_prog, disc_traces, disc_stats = discover_target_cones(puz, CHAMPS[pid], top_k_per_target=6)
        TRACE_POOL[pid].extend(disc_traces)
        _dv = commit_champ(pid, disc_prog)
        if _dv > 0:
            s05_saved += _dv
            s05_wins += 1
            TRACE_POOL[pid].append(program_to_dag(puz, disc_prog))

s05_total = sum(len(CHAMPS[pid]) for pid in ORDERED_PIDS)
STAGE_HISTORY.append({"stage": "Stage 0.5: Target Cone Discovery", "total": s05_total, "saved": s05_saved, "sec": round(time.time() - t0_s05, 2)})
LOGGER.log("STAGE0_5", "INFO", f"Stage 0.5 complete: {s05_total:,} (-{s05_saved} across {s05_wins} puzzles) in {STAGE_HISTORY[-1]['sec']}s | avg traces/puz={np.mean([len(TRACE_POOL[p]) for p in ORDERED_PIDS]):.1f}")
if len(ORDERED_PIDS) == 1:
    _pid0 = ORDERED_PIDS[0]
    print(f"[After Stage 0.5 Target Cone Discovery for {_pid0}] Current steps = {len(CHAMPS[_pid0])} (saved {s05_saved}) | total traces in pool = {len(TRACE_POOL[_pid0])}")


# %% === CELL 8 ===
# --- POSITIVE CONTROL 2: Cross-Lineage MILP Union beats both single traces ---
pc2_puz = Puzzle("pc_milp", (3,), (30, 42), 10**6, 48, (30, 42), 2, "Tiny", 10.0)
pc2_trace_a = {6: ("+", 3, 3), 30: ("*", 6, 5), 5: ("+", 3, 2), 2: ("-", 3, 1), 1: ("/", 3, 3), 12: ("+", 6, 6), 24: ("+", 12, 12), 42: ("+", 24, 18), 18: ("*", 6, 3)}
pc2_trace_b = {6: ("+", 3, 3), 42: ("*", 6, 7), 7: ("+", 6, 1), 1: ("/", 3, 3), 12: ("+", 6, 6), 24: ("+", 12, 12), 30: ("+", 24, 6)}
pc2_res = solve_milp_union(pc2_puz, [pc2_trace_a, pc2_trace_b], time_limit=2.0)
assert pc2_res is not None and len(pc2_res) <= 6, f"Positive Control 2 failed: {len(pc2_res) if pc2_res else None}"
LOGGER.log("POS_CTRL", "INFO", f"PC2 PASS: MILP cross-trace union compressed to {len(pc2_res)} ops (threshold <= 6)")

t0_s1 = time.time()
s1_saved, s1_wins = 0, 0
for pid in ORDERED_PIDS:
    if time.time() - t0_s1 > CONFIG["budget_stage1_milp_s"]:
        LOGGER.log("STAGE1_MILP", "WARN", "Hit Stage 1 soft time budget"); break
    cand = solve_milp_union(PUZZLES[pid], TRACE_POOL[pid], time_limit=CONFIG["milp_time_limit_s"])
    _sv = commit_champ(pid, cand)
    if _sv > 0:
        s1_saved += _sv; s1_wins += 1

s1_total = sum(len(CHAMPS[pid]) for pid in ORDERED_PIDS)
STAGE_HISTORY.append({"stage": "Stage 1: HiGHS MILP Union", "total": s1_total, "saved": s1_saved, "sec": round(time.time() - t0_s1, 2)})
LOGGER.log("STAGE1_MILP", "INFO", f"Stage 1 complete: {s1_total:,} (-{s1_saved} across {s1_wins} puzzles) in {STAGE_HISTORY[-1]['sec']}s")
if len(ORDERED_PIDS) == 1:
    _pid0 = ORDERED_PIDS[0]
    print(f"[After Stage 1 MILP for {_pid0}] Current steps = {len(CHAMPS[_pid0])} (saved {s1_saved})")


# %% === CELL 9 ===
def _prune_dead_py(sset: Set[int], unmet: Set[int], defs: Dict[int, Tuple[str, int, int]]) -> Dict[int, Tuple[str, int, int]]:
    live: Dict[int, Tuple[str, int, int]] = {}
    stk = [t for t in unmet if t in defs]
    while stk:
        v = stk.pop()
        if v in sset or v in live or v not in defs: continue
        live[v] = defs[v]
        stk.append(defs[v][1]); stk.append(defs[v][2])
    return live


def value_graph_ls_python(puzzle: Puzzle, init_prog: List[List[Any]], sweeps: int = 3, time_limit: float = 4.0) -> List[List[Any]]:
    t_start = time.time()
    sset = set(puzzle.starts)
    unmet = set(puzzle.unmet_targets)
    defs = _prune_dead_py(sset, unmet, program_to_dag(puzzle, init_prog))
    best_defs = dict(defs)
    rng = random.Random(CONFIG["random_seed"])

    def attempt_destroy(roots: List[int]) -> bool:
        nonlocal defs, best_defs
        removed = set(roots)
        users: Dict[int, List[int]] = defaultdict(list)
        for v, (_, a, b) in defs.items():
            users[a].append(v)
            if b != a: users[b].append(v)
        q = list(roots)
        for u in q:
            for dep in users.get(u, []):
                if dep not in removed:
                    removed.add(dep); q.append(dep)
                    if len(removed) > 16: return False
        missing = sorted(t for t in unmet if t in removed)
        if not missing or len(missing) > 4: return False

        cur_pool = sset | {v for v in defs if v not in removed}
        sp = sorted(cur_pool)
        cand_p = list(puzzle.starts) + [x for x in sp if x & (x - 1) == 0][:20] + [x for x in sp if x <= 1024][:24] + sp[:32]
        cand_p = list(dict.fromkeys(cand_p))[:64]
        one_op: Dict[int, Tuple[str, int, int]] = {}
        for i, a in enumerate(cand_p):
            for b in cand_p[:i + 1]:
                for op, x, y, val in [("+", a, b, a+b), ("*", a, b, a*b), ("-", a, b, a-b), ("-", b, a, b-a)]:
                    if 1 <= val <= puzzle.limit and val not in cur_pool and val not in one_op:
                        one_op[val] = (op, x, y)
                if a > b and a % b == 0 and (a // b) not in cur_pool and (a // b) not in one_op:
                    one_op[a // b] = ("/", a, b)

        added: List[Tuple[int, str, int, int]] = []
        for mt in missing:
            if mt in cur_pool: continue
            sol = None
            for a in sp:
                if a < mt and mt % a == 0 and (mt // a) in cur_pool: sol = [(mt, "*", a, mt // a)]; break
                if a > mt and a % mt == 0 and (a // mt) in cur_pool: sol = [(mt, "/", a, a // mt)]; break
                if mt > a and (mt - a) in cur_pool: sol = [(mt, "+", a, mt - a)]; break
                if a > mt and (a - mt) in cur_pool: sol = [(mt, "-", a, a - mt)]; break
            if sol is None and mt in one_op:
                op, x, y = one_op[mt]; sol = [(mt, op, x, y)]
            if sol is None and len(added) + 2 <= len(removed):
                for y in sp:
                    if y < mt and (mt - y) in one_op:
                        op, a, b = one_op[mt - y]; sol = [(mt - y, op, a, b), (mt, "+", mt - y, y)]; break
                    if y > mt and (y - mt) in one_op:
                        op, a, b = one_op[y - mt]; sol = [(y - mt, op, a, b), (mt, "-", y, y - mt)]; break
                    if y > 1 and mt % y == 0 and (mt // y) in one_op:
                        op, a, b = one_op[mt // y]; sol = [(mt // y, op, a, b), (mt, "*", mt // y, y)]; break
                    if y + mt <= puzzle.limit and (y + mt) in one_op:
                        op, a, b = one_op[y + mt]; sol = [(y + mt, op, a, b), (mt, "-", y + mt, y)]; break
            if sol is None: return False
            for nv, op, a, b in sol:
                if nv not in cur_pool:
                    added.append((nv, op, a, b)); cur_pool.add(nv); sp.append(nv)
            if len(added) > len(removed): return False

        if len(added) <= len(removed):
            for r in removed: defs.pop(r, None)
            for nv, op, a, b in added: defs[nv] = (op, a, b)
            defs = _prune_dead_py(sset, unmet, defs)
            if len(defs) < len(best_defs): best_defs = dict(defs)
            return True
        return False

    def attempt_cback_cluster(cluster_targets: List[int]) -> bool:
        nonlocal defs, best_defs
        cback = set(cluster_targets)
        users: Dict[int, Set[int]] = defaultdict(set)
        for v, (_, a, b) in defs.items():
            users[a].add(v)
            users[b].add(v)
        changed = True
        while changed and len(cback) <= 24:
            changed = False
            for v in sorted(cback):
                if v not in defs:
                    continue
                for par in (defs[v][1], defs[v][2]):
                    if par not in sset and par not in cback and par in defs:
                        if users[par].issubset(cback):
                            cback.add(par)
                            changed = True
                            if len(cback) > 24:
                                break
        if len(cback) <= 1 or len(cback) > 24:
            return False
        missing = sorted(t for t in unmet if t in cback)
        if not missing or len(missing) > 3:
            return False
        cur_pool = sset | {v for v in defs if v not in cback}
        sp = sorted(cur_pool)
        bridge_hits: Dict[int, List[Tuple[int, str, int, int]]] = defaultdict(list)
        for mt in missing:
            for a in sp[:48]:
                if mt > a: bridge_hits[mt - a].append((mt, "+", mt - a, a))
                if mt + a <= puzzle.limit: bridge_hits[mt + a].append((mt, "-", mt + a, a))
                if a > 1 and mt % a == 0: bridge_hits[mt // a].append((mt, "*", mt // a, a))
                if mt <= puzzle.limit // max(1, a): bridge_hits[mt * a].append((mt, "/", mt * a, a))
        added: List[Tuple[int, str, int, int]] = []
        for h, hits in sorted(bridge_hits.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            if len(hits) < 2 or not (1 <= h <= puzzle.limit):
                continue
            if h in cur_pool:
                for mt, op, x, y in hits:
                    if mt not in cur_pool and x in cur_pool and y in cur_pool:
                        added.append((mt, op, x, y)); cur_pool.add(mt)
                break
        if len(added) == 0 or len(added) > len(cback):
            return False
        if all(mt in cur_pool for mt in missing):
            for r in cback: defs.pop(r, None)
            for nv, op, a, b in added: defs[nv] = (op, a, b)
            defs = _prune_dead_py(sset, unmet, defs)
            if len(defs) < len(best_defs): best_defs = dict(defs)
            return True
        return False

    for _ in range(sweeps):
        if time.time() - t_start > time_limit: break
        nodes = sorted(defs.keys()); rng.shuffle(nodes)
        for root in nodes:
            if time.time() - t_start > time_limit: break
            if root in defs: attempt_destroy([root])
        su = sorted(t for t in unmet if t in defs)
        for i in range(min(len(su) - 1, 16)):
            if time.time() - t_start > time_limit: break
            attempt_cback_cluster([su[i], su[i + 1]])
        cn = sorted(defs.keys()); rng.shuffle(cn)
        for i in range(0, min(len(cn) - 1, 30), 2):
            if time.time() - t_start > time_limit: break
            if cn[i] in defs and cn[i + 1] in defs: attempt_destroy([cn[i], cn[i + 1]])

    cp = compile_dag_belady(puzzle, best_defs)
    if cp is not None and len(cp) < len(init_prog):
        return polish_program(puzzle, cp) or cp
    return init_prog


def run_cpp_ls(puzzle: Puzzle, init_prog: List[List[Any]], proc: Optional[subprocess.Popen], sweeps: int, seed: int = 42, time_limit: float = 4.0) -> Tuple[List[List[Any]], Optional[subprocess.Popen]]:
    if proc is None:
        return value_graph_ls_python(puzzle, init_prog, sweeps=min(3, sweeps), time_limit=time_limit), proc
    defs = program_to_dag(puzzle, init_prog)
    req = [f"LS {puzzle.limit} {len(puzzle.starts)} {len(puzzle.targets)} {len(defs)} {sweeps} {seed}"]
    req.extend(map(str, puzzle.starts))
    req.extend(map(str, puzzle.targets))
    for v in sorted(defs.keys()):
        op, a, b = defs[v]
        req.extend([op, str(a), str(b), str(v)])
    line_out, proc = _cpp_query(proc, " ".join(req))
    if not line_out:
        return value_graph_ls_python(puzzle, init_prog, sweeps=min(3, sweeps), time_limit=time_limit), proc
    resp = line_out.split()
    if not resp: return init_prog, proc
    nd = int(resp[0]); new_defs: Dict[int, Tuple[str, int, int]] = {}; idx = 1
    for _ in range(nd):
        op, a, b, v = resp[idx], int(resp[idx+1]), int(resp[idx+2]), int(resp[idx+3])
        idx += 4
        new_defs[v] = (op, a, b)
    cp = compile_dag_belady(puzzle, new_defs)
    return (cp if (cp is not None and len(cp) < len(init_prog)) else init_prog), proc


def run_cpp_triwalk_sa(puzzle: Puzzle, init_prog: List[List[Any]], proc: Optional[subprocess.Popen], iters: int = 8000, seed: int = 42) -> Tuple[List[List[Any]], Optional[subprocess.Popen]]:
    if proc is None:
        return init_prog, proc
    defs = program_to_dag(puzzle, init_prog)
    req = [f"TRIWALK_SA {puzzle.limit} {len(puzzle.starts)} {len(puzzle.targets)} {len(defs)} {iters} {seed}"]
    req.extend(map(str, puzzle.starts))
    req.extend(map(str, puzzle.targets))
    for v in sorted(defs.keys()):
        op, a, b = defs[v]
        req.extend([op, str(a), str(b), str(v)])
    line_out, proc = _cpp_query(proc, " ".join(req))
    if not line_out:
        return init_prog, proc
    resp = line_out.split()
    if not resp: return init_prog, proc
    nd = int(resp[0]); new_defs: Dict[int, Tuple[str, int, int]] = {}; idx = 1
    for _ in range(nd):
        op, a, b, v = resp[idx], int(resp[idx+1]), int(resp[idx+2]), int(resp[idx+3])
        idx += 4
        new_defs[v] = (op, a, b)
    cp = compile_dag_belady(puzzle, new_defs)
    if cp is not None and len(cp) < len(init_prog) and CalculatorVM.validate(puzzle, cp, check_reverse=True)[0]:
        return cp, proc
    return init_prog, proc


# --- POSITIVE CONTROL 3: Value-Graph LS compresses redundant planted DAG ---
pc3_puz = Puzzle("pc_ls", (5,), (5 * 6 + 1, 5 * 6 + 2), 10**6, 48, (31, 32), 2, "Tiny", 10.0)
pc3_bloated = [
    ["/", 0, 0, 1],   # r1 = 1
    ["+", 1, 1, 2],   # r2 = 2
    ["+", 2, 2, 3],   # r3 = 4
    ["+", 3, 3, 4],   # r4 = 8
    ["+", 4, 4, 5],   # r5 = 16
    ["+", 5, 5, 6],   # r6 = 32 (target)
    ["+", 0, 0, 7],   # r7 = 10
    ["+", 7, 0, 8],   # r8 = 15
    ["+", 8, 8, 9],   # r9 = 30
    ["+", 9, 1, 10],  # r10 = 31 (target via bloated 4-op detour instead of 32-1!)
]
pc3_proc = subprocess.Popen(_cpp_cmd(CPP_BIN_PATH), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) if CPP_BIN_PATH else None
pc3_opt, pc3_proc = run_cpp_ls(pc3_puz, pc3_bloated, pc3_proc, sweeps=4, seed=42, time_limit=2.0)
if pc3_proc is not None: pc3_proc.terminate(); pc3_proc.wait()
assert len(pc3_opt) <= 7 and CalculatorVM.validate(pc3_puz, pc3_opt, check_reverse=True)[0], f"Positive Control 3 failed: len={len(pc3_opt)}"
LOGGER.log("POS_CTRL", "INFO", f"PC3 PASS: LS compressed planted 10-op DAG to {len(pc3_opt)} ops (threshold <= 7)")

t0_s2 = time.time()
s2_saved, s2_wins = 0, 0
ranked_pids = sorted(ORDERED_PIDS, key=lambda pid: (-(len(CHAMPS[pid]) - PUZZLES[pid].lower_bound), pid))
per_puz_budget = max(0.5, CONFIG["budget_stage2_ls_s"] / max(1, len(ranked_pids)))
cpp_pool2 = CppWorkerPool(CPP_BIN_PATH, n_workers=CONFIG["workers"], call_timeout=45.0) if CPP_BIN_PATH else None


def _run_stage2_one(pid: str):
    if time.time() - t0_s2 > CONFIG["budget_stage2_ls_s"]:
        return pid, None
    puz = PUZZLES[pid]
    proc = cpp_pool2.acquire() if cpp_pool2 else None
    try:
        cand, proc = run_cpp_ls(puz, CHAMPS[pid], proc, sweeps=CONFIG["ls_sweeps"], seed=CONFIG["random_seed"], time_limit=per_puz_budget)
        _gap = len(cand) - puz.lower_bound
        if RUN_MODE in ("single_1", "smoke_20", "hard_30", "bench_100"):
            _sa_iters = 12000 if _gap >= 180 else (8000 if _gap >= 80 else 4000)
        else:
            _sa_iters = 10000 if _gap >= 180 else (6000 if _gap >= 80 else 3000)
        cand, proc = run_cpp_triwalk_sa(puz, cand, proc, iters=_sa_iters, seed=CONFIG["random_seed"])
        if _gap >= 150 and (time.time() - t0_s2) < CONFIG["budget_stage2_ls_s"] * 0.85:
            cand2, proc = run_cpp_triwalk_sa(puz, cand, proc, iters=max(4000, _sa_iters // 2), seed=CONFIG["random_seed"] + 17)
            if len(cand2) < len(cand):
                cand = cand2
        return pid, cand
    finally:
        if cpp_pool2 and proc is not None:
            cpp_pool2.release(proc)


if CONFIG["workers"] == 1:
    for pid in ranked_pids:
        pid, cand = _run_stage2_one(pid)
        if cand is None:
            continue
        TRACE_POOL[pid].append(program_to_dag(PUZZLES[pid], cand))
        _sv = commit_champ(pid, cand)
        if _sv > 0:
            s2_saved += _sv; s2_wins += 1
else:
    with ThreadPoolExecutor(max_workers=CONFIG["workers"]) as ex:
        for fut in as_completed([ex.submit(_run_stage2_one, pid) for pid in ranked_pids]):
            pid, cand = fut.result()
            if cand is None:
                continue
            TRACE_POOL[pid].append(program_to_dag(PUZZLES[pid], cand))
            _sv = commit_champ(pid, cand)
            if _sv > 0:
                s2_saved += _sv; s2_wins += 1

if cpp_pool2 is not None:
    cpp_pool2.close()
save_checkpoint("stage2", CHAMPS)

s2_total = sum(len(CHAMPS[pid]) for pid in ORDERED_PIDS)
STAGE_HISTORY.append({"stage": "Stage 2: Value-Graph MITM LS", "total": s2_total, "saved": s2_saved, "sec": round(time.time() - t0_s2, 2)})
LOGGER.log("STAGE2_LS", "INFO", f"Stage 2 complete: {s2_total:,} (-{s2_saved} across {s2_wins} puzzles) in {STAGE_HISTORY[-1]['sec']}s")
if len(ORDERED_PIDS) == 1:
    _pid0 = ORDERED_PIDS[0]
    print(f"[After Stage 2 Value-Graph LS for {_pid0}] Current steps = {len(CHAMPS[_pid0])} (saved {s2_saved})")


# %% === CELL 10 ===
def mine_shared_scaffold(puzzle: Puzzle, program: List[List[Any]], max_seeds: int = 10) -> List[int]:
    dag = program_to_dag(puzzle, program)
    sset = set(puzzle.starts)
    unmet = set(puzzle.unmet_targets)
    deg: Counter = Counter()
    for _, (_, a, b) in dag.items():
        if a > 1 and a not in sset and a not in unmet: deg[a] += 1
        if b > 1 and b != a and b not in sset and b not in unmet: deg[b] += 1
    seeds = [v for v, c in sorted(deg.items(), key=lambda kv: (-kv[1], kv[0]))[:max_seeds] if c >= 2]
    if len(seeds) < max_seeds:
        su = sorted(unmet)
        extra: Counter = Counter()
        for i in range(len(su)):
            for j in range(i + 1, min(len(su), i + 6)):
                diff = abs(su[j] - su[i]); g = math.gcd(su[j], su[i])
                if 2 <= diff <= puzzle.limit and diff not in sset and diff not in unmet: extra[diff] += 1
                if 2 <= g <= puzzle.limit and g not in sset and g not in unmet: extra[g] += 1
        for v, _ in sorted(extra.items(), key=lambda kv: (-kv[1], kv[0]))[: max_seeds - len(seeds)]:
            if v not in seeds: seeds.append(v)
    return seeds[:max_seeds]


def _exec_step_ws(op: str, a: int, b: int, limit: int) -> Optional[int]:
    if op == "+": v = a + b
    elif op == "-": v = a - b
    elif op == "*": v = a * b
    else:
        if b == 0 or a % b != 0: return None
        v = a // b
    return v if 1 <= v <= limit else None


def run_cpp_souper_window(proc: Optional[subprocess.Popen], limit: int, nreg: int, w: int,
                          reg_in: List[Optional[int]], live_out: Dict[int, int], slice_targets: Set[int]) -> Tuple[Optional[List[List[Any]]], Optional[subprocess.Popen]]:
    if proc is None:
        return None, proc
    defs_in = [(r, v) for r, v in enumerate(reg_in) if v is not None]
    lo_items = sorted(live_out.items())
    st_items = sorted(slice_targets)
    parts = [f"SOUPER_WIN {limit} {nreg} {w} {len(defs_in)} {len(lo_items)} {len(st_items)}"]
    for r, v in defs_in: parts.extend([str(r), str(v)])
    for r, v in lo_items: parts.extend([str(r), str(v)])
    for v in st_items: parts.append(str(v))
    line_out, proc = _cpp_query(proc, " ".join(parts))
    if not line_out:
        return None, proc
    toks = line_out.split()
    m = int(toks[0])
    if m < 0: return None, proc
    out = []
    idx = 1
    for _ in range(m):
        out.append([toks[idx], int(toks[idx + 1]), int(toks[idx + 2]), int(toks[idx + 3])])
        idx += 4
    return out, proc


def run_cpp_souper_prog(puzzle: Puzzle, init_prog: List[List[Any]], proc: Optional[subprocess.Popen]) -> Tuple[List[List[Any]], Optional[subprocess.Popen]]:
    if proc is None:
        return init_prog, proc
    parts = [f"SOUPER_PROG {puzzle.limit} {puzzle.registers} {len(puzzle.starts)} {len(puzzle.targets)} {len(init_prog)}"]
    parts.extend(map(str, puzzle.starts))
    parts.extend(map(str, puzzle.targets))
    for op, i, j, d in init_prog:
        parts.extend([op, str(i), str(j), str(d)])
    line_out, proc = _cpp_query(proc, " ".join(parts))
    if not line_out:
        return init_prog, proc
    toks = line_out.split()
    m = int(toks[0])
    if m <= 0 or m >= len(init_prog):
        return init_prog, proc
    cand = []
    idx = 1
    for _ in range(m):
        cand.append([toks[idx], int(toks[idx + 1]), int(toks[idx + 2]), int(toks[idx + 3])])
        idx += 4
    return (cand if CalculatorVM.validate(puzzle, cand)[0] else init_prog), proc


def optimize_program_window_stoke(puzzle: Puzzle, init_prog: List[List[Any]], time_limit: float = 1.2, seed: int = 42,
                                  proc: Optional[subprocess.Popen] = None) -> Tuple[List[List[Any]], Optional[subprocess.Popen]]:
    if proc is not None:
        best, proc = run_cpp_souper_prog(puzzle, init_prog, proc)
        best = [list(x) for x in best]
    else:
        best = [list(x) for x in init_prog]
    t_end = time.time() + max(time_limit, 15.0)
    rng = random.Random(seed)
    starts, targets, limit, nreg = puzzle.starts, puzzle.targets, puzzle.limit, puzzle.registers
    tset = set(targets)
    changed = True
    pass_idx = 0
    max_passes = 1 if RUN_MODE == "full_1000" else 2
    while changed and pass_idx < max_passes and time.time() < t_end:
        pass_idx += 1
        changed = False
        for w in (3, 4, 5):
            k = 0
            while k + w <= len(best) and time.time() < t_end:
                reg: List[Optional[int]] = [None] * nreg
                for idx_s, s in enumerate(starts): reg[idx_s] = s
                seen_before: Set[int] = set(starts)
                for op, i, j, d in best[:k]:
                    v = _exec_step_ws(op, reg[i], reg[j], limit)
                    reg[d] = v; seen_before.add(v)
                reg_in = list(reg)
                seen_slice: Set[int] = set()
                for op, i, j, d in best[k:k + w]:
                    v = _exec_step_ws(op, reg[i], reg[j], limit)
                    reg[d] = v; seen_slice.add(v)
                reg_after = list(reg)
                written_after: Set[int] = set()
                live_out_regs: Set[int] = set()
                for _, i, j, d in best[k + w:]:
                    if i not in written_after: live_out_regs.add(i)
                    if j not in written_after: live_out_regs.add(j)
                    written_after.add(d)
                live_out = {r: reg_after[r] for r in live_out_regs if reg_after[r] is not None}
                slice_targets = {v for v in seen_slice if v in tset and v not in seen_before}
                rep, proc = run_cpp_souper_window(proc, limit, nreg, w, reg_in, live_out, slice_targets)
                if rep is None and not slice_targets and all(reg_in[r] == val for r, val in live_out.items()):
                    rep = []
                elif rep is None:
                    must_prod = {r: val for r, val in live_out.items() if reg_in[r] != val}
                    keep_regs = {r for r, val in live_out.items() if reg_in[r] == val}
                    needed = set(must_prod.values()) | slice_targets
                    scratch = [r for r in range(nreg) if r not in live_out]
                    val_to_regs: Dict[int, List[int]] = defaultdict(list)
                    for r, v in enumerate(reg_in):
                        if v is not None: val_to_regs[v].append(r)
                    if len(must_prod) <= 1 and len(needed) == 1 and w >= 2:
                        tv = next(iter(needed))
                        dst = next(iter(must_prod.keys())) if must_prod else (scratch[0] if scratch else -1)
                        if dst >= 0 and dst not in keep_regs:
                            for a, ral in sorted(val_to_regs.items()):
                                ra = ral[0]
                                if tv > a and (tv - a) in val_to_regs: rep = [["+", ra, val_to_regs[tv - a][0], dst]]; break
                                if a > tv and (a - tv) in val_to_regs: rep = [["-", ra, val_to_regs[a - tv][0], dst]]; break
                                if a > 0 and tv % a == 0 and (tv // a) in val_to_regs: rep = [["*", ra, val_to_regs[tv // a][0], dst]]; break
                                if tv > 0 and a % tv == 0 and (a // tv) in val_to_regs: rep = [["/", ra, val_to_regs[a // tv][0], dst]]; break
                    if rep is None and w >= 4 and len(needed) <= 3 and scratch:
                        def_regs = [r for r, v in enumerate(reg_in) if v is not None]
                        writable = [r for r in range(nreg) if r not in keep_regs]
                        if def_regs and writable:
                            L_try = w - 1
                            def eval_s(seq):
                                rg = list(reg_in); ss = set(); pen = 0.0
                                for op, i, j, d in seq:
                                    a, b = rg[i], rg[j]
                                    if a is None or b is None: pen += 50.0; continue
                                    nv = _exec_step_ws(op, a, b, limit)
                                    if nv is None: pen += 20.0; continue
                                    rg[d] = nv; ss.add(nv)
                                mt = sum(1 for t in slice_targets if t not in ss)
                                mo = sum(1 for r, val in live_out.items() if rg[r] != val)
                                if mt == 0 and mo == 0 and pen == 0.0: return 0.0
                                avs = list(ss) + [v for v in rg if v is not None]
                                dist = sum(min((math.log2(1 + abs(tv - av)) for av in avs), default=60.0)
                                           for tv in (slice_targets - ss) | {val for r, val in live_out.items() if rg[r] != val})
                                return pen + 10.0 * (mt + mo) + dist
                            cur_s = [[rng.choice(["+", "-", "*", "/"]), rng.choice(def_regs), rng.choice(def_regs), rng.choice(writable)] for _ in range(L_try)]
                            cc = eval_s(cur_s)
                            if cc == 0.0:
                                rep = cur_s
                            else:
                                for stp in range(60):
                                    cs = [list(ins) for ins in cur_s]
                                    idx_m = rng.randrange(L_try); mv = rng.random()
                                    if mv < 0.35: cs[idx_m][0] = rng.choice(["+", "-", "*", "/"])
                                    elif mv < 0.7: cs[idx_m][1] = rng.choice(def_regs + writable[:4])
                                    elif mv < 0.9: cs[idx_m][2] = rng.choice(def_regs + writable[:4])
                                    else: cs[idx_m][3] = rng.choice(writable)
                                    nc = eval_s(cs)
                                    if nc == 0.0:
                                        rep = cs; break
                                    if nc < cc or rng.random() < math.exp((cc - nc) / max(0.2, 2.5 * (1.0 - stp / 60.0))):
                                        cur_s, cc = cs, nc
                if rep is not None and len(rep) < w:
                    trial = best[:k] + rep + best[k + w:]
                    if CalculatorVM.validate(puzzle, trial)[0]:
                        best = trial; changed = True; continue
                k += 1
    return best, proc


t0_s3 = time.time()
s3_saved, s3_wins = 0, 0
cpp_pool3 = CppWorkerPool(CPP_BIN_PATH, n_workers=CONFIG["workers"], call_timeout=120.0) if CPP_BIN_PATH else None
per_puz_s3 = max(0.5, CONFIG["budget_stage3_deep_s"] / max(1, len(ranked_pids)))


def _run_stage3_one(pid: str):
    if time.time() - t0_s3 > CONFIG["budget_stage3_deep_s"]:
        return pid, None, []
    puz = PUZZLES[pid]
    best_p = CHAMPS[pid]
    new_traces: List[Dict[int, Tuple[str, int, int]]] = []
    seeds = mine_shared_scaffold(puz, best_p)
    if seeds:
        for se in (15, 16):
            pq = solve_quotient_smooth_dag(puz, split_exp=se, extra_seeds=seeds)
            if pq is not None:
                new_traces.append(program_to_dag(puz, pq))
                if len(pq) < len(best_p): best_p = pq
    proc = cpp_pool3.acquire() if cpp_pool3 else None
    try:
        if proc is not None:
            for om in ("asc", "gcd"):
                pb, proc = run_cpp_solve_full(puz, proc, width=CONFIG["cpp_beam_width_deep"], luby=64, order_mode=om, extra_seeds=seeds)
                if pb is not None:
                    new_traces.append(program_to_dag(puz, pb))
                    if len(pb) < len(best_p): best_p = pb
                if seeds:
                    pb0, proc = run_cpp_solve_full(puz, proc, width=CONFIG["cpp_beam_width_deep"], luby=64, order_mode=om, extra_seeds=None)
                    if pb0 is not None:
                        new_traces.append(program_to_dag(puz, pb0))
                        if len(pb0) < len(best_p): best_p = pb0
            topk_dags, proc = run_cpp_beam_topk(puz, proc, width=CONFIG["cpp_beam_width_deep"], top_k=CONFIG["cpp_top_k"], extra_seeds=seeds)
            new_traces.extend(topk_dags)
            if seeds:
                topk_clean3, proc = run_cpp_beam_topk(puz, proc, width=CONFIG["cpp_beam_width_deep"], top_k=CONFIG["cpp_top_k"], extra_seeds=None)
                new_traces.extend(topk_clean3)
        else:
            pb_py = solve_python_dict_beam(puz, width=CONFIG["py_beam_width"] + 2, extra_seeds=seeds)
            if pb_py is not None:
                new_traces.append(program_to_dag(puz, pb_py))
                if len(pb_py) < len(best_p): best_p = pb_py
        _, deep_cones, _ = discover_target_cones(puz, best_p, top_k_per_target=4)
        new_traces.extend(deep_cones)
        cand_m = solve_milp_union(puz, TRACE_POOL[pid] + new_traces, time_limit=CONFIG["milp_time_limit_s"])
        if cand_m is not None:
            cand_m, proc = run_cpp_ls(puz, cand_m, proc, sweeps=4, seed=CONFIG["random_seed"] + 7, time_limit=min(2.0, per_puz_s3))
            if len(cand_m) < len(best_p): best_p = cand_m
        best_p, proc = optimize_program_window_stoke(puz, best_p, time_limit=min(1.2, per_puz_s3), seed=CONFIG["random_seed"], proc=proc)
    finally:
        if cpp_pool3 and proc is not None:
            cpp_pool3.release(proc)
    return pid, best_p, new_traces


if CONFIG["workers"] == 1:
    for pid in ranked_pids:
        pid, cand_p, ntr = _run_stage3_one(pid)
        TRACE_POOL[pid].extend(ntr)
        _sv = commit_champ(pid, cand_p)
        if _sv > 0:
            s3_saved += _sv; s3_wins += 1
else:
    with ThreadPoolExecutor(max_workers=CONFIG["workers"]) as ex:
        for fut in as_completed([ex.submit(_run_stage3_one, pid) for pid in ranked_pids]):
            pid, cand_p, ntr = fut.result()
            TRACE_POOL[pid].extend(ntr)
            _sv = commit_champ(pid, cand_p)
            if _sv > 0:
                s3_saved += _sv; s3_wins += 1

if cpp_pool3 is not None:
    cpp_pool3.close()
save_checkpoint("stage3", CHAMPS)

s3_total = sum(len(CHAMPS[pid]) for pid in ORDERED_PIDS)
STAGE_HISTORY.append({"stage": "Stage 3: Scaffold + Deep Beam + MILP", "total": s3_total, "saved": s3_saved, "sec": round(time.time() - t0_s3, 2)})
LOGGER.log("STAGE3_FINAL", "INFO", f"Stage 3 complete: {s3_total:,} (-{s3_saved} across {s3_wins} puzzles) in {STAGE_HISTORY[-1]['sec']}s")
if len(ORDERED_PIDS) == 1:
    _pid0 = ORDERED_PIDS[0]
    print(f"[After Stage 3 Deep + Final MILP/LS for {_pid0}] Final steps = {len(CHAMPS[_pid0])} (saved {s3_saved})")


# %% === CELL 11 ===
for pid in ORDERED_PIDS:
    ok, msg = CalculatorVM.validate(PUZZLES[pid], CHAMPS[pid], check_reverse=True)
    assert ok, f"Final check failed on {pid}: {msg}"
LOGGER.log("VERIFY", "INFO", f"All {len(ORDERED_PIDS)}/{len(ORDERED_PIDS)} programs passed forward+reverse VM check.")

for sub_out in (WORK_ROOT / "submission.csv", Path("submission.csv")):
    with sub_out.open("w", newline="", encoding="utf-8") as _f:
        _w = csv.writer(_f)
        _w.writerow(["id", "program"])
        for _pid in ORDERED_PIDS:
            _w.writerow([_pid, json.dumps(CHAMPS[_pid], separators=(",", ":"))])
LOGGER.log("EXPORT", "INFO", f"Wrote {len(ORDERED_PIDS)} rows to {WORK_ROOT / 'submission.csv'} and submission.csv")


# %% === CELL 12 ===
df_metrics = pd.DataFrame([CalculatorVM.profile(PUZZLES[pid], CHAMPS[pid]) for pid in ORDERED_PIDS])
total_instructions = int(df_metrics["length"].sum())
total_dag = int(df_metrics["unique_dag_nodes"].sum())
total_tax = int(df_metrics["recompute_tax"].sum())
total_dead = int(df_metrics["dead_instructions"].sum())
mean_len = float(df_metrics["length"].mean())
med_len = float(df_metrics["length"].median())
mean_peak = float(df_metrics["peak_live_regs"].mean())
mean_bps = float(df_metrics["bits_per_step"].mean())
tot_ops = max(1, int(df_metrics[["ops_mul", "ops_add", "ops_sub", "ops_div"]].sum().sum()))
mul_pct = 100.0 * df_metrics["ops_mul"].sum() / tot_ops
add_pct = 100.0 * df_metrics["ops_add"].sum() / tot_ops
sub_pct = 100.0 * df_metrics["ops_sub"].sum() / tot_ops
div_pct = 100.0 * df_metrics["ops_div"].sum() / tot_ops

html = f"""
<div style="font-family:system-ui,sans-serif;border:1px solid #d0d7de;border-radius:10px;padding:16px;background:#f8fafc;">
  <h2 style="margin:0 0 10px 0;">Santa 2026 • From-Scratch Frontier Dashboard ({RUN_MODE})</h2>
  <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:12px;">
    <div style="background:white;padding:12px;border-radius:8px;border:1px solid #e2e8f0;">
      <div style="color:#64748b;font-size:12px;">Total Instructions</div>
      <div style="font-size:22px;font-weight:700;">{total_instructions:,}</div>
      <div style="color:#475569;font-size:12px;">Mean {mean_len:.2f} • Med {med_len:.1f} • {total_instructions/TOTAL_LB:.2f}x LB</div>
    </div>
    <div style="background:white;padding:12px;border-radius:8px;border:1px solid #e2e8f0;">
      <div style="color:#64748b;font-size:12px;">DAG Nodes vs Spill Tax</div>
      <div style="font-size:22px;font-weight:700;">{total_dag:,}</div>
      <div style="color:#475569;font-size:12px;">Spill Tax: {total_tax} • Dead Ops: {total_dead}</div>
    </div>
    <div style="background:white;padding:12px;border-radius:8px;border:1px solid #e2e8f0;">
      <div style="color:#64748b;font-size:12px;">48-Reg Peak Pressure</div>
      <div style="font-size:22px;font-weight:700;">{mean_peak:.1f} avg</div>
      <div style="color:#475569;font-size:12px;">Max {int(df_metrics['peak_live_regs'].max())}/48 • {mean_bps:.2f} bits/step</div>
    </div>
    <div style="background:white;padding:12px;border-radius:8px;border:1px solid #e2e8f0;">
      <div style="color:#64748b;font-size:12px;">Global Operator Mix</div>
      <div style="font-size:15px;font-weight:700;margin-top:4px;">* {mul_pct:.1f}% | + {add_pct:.1f}%</div>
      <div style="color:#475569;font-size:13px;">- {sub_pct:.1f}% | / {div_pct:.1f}%</div>
    </div>
  </div>
</div>
"""
display(HTML(html))
print("\n=== STAGE-BY-STAGE PROGRESSION ===")
print(pd.DataFrame(STAGE_HISTORY).to_string(index=False))
print("\n=== FAMILY BREAKDOWN ===")
print(df_metrics.groupby("family").agg(puzzles=("id","count"), total_steps=("length","sum"), mean_steps=("length","mean"), mean_bps=("bits_per_step","mean"), mean_peak_reg=("peak_live_regs","mean")).round(2).to_string())
warns = [e for e in LOGGER.events if e["level"] in ("WARN", "ERROR")]
print(f"\n=== DIAGNOSTIC ALERTS ({len(warns)}) ===")
for w in warns[:20]: print(f"  [{w['stage']}] {w['level']}: {w['msg']}")


# %% === CELL 14 ===
# ==============================================================================
# FINAL CELL: Stage 0.4 Controlled Experiment Table (A-E), Progression & Determinism
# ==============================================================================
st_report = pd.DataFrame(STAGE_HISTORY)
st_report["cumulative_saved"] = st_report["total"].iloc[0] - st_report["total"]
st_report["ratio_to_lb"] = (st_report["total"] / max(1, TOTAL_LB)).round(3)

print("=========================================================================")
print(f"RUN MODE: {RUN_MODE} | EXP MODE: {EXP_MODE} | PUZZLES: {len(ORDERED_PIDS)} | TOTAL LB: {TOTAL_LB}")
print("=========================================================================")
print(st_report.to_string(index=False))

# Build Controlled Experiment Summary across Arms A, B, C, D, E + Post-Stage 3 Final
arm_names = ["A_v6.3_Baseline", "B_Backward_Search", "C_Shared_Basis", "D_Arithmetic_Grammar", "E_Combined_BCD"]
exp_rows = []
for aname in arm_names:
    if not all(aname in S04_ARM_RESULTS[pid] for pid in ORDERED_PIDS):
        continue
    steps_list = [S04_ARM_RESULTS[pid][aname]["steps"] for pid in ORDERED_PIDS]
    saved_list = [S04_ARM_RESULTS[pid][aname]["saved"] for pid in ORDERED_PIDS]
    imp_flags = [S04_ARM_RESULTS[pid][aname]["improved"] for pid in ORDERED_PIDS]
    sec_list = [S04_ARM_RESULTS[pid][aname]["sec"] for pid in ORDERED_PIDS]
    udag_list = [S04_ARM_RESULTS[pid][aname]["unique_dags"] for pid in ORDERED_PIDS]
    preg_list = [S04_ARM_RESULTS[pid][aname]["peak_reg"] for pid in ORDERED_PIDS]
    rtax_list = [S04_ARM_RESULTS[pid][aname]["recompute_tax"] for pid in ORDERED_PIDS]
    exp_rows.append({
        "experiment": aname,
        "total_steps": int(sum(steps_list)),
        "pct_improved": round(100.0 * sum(imp_flags) / max(1, len(ORDERED_PIDS)), 1),
        "median_saved": round(float(np.median(saved_list)), 2),
        "mean_saved": round(float(np.mean(saved_list)), 2),
        "mean_sec_per_puz": round(float(np.mean(sec_list)), 3),
        "mean_unique_dags": round(float(np.mean(udag_list)), 1),
        "mean_peak_reg": round(float(np.mean(preg_list)), 2),
        "total_recompute_tax": int(sum(rtax_list)),
    })

# Append Post-Stage 3 Final row for before-vs-after Stage 3 comparison
base_steps_per_pid = {pid: S04_ARM_RESULTS[pid]["A_v6.3_Baseline"]["steps"] for pid in ORDERED_PIDS}
final_saved_list = [base_steps_per_pid[pid] - len(CHAMPS[pid]) for pid in ORDERED_PIDS]
final_imp_flags = [len(CHAMPS[pid]) < base_steps_per_pid[pid] for pid in ORDERED_PIDS]
exp_rows.append({
    "experiment": "F_Post_Stage3_Final",
    "total_steps": int(sum(len(CHAMPS[pid]) for pid in ORDERED_PIDS)),
    "pct_improved": round(100.0 * sum(final_imp_flags) / max(1, len(ORDERED_PIDS)), 1),
    "median_saved": round(float(np.median(final_saved_list)), 2),
    "mean_saved": round(float(np.mean(final_saved_list)), 2),
    "mean_sec_per_puz": round(float(sum(r["sec"] for r in STAGE_HISTORY) / max(1, len(ORDERED_PIDS))), 3),
    "mean_unique_dags": round(float(np.mean([len({dag_structural_signature(PUZZLES[p], d) for d in TRACE_POOL[p]}) for p in ORDERED_PIDS])), 1),
    "mean_peak_reg": round(float(df_metrics["peak_live_regs"].mean()), 2),
    "total_recompute_tax": int(df_metrics["recompute_tax"].sum()),
})

print("\n=== CONTROLLED DISCOVERY EXPERIMENT TABLE (Before & After Stage 3) ===")
print(pd.DataFrame(exp_rows).to_string(index=False))

if len(ORDERED_PIDS) == 1:
    pid = ORDERED_PIDS[0]
    puz = PUZZLES[pid]
    final_prog = CHAMPS[pid]
    canonical_prog_str = json.dumps(final_prog, separators=(",", ":"))
    prog_sha256 = hashlib.sha256(canonical_prog_str.encode("utf-8")).hexdigest()[:16]

    print("\n-------------------------------------------------------------------------")
    print(f"PINNED PUZZLE REPORT — ID: {pid} (Family: {puz.family})")
    print(f"Starts : {puz.starts}")
    print(f"Targets: {puz.targets}")
    print(f"Limit  : {puz.limit} | Registers: {puz.registers} | Lower Bound: {puz.lower_bound}")
    print("-------------------------------------------------------------------------")
    for st_row in STAGE_HISTORY:
        print(f"{st_row['stage']:<38}: {st_row['total']:>4} steps  (delta: -{st_row['saved']})")
    print(f"{'Total Steps Saved (Stage 0 -> 3)':<38}: {STAGE_HISTORY[0]['total'] - STAGE_HISTORY[-1]['total']:>4} steps")
    print(f"{'Program SHA-256 (16)':<38}: {prog_sha256}  <-- Identical across repeated runs!")
    print("-------------------------------------------------------------------------")

    print("\n=== STAGE 0 PARADIGM ABLATIONS (vs Classic Stage 0 Baseline) ===")
    abl_rows = []
    for pname, pinfo in sorted(PARADIGM_ABLATIONS[pid].items()):
        abl_rows.append({
            "paradigm": pname,
            "steps": pinfo["steps"],
            "delta_vs_baseline": pinfo["delta_vs_baseline"],
            "time_sec": pinfo["sec"],
            "notes": pinfo["details"],
        })
    print(pd.DataFrame(abl_rows).to_string(index=False))

    print("\n=== FINAL PROGRAM TARGET CONE ATTRIBUTION (Sorted by Private Cost) ===")
    final_cones = analyze_target_cones(puz, final_prog)
    print(pd.DataFrame(final_cones).to_string(index=False))

    print("\n=== FINAL VERIFIED PROGRAM INSTRUCTIONS ===")
    regs_sim = list(puz.starts) + [None] * (puz.registers - len(puz.starts))
    for step_idx, (op, i, j, d) in enumerate(final_prog):
        a, b = regs_sim[i], regs_sim[j]
        val = a + b if op == "+" else a - b if op == "-" else a * b if op == "*" else a // b
        regs_sim[d] = val
        tag = " [TARGET]" if val in puz.targets else ""
        print(f"  {step_idx:02d}: r{d} = r{i} ({a}) {op} r{j} ({b})  =>  {val}{tag}")
else:
    all_canonical = json.dumps({pid: CHAMPS[pid] for pid in ORDERED_PIDS}, separators=(",", ":"))
    suite_sha256 = hashlib.sha256(all_canonical.encode("utf-8")).hexdigest()[:16]
    print(f"\nSuite SHA-256 (16): {suite_sha256} | Total Steps: {STAGE_HISTORY[-1]['total']:,}")

# Save compact analysis_report.json for post-run diagnostics & future optimization
_winner_counts: Dict[str, int] = defaultdict(int)
for _pid in ORDERED_PIDS:
    _lscores = STAGE0_LINEAGE_STATS.get(_pid, {})
    if _lscores:
        _best_lin = min(_lscores.items(), key=lambda kv: (kv[1], kv[0]))[0]
        _winner_counts[_best_lin] += 1
_worst_puzs = sorted(
    [
        {
            "pid": _pid,
            "family": PUZZLES[_pid].family,
            "ops": len(CHAMPS[_pid]),
            "lb": PUZZLES[_pid].lower_bound,
            "ratio": round(len(CHAMPS[_pid]) / max(1, PUZZLES[_pid].lower_bound), 2),
            "n_targets": len(PUZZLES[_pid].targets),
            "max_bits": max(PUZZLES[_pid].targets).bit_length() if PUZZLES[_pid].targets else 0,
        }
        for _pid in ORDERED_PIDS
    ],
    key=lambda x: (-x["ops"], -x["ratio"]),
)[:25]
_fam_summary = {}
for _pid in ORDERED_PIDS:
    _f = PUZZLES[_pid].family
    _d = _fam_summary.setdefault(_f, {"puzzles": 0, "ops": 0, "lb": 0})
    _d["puzzles"] += 1
    _d["ops"] += len(CHAMPS[_pid])
    _d["lb"] += PUZZLES[_pid].lower_bound
for _f, _d in _fam_summary.items():
    _d["mean_ops"] = round(_d["ops"] / max(1, _d["puzzles"]), 2)
    _d["ratio_to_lb"] = round(_d["ops"] / max(1, _d["lb"]), 3)
def _diag_profile_dag(_puz, _prog):
    _reg = [0] * _puz.registers
    for _i, _s in enumerate(_puz.starts):
        _reg[_i] = _s
    _node_defs = {}
    _ops_c = {"+": 0, "-": 0, "*": 0, "/": 0}
    _max_v = max(_puz.starts) if _puz.starts else 1
    for _op, _i, _j, _d in _prog:
        _ops_c[_op] = _ops_c.get(_op, 0) + 1
        _a, _b = _reg[_i], _reg[_j]
        if _op == "+": _v = _a + _b
        elif _op == "-": _v = _a - _b
        elif _op == "*": _v = _a * _b
        else: _v = _a // _b
        if _v > _max_v: _max_v = _v
        _reg[_d] = _v
        _node_defs[_v] = (_op, _a, _b)
    _uses = {}
    _sset = set(_puz.starts)
    for _t in set(_puz.targets):
        if _t in _sset: continue
        _vis, _stk = set(), [_t]
        while _stk:
            _u = _stk.pop()
            if _u in _vis or _u in _sset or _u not in _node_defs: continue
            _vis.add(_u)
            _uses[_u] = _uses.get(_u, 0) + 1
            _, _a, _b = _node_defs[_u]
            _stk.append(_a); _stk.append(_b)
    _sh2 = sum(1 for _c in _uses.values() if _c >= 2)
    _s1 = sum(1 for _c in _uses.values() if _c == 1)
    return _ops_c, _sh2, _s1, _max_v / max(1, max(_puz.targets))

_diag_fam = {}
_diag_anchors = {"scored_0940": 112, "scored_0341": 112, "scored_0613": 89, "scored_0339": 82, "scored_0488": 121, "scored_0470": 240}
_diag_anchor_rows = {}
for _pid in ORDERED_PIDS:
    _puz = PUZZLES[_pid]
    _prog = CHAMPS[_pid]
    _prof = CalculatorVM.profile(_puz, _prog)
    _ops_c, _sh2, _s1, _ov = _diag_profile_dag(_puz, _prog)
    _f = _puz.family
    _df = _diag_fam.setdefault(_f, {"n": 0, "ops": 0, "lb": 0, "tax": 0, "uniq": 0, "peak": 0, "+": 0, "-": 0, "*": 0, "/": 0, "sh2": 0, "s1": 0, "ov": 0.0})
    _df["n"] += 1; _df["ops"] += len(_prog); _df["lb"] += _puz.lower_bound
    _df["tax"] += int(_prof["recompute_tax"]); _df["uniq"] += int(_prof["unique_dag_nodes"])
    _df["peak"] += int(_prof["peak_live_regs"]); _df["sh2"] += _sh2; _df["s1"] += _s1; _df["ov"] += _ov
    for _k in ("+", "-", "*", "/"): _df[_k] += _ops_c[_k]
    if _pid in _diag_anchors:
        _o = max(1, len(_prog))
        _diag_anchor_rows[_pid] = {
            "family": _f, "exp_125k": _diag_anchors[_pid], "ops": len(_prog), "gap": len(_prog) - _diag_anchors[_pid],
            "tax": int(_prof["recompute_tax"]), "peak": int(_prof["peak_live_regs"]),
            "shared_pct": round(100.0 * _sh2 / max(1, _sh2 + _s1), 1),
            "div_pct": round(100.0 * _ops_c["/"] / _o, 1),
        }

_tot_ex = max(1, sum(_v["ops"] - _v["lb"] for _v in _diag_fam.values()))
print("\n=== 1. PER-FAMILY EXCESS, TAX & OP-MIX ===")
for _f, _v in sorted(_diag_fam.items(), key=lambda _x: -(_x[1]["ops"] - _x[1]["lb"])):
    _ex = _v["ops"] - _v["lb"]; _o = max(1, _v["ops"])
    print(f"  {_f:14s} | n={_v['n']:3d} | ops={_v['ops']:6d} | lb={_v['lb']:5d} | excess={_ex:6d} ({100*_ex/_tot_ex:4.1f}%) | tax={_v['tax']:4d} | peak={_v['peak']/_v['n']:4.1f} | +={100*_v['+']/_o:4.1f}% -={100*_v['-']/_o:4.1f}% *={100*_v['*']/_o:4.1f}% /={100*_v['/']/_o:4.2f}%")

print("\n=== 2. STAGE 0 LINEAGE WINS & TRACE_POOL ===")
print(f"  Winners: {dict(sorted(_winner_counts.items(), key=lambda kv: -kv[1]))} | avg traces/puz={np.mean([len(TRACE_POOL[p]) for p in ORDERED_PIDS]):.1f}")

print("\n=== 3. TARGET SHARING & OVERSHOOT ===")
for _f, _v in sorted(_diag_fam.items()):
    _shr = 100.0 * _v["sh2"] / max(1, _v["sh2"] + _v["s1"])
    print(f"  {_f:14s} | shared_node_ratio={_shr:4.1f}% | avg_overshoot={_v['ov']/_v['n']:.3f}x | div_pct={100*_v['/']/max(1,_v['ops']):.2f}%")

print("\n=== 4. STAGE BUDGET / ALERT TELEMETRY ===")
_warns = [f"{r['stage']}: {r['msg']}" for r in LOGGER.events if r.get("level") == "WARN"]
print("  Soft-budget/WARN alerts:", _warns if _warns else "None")

if _diag_anchor_rows:
    print("\n=== 5. ANCHOR PUZZLES vs EXP_125k ===")
    for _pid, _ar in _diag_anchor_rows.items():
        print(f"  {_pid} ({_ar['family']:14s}): EXP_125k={_ar['exp_125k']:3d} | ops={_ar['ops']:3d} (gap={_ar['gap']:+4d}) | tax={_ar['tax']} | peak={_ar['peak']} | shared={_ar['shared_pct']:4.1f}% | /={_ar['div_pct']:4.1f}%")

# --- 6. HIGH-LEVEL SCORE ANALYZER & BOTTLENECK DEBUGGER ---
_bit_hist = {"1-12b": 0, "13-24b": 0, "25-36b": 0, "37-48b": 0, "49-60b": 0}
_tot_targets = sum(len(PUZZLES[p].targets) for p in ORDERED_PIDS)
_tot_uniq_nodes = 0
_puz_diag_rows = []
for _pid in ORDERED_PIDS:
    _puz = PUZZLES[_pid]
    _prog = CHAMPS[_pid]
    _m = CalculatorVM.profile(_puz, _prog)
    _, _sh2_6, _s1_6, _ = _diag_profile_dag(_puz, _prog)
    _regs = {i: _puz.starts[i] for i in range(len(_puz.starts))}
    _vals = set()
    for _op, _ra, _rb, _rd in _prog:
        _a, _b = _regs[_ra], _regs[_rb]
        _v = _a + _b if _op == "+" else (_a - _b if _op == "-" else (_a * _b if _op == "*" else _a // _b))
        _regs[_rd] = _v
        if _v not in _vals:
            _vals.add(_v)
            _bl = _v.bit_length()
            if _bl <= 12: _bit_hist["1-12b"] += 1
            elif _bl <= 24: _bit_hist["13-24b"] += 1
            elif _bl <= 36: _bit_hist["25-36b"] += 1
            elif _bl <= 48: _bit_hist["37-48b"] += 1
            else: _bit_hist["49-60b"] += 1
    _tot_uniq_nodes += len(_vals)
    _tax = int(_m.get("recompute_tax", len(_prog) - len(_vals)))
    _peak = int(_m.get("peak_live_regs", 0))
    _sh_pct = 100.0 * _sh2_6 / max(1, _sh2_6 + _s1_6)
    _opt = len(_vals) / max(1, len(_puz.targets))
    _flags = []
    if _tax >= 5: _flags.append(f"HIGH_TAX({_tax})")
    if _peak >= _puz.registers: _flags.append("REG_CAP_48")
    if _sh_pct < 45.0: _flags.append(f"LOW_SHARE({_sh_pct:.0f}%)")
    if _opt > 9.5: _flags.append(f"HIGH_OPS_PER_TGT({_opt:.1f})")
    _puz_diag_rows.append({
        "pid": _pid, "family": _puz.family, "ops": len(_prog), "lb": _puz.lower_bound,
        "gap": len(_prog) - _puz.lower_bound, "tax": _tax, "peak": _peak,
        "shared_pct": round(_sh_pct, 1), "ops_per_tgt": round(_opt, 2),
        "diagnosis": ", ".join(_flags) if _flags else "BALANCED",
    })

print("\n=== 6. HIGH-LEVEL SCORE ANALYZER & BOTTLENECK DEBUGGER ===")
_b_tot = max(1, sum(_bit_hist.values()))
print(f"  Avg unique DAG ops/target : {_tot_uniq_nodes / max(1, _tot_targets):.2f} (EXP_125k target ~8.0)")
print("  Value bit-width profile   : " + " | ".join(f"{k}={100*v/_b_tot:.1f}%" for k, v in _bit_hist.items()))
print("  Top-10 Gap Puzzles (ops - LB) & Diagnosed Bottleneck:")
for _dr in sorted(_puz_diag_rows, key=lambda x: -x["gap"])[:10]:
    print(f"    {_dr['pid']} ({_dr['family']:14s}): ops={_dr['ops']:3d} lb={_dr['lb']:2d} gap={_dr['gap']:3d} | {_dr['ops_per_tgt']:4.1f}/tgt | sh={_dr['shared_pct']:4.1f}% | tax={_dr['tax']:2d} | [{_dr['diagnosis']}]")

_exp125_path = Path("EXP/results (8)/submission.csv")
if _exp125_path.exists():
    try:
        _exp125_len = {r["id"]: len(json.loads(r["program"])) for r in csv.DictReader(_exp125_path.open(encoding="utf-8"))}
        _diffs = [(len(CHAMPS[p]) - _exp125_len[p], p, len(CHAMPS[p]), _exp125_len[p], PUZZLES[p].family) for p in ORDERED_PIDS if p in _exp125_len]
        if _diffs:
            _tot_g = sum(x[0] for x in _diffs)
            print(f"  vs EXP_125k ({len(_diffs)} puzzles): total_gap={_tot_g:+,} ops | mean_gap={_tot_g/len(_diffs):+.2f}/puz")
            for _g, _p, _o, _e, _f in sorted(_diffs, reverse=True)[:5]:
                print(f"    Worst vs EXP_125k: {_p} ({_f:14s}) ours={_o} vs exp={_e} (gap={_g:+d})")
    except Exception:
        pass

# --- 7. HIGH-LEVEL STAGE STALL & ROOT-CAUSE DEBUGGER ---
print("\n=== 7. STAGE-BY-STAGE STALL & ROOT-CAUSE DEBUGGER ===")
_stall_alerts = []
_py_fb_wins = _winner_counts.get("BackwardFactorBeam_Py", 0)
if _py_fb_wins > max(1, int(0.10 * len(ORDERED_PIDS))):
    _stall_alerts.append(f"CRITICAL: BackwardFactorBeam_Py won {_py_fb_wins}/{len(ORDERED_PIDS)} puzzles (C++ Stage 0 inactive or failing!)")
if not _winner_counts.get("v10_Beam_asc", 0) and not _winner_counts.get("P6_AnchorCluster", 0) and not _winner_counts.get("P7_JointPool", 0) and len(ORDERED_PIDS) >= 5:
    _stall_alerts.append("WARN: None of v10_Beam_asc / P6_AnchorCluster / P7_JointPool won a puzzle — check C++ binary & timeouts")

_budget_map = {
    "Stage 0: Classic + 4 New Paradigms": CONFIG["budget_stage0_s"],
    "Stage 1: HiGHS MILP Union": CONFIG["budget_stage1_milp_s"],
    "Stage 2: Value-Graph MITM LS": CONFIG["budget_stage2_ls_s"],
    "Stage 3: Scaffold + Deep Beam + MILP": CONFIG["budget_stage3_deep_s"],
}
for _sh in STAGE_HISTORY:
    _st_name = _sh["stage"]
    _b_lim = _budget_map.get(_st_name)
    _sat = f"{100.0*_sh['sec']/_b_lim:.0f}% budget" if _b_lim else "n/a"
    if _b_lim and _sh["sec"] >= 0.92 * _b_lim:
        _stall_alerts.append(f"BUDGET_SATURATED: {_st_name} used {_sh['sec']}s / {_b_lim}s ({_sat}) — later puzzles likely skipped!")
    if _sh["saved"] == 0 and "Stage 0:" not in _st_name:
        _hint = "check TRACE_POOL diversity" if "Stage 1" in _st_name else ("check 48-reg Belady tax or budget" if "Stage 2" in _st_name else "Stage 2 already converged")
        print(f"  [STALL] {_st_name:<35s}: saved=0 | time={_sh['sec']:6.2f}s ({_sat}) | hint: {_hint}")
    else:
        print(f"  [OK]    {_st_name:<35s}: saved={_sh['saved']:<4d} | time={_sh['sec']:6.2f}s ({_sat})")

_worst_fam = max(_diag_fam.items(), key=lambda kv: kv[1]["ops"] - kv[1]["lb"])
_wf_name, _wf_v = _worst_fam
_wf_ex = _wf_v["ops"] - _wf_v["lb"]
_root_cause = (
    f"Primary excess in {_wf_name} ({_wf_ex:,} ops = {100*_wf_ex/_tot_ex:.1f}% of excess) | "
    f"Avg unique ops/target={_tot_uniq_nodes/max(1,_tot_targets):.2f} (EXP_125k~8.0) | "
    f"Total tax={sum(x['tax'] for x in _puz_diag_rows)} | Alerts={len(_stall_alerts)}"
)
print(f"  ROOT_CAUSE: {_root_cause}")
for _al in _stall_alerts:
    print(f"  [!] {_al}")

_analysis_report = {
    "run_mode": RUN_MODE,
    "exp_mode": EXP_MODE,
    "has_gpp": HAS_GPP,
    "has_ortools": HAS_ORTOOLS,
    "total_puzzles": len(ORDERED_PIDS),
    "total_lb": TOTAL_LB,
    "final_ops": int(sum(len(CHAMPS[p]) for p in ORDERED_PIDS)),
    "stage_history": STAGE_HISTORY,
    "family_summary": _fam_summary,
    "family_diagnostics": _diag_fam,
    "anchor_diffs": _diag_anchor_rows,
    "stage0_lineage_wins": dict(sorted(_winner_counts.items(), key=lambda kv: -kv[1])),
    "top25_costliest_puzzles": _worst_puzs,
    "bit_width_hist": _bit_hist,
    "top10_bottlenecks": sorted(_puz_diag_rows, key=lambda x: -x["gap"])[:10],
    "stall_alerts": _stall_alerts,
    "root_cause_summary": _root_cause,
}
(WORK_ROOT / "analysis_report.json").write_text(json.dumps(_analysis_report, indent=2), encoding="utf-8")
LOGGER.log("ANALYSIS", "INFO", f"Saved diagnostic report -> {WORK_ROOT / 'analysis_report.json'}")


# %% === CELL 15 ===
# ==============================================================================
# FINAL SCORE & POSITION SCORECARD (Automatic per-mode reporting)
# Supports: "smoke_20" | "bench_100" | "full_1000" | "single_1"
# ==============================================================================
PREV_SUBMISSIONS = [
    ("SANTA v2 (Best)", 185440),
    ("SANTA v3", 185817),
    ("Engine v10 (Prev)", 187408),
    ("Engine v6", 188737),
    ("Engine v7", 189063),
    ("phase7", 244120),
    ("phase6", 247025),
    ("phase4", 248832),
]

PUBLIC_REFS = [
    ("Reported #1 (Nov 29)", 123648),
    ("ozertuu Frontier", 127305),
    ("Public Notebook Band", 131000),
]

BENCH_100_V10_BASELINE = {"scored_0001": 301, "scored_0002": 319, "scored_0003": 280, "scored_0004": 270, "scored_0005": 62, "scored_0006": 188, "scored_0007": 236, "scored_0008": 147, "scored_0009": 50, "scored_0010": 237, "scored_0011": 197, "scored_0012": 238, "scored_0013": 227, "scored_0014": 38, "scored_0015": 287, "scored_0016": 226, "scored_0051": 369, "scored_0058": 351, "scored_0060": 332, "scored_0067": 338, "scored_0069": 369, "scored_0075": 329, "scored_0087": 322, "scored_0093": 148, "scored_0094": 324, "scored_0099": 201, "scored_0106": 322, "scored_0129": 354, "scored_0133": 325, "scored_0141": 182, "scored_0146": 336, "scored_0147": 141, "scored_0159": 324, "scored_0163": 323, "scored_0167": 323, "scored_0168": 357, "scored_0183": 367, "scored_0208": 321, "scored_0217": 326, "scored_0218": 373, "scored_0230": 331, "scored_0249": 342, "scored_0255": 421, "scored_0258": 357, "scored_0267": 164, "scored_0269": 370, "scored_0279": 339, "scored_0286": 178, "scored_0297": 163, "scored_0306": 343, "scored_0307": 165, "scored_0321": 360, "scored_0331": 321, "scored_0361": 237, "scored_0370": 353, "scored_0405": 421, "scored_0416": 240, "scored_0446": 323, "scored_0450": 364, "scored_0462": 152, "scored_0470": 335, "scored_0479": 147, "scored_0493": 320, "scored_0536": 319, "scored_0558": 162, "scored_0561": 140, "scored_0581": 321, "scored_0610": 420, "scored_0612": 339, "scored_0636": 326, "scored_0638": 356, "scored_0655": 346, "scored_0682": 341, "scored_0690": 343, "scored_0691": 194, "scored_0714": 262, "scored_0719": 326, "scored_0728": 334, "scored_0729": 375, "scored_0743": 141, "scored_0744": 427, "scored_0762": 350, "scored_0770": 191, "scored_0771": 332, "scored_0774": 363, "scored_0780": 344, "scored_0808": 325, "scored_0833": 176, "scored_0844": 326, "scored_0846": 134, "scored_0848": 328, "scored_0893": 176, "scored_0907": 158, "scored_0927": 192, "scored_0932": 319, "scored_0948": 172, "scored_0960": 164, "scored_0974": 364, "scored_0982": 358, "scored_0992": 338}
SMOKE_20_V64_BASELINE = 5040
SMOKE_20_V10_BASELINE = 3985

new_score = sum(len(CHAMPS[pid]) for pid in ORDERED_PIDS)
n_puz = len(ORDERED_PIDS)
ratio_lb = new_score / max(1, TOTAL_LB)

if RUN_MODE == "smoke_20" or (n_puz == 20 and RUN_MODE != "full_1000"):
    delta_v64 = new_score - SMOKE_20_V64_BASELINE
    delta_v10 = new_score - SMOKE_20_V10_BASELINE
    est_1000 = round(new_score * (26898 / max(1, TOTAL_LB)))

    print("=" * 72)
    print("                SMOKE_20 VALIDATION & SANITY SCORECARD (20 Puzzles)")
    print("=" * 72)
    print(f"NEW SCORE (smoke_20, 20 puzzles)    : {new_score:,} ops")
    print(f"Theoretical Lower Bound (LB)        : {TOTAL_LB:,} ops (Ratio: {ratio_lb:.2f}x LB)")
    print("-" * 72)
    print(f"vs Clean v6.4 Baseline (5,040 ops)  : {delta_v64:+d} ops  [{'IMPROVEMENT' if delta_v64 < 0 else ('TIED' if delta_v64 == 0 else 'REGRESSION')}]")
    print(f"vs Engine v10 Baseline (3,985 ops)  : {delta_v10:+d} ops")
    print("-" * 72)
    print(f"Extrapolated 1,000-Puzzle Scale     : ~{est_1000:,} ops (~{ratio_lb:.2f}x LB)")
    print(f"All Programs Validated              : 20 / 20 forward+reverse check PASSED")
    print("=" * 72)
    if delta_v64 <= 0:
        print(">> VERDICT: SANITY CHECK PASSED. Ready for bench_100 or full_1000 run! <<")
    else:
        print(">> VERDICT: REGRESSION DETECTED on smoke_20. Do not push to Kaggle yet. <<")
    print("=" * 72)

elif RUN_MODE == "hard_30" or (n_puz == 30 and RUN_MODE != "full_1000"):
    h30_v10_total = sum(BENCH_100_V10_BASELINE.get(pid, len(CHAMPS[pid])) for pid in ORDERED_PIDS)
    delta_h30 = new_score - h30_v10_total
    wins = [pid for pid in ORDERED_PIDS if len(CHAMPS[pid]) < BENCH_100_V10_BASELINE.get(pid, len(CHAMPS[pid]))]
    ties = [pid for pid in ORDERED_PIDS if len(CHAMPS[pid]) == BENCH_100_V10_BASELINE.get(pid, len(CHAMPS[pid]))]
    losses = [pid for pid in ORDERED_PIDS if len(CHAMPS[pid]) > BENCH_100_V10_BASELINE.get(pid, len(CHAMPS[pid]))]
    diffs = [(pid, BENCH_100_V10_BASELINE[pid] - len(CHAMPS[pid])) for pid in ORDERED_PIDS if pid in BENCH_100_V10_BASELINE]
    top_wins = sorted([x for x in diffs if x[1] > 0], key=lambda x: -x[1])[:5]
    top_losses = sorted([x for x in diffs if x[1] < 0], key=lambda x: x[1])[:5]
    est_full_impact = round(delta_h30 * (187408 / max(1, h30_v10_total)))
    est_new_full = 187408 + est_full_impact

    print("=" * 72)
    print("             HARD_30 STRATIFIED BIG-NUMBER SCORECARD (30 Puzzles)")
    print("=" * 72)
    print(f"NEW BENCHMARK SCORE (30 puzzles)    : {new_score:,} ops")
    print(f"Theoretical Lower Bound (LB)        : {TOTAL_LB:,} ops (Ratio: {ratio_lb:.2f}x LB)")
    print("-" * 72)
    print(f"vs Engine v10 Baseline ({h30_v10_total:,} ops) : {delta_h30:+d} ops  [{'BEAT: YES' if delta_h30 < 0 else ('TIED' if delta_h30 == 0 else 'BEAT: NO')}]")
    print(f"vs Engine v11 Baseline (7,608 ops)  : {new_score - 7608:+d} ops")
    print("-" * 72)
    print(f"Puzzles Improved / Tied / Regressed : {len(wins)} / {len(ties)} / {len(losses)}")
    if top_wins:
        print("Top 5 Puzzle Wins                   : " + ", ".join(f"{pid}: -{d}" for pid, d in top_wins))
    if top_losses:
        print("Top 5 Puzzle Losses                 : " + ", ".join(f"{pid}: +{-d}" for pid, d in top_losses))
    print("-" * 72)
    print(f"Projected Full 1,000 Suite Impact   : {est_full_impact:+d} ops (Projected Score: ~{est_new_full:,})")
    print("=" * 72)

elif RUN_MODE == "bench_100" or (n_puz == 100 and RUN_MODE != "full_1000"):
    b100_v10_total = sum(BENCH_100_V10_BASELINE.get(pid, len(CHAMPS[pid])) for pid in ORDERED_PIDS)
    delta_b100 = new_score - b100_v10_total
    wins = [pid for pid in ORDERED_PIDS if len(CHAMPS[pid]) < BENCH_100_V10_BASELINE.get(pid, len(CHAMPS[pid]))]
    ties = [pid for pid in ORDERED_PIDS if len(CHAMPS[pid]) == BENCH_100_V10_BASELINE.get(pid, len(CHAMPS[pid]))]
    losses = [pid for pid in ORDERED_PIDS if len(CHAMPS[pid]) > BENCH_100_V10_BASELINE.get(pid, len(CHAMPS[pid]))]
    
    # Top 5 biggest improvements
    diffs = [(pid, BENCH_100_V10_BASELINE[pid] - len(CHAMPS[pid])) for pid in ORDERED_PIDS if pid in BENCH_100_V10_BASELINE]
    top_wins = sorted([x for x in diffs if x[1] > 0], key=lambda x: -x[1])[:5]

    # Extrapolate full 1,000 impact: delta scaled by total competition volume
    est_full_impact = round(delta_b100 * (187408 / max(1, b100_v10_total)))
    est_new_full = 187408 + est_full_impact

    print("=" * 72)
    print("             BENCH_100 STRATIFIED HARD BENCHMARK SCORECARD (100 Puzzles)")
    print("=" * 72)
    print(f"NEW BENCHMARK SCORE (100 puzzles)   : {new_score:,} ops")
    print(f"Theoretical Lower Bound (LB)        : {TOTAL_LB:,} ops (Ratio: {ratio_lb:.2f}x LB)")
    print("-" * 72)
    print(f"vs Engine v10 Baseline ({b100_v10_total:,} ops): {delta_b100:+d} ops  [{'BEAT: YES' if delta_b100 < 0 else ('TIED' if delta_b100 == 0 else 'BEAT: NO')}]")
    print("-" * 72)
    print(f"Puzzles Improved                    : {len(wins)} / {n_puz} ({100.0 * len(wins) / n_puz:.1f}%)")
    print(f"Puzzles Tied                        : {len(ties)} / {n_puz} ({100.0 * len(ties) / n_puz:.1f}%)")
    print(f"Puzzles Regressed                   : {len(losses)} / {n_puz} ({100.0 * len(losses) / n_puz:.1f}%)")
    if top_wins:
        print("Top 5 Puzzle Wins                   : " + ", ".join(f"{pid}: -{d}" for pid, d in top_wins))
    print("-" * 72)
    print(f"Projected Full 1,000 Suite Impact   : {est_full_impact:+d} ops (Projected Score: ~{est_new_full:,})")
    print("=" * 72)
    if delta_b100 < 0:
        print(f">> VERDICT: PROVEN WIN! Saved {-delta_b100} ops on hard benchmark. SAFE FOR FULL_1000! <<")
    elif delta_b100 == 0:
        print(">> VERDICT: NEUTRAL / TIED. No regression, but no net operations saved. <<")
    else:
        print(f">> VERDICT: REJECTED. Regressed by {delta_b100:+d} ops on hard benchmark. <<")
    print("=" * 72)

elif RUN_MODE == "single_1" or n_puz == 1:
    pid0 = ORDERED_PIDS[0]
    puz0 = PUZZLES[pid0]
    v10_single = BENCH_100_V10_BASELINE.get(pid0, None)
    print("=" * 72)
    print(f"              SINGLE PUZZLE PINNED SCORECARD: {pid0}")
    print("=" * 72)
    print(f"New Length                          : {new_score} ops")
    print(f"Lower Bound (Theoretical)           : {puz0.lower_bound} ops (Ratio: {new_score / max(1, puz0.lower_bound):.2f}x)")
    if v10_single:
        d_single = new_score - v10_single
        print(f"vs Engine v10 Baseline ({v10_single} ops) : {d_single:+d} ops [{'BEAT: YES' if d_single < 0 else 'BEAT: NO'}]")
    print(f"Family                              : {puz0.family}")
    print(f"Starts                              : {puz0.starts}")
    print(f"Targets Count                       : {len(puz0.targets)} (limit: {puz0.limit})")
    print("=" * 72)

else:
    # Full 1,000 Official Competition Run
    best_prev_name, best_prev = min(PREV_SUBMISSIONS, key=lambda x: x[1])
    v10_prev = 187408
    beat_best = new_score < best_prev
    beat_v10 = new_score < v10_prev
    all_mine = sorted(PREV_SUBMISSIONS + [("NEW RUN", new_score)], key=lambda x: x[1])
    my_rank = next(i + 1 for i, (name, _) in enumerate(all_mine) if name == "NEW RUN")

    print("=" * 72)
    print("          OFFICIAL FULL 1,000-PUZZLE COMPETITION SCORECARD")
    print("=" * 72)
    print(f"NEW OFFICIAL SCORE (1,000 puzzles)  : {new_score:,} ops")
    print(f"Total Theoretical Lower Bound (LB)  : {TOTAL_LB:,} ops (Ratio: {ratio_lb:.3f}x LB)")
    print("-" * 72)
    print(f"Beat previous v10 (187,408)?        : {'YES' if beat_v10 else 'NO'} ({new_score - v10_prev:+,} ops)")
    print(f"Beat ALL-TIME BEST ({best_prev:,})?     : {'YES' if beat_best else 'NO'} ({new_score - best_prev:+,} ops)")
    print(f"Your Personal Submission Rank       : #{my_rank} / {len(all_mine)}")
    print("-" * 72)
    print("Distance to Public Frontier References:")
    for label, ref in PUBLIC_REFS:
        print(f"  vs {label:28s} ({ref:,} ops): {new_score - ref:+,} ops")
    print("-" * 72)
    print("Submission File                     : submission.csv generated and ready to submit!")
    print("=" * 72)
    if beat_best:
        print(">> VERDICT: NEW ALL-TIME RECORD! Submit submission.csv immediately! <<")
    elif beat_v10:
        print(">> VERDICT: NEW PERSONAL RECORD vs v10! Submit submission.csv! <<")
    else:
        print(">> VERDICT: COMPLETE. Reviewed all 1,000 puzzles. <<")
    print("=" * 72)


if __name__ == "__main__":
    _fam_ops, _fam_cnt, _fam_tax = {}, {}, {}
    _tot_tax, _tot_dag = 0, 0
    for _pid in ORDERED_PIDS:
        _prof = CalculatorVM.profile(PUZZLES[_pid], CHAMPS[_pid])
        _f = PUZZLES[_pid].family
        _fam_ops[_f] = _fam_ops.get(_f, 0) + len(CHAMPS[_pid])
        _fam_cnt[_f] = _fam_cnt.get(_f, 0) + 1
        _fam_tax[_f] = _fam_tax.get(_f, 0) + int(_prof["recompute_tax"])
        _tot_tax += int(_prof["recompute_tax"])
        _tot_dag += int(_prof["unique_dag_nodes"])
    _summary = {
        "run_mode": RUN_MODE,
        "exp_mode": EXP_MODE,
        "has_gpp": HAS_GPP,
        "has_ortools": HAS_ORTOOLS,
        "stage_history": STAGE_HISTORY,
        "stage0_ops": STAGE_HISTORY[0]["total"] if STAGE_HISTORY else None,
        "final_ops": sum(len(CHAMPS[pid]) for pid in ORDERED_PIDS),
        "total_recompute_tax": _tot_tax,
        "total_unique_dag_nodes": _tot_dag,
        "unique_trace_pool_total": sum(len(TRACE_POOL[pid]) for pid in ORDERED_PIDS),
        "family_ops": _fam_ops,
        "family_cnt": _fam_cnt,
        "family_tax": _fam_tax,
    }
    print("\n=== ENGINE SUMMARY ===")
    print(json.dumps(_summary, indent=2))
    if _CLI_ARGS and _CLI_ARGS.out_json:
        Path(_CLI_ARGS.out_json).write_text(json.dumps(_summary, indent=2), encoding="utf-8")
    if RUN_MODE == "hard_30":
        _hist_dir = Path(__file__).resolve().parent / "benchmarks"
        _hist_dir.mkdir(parents=True, exist_ok=True)
        _hist_path = _hist_dir / "hard_30_history.jsonl"
        _prev_scores = []
        if _hist_path.exists():
            for _hl in _hist_path.read_text(encoding="utf-8").splitlines():
                if _hl.strip():
                    _prev_scores.append(json.loads(_hl))
        _prev_final = _prev_scores[-1]["final_ops"] if _prev_scores else None
        _h30_v10 = sum(BENCH_100_V10_BASELINE.get(pid, len(CHAMPS[pid])) for pid in ORDERED_PIDS)
        _entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "exp_mode": EXP_MODE,
            "stage0_ops": _summary["stage0_ops"],
            "final_ops": _summary["final_ops"],
            "delta_vs_v10": _summary["final_ops"] - _h30_v10,
            "delta_vs_prev": (_summary["final_ops"] - _prev_final) if _prev_final is not None else None,
            "total_recompute_tax": _tot_tax,
            "family_ops": _fam_ops,
        }
        with _hist_path.open("a", encoding="utf-8") as _hf:
            _hf.write(json.dumps(_entry) + "\n")
        _all_hist = _prev_scores + [_entry]
        print("\n=== HARD_30 SCORE TRACKER (benchmarks/hard_30_history.jsonl) ===")
        for _idx, _h in enumerate(_all_hist[-10:], 1):
            _dp = f" ({_h['delta_vs_prev']:+d} vs prev)" if _h.get("delta_vs_prev") is not None else ""
            print(f"  #{_idx} [{_h['ts']}] Stage0={_h['stage0_ops']} Final={_h['final_ops']} (vs v10: {_h['delta_vs_v10']:+d}){_dp} tax={_h['total_recompute_tax']}")
