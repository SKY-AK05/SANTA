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
    duration: 16538.228924
    end_time: "2026-11-26T14:25:55.206985+00:00"
    environment_variables: {}
    input_path: \_\_notebook\_\_.ipynb
    output_path: \_\_notebook\_\_.ipynb
    parameters: {}
    start_time: "2026-11-26T09:50:16.978061+00:00"
    version: 2.7.0
---

::: {#63146ac7 .cell .markdown papermill="{\"duration\":3.621e-3,\"end_time\":\"2026-11-26T09:50:19.953937+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T09:50:19.950316+00:00\",\"status\":\"completed\"}" tags="[]"}
# Santa 2026 --- Two-Engine Solver v2

**Engine F (new) --- shared-structure planner.** For each target it picks the cheapest recipe given everything already built:
multiply by a known divisor, divide a known multiple, **delta from the nearest known value** (cluster anchors), split into
**factor pairs** (shared factors), or a power-of-2 / NAF build. Targets are built cheapest-first so intermediates are reused.
The plan is a value-keyed DAG; a linear-scan **register allocator** then maps it onto the 48 registers (no fixed power bank).
Variants run: `dyn` (cheapest-first), `bank` (pre-build primes shared by 2+ targets), `asc`, `desc`.

**Engine B --- your champion, unchanged,** as the safety net. Shortest validated program per puzzle wins.
:::

:::: {#b4dab67c .cell .code execution_count="1" execution="{\"iopub.execute_input\":\"2026-11-26T09:50:19.96089Z\",\"iopub.status.busy\":\"2026-11-26T09:50:19.960486Z\",\"iopub.status.idle\":\"2026-11-26T09:50:21.1304Z\",\"shell.execute_reply\":\"2026-11-26T09:50:21.129529Z\"}" papermill="{\"duration\":1.175875,\"end_time\":\"2026-11-26T09:50:21.132317+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T09:50:19.956442+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
import os, ast, json, time, math
import pandas as pd
from multiprocessing import Pool, cpu_count
from typing import Dict, Any, Tuple, List, Optional, Set

USE_PRACTICE = False    # True -> use practice_puzzles.csv (has family + lower_bound, good for diagnostics)
MAX_PUZZLES  = None     # e.g. 40 for a quick smoke test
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

::: {#e79f38de .cell .markdown papermill="{\"duration\":2.057e-3,\"end_time\":\"2026-11-26T09:50:21.13665+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T09:50:21.134593+00:00\",\"status\":\"completed\"}" tags="[]"}
## VM validator (unchanged)
:::

::: {#75e814ae .cell .code execution_count="2" execution="{\"iopub.execute_input\":\"2026-11-26T09:50:21.142711Z\",\"iopub.status.busy\":\"2026-11-26T09:50:21.142398Z\",\"iopub.status.idle\":\"2026-11-26T09:50:21.155584Z\",\"shell.execute_reply\":\"2026-11-26T09:50:21.154629Z\"}" papermill="{\"duration\":1.8586e-2,\"end_time\":\"2026-11-26T09:50:21.157286+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T09:50:21.1387+00:00\",\"status\":\"completed\"}" tags="[]"}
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

::: {#ccbfc70a .cell .markdown papermill="{\"duration\":2.063e-3,\"end_time\":\"2026-11-26T09:50:21.161526+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T09:50:21.159463+00:00\",\"status\":\"completed\"}" tags="[]"}
## Engine B --- champion (unchanged)
:::

::: {#96dbe0d3 .cell .code execution_count="3" execution="{\"iopub.execute_input\":\"2026-11-26T09:50:21.167419Z\",\"iopub.status.busy\":\"2026-11-26T09:50:21.16712Z\",\"iopub.status.idle\":\"2026-11-26T09:50:21.215606Z\",\"shell.execute_reply\":\"2026-11-26T09:50:21.21456Z\"}" papermill="{\"duration\":5.3847e-2,\"end_time\":\"2026-11-26T09:50:21.217417+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T09:50:21.16357+00:00\",\"status\":\"completed\"}" tags="[]"}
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

::: {#76a19d06 .cell .code execution_count="4" execution="{\"iopub.execute_input\":\"2026-11-26T09:50:21.223574Z\",\"iopub.status.busy\":\"2026-11-26T09:50:21.223257Z\",\"iopub.status.idle\":\"2026-11-26T09:50:21.237467Z\",\"shell.execute_reply\":\"2026-11-26T09:50:21.236665Z\"}" papermill="{\"duration\":1.9623e-2,\"end_time\":\"2026-11-26T09:50:21.239297+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T09:50:21.219674+00:00\",\"status\":\"completed\"}" tags="[]"}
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

::: {#3d952540 .cell .markdown papermill="{\"duration\":2.017e-3,\"end_time\":\"2026-11-26T09:50:21.243518+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T09:50:21.241501+00:00\",\"status\":\"completed\"}" tags="[]"}
## Engine F --- shared-structure planner (new)
:::

::: {#a35d46c7 .cell .code execution_count="5" execution="{\"iopub.execute_input\":\"2026-11-26T09:50:21.249984Z\",\"iopub.status.busy\":\"2026-11-26T09:50:21.249204Z\",\"iopub.status.idle\":\"2026-11-26T09:50:21.289032Z\",\"shell.execute_reply\":\"2026-11-26T09:50:21.287966Z\"}" papermill="{\"duration\":4.5534e-2,\"end_time\":\"2026-11-26T09:50:21.291077+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T09:50:21.245543+00:00\",\"status\":\"completed\"}" tags="[]"}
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

::: {#a66a1db0 .cell .markdown papermill="{\"duration\":2.08e-3,\"end_time\":\"2026-11-26T09:50:21.295456+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T09:50:21.293376+00:00\",\"status\":\"completed\"}" tags="[]"}
## Run
:::

:::: {#aacf4356 .cell .code execution_count="6" execution="{\"iopub.execute_input\":\"2026-11-26T09:50:21.426008Z\",\"iopub.status.busy\":\"2026-11-26T09:50:21.425379Z\",\"iopub.status.idle\":\"2026-11-26T14:25:53.657542Z\",\"shell.execute_reply\":\"2026-11-26T14:25:53.656347Z\"}" papermill="{\"duration\":16532.364758,\"end_time\":\"2026-11-26T14:25:53.662224+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T09:50:21.297466+00:00\",\"status\":\"completed\"}" tags="[]"}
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

records = df.to_dict("records")
results, total = [], 0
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
    [    0.4s] Solving...
    [ 1708.8s]   100/1000 | total=26,207 | avg= 262.1/puzzle | F wins=100 B wins=0
    [ 3375.8s]   200/1000 | total=52,693 | avg= 263.5/puzzle | F wins=200 B wins=0
    [ 4998.2s]   300/1000 | total=78,829 | avg= 262.8/puzzle | F wins=300 B wins=0
    [ 6698.8s]   400/1000 | total=105,137 | avg= 262.8/puzzle | F wins=400 B wins=0
    [ 8277.8s]   500/1000 | total=130,463 | avg= 260.9/puzzle | F wins=500 B wins=0
    [ 9870.3s]   600/1000 | total=153,663 | avg= 256.1/puzzle | F wins=600 B wins=0
    [11640.4s]   700/1000 | total=179,466 | avg= 256.4/puzzle | F wins=700 B wins=0
    [13390.3s]   800/1000 | total=206,175 | avg= 257.7/puzzle | F wins=800 B wins=0
    [14965.4s]   900/1000 | total=229,490 | avg= 255.0/puzzle | F wins=900 B wins=0
    [16532.3s]  1000/1000 | total=253,923 | avg= 253.9/puzzle | F wins=1000 B wins=0
:::
::::

::: {#4017fbc3 .cell .markdown papermill="{\"duration\":3.118e-3,\"end_time\":\"2026-11-26T14:25:53.668371+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:25:53.665253+00:00\",\"status\":\"completed\"}" tags="[]"}
## Diagnostics
:::

:::: {#74669dcc .cell .code execution_count="7" execution="{\"iopub.execute_input\":\"2026-11-26T14:25:53.677723Z\",\"iopub.status.busy\":\"2026-11-26T14:25:53.677381Z\",\"iopub.status.idle\":\"2026-11-26T14:25:53.863601Z\",\"shell.execute_reply\":\"2026-11-26T14:25:53.86262Z\"}" papermill="{\"duration\":0.194229,\"end_time\":\"2026-11-26T14:25:53.865613+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:25:53.671384+00:00\",\"status\":\"completed\"}" tags="[]"}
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
    all     1000   253.92         8.9      1.0     1.0     65.83
    [16532.7s] Where both engines finished (1000 puzzles): best-F avg=253.9 vs B avg=348.5
    [16532.7s] TOTAL = 253,923 | avg/puzzle = 253.92 | avg/target = 8.90
    [16532.7s] Previous personal best 381,810 -> delta +127,887
    [16532.8s] Winner by variant: {'F-asc': 591, 'F-desc': 242, 'F-dyn': 133, 'F-bank': 34}
:::
::::

::: {#825bafc3 .cell .markdown papermill="{\"duration\":2.854e-3,\"end_time\":\"2026-11-26T14:25:53.871448+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:25:53.868594+00:00\",\"status\":\"completed\"}" tags="[]"}
## Save + verify
:::

:::: {#ed03eeaf .cell .code execution_count="8" execution="{\"iopub.execute_input\":\"2026-11-26T14:25:53.879613Z\",\"iopub.status.busy\":\"2026-11-26T14:25:53.878588Z\",\"iopub.status.idle\":\"2026-11-26T14:25:54.576696Z\",\"shell.execute_reply\":\"2026-11-26T14:25:54.575653Z\"}" papermill="{\"duration\":0.704784,\"end_time\":\"2026-11-26T14:25:54.579054+00:00\",\"exception\":false,\"start_time\":\"2026-11-26T14:25:53.87427+00:00\",\"status\":\"completed\"}" tags="[]"}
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
    [16533.5s] Saved submission.csv: 1000 puzzles | score = 253,923 | invalid = 0 | improved vs best-so-far = 0
:::
::::
