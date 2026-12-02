---
jupyter:
  kaggle:
    accelerator: none
    dataSources:
    - sourceId: 177055
      sourceType: competition
    isGpuEnabled: false
    isInternetEnabled: true
    language: python
    sourceType: notebook
  kernelspec:
    display_name: Python 3
    language: python
    name: python3
  language_info:
    codemirror_mode:
      name: ipython
      version: 3
    file_extension: .py
    mimetype: text/x-python
    name: python
    nbconvert_exporter: python
    pygments_lexer: ipython3
    version: 3.13.18
  nbformat: 4
  nbformat_minor: 5
  papermill:
    default_parameters: {}
    duration: 13670.877011
    end_time: "2026-11-26T15:00:44.662037+00:00"
    environment_variables: {}
    input_path: \_\_notebook\_\_.ipynb
    output_path: \_\_notebook\_\_.ipynb
    parameters: {}
    start_time: "2026-11-26T11:12:53.785026+00:00"
    version: 2.7.0
---

::: {#c98790b1 .cell .markdown papermill="{\"duration\":4.903e-3,\"end_time\":\"2026-11-26T11:12:56.578115+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:56.573212+00:00\",\"status\":\"completed\"}" tags="[]"}
# Santa 2026 --- Two-Engine Solver + **Santa Breakthrough Lab (SBL)** (v3 --- Full Suite + CP-SAT & E-Graph)

Engines **B** and **F** and the VM validator are carried over **verbatim** from `santa2026_two_engine.ipynb`. The SBL research layer (cells headed `SBL-xx`) sits after them and **before** the final save/verify section.

**Engines in SBL (`ARMS`)**

- `wpd` --- Whole-Program DAG Surgery (redefinition, exclusive-subtree merge, hub bypass, subtree regen)
- `cced` --- Cross-Target Common Expression Discovery (GCDs, cofactors, diffs, shared primes, archive intermediates)
- `lns` --- Large Neighborhood Search + Simulated Annealing
- `bas` --- Bidirectional Arithmetic Search (backward inverse-step + factor-split meet-in-the-middle)
- `pee` --- Program Evolution Engine (crossover, structural transplant, diversity selection)
- `riso` --- Register & Instruction Scheduling Optimizer (pressure/critical/fanout/random schedule rescue)
- `cpsat` --- **OR-Tools CP-SAT Subproblem Optimizer** (Abbas & Gustafsson 2023 addition-chain / bounded DAG synthesis on target clusters)
- `egraph` --- **Equality-Saturation E-Graph Optimizer** (bounded algebraic rewrite saturation + minimum-cost DAG extraction)

**Safety contract**

- The champion (target score 348,494) is loaded from `submission_best.csv` / `submission.csv` / `sbl_state/champion/*` and only ever replaced by a **strictly shorter program that the real VM validates**. A write-once `champion_baseline_IMMUTABLE.csv` and timestamped `champion_history/` snapshots are kept; saves are atomic and merge-safe (a subset run cannot erase other puzzles).
- **Every cell execution appends** timestamp, stdout/stderr, errors and experiment rows to `output.md` (append-only, never overwritten). Run the logging cell (SBL-00) first.
- CPU only. Budgets are configurable in `SBL-01` (`SBL_MODE` = `smoke` \| `medium` \| `extended`). Search is checkpointed (`sbl_state/checkpoint.json`) and resumes after a Kaggle interruption.
:::

::: {#ca294a71 .cell .markdown papermill="{\"duration\":3.679e-3,\"end_time\":\"2026-11-26T11:12:56.585818+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:56.582139+00:00\",\"status\":\"completed\"}" tags="[]"}
## SBL-00 · append-only logging to `output.md`
:::

:::: {#69226376 .cell .code execution_count="1" execution="{\"iopub.execute_input\":\"2026-11-26T11:12:56.594909Z\",\"iopub.status.busy\":\"2026-11-26T11:12:56.594646Z\",\"iopub.status.idle\":\"2026-11-26T11:12:56.614535Z\",\"shell.execute_reply\":\"2026-11-26T11:12:56.613472Z\"}" papermill="{\"duration\":2.6916e-2,\"end_time\":\"2026-11-26T11:12:56.61649+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:56.589574+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# ===== SBL-00: append-only logging to output.md (never overwrites) =====
import os, sys, io, time, json, traceback, hashlib, datetime, threading

OUTPUT_MD = os.environ.get("SBL_OUTPUT_MD", "output.md")
SESSION_ID = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
_CELL = {"n": 0, "t0": None, "open": False}
_LOCK = threading.Lock()

def _now(): return datetime.datetime.now().isoformat(timespec="seconds")

def md_append(text):
    """Append-only write (mode 'a'). Never truncates or rewrites output.md."""
    with _LOCK:
        with open(OUTPUT_MD, "a", encoding="utf-8") as f:
            f.write(text)
            if not text.endswith("\n"): f.write("\n")

class _Tee(io.TextIOBase):
    """Forwards to the real stream AND appends every chunk to output.md immediately (crash-safe)."""
    def __init__(self, real, tag): self.real, self.tag = real, tag
    def write(self, s):
        try: self.real.write(s)
        except Exception: pass
        if s and _CELL["open"]:
            try: md_append_raw(s)
            except Exception: pass
        return len(s)
    def flush(self):
        try: self.real.flush()
        except Exception: pass
    def isatty(self): return False
    def __getattr__(self, k): return getattr(self.real, k)

def md_append_raw(s):
    with _LOCK:
        with open(OUTPUT_MD, "a", encoding="utf-8") as f: f.write(s)

def cell_begin(label=""):
    _CELL["n"] += 1; _CELL["t0"] = time.time(); _CELL["open"] = False
    md_append(f"\n\n---\n### Cell run #{_CELL['n']} {label} | session `{SESSION_ID}` | start {_now()}\n```text")
    _CELL["open"] = True

def cell_end(error=None, result=None):
    _CELL["open"] = False
    dt = time.time() - (_CELL["t0"] or time.time())
    tail = "\n```\n"
    if result is not None: tail += f"**Result:** `{str(result)[:500]}`\n"
    if error is not None:
        tail += f"**ERROR:** `{error!r}`\n```text\n" + "".join(traceback.format_exception(type(error), error, error.__traceback__))[-3000:] + "\n```\n"
    tail += f"_end {_now()} | duration {dt:.2f}s_\n"
    md_append_raw(tail)

def install_hooks():
    """Hook IPython so EVERY cell execution is logged (stdout/stderr, timestamps, errors). Idempotent."""
    if not isinstance(sys.stdout, _Tee):
        sys.stdout = _Tee(sys.stdout, "out"); sys.stderr = _Tee(sys.stderr, "err")
    try: ip = get_ipython()
    except NameError: ip = None
    if ip is None: return False
    if getattr(ip, "_sbl_hooked", False): return True
    def pre(info=None):
        src = ""
        try: src = (info.raw_cell or "").strip().splitlines()[0][:80] if info is not None and info.raw_cell else ""
        except Exception: pass
        cell_begin(f"`{src}`")
    def post(result=None):
        err = None; val = None
        try:
            err = result.error_in_exec or result.error_before_exec
            val = result.result
        except Exception: pass
        cell_end(err, val)
    ip.events.register("pre_run_cell", pre); ip.events.register("post_run_cell", post)
    ip._sbl_hooked = True
    return True

def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

if not os.path.exists(OUTPUT_MD):
    md_append(f"# Santa Breakthrough Lab — output.md (append-only log)\nCreated {_now()}\n")
md_append(f"\n\n======== NEW SESSION `{SESSION_ID}` started {_now()} | python {sys.version.split()[0]} ========")
HOOKED = install_hooks()
if HOOKED and not _CELL["open"]: cell_begin("(SBL-00 bootstrap cell)")   # post_run_cell of THIS cell will close it
log(f"Logging to {os.path.abspath(OUTPUT_MD)} | IPython hooks active = {HOOKED}")
```

::: {.output .stream .stdout}
    [11:12:56] Logging to /kaggle/working/output.md | IPython hooks active = True
:::
::::

::: {#e6de0eac .cell .markdown papermill="{\"duration\":3.809e-3,\"end_time\":\"2026-11-26T11:12:56.761459+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:56.75765+00:00\",\"status\":\"completed\"}" tags="[]"}
# Santa 2026 --- Two-Engine Solver v2

**Engine F (new) --- shared-structure planner.** For each target it picks the cheapest recipe given everything already built:
multiply by a known divisor, divide a known multiple, **delta from the nearest known value** (cluster anchors), split into
**factor pairs** (shared factors), or a power-of-2 / NAF build. Targets are built cheapest-first so intermediates are reused.
The plan is a value-keyed DAG; a linear-scan **register allocator** then maps it onto the 48 registers (no fixed power bank).
Variants run: `dyn` (cheapest-first), `bank` (pre-build primes shared by 2+ targets), `asc`, `desc`.

**Engine B --- your champion, unchanged,** as the safety net. Shortest validated program per puzzle wins.
:::

:::: {#783bd5ff .cell .code execution_count="2" execution="{\"iopub.execute_input\":\"2026-11-26T11:12:56.770698Z\",\"iopub.status.busy\":\"2026-11-26T11:12:56.770329Z\",\"iopub.status.idle\":\"2026-11-26T11:12:57.918099Z\",\"shell.execute_reply\":\"2026-11-26T11:12:57.917099Z\"}" papermill="{\"duration\":1.154412,\"end_time\":\"2026-11-26T11:12:57.919728+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:56.765316+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
import os, ast, json, time, math
import pandas as pd
from multiprocessing import Pool, cpu_count
from typing import Dict, Any, Tuple, List, Optional, Set

USE_PRACTICE = bool(int(os.environ.get("SBL_USE_PRACTICE", 0)))   # True -> use practice_puzzles.csv (has family + lower_bound, good for diagnostics)
MAX_PUZZLES  = (int(os.environ.get("SBL_MAX_PUZZLES", 0)) or None)    # e.g. 40 for a quick smoke test
F_TIME_LIMIT = 10.0     # seconds per Engine-F variant
NUM_WORKERS  = max(1, min(10, cpu_count()))
OUTPUT_PATH  = "submission.csv"
BEST_PATH    = "submission_best.csv"   # per-puzzle best-so-far (merged across runs, never regresses)
PREVIOUS_PB  = 381810

T0 = time.time()
def log(msg): print(f"[{time.time()-T0:7.1f}s] {msg}", flush=True)

def find_file(name):
    for p in [f"/kaggle/input/santa-2026/{name}", name, f"data/{name}", f"../input/santa-2026/{name}"]:
        if os.path.exists(p): return p
    for root_dir in ["/kaggle", ".", ".."]:
        for root, _, files in os.walk(root_dir):
            if name in files: return os.path.join(root, name)
    raise FileNotFoundError(name)

PUZZLES_PATH = find_file("practice_puzzles.csv" if USE_PRACTICE else "puzzles.csv")
df = pd.read_csv(PUZZLES_PATH)
if MAX_PUZZLES: df = df.head(MAX_PUZZLES)
log(f"Loaded {len(df)} puzzles from {PUZZLES_PATH} | workers={NUM_WORKERS}")
```

::: {.output .stream .stdout}
    [    0.0s] Loaded 1000 puzzles from /kaggle/input/competitions/santa-2026/puzzles.csv | workers=4
:::
::::

::: {#6e0ef4ba .cell .markdown papermill="{\"duration\":4.125e-3,\"end_time\":\"2026-11-26T11:12:57.928254+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:57.924129+00:00\",\"status\":\"completed\"}" tags="[]"}
## SBL-01 · configuration & champion discovery
:::

:::: {#45be2728 .cell .code execution_count="3" execution="{\"iopub.execute_input\":\"2026-11-26T11:12:57.93836Z\",\"iopub.status.busy\":\"2026-11-26T11:12:57.938051Z\",\"iopub.status.idle\":\"2026-11-26T11:12:57.951642Z\",\"shell.execute_reply\":\"2026-11-26T11:12:57.950575Z\"}" papermill="{\"duration\":2.1615e-2,\"end_time\":\"2026-11-26T11:12:57.954051+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:57.932436+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# ===== SBL-01: Santa Breakthrough Lab configuration (edit here) =====
import os, json, time
from pathlib import Path

CHAMPION_EXPECTED_SCORE = 348_494     # your validated champion; the notebook REPORTS (never fakes) whether the loaded champion matches it
SBL_MODE = os.environ.get("SBL_MODE", "smoke")   # "smoke" | "medium" | "extended"
STATE_DIR = Path(os.environ.get("SBL_STATE_DIR", "sbl_state"))
BASE_SEED = int(os.environ.get("SBL_SEED", 2026))
CHAMPION_EXTRA_PATHS = []             # add paths of any submission_best.csv / submission.csv you want merged into the champion
RUN_BASELINE = os.environ.get("SBL_RUN_BASELINE", "auto")   # "auto": run Engine B+F only for puzzles with no champion | "always" | "never"
FILL_MISSING_WITH_SAMPLE = True       # last resort for puzzles with no champion and baseline skipped: valid-but-long sample_submission.csv

SBL_MODES = {
    # per-engine iteration budgets are deterministic (replayable); `cap` is the wall-clock safety cap per experiment (seconds)
    "smoke":    dict(puzzles=4,    rounds=1, cap=25,  total_secs=900,   eval_puzzles=4,
                     iters=dict(wpd=25, cced=6,  lns=3,  bas=8,  pee=3,  riso=1, cpsat=2,  egraph=2), riso_tries=60),
    "medium":   dict(puzzles=40,   rounds=3, cap=60,  total_secs=3600,  eval_puzzles=20,
                     iters=dict(wpd=120, cced=25, lns=12, bas=40, pee=12, riso=1, cpsat=6,  egraph=4), riso_tries=200),
    "extended": dict(puzzles=None, rounds=50, cap=180, total_secs=36000, eval_puzzles=40,
                     iters=dict(wpd=400, cced=60, lns=40, bas=120, pee=30, riso=1, cpsat=15, egraph=8), riso_tries=400),
}
MODE = SBL_MODES[SBL_MODE]
ARMS = ["wpd", "cced", "lns", "bas", "pee", "riso", "cpsat", "egraph"]
ARCHIVE_SIZE = 6                 # structurally diverse programs kept per puzzle
REPLAY_SAVE_ALL = (SBL_MODE == "smoke")   # smoke mode stores replay inputs for every experiment; other modes only for improvements
MEM_LIMIT_MB = 2500
for sub in ("archive", "champion", "champion_history", "replay", "graphs", "unalloc"):
    (STATE_DIR / sub).mkdir(parents=True, exist_ok=True)
log(f"SBL mode={SBL_MODE} state_dir={STATE_DIR.resolve()} seed={BASE_SEED} champion_expected={CHAMPION_EXPECTED_SCORE:,}")

# ---- champion discovery helpers (used by the baseline-run guard and by the champion loader)
import glob, csv
def champion_candidate_paths():
    ps = [STATE_DIR / "champion" / "champion_best.csv", BEST_PATH, OUTPUT_PATH, "/kaggle/working/submission_best.csv"]
    ps += sorted(glob.glob("/kaggle/input/*/submission_best.csv")) + sorted(glob.glob("/kaggle/input/*/*/submission_best.csv"))
    ps += list(CHAMPION_EXTRA_PATHS)
    seen, out = set(), []
    for p in ps:
        p = str(p)
        if p not in seen and os.path.exists(p): seen.add(p); out.append(p)
    return out

def champion_ids_on_disk():
    ids = set()
    for p in champion_candidate_paths():
        try:
            with open(p, newline="", encoding="utf-8") as f: ids |= {r["id"] for r in csv.DictReader(f)}
        except Exception: pass
    return ids
```

::: {.output .stream .stdout}
    [    0.1s] SBL mode=smoke state_dir=/kaggle/working/sbl_state seed=2026 champion_expected=348,494
:::
::::

::: {#16a6637a .cell .markdown papermill="{\"duration\":5.209e-3,\"end_time\":\"2026-11-26T11:12:57.963664+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:57.958455+00:00\",\"status\":\"completed\"}" tags="[]"}
## VM validator (unchanged)
:::

::: {#ddf84532 .cell .code execution_count="4" execution="{\"iopub.execute_input\":\"2026-11-26T11:12:57.973233Z\",\"iopub.status.busy\":\"2026-11-26T11:12:57.972919Z\",\"iopub.status.idle\":\"2026-11-26T11:12:57.983351Z\",\"shell.execute_reply\":\"2026-11-26T11:12:57.982466Z\"}" papermill="{\"duration\":1.7542e-2,\"end_time\":\"2026-11-26T11:12:57.985244+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:57.967702+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# Cell 2: Santa VM Simulator & Rule Validator
class VM:
    def __init__(self, num_registers: int = 48, value_limit: int = 10**18):
        self.num_registers = num_registers
        self.value_limit = value_limit
        self.registers = [0] * num_registers

    def reset(self, starting_values: List[int]):
        assert len(starting_values) <= self.num_registers
        self.registers = [0] * self.num_registers
        for i, val in enumerate(starting_values):
            self.registers[i] = val

    def execute_instruction(self, instr: List[Any]) -> Tuple[bool, Optional[str]]:
        if len(instr) != 4:
            return False, f"Instruction must have 4 elements: {instr}"
        op, s1, s2, d = instr

        if not (0 <= s1 < self.num_registers):
            return False, f"Source 1 register {s1} out of bounds"
        if not (0 <= s2 < self.num_registers):
            return False, f"Source 2 register {s2} out of bounds"
        if not (0 <= d < self.num_registers):
            return False, f"Destination register {d} out of bounds"

        v1 = self.registers[s1]
        v2 = self.registers[s2]

        if op == '+':
            res = v1 + v2
        elif op == '-':
            res = v1 - v2
        elif op == '*':
            res = v1 * v2
        elif op == '/':
            if v2 == 0:
                return False, "Division by zero"
            if v1 % v2 != 0:
                return False, f"Non-integer division: {v1} / {v2}"
            res = v1 // v2
        else:
            return False, f"Unknown operator: {op}"

        if not (0 <= res <= self.value_limit):
            return False, f"Result {res} exceeds value limit [0, {self.value_limit}]"

        self.registers[d] = res
        return True, None

    def validate_program(
        self, starting_values: List[int], targets: List[int], program: List[List[Any]]
    ) -> Tuple[bool, int, int, Optional[str]]:
        self.reset(starting_values)
        uncovered = set(targets) - set(starting_values)

        for step, instr in enumerate(program):
            ok, err = self.execute_instruction(instr)
            if not ok:
                return False, len(targets) - len(uncovered), len(targets), f"Step {step}: {err}"
            dest_val = self.registers[instr[3]]
            uncovered.discard(dest_val)

        if uncovered:
            return False, len(targets) - len(uncovered), len(targets), f"Uncovered targets: {uncovered}"

        return True, len(targets), len(targets), None
```
:::

::: {#a8af3301 .cell .markdown papermill="{\"duration\":3.937e-3,\"end_time\":\"2026-11-26T11:12:57.99374+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:57.989803+00:00\",\"status\":\"completed\"}" tags="[]"}
## Engine B --- champion (unchanged)
:::

::: {#a7924b49 .cell .code execution_count="5" execution="{\"iopub.execute_input\":\"2026-11-26T11:12:58.003747Z\",\"iopub.status.busy\":\"2026-11-26T11:12:58.003435Z\",\"iopub.status.idle\":\"2026-11-26T11:12:58.044401Z\",\"shell.execute_reply\":\"2026-11-26T11:12:58.043546Z\"}" papermill="{\"duration\":4.8694e-2,\"end_time\":\"2026-11-26T11:12:58.046404+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:57.99771+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# Cell 3: Advanced Power-Bank Solver Suite
def get_naf_terms(n: int) -> List[Tuple[int, int]]:
    """Computes Non-Adjacent Form (NAF) for n, sorted descending by power."""
    if n == 0:
        return []
    terms = []
    temp = n
    p = 0
    while temp > 0:
        if temp % 2 == 1:
            r = 2 - (temp % 4)
            terms.append((p, r))
            temp -= r
        temp //= 2
        p += 1
    return sorted(terms, key=lambda x: -x[0])


def get_binary_terms(n: int) -> List[Tuple[int, int]]:
    """Standard binary decomposition, guaranteed <= n at every step."""
    return [(p, 1) for p in range(n.bit_length() - 1, -1, -1) if (n >> p) & 1]


class AdvancedPowerBankSolver:
    def __init__(self, num_registers: int = 48, value_limit: int = 10**18):
        self.num_registers = num_registers
        self.value_limit = value_limit
        self.regs: Dict[int, int] = {}
        self.instructions: List[List[Any]] = []
        self.pow_to_reg: Dict[int, int] = {}
        self.const_to_reg: Dict[int, int] = {}
        self.pow_scratch = 47
        self.delta_scratch = 46
        self.split_scratch = 45
        self.target_regs: List[int] = []

    def emit(self, op: str, s1: int, s2: int, d: int) -> int:
        v1, v2 = self.regs[s1], self.regs[s2]
        if op == '+': res = v1 + v2
        elif op == '-': res = v1 - v2
        elif op == '*': res = v1 * v2
        elif op == '/': res = v1 // v2
        else: raise ValueError(f"Unknown op {op}")

        assert 0 <= res <= self.value_limit, f"Illegal value {res} > limit {self.value_limit}"
        self.regs[d] = res
        self.instructions.append([op, s1, s2, d])
        return res

    def choose_terms(self, n: int) -> List[Tuple[int, int]]:
        naf = get_naf_terms(n)
        if not naf:
            return []
        lead_pow = naf[0][0]
        if (1 << lead_pow) <= self.value_limit:
            return naf
        return get_binary_terms(n)

    def estimate_cost(self, n: int) -> int:
        if n == 0:
            return 0
        if n < (1 << 30) or 30 not in self.pow_to_reg:
            return len(self.choose_terms(n))
        high = n >> 30
        low = n & ((1 << 30) - 1)
        cost = len(self.choose_terms(high)) + 1
        if low > 0:
            cost += len(self.choose_terms(low)) + 1
        return cost

    def build_small(self, n: int, dst_reg: int):
        terms = self.choose_terms(n)
        if not terms:
            return
        p_lead, s_lead = terms[0]
        r_lead = self.pow_to_reg[p_lead]
        self.emit('*', r_lead, self.pow_to_reg[0], dst_reg)

        for p, s in terms[1:]:
            r = self.pow_to_reg[p]
            op = '+' if s == 1 else '-'
            self.emit(op, dst_reg, r, dst_reg)

    def build_into_reg(self, n: int, dst_reg: int):
        if n < (1 << 30) or 30 not in self.pow_to_reg:
            return self.build_small(n, dst_reg)

        high = n >> 30
        low = n & ((1 << 30) - 1)

        self.build_small(high, dst_reg)
        self.emit('*', dst_reg, self.pow_to_reg[30], dst_reg)
        if low > 0:
            scratch = self.split_scratch if dst_reg != self.split_scratch else self.delta_scratch
            self.build_small(low, scratch)
            self.emit('+', dst_reg, scratch, dst_reg)

    def find_best_construction(self, t: int, dst_reg: int):
        best_cost = self.estimate_cost(t)
        best = ('direct', best_cost)

        for reg, val in list(self.regs.items()):
            if reg in (self.pow_scratch, self.delta_scratch, self.split_scratch, dst_reg):
                continue
            if val == t:
                return ('already', 0, reg)

            # 1. Exact divisibility multiplication
            if 1 < val < t and t % val == 0:
                q = t // val
                c = self.estimate_cost(q) + 1
                if c < best[1]:
                    best = ('exact_mult', c, reg, q)

            # 2. Exact divisibility division
            if val > t and t > 0 and val % t == 0:
                q = val // t
                c = self.estimate_cost(q) + 1
                if c < best[1]:
                    best = ('exact_div', c, reg, q)

            # 3. Linear delta
            d = t - val
            if 0 < d < t:
                c = self.estimate_cost(d) + 1
                if c < best[1]:
                    best = ('delta+', c, reg, d)
            elif 0 < -d < t:
                c = self.estimate_cost(-d) + 1
                if c < best[1]:
                    best = ('delta-', c, reg, -d)

            # 4. Multiplicative power-scaled delta
            if val > 1 and val < t:
                for p in range(1, 31):
                    if p not in self.pow_to_reg:
                        continue
                    factor = 1 << p
                    prod = val * factor
                    if prod > self.value_limit:
                        break
                    rem_plus = t - prod
                    if 0 < rem_plus < t:
                        c = self.estimate_cost(rem_plus) + 2
                        if c < best[1]:
                            best = ('q_pow_plus', c, reg, p, rem_plus)
                    rem_minus = prod - t
                    if 0 < rem_minus < t:
                        c = self.estimate_cost(rem_minus) + 2
                        if c < best[1]:
                            best = ('q_pow_minus', c, reg, p, rem_minus)

            # 5. Odd constants
            if val > 1 and val < t and self.const_to_reg:
                for odd_c, mult_reg in self.const_to_reg.items():
                    prod = val * odd_c
                    if prod <= self.value_limit:
                        rem_plus = t - prod
                        if 0 < rem_plus < t:
                            c = self.estimate_cost(rem_plus) + 2
                            if c < best[1]:
                                best = ('q_odd_plus', c, reg, mult_reg, rem_plus)
                        rem_minus = prod - t
                        if 0 < rem_minus < t:
                            c = self.estimate_cost(rem_minus) + 2
                            if c < best[1]:
                                best = ('q_odd_minus', c, reg, mult_reg, rem_minus)

        return best

    def initialize(self, starting_values: List[int], use_odd_constants: bool = False):
        self.regs = {}
        self.instructions = []
        self.pow_to_reg = {}
        self.const_to_reg = {}

        for i, v in enumerate(starting_values):
            self.regs[i] = v

        r_one = len(starting_values)
        self.emit('/', 0, 0, r_one)
        self.pow_to_reg[0] = r_one

        curr = r_one
        for p in range(1, 31):
            dst = r_one + p
            if dst >= 38 or (1 << p) > self.value_limit:
                break
            self.emit('+', curr, curr, dst)
            self.pow_to_reg[p] = dst
            curr = dst

        free_reg = max(self.pow_to_reg.values()) + 1

        if use_odd_constants:
            if 1 in self.pow_to_reg and 0 in self.pow_to_reg and free_reg < 42:
                self.emit('+', self.pow_to_reg[1], self.pow_to_reg[0], free_reg)
                self.const_to_reg[3] = free_reg
                free_reg += 1
            if 2 in self.pow_to_reg and 0 in self.pow_to_reg and free_reg < 42:
                self.emit('+', self.pow_to_reg[2], self.pow_to_reg[0], free_reg)
                self.const_to_reg[5] = free_reg
                free_reg += 1
            if 3 in self.pow_to_reg and 0 in self.pow_to_reg and free_reg < 42:
                self.emit('-', self.pow_to_reg[3], self.pow_to_reg[0], free_reg)
                self.const_to_reg[7] = free_reg
                free_reg += 1

        self.target_regs = [r for r in range(free_reg, 45)]
        if not self.target_regs:
            self.target_regs = [44]

    def solve_order(
        self, starting_values: List[int], target_order: List[int], use_odd_constants: bool = False
    ) -> List[List[Any]]:
        self.initialize(starting_values, use_odd_constants=use_odd_constants)
        reg_idx = 0

        for t in target_order:
            dst = self.target_regs[reg_idx % len(self.target_regs)]
            reg_idx += 1

            choice = self.find_best_construction(t, dst)
            tag = choice[0]

            if tag == 'already':
                continue
            elif tag == 'exact_mult':
                _, _, src_reg, q_val = choice
                self.build_into_reg(q_val, self.delta_scratch)
                self.emit('*', src_reg, self.delta_scratch, dst)
            elif tag == 'exact_div':
                _, _, src_reg, q_val = choice
                self.build_into_reg(q_val, self.delta_scratch)
                self.emit('/', src_reg, self.delta_scratch, dst)
            elif tag == 'delta+':
                _, _, src_reg, d_val = choice
                self.build_into_reg(d_val, self.delta_scratch)
                self.emit('+', src_reg, self.delta_scratch, dst)
            elif tag == 'delta-':
                _, _, src_reg, d_val = choice
                self.build_into_reg(d_val, self.delta_scratch)
                self.emit('-', src_reg, self.delta_scratch, dst)
            elif tag == 'q_pow_plus':
                _, _, src_reg, pow_k, rem_val = choice
                self.emit('*', src_reg, self.pow_to_reg[pow_k], dst)
                self.build_into_reg(rem_val, self.delta_scratch)
                self.emit('+', dst, self.delta_scratch, dst)
            elif tag == 'q_pow_minus':
                _, _, src_reg, pow_k, rem_val = choice
                self.emit('*', src_reg, self.pow_to_reg[pow_k], dst)
                self.build_into_reg(rem_val, self.delta_scratch)
                self.emit('-', dst, self.delta_scratch, dst)
            elif tag == 'q_odd_plus':
                _, _, src_reg, mult_reg, rem_val = choice
                self.emit('*', src_reg, mult_reg, dst)
                self.build_into_reg(rem_val, self.delta_scratch)
                self.emit('+', dst, self.delta_scratch, dst)
            elif tag == 'q_odd_minus':
                _, _, src_reg, mult_reg, rem_val = choice
                self.emit('*', src_reg, mult_reg, dst)
                self.build_into_reg(rem_val, self.delta_scratch)
                self.emit('-', dst, self.delta_scratch, dst)
            else:
                self.build_into_reg(t, dst)

        return self.instructions

    def solve_multi_start(self, starting_values: List[int], targets: List[int]) -> List[List[Any]]:
        asc = sorted(targets)
        desc = sorted(targets, reverse=True)

        nn = []
        rem = list(asc)
        curr = rem.pop(0)
        nn.append(curr)
        while rem:
            best_idx = 0
            best_d = abs(rem[0] - curr)
            for idx, cand in enumerate(rem[1:], 1):
                d = abs(cand - curr)
                if d < best_d:
                    best_d = d
                    best_idx = idx
            curr = rem.pop(best_idx)
            nn.append(curr)

        small_first = [t for t in asc if t < (1 << 30)] + [t for t in asc if t >= (1 << 30)]

        prim_unvisited = list(asc)
        prim_visited = [prim_unvisited.pop(0)]
        while prim_unvisited:
            best_t = prim_unvisited[0]
            best_diff = float('inf')
            best_idx = 0
            for idx, u in enumerate(prim_unvisited):
                for v in prim_visited:
                    d = abs(u - v)
                    if d < best_diff:
                        best_diff = d
                        best_t = u
                        best_idx = idx
            prim_unvisited.pop(best_idx)
            prim_visited.append(best_t)

        orders = [asc, desc, nn, small_first, prim_visited]
        candidates = []

        for order in orders:
            try:
                prog = self.solve_order(starting_values, order, use_odd_constants=False)
                candidates.append(prog)
            except Exception:
                pass

        for order in [asc, nn]:
            try:
                prog = self.solve_order(starting_values, order, use_odd_constants=True)
                candidates.append(prog)
            except Exception:
                pass

        if not candidates:
            return self.solve_order(starting_values, asc, use_odd_constants=False)

        candidates.sort(key=len)
        return candidates[0]
```
:::

::: {#bc7edc3a .cell .code execution_count="6" execution="{\"iopub.execute_input\":\"2026-11-26T11:12:58.056234Z\",\"iopub.status.busy\":\"2026-11-26T11:12:58.05596Z\",\"iopub.status.idle\":\"2026-11-26T11:12:58.066465Z\",\"shell.execute_reply\":\"2026-11-26T11:12:58.065289Z\"}" papermill="{\"duration\":1.7742e-2,\"end_time\":\"2026-11-26T11:12:58.068471+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:58.050729+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# Cell 4: Dead-Code Elimination & Backward Liveness Engine
def prune_dead_code(
    starting_values: List[int],
    targets: List[int],
    program: List[List[Any]],
    value_limit: int = 10**18,
    num_registers: int = 48
) -> List[List[Any]]:
    if not program:
        return program

    target_set = set(targets)
    vm = VM(num_registers=num_registers, value_limit=value_limit)
    vm.reset(starting_values)

    instr_results = []
    current_writers = [-1] * num_registers
    writers_history = []

    for step_idx, (op, s1, s2, d) in enumerate(program):
        writers_history.append(list(current_writers))
        ok, err = vm.execute_instruction([op, s1, s2, d])
        if not ok:
            return program
        res = vm.registers[d]
        instr_results.append(res)
        current_writers[d] = step_idx

    live = [False] * len(program)
    satisfied_targets = set(val for val in starting_values if val in target_set)
    for step_idx, res in enumerate(instr_results):
        if res in target_set:
            live[step_idx] = True
            satisfied_targets.add(res)

    if len(satisfied_targets) < len(target_set):
        return program

    changed = True
    while changed:
        changed = False
        for step_idx in range(len(program) - 1, -1, -1):
            if live[step_idx]:
                op, s1, s2, d = program[step_idx]
                prev_w = writers_history[step_idx]
                w1 = prev_w[s1]
                if w1 != -1 and not live[w1]:
                    live[w1] = True
                    changed = True
                w2 = prev_w[s2]
                if w2 != -1 and not live[w2]:
                    live[w2] = True
                    changed = True

    pruned_program = [program[i] for i in range(len(program)) if live[i]]

    ok, covered, total, err = vm.validate_program(starting_values, targets, pruned_program)
    if ok and len(pruned_program) < len(program):
        return pruned_program

    return program


def optimize_program(
    starting_values: List[int],
    targets: List[int],
    program: List[List[Any]],
    value_limit: int = 10**18,
    num_registers: int = 48
) -> List[List[Any]]:
    current_prog = program
    prev_len = len(current_prog)
    while True:
        pruned = prune_dead_code(starting_values, targets, current_prog, value_limit, num_registers)
        if len(pruned) < prev_len:
            prev_len = len(pruned)
            current_prog = pruned
        else:
            break
    return current_prog
```
:::

::: {#b087fbb9 .cell .markdown papermill="{\"duration\":4.072e-3,\"end_time\":\"2026-11-26T11:12:58.077063+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:58.072991+00:00\",\"status\":\"completed\"}" tags="[]"}
## Engine F --- shared-structure planner (new)
:::

::: {#14985e1d .cell .code execution_count="7" execution="{\"iopub.execute_input\":\"2026-11-26T11:12:58.087257Z\",\"iopub.status.busy\":\"2026-11-26T11:12:58.086953Z\",\"iopub.status.idle\":\"2026-11-26T11:12:58.119008Z\",\"shell.execute_reply\":\"2026-11-26T11:12:58.118357Z\"}" papermill="{\"duration\":3.9768e-2,\"end_time\":\"2026-11-26T11:12:58.120871+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:58.081103+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# Engine F: shared-structure planner + register allocator
import heapq
from functools import lru_cache

SMALL_PRIMES = [p for p in range(2, 2000) if all(p % q for q in range(2, int(p ** 0.5) + 1))]

@lru_cache(maxsize=None)
def smooth_factor(n):
    """((prime, exp), ...) over primes < 2000; any leftover cofactor is kept as one factor."""
    f = {}
    for p in SMALL_PRIMES:
        if p * p > n: break
        while n % p == 0: f[p] = f.get(p, 0) + 1; n //= p
    if n > 1: f[n] = f.get(n, 0) + 1
    return tuple(f.items())

@lru_cache(maxsize=None)
def divisors(n):
    ds = [1]
    for p, e in smooth_factor(n):
        ds = [d * p ** k for d in ds for k in range(e + 1)]
        if len(ds) > 400: break
    return tuple(sorted(ds))

def alu(op, a, b):
    if op == "+": return a + b
    if op == "-": return a - b
    if op == "*": return a * b
    return a // b if b and a % b == 0 else -1

class Abort(Exception): pass

class FactorPlanner:
    DEPTH, SCAN_DEPTH, NEAR, SPLITS = 3, 3, 4, 6

    def __init__(self, sv, targets, limit, time_limit=10.0, W=None):
        self.limit, self.sv, self.W = limit, list(sv), W
        self.order, self.tick, self.pin = {v: 0 for v in sv}, 0, set()   # recency, pinned values; W caps reusable values
        self.K, self.ins = set(sv), []                       # known values, instructions (op, a, b, result)
        self.U = set(targets) - self.K                       # uncovered targets
        self.stop = time.time() + time_limit
        self.Kl = []

    # ---- emitting -------------------------------------------------------------------------
    def emit(self, op, a, b):
        res = alu(op, a, b)
        if not (0 < res <= self.limit): raise Abort()
        if res not in self.K:
            self.ins.append((op, a, b, res)); self.K.add(res); self.U.discard(res)
        self.tick += 1
        for v in (a, b, res): self.order[v] = self.tick
        while self.W and len(self.K) > self.W:                # working-set cap: evict least-recently-used
            victims = [v for v in self.K if v not in self.pin and v not in (a, b, res)]
            if not victims: raise Abort()
            self.K.discard(min(victims, key=self.order.get))
        return res

    def ensure_pow(self, p):
        have = [k for k in range(p + 1) if (1 << k) in self.K]
        if not have:
            pos = [s for s in self.sv if s > 0]
            if not pos: raise Abort()
            self.emit("/", pos[0], pos[0]); have = [0]
        for k in range(max(have) + 1, p + 1): self.emit("+", 1 << (k - 1), 1 << (k - 1))

    # ---- cost model -----------------------------------------------------------------------
    def terms(self, v):
        for t in (get_naf_terms(v), get_binary_terms(v)):
            acc, ok = 0, True
            for p, s in t:
                acc += s << p
                if not 0 < acc <= self.limit: ok = False; break
            if ok: return t
        raise Abort()

    def naf_cost(self, v):
        t = self.terms(v)
        E, cost = {k for k in range(t[0][0] + 1) if (1 << k) in self.K}, 0
        for p in sorted({p for p, _ in t}):
            if p in E: continue
            lower = [k for k in E if k < p]
            cost += (p - max(lower)) if lower else p + 1
            E |= set(range((max(lower) if lower else 0), p + 1))
        return cost + len(t) - 1, ("naf", t)

    def cost(self, v, d, memo):
        if v in self.K: return 0, None
        if (v, d) in memo: return memo[(v, d)]
        best = self.naf_cost(v)
        if d > 0:
            for a in self.Kl:                                 # exact multiple / divisor of a known value
                if a < v and v % a == 0:
                    c = self.cost(v // a, d - 1, memo)[0] + 1
                    if c < best[0]: best = (c, ("mul", a, v // a))
                elif a > v and a % v == 0 and a // v < v:
                    c = self.cost(a // v, d - 1, memo)[0] + 1
                    if c < best[0]: best = (c, ("div", a, a // v))
            for a in heapq.nsmallest(self.NEAR, self.Kl, key=lambda a: abs(a - v)):   # delta from nearest known
                dl = abs(v - a)
                if 0 < dl < v:
                    c = self.cost(dl, d - 1, memo)[0] + 1
                    if c < best[0]: best = (c, ("add" if v > a else "sub", a, dl))
            if d >= 2 and v > 3:                              # factor-pair split
                cand = []
                for x in divisors(v):
                    if x > 1 and x * x <= v:
                        y = v // x
                        h = sum(0 if z in self.K else 1 + z.bit_length() // 3 for z in (x, y))
                        cand.append((h, x, y))
                for _, x, y in heapq.nsmallest(self.SPLITS, cand):
                    c = self.cost(x, d - 1, memo)[0] + self.cost(y, d - 1, memo)[0] + 1
                    if c < best[0]: best = (c, ("mul2", x, y))
        memo[(v, d)] = best
        return best

    # ---- executing a plan -----------------------------------------------------------------
    def ensure(self, v):
        if v in self.K: return
        if time.time() > self.stop: raise Abort()
        self.Kl = [a for a in self.K if a > 1]
        kind, *arg = self.cost(v, self.DEPTH, {})[1]
        old = self.pin
        try:
            if kind == "naf":
                t = arg[0]; need = sorted({p for p, _ in t})
                self.pin = old | {1 << p for p in need}
                for p in need: self.ensure_pow(p)
                acc = 1 << t[0][0]
                for p, sg in t[1:]:
                    self.pin = old | {1 << q for q in need} | {acc}
                    acc = self.emit("+" if sg > 0 else "-", acc, 1 << p)
            elif kind == "mul2":
                self.pin = old | {arg[0]}; self.ensure(arg[0])
                self.pin = old | {arg[0], arg[1]}; self.ensure(arg[1]); self.emit("*", arg[0], arg[1])
            else:
                self.pin = old | {arg[0]}; self.ensure(arg[1])
                self.emit({"mul": "*", "div": "/", "add": "+", "sub": "-"}[kind], arg[0], arg[1])
        finally:
            self.pin = old

    def run(self, mode, targets):
        try:
            if mode == "bank":                                # pre-build primes shared by 2+ targets
                cnt = {}
                for t in targets:
                    for p, _ in smooth_factor(t):
                        if p < 2 ** 16: cnt[p] = cnt.get(p, 0) + 1
                for p in sorted(p for p, c in cnt.items() if c >= 2): self.ensure(p)
            if mode in ("dyn", "bank"):
                while self.U:                                  # always build the currently cheapest target
                    self.Kl = [a for a in self.K if a > 1]; memo = {}
                    self.ensure(min(self.U, key=lambda x: (self.cost(x, self.SCAN_DEPTH, memo)[0], x)))
            else:
                for t in sorted(targets, reverse=(mode == "desc")): self.ensure(t)
        except (Abort, RecursionError):
            return None
        return self.ins

def allocate(sv, ins, nregs=48):
    """Linear-scan register allocation (values are versioned if rebuilt after eviction).
    Returns a VM program, or None if more than nregs values are live at once."""
    ver, steps, last = {v: 0 for v in sv}, [], {}
    key = lambda v: (v, ver.get(v, 0))
    for op, a, b, res in ins:
        ka, kb = key(a), key(b)
        ver[res] = ver.get(res, -1) + 1
        steps.append((op, ka, kb, key(res)))
    for i, (_, ka, kb, _) in enumerate(steps): last[ka] = last[kb] = i
    reg, free = {}, []
    for i, v in enumerate(sv):
        if (v, 0) in reg or (v, 0) not in last: free.append(i)
        else: reg[(v, 0)] = i
    free += list(range(len(sv), nregs))
    prog = []
    for i, (op, ka, kb, kr) in enumerate(steps):
        ra, rb = reg[ka], reg[kb]
        for k in {ka, kb}:
            if last[k] == i: free.append(reg.pop(k))
        if not free: return None
        d = free.pop()
        prog.append([op, ra, rb, d])
        if kr in last: reg[kr] = d
        else: free.append(d)
    return prog
```
:::

::: {#c52f9733 .cell .markdown papermill="{\"duration\":4.001e-3,\"end_time\":\"2026-11-26T11:12:58.129153+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:58.125152+00:00\",\"status\":\"completed\"}" tags="[]"}
## Baseline run (original worker, unchanged) --- guarded so the champion is not recomputed
:::

::: {#007aa405 .cell .code execution_count="8" execution="{\"iopub.execute_input\":\"2026-11-26T11:12:58.138752Z\",\"iopub.status.busy\":\"2026-11-26T11:12:58.138427Z\",\"iopub.status.idle\":\"2026-11-26T11:12:58.14825Z\",\"shell.execute_reply\":\"2026-11-26T11:12:58.147162Z\"}" papermill="{\"duration\":1.7225e-2,\"end_time\":\"2026-11-26T11:12:58.150361+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:58.133136+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# Per-puzzle worker: all engines/variants, keep the shortest validated program
F_VARIANTS = ["dyn", "bank", "asc", "desc"]

def plan_variant(mode, s, targets, limit, nregs):
    for W in (None, 40, 30):                    # retry with a smaller reusable-value cap if registers overflow
        ins = FactorPlanner(s, targets, limit, F_TIME_LIMIT, W).run(mode, targets)
        prog = allocate(s, ins, nregs) if ins else None
        if prog: return prog
    return None

def solve_puzzle(row):
    t0 = time.time()
    s, targets = ast.literal_eval(row["starting_values"]), ast.literal_eval(row["targets"])
    limit, nregs = int(row["value_limit"]), int(row.get("registers", 48))
    vm, found = VM(num_registers=nregs, value_limit=limit), {}
    makers = {f"F-{m}": (lambda m=m: plan_variant(m, s, targets, limit, nregs)) for m in F_VARIANTS}
    makers["B"] = lambda: AdvancedPowerBankSolver(nregs, limit).solve_multi_start(s, targets)
    for name, make in makers.items():
        try:
            prog = make()
            if not prog and targets and set(targets) - set(s): continue
            prog = optimize_program(s, targets, prog, limit, nregs)
            if vm.validate_program(s, targets, prog)[0]: found[name] = prog
        except Exception:
            pass
    if not found: raise RuntimeError(f"No valid program for {row['id']}")
    win = min(found, key=lambda k: len(found[k]))
    fl = [len(p) for k, p in found.items() if k.startswith("F")]
    return {"id": row["id"], "winner": win, "prog": found[win], "length": len(found[win]),
            "lenF": min(fl) if fl else None, "lenB": len(found["B"]) if "B" in found else None,
            "secs": time.time() - t0}

```
:::

:::: {#7ad38c3a .cell .code execution_count="9" execution="{\"iopub.execute_input\":\"2026-11-26T11:12:58.160776Z\",\"iopub.status.busy\":\"2026-11-26T11:12:58.160393Z\",\"iopub.status.idle\":\"2026-11-26T14:58:48.584562Z\",\"shell.execute_reply\":\"2026-11-26T14:58:48.583464Z\"}" papermill="{\"duration\":13550.432668,\"end_time\":\"2026-11-26T14:58:48.587635+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T11:12:58.154967+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
results, total = [], 0
_have = champion_ids_on_disk()
_need = RUN_BASELINE == "always" or (RUN_BASELINE == "auto" and not set(df["id"]) <= _have)
if not _need:
    log(f"Baseline run skipped: champion programs already exist for all {len(df)} puzzles (RUN_BASELINE={RUN_BASELINE!r}).")
else:
    records = [r for r in df.to_dict("records") if RUN_BASELINE == "always" or r["id"] not in _have]
    log(f"Baseline will solve {len(records)} puzzle(s) without a champion")
    log("Solving...")
    with Pool(NUM_WORKERS) as pool:
        step = max(1, len(records) // 10)
        for i, r in enumerate(pool.imap(solve_puzzle, records, chunksize=2), 1):
            results.append(r); total += r["length"]
            if i % step == 0 or i == len(records):
                wf = sum(x["winner"].startswith("F") for x in results)
                log(f"{i:>5}/{len(records)} | total={total:,} | avg={total/i:6.1f}/puzzle | F wins={wf} B wins={i-wf}")
```

::: {.output .stream .stdout}
    [    0.3s] Baseline will solve 1000 puzzle(s) without a champion
    [    0.3s] Solving...
    [ 1368.9s]   100/1000 | total=26,024 | avg= 260.2/puzzle | F wins=100 B wins=0
    [ 2673.5s]   200/1000 | total=52,363 | avg= 261.8/puzzle | F wins=200 B wins=0
    [ 3979.1s]   300/1000 | total=78,372 | avg= 261.2/puzzle | F wins=300 B wins=0
    [ 5430.1s]   400/1000 | total=104,616 | avg= 261.5/puzzle | F wins=400 B wins=0
    [ 6721.0s]   500/1000 | total=129,860 | avg= 259.7/puzzle | F wins=500 B wins=0
    [ 8023.0s]   600/1000 | total=152,971 | avg= 255.0/puzzle | F wins=600 B wins=0
    [ 9487.5s]   700/1000 | total=178,728 | avg= 255.3/puzzle | F wins=700 B wins=0
    [10918.0s]   800/1000 | total=205,377 | avg= 256.7/puzzle | F wins=800 B wins=0
    [12205.2s]   900/1000 | total=228,635 | avg= 254.0/puzzle | F wins=900 B wins=0
    [13550.4s]  1000/1000 | total=253,013 | avg= 253.0/puzzle | F wins=1000 B wins=0
:::
::::

::: {#513aee27 .cell .markdown papermill="{\"duration\":4.476e-3,\"end_time\":\"2026-11-26T14:58:48.597091+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:48.592615+00:00\",\"status\":\"completed\"}" tags="[]"}
# Santa Breakthrough Lab --- research layer
:::

::: {#cf7f9047 .cell .markdown papermill="{\"duration\":4.049e-3,\"end_time\":\"2026-11-26T14:58:48.605463+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:48.601414+00:00\",\"status\":\"completed\"}" tags="[]"}
## SBL-02 · core: value-DAG, Register & Instruction Scheduling Optimizer (RISO), VM verification
:::

::: {#47df9e4e .cell .code execution_count="10" execution="{\"iopub.execute_input\":\"2026-11-26T14:58:48.616382Z\",\"iopub.status.busy\":\"2026-11-26T14:58:48.6161Z\",\"iopub.status.idle\":\"2026-11-26T14:58:48.653309Z\",\"shell.execute_reply\":\"2026-11-26T14:58:48.652562Z\"}" papermill="{\"duration\":4.4954e-2,\"end_time\":\"2026-11-26T14:58:48.65465+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:48.609696+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# ===== SBL-02: core representation — Puzzle, value-DAG (DagState), RISO scheduler/allocator, validation =====
import random, heapq, itertools, copy, hashlib, collections, bisect

class Puzzle:
    def __init__(self, row):
        g = row.get if hasattr(row, "get") else (lambda k, d=None: row[k] if k in row else d)
        self.id = row["id"]
        self.sv = [int(x) for x in ast.literal_eval(row["starting_values"])]
        self.targets = [int(x) for x in ast.literal_eval(row["targets"])]
        self.limit = int(row["value_limit"]); self.nregs = int(g("registers", 48) or 48)
        self.leaves = frozenset(self.sv)
        self.unc = [t for t in self.targets if t not in self.leaves]
        self.tset_unc = frozenset(self.unc)

def vm_ok(puz, prog):
    try:
        return VM(num_registers=puz.nregs, value_limit=puz.limit).validate_program(puz.sv, puz.targets, [list(i) for i in prog])[0]
    except Exception:
        return False

def prog_hash(prog): return hashlib.sha1(json.dumps(prog, separators=(",", ":")).encode()).hexdigest()[:12]

def prog_to_ins(puz, prog):
    """Execute with VM semantics -> value-level instructions (op, a, b, res); None if invalid."""
    regs = [0] * puz.nregs
    for i, v in enumerate(puz.sv): regs[i] = v
    ins = []
    for op, s1, s2, d in prog:
        a, b = regs[s1], regs[s2]
        r = alu(op, a, b)
        if r < 0 or r > puz.limit: return None
        regs[d] = r; ins.append((op, a, b, r))
    return ins

def toposort(leaves, defs, roots):
    """Iterative DFS post-order over defs from roots. Returns order (list of values) or None on cycle/missing def."""
    order, state = [], {}
    for r in roots:
        if r in leaves or state.get(r) == 2: continue
        stack = [(r, 0)]
        while stack:
            v, i = stack.pop()
            if i == 0:
                if state.get(v) == 2: continue
                state[v] = 1
            d = defs.get(v)
            if d is None: return None
            ops = (d[1], d[2]); pushed = False
            while i < 2:
                o = ops[i]; i += 1
                if o in leaves or state.get(o) == 2: continue
                if state.get(o) == 1: return None
                stack.append((v, i)); stack.append((o, 0)); pushed = True; break
            if not pushed: state[v] = 2; order.append(v)
    return order

class DagState:
    """Value-keyed DAG: defs[value] = (op, a, b). order = topological order of the pruned (target-reachable) nodes."""
    __slots__ = ("puz", "defs", "order", "_users", "_sig")
    def __init__(self, puz, defs, order):
        self.puz, self.defs, self.order, self._users, self._sig = puz, defs, order, None, None

    @staticmethod
    def build(puz, defs, extra_roots=()):
        roots = list(puz.unc) + [r for r in extra_roots if r not in puz.leaves and r not in puz.unc]
        order = toposort(puz.leaves, defs, roots)
        if order is None: return None
        keep = {v: defs[v] for v in order}
        return DagState(puz, keep, order)

    @staticmethod
    def from_ins(puz, ins):
        defs = {}
        for op, a, b, r in ins:
            for o in (a, b):
                if o not in puz.leaves and o not in defs: return None      # zero/unknown operand -> unsupported
            if r in puz.leaves or r in defs: continue
            defs[r] = (op, a, b)
        return DagState.build(puz, defs)

    def __len__(self): return len(self.order)
    def ins(self): return [(self.defs[v][0], self.defs[v][1], self.defs[v][2], v) for v in self.order]
    def copy_defs(self): return dict(self.defs)
    def helpers(self): return frozenset(v for v in self.order if v not in self.puz.tset_unc) if hasattr(self.puz, "tset_unc") else frozenset(v for v in self.order if v not in set(self.puz.unc))
    def users(self):
        if self._users is None:
            u = collections.defaultdict(list)
            for v in self.order:
                _, a, b = self.defs[v]; u[a].append(v)
                if b != a: u[b].append(v)
            self._users = u
        return self._users
    def descendants(self, v):
        u, seen, st = self.users(), {v}, [v]
        while st:
            x = st.pop()
            for y in u.get(x, ()):
                if y not in seen: seen.add(y); st.append(y)
        return seen
    def exclusive_subtree(self, v):
        """v plus nodes whose every user lies inside the set (i.e. freed if v were removed)."""
        if v not in self.defs: return set()
        u = self.users(); tg = self.puz.tset_unc; gone = {v}; changed = True
        while changed:
            changed = False
            for x in list(gone):
                if x not in self.defs: continue
                for o in self.defs[x][1:]:
                    if o in self.defs and o not in gone and o not in tg and all(w in gone for w in u.get(o, ())):
                        gone.add(o); changed = True
        return gone
    def signature(self):
        if self._sig is None:
            self._sig = hashlib.sha1(repr(sorted(self.defs.items())).encode()).hexdigest()[:14]
        return self._sig
    def with_defs(self, newdefs, extra_roots=()):
        return DagState.build(self.puz, newdefs, extra_roots)
    def depth(self):
        d = {}
        for v in self.order:
            _, a, b = self.defs[v]; d[v] = 1 + max(d.get(a, 0), d.get(b, 0))
        return max(d.values()) if d else 0

# ---------------------------------------------------------------- RISO: scheduling + allocation
def alloc_from_order(puz, defs, order):
    """Last-use-aware linear-scan allocation of ONE fixed topological order. Returns VM program or None."""
    last = {}
    for i, v in enumerate(order):
        _, a, b = defs[v]; last[a] = i; last[b] = i
    reg, free = {}, []
    for i, v in enumerate(puz.sv):
        if v in reg or v not in last: free.append(i)
        else: reg[v] = i
    free += list(range(len(puz.sv), puz.nregs))
    free.reverse()                                   # pop() hands out low-numbered registers first
    prog = []
    for i, v in enumerate(order):
        op, a, b = defs[v]; ra, rb = reg[a], reg[b]
        for k in {a, b}:
            if last[k] == i: free.append(reg.pop(k))
        if not free: return None
        d = free.pop()
        prog.append([op, ra, rb, d])
        if v in last: reg[v] = d
        else: free.append(d)
    return prog

def peak_live(puz, defs, order):
    last = {}
    for i, v in enumerate(order):
        _, a, b = defs[v]; last[a] = i; last[b] = i
    live = {v for v in puz.sv if v in last}; peak = len(live)
    for i, v in enumerate(order):
        _, a, b = defs[v]
        cur = len(live) + (1 if v in last else 0)
        peak = max(peak, cur)
        for k in (a, b):
            if last[k] == i: live.discard(k)
        if v in last: live.add(v)
    return peak

def sched_pressure(puz, defs, order, rng=None, mode="pressure"):
    """Greedy list scheduling that minimises live-register growth. Modes: pressure | critical | fanout | random."""
    nodes = set(order); users = collections.defaultdict(list); rem = collections.Counter()
    for v in order:
        _, a, b = defs[v]
        for o in {a, b}: users[o].append(v); rem[o] += 1
    height = {}
    for v in reversed(order):
        height[v] = 1 + max((height[u] for u in users.get(v, ()) if u in height), default=0)
    waiting = {v: sum(1 for o in {defs[v][1], defs[v][2]} if o in nodes) for v in order}
    ready = [v for v in order if waiting[v] == 0]; out = []
    while ready:
        def key(v):
            _, a, b = defs[v]; ops = {a, b}
            delta = (1 if rem[v] > 0 or users.get(v) else 0) - sum(1 for o in ops if rem[o] == 1)
            if mode == "critical": return (-height[v], delta, v)
            if mode == "fanout": return (delta, -sum(len(users[o]) for o in ops), v)
            if mode == "random": return (rng.random(),)
            return (delta, -height[v] if rng is None else rng.random(), v)
        v = min(ready, key=key); ready.remove(v); out.append(v)
        for o in {defs[v][1], defs[v][2]}: rem[o] -= 1
        for u in users.get(v, ()):
            waiting[u] -= 1
            if waiting[u] == 0: ready.append(u)
    return out if len(out) == len(order) else None

def schedule_variants(puz, state, rng, tries=24):
    """Yield (name, order) for many valid topological orders of the same DAG."""
    d, o = state.defs, state.order
    yield "given", o
    yield "pressure", sched_pressure(puz, d, o)
    yield "critical", sched_pressure(puz, d, o, mode="critical")
    yield "fanout", sched_pressure(puz, d, o, mode="fanout")
    tg = list(puz.unc)
    yield "dfs-asc", toposort(puz.leaves, d, sorted(tg))
    yield "dfs-desc", toposort(puz.leaves, d, sorted(tg, reverse=True))
    yield "dfs-size", toposort(puz.leaves, d, sorted(tg, key=lambda t: (len(state.exclusive_subtree(t)), t)))
    for k in range(tries):
        if k % 3 == 0:
            r = tg[:]; rng.shuffle(r); yield f"dfs-rand{k}", toposort(puz.leaves, d, r)
        elif k % 3 == 1: yield f"pressure-rand{k}", sched_pressure(puz, d, o, rng=rng)
        else: yield f"random{k}", sched_pressure(puz, d, o, rng=rng, mode="random")

def riso_allocate(puz, state, rng=None, tries=24):
    """Try alternate schedules until one fits in nregs. Returns (prog, schedule_name, best_peak) or (None, None, best_peak)."""
    rng = rng or random.Random(0); best_peak = 10**9
    for name, order in schedule_variants(puz, state, rng, tries):
        if order is None: continue
        pk = peak_live(puz, state.defs, order); best_peak = min(best_peak, pk)
        if pk > puz.nregs: continue
        prog = alloc_from_order(puz, state.defs, order)
        if prog is not None: return prog, name, pk
    return None, None, best_peak

def materialize(puz, state, rng=None, tries=24):
    """DAG -> VM program, verified by the real VM and by exact length. Returns (prog|None, info)."""
    prog, name, pk = riso_allocate(puz, state, rng, tries)
    if prog is None: return None, {"alloc": False, "peak": pk}
    if len(prog) != len(state) or not vm_ok(puz, prog): return None, {"alloc": True, "vm": False, "sched": name}
    return prog, {"alloc": True, "vm": True, "sched": name, "peak": pk}
```
:::

::: {#1d75f0dd .cell .markdown papermill="{\"duration\":4.298e-3,\"end_time\":\"2026-11-26T14:58:48.663567+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:48.659269+00:00\",\"status\":\"completed\"}" tags="[]"}
## SBL-03 · search primitives: forward set, derivation candidates, **bidirectional search**, seeded repair planner
:::

::: {#b640ba12 .cell .code execution_count="11" execution="{\"iopub.execute_input\":\"2026-11-26T14:58:48.675149Z\",\"iopub.status.busy\":\"2026-11-26T14:58:48.673924Z\",\"iopub.status.idle\":\"2026-11-26T14:58:48.71065Z\",\"shell.execute_reply\":\"2026-11-26T14:58:48.709643Z\"}" papermill="{\"duration\":4.4335e-2,\"end_time\":\"2026-11-26T14:58:48.712468+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:48.668133+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# ===== SBL-03: search primitives — forward set, derivation candidates, bidirectional search, seeded repair planner =====
import math

class FwdSet:
    """Known values K plus S1 = every value reachable from K in ONE instruction (incrementally maintained)."""
    def __init__(self, limit, values=()):
        self.limit, self.K, self.Ks, self.S1 = limit, [], set(), {}
        for v in values: self.add(v)
    def add(self, w):
        if w in self.Ks or w <= 0: return
        L, S = self.limit, self.S1
        for k in self.K + [w]:
            r = k + w
            if r <= L and r not in S: S[r] = ("+", k, w)
            r = k * w
            if r <= L and r not in S: S[r] = ("*", k, w)
            if k > w:
                r = k - w
                if r not in S: S[r] = ("-", k, w)
            elif w > k:
                r = w - k
                if r not in S: S[r] = ("-", w, k)
            if w % k == 0 and w // k > 1:
                r = w // k
                if r not in S: S[r] = ("/", w, k)
            if k % w == 0 and k // w > 1:
                r = k // w
                if r not in S: S[r] = ("/", k, w)
        self.K.append(w); self.Ks.add(w)

def inverse_steps(x, Kl, Ks, limit):
    """All (op, a, b, m): x = a op b where exactly the value m (== a or b) is the UNKNOWN operand and the other is in K."""
    out = []
    for k in Kl:
        m = x - k
        if m > 0 and m != x: out.append(("+", k, m, m))
        if k > x:
            m = k - x
            out.append(("-", k, m, m))
        m = x + k
        if m <= limit: out.append(("-", m, k, m))
        if k > 1:
            if x % k == 0: out.append(("*", k, x // k, x // k))
            if k % x == 0 and k // x > 1: out.append(("/", k, k // x, k // x))
            m = x * k
            if m <= limit: out.append(("/", m, k, m))
    return out

def naf_weight(n):
    return len(get_naf_terms(n)) if n > 0 else 99

def derive_candidates(x, Kl, Ks, S1, limit, allow_two=True, forbid=frozenset(), must_use=None):
    """Alternative ways to define value x from known values: direct (1 op, 0 new nodes) or two-op via S1 (1 new node).
    Returns list of (new_nodes, [(value,(op,a,b)), ...]) with the definition of x first."""
    out = []; seen = set()
    for k in Kl:
        if k in forbid or k == x: continue
        for op, a, b, m in _direct_pairs(x, k, Ks, limit):
            if must_use is not None and must_use not in (a, b): continue
            if (op, a, b) in seen: continue
            seen.add((op, a, b)); out.append((0, [(x, (op, a, b))]))
        if allow_two:
            for op, a, b, m in _two_pairs(x, k, Ks, S1, limit):
                if m in forbid or m == x: continue
                c, d = S1[m][1], S1[m][2]
                if c not in Ks or d not in Ks or c in forbid or d in forbid or c == x or d == x: continue
                if must_use is not None and must_use not in (a, b, c, d): continue
                if (op, a, b, m) in seen: continue
                seen.add((op, a, b, m)); out.append((1, [(x, (op, a, b)), (m, S1[m])]))
    return out

def _direct_pairs(x, k, Ks, limit):
    m = x - k
    if m >= k and m in Ks: yield ("+", k, m, m)
    if k > x:
        m = k - x
        if m in Ks: yield ("-", k, m, m)
    if k > 1 and x % k == 0:
        m = x // k
        if m >= k and m in Ks: yield ("*", k, m, m)
    if k > x and k % x == 0:
        m = k // x
        if m > 1 and m in Ks: yield ("/", k, m, m)

def _two_pairs(x, k, Ks, S1, limit):
    m = x - k
    if m > 0 and m not in Ks and m in S1: yield ("+", k, m, m)
    if k > x:
        m = k - x
        if m not in Ks and m in S1: yield ("-", k, m, m)
    m = x + k
    if m <= limit and m not in Ks and m in S1: yield ("-", m, k, m)
    if k > 1:
        if x % k == 0:
            m = x // k
            if m not in Ks and m in S1: yield ("*", k, m, m)
        if k % x == 0 and k // x > 1:
            m = k // x
            if m not in Ks and m in S1: yield ("/", k, m, m)
        m = x * k
        if m <= limit and m not in Ks and m in S1: yield ("/", m, k, m)

def bas_search(x, Kl, Ks, S1, limit, depth=3, beam=60, max_out=6, forbid=frozenset(), deadline=None):
    """Bounded bidirectional search. Backward frontier: values m that would let x be produced by one more op;
    forward side: K (0 nodes) and S1 (1 node). Meets in the middle; frontier ranked + pruned (beam); chains reconstructed.
    Returns [(n_new_nodes, [(value,(op,a,b)), ...])] sorted by n_new_nodes (definition of x first)."""
    results = []; Ksorted = sorted(Kl); seen = {x}; frontier = [(x, [])]
    def split_meet(need, chain):
        for dv in divisors(need):
            if dv <= 1 or dv >= need: continue
            e = need // dv
            if e < dv: break
            a_new = 0 if dv in Ks else (1 if dv in S1 else None)
            b_new = 0 if e in Ks else (1 if e in S1 else None)
            if a_new is None or b_new is None: continue
            ch = chain + [(need, ("*", dv, e))]
            for val, new in ((dv, a_new), (e, b_new)):
                if new: ch.append((val, S1[val]))
            results.append((len(chain) + 1 + a_new + b_new, ch))
    for d in range(1, depth + 1):
        nxt = {}
        for need, chain in frontier:
            if deadline and time.time() > deadline: break
            if d >= 1 and need > 3: split_meet(need, chain)
            for op, a, b, m in inverse_steps(need, Ksorted, Ks, limit):
                if m in forbid or m in seen or m == x: continue
                ch = chain + [(need, (op, a, b))]
                if m in Ks: results.append((len(ch), ch))
                elif m in S1:
                    c, e = S1[m][1], S1[m][2]
                    if c in Ks and e in Ks and c not in forbid and e not in forbid:
                        results.append((len(ch) + 1, ch + [(m, S1[m])]))
                elif d < depth and m not in nxt: nxt[m] = ch
        if not nxt: break
        def h(m):
            i = bisect.bisect_left(Ksorted, m); near = min([abs(m - Ksorted[j]) for j in (i - 1, i) if 0 <= j < len(Ksorted)] or [m])
            return min(naf_weight(m), 1 + naf_weight(near) if near else 1)
        ranked = sorted(nxt.items(), key=lambda kv: (h(kv[0]), kv[0]))[:beam]
        for m, _ in ranked: seen.add(m)
        frontier = [(m, ch) for m, ch in ranked]
    results.sort(key=lambda r: r[0])
    return results[:max_out]

# ---------------------------------------------------------------- seeded, randomisable repair planner (subclass; Engine F untouched)
class SeededPlanner(FactorPlanner):
    """Engine F's cost model, but starting from an already-built partial DAG; recipe ties broken by an rng."""
    def __init__(self, puz, kept_order, defs, time_limit=5.0, rng=None, depth=None, near=None, splits=None):
        super().__init__(puz.sv, puz.targets, puz.limit, time_limit, None)
        for v in kept_order:
            op, a, b = defs[v]; self.ins.append((op, a, b, v)); self.K.add(v)
        self.U = set(puz.targets) - self.K
        self.rng = rng
        if depth: self.DEPTH = depth
        if near: self.NEAR = near
        if splits: self.SPLITS = splits
    def ensure(self, v):
        if v in self.K: return
        if time.time() > self.stop: raise Abort()
        self.Kl = [a for a in self.K if a > 1]
        if self.rng is not None: self.Kl.sort(); self.rng.shuffle(self.Kl)
        kind, *arg = self.cost(v, self.DEPTH, {})[1]
        old = self.pin
        try:
            if kind == "naf":
                t = arg[0]; need = sorted({p for p, _ in t})
                self.pin = old | {1 << p for p in need}
                for p in need: self.ensure_pow(p)
                acc = 1 << t[0][0]
                for p, sg in t[1:]:
                    self.pin = old | {1 << q for q in need} | {acc}
                    acc = self.emit("+" if sg > 0 else "-", acc, 1 << p)
            elif kind == "mul2":
                self.pin = old | {arg[0]}; self.ensure(arg[0])
                self.pin = old | {arg[0], arg[1]}; self.ensure(arg[1]); self.emit("*", arg[0], arg[1])
            else:
                self.pin = old | {arg[0]}; self.ensure(arg[1])
                self.emit({"mul": "*", "div": "/", "add": "+", "sub": "-"}[kind], arg[0], arg[1])
        finally:
            self.pin = old
    def repair(self, noise=0.0):
        try:
            while self.U:
                self.Kl = [a for a in self.K if a > 1]; memo = {}
                if noise and self.rng is not None:
                    key = lambda x: (self.cost(x, self.SCAN_DEPTH, memo)[0] + self.rng.random() * noise, x)
                else:
                    key = lambda x: (self.cost(x, self.SCAN_DEPTH, memo)[0], x)
                self.ensure(min(sorted(self.U), key=key))
        except (Abort, RecursionError):
            return None
        return self.ins
    def build_values(self, values):
        try:
            for v in values: self.ensure(v)
        except (Abort, RecursionError):
            return None
        return self.ins

def state_from_planner_ins(puz, ins, extra_roots=()):
    if ins is None: return None
    defs = {}
    for op, a, b, r in ins:
        if r not in puz.leaves and r not in defs: defs[r] = (op, a, b)
    return DagState.build(puz, defs, extra_roots)

def apply_chain(state, chain, extra_roots=()):
    """Replace/add definitions from a derivation chain; prune; None if cyclic."""
    nd = dict(state.defs)
    for val, d in chain: nd[val] = d
    return DagState.build(state.puz, nd, extra_roots)

def known_pool(state, exclude):
    """Values usable as operands when redefining `exclude` (a set of values that must NOT be used)."""
    return [v for v in list(state.puz.leaves) + state.order if v not in exclude and v > 0]
```
:::

::: {#e13b6e1f .cell .markdown papermill="{\"duration\":4.451e-3,\"end_time\":\"2026-11-26T14:58:48.72177+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:48.717319+00:00\",\"status\":\"completed\"}" tags="[]"}
## SBL-04 · engines: **WPD**, **CCED**, **LNS+SA**, **BAS**, **PEE**, **RISO**
:::

::: {#52ceb143 .cell .code execution_count="12" execution="{\"iopub.execute_input\":\"2026-11-26T14:58:48.732504Z\",\"iopub.status.busy\":\"2026-11-26T14:58:48.732243Z\",\"iopub.status.idle\":\"2026-11-26T14:58:48.803183Z\",\"shell.execute_reply\":\"2026-11-26T14:58:48.802303Z\"}" papermill="{\"duration\":7.9212e-2,\"end_time\":\"2026-11-26T14:58:48.805305+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:48.726093+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# ===== SBL-04: research engines — WPD, CCED, LNS+SA, BAS, PEE, RISO (each: propose candidates, never touches the champion) =====
import collections, math

def _fwd_for(state):
    return FwdSet(state.puz.limit, [v for v in state.puz.leaves if v > 0] + list(state.order))

def _pool_for(state, fwd, exclude):
    leaves, defs = state.puz.leaves, state.defs
    Kl = [k for k in fwd.K if k not in exclude and (k in leaves or k in defs)]
    return Kl, set(Kl)

def try_redefine(state, v, rng, fwd, merge=False, hub=None, cap=24, two=True):
    """Whole-program move: give node v a different definition built from OTHER parts of the DAG; prune; return best new state."""
    puz = state.puz; excl = set(state.descendants(v))
    if merge: excl |= state.exclusive_subtree(v)
    if hub is not None: excl.add(hub)
    Kl, Ks = _pool_for(state, fwd, excl)
    cands = derive_candidates(v, Kl, Ks, fwd.S1, puz.limit, allow_two=two)
    old = state.defs[v]; rng.shuffle(cands); best = None; tries = 0
    for nnew, chain in cands[:cap * 3]:
        if chain[0][1] == old: continue
        s2 = apply_chain(state, chain)
        if s2 is not None and (best is None or len(s2) < len(best)): best = s2
        tries += 1
        if best is not None and len(best) < len(state) and tries >= cap: break
    return best

def regen_subtree(state, v, rng, secs=3.0):
    """Remove v's dependency subtree (+ dependants) and regenerate with a randomised Engine-F cost model."""
    puz = state.puz; gone = set(state.exclusive_subtree(v)) | state.descendants(v)
    roots = [t for t in puz.unc if t in state.defs and t not in gone]
    kept = toposort(puz.leaves, state.defs, roots)
    if kept is None: return None
    pl = SeededPlanner(puz, kept, state.defs, secs, rng, depth=rng.choice([2, 3, 3, 4]), near=rng.choice([3, 4, 6]), splits=rng.choice([4, 6, 9]))
    return state_from_planner_ins(puz, pl.repair(noise=rng.choice([0, 0.5, 1.5])))

def polish(state, rng, max_nodes=30, cap=8, deadline=None):
    cur = state; fwd = _fwd_for(cur)
    nodes = list(cur.order); rng.shuffle(nodes)
    for v in nodes[:max_nodes]:
        if deadline and time.time() > deadline: break
        if v not in cur.defs: continue
        s2 = try_redefine(cur, v, rng, fwd, cap=cap)
        if s2 is not None and len(s2) < len(cur): cur = s2; fwd = _fwd_for(cur)
    return cur

def _result(best, pool, events, iters, capped, extra=None):
    d = {"best": best, "pool": pool, "events": events, "iters": iters, "capped": capped}
    if extra: d.update(extra)
    return d

# ============================================================== 1. WPD — Whole-Program DAG Surgery
def engine_wpd(puz, base, rng, cfg, deadline, pop=None):
    iters = cfg.get("iters", 60); cur = best = base; fwd = _fwd_for(cur)
    tabu = {cur.signature()}; events = []; pool = {}; done = 0; capped = False
    W = cfg.get("weights", {"redef": 5, "merge": 2, "hub": 2, "regen": 1})
    for it in range(iters):
        if time.time() > deadline: capped = True; break
        done += 1
        rule = rng.choices(list(W), weights=list(W.values()))[0]
        nodes = list(cur.order)
        if not nodes: break
        tg = [t for t in puz.unc if t in cur.defs]
        v = rng.choice(tg) if (tg and rng.random() < 0.5) else rng.choice(nodes)
        if rule == "redef": new = try_redefine(cur, v, rng, fwd)
        elif rule == "merge": new = try_redefine(cur, v, rng, fwd, merge=True)
        elif rule == "hub":
            u = cur.users(); hubs = [h for h in nodes if len(u.get(h, ())) >= 3]
            if not hubs: events.append({"rule": "hub", "ok": False, "saved": 0}); continue
            h = rng.choice(hubs); users = [x for x in u[h] if x in cur.defs]
            new = try_redefine(cur, rng.choice(users), rng, fwd, hub=h)
        else: new = regen_subtree(cur, v, rng, secs=min(3.0, max(0.2, deadline - time.time())))
        if new is None: events.append({"rule": rule, "ok": False, "saved": 0}); continue
        saved = len(cur) - len(new)
        if saved > 0 or (saved == 0 and new.signature() not in tabu):
            if saved > 0:
                events.append({"rule": rule, "ok": True, "saved": saved, "ex": f"node {v}: {cur.defs.get(v)} -> {new.defs.get(v)}"})
                fwd = _fwd_for(new)
            else: events.append({"rule": rule + "_plateau", "ok": False, "saved": 0})
            tabu.add(new.signature()); cur = new
            if len(cur) < len(best): best = cur
            pool[cur.signature()] = cur
        else: events.append({"rule": rule, "ok": False, "saved": min(0, saved)})
    return _result(best, sorted(pool.values(), key=len)[:4], events, done, capped)

# ============================================================== 2. CCED — Cross-Target Common Expression Discovery
def helper_library(puz, state, extra=(), cap=150):
    K = set(puz.leaves) | set(state.order); T = sorted(puz.unc); lib = {}
    fwd = _fwd_for(state); Ks = fwd.Ks; S1 = fwd.S1
    def add(h, kind):
        if 1 < h <= puz.limit and h not in K: lib.setdefault(h, kind)
    for i, a in enumerate(T):
        for b in T[i + 1:]:
            g = math.gcd(a, b)
            if g > 1:
                add(g, "gcd")
                if g < a: add(a // g, "cofactor")
                if g < b: add(b // g, "cofactor")
            add(b - a, "diff")
        for v in state.order:
            g = math.gcd(a, v)
            if 1 < g < a: add(g, "gcd_node")
            if v != a and a % v == 0: add(a // v, "quot_node")
    cnt = collections.Counter()
    for t in T:
        for p, _ in smooth_factor(t):
            if p < 2 ** 16: cnt[p] += 1
    for p, c in cnt.items():
        if c >= 2: add(p, "sharedprime")
    for h in extra: add(h, "archive")
    def potential(h):
        S = 0
        for t in T:
            if (t - h) in Ks or (h - t) in Ks or (t + h) in Ks or (t % h == 0 and t // h in Ks) or (t % h == 0 and t // h in S1): S += 1
        return S
    ranked = sorted(lib, key=lambda h: (-potential(h), naf_weight(h), h))
    return [(h, lib[h]) for h in ranked[:cap]]

def _uses_of_helper(v, h, Ks, S1h, limit):
    out = []
    c = v - h
    if c > 0 and c in Ks: out.append(("+", h, c))
    c = h - v
    if c > 0 and c in Ks: out.append(("-", h, c))
    c = v + h
    if c <= limit and c in Ks: out.append(("-", c, h))
    if h > 1 and v % h == 0 and (v // h) in Ks: out.append(("*", h, v // h))
    if v > 1 and h % v == 0 and (h // v) > 1 and (h // v) in Ks: out.append(("/", h, h // v))
    c = v * h
    if h > 1 and c <= limit and c in Ks: out.append(("/", c, h))
    return out

def try_helper(state, h, rng, secs=2.0):
    puz = state.puz
    pl = SeededPlanner(puz, state.order, state.defs, secs, rng)
    ins = pl.build_values([h])
    if ins is None: return None
    cur = state_from_planner_ins(puz, ins, extra_roots=[h])
    if cur is None or h not in cur.defs: return None
    K = set(puz.leaves) | set(cur.order)
    order = sorted([v for v in state.order if v in cur.defs], key=lambda v: -len(state.exclusive_subtree(v)))
    S1h = {}
    for k in K:
        if k + h <= puz.limit: S1h.setdefault(k + h, ("+", k, h))
        if k * h <= puz.limit: S1h.setdefault(k * h, ("*", k, h))
        if abs(k - h) > 0: S1h.setdefault(abs(k - h), ("-", max(k, h), min(k, h)))
    for v in order:
        if v == h or v not in cur.defs: continue
        desc = cur.descendants(v); Ks = {k for k in K if k in cur.defs or k in puz.leaves} - desc
        opts = [[(v, d)] for d in _uses_of_helper(v, h, Ks, S1h, puz.limit) if d != cur.defs[v] and d[1] not in desc and d[2] not in desc]
        if v in puz.tset_unc:
            for k in Ks:
                for m, dd in ((v - k, ("+", k, None)), (v + k, ("-", None, k)), (k - v, ("-", k, None))):
                    if m in S1h and m not in Ks and m > 0 and S1h[m][1] in Ks | {h} and S1h[m][2] in Ks | {h}:
                        a, b = dd[1] if dd[1] is not None else m, dd[2] if dd[2] is not None else m
                        if a not in desc and b not in desc: opts.append([(v, (dd[0], a, b)), (m, S1h[m])])
        best = None
        for chain in opts[:12]:
            nd = dict(cur.defs)
            for val, d in chain: nd[val] = d
            s2 = DagState.build(puz, nd, extra_roots=[h])
            if s2 is not None and h in s2.defs and (best is None or len(s2) < len(best)): best = s2
        if best is not None and len(best) <= len(cur): cur = best
    final = DagState.build(puz, cur.defs)
    return final if final is not None and len(final) < len(state) else None

def engine_cced(puz, base, rng, cfg, deadline, pop=None):
    iters = cfg.get("iters", 15); cur = best = base; events = []; done = 0; capped = False
    extra = [v for p in (pop or []) for v in p if v not in puz.leaves][:200] if pop else []
    for h, kind in helper_library(puz, cur, extra=extra, cap=cfg.get("lib_cap", 150))[: max(iters * 4, iters)]:
        if done >= iters: break
        if time.time() > deadline: capped = True; break
        if h in cur.defs: continue
        done += 1
        new = try_helper(cur, h, rng, secs=min(2.0, max(0.2, deadline - time.time())))
        if new is not None:
            events.append({"rule": f"helper_{kind}", "ok": True, "saved": len(cur) - len(new), "ex": f"helper {h} ({kind})"})
            cur = new
            if len(cur) < len(best): best = cur
        else: events.append({"rule": f"helper_{kind}", "ok": False, "saved": 0})
    return _result(best, [best] if best is not base else [], events, done, capped)

# ============================================================== 3. LNS + Simulated Annealing
def _ancestors(state, t):
    seen, st = set(), [t]
    while st:
        x = st.pop()
        if x in seen or x not in state.defs: continue
        seen.add(x); st += [state.defs[x][1], state.defs[x][2]]
    return seen

def lns_destroy(state, rng, kind):
    puz = state.puz; T = [t for t in puz.unc if t in state.defs]; n = len(T)
    if n == 0: return None, set()
    if kind == "radical":
        u = state.users(); hubs = [v for v in state.order if v not in puz.tset_unc and len(u.get(v, ())) >= 2]
        roots = hubs[: max(1, len(hubs) * 2 // 3)] if hubs else []
        R = set(T)
    else:
        if kind == "small": k = rng.randint(1, min(3, n))
        elif kind == "medium": k = 1
        elif kind == "large": k = rng.randint(min(5, n), min(20, n))
        else: k = rng.randint(max(1, n // 2), max(1, int(n * 0.75)))
        seed = rng.choice(T)
        if kind in ("medium", "large") and rng.random() < 0.6:     # cluster by shared dependencies
            A = _ancestors(state, seed)
            order = sorted(T, key=lambda t: (-len(A & _ancestors(state, t)), rng.random()))
            R = set(order[: (3 if kind == "medium" else k)])
        else: R = set(rng.sample(T, k))
        roots = [t for t in T if t not in R]
    kept = toposort(puz.leaves, state.defs, roots)
    return kept, R

def engine_lns(puz, base, rng, cfg, deadline, pop=None):
    iters = cfg.get("iters", 8); T0, T1 = cfg.get("T0", 1.2), cfg.get("T1", 0.15)
    cur = best = base; visited = {base.signature()}; pool = {}; events = []; stagn = restarts = done = 0; capped = False
    kinds = cfg.get("kinds", {"small": 3, "medium": 3, "large": 3, "structural": 1.5, "radical": 1})
    for it in range(iters):
        if time.time() > deadline: capped = True; break
        done += 1; T = T0 * (T1 / T0) ** (it / max(1, iters - 1))
        kind = rng.choices(list(kinds), weights=list(kinds.values()))[0]
        kept, R = lns_destroy(cur, rng, kind)
        if kept is None: events.append({"rule": f"lns_{kind}", "ok": False, "saved": 0}); continue
        pl = SeededPlanner(puz, kept, cur.defs, min(cfg.get("repair_secs", 4.0), max(0.2, deadline - time.time())), rng,
                           depth=rng.choice([2, 3, 3, 4]), near=rng.choice([3, 4, 6, 8]), splits=rng.choice([4, 6, 9]))
        cand = state_from_planner_ins(puz, pl.repair(noise=rng.choice([0, 0, 0.7, 1.5])))
        if cand is None: events.append({"rule": f"lns_{kind}", "ok": False, "saved": 0}); continue
        sig = cand.signature()
        if sig in visited: events.append({"rule": f"lns_{kind}_dup", "ok": False, "saved": 0}); continue
        visited.add(sig)
        if len(cand) <= len(cur) + 1: cand = polish(cand, rng, max_nodes=cfg.get("polish_nodes", 20), cap=6, deadline=deadline)
        delta = len(cand) - len(cur)
        if delta <= 0 or rng.random() < math.exp(-delta / max(T, 1e-6)): cur = cand
        if len(cand) < len(best):
            events.append({"rule": f"lns_{kind}", "ok": True, "saved": len(best) - len(cand), "ex": f"{kind}: destroyed {len(R)} targets"})
            best = cand; stagn = 0
        else:
            stagn += 1; events.append({"rule": f"lns_{kind}", "ok": False, "saved": 0})
        if len(cand) <= len(best) + 2: pool[sig] = cand
        if stagn >= cfg.get("restart_after", 4):
            cur = best if rng.random() < 0.7 or not pool else rng.choice(sorted(pool.values(), key=len)[:4]); stagn = 0; restarts += 1
    return _result(best, sorted(pool.values(), key=len)[:4], events, done, capped, {"restarts": restarts})

# ============================================================== 4. BAS — Bidirectional Arithmetic Search
def engine_bas(puz, base, rng, cfg, deadline, pop=None):
    iters = cfg.get("iters", 15); depth, beam = cfg.get("depth", 3), cfg.get("beam", 60)
    cur = best = base; fwd = _fwd_for(cur); events = []; done = 0; capped = False
    nodes = list(cur.order); rng.shuffle(nodes); nodes.sort(key=lambda v: (v not in puz.tset_unc))
    for v in nodes:
        if done >= iters: break
        if time.time() > deadline: capped = True; break
        if v not in cur.defs: continue
        done += 1
        desc = cur.descendants(v)
        Kl, Ks = _pool_for(cur, fwd, desc)
        res = bas_search(v, Kl, Ks, fwd.S1, puz.limit, depth=depth, beam=beam, forbid=desc, deadline=deadline)
        bnew = None
        for nn, chain in res:
            if chain[0][1] == cur.defs[v]: continue
            s2 = apply_chain(cur, chain)
            if s2 is not None and (bnew is None or len(s2) < len(bnew)): bnew = s2
        if bnew is not None and len(bnew) < len(cur):
            events.append({"rule": "bas_rederive", "ok": True, "saved": len(cur) - len(bnew), "ex": f"{v}: {cur.defs[v]} -> {bnew.defs.get(v)}"})
            cur = bnew; best = cur; fwd = _fwd_for(cur)
        else: events.append({"rule": "bas_rederive", "ok": False, "saved": 0})
    return _result(best, [], events, done, capped)

def bas_construct(puz, rng, cfg, deadline):
    """Fresh, independent constructive solver: each step uses bidirectional search to find the cheapest target
    derivation from what exists; targets with no short chain fall back to Engine F's cost model for ONE target."""
    depth, beam = cfg.get("depth", 2), cfg.get("beam", 30)
    defs = {}; order = []; fwd = FwdSet(puz.limit, [v for v in puz.leaves if v > 0]); U = set(puz.unc)
    t_stop = time.time() + cfg.get("construct_secs", 8.0)
    def add_chain(chain):
        for val, d in reversed(chain):
            if val not in fwd.Ks: defs[val] = d; order.append(val); fwd.add(val); U.discard(val)
    while U and time.time() < min(deadline, t_stop):
        best = None
        for t in sorted(U):
            res = bas_search(t, fwd.K, fwd.Ks, fwd.S1, puz.limit, depth=depth, beam=beam, max_out=1, deadline=deadline)
            if res and (best is None or res[0][0] < best[0]): best = (res[0][0], res[0][1])
        if best is None or best[0] > cfg.get("max_chain", 3): break
        add_chain(best[1])
    kept = [v for v in order]
    pl = SeededPlanner(puz, kept, defs, max(1.0, deadline - time.time()), rng)
    return state_from_planner_ins(puz, pl.repair())

# ============================================================== 6. PEE — Program Evolution Engine
def _helpers(state): return frozenset(v for v in state.order if v not in state.puz.tset_unc)

def _dist(a, b):
    A, B = _helpers(a), _helpers(b)
    return 1.0 - len(A & B) / max(1, len(A | B))

def crossover(A, B, rng):
    puz = A.puz; child = {}
    def adopt(v, prim, sec):
        st = [v]
        while st:
            x = st.pop()
            if x in puz.leaves or x in child: continue
            d = prim.defs.get(x) or sec.defs.get(x)
            if d is None: return False
            child[x] = d; st += [d[1], d[2]]
        return True
    T = list(puz.unc); rng.shuffle(T)
    for t in T:
        prim, sec = (A, B) if rng.random() < 0.5 else (B, A)
        if not adopt(t, prim, sec): return None
    return DagState.build(puz, child)

def rebuild_with(A, B, rng):
    """Rebuild A's targets starting from a random subset of B's intermediates (closure) — structural transplant."""
    puz = A.puz; hs = [v for v in B.order if v not in puz.tset_unc]
    if not hs: return None
    roots = rng.sample(hs, max(1, len(hs) // 2))
    kept = toposort(puz.leaves, B.defs, roots)
    if kept is None: return None
    pl = SeededPlanner(puz, kept, B.defs, 4.0, rng, depth=rng.choice([2, 3, 3]), near=rng.choice([3, 4, 6]))
    return state_from_planner_ins(puz, pl.repair(noise=rng.choice([0, 0.7])))

def select_diverse(pop, k):
    pop = sorted({s.signature(): s for s in pop}.values(), key=len)
    if len(pop) <= k: return pop
    chosen = [pop[0]]
    while len(chosen) < k:
        nxt = max((s for s in pop if s not in chosen), key=lambda s: 10 * min(_dist(s, c) for c in chosen) - (len(s) - len(pop[0])))
        chosen.append(nxt)
    return chosen

def engine_pee(puz, base, rng, cfg, deadline, pop=None):
    gens, psize, slack = cfg.get("iters", 10), cfg.get("pop_size", 6), cfg.get("slack", 0.08)
    P = [base]
    for ins in (pop or []):
        s = DagState.from_ins(puz, ins)
        if s is not None: P.append(s)
    events = []; best = base; done = 0; capped = False
    while len(P) < 3 and time.time() < deadline:                 # seed diversity from the champion itself
        kept, R = lns_destroy(base, rng, rng.choice(["medium", "large", "structural"]))
        if kept is None: break
        c = state_from_planner_ins(puz, SeededPlanner(puz, kept, base.defs, 3.0, rng, depth=rng.choice([2, 3, 4]), near=rng.choice([3, 6, 8])).repair(noise=1.5))
        if c is not None: P.append(c)
        else: break
    for g in range(gens):
        if time.time() > deadline: capped = True; break
        done += 1; op = rng.choice(["cross", "cross", "transplant", "mutate"]); child = None
        a, b = rng.choice(P), rng.choice(P)
        try:
            if op == "cross" and a is not b: child = crossover(a, b, rng)
            elif op == "transplant" and a is not b: child = rebuild_with(a, b, rng)
            else:
                kept, R = lns_destroy(a, rng, rng.choice(["small", "medium", "large"]))
                if kept is not None: child = state_from_planner_ins(puz, SeededPlanner(puz, kept, a.defs, 3.0, rng, depth=rng.choice([2, 3, 4])).repair(noise=rng.choice([0, 0.7])))
        except Exception:
            child = None
        if child is None: events.append({"rule": f"pee_{op}", "ok": False, "saved": 0}); continue
        child = polish(child, rng, max_nodes=12, cap=5, deadline=deadline) if len(child) <= len(best) + 2 else child
        if len(child) < len(best):
            events.append({"rule": f"pee_{op}", "ok": True, "saved": len(best) - len(child), "ex": f"{op} child {len(child)}"}); best = child
        else: events.append({"rule": f"pee_{op}", "ok": False, "saved": 0})
        P.append(child)
        P = select_diverse([s for s in P if len(s) <= len(best) * (1 + slack) + 1], psize) or [best]
    return _result(best, [s for s in P if s is not best][:4] + ([best] if best is not base else []), events, done, capped, {"pop": len(P)})

# ============================================================== 5. RISO — as an engine: rescue candidates that failed allocation
def engine_riso(puz, base, rng, cfg, deadline, pop=None):
    cands = [base]
    for ins in (pop or []):
        s = DagState.from_ins(puz, ins)
        if s is not None: cands.append(s)
    cands = sorted({s.signature(): s for s in cands}.values(), key=len)
    return _result(cands[0], cands[1:5], [], len(cands), False, {"riso_tries": cfg.get("tries", 200)})

ENGINES = {"wpd": engine_wpd, "cced": engine_cced, "lns": engine_lns, "bas": engine_bas, "pee": engine_pee, "riso": engine_riso}
```
:::

::: {#8acfb78d .cell .markdown papermill="{\"duration\":5.739e-3,\"end_time\":\"2026-11-26T14:58:48.815902+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:48.810163+00:00\",\"status\":\"completed\"}" tags="[]"}
## SBL-04b · additional engines: **CP-SAT** (OR-Tools subproblem solver) & **E-Graph** (equality saturation)
:::

::: {#b2e5ec58 .cell .code execution_count="13" execution="{\"iopub.execute_input\":\"2026-11-26T14:58:48.828988Z\",\"iopub.status.busy\":\"2026-11-26T14:58:48.828504Z\",\"iopub.status.idle\":\"2026-11-26T14:58:48.894029Z\",\"shell.execute_reply\":\"2026-11-26T14:58:48.89304Z\"}" papermill="{\"duration\":7.3827e-2,\"end_time\":\"2026-11-26T14:58:48.895853+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:48.822026+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# ===== SBL-04b: OR-Tools CP-SAT Subproblem Optimizer & Equality-Saturation E-Graph Optimizer =====
try:
    from ortools.sat.python import cp_model as _cp_model
    HAS_ORTOOLS = True
except Exception:
    _cp_model = None
    HAS_ORTOOLS = False

# ============================================================== 7. CP-SAT — Subproblem Addition-Chain / Operation Synthesizer
def _cpsat_solve_cluster(puz, base_vals, cluster_targets, max_steps, time_limit_s):
    """Formulates a bounded-step arithmetic DAG synthesis problem over `base_vals` to cover `cluster_targets`
    using OR-Tools CP-SAT (inspired by Abbas & Gustafsson 2023 addition-sequence ILP/CP formulations).
    Returns list of (op, a, b, res) or None."""
    if not HAS_ORTOOLS or not cluster_targets:
        return None
    # Restrict base pool to positive values <= limit that are <= max(cluster_targets)*4 (keeps domain compact & fast)
    max_t = max(cluster_targets)
    pool = sorted({v for v in base_vals if 0 < v <= min(puz.limit, max(max_t * 2, max_t + 1000))})
    # Ensure 1 is present if derivable so addition chains always have a unit generator
    extra_init = []
    if 1 not in pool:
        pos = [v for v in puz.sv if v > 0]
        if pos:
            pool = sorted(set(pool) | {1})
            extra_init.append(("/", pos[0], pos[0], 1))
    if len(pool) > 28:
        # Keep starting leaves, powers of two, and values closest to / dividing cluster_targets
        must = set(puz.sv) | {1}
        scored = sorted(
            [v for v in pool if v not in must],
            key=lambda v: min(
                [0 if (t % v == 0 or v % t == 0) else abs(t - v) / max(1, t) for t in cluster_targets]
            )
        )
        pool = sorted(must | set(scored[: max(4, 28 - len(must))]))

    B = len(pool)
    S = max_steps
    N = B + S
    ub = min(puz.limit, max_t * 2 + 1)
    if ub <= 0:
        return None

    model = _cp_model.CpModel()
    val = [model.NewConstant(pool[i]) if i < B else model.NewIntVar(1, ub, f"v_{i}") for i in range(N)]
    used = [model.NewBoolVar(f"used_{k}") for k in range(S)]

    # Symmetry breaking: active steps form a prefix and have non-decreasing values
    for k in range(S - 1):
        model.Add(used[k] >= used[k + 1])

    ops = ["+", "-", "*"]
    step_choices = []
    for k in range(S):
        idx = B + k
        choices = []
        # Dummy inactive option (when used[k] == 0)
        b_idle = model.NewBoolVar(f"idle_{k}")
        model.Add(b_idle == used[k].Not())
        model.Add(val[idx] == 1).OnlyEnforceIf(b_idle)

        for op in ops:
            for i in range(idx):
                j_start = i if op in ("+", "*") else 0
                for j in range(j_start, idx):
                    if i == j and op == "-":
                        continue
                    # Prune trivial identity ops (x * 1 or 1 * x)
                    if op == "*" and ((i < B and pool[i] == 1) or (j < B and pool[j] == 1)):
                        continue
                    lit = model.NewBoolVar(f"s{k}_{op}_{i}_{j}")
                    choices.append((lit, op, i, j))
                    if op == "+":
                        model.Add(val[idx] == val[i] + val[j]).OnlyEnforceIf(lit)
                    elif op == "-":
                        model.Add(val[idx] == val[i] - val[j]).OnlyEnforceIf(lit)
                    elif op == "*":
                        model.AddMultiplicationEquality(val[idx], [val[i], val[j]]).OnlyEnforceIf(lit)
        model.AddExactlyOne([b_idle] + [c[0] for c in choices])
        step_choices.append(choices)

    # Every target in cluster_targets must equal either a base value or an active step's output
    for t in cluster_targets:
        if t in pool:
            continue
        if t > ub:
            return None
        hits = []
        for k in range(S):
            h = model.NewBoolVar(f"hit_{t}_{k}")
            model.Add(val[B + k] == t).OnlyEnforceIf(h)
            model.AddImplication(h, used[k])
            hits.append(h)
        model.AddAtLeastOne(hits)

    model.Minimize(sum(used))
    solver = _cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.2, float(time_limit_s))
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 2026
    status = solver.Solve(model)
    if status not in (_cp_model.OPTIMAL, _cp_model.FEASIBLE):
        return None

    solved_vals = [solver.Value(val[i]) for i in range(N)]
    ins = list(extra_init)
    for k in range(S):
        if solver.Value(used[k]) == 0:
            continue
        for lit, op, i, j in step_choices[k]:
            if solver.Value(lit):
                a, b, r = solved_vals[i], solved_vals[j], solved_vals[B + k]
                if alu(op, a, b) == r and 0 < r <= puz.limit:
                    ins.append((op, a, b, r))
                break
    return ins

def engine_cpsat(puz, base, rng, cfg, deadline, pop=None):
    """Selects small clusters of targets (by shared factors or numeric proximity), solves for a shorter
    shared addition/multiplication chain via OR-Tools CP-SAT, and splices the result into the DAG."""
    if not HAS_ORTOOLS:
        return _result(base, [], [{"rule": "cpsat_unavailable", "ok": False, "saved": 0}], 0, False)
    iters = cfg.get("iters", 3)
    cluster_sz = cfg.get("cluster_size", 4)
    max_steps = cfg.get("max_steps", 6)
    solver_secs = cfg.get("solver_secs", 5.0)
    cur = best = base
    events = []
    pool = {}
    done = 0
    capped = False

    T = [t for t in puz.unc if t in cur.defs]
    if not T:
        return _result(base, [], [], 0, False)

    for it in range(iters):
        if time.time() > deadline:
            capped = True
            break
        done += 1
        seed_t = rng.choice(T)
        # Cluster by shared GCD / ratio or closeness to seed_t
        ranked = sorted(
            T,
            key=lambda t: (
                0 if t == seed_t else (1 if math.gcd(t, seed_t) > 1 else 2),
                abs(t - seed_t),
                rng.random(),
            ),
        )
        cluster = ranked[: min(cluster_sz, len(ranked))]
        # Remove cluster targets and their exclusive subtrees to expose the base DAG
        gone = set()
        for t in cluster:
            gone |= cur.exclusive_subtree(t)
        roots = [t for t in T if t not in gone]
        kept = toposort(puz.leaves, cur.defs, roots)
        if kept is None:
            events.append({"rule": "cpsat_cluster", "ok": False, "saved": 0})
            continue
        base_vals = set(puz.sv) | set(kept)
        rem_time = min(solver_secs, max(0.3, deadline - time.time()))
        chain_ins = _cpsat_solve_cluster(puz, base_vals, cluster, max_steps=max_steps, time_limit_s=rem_time)
        if not chain_ins:
            events.append({"rule": "cpsat_cluster", "ok": False, "saved": 0})
            continue
        nd = {v: cur.defs[v] for v in kept}
        for op, a, b, r in chain_ins:
            if r not in puz.leaves and r not in nd:
                nd[r] = (op, a, b)
        cand = DagState.build(puz, nd)
        if cand is not None and len(cand) < len(cur):
            saved = len(cur) - len(cand)
            events.append({"rule": "cpsat_cluster", "ok": True, "saved": saved, "ex": f"cluster {cluster} -> saved {saved}"})
            cur = cand
            if len(cur) < len(best):
                best = cur
            pool[cur.signature()] = cur
        else:
            events.append({"rule": "cpsat_cluster", "ok": False, "saved": 0})

    return _result(best, sorted(pool.values(), key=len)[:4], events, done, capped)

# ============================================================== 8. E-Graph — Equality Saturation & Minimum-Cost Extraction
class _EGraph:
    """Lightweight value-aware E-Graph for arithmetic DAGs with union-find congruence closure
    and bounded algebraic rewrite saturation (commutativity, associativity, distributivity, factoring)."""
    def __init__(self, limit):
        self.limit = limit
        self.parent = {}          # eclass_id -> canonical eclass_id
        self.eclass_val = {}      # canonical eclass_id -> exact integer value
        self.eclass_nodes = {}    # canonical eclass_id -> set of enodes: ("leaf", v) or (op, c1, c2)
        self.hashcons = {}        # enode -> eclass_id
        self._next_id = 0

    def find(self, c):
        while self.parent[c] != c:
            self.parent[c] = self.parent[self.parent[c]]
            c = self.parent[c]
        return c

    def _new_eclass(self, val):
        cid = self._next_id
        self._next_id += 1
        self.parent[cid] = cid
        self.eclass_val[cid] = val
        self.eclass_nodes[cid] = set()
        return cid

    def add_leaf(self, v):
        enode = ("leaf", v)
        if enode in self.hashcons:
            return self.find(self.hashcons[enode])
        cid = self._new_eclass(v)
        self.eclass_nodes[cid].add(enode)
        self.hashcons[enode] = cid
        return cid

    def add_op(self, op, c1, c2):
        c1, c2 = self.find(c1), self.find(c2)
        if op in ("+", "*") and c1 > c2:
            c1, c2 = c2, c1
        v1, v2 = self.eclass_val[c1], self.eclass_val[c2]
        val = alu(op, v1, v2)
        if not (0 < val <= self.limit):
            return None
        enode = (op, c1, c2)
        if enode in self.hashcons:
            return self.find(self.hashcons[enode])
        cid = self._new_eclass(val)
        self.eclass_nodes[cid].add(enode)
        self.hashcons[enode] = cid
        return cid

    def union(self, c1, c2):
        r1, r2 = self.find(c1), self.find(c2)
        if r1 == r2:
            return r1
        if len(self.eclass_nodes[r1]) < len(self.eclass_nodes[r2]):
            r1, r2 = r2, r1
        self.parent[r2] = r1
        self.eclass_nodes[r1] |= self.eclass_nodes[r2]
        del self.eclass_nodes[r2]
        return r1

    def rebuild(self):
        changed = True
        while changed:
            changed = False
            new_hc = {}
            for cid in list(self.eclass_nodes.keys()):
                if self.find(cid) != cid:
                    continue
                updated = set()
                for enode in self.eclass_nodes[cid]:
                    if enode[0] == "leaf":
                        canon = enode
                    else:
                        op, a, b = enode
                        ca, cb = self.find(a), self.find(b)
                        if op in ("+", "*") and ca > cb:
                            ca, cb = cb, ca
                        canon = (op, ca, cb)
                    updated.add(canon)
                    if canon in new_hc and self.find(new_hc[canon]) != self.find(cid):
                        self.union(new_hc[canon], cid)
                        changed = True
                    else:
                        new_hc[canon] = self.find(cid)
                self.eclass_nodes[self.find(cid)] = updated
            self.hashcons = new_hc

    def total_enodes(self):
        return sum(len(ns) for cid, ns in self.eclass_nodes.items() if self.find(cid) == cid)

    def saturate(self, max_iters=3, max_enodes=1500, deadline=None):
        """Apply bounded algebraic equivalences:
        1. Value-equivalence merging (same evaluated integer -> merged e-class)
        2. Associativity: (a+b)+c <-> a+(b+c), (a*b)*c <-> a*(b*c)
        3. Distributivity & Factoring: a*b + a*c <-> a*(b+c), a*b - a*c <-> a*(b-c)
        4. Double / halving identities: a + a <-> 2*a, (a*b)/b <-> a
        """
        for _ in range(max_iters):
            if deadline and time.time() > deadline:
                break
            if self.total_enodes() >= max_enodes:
                break
            before = self.total_enodes()

            # Merge e-classes that evaluate to the exact same integer
            by_val = {}
            for cid in list(self.eclass_nodes.keys()):
                if self.find(cid) != cid:
                    continue
                v = self.eclass_val[cid]
                if v in by_val:
                    self.union(by_val[v], cid)
                else:
                    by_val[v] = cid

            snap = {cid: list(ns) for cid, ns in self.eclass_nodes.items() if self.find(cid) == cid}
            for cid, ns in snap.items():
                if self.total_enodes() >= max_enodes:
                    break
                for enode in ns:
                    if enode[0] == "leaf":
                        continue
                    op, a, b = enode
                    a, b = self.find(a), self.find(b)

                    # Associativity: (x op y) op z -> x op (y op z)
                    if op in ("+", "*"):
                        for sub in snap.get(a, ()):
                            if sub[0] == op:
                                x, y = self.find(sub[1]), self.find(sub[2])
                                yz = self.add_op(op, y, b)
                                if yz is not None:
                                    xyz = self.add_op(op, x, yz)
                                    if xyz is not None:
                                        self.union(cid, xyz)

                    # Distributivity: a * (x +/- y) -> a*x +/- a*y
                    if op == "*":
                        for factor, other in ((a, b), (b, a)):
                            for sub in snap.get(other, ()):
                                if sub[0] in ("+", "-"):
                                    x, y = self.find(sub[1]), self.find(sub[2])
                                    fx = self.add_op("*", factor, x)
                                    fy = self.add_op("*", factor, y)
                                    if fx is not None and fy is not None:
                                        dist = self.add_op(sub[0], fx, fy)
                                        if dist is not None:
                                            self.union(cid, dist)

                    # Factoring: (x*y) +/- (x*z) -> x * (y +/- z)
                    if op in ("+", "-"):
                        mul_a = [s for s in snap.get(a, ()) if s[0] == "*"]
                        mul_b = [s for s in snap.get(b, ()) if s[0] == "*"]
                        for ma in mul_a[:6]:
                            for mb in mul_b[:6]:
                                sa = (self.find(ma[1]), self.find(ma[2]))
                                sb = (self.find(mb[1]), self.find(mb[2]))
                                common = set(sa) & set(sb)
                                for x in common:
                                    y = sa[1] if sa[0] == x else sa[0]
                                    z = sb[1] if sb[0] == x else sb[0]
                                    yz = self.add_op(op, y, z)
                                    if yz is not None:
                                        fac = self.add_op("*", x, yz)
                                        if fac is not None:
                                            self.union(cid, fac)

            self.rebuild()
            if self.total_enodes() == before:
                break

    def extract_dag(self, puz, target_cids):
        """Greedy bottom-up shared-cost extraction: iteratively picks the e-node that unlocks
        a pending e-class using already-extracted e-classes (0 extra cost) or minimal subtree cost."""
        # Compute minimum tree cost per e-class via Bellman-Ford fixed point
        cost = {}
        best_node = {}
        for cid in list(self.eclass_nodes.keys()):
            rc = self.find(cid)
            for enode in self.eclass_nodes[rc]:
                if enode[0] == "leaf":
                    cost[rc] = 0
                    best_node[rc] = enode
        changed = True
        while changed:
            changed = False
            for cid in list(self.eclass_nodes.keys()):
                rc = self.find(cid)
                for enode in self.eclass_nodes[rc]:
                    if enode[0] == "leaf":
                        continue
                    op, a, b = enode
                    ra, rb = self.find(a), self.find(b)
                    if ra in cost and rb in cost:
                        c = 1 + cost[ra] + (0 if rb == ra else cost[rb])
                        if c < cost.get(rc, 10**9):
                            cost[rc] = c
                            best_node[rc] = (op, ra, rb)
                            changed = True

        # Now extract with sharing bonus: any already-selected e-class has cost 0!
        selected_defs = {}
        ready = {self.find(cid) for cid in self.eclass_nodes if self.find(cid) in cost and cost[self.find(cid)] == 0}

        def build_class(rc):
            rc = self.find(rc)
            if rc in ready:
                return self.eclass_val[rc]
            # Pick enode minimizing marginal cost given `ready`
            cand_nodes = []
            for enode in self.eclass_nodes[rc]:
                if enode[0] == "leaf":
                    continue
                op, a, b = enode
                ra, rb = self.find(a), self.find(b)
                if ra not in cost or rb not in cost:
                    continue
                marg = (0 if ra in ready else cost[ra]) + (0 if (rb in ready or rb == ra) else cost[rb])
                cand_nodes.append((marg, op, ra, rb))
            if not cand_nodes:
                return None
            _, op, ra, rb = min(cand_nodes, key=lambda x: x[0])
            va = build_class(ra)
            vb = build_class(rb)
            if va is None or vb is None:
                return None
            v = self.eclass_val[rc]
            if v not in puz.leaves and v not in selected_defs:
                selected_defs[v] = (op, va, vb)
            ready.add(rc)
            return v

        for tc in target_cids:
            if build_class(tc) is None:
                return None
        return DagState.build(puz, selected_defs)

def engine_egraph(puz, base, rng, cfg, deadline, pop=None):
    """Equality-saturation engine: loads the champion DAG (plus diverse archive DAGs if available)
    into an E-Graph, saturates algebraic rewrites, and extracts a minimum-cost shared DAG."""
    sat_iters = cfg.get("sat_iters", 3)
    max_enodes = cfg.get("max_enodes", 1500)
    eg = _EGraph(puz.limit)

    val_to_cid = {}
    for v in puz.sv:
        val_to_cid[v] = eg.add_leaf(v)

    def ingest_dag(dag):
        for v in dag.order:
            op, a, b = dag.defs[v]
            ca = val_to_cid.get(a) or eg.add_leaf(a)
            cb = val_to_cid.get(b) or eg.add_leaf(b)
            cid = eg.add_op(op, ca, cb)
            if cid is not None:
                if v in val_to_cid:
                    eg.union(val_to_cid[v], cid)
                val_to_cid[v] = eg.find(cid)

    ingest_dag(base)
    for ins in (pop or [])[:2]:
        s = DagState.from_ins(puz, ins)
        if s is not None:
            ingest_dag(s)

    eg.rebuild()
    eg.saturate(max_iters=sat_iters, max_enodes=max_enodes, deadline=deadline)

    target_cids = [eg.find(val_to_cid[t]) for t in puz.unc if t in val_to_cid]
    if len(target_cids) != len(puz.unc):
        return _result(base, [], [{"rule": "egraph_extract", "ok": False, "saved": 0}], 1, False)

    extracted = eg.extract_dag(puz, target_cids)
    if extracted is not None:
        extracted = polish(extracted, rng, max_nodes=15, cap=6, deadline=deadline)

    events = []
    if extracted is not None and len(extracted) < len(base):
        saved = len(base) - len(extracted)
        events.append({"rule": "egraph_extract", "ok": True, "saved": saved, "ex": f"enodes={eg.total_enodes()} saved={saved}"})
        return _result(extracted, [extracted], events, 1, False, {"enodes": eg.total_enodes()})
    events.append({"rule": "egraph_extract", "ok": False, "saved": 0})
    return _result(base, [], events, 1, False, {"enodes": eg.total_enodes()})

ENGINES.update({"cpsat": engine_cpsat, "egraph": engine_egraph})
```
:::

::: {#fdcff351 .cell .markdown papermill="{\"duration\":4.342e-3,\"end_time\":\"2026-11-26T14:58:48.905042+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:48.9007+00:00\",\"status\":\"completed\"}" tags="[]"}
## SBL-05 · infrastructure: tracker, champion store, archive, rule DB, checkpoint, budget, profiler, graph visualiser
:::

::: {#f1bc9914 .cell .code execution_count="14" execution="{\"iopub.execute_input\":\"2026-11-26T14:58:48.915237Z\",\"iopub.status.busy\":\"2026-11-26T14:58:48.914949Z\",\"iopub.status.idle\":\"2026-11-26T14:58:48.954168Z\",\"shell.execute_reply\":\"2026-11-26T14:58:48.953443Z\"}" papermill="{\"duration\":4.6941e-2,\"end_time\":\"2026-11-26T14:58:48.956205+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:48.909264+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# ===== SBL-05: research infrastructure — tracker, champion store, archive, rule DB, checkpoint, budget, profiler, visualizer =====
import csv, pickle, platform
try: import psutil
except Exception: psutil = None

def atomic_write(path, text):
    path = Path(path); tmp = path.with_suffix(path.suffix + f".tmp{os.getpid()}")
    with open(tmp, "w", encoding="utf-8", newline="") as f: f.write(text); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)

def rss_mb():
    try: return psutil.Process().memory_info().rss / 2**20 if psutil else 0.0
    except Exception: return 0.0

# ------------------------------------------------------------ Experiment Tracker
class Tracker:
    FIELDS = ["exp_id", "phase", "engine", "config", "puzzle_id", "seed", "start_len", "cand_len", "saved", "runtime", "valid", "structural", "improved_global", "cand_hash", "capped", "status"]
    def __init__(self, path): self.path = Path(path); self.n = sum(1 for _ in open(self.path)) if self.path.exists() else 0
    def new_id(self): self.n += 1; return f"E{SESSION_ID}-{self.n:05d}"
    def log(self, rec):
        with open(self.path, "a", encoding="utf-8") as f: f.write(json.dumps(rec, default=str) + "\n")
        md_append(f"EXP {rec['exp_id']} | {rec['phase']} | {rec['engine']:<4} | {rec['puzzle_id']} | seed={rec['seed']} | {rec['start_len']}->{rec['cand_len']} "
                  f"(saved {rec['saved']}) | {rec['runtime']:.1f}s | valid={rec['valid']} | improved_global={rec['improved_global']} | {rec.get('status','')}")
    def load(self): return [json.loads(l) for l in open(self.path)] if self.path.exists() else []

# ------------------------------------------------------------ Rewrite Rule Database
class RuleDB:
    def __init__(self, path): self.path = Path(path); self.d = json.load(open(path)) if self.path.exists() else {}
    def update(self, events):
        for e in events:
            r = self.d.setdefault(e["rule"], {"ok": 0, "fail": 0, "saved": 0, "examples": []})
            if e.get("ok"): r["ok"] += 1; r["saved"] += e.get("saved", 0); r["examples"] = (r["examples"] + [e.get("ex", "")])[-5:]
            else: r["fail"] += 1
    def save(self): atomic_write(self.path, json.dumps(self.d, indent=1))
    def table(self):
        rows = [(k, v["ok"], v["fail"], v["saved"]) for k, v in sorted(self.d.items(), key=lambda kv: -kv[1]["saved"])]
        return pd.DataFrame(rows, columns=["rule", "successes", "failures", "instructions_saved"])

# ------------------------------------------------------------ Champion store (immutable baseline, merge-safe, never regresses)
class ChampionStore:
    def __init__(self, puzzles, state_dir):
        self.P, self.dir = puzzles, Path(state_dir); self.progs = {}; self.source = {}
        self.canon = self.dir / "champion" / "champion_best.csv"
        self.immutable = self.dir / "champion" / "champion_baseline_IMMUTABLE.csv"
        self._dirty = False; self._last_save = 0.0
    @staticmethod
    def read_csv(path):
        out = {}
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                try: out[row["id"]] = json.loads(row["program"])
                except Exception: pass
        return out
    def offer(self, pid, prog, src):
        """Accept prog only if the REAL VM validates it and it is strictly shorter than the current champion."""
        puz = self.P.get(pid)
        if puz is None or prog is None: return False
        cur = self.progs.get(pid)
        if cur is not None and len(prog) >= len(cur): return False
        if not vm_ok(puz, prog): return False
        self.progs[pid] = [list(i) for i in prog]; self.source[pid] = src; self._dirty = True
        return True
    def total(self): return sum(len(p) for p in self.progs.values())
    def load(self, paths):
        loaded = {}
        for p in paths:
            if p and os.path.exists(p):
                try: d = self.read_csv(p)
                except Exception as e: log(f"  ! could not read {p}: {e}"); continue
                n_ok = sum(self.offer(i, pr, f"file:{p}") for i, pr in d.items() if i in self.P)
                loaded[str(p)] = (len(d), n_ok)
        return loaded
    def save(self, force=False, tag=""):
        """Merge-safe atomic save: ids that exist on disk but are not in memory are preserved; shorter-valid wins per id."""
        if not (self._dirty or force): return False
        merged = dict(self.progs)
        for path in (self.canon,):
            if path.exists():
                for i, pr in self.read_csv(path).items():
                    if i not in merged: merged[i] = pr
                    elif i in self.P and len(pr) < len(merged[i]) and vm_ok(self.P[i], pr): merged[i] = pr
        ids = sorted(merged)
        text = "id,program\r\n" + "".join(f'{i},"{json.dumps(merged[i], separators=(",", ":")).replace(chr(34), chr(34) * 2)}"\r\n' for i in ids)
        atomic_write(self.canon, text)
        if not self.immutable.exists():
            try:
                with open(self.immutable, "x", newline="") as f: f.write(text)
            except FileExistsError: pass
        tot = sum(len(merged[i]) for i in ids)
        if tag or force:
            atomic_write(self.dir / "champion_history" / f"best_{tot}_{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}{('_' + tag) if tag else ''}.csv", text)
        self._dirty = False; self._last_save = time.time(); return True
    def maybe_save(self, every=3.0):
        if self._dirty and time.time() - self._last_save >= every: self.save()

# ------------------------------------------------------------ Candidate archive (structurally diverse, VM-verified only)
class Archive:
    def __init__(self, puzzles, state_dir, k): self.P, self.dir, self.k = puzzles, Path(state_dir) / "archive", k
    def _path(self, pid): return self.dir / f"{pid}.json"
    def entries(self, pid):
        p = self._path(pid)
        try: return json.load(open(p)) if p.exists() else []
        except Exception: return []
    def progs(self, pid): return [e["prog"] for e in self.entries(pid)]
    def add(self, pid, prog, tag=""):
        puz = self.P[pid]
        if not prog or not vm_ok(puz, prog): return False          # no unverified program ever enters the archive
        h = prog_hash(prog); ents = self.entries(pid)
        if any(e["hash"] == h for e in ents): return False
        ents.append({"hash": h, "len": len(prog), "prog": prog, "tag": tag})
        if len(ents) > self.k:
            states = {}
            for e in ents:
                ins = prog_to_ins(puz, e["prog"]); s = DagState.from_ins(puz, ins) if ins else None
                if s is not None: states[e["hash"]] = s
            keep = select_diverse(list(states.values()), self.k)
            keepsig = {s.signature() for s in keep}
            ents = [e for e in ents if e["hash"] in states and states[e["hash"]].signature() in keepsig][: self.k] or ents[: self.k]
        atomic_write(self._path(pid), json.dumps(ents)); return True
    def add_unalloc(self, pid, ins):
        p = Path(STATE_DIR) / "unalloc" / f"{pid}.json"
        cur = json.load(open(p)) if p.exists() else []
        cur = sorted(cur + [ins], key=len)[:4]; atomic_write(p, json.dumps(cur))
    def unalloc(self, pid):
        p = Path(STATE_DIR) / "unalloc" / f"{pid}.json"
        return json.load(open(p)) if p.exists() else []

# ------------------------------------------------------------ Checkpoint / recovery
class Checkpoint:
    def __init__(self, path): self.path = Path(path); self.d = {"round": 0, "plan": [], "done": [], "aro": {}, "history": []}
    def load(self):
        if self.path.exists():
            try: self.d = json.load(open(self.path)); return True
            except Exception as e: log(f"  ! checkpoint unreadable ({e}); starting fresh")
        return False
    def save(self): atomic_write(self.path, json.dumps(self.d))

# ------------------------------------------------------------ Compute budget manager
class Budget:
    def __init__(self, total_secs, cap): self.t0, self.total, self.cap = time.time(), total_secs, cap
    def left(self): return self.total - (time.time() - self.t0)
    def exp_cap(self): return max(1.0, min(self.cap, self.left()))
    def mem_ok(self): return rss_mb() < MEM_LIMIT_MB

# ------------------------------------------------------------ Puzzle profiler
def profile_puzzle(puz, champ_len):
    T = puz.unc; n = max(1, len(T))
    smooth = sum(1 for t in T if max([p for p, _ in smooth_factor(t)] or [1]) < 2 ** 20) / n
    gp = sum(1 for i, a in enumerate(T) for b in T[i + 1:] if math.gcd(a, b) > 1000)
    rd = min([abs(a - b) / max(a, b) for i, a in enumerate(T) for b in T[i + 1:]] or [1.0])
    bits = sum(t.bit_length() for t in T) / n
    bucket = f"{'gcd' if gp >= 3 else 'nogcd'}|{'smooth' if smooth > 0.3 else 'rough'}|{'big' if len(T) >= 20 else 'small'}"
    return {"id": puz.id, "n_unc": len(T), "n_start": len(puz.sv), "bits": round(bits, 1), "smooth_frac": round(smooth, 2), "gcd_pairs": gp,
            "min_rel_diff": round(rd, 6), "champ_len": champ_len, "per_target": round(champ_len / n, 2), "gap_to_floor": champ_len - len(T), "bucket": bucket}

# ------------------------------------------------------------ Program graph visualizer
def graph_report(state, top=5):
    u = state.users(); fan = sorted(((len(u.get(v, ())), v) for v in state.order), reverse=True)[:top]
    hub = [(f, v) for f, v in fan if f >= 2]
    return (f"nodes={len(state)} depth={state.depth()} targets={len(state.puz.unc)} helpers={len(_helpers(state))} "
            f"leaves_used={sum(1 for v in state.puz.leaves if v in u)} bottlenecks(fanout,value)={hub}")

def write_dot(state, path):
    lines = ["digraph G {", " rankdir=LR; node [shape=box,fontsize=9];"]
    for v in state.puz.leaves: lines.append(f' "{v}" [style=filled,fillcolor=lightgrey];')
    for v in state.order:
        op, a, b = state.defs[v]; col = "gold" if v in state.puz.tset_unc else "white"
        lines.append(f' "{v}" [label="{v}\\n{op}",style=filled,fillcolor={col}]; "{a}" -> "{v}"; "{b}" -> "{v}";')
    lines.append("}"); atomic_write(path, "\n".join(lines)); return path

def plot_dag(state, path, show=False):
    try:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    except Exception: return None
    depth = {v: 0 for v in state.puz.leaves}; cols = collections.defaultdict(list)
    for v in state.order:
        _, a, b = state.defs[v]; depth[v] = 1 + max(depth[a], depth[b])
    for v, d in depth.items(): cols[d].append(v)
    pos = {v: (d, i - len(cols[d]) / 2) for d, vs in cols.items() for i, v in enumerate(sorted(vs))}
    fig, ax = plt.subplots(figsize=(11, 6))
    for v in state.order:
        for o in state.defs[v][1:]: ax.plot([pos[o][0], pos[v][0]], [pos[o][1], pos[v][1]], lw=0.4, c="#999999", zorder=1)
    ax.scatter([pos[v][0] for v in pos], [pos[v][1] for v in pos], s=[40 if v in state.puz.tset_unc else 12 for v in pos],
               c=["gold" if v in state.puz.tset_unc else ("lightgrey" if v in state.puz.leaves else "tab:blue") for v in pos], zorder=2, edgecolors="k", linewidths=0.3)
    ax.set_title(f"{state.puz.id}: {len(state)} instructions (gold=target, blue=helper, grey=start)"); ax.axis("off")
    fig.savefig(path, dpi=110, bbox_inches="tight"); plt.close(fig); return path
```
:::

::: {#753317df .cell .markdown papermill="{\"duration\":4.212e-3,\"end_time\":\"2026-11-26T14:58:48.965093+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:48.960881+00:00\",\"status\":\"completed\"}" tags="[]"}
## SBL-06 · worker, **Adaptive Research Orchestrator**, research loop, evaluation protocol, replay
:::

::: {#bfc608bb .cell .code execution_count="15" execution="{\"iopub.execute_input\":\"2026-11-26T14:58:48.975642Z\",\"iopub.status.busy\":\"2026-11-26T14:58:48.975291Z\",\"iopub.status.idle\":\"2026-11-26T14:58:49.023917Z\",\"shell.execute_reply\":\"2026-11-26T14:58:49.023064Z\"}" papermill="{\"duration\":5.6248e-2,\"end_time\":\"2026-11-26T14:58:49.025723+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:48.969475+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# ===== SBL-06: experiment worker, Adaptive Research Orchestrator (ARO), research loop, evaluation protocol, replay =====
def stable_seed(*parts): return int(hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)

def exp_worker(task):
    """Runs ONE engine on ONE puzzle from the immutable champion program. Pure function of the task (replayable)."""
    t0 = time.time(); eng = task["engine"]; row = task["row"]
    rec = dict(exp_id=task["exp_id"], phase=task["phase"], engine=eng, config=json.dumps(task["cfg"], sort_keys=True), puzzle_id=row["id"], seed=task["seed"],
               start_len=len(task["base_prog"]), cand_len=None, saved=0, runtime=0.0, valid=False, structural="", improved_global=False, cand_hash="", capped=False, status="")
    out = {"rec": rec, "prog": None, "pool_progs": [], "events": [], "unalloc": []}
    try:
        puz = Puzzle(row); base_ins = prog_to_ins(puz, task["base_prog"])
        base = DagState.from_ins(puz, base_ins) if base_ins is not None else None
        if base is None: rec["status"] = "base_unsupported"
        elif not puz.unc: rec["status"] = "trivial"
        else:
            rng = random.Random(task["seed"]); deadline = t0 + task["cap"]; cfg = task["cfg"]
            res = ENGINES[eng](puz, base, rng, cfg, deadline, task.get("pop"))
            if eng == "bas" and cfg.get("construct") and time.time() < deadline:
                c = bas_construct(puz, random.Random(task["seed"] + 1), cfg, deadline)
                if c is not None:
                    res["pool"] = list(res["pool"]) + [c]
                    if len(c) < len(res["best"]): res["best"] = c
            out["events"] = res["events"]; rec["capped"] = bool(res["capped"])
            cands = sorted({s.signature(): s for s in [res["best"]] + list(res["pool"])}.values(), key=len)
            tries = cfg.get("riso_tries", 24) if eng == "riso" else 24
            best_state = res["best"]; got = None
            for s in cands:
                if len(s) >= rec["start_len"] and got is not None: break
                prog, info = materialize(puz, s, random.Random(task["seed"] + 7), tries)
                if prog is None:
                    if len(s) < rec["start_len"]: out["unalloc"].append(s.ins())
                    continue
                if got is None: got = (prog, s)
                elif len(out["pool_progs"]) < 3 and prog_hash(prog) != prog_hash(got[0]): out["pool_progs"].append(prog)
                if len(out["pool_progs"]) >= 3: break
            rec["status"] = "ok"
            if got is not None:
                prog, s = got; rec["valid"] = True; rec["cand_len"] = len(prog); rec["cand_hash"] = prog_hash(prog)
                if len(prog) < rec["start_len"]: rec["saved"] = rec["start_len"] - len(prog); out["prog"] = prog
                hb, hs = _helpers(base), _helpers(s)
                rec["structural"] = f"nodes {len(base)}->{len(s)}; helpers +{len(hs - hb)}/-{len(hb - hs)}; events_ok={sum(1 for e in res['events'] if e.get('ok'))}/{len(res['events'])}"
            else:
                rec["cand_len"] = len(best_state); rec["status"] = "no_valid_candidate" if len(best_state) < rec["start_len"] else "no_improvement"
            rec["iters"] = res["iters"]
    except Exception as e:
        rec["status"] = f"error:{type(e).__name__}:{e}"[:200]; out["traceback"] = traceback.format_exc()[-1500:]
    rec["runtime"] = round(time.time() - t0, 3); rec["rss_mb"] = round(rss_mb(), 1)
    if task.get("save_replay") or rec["saved"] > 0:
        try: atomic_write(STATE_DIR / "replay" / f"{rec['exp_id']}.json", json.dumps({"task": task, "cand_hash": rec["cand_hash"], "cand_len": rec["cand_len"]}))
        except Exception: pass
    return out

# ------------------------------------------------------------ Adaptive Research Orchestrator
class ARO:
    def __init__(self):
        self.arm = {}      # bucket -> arm -> stats ; "*" is global
        self.puz = {}      # pid -> {tries, fail_streak, saved, arms:{arm:count}}
        self.profiles = {}
    @staticmethod
    def _s(): return {"n": 0, "saved": 0, "secs": 0.0, "valid": 0, "improved": 0}
    def _get(self, bucket, arm): return self.arm.setdefault(bucket, {}).setdefault(arm, self._s())
    def reward(self, st): return (st["saved"] / max(st["secs"], 0.1)) if st["n"] else 0.0
    def choose_arm(self, pid, bucket, available, rng):
        ps = self.puz.setdefault(pid, {"tries": 0, "fail_streak": 0, "saved": 0, "arms": {}})
        arms = [a for a in available if not (ps["fail_streak"] >= 2 and ps["arms"].get(a, 0) >= 2)] or list(available)
        if ps["fail_streak"] >= 2 and rng.random() < 0.5:            # stagnation -> different strategy
            arms = sorted(arms, key=lambda a: (ps["arms"].get(a, 0), a))[:2]
        n_b = sum(self._get(bucket, a)["n"] for a in arms) + 1
        rmax = max([self.reward(self._get("*", a)) for a in arms] + [1e-9])
        def ucb(a):
            st = self._get(bucket, a); g = self._get("*", a)
            if st["n"] == 0 and g["n"] == 0: return 1e9 - arms.index(a)           # try every arm once
            mean = 0.5 * self.reward(st) / rmax + 0.5 * self.reward(g) / rmax
            return mean + 0.6 * math.sqrt(math.log(n_b + 1) / (st["n"] + 1))
        return max(arms, key=ucb)
    def priority(self, pid, profile):
        ps = self.puz.get(pid, {"tries": 0, "fail_streak": 0, "saved": 0})
        return max(1, profile["gap_to_floor"]) * (0.7 ** ps["tries"]) * (1 + 0.2 * min(ps["saved"], 5))
    def update(self, pid, bucket, arm, rec):
        for b in (bucket, "*"):
            st = self._get(b, arm); st["n"] += 1; st["saved"] += rec["saved"]; st["secs"] += rec["runtime"]
            st["valid"] += int(bool(rec["valid"])); st["improved"] += int(rec["saved"] > 0)
        ps = self.puz.setdefault(pid, {"tries": 0, "fail_streak": 0, "saved": 0, "arms": {}})
        ps["tries"] += 1; ps["arms"][arm] = ps["arms"].get(arm, 0) + 1; ps["saved"] += rec["saved"]
        ps["fail_streak"] = 0 if rec["saved"] > 0 else ps["fail_streak"] + 1
    def table(self):
        rows = []
        for a in ARMS:
            g = self._get("*", a)
            rows.append(dict(engine=a, runs=g["n"], valid_rate=round(g["valid"] / max(1, g["n"]), 2), improved=g["improved"], instr_saved=g["saved"],
                             secs=round(g["secs"], 1), secs_per_saved=round(g["secs"] / g["saved"], 1) if g["saved"] else None))
        return pd.DataFrame(rows)
    def to_dict(self): return {"arm": self.arm, "puz": self.puz}
    def load(self, d): self.arm, self.puz = d.get("arm", {}), d.get("puz", {})

# ------------------------------------------------------------ main research loop
def _cfg_for(arm):
    c = {"iters": MODE["iters"][arm]}
    if arm == "riso": c["tries"] = c["riso_tries"] = MODE["riso_tries"]
    if arm == "bas": c.update(depth=3, beam=40, construct=(SBL_MODE != "smoke"), construct_secs=8.0, max_chain=3)
    if arm == "lns": c.update(repair_secs=4.0, restart_after=4)
    if arm == "cpsat": c.update(cluster_size=4, max_steps=6, solver_secs=4.0 if SBL_MODE == "smoke" else 12.0)
    if arm == "egraph": c.update(sat_iters=3 if SBL_MODE == "smoke" else 4, max_enodes=1200 if SBL_MODE == "smoke" else 2500)
    return c

def _pop_for(arm, pid):
    if arm == "pee": return [prog_to_ins(PUZ[pid], p) for p in ARCHIVE.progs(pid) if prog_to_ins(PUZ[pid], p)]
    if arm == "cced": return [[e[3] for e in prog_to_ins(PUZ[pid], p)] for p in ARCHIVE.progs(pid)[:3] if prog_to_ins(PUZ[pid], p)]
    if arm == "riso": return ARCHIVE.unalloc(pid)
    return None

def build_task(pid, arm, seed, phase, cap, save_replay=False):
    return {"exp_id": TRACKER.new_id(), "phase": phase, "engine": arm, "cfg": _cfg_for(arm), "row": ROWS[pid], "seed": seed,
            "base_prog": CH.progs[pid], "pop": _pop_for(arm, pid), "cap": cap, "save_replay": save_replay or REPLAY_SAVE_ALL}

def ingest(out, task, commit=True, aro_bucket=None):
    """Main-process validation + champion/archive/tracker/rules/ARO bookkeeping. The champion can only improve."""
    rec = out["rec"]; pid = rec["puzzle_id"]
    if out.get("traceback"): print(f"  ! worker error {rec['exp_id']} {pid}: {rec['status']}\n{out['traceback']}")
    improved = False; before = len(CH.progs[pid])
    if out["prog"] is not None and rec["valid"]:
        if not vm_ok(PUZ[pid], out["prog"]): rec["valid"] = False; rec["status"] = "main_validation_failed"; rec["saved"] = 0
        elif commit: improved = CH.offer(pid, out["prog"], f"{rec['engine']}:{rec['exp_id']}")
        else: improved = len(out["prog"]) < before
    rec["improved_global"] = bool(improved)
    if commit:
        for p in ([out["prog"]] if out["prog"] else []) + out["pool_progs"]: ARCHIVE.add(pid, p, rec["engine"])
        for ins in out["unalloc"]: ARCHIVE.add_unalloc(pid, ins)
        RULES.update(out["events"]); CH.maybe_save()
    TRACKER.log(rec)
    return improved

def make_selection(rnd, k):
    rng = random.Random(stable_seed(BASE_SEED, "sel", rnd)); ids = sorted(PUZ)
    pri = {i: ARO_.priority(i, PROFILES[i]) * (0.6 + 0.8 * rng.random()) for i in ids}
    ranked = sorted(ids, key=lambda i: -pri[i]); k = len(ids) if k is None else min(k, len(ids))
    return ranked[:k]

def run_research(resume=True, rounds=None, total_secs=None):
    global BUDGET
    BUDGET = Budget(total_secs or MODE["total_secs"], MODE["cap"]); rounds = rounds or MODE["rounds"]
    if resume and CKPT.load(): log(f"Resuming from checkpoint: round={CKPT.d['round']} done={len(CKPT.d['done'])} tasks"); ARO_.load(CKPT.d.get("aro", {}))
    start_total = CH.total(); log(f"Research start | champion total = {start_total:,} | rounds={rounds} | budget={BUDGET.total:.0f}s | mode={SBL_MODE}")
    try:
        for rnd in range(CKPT.d["round"], rounds):
            if BUDGET.left() < 5: log("Budget exhausted"); break
            if not BUDGET.mem_ok(): log(f"Memory limit hit ({rss_mb():.0f} MB) — stopping safely"); break
            if CKPT.d["plan"] and CKPT.d.get("plan_round") == rnd: plan = CKPT.d["plan"]; log(f"Round {rnd}: resuming saved plan ({len(plan)} tasks)")
            else:
                sel = make_selection(rnd, MODE["puzzles"]); rng = random.Random(stable_seed(BASE_SEED, "arm", rnd)); plan = []
                for pid in sel:
                    avail = [a for a in ARMS if a != "riso" or ARCHIVE.unalloc(pid)]
                    arm = ARO_.choose_arm(pid, PROFILES[pid]["bucket"], avail, rng)
                    plan.append({"key": f"{rnd}:{pid}:{arm}", "pid": pid, "arm": arm, "seed": stable_seed(BASE_SEED, rnd, pid, arm)})
                CKPT.d.update(plan=plan, plan_round=rnd, done=[]); CKPT.save()
            todo = [p for p in plan if p["key"] not in set(CKPT.d["done"])]
            log(f"Round {rnd}: {len(todo)}/{len(plan)} experiments | arms={dict(collections.Counter(p['arm'] for p in todo))} | champion={CH.total():,}")
            for p in todo:
                if BUDGET.left() < 2 or not BUDGET.mem_ok(): break
                task = build_task(p["pid"], p["arm"], p["seed"], "research", BUDGET.exp_cap())
                out = exp_worker(task) if NUM_WORKERS <= 1 or True else None
                imp = ingest(out, task); ARO_.update(p["pid"], PROFILES[p["pid"]]["bucket"], p["arm"], out["rec"])
                CKPT.d["done"].append(p["key"]); CKPT.d["aro"] = ARO_.to_dict(); CKPT.save()
                if imp: log(f"  ★ IMPROVED {p['pid']} via {p['arm']}: {out['rec']['start_len']} -> {out['rec']['cand_len']} | champion total {CH.total():,}")
            else:
                CKPT.d.update(round=rnd + 1, plan=[], done=[], plan_round=None); CKPT.save()
            CH.save(tag=f"round{rnd}"); RULES.save()
            log(f"Round {rnd} done | champion total {CH.total():,} (start of run {start_total:,}, saved {start_total - CH.total():,}) | RSS {rss_mb():.0f} MB | budget left {BUDGET.left():.0f}s")
    finally:
        CH.save(force=True, tag="final_research"); RULES.save(); CKPT.d["aro"] = ARO_.to_dict(); CKPT.save()
    return start_total - CH.total()

# ------------------------------------------------------------ evaluation protocol (acceptance criteria)
def fixed_subset(k, seed=BASE_SEED):
    ids = sorted(PUZ); rng = random.Random(seed); return sorted(rng.sample(ids, min(k, len(ids))))

def evaluate_engines(subset, engines=ARMS, seed=BASE_SEED):
    """Every engine attacks the SAME frozen champion programs on the SAME fixed real-puzzle subset. Then best candidates are committed."""
    frozen = {pid: [list(i) for i in CH.progs[pid]] for pid in subset}; rows = []; best_found = {}
    log(f"EVAL subset ({len(subset)} real puzzles): {subset}")
    for eng in engines:
        res = []
        t0 = time.time()
        for pid in subset:
            cap = MODE["cap"]
            task = {"exp_id": TRACKER.new_id(), "phase": "eval", "engine": eng, "cfg": _cfg_for(eng), "row": ROWS[pid], "seed": stable_seed(seed, "eval", pid, eng),
                    "base_prog": frozen[pid], "pop": _pop_for(eng, pid), "cap": cap, "save_replay": True}
            out = exp_worker(task); ingest(out, task, commit=False); res.append((task, out))
            if out["prog"] is not None and (pid not in best_found or len(out["prog"]) < len(best_found[pid][0])): best_found[pid] = (out["prog"], eng)
        recs = [o["rec"] for _, o in res]; produced = [r for r in recs if r["status"] in ("ok", "no_valid_candidate") and (r["cand_len"] or 10**9) < r["start_len"]]
        valid = [r for r in recs if r["valid"] and r["saved"] > 0]; saved = sum(r["saved"] for r in recs)
        regress = sum(1 for r in recs if r["valid"] and r["cand_len"] is not None and r["saved"] == 0 and r["cand_len"] > r["start_len"])
        # reproducibility: replay up to 2 improving (else any) experiments with the same seed
        pick = [(t, o) for t, o in res if o["rec"]["saved"] > 0][:2] or res[:2]; repro = []
        for t, o in pick:
            o2 = exp_worker({**t, "exp_id": "REPLAY", "save_replay": False}); repro.append(o2["rec"]["cand_hash"] == o["rec"]["cand_hash"] and o2["rec"]["cand_len"] == o["rec"]["cand_len"])
        rows.append(dict(engine=eng, puzzles=len(recs), proposed_shorter=len(produced), valid_improvements=len(valid),
                         validity_rate=round(len(valid) / max(1, len(produced)), 2) if produced else None, total_saved=saved, avg_saved_per_puzzle=round(saved / max(1, len(recs)), 3),
                         puzzles_improved=len(valid), puzzles_regressed=regress, runtime_s=round(time.time() - t0, 1), reproducible=f"{sum(repro)}/{len(repro)}",
                         errors=sum(1 for r in recs if str(r["status"]).startswith("error"))))
    tab = pd.DataFrame(rows); n_commit = 0
    for pid, (prog, eng) in best_found.items():
        if CH.offer(pid, prog, f"eval:{eng}"): n_commit += 1; ARCHIVE.add(pid, prog, eng)
    CH.save(tag="after_eval")
    log(f"EVAL committed {n_commit} improved puzzle(s) to the champion (champion total now {CH.total():,})")
    return tab

# ------------------------------------------------------------ search replay
def replay_experiment(exp_id):
    p = STATE_DIR / "replay" / f"{exp_id}.json"
    if not p.exists(): return {"exp_id": exp_id, "found": False}
    d = json.load(open(p)); t = d["task"]; t = {**t, "exp_id": "REPLAY", "save_replay": False}
    o = exp_worker(t)
    return {"exp_id": exp_id, "found": True, "match": o["rec"]["cand_hash"] == d["cand_hash"] and o["rec"]["cand_len"] == d["cand_len"], "len": o["rec"]["cand_len"]}
```
:::

::: {#65847123 .cell .markdown papermill="{\"duration\":4.546e-3,\"end_time\":\"2026-11-26T14:58:49.03551+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:49.030964+00:00\",\"status\":\"completed\"}" tags="[]"}
## SBL-07 · load champion (merge-safe), profile puzzles
:::

:::: {#edaf392e .cell .code execution_count="16" execution="{\"iopub.execute_input\":\"2026-11-26T14:58:49.046272Z\",\"iopub.status.busy\":\"2026-11-26T14:58:49.045943Z\",\"iopub.status.idle\":\"2026-11-26T14:58:55.68703Z\",\"shell.execute_reply\":\"2026-11-26T14:58:55.686055Z\"}" papermill="{\"duration\":6.648506,\"end_time\":\"2026-11-26T14:58:55.688545+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:49.040039+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# ===== SBL-07: load puzzles + champion (merge-safe), profile puzzles, wire up infrastructure =====
PUZ = {r["id"]: Puzzle(r) for r in df.to_dict("records")}
ROWS = {r["id"]: r for r in df.to_dict("records")}
CH = ChampionStore(PUZ, STATE_DIR)
loaded = CH.load(champion_candidate_paths())
for src, (n_rows, n_acc) in loaded.items(): log(f"champion source {src}: {n_rows} programs, {n_acc} accepted (VM-validated, shortest wins)")
for r in results:                                              # programs from the baseline run above (if it ran)
    CH.offer(r["id"], r["prog"], f"baseline:{r['winner']}")
missing = [i for i in PUZ if i not in CH.progs]
if missing and FILL_MISSING_WITH_SAMPLE:
    try:
        samp = ChampionStore.read_csv(find_file("sample_submission.csv"))
        for i in missing: CH.offer(i, samp.get(i), "sample_submission(fallback)")
    except Exception as e: log(f"  ! sample_submission fallback unavailable: {e}")
missing = [i for i in PUZ if i not in CH.progs]
assert not missing, f"{len(missing)} puzzles have no valid program (set RUN_BASELINE='always'): {missing[:5]}"
CH.save(force=True, tag="loaded")                              # also writes the write-once IMMUTABLE baseline snapshot
START_TOTAL = CH.total(); FLOOR = sum(len(p.unc) for p in PUZ.values())
log(f"CHAMPION loaded: {len(CH.progs)} puzzles | total = {START_TOTAL:,} | expected {CHAMPION_EXPECTED_SCORE:,}"
    + (f" | MATCH" if (START_TOTAL == CHAMPION_EXPECTED_SCORE and len(PUZ) == 1000) else (" | (subset run: totals are not comparable)" if len(PUZ) != 1000 else f" | WARNING: differs by {START_TOTAL - CHAMPION_EXPECTED_SCORE:+,} — the real 348,494 champion file was not found; place its submission_best.csv in the working dir / CHAMPION_EXTRA_PATHS")))
log(f"Hard floor (>=1 instruction per uncovered target) for these puzzles = {FLOOR:,}; so a total of 1 is mathematically impossible. Champion/floor = {START_TOTAL / max(1, FLOOR):.1f}x")

TRACKER = Tracker(STATE_DIR / "experiments.jsonl"); RULES = RuleDB(STATE_DIR / "rules.json")
ARCHIVE = Archive(PUZ, STATE_DIR, ARCHIVE_SIZE); CKPT = Checkpoint(STATE_DIR / "checkpoint.json"); ARO_ = ARO()
for pid, p in PUZ.items():
    ARCHIVE.add(pid, CH.progs[pid], "champion")                # champion is always archive member #1
PROFILES = {pid: profile_puzzle(PUZ[pid], len(CH.progs[pid])) for pid in PUZ}
prof = pd.DataFrame(PROFILES.values())
log("Puzzle profile buckets:\n" + prof.groupby("bucket").agg(puzzles=("id", "count"), avg_len=("champ_len", "mean"), per_target=("per_target", "mean")).round(1).to_string())
```

::: {.output .stream .stdout}
    [13551.7s] CHAMPION loaded: 1000 puzzles | total = 253,013 | expected 348,494 | WARNING: differs by -95,481 — the real 348,494 champion file was not found; place its submission_best.csv in the working dir / CHAMPION_EXTRA_PATHS
    [13551.7s] Hard floor (>=1 instruction per uncovered target) for these puzzles = 26,898; so a total of 1 is mathematically impossible. Champion/floor = 9.4x
    [13557.8s] Puzzle profile buckets:
                        puzzles  avg_len  per_target
    bucket                                          
    gcd|rough|big            94    352.8        11.7
    gcd|smooth|big          226    182.2         6.1
    gcd|smooth|small         11     37.0         3.4
    nogcd|rough|big         356    391.4        13.0
    nogcd|rough|small         7    115.3         9.1
    nogcd|smooth|big        174    189.4         6.3
    nogcd|smooth|small      132     39.1         4.2
:::
::::

::: {#9e487fcd .cell .markdown papermill="{\"duration\":5.135e-3,\"end_time\":\"2026-11-26T14:58:55.699275+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:55.69414+00:00\",\"status\":\"completed\"}" tags="[]"}
## SBL-08 · acceptance experiment (all engines vs. the same frozen champion, fixed real subset)
:::

:::: {#b794b1c1 .cell .code execution_count="17" execution="{\"iopub.execute_input\":\"2026-11-26T14:58:55.710692Z\",\"iopub.status.busy\":\"2026-11-26T14:58:55.710371Z\",\"iopub.status.idle\":\"2026-11-26T15:00:10.166582Z\",\"shell.execute_reply\":\"2026-11-26T15:00:10.165043Z\"}" papermill="{\"duration\":74.46428,\"end_time\":\"2026-11-26T15:00:10.168418+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:58:55.704138+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# ===== SBL-08: acceptance experiment — every engine vs the SAME frozen champion on a fixed real-puzzle subset =====
EVAL_IDS = fixed_subset(MODE["eval_puzzles"])
EVAL_TABLE = evaluate_engines(EVAL_IDS, engines=ARMS)
print(EVAL_TABLE.to_string(index=False))
md_append("\n**Evaluation table (fixed real-puzzle subset)**\n```text\n" + EVAL_TABLE.to_string(index=False) + "\n```")
EVAL_TABLE.to_csv(STATE_DIR / f"eval_{SESSION_ID}.csv", index=False)
```

::: {.output .stream .stdout}
    [13557.8s] EVAL subset (4 real puzzles): ['scored_0122', 'scored_0328', 'scored_0515', 'scored_0975']
    [13632.3s] EVAL committed 3 improved puzzle(s) to the champion (champion total now 252,952)
    engine  puzzles  proposed_shorter  valid_improvements  validity_rate  total_saved  avg_saved_per_puzzle  puzzles_improved  puzzles_regressed  runtime_s reproducible  errors
       wpd        4                 3                   3           1.00           58                 14.50                 3                  0       19.8          2/2       0
      cced        4                 2                   1           0.50           19                  4.75                 1                  0        1.5          1/1       0
       lns        4                 3                   2           0.67           23                  5.75                 2                  0       29.3          2/2       0
       bas        4                 2                   2           1.00           56                 14.00                 2                  0        0.4          2/2       0
       pee        4                 2                   2           1.00           58                 14.50                 2                  0       21.6          2/2       0
      riso        4                 2                   2           1.00           56                 14.00                 2                  0        0.1          2/2       0
     cpsat        4                 2                   2           1.00           56                 14.00                 2                  0        0.1          2/2       0
    egraph        4                 2                   2           1.00           56                 14.00                 2                  0        1.2          2/2       0
:::
::::

::: {#655534f2 .cell .markdown papermill="{\"duration\":4.617e-3,\"end_time\":\"2026-11-26T15:00:10.178059+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T15:00:10.173442+00:00\",\"status\":\"completed\"}" tags="[]"}
## SBL-09 · adaptive research run (checkpointed)
:::

:::: {#d785fb9b .cell .code execution_count="18" execution="{\"iopub.execute_input\":\"2026-11-26T15:00:10.188891Z\",\"iopub.status.busy\":\"2026-11-26T15:00:10.188564Z\",\"iopub.status.idle\":\"2026-11-26T15:00:31.462412Z\",\"shell.execute_reply\":\"2026-11-26T15:00:31.46138Z\"}" papermill="{\"duration\":21.281415,\"end_time\":\"2026-11-26T15:00:31.464088+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T15:00:10.182673+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# ===== SBL-09: Adaptive research run (ARO allocates engines/puzzles under the compute budget; resumable) =====
saved_total = run_research(resume=True)
print(ARO_.table().to_string(index=False))
print(RULES.table().head(15).to_string(index=False))
log(f"Champion total: start {START_TOTAL:,} -> now {CH.total():,} (saved {START_TOTAL - CH.total():,} in this notebook session)")
```

::: {.output .stream .stdout}
    [13632.3s] Research start | champion total = 252,952 | rounds=1 | budget=900s | mode=smoke
    [13632.3s] Round 0: 4/4 experiments | arms={'wpd': 4} | champion=252,952
    [13653.1s] Round 0 done | champion total 252,952 (start of run 252,952, saved 0) | RSS 331 MB | budget left 879s
    engine  runs  valid_rate  improved  instr_saved  secs secs_per_saved
       wpd     4         0.0         0            0  20.6           None
      cced     0         0.0         0            0   0.0           None
       lns     0         0.0         0            0   0.0           None
       bas     0         0.0         0            0   0.0           None
       pee     0         0.0         0            0   0.0           None
      riso     0         0.0         0            0   0.0           None
     cpsat     0         0.0         0            0   0.0           None
    egraph     0         0.0         0            0   0.0           None
             rule  successes  failures  instructions_saved
            regen          3         9                  47
            redef          3        18                   4
              hub          4         5                   4
            merge          1        13                   1
    regen_plateau          0         3                   0
      hub_plateau          0        10                   0
    redef_plateau          0        24                   0
    merge_plateau          0         7                   0
    [13653.6s] Champion total: start 253,013 -> now 252,952 (saved 61 in this notebook session)
:::
::::

::: {#e5bc8075 .cell .markdown papermill="{\"duration\":4.802e-3,\"end_time\":\"2026-11-26T15:00:31.474263+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T15:00:31.469461+00:00\",\"status\":\"completed\"}" tags="[]"}
## SBL-10 · graph, replay proof, hand-off
:::

:::: {#b05fa883 .cell .code execution_count="19" execution="{\"iopub.execute_input\":\"2026-11-26T15:00:31.485768Z\",\"iopub.status.busy\":\"2026-11-26T15:00:31.484989Z\",\"iopub.status.idle\":\"2026-11-26T15:00:42.332135Z\",\"shell.execute_reply\":\"2026-11-26T15:00:42.331428Z\"}" papermill="{\"duration\":10.854725,\"end_time\":\"2026-11-26T15:00:42.333759+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T15:00:31.479034+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# ===== SBL-10: graph visualisation, replay proof, final results hand-off to the original diagnostics/save cells =====
pid0, st0 = None, None
for _pid in sorted(PUZ):
    _ins = prog_to_ins(PUZ[_pid], CH.progs[_pid])
    _st = DagState.from_ins(PUZ[_pid], _ins) if _ins is not None else None
    if _st is not None:
        pid0, st0 = _pid, _st
        break
if st0 is not None:
    print(pid0, graph_report(st0))
    print("DOT:", write_dot(st0, STATE_DIR / "graphs" / f"{pid0}.dot")); print("PNG:", plot_dag(st0, STATE_DIR / "graphs" / f"{pid0}.png"))
else:
    print("No DAG-convertible program available for graph visualization.")
imp = [r for r in TRACKER.load() if r.get("saved", 0) > 0 and (STATE_DIR / "replay" / f"{r['exp_id']}.json").exists()][:3]
for r in imp: print("REPLAY", replay_experiment(r["exp_id"]))
# hand the (never-regressed) champion to the original Diagnostics + Save cells below
results = [{"id": i, "winner": "SBL-champion", "prog": CH.progs[i], "length": len(CH.progs[i]), "lenF": None, "lenB": None, "secs": 0.0} for i in PUZ]
log(f"hand-off: {len(results)} programs, total {sum(r['length'] for r in results):,}")
```

::: {.output .stream .stdout}
    scored_0001 nodes=430 depth=37 targets=32 helpers=398 leaves_used=2 bottlenecks(fanout,value)=[(23, 2), (18, 6), (16, 9), (14, 4), (13, 3)]
    DOT: sbl_state/graphs/scored_0001.dot
    PNG: sbl_state/graphs/scored_0001.png
    REPLAY {'exp_id': 'E20261126-111256-00001', 'found': True, 'match': True, 'len': 258}
    REPLAY {'exp_id': 'E20261126-111256-00002', 'found': True, 'match': True, 'len': 413}
    REPLAY {'exp_id': 'E20261126-111256-00004', 'found': True, 'match': True, 'len': 166}
    [13664.5s] hand-off: 1000 programs, total 252,952
:::
::::

::: {#ce145317 .cell .markdown papermill="{\"duration\":4.56e-3,\"end_time\":\"2026-11-26T15:00:42.343625+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T15:00:42.339065+00:00\",\"status\":\"completed\"}" tags="[]"}
## Diagnostics
:::

:::: {#7cb4bef7 .cell .code execution_count="20" execution="{\"iopub.execute_input\":\"2026-11-26T15:00:42.354673Z\",\"iopub.status.busy\":\"2026-11-26T15:00:42.354335Z\",\"iopub.status.idle\":\"2026-11-26T15:00:42.44289Z\",\"shell.execute_reply\":\"2026-11-26T15:00:42.442132Z\"}" papermill="{\"duration\":9.6151e-2,\"end_time\":\"2026-11-26T15:00:42.444488+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T15:00:42.348337+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# Diagnostics
res = pd.DataFrame(results).merge(df.drop(columns=["starting_values", "targets"]), on="id")
res["n_targets"] = [len(ast.literal_eval(t)) for t in df.set_index("id").loc[res["id"], "targets"]]
res["F_valid"] = res["lenF"].notna()
res["per_target"] = res["length"] / res["n_targets"]
grp = res["family"] if "family" in res else pd.Series("all", index=res.index)
tab = res.groupby(grp).agg(puzzles=("id", "count"), avg_len=("length", "mean"), per_target=("per_target", "mean"),
                           F_valid=("F_valid", "mean"), F_wins=("winner", lambda w: w.str.startswith("F").mean()),
                           avg_secs=("secs", "mean")).round(2)
if "lower_bound" in res: tab["avg_lower_bound"] = res.groupby(grp)["lower_bound"].mean().round(1)
print(tab.to_string())
both = res.dropna(subset=["lenF", "lenB"])
log(f"Where both engines finished ({len(both)} puzzles): best-F avg={both.lenF.mean():.1f} vs B avg={both.lenB.mean():.1f}")
log(f"TOTAL = {res.length.sum():,} | avg/puzzle = {res.length.mean():.2f} | avg/target = {res.per_target.mean():.2f}")
if len(res) == 1000: log(f"Previous personal best {PREVIOUS_PB:,} -> delta {PREVIOUS_PB - res.length.sum():+,}")
res.drop(columns=["prog"]).to_csv("results_log.csv", index=False)
log("Winner by variant: " + res.winner.value_counts().to_dict().__str__())
```

::: {.output .stream .stdout}
         puzzles  avg_len  per_target  F_valid  F_wins  avg_secs
    all     1000   252.95        8.86      0.0     0.0       0.0
    [13664.6s] Where both engines finished (0 puzzles): best-F avg=nan vs B avg=nan
    [13664.6s] TOTAL = 252,952 | avg/puzzle = 252.95 | avg/target = 8.86
    [13664.6s] Previous personal best 381,810 -> delta +128,858
    [13664.6s] Winner by variant: {'SBL-champion': 1000}
:::
::::

::: {#60a440a8 .cell .markdown papermill="{\"duration\":5.294e-3,\"end_time\":\"2026-11-26T15:00:42.455282+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T15:00:42.449988+00:00\",\"status\":\"completed\"}" tags="[]"}
## Save + verify
:::

:::: {#05ba7aee .cell .code execution_count="21" execution="{\"iopub.execute_input\":\"2026-11-26T15:00:42.46868Z\",\"iopub.status.busy\":\"2026-11-26T15:00:42.468339Z\",\"iopub.status.idle\":\"2026-11-26T15:00:42.908215Z\",\"shell.execute_reply\":\"2026-11-26T15:00:42.907476Z\"}" papermill="{\"duration\":0.448334,\"end_time\":\"2026-11-26T15:00:42.910142+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T15:00:42.461808+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# Merge with best-so-far, re-validate every program, write submission
best = {}
if os.path.exists(BEST_PATH):
    for i, p in pd.read_csv(BEST_PATH).values: best[i] = json.loads(p)
rows = df.set_index("id")
final, improved = {}, 0
for r in results:
    prog, old = r["prog"], best.get(r["id"])
    if old is not None and len(old) <= len(prog):
        row = rows.loc[r["id"]]
        s, t = ast.literal_eval(row.starting_values), ast.literal_eval(row.targets)
        if VM(int(row.registers), int(row.value_limit)).validate_program(s, t, old)[0]: prog = old
    elif old is not None: improved += 1
    final[r["id"]] = prog
out = pd.DataFrame({"id": list(final), "program": [json.dumps(p, separators=(",", ":")) for p in final.values()]})
out.to_csv(OUTPUT_PATH, index=False); out.to_csv(BEST_PATH, index=False)

bad = 0
for i, p in final.items():
    row = rows.loc[i]
    ok = VM(int(row.registers), int(row.value_limit)).validate_program(
        ast.literal_eval(row.starting_values), ast.literal_eval(row.targets), p)[0]
    bad += (not ok)
log(f"Saved {OUTPUT_PATH}: {len(out)} puzzles | score = {sum(map(len, final.values())):,} | invalid = {bad} | improved vs best-so-far = {improved}")
assert bad == 0
```

::: {.output .stream .stdout}
    [13665.0s] Saved submission.csv: 1000 puzzles | score = 252,952 | invalid = 0 | improved vs best-so-far = 0
:::
::::

::: {#ca1c79f4 .cell .markdown papermill="{\"duration\":4.84e-3,\"end_time\":\"2026-11-26T15:00:42.92026+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T15:00:42.91542+00:00\",\"status\":\"completed\"}" tags="[]"}
## SBL-11 · post-save audit (champion preserved, no regression)
:::

:::: {#f8ebc49a .cell .code execution_count="22" execution="{\"iopub.execute_input\":\"2026-11-26T15:00:42.931531Z\",\"iopub.status.busy\":\"2026-11-26T15:00:42.931229Z\",\"iopub.status.idle\":\"2026-11-26T15:00:43.933579Z\",\"shell.execute_reply\":\"2026-11-26T15:00:43.932692Z\"}" papermill="{\"duration\":1.009885,\"end_time\":\"2026-11-26T15:00:43.935036+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T15:00:42.925151+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# ===== SBL-11: post-save audit — original save cell must never have lost anything =====
import csv as _csv
canon = ChampionStore.read_csv(CH.canon); imm = ChampionStore.read_csv(CH.immutable)
bad = [i for i in PUZ if i not in canon or not vm_ok(PUZ[i], canon[i])]
reg = [i for i in imm if i in PUZ and i in canon and len(canon[i]) > len(imm[i])]
assert not bad, f"invalid/missing in canonical champion: {bad[:5]}"
assert not reg, f"REGRESSION vs immutable baseline on {reg[:5]}"
# restore submission_best.csv if the original save cell wrote a smaller (subset) file
disk = ChampionStore.read_csv(BEST_PATH) if os.path.exists(BEST_PATH) else {}
lost = [i for i in canon if i not in disk]
if lost:
    log(f"submission_best.csv had {len(lost)} fewer puzzles than the canonical champion (subset run) — restoring from canonical")
    merged = {**canon, **{i: p for i, p in disk.items() if i in canon and len(p) <= len(canon[i])}}
    atomic_write(BEST_PATH, "id,program\r\n" + "".join(f'{i},"{json.dumps(merged[i], separators=(",", ":")).replace(chr(34), chr(34) * 2)}"\r\n' for i in sorted(merged)))
log(f"AUDIT OK | canonical champion total {sum(map(len, canon.values())):,} over {len(canon)} puzzles | immutable baseline total {sum(map(len, imm.values())):,} | regressions 0")
md_append(f"\n**FINAL STATE** session {SESSION_ID}: champion total {CH.total():,}; experiments logged {TRACKER.n}; files: submission.csv, submission_best.csv, {STATE_DIR}/champion/*, output.md")
```

::: {.output .stream .stdout}
    [13666.1s] AUDIT OK | canonical champion total 252,952 over 1000 puzzles | immutable baseline total 253,013 | regressions 0
:::
::::
