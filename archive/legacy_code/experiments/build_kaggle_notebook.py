"""
Builds `experiments/santa_2026_unified_frontier.ipynb` — 100% FROM-SCRATCH,
16-cell Kaggle-ready Santa 2026 solver where EVERY stage and idea is ALWAYS ON:
  - Stage 0: Multi-Lineage From-Scratch Generation:
      (1) Signed NAF + 2^S Split
      (2) Signed Windowed Horner Prefix Trie (W=5,6)
      (3) Bos-Coster Vector Addition-Chain DAG
      (4) Seed-First + GCD Hub + Smooth-Base + Quotient/Div (/) DAG (with Sethi-Ullman Belady Reg Alloc)
      (5) C++17 Dictionary (depth 0/1/2) + Shifted Backward Beam (asc/desc/gcd) + Luby Refine (with Python parity)
  - Stage 1: Cross-Trace Op-Level HiGHS MILP Union (scipy.optimize.milp + lazy cycle cuts + top_k BEAM sub-DAGs)
  - Stage 2: C++17 Value-Graph <=3-Op MITM Rebuild + Cluster/2-Helper Destroy + E-Graph Distributive Factoring + Plateau Walk
  - Stage 3: Scaffold-Seeded Rebuild + Deep C++17 Beam + Final HiGHS MILP Re-Union + Final LS Polish
  - Cells 11-16: HTML KPI Dashboard, Failure/ROI Audit, 3 Diagnostic Charts, Opportunity Tables, & Double-Verified Export.

Usage:
  python experiments/build_kaggle_notebook.py
"""

import json
from pathlib import Path

OUT_NB = Path(__file__).resolve().parent / "santa_2026_unified_frontier.ipynb"


def md_cell(source: str) -> dict:
    return {
        "cell_type": "markdown",
        "metadata": {},
        "source": [line + "\n" for line in source.strip("\n").splitlines()],
    }


def code_cell(source: str) -> dict:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": [line + "\n" for line in source.strip("\n").splitlines()],
    }


CELLS = [
    # ------------------------------------------------------------------
    # CELL 1: Markdown Overview
    # ------------------------------------------------------------------
    md_cell("""
# Santa 2026: 100% From-Scratch Unified Frontier Pipeline (v6.0)

**Zero warm-start / zero prior submissions.** Starts 100% from raw `puzzles.csv` (`smoke_20` for 20-puzzle validation, `full_1000` for 1,000 puzzles) with **every optimization idea ALWAYS ON**:

| Stage | Engine & Language | What Is Always Active |
|---|---|---|
| **Stage 0** | **Python 3 + C++17 (`g++ -O3`)** | Multi-lineage scratch generation: NAF (`2^16/2^20`), Windowed Horner (`W=5,6`), Bos-Coster Vector Chain, Seed/GCD/Smooth/Quotient DAG, C++17 `Dictionary` (depth 0/1/2) + Shifted Beam (`asc`/`desc`/`gcd`) + `BEAM_TOPK` + Python parity |
| **Stage 1** | **HiGHS MILP (`scipy.optimize.milp`)** | Cross-trace op-level union over all Stage 0 lineages + `BEAM_TOPK` sub-DAGs + lazy cycle-elimination cuts + Sethi-Ullman Belady scheduling |
| **Stage 2** | **C++17 (`santa_core.cpp` `LS`)** | Value-Graph Destroy (single-root + 2-helper cluster) + `<=3`-op MITM Rebuild + E-Graph Distributive Factoring + **Plateau Walk (`delta <= 0`)** |
| **Stage 3** | **Scaffold Mining + Deep Beam + Final MILP** | Shared scaffold mining -> seeded Quotient/Smooth DAG + deep C++17 `SOLVE_FULL` (`width=16`) + Final MILP re-union + Final `LS` polish |
| **Audit & Charts** | **Python 3 + `matplotlib`** | Positive control suite, exact `1 <= v <= value_limit` forward+reverse referee, HTML KPI Dashboard, 3 charts, `run_diagnostics.jsonl` |
"""),

    # ------------------------------------------------------------------
    # CELL 2: Config, Hardware Detection & Logger
    # ------------------------------------------------------------------
    code_cell("""
import bisect
import csv
import gc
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
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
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
# 100% FROM-SCRATCH CONFIGURATION — Switch "smoke_20" -> "full_1000" for Kaggle
# ==============================================================================
RUN_MODE = os.environ.get("SANTA_RUN_MODE", "smoke_20")  # "smoke_20" | "full_1000"
CONFIG = {
    "run_mode": RUN_MODE,
    "puzzle_limit": 20 if RUN_MODE == "smoke_20" else None,
    "workers": min(4, max(1, (os.cpu_count() or 2))),
    "random_seed": 42,
    # Stage budgets (seconds)
    "budget_stage0_s": 120 if RUN_MODE == "smoke_20" else 5400,
    "budget_stage1_milp_s": 60 if RUN_MODE == "smoke_20" else 2400,
    "budget_stage2_ls_s": 90 if RUN_MODE == "smoke_20" else 7200,
    "budget_stage3_deep_s": 90 if RUN_MODE == "smoke_20" else 5400,
    # Solver parameters (All ideas always ON)
    "cpp_beam_width": 6 if RUN_MODE == "smoke_20" else 14,
    "cpp_beam_width_deep": 10 if RUN_MODE == "smoke_20" else 20,
    "cpp_top_k": 5 if RUN_MODE == "smoke_20" else 8,
    "ls_sweeps": 6 if RUN_MODE == "smoke_20" else 16,
    "milp_time_limit_s": 4.0 if RUN_MODE == "smoke_20" else 10.0,
    "py_beam_width": 4 if RUN_MODE == "smoke_20" else 6,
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

HAS_GPP = shutil.which("g++") is not None


class RunLogger:
    def __init__(self, path: Path):
        self.path = path
        self.events: List[Dict[str, Any]] = []

    def log(self, stage: str, level: str, msg: str, **kwargs):
        rec = {"ts": round(time.time(), 2), "stage": stage, "level": level, "msg": msg, **kwargs}
        self.events.append(rec)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\\n")
        if level in ("INFO", "WARN", "ERROR"):
            print(f"[{stage}] {level}: {msg}", flush=True)


LOGGER = RunLogger(DIAG_LOG_PATH)
LOGGER.log(
    "INIT", "INFO",
    f"Mode={RUN_MODE} (100% From-Scratch) | Workers={CONFIG['workers']} | g++={HAS_GPP} | CUDA={HAS_TORCH_CUDA}"
)
"""),

    # ------------------------------------------------------------------
    # CELL 3: Data Discovery, Exact Referee & Family Classifier
    # ------------------------------------------------------------------
    code_cell("""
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
        # Independent referee replay matching e0_family_attribution.py.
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
PUZZLES: Dict[str, Puzzle] = {}
with PUZZLE_PATH.open(encoding="utf-8-sig", newline="") as f:
    for idx, row in enumerate(csv.DictReader(f)):
        if CONFIG["puzzle_limit"] is not None and idx >= CONFIG["puzzle_limit"]:
            break
        starts = tuple(json.loads(row["starting_values"]))
        targets = tuple(json.loads(row["targets"]))
        unmet = tuple(dict.fromkeys(t for t in targets if t not in starts))
        PUZZLES[row["id"]] = Puzzle(
            pid=row["id"], starts=starts, targets=targets,
            limit=int(row["value_limit"]), registers=int(row["registers"]),
            unmet_targets=unmet, lower_bound=len(unmet),
            family=classify_family(starts, targets),
            target_bits=sum(math.log2(max(1, t)) for t in targets),
        )

ORDERED_PIDS = sorted(PUZZLES.keys())
TOTAL_LB = sum(p.lower_bound for p in PUZZLES.values())
LOGGER.log("DATA", "INFO", f"Loaded {len(PUZZLES)} puzzles | Total LB = {TOTAL_LB:,}")
print("Family counts:", dict(Counter(p.family for p in PUZZLES.values())))
"""),

    # ------------------------------------------------------------------
    # CELL 4: C++17 Native Engine (Dictionary Beam + Value-Graph MITM/Cluster LS)
    # ------------------------------------------------------------------
    code_cell("""
CPP_SOURCE = r'''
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
        for (Int v : extra_seeds) add(v);
        // Quick 2-op OPT_BANK from starts for small multipliers/residuals
        vector<Int> bank_s(starts.begin(), starts.end());
        if (!starts.empty() && find(bank_s.begin(), bank_s.end(), Int(1)) == bank_s.end()) bank_s.push_back(1);
        for (size_t i = 0; i < bank_s.size() && leaves.size() < 28; ++i) {
            for (size_t j = 0; j <= i && leaves.size() < 28; ++j) {
                Int out = 0;
                for (char op : {'+', '-', '*', '/'}) {
                    if (safe_apply_op(op, bank_s[i], bank_s[j], limit, out) && out <= 512) add(out);
                    if ((op == '-' || op == '/') && safe_apply_op(op, bank_s[j], bank_s[i], limit, out) && out <= 512) add(out);
                }
            }
        }
        for (Int v : palette) if (leaves.size() < 48) add(v);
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
                        if (u != a) ga = max(ga, gcd_i(a, u));
                        if (u != b) gb = max(gb, gcd_i(b, u));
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
                    // Fallback: evict any non-locked non-seed or duplicate seed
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

    // Balans UCB1 Bandit over 4 destroy/rewrite arms: 0=SingleRoot, 1=PairCluster, 2=C_back, 3=E-Graph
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
            shuffle(nodes.begin(), nodes.end(), rng);
            // Pass A: single-root destroy + <=3-op MITM + plateau walk
            for (Int root : nodes) {
                if (!defs.count(root)) continue;
                try_destroy_and_rebuild({root});
            }
            arm_pulls[0] += 1.0; arm_gain[0] += double(sz_before > best_defs.size() ? sz_before - best_defs.size() : 0);
        }

        sz_before = best_defs.size();
        if (run_arm[1]) {
            // Pass B: 2-helper / sibling cluster destroy
            vector<Int> cur_nodes;
            for (const auto &kv : defs) cur_nodes.push_back(kv.first);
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
            // Pass B2: C_back Backward-Peel Coupled-Target Cluster LNS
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
                vector<Int> sp;
                for (Int x : cpool) if (sp.size() < 48) sp.push_back(x);
                unordered_map<Int, vector<OpNode>> bhits;
                for (Int mt : {t1, t2}) {
                    for (Int a : sp) {
                        if (mt > a) bhits[mt - a].push_back({'+', mt, mt - a, a});
                        if (mt <= limit - a) bhits[mt + a].push_back({'-', mt, mt + a, a});
                        if (a > 1 && mt % a == 0) bhits[mt / a].push_back({'*', mt, mt / a, a});
                        if (a > 0 && mt <= limit / a) bhits[mt * a].push_back({'/', mt, mt * a, a});
                    }
                }
                for (const auto &bh : bhits) {
                    if (bh.second.size() >= 2 && cpool.count(bh.first) && bh.second.size() < cback.size()) {
                        auto bak = defs;
                        for (Int r : cback) defs.erase(r);
                        for (const auto &opn : bh.second) defs[opn.v] = opn;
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
            arm_pulls[2] += 1.0; arm_gain[2] += double(sz_before > best_defs.size() ? sz_before - best_defs.size() : 0);
        }

        sz_before = best_defs.size();
        if (run_arm[3]) {
        // Pass C: E-Graph distributive factoring (x*c1 +/- x*c2) + difference of squares (a^2 - b^2)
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
        // Difference of squares: tv = sq1 - sq2 where sq1 = a*a, sq2 = b*b -> (a+b)*(a-b)
        vector<pair<Int, pair<Int, Int>>> sq_nodes;
        for (const auto &kv : defs) {
            if (kv.second.op == '*' && kv.second.a == kv.second.b) sq_nodes.push_back({kv.first, {kv.second.a, kv.second.b}});
        }
        if (sq_nodes.size() >= 2) {
            for (const auto &kv : defs) {
                if (kv.second.op != '-') continue;
                Int sq1 = kv.second.a, sq2 = kv.second.b, tv = kv.first;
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
            cout << "\\n" << flush;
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
                        for (Int a : vals) {
                            int ra = v2r[a];
                            int tmp = -1;
                            for (int sr : scratch) if (sr != dst && sr != ra && !keep[sr]) { tmp = sr; break; }
                            if (tmp < 0) continue;
                            if (tv > a && one.count(tv - a)) { auto o = one[tv - a]; ans.push_back({o.op, tmp, o.a, o.b}); ans.push_back({'+', dst, tmp, ra}); ok_ans = true; break; }
                            if (a > tv && one.count(a - tv)) { auto o = one[a - tv]; ans.push_back({o.op, tmp, o.a, o.b}); ans.push_back({'-', dst, ra, tmp}); ok_ans = true; break; }
                            if (a > 1 && tv % a == 0 && one.count(tv / a)) { auto o = one[tv / a]; ans.push_back({o.op, tmp, o.a, o.b}); ans.push_back({'*', dst, tmp, ra}); ok_ans = true; break; }
                            if (tv > 0 && a > tv && a % tv == 0 && one.count(a / tv)) { auto o = one[a / tv]; ans.push_back({o.op, tmp, o.a, o.b}); ans.push_back({'/', dst, ra, tmp}); ok_ans = true; break; }
                        }
                    }
                }
            }
            if (!ok_ans) cout << "-1\\n" << flush;
            else {
                cout << ans.size();
                for (const auto &ins : ans) cout << " " << ins.op << " " << ins.a << " " << ins.b << " " << ins.v;
                cout << "\\n" << flush;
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
                for (Int h : d1) {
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
            for (const auto &e : sub_edges) cout << " " << e.op << " " << e.a << " " << e.b << " " << e.v;
            cout << "\\n" << flush;
        } else if (cmd == "PING") {
            cout << "PONG\\n" << flush;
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
                cout << "\\n" << flush;
            } catch (...) {
                cout << "0\\n" << flush;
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
                cout << "\\n" << flush;
            } catch (...) {
                cout << "0\\n" << flush;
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
            cout << "\\n" << flush;
        }
    }
    return 0;
}
'''

CPP_BIN_PATH: Optional[Path] = None
if HAS_GPP:
    cpp_file = WORK_ROOT / "santa_core.cpp"
    bin_file = WORK_ROOT / "santa_core"
    cpp_file.write_text(CPP_SOURCE, encoding="utf-8")
    res = subprocess.run(
        ["g++", "-std=c++17", "-O3", str(cpp_file), "-o", str(bin_file)],
        capture_output=True, text=True
    )
    if res.returncode == 0:
        CPP_BIN_PATH = bin_file
        LOGGER.log("BUILD", "INFO", f"Compiled C++17 native engine (SOLVE_FULL + BEAM_TOPK + LS) -> {bin_file}")
    else:
        LOGGER.log("BUILD", "WARN", f"g++ compile failed, using Python fallback: {res.stderr[:250]}")
else:
    LOGGER.log("BUILD", "WARN", "g++ not found locally; using Python parity fallback (C++17 runs automatically on Kaggle).")
"""),

    # ------------------------------------------------------------------
    # CELL 5: Optional GPU Bridge (CUDA / PyTorch)
    # ------------------------------------------------------------------
    code_cell("""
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
"""),

    # ------------------------------------------------------------------
    # CELL 6: Shared Compiler + Stage 0 (5-Lineage From-Scratch Portfolio)
    # ------------------------------------------------------------------
    code_cell("""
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

    def pick_evict_reg(cur_idx: int, forbidden_regs: Set[int]) -> Optional[int]:
        best_score = (-1, -1)
        best_rv = None
        for rv, ridx in regs.items():
            if ridx in forbidden_regs:
                continue
            nu = next_use(rv, cur_idx)
            if rv in sset and nu < 10**9:
                continue  # Never evict a start value that still has future uses
            score = (1 if nu == 10**9 else 0, nu)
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
            if op_v in regs and next_use(op_v, idx + 1) == 10**9:
                if op_v not in sset or next_use(op_v, idx + 1) == 10**9:
                    free_regs.append(regs.pop(op_v))

    ok, _ = CalculatorVM.validate(puzzle, prog, check_reverse=True)
    return prog if ok else None


def compile_dag_belady(puzzle: Puzzle, defs: Dict[int, Tuple[str, int, int]]) -> Optional[List[List[Any]]]:
    sset = set(puzzle.starts)
    unmet = [t for t in puzzle.unmet_targets if t in defs]
    if not unmet:
        return [] if not puzzle.unmet_targets else None

    # Sethi-Ullman weights (heaviest subtree first reduces peak register pressure)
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
                return None  # Cycle guard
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
        make_order(sorted(unmet), False),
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
        # E-graph distributive rewrite: x*c1 +/- x*c2 -> x*(c1 +/- c2)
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
                            # Prune & compile (compile_dag_belady has cycle guard)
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
        for a in known:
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


def build_opt_bank(starts: Tuple[int, ...], limit: int, max_val: int = 2048, max_depth: int = 4) -> Tuple[Dict[int, int], Dict[int, Tuple[str, int, int]]]:
    # Multi-source 0-1 BFS for exact marginal cost & recipes of small integers [1..max_val].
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
    # B2: Continued-fraction relation mining (k_b*T_a - k_a*T_b small) without overflowing limit.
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
            # CF convergents of tb / ta with denominators <= 64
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
                        # Residual without multiplying k2*tb > limit: |h2*ta - k2*tb| == |r_step|
                        rem = abs(ta - k2 * m_est) + abs(tb - h2 * m_est)
                        if rem < (m_est >> 4):
                            hub_scores[m_est] += 2
                h0, h1, k0, k1 = h1, h2, k1, k2
                a, b = b, r
    sset = set(puzzle.starts)
    return [h for h, _ in hub_scores.most_common(max_hubs) if 1 < h <= puzzle.limit and h not in sset]


def solve_joint_reverse_mitm(puzzle: Puzzle, max_witnesses: int = 4) -> Optional[List[List[Any]]]:
    # Breakthrough 1: Non-monotonic joint target backward meet-in-the-middle.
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
        # NAF fallback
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

    # Expand 1-step & limited 2-step non-monotonic reverse frontier per target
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
        return (-cnt, h_cost + aux_cost)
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

    # Complete any remaining unmet targets via quotient/NAF over discovered witnesses
    rem = [t for t in unmet if t not in known]
    if rem:
        for t in sorted(rem):
            if t in known:
                continue
            # Check 1-op from known
            built = False
            for a in list(known):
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
    # Greedy-Intersections Joint NAF-Matrix CSE (arXiv:2512.13365 adaptation)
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

    # Represent each unmet target as signed sum of positive terms: list of (sign, val)
    exprs: Dict[int, List[Tuple[int, int]]] = {}
    for t in unmet:
        if t in known: continue
        terms = to_naf_terms(t)
        if any((1 << e) not in known for e, _ in terms):
            terms = [(i, 1) for i in range(t.bit_length() - 1, -1, -1) if (t >> i) & 1]
        exprs[t] = [(sgn, 1 << e) for e, sgn in terms]

    # Iteratively extract most frequent legal 2-term sub-sum across all targets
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
        for (s1, v1, s2, v2), cnt in pair_cnt.most_common(12):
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

    # Materialize remaining sums per target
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
    # Phase 3: Joint Radix-2^W Prefix-Trie sharing upper-limb nodes across all targets.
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

    # Build prefix trie across all unmet targets in signed radix B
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

    pair_subs: List[Tuple[int, int, int, int, int, int]] = []  # (s1, v1, s2, v2, out_sgn, nv)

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

    # Pre-seed GCD + CF hubs + smooth bases + extra_seeds
    hub_scores: Counter = Counter()
    unmet = list(puzzle.unmet_targets)
    for i in range(len(unmet)):
        for j in range(i + 1, len(unmet)):
            g = math.gcd(unmet[i], unmet[j])
            if 1024 < g <= puzzle.limit: hub_scores[g] += 1
    for h, _ in hub_scores.most_common(4):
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

    # Batch (q, r) pre-seeding: collect frequent NAF sub-pairs across unmet quotients/remainders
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
        for ((s1, v1), (s2, v2)), cnt in qr_pair_cnt.most_common(4):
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

    # Cheapest-first quotient/div/delta realization
    rem_targets = set(unmet) - known
    anchor_pool = list(known)
    while rem_targets:
        best_choice = None
        for t in rem_targets:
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


def solve_python_dict_beam(puzzle: Puzzle, width: int = 4, extra_seeds: Optional[List[int]] = None) -> Optional[List[List[Any]]]:
    \"\"\"Python parity of C++ Dictionary (depth 0/1) + Shifted/Quotient Backward Beam.\"\"\"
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

    def build_dict(done_list: List[int]) -> Tuple[Dict[int, Tuple[int, str, int, int]], List[int]]:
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

        # Backward beam: chain is a list of forward-ordered op-groups from target down to terminal v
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
                # Shifted & quotient jumps over all leaves + cost-1 atoms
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
            nxt_cands.sort(key=lambda x: x[0])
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
        return subprocess.Popen([str(self.bin_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def query(self, proc: subprocess.Popen, req_line: str) -> Tuple[Optional[str], subprocess.Popen]:
        res_box: List[Optional[str]] = [None]
        err_box: List[Optional[Exception]] = [None]
        def _rw():
            try:
                proc.stdin.write(req_line if req_line.endswith("\\n") else req_line + "\\n")
                proc.stdin.flush()
                res_box[0] = proc.stdout.readline()
            except Exception as ex:
                err_box[0] = ex
        th = threading.Thread(target=_rw, daemon=True)
        th.start()
        th.join(timeout=self.call_timeout)
        if th.is_alive() or err_box[0] is not None or not res_box[0]:
            try: proc.kill()
            except Exception: pass
            try: proc.wait(timeout=1.0)
            except Exception: pass
            proc = self._spawn()
            return None, proc
        return res_box[0].strip(), proc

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
            proc.stdin.write(req_line if req_line.endswith("\\n") else req_line + "\\n")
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
            return None, subprocess.Popen([str(CPP_BIN_PATH)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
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


def run_cpp_solve_full(puzzle: Puzzle, proc: subprocess.Popen, width: int, luby: int = 48, order_mode: str = "asc", extra_seeds: Optional[List[int]] = None) -> Optional[List[List[Any]]]:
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
        return None
    resp = line_out.split()
    k = int(resp[0])
    if k <= 0: return None
    prog = []
    idx = 1
    for _ in range(k):
        prog.append([resp[idx], int(resp[idx+1]), int(resp[idx+2]), int(resp[idx+3])])
        idx += 4
    ok, _ = CalculatorVM.validate(puzzle, prog, check_reverse=True)
    return prog if ok else None


def run_cpp_beam_topk(puzzle: Puzzle, proc: subprocess.Popen, width: int, top_k: int, extra_seeds: Optional[List[int]] = None) -> List[Dict[int, Tuple[str, int, int]]]:
    seeds = extra_seeds or []
    req = f"BEAM_TOPK {puzzle.limit} {puzzle.registers} {width} {top_k} {len(puzzle.starts)} {len(puzzle.targets)} {len(seeds)} "
    req += " ".join(map(str, list(puzzle.starts) + list(puzzle.targets) + seeds))
    line_out, proc = _cpp_query(proc, req)
    if not line_out:
        return []
    resp = line_out.split()
    n_chains = int(resp[0])
    if n_chains <= 0: return []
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
    return dags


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

CKPT_DIR = WORK_ROOT / "checkpoints"
CKPT_DIR.mkdir(parents=True, exist_ok=True)


def save_checkpoint(stage_name: str, champs: Dict[str, List[List[Any]]]):
    tmp = CKPT_DIR / f"ckpt_{stage_name}.json.tmp"
    dst = CKPT_DIR / f"ckpt_{stage_name}.json"
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(champs, f, separators=(",", ":"))
    os.replace(tmp, dst)

# ==============================================================================
# STAGE 0: Multi-Lineage From-Scratch Generation (ALWAYS ON)
# ==============================================================================
CHAMPS: Dict[str, List[List[Any]]] = {}
TRACE_POOL: Dict[str, List[Dict[int, Tuple[str, int, int]]]] = defaultdict(list)
STAGE_HISTORY: List[Dict[str, Any]] = []

t0_s0 = time.time()
cpp_pool = CppWorkerPool(CPP_BIN_PATH, n_workers=CONFIG["workers"], call_timeout=45.0) if CPP_BIN_PATH else None


def _solve_stage0_one(pid: str):
    puz = PUZZLES[pid]
    cands: List[List[List[Any]]] = []
    local_traces: List[Dict[int, Tuple[str, int, int]]] = []
    for om, se in [("asc", 20), ("desc", 16)]:
        p = solve_naf_lineage(puz, order_mode=om, split_exp=se)
        if p is not None: cands.append(p)
    for w in (5, 6, 7, 8):
        pw = solve_windowed_horner(puz, W=w)
        if pw is not None: cands.append(pw)
        pt = solve_joint_radix_trie(puz, W=w)
        if pt is not None: cands.append(pt)
    pgi = solve_greedy_intersections_naf(puz)
    if pgi is not None: cands.append(pgi)
    pbc = solve_bos_coster(puz)
    if pbc is not None: cands.append(pbc)
    cf_seeds = mine_cf_hubs(puz, max_hubs=6)

    proc = cpp_pool.acquire() if cpp_pool else None
    try:
        if proc is not None:
            mitm_seeds, mitm_dag, proc = run_cpp_joint_mitm(puz, proc)
            cf_seeds = list(dict.fromkeys(mitm_seeds + cf_seeds))[:10]
            if mitm_dag:
                local_traces.append(mitm_dag)
        for se in (12, 16, 20):
            pq = solve_quotient_smooth_dag(puz, split_exp=se, extra_seeds=cf_seeds)
            if pq is not None: cands.append(pq)
        pmitm = solve_joint_reverse_mitm(puz)
        if pmitm is not None: cands.append(pmitm)
        if proc is not None:
            for om in ("asc", "desc", "gcd"):
                pc = run_cpp_solve_full(puz, proc, width=CONFIG["cpp_beam_width"], luby=48, order_mode=om, extra_seeds=cf_seeds)
                if pc is not None: cands.append(pc)
            for d_sub in run_cpp_beam_topk(puz, proc, width=CONFIG["cpp_beam_width"], top_k=CONFIG["cpp_top_k"], extra_seeds=cf_seeds):
                local_traces.append(d_sub)
        else:
            pb_py = solve_python_dict_beam(puz, width=CONFIG["py_beam_width"], extra_seeds=cf_seeds)
            if pb_py is not None: cands.append(pb_py)
    finally:
        if cpp_pool and proc is not None:
            cpp_pool.release(proc)

    polished = [polish_program(puz, c) for c in cands]
    valid_cands = [c for c in polished if c is not None and CalculatorVM.validate(puz, c, check_reverse=True)[0]]
    assert valid_cands, f"No valid baseline for {pid}"
    champ = min(valid_cands, key=len)
    for c in valid_cands:
        local_traces.append(program_to_dag(puz, c))
    return pid, champ, local_traces


with ThreadPoolExecutor(max_workers=CONFIG["workers"]) as ex:
    for idx_p, fut in enumerate(as_completed([ex.submit(_solve_stage0_one, pid) for pid in ORDERED_PIDS])):
        pid, champ, ltraces = fut.result()
        CHAMPS[pid] = champ
        TRACE_POOL[pid].extend(ltraces)
        if (idx_p + 1) % 50 == 0:
            save_checkpoint("stage0", CHAMPS)

save_checkpoint("stage0", CHAMPS)
if cpp_pool is not None:
    cpp_pool.close()

s0_total = sum(len(CHAMPS[pid]) for pid in ORDERED_PIDS)
STAGE_HISTORY.append({"stage": "Stage 0: Multi-Lineage Scratch", "total": s0_total, "saved": 0, "sec": round(time.time() - t0_s0, 2)})
LOGGER.log("STAGE0", "INFO", f"Stage 0 complete: {s0_total:,} ({s0_total/TOTAL_LB:.2f}x LB) in {STAGE_HISTORY[-1]['sec']}s | avg traces/puz={np.mean([len(TRACE_POOL[p]) for p in ORDERED_PIDS]):.1f}")
"""),

    # ------------------------------------------------------------------
    # CELL 7: Stage 1 — Cross-Trace Op-Level HiGHS MILP Union (ALWAYS ON)
    # ------------------------------------------------------------------
    code_cell("""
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

    for _ in range(8):
        A = csc_matrix((vals_sp, (rows, cols)), shape=(r_idx, n_e))
        res = milp(c=c, integrality=integrality, bounds=bounds, constraints=LinearConstraint(A, lbs, ubs), options={"time_limit": time_limit, "disp": False})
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
        has_cyc = any(state.get(v, 0) == 0 and find_cyc(v) for v in list(dag_map.keys()))
        if not has_cyc:
            return compile_dag_belady(puzzle, dag_map)
        cyc_eids = list({eid_map[v] for v in cycle_nodes if v in eid_map})
        for eid in cyc_eids: rows.append(r_idx); cols.append(eid); vals_sp.append(1.0)
        lbs.append(-np.inf); ubs.append(float(len(cyc_eids) - 1)); r_idx += 1
    return None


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
    if cand is not None and len(cand) < len(CHAMPS[pid]):
        s1_saved += len(CHAMPS[pid]) - len(cand); s1_wins += 1; CHAMPS[pid] = cand

s1_total = sum(len(CHAMPS[pid]) for pid in ORDERED_PIDS)
STAGE_HISTORY.append({"stage": "Stage 1: HiGHS MILP Union", "total": s1_total, "saved": s1_saved, "sec": round(time.time() - t0_s1, 2)})
LOGGER.log("STAGE1_MILP", "INFO", f"Stage 1 complete: {s1_total:,} (-{s1_saved} across {s1_wins} puzzles) in {STAGE_HISTORY[-1]['sec']}s")
"""),

    # ------------------------------------------------------------------
    # CELL 8: Stage 2 — C++17 Value-Graph MITM/Cluster LS + Plateau Walk
    # ------------------------------------------------------------------
    code_cell("""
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
            for v in list(cback):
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
        # Joint reverse bridge candidates across missing cluster targets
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
        nodes = list(defs.keys()); rng.shuffle(nodes)
        for root in nodes:
            if time.time() - t_start > time_limit: break
            if root in defs: attempt_destroy([root])
        # C_back coupled-target cluster peel
        su = sorted(t for t in unmet if t in defs)
        for i in range(min(len(su) - 1, 16)):
            if time.time() - t_start > time_limit: break
            attempt_cback_cluster([su[i], su[i + 1]])
        cn = list(defs.keys()); rng.shuffle(cn)
        for i in range(0, min(len(cn) - 1, 30), 2):
            if time.time() - t_start > time_limit: break
            if cn[i] in defs and cn[i + 1] in defs: attempt_destroy([cn[i], cn[i + 1]])

    cp = compile_dag_belady(puzzle, best_defs)
    if cp is not None and len(cp) < len(init_prog):
        return polish_program(puzzle, cp) or cp
    return init_prog


def run_cpp_ls(puzzle: Puzzle, init_prog: List[List[Any]], proc: Optional[subprocess.Popen], sweeps: int, seed: int = 42, time_limit: float = 4.0) -> List[List[Any]]:
    if proc is None:
        return value_graph_ls_python(puzzle, init_prog, sweeps=min(3, sweeps), time_limit=time_limit)
    defs = program_to_dag(puzzle, init_prog)
    req = [f"LS {puzzle.limit} {len(puzzle.starts)} {len(puzzle.targets)} {len(defs)} {sweeps} {seed}"]
    req.extend(map(str, puzzle.starts))
    req.extend(map(str, puzzle.targets))
    for v, (op, a, b) in defs.items():
        req.extend([op, str(a), str(b), str(v)])
    line_out, _ = _cpp_query(proc, " ".join(req))
    if not line_out:
        return value_graph_ls_python(puzzle, init_prog, sweeps=min(3, sweeps), time_limit=time_limit)
    resp = line_out.split()
    if not resp: return init_prog
    nd = int(resp[0]); new_defs: Dict[int, Tuple[str, int, int]] = {}; idx = 1
    for _ in range(nd):
        op, a, b, v = resp[idx], int(resp[idx+1]), int(resp[idx+2]), int(resp[idx+3])
        idx += 4
        new_defs[v] = (op, a, b)
    cp = compile_dag_belady(puzzle, new_defs)
    return cp if (cp is not None and len(cp) < len(init_prog)) else init_prog


# --- POSITIVE CONTROL 3: Value-Graph LS compresses redundant planted DAG ---
pc3_puz = Puzzle("pc_ls", (5,), (5 * 6 + 1, 5 * 6 + 2), 10**6, 48, (31, 32), 2, "Tiny", 10.0)
# Bloated 9-op program computing 31 and 32 separately
pc3_bloated = [
    ["/", 0, 0, 1], ["+", 1, 1, 2], ["+", 2, 2, 3], ["+", 3, 3, 4], ["+", 4, 4, 5],
    ["+", 5, 5, 6], ["-", 6, 1, 7], ["+", 6, 0, 8], ["-", 8, 5, 9], ["+", 9, 5, 10],
]
# Wait: build exact valid 7-op bloated program for 31 and 32 from start=5:
# 1=5/5 (1), 2=1+1, 4=2+2, 8=4+4, 16=8+8, 32=16+16 (6 ops), 31=32-1 (7 ops) — let's plant a 9-op bloated version with redundant 31 path:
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
pc3_proc = subprocess.Popen([str(CPP_BIN_PATH)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) if CPP_BIN_PATH else None
pc3_opt = run_cpp_ls(pc3_puz, pc3_bloated, pc3_proc, sweeps=4, seed=42, time_limit=2.0)
if pc3_proc is not None: pc3_proc.terminate(); pc3_proc.wait()
assert len(pc3_opt) <= 7 and CalculatorVM.validate(pc3_puz, pc3_opt, check_reverse=True)[0], f"Positive Control 3 failed: len={len(pc3_opt)}"
LOGGER.log("POS_CTRL", "INFO", f"PC3 PASS: LS compressed planted 10-op DAG to {len(pc3_opt)} ops (threshold <= 7)")

t0_s2 = time.time()
s2_saved, s2_wins = 0, 0
ranked_pids = sorted(ORDERED_PIDS, key=lambda pid: len(CHAMPS[pid]) - PUZZLES[pid].lower_bound, reverse=True)
per_puz_budget = max(0.5, CONFIG["budget_stage2_ls_s"] / max(1, len(ranked_pids)))
cpp_pool2 = CppWorkerPool(CPP_BIN_PATH, n_workers=CONFIG["workers"], call_timeout=45.0) if CPP_BIN_PATH else None


def _run_stage2_one(pid: str):
    if time.time() - t0_s2 > CONFIG["budget_stage2_ls_s"]:
        return pid, None
    puz = PUZZLES[pid]
    proc = cpp_pool2.acquire() if cpp_pool2 else None
    try:
        cand = run_cpp_ls(puz, CHAMPS[pid], proc, sweeps=CONFIG["ls_sweeps"], seed=CONFIG["random_seed"], time_limit=per_puz_budget)
        return pid, cand
    finally:
        if cpp_pool2 and proc is not None:
            cpp_pool2.release(proc)


with ThreadPoolExecutor(max_workers=CONFIG["workers"]) as ex:
    for fut in as_completed([ex.submit(_run_stage2_one, pid) for pid in ranked_pids]):
        pid, cand = fut.result()
        if cand is None:
            continue
        TRACE_POOL[pid].append(program_to_dag(PUZZLES[pid], cand))
        if len(cand) < len(CHAMPS[pid]):
            s2_saved += len(CHAMPS[pid]) - len(cand); s2_wins += 1; CHAMPS[pid] = cand

if cpp_pool2 is not None:
    cpp_pool2.close()
save_checkpoint("stage2", CHAMPS)

s2_total = sum(len(CHAMPS[pid]) for pid in ORDERED_PIDS)
STAGE_HISTORY.append({"stage": "Stage 2: Value-Graph MITM LS", "total": s2_total, "saved": s2_saved, "sec": round(time.time() - t0_s2, 2)})
LOGGER.log("STAGE2_LS", "INFO", f"Stage 2 complete: {s2_total:,} (-{s2_saved} across {s2_wins} puzzles) in {STAGE_HISTORY[-1]['sec']}s")
"""),

    # ------------------------------------------------------------------
    # CELL 9: Stage 3 — Scaffold Mining + Deep Beam + Final HiGHS MILP + Polish
    # ------------------------------------------------------------------
    code_cell("""
def mine_shared_scaffold(puzzle: Puzzle, program: List[List[Any]], max_seeds: int = 10) -> List[int]:
    dag = program_to_dag(puzzle, program)
    sset = set(puzzle.starts)
    unmet = set(puzzle.unmet_targets)
    deg: Counter = Counter()
    for _, (_, a, b) in dag.items():
        if a > 1 and a not in sset and a not in unmet: deg[a] += 1
        if b > 1 and b != a and b not in sset and b not in unmet: deg[b] += 1
    seeds = [v for v, c in deg.most_common(max_seeds) if c >= 2]
    if len(seeds) < max_seeds:
        su = sorted(unmet)
        extra: Counter = Counter()
        for i in range(len(su)):
            for j in range(i + 1, min(len(su), i + 6)):
                diff = abs(su[j] - su[i]); g = math.gcd(su[j], su[i])
                if 2 <= diff <= puzzle.limit and diff not in sset and diff not in unmet: extra[diff] += 1
                if 2 <= g <= puzzle.limit and g not in sset and g not in unmet: extra[g] += 1
        for v, _ in extra.most_common(max_seeds - len(seeds)):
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
                          reg_in: List[Optional[int]], live_out: Dict[int, int], slice_targets: Set[int]) -> Optional[List[List[Any]]]:
    if proc is None:
        return None
    defs_in = [(r, v) for r, v in enumerate(reg_in) if v is not None]
    lo_items = list(live_out.items())
    st_items = list(slice_targets)
    parts = [f"SOUPER_WIN {limit} {nreg} {w} {len(defs_in)} {len(lo_items)} {len(st_items)}"]
    for r, v in defs_in: parts.extend([str(r), str(v)])
    for r, v in lo_items: parts.extend([str(r), str(v)])
    for v in st_items: parts.append(str(v))
    line_out, _ = _cpp_query(proc, " ".join(parts))
    if not line_out:
        return None
    toks = line_out.split()
    m = int(toks[0])
    if m < 0: return None
    out = []
    idx = 1
    for _ in range(m):
        out.append([toks[idx], int(toks[idx + 1]), int(toks[idx + 2]), int(toks[idx + 3])])
        idx += 4
    return out


def run_cpp_souper_prog(puzzle: Puzzle, init_prog: List[List[Any]], proc: Optional[subprocess.Popen]) -> List[List[Any]]:
    if proc is None:
        return init_prog
    parts = [f"SOUPER_PROG {puzzle.limit} {puzzle.registers} {len(puzzle.starts)} {len(puzzle.targets)} {len(init_prog)}"]
    parts.extend(map(str, puzzle.starts))
    parts.extend(map(str, puzzle.targets))
    for op, i, j, d in init_prog:
        parts.extend([op, str(i), str(j), str(d)])
    line_out, _ = _cpp_query(proc, " ".join(parts))
    if not line_out:
        return init_prog
    toks = line_out.split()
    m = int(toks[0])
    if m <= 0 or m >= len(init_prog):
        return init_prog
    cand = []
    idx = 1
    for _ in range(m):
        cand.append([toks[idx], int(toks[idx + 1]), int(toks[idx + 2]), int(toks[idx + 3])])
        idx += 4
    return cand if CalculatorVM.validate(puzzle, cand)[0] else init_prog


def optimize_program_window_stoke(puzzle: Puzzle, init_prog: List[List[Any]], time_limit: float = 1.2, seed: int = 42,
                                  proc: Optional[subprocess.Popen] = None) -> List[List[Any]]:
    # Fast single-IPC C++17 SOUPER_PROG pass when g++ is active
    best = run_cpp_souper_prog(puzzle, init_prog, proc) if proc is not None else [list(x) for x in init_prog]
    if proc is not None:
        return best
    # Python parity fallback
    t_end = time.time() + time_limit
    rng = random.Random(seed)
    starts, targets, limit, nreg = puzzle.starts, puzzle.targets, puzzle.limit, puzzle.registers
    tset = set(targets)
    changed = True
    while changed and time.time() < t_end:
        changed = False
        for w in (3, 4, 5, 6, 8):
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
                rep = run_cpp_souper_window(proc, limit, nreg, w, reg_in, live_out, slice_targets)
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
                            for a, ral in val_to_regs.items():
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
    return best


t0_s3 = time.time()
s3_saved, s3_wins = 0, 0
cpp_pool3 = CppWorkerPool(CPP_BIN_PATH, n_workers=CONFIG["workers"], call_timeout=45.0) if CPP_BIN_PATH else None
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
                pb = run_cpp_solve_full(puz, proc, width=CONFIG["cpp_beam_width_deep"], luby=64, order_mode=om, extra_seeds=seeds)
                if pb is not None:
                    new_traces.append(program_to_dag(puz, pb))
                    if len(pb) < len(best_p): best_p = pb
            for d_sub in run_cpp_beam_topk(puz, proc, width=CONFIG["cpp_beam_width_deep"], top_k=CONFIG["cpp_top_k"], extra_seeds=seeds):
                new_traces.append(d_sub)
        else:
            pb_py = solve_python_dict_beam(puz, width=CONFIG["py_beam_width"] + 2, extra_seeds=seeds)
            if pb_py is not None:
                new_traces.append(program_to_dag(puz, pb_py))
                if len(pb_py) < len(best_p): best_p = pb_py
        cand_m = solve_milp_union(puz, TRACE_POOL[pid] + new_traces, time_limit=CONFIG["milp_time_limit_s"])
        if cand_m is not None:
            cand_m = run_cpp_ls(puz, cand_m, proc, sweeps=4, seed=CONFIG["random_seed"] + 7, time_limit=min(2.0, per_puz_s3))
            if len(cand_m) < len(best_p): best_p = cand_m
        best_p = optimize_program_window_stoke(puz, best_p, time_limit=min(1.2, per_puz_s3), seed=CONFIG["random_seed"], proc=proc)
    finally:
        if cpp_pool3 and proc is not None:
            cpp_pool3.release(proc)
    return pid, best_p, new_traces


with ThreadPoolExecutor(max_workers=CONFIG["workers"]) as ex:
    for fut in as_completed([ex.submit(_run_stage3_one, pid) for pid in ranked_pids]):
        pid, cand_p, ntr = fut.result()
        TRACE_POOL[pid].extend(ntr)
        if cand_p is not None and len(cand_p) < len(CHAMPS[pid]):
            s3_saved += len(CHAMPS[pid]) - len(cand_p); s3_wins += 1; CHAMPS[pid] = cand_p

if cpp_pool3 is not None:
    cpp_pool3.close()
save_checkpoint("stage3", CHAMPS)

s3_total = sum(len(CHAMPS[pid]) for pid in ORDERED_PIDS)
STAGE_HISTORY.append({"stage": "Stage 3: Scaffold + Deep Beam + MILP", "total": s3_total, "saved": s3_saved, "sec": round(time.time() - t0_s3, 2)})
LOGGER.log("STAGE3_FINAL", "INFO", f"Stage 3 complete: {s3_total:,} (-{s3_saved} across {s3_wins} puzzles) in {STAGE_HISTORY[-1]['sec']}s")
"""),

    # ------------------------------------------------------------------
    # CELL 10: Final Monotonic Validation & Strict VM Replay
    # ------------------------------------------------------------------
    code_cell("""
for pid in ORDERED_PIDS:
    ok, msg = CalculatorVM.validate(PUZZLES[pid], CHAMPS[pid], check_reverse=True)
    assert ok, f"Final check failed on {pid}: {msg}"
LOGGER.log("VERIFY", "INFO", f"All {len(ORDERED_PIDS)}/{len(ORDERED_PIDS)} programs passed forward+reverse VM check.")
"""),

    # ------------------------------------------------------------------
    # CELL 11: Executive HTML KPI Dashboard + Stage & Family Audit
    # ------------------------------------------------------------------
    code_cell("""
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

html = f\"\"\"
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
\"\"\"
display(HTML(html))
print("\\n=== STAGE-BY-STAGE PROGRESSION ===")
print(pd.DataFrame(STAGE_HISTORY).to_string(index=False))
print("\\n=== FAMILY BREAKDOWN ===")
print(df_metrics.groupby("family").agg(puzzles=("id","count"), total_steps=("length","sum"), mean_steps=("length","mean"), mean_bps=("bits_per_step","mean"), mean_peak_reg=("peak_live_regs","mean")).round(2).to_string())
warns = [e for e in LOGGER.events if e["level"] in ("WARN", "ERROR")]
print(f"\\n=== DIAGNOSTIC ALERTS ({len(warns)}) ===")
for w in warns[:20]: print(f"  [{w['stage']}] {w['level']}: {w['msg']}")
"""),

    # ------------------------------------------------------------------
    # CELL 12: Chart 1 — Distribution, ECDF & Stage Waterfall
    # ------------------------------------------------------------------
    code_cell("""
fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18, 4.5))
ax1.hist(df_metrics["length"], bins=min(30, len(df_metrics)), color="#1d4ed8", edgecolor="white", alpha=0.82)
ax1.axvline(med_len, color="#dc2626", ls="--", lw=1.8, label=f"Median: {med_len:.1f}")
ax1.axvline(mean_len, color="#f59e0b", ls="-", lw=1.8, label=f"Mean: {mean_len:.1f}")
ax1.set_title("Program Length Distribution", fontweight="bold"); ax1.set_xlabel("Instructions"); ax1.set_ylabel("Puzzles"); ax1.legend()

sl = np.sort(df_metrics["length"]); cdf = np.arange(1, len(sl) + 1) / len(sl)
ax2.plot(sl, cdf, color="#0f172a", lw=2.2); ax2.fill_between(sl, cdf, color="#3b82f6", alpha=0.22)
ax2.set_title("Empirical CDF (ECDF)", fontweight="bold"); ax2.set_xlabel("Instructions"); ax2.set_ylabel("Cumulative Fraction"); ax2.grid(True, ls="--", alpha=0.5)

st_df = pd.DataFrame(STAGE_HISTORY)
ax3.bar(range(len(st_df)), st_df["total"], color="#0d9488", edgecolor="white")
ax3.set_xticks(range(len(st_df))); ax3.set_xticklabels([s.split(":")[0] for s in st_df["stage"]], rotation=15)
ax3.set_title("Total Instructions by Stage", fontweight="bold"); ax3.set_ylabel("Total Instructions")
for i, v in enumerate(st_df["total"]): ax3.text(i, v, f"{v:,}", ha="center", va="bottom", fontsize=8.5)

plt.tight_layout(); plt.savefig(CHART_DIR / "chart1_dist_ecdf_stages.png", bbox_inches="tight"); plt.show()
"""),

    # ------------------------------------------------------------------
    # CELL 13: Chart 2 — Complexity Scaling & Operator Mix
    # ------------------------------------------------------------------
    code_cell("""
fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18, 4.5))
t_grp = df_metrics.groupby("n_targets")["length"].mean().reset_index()
ax1.bar(t_grp["n_targets"].astype(str), t_grp["length"], color="#4f46e5", edgecolor="white")
ax1.set_title("Mean Instructions vs # Targets", fontweight="bold"); ax1.set_xlabel("Targets"); ax1.set_ylabel("Mean Instructions")

ax2.scatter(df_metrics["log10_limit"], df_metrics["length"], alpha=0.65, color="#0d9488")
ax2.set_title("Instructions vs log10(value_limit)", fontweight="bold"); ax2.set_xlabel("log10(value_limit)"); ax2.set_ylabel("Instructions")

op_vals = [df_metrics["ops_mul"].sum(), df_metrics["ops_add"].sum(), df_metrics["ops_sub"].sum(), df_metrics["ops_div"].sum()]
ax3.pie(op_vals, labels=["Mul (*)", "Add (+)", "Sub (-)", "Div (/)"], autopct="%1.1f%%", colors=["#ef4444", "#3b82f6", "#10b981", "#f59e0b"], wedgeprops={"width": 0.45, "edgecolor": "white"})
ax3.set_title("Global Operator Mix", fontweight="bold")

plt.tight_layout(); plt.savefig(CHART_DIR / "chart2_scaling_ops.png", bbox_inches="tight"); plt.show()
"""),

    # ------------------------------------------------------------------
    # CELL 14: Chart 3 — 48-Register Wall & DAG-vs-Length
    # ------------------------------------------------------------------
    code_cell("""
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 4.5))
ax1.hist(df_metrics["peak_live_regs"], bins=range(0, 50), color="#1e293b", edgecolor="white", alpha=0.85)
ax1.axvline(48, color="#dc2626", ls="--", lw=2, label="48-Reg Ceiling")
ax1.axvline(mean_peak, color="#f59e0b", ls="-", lw=2, label=f"Mean: {mean_peak:.1f}")
ax1.set_title("Peak Live Register Occupancy", fontweight="bold"); ax1.set_xlabel("Peak Live Registers"); ax1.set_ylabel("Puzzles"); ax1.legend()

sc = ax2.scatter(df_metrics["unique_dag_nodes"], df_metrics["length"], c=df_metrics["recompute_tax"], cmap="magma_r", alpha=0.8)
lim_m = max(df_metrics["unique_dag_nodes"].max(), df_metrics["length"].max()) + 5
ax2.plot([0, lim_m], [0, lim_m], color="#2563eb", ls="--", label="Zero-Spill Frontier")
plt.colorbar(sc, ax=ax2, label="Recompute Tax")
ax2.set_title("Length vs Unique Live DAG Nodes", fontweight="bold"); ax2.set_xlabel("Unique Live DAG Nodes"); ax2.set_ylabel("Executed Instructions"); ax2.legend()

plt.tight_layout(); plt.savefig(CHART_DIR / "chart3_register_wall.png", bbox_inches="tight"); plt.show()
"""),

    # ------------------------------------------------------------------
    # CELL 15: Opportunity Tables
    # ------------------------------------------------------------------
    code_cell("""
cols = ["id", "family", "length", "unique_dag_nodes", "recompute_tax", "n_targets", "peak_live_regs", "bits_per_step", "ops_mul", "ops_add", "ops_sub", "ops_div"]
print("TOP HARDEST PUZZLES:")
print(df_metrics.nlargest(min(15, len(df_metrics)), "length")[cols].round(2).to_string(index=False))
print("\\nTOP LOWEST EFFICIENCY PUZZLES (Lowest bits_per_step):")
print(df_metrics.nsmallest(min(15, len(df_metrics)), "bits_per_step")[cols].round(2).to_string(index=False))
"""),

    # ------------------------------------------------------------------
    # CELL 16: Certified Submission Export & Double Integrity Check
    # ------------------------------------------------------------------
    code_cell("""
out_csv = WORK_ROOT / "submission.csv"
max_bytes = 0
with out_csv.open("w", encoding="utf-8", newline="") as f:
    w = csv.writer(f); w.writerow(["id", "program"])
    for pid in ORDERED_PIDS:
        cell = json.dumps(CHAMPS[pid], separators=(",", ":"))
        cb = len(cell.encode("utf-8"))
        assert cb <= CalculatorVM.MAX_CELL_BYTES
        max_bytes = max(max_bytes, cb)
        w.writerow([pid, cell])

with out_csv.open("r", encoding="utf-8", newline="") as f:
    r = csv.reader(f); assert next(r) == ["id", "program"]
    re_rows = list(r); assert len(re_rows) == len(ORDERED_PIDS)
    re_total = 0
    for pid, cell in re_rows:
        prog = json.loads(cell)
        ok, msg = CalculatorVM.validate(PUZZLES[pid], prog, check_reverse=True)
        assert ok, f"Verification failed on {pid}: {msg}"
        re_total += len(prog)

assert re_total == total_instructions
(WORK_ROOT / "run_summary.json").write_text(json.dumps({
    "run_mode": RUN_MODE, "puzzles": len(re_rows), "total_instructions": re_total,
    "total_lb": TOTAL_LB, "ratio_to_lb": round(re_total / TOTAL_LB, 4),
    "max_cell_bytes": max_bytes, "stages": STAGE_HISTORY,
}, indent=2), encoding="utf-8")

LOGGER.log("EXPORT", "INFO", f"CERTIFIED {out_csv} | {len(re_rows)}/{len(ORDERED_PIDS)} puzzles | {re_total:,} instructions | max_cell={max_bytes} B")
"""),
]

nb = {
    "cells": CELLS,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.13.0"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}

OUT_NB.parent.mkdir(parents=True, exist_ok=True)
OUT_NB.write_text(json.dumps(nb, indent=2), encoding="utf-8")
print(f"Wrote {len(CELLS)}-cell 100% from-scratch notebook to {OUT_NB}")
