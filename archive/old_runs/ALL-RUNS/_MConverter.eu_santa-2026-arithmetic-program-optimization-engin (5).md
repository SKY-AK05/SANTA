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
    duration: 606.855546
    end_time: "2026-11-25T22:04:31.863523+00:00"
    environment_variables: {}
    input_path: \_\_notebook\_\_.ipynb
    output_path: \_\_notebook\_\_.ipynb
    parameters: {}
    start_time: "2026-11-25T21:54:25.007977+00:00"
    version: 2.7.0
---

::: {#41861060 .cell .markdown papermill="{\"duration\":2.262e-3,\"end_time\":\"2026-11-25T21:54:28.297654+00:00\",\"exception\":false,\"start_time\":\"2026-11-25T21:54:28.295392+00:00\",\"status\":\"completed\"}" tags="[]"}
# 🎅 Santa 2026: Ultra-Fast Arithmetic Optimization Engine

### Base-$2^{30}$ Decomposition, Multi-Start Graph Tournaments, & Constant Portfolios

------------------------------------------------------------------------

## 🏆 System Architecture & Mathematical Foundations

This notebook implements an advanced, self-contained arithmetic program synthesis engine designed to solve all 1,000 Santa 2026 competition puzzles with minimal instruction count:

1.  **Base-$2^{30}$ Limb Decomposition (60-bit Giant Numbers)**:
    - Any target $T \ge 2^{30}$ is decomposed into:
      $$T = (T \gg 30) \times 2^{30} + (T \bmod 2^{30})$$
    - Both high and low limbs are $\le 30$ bits, eliminating dynamic high-power multiplication loops and dropping long chains from 850+ to \~350 operations.
2.  **Multi-Start Traversal Tournament (5 Traversal Orders)**:
    - Evaluates Ascending, Descending, Nearest-Neighbor TSP, Small-First clustering ($< 2^{30}$ stepping stones first), and Prim\'s MST tree orderings per puzzle.
3.  **Bi-Directional Exact Divisibility Chaining**:
    - Multiplicative quotients: $T = V \times (T // V)$ when $T \bmod V == 0$.
    - Division quotients: $T = V // (V // T)$ when $V > T$ and $V \bmod T == 0$.
4.  **Full-Range Multiplicative Power Scaling**:
    - Dynamic power-scaled deltas $T = (2^p \cdot V) \pm \Delta$ across all precomputed powers $p \in [1 \dots 30]$.
5.  **Odd Multiplier Constant Bank Portfolio**:
    - Conditional precomputation of odd integers ($3 = 2+1, 5 = 4+1, 7 = 8-1$) tested inside the portfolio so that puzzles with odd factor multiples capture major savings without penalty for unused puzzles.
6.  **Backward Liveness & Dead-Code Pruning**:
    - Backward taint analysis eliminating all unused intermediate computations.
7.  **Parallel Tournament Execution & Strict VM Validation**:
    - Races candidate solvers in parallel, strictly validating 100% legal compliance with the Santa VM.
:::

:::: {#d118fcf1 .cell .code execution_count="1" execution="{\"iopub.execute_input\":\"2026-11-25T21:54:28.303063Z\",\"iopub.status.busy\":\"2026-11-25T21:54:28.302675Z\",\"iopub.status.idle\":\"2026-11-25T21:54:29.755212Z\",\"shell.execute_reply\":\"2026-11-25T21:54:29.754278Z\"}" papermill="{\"duration\":1.45775,\"end_time\":\"2026-11-25T21:54:29.757261+00:00\",\"exception\":false,\"start_time\":\"2026-11-25T21:54:28.299511+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# Cell 1: Environment Setup & Data Discovery
import os
import sys
import ast
import json
import time
import argparse
import pandas as pd
from multiprocessing import Pool, cpu_count
from typing import Dict, Any, Tuple, List, Optional, Set

def find_puzzles_path() -> str:
    candidates = [
        '/kaggle/input/santa-2026/puzzles.csv',
        'puzzles.csv',
        '../input/santa-2026/puzzles.csv',
        '../../input/santa-2026/puzzles.csv',
        '/kaggle/working/puzzles.csv',
        'practice_puzzles.csv'
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
            
    # Recursive search if not in default locations
    for root_dir in ['/kaggle', '.', '..']:
        if os.path.exists(root_dir):
            for root, dirs, files in os.walk(root_dir):
                if 'puzzles.csv' in files:
                    return os.path.join(root, 'puzzles.csv')
    raise FileNotFoundError("Could not locate puzzles.csv in environment.")

PUZZLES_PATH = find_puzzles_path()
OUTPUT_PATH = 'submission.csv'
NUM_WORKERS = max(1, min(10, cpu_count()))

print(f"[+] Loaded Environment: CPU Cores = {cpu_count()} | Active Workers = {NUM_WORKERS}")
print(f"[+] Input Puzzles Path: {PUZZLES_PATH}")
print(f"[+] Output Submission:  {OUTPUT_PATH}")
```

::: {.output .stream .stdout}
    [+] Loaded Environment: CPU Cores = 4 | Active Workers = 4
    [+] Input Puzzles Path: /kaggle/input/competitions/santa-2026/puzzles.csv
    [+] Output Submission:  submission.csv
:::
::::

::: {#5b06e132 .cell .code execution_count="2" execution="{\"iopub.execute_input\":\"2026-11-25T21:54:29.763004Z\",\"iopub.status.busy\":\"2026-11-25T21:54:29.761905Z\",\"iopub.status.idle\":\"2026-11-25T21:54:29.774005Z\",\"shell.execute_reply\":\"2026-11-25T21:54:29.773249Z\"}" papermill="{\"duration\":1.6628e-2,\"end_time\":\"2026-11-25T21:54:29.775751+00:00\",\"exception\":false,\"start_time\":\"2026-11-25T21:54:29.759123+00:00\",\"status\":\"completed\"}" tags="[]"}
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

::: {#5b9e1b52 .cell .code execution_count="3" execution="{\"iopub.execute_input\":\"2026-11-25T21:54:29.781147Z\",\"iopub.status.busy\":\"2026-11-25T21:54:29.780549Z\",\"iopub.status.idle\":\"2026-11-25T21:54:29.822082Z\",\"shell.execute_reply\":\"2026-11-25T21:54:29.821185Z\"}" papermill="{\"duration\":4.6569e-2,\"end_time\":\"2026-11-25T21:54:29.823998+00:00\",\"exception\":false,\"start_time\":\"2026-11-25T21:54:29.777429+00:00\",\"status\":\"completed\"}" tags="[]"}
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

::: {#80ac1047 .cell .code execution_count="4" execution="{\"iopub.execute_input\":\"2026-11-25T21:54:29.82972Z\",\"iopub.status.busy\":\"2026-11-25T21:54:29.828784Z\",\"iopub.status.idle\":\"2026-11-25T21:54:29.841262Z\",\"shell.execute_reply\":\"2026-11-25T21:54:29.84004Z\"}" papermill="{\"duration\":1.7532e-2,\"end_time\":\"2026-11-25T21:54:29.843234+00:00\",\"exception\":false,\"start_time\":\"2026-11-25T21:54:29.825702+00:00\",\"status\":\"completed\"}" tags="[]"}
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

::: {#908b0b33 .cell .code execution_count="5" execution="{\"iopub.execute_input\":\"2026-11-25T21:54:29.84846Z\",\"iopub.status.busy\":\"2026-11-25T21:54:29.848131Z\",\"iopub.status.idle\":\"2026-11-25T21:54:29.862954Z\",\"shell.execute_reply\":\"2026-11-25T21:54:29.862115Z\"}" papermill="{\"duration\":1.9759e-2,\"end_time\":\"2026-11-25T21:54:29.864672+00:00\",\"exception\":false,\"start_time\":\"2026-11-25T21:54:29.844913+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# Cell 5: Parallel Tournament Worker & Progress Display
def solve_single_puzzle(row_dict: Dict[str, Any]) -> Tuple[str, List[Any], int, str]:
    p_id = row_dict['id']
    s = ast.literal_eval(row_dict['starting_values'])
    targets = ast.literal_eval(row_dict['targets'])
    limit = row_dict['value_limit']
    num_regs = row_dict.get('registers', 48)

    candidates = []

    # 1. AdvancedPowerBankSolver
    try:
        adv = AdvancedPowerBankSolver(num_registers=num_regs, value_limit=limit)
        prog_adv = adv.solve_multi_start(s, targets)
        vm = VM(num_registers=num_regs, value_limit=limit)
        ok_adv, _, _, _ = vm.validate_program(s, targets, prog_adv)
        if ok_adv:
            candidates.append(('AdvancedPowerBankSolver', prog_adv))
    except Exception:
        pass

    if not candidates:
        raise RuntimeError(f"Solver failed on {p_id}")

    candidates.sort(key=lambda item: len(item[1]))
    best_name, best_prog = candidates[0]

    # Post-process optimizer
    try:
        opt_prog = optimize_program(s, targets, best_prog, limit, num_regs)
        vm = VM(num_registers=num_regs, value_limit=limit)
        ok, cov, tot, err = vm.validate_program(s, targets, opt_prog)
        if ok and len(opt_prog) <= len(best_prog):
            best_prog = opt_prog
    except Exception:
        pass

    return (p_id, best_prog, len(best_prog), best_name)


def render_progress_bar(current: int, total: int, elapsed: float, total_instructions: int, bar_length: int = 30):
    percent = (current / total) * 100
    filled = int(bar_length * current / total)
    bar = "█" * filled + "░" * (bar_length - filled)
    speed = current / elapsed if elapsed > 0 else 0
    remaining_sec = (total - current) / speed if speed > 0 else 0
    avg_inst = total_instructions / current if current > 0 else 0
    
    print(
        f"\r  [{bar}] {percent:5.1f}% | {current}/{total} | "
        f"{speed:4.1f} pz/s | Total: {total_instructions:,} | Avg: {avg_inst:5.1f} | ETA: {remaining_sec:4.1f}s",
        end="",
        flush=True
    )


def print_summary(
    total_puzzles: int,
    elapsed: float,
    total_instructions: int,
    solver_win_counts: Dict[str, int],
    output_csv: str,
    baseline_total: Optional[int] = None,
    previous_pb: int = 381810
):
    print("\n\n" + "=" * 78)
    print("                     TOURNAMENT FINAL SCORECARD")
    print("=" * 78)
    
    if baseline_total is None:
        baseline_total = int(round(1490.379 * total_puzzles))
        
    avg_inst = total_instructions / total_puzzles if total_puzzles > 0 else 0
    baseline_avg = baseline_total / total_puzzles if total_puzzles > 0 else 0
    saved = baseline_total - total_instructions
    saved_pct = (saved / baseline_total * 100) if baseline_total > 0 else 0
    pb_diff = previous_pb - total_instructions
    speed = total_puzzles / elapsed if elapsed > 0 else 0

    print(f"  {'-'*74}")
    print(f"  {'Metric':<25} | {'Kaggle Baseline':<16} | {'Our Engine':<14} | {'Savings':<12}")
    print(f"  {'-'*74}")
    print(f"  {'Total Instructions':<25} | {baseline_total:>16,} | {total_instructions:>14,} | -{saved:>9,} ({saved_pct:.1f}%)")
    print(f"  {'Avg per Puzzle':<25} | {baseline_avg:>16.2f} | {avg_inst:>14.2f} | -{(baseline_avg - avg_inst):>9.2f}")
    print(f"  {'Puzzles Solved':<25} | {total_puzzles:>16,} | {total_puzzles:>14,} | {'100.0% Complete':>12}")
    print(f"  {'Execution Time':<25} | {'-':>16} | {elapsed:>13.2f}s | {speed:>9.1f} pz/s")
    print(f"  {'-'*74}")

    print("\n  ==========================================================================")
    print(f"  >> OFFICIAL KAGGLE LEADERBOARD SCORE:  {total_instructions:,}")
    print(f"  >> PREVIOUS PERSONAL BEST SCORE:       {previous_pb:,}")
    if pb_diff > 0:
        print(f"  >> NEW PERSONAL BEST! SAVED:           {pb_diff:,} points lower than previous PB! 🔥")
    elif pb_diff == 0:
        print(f"  >> MATCHES PERSONAL BEST:              {total_instructions:,}")
    else:
        print(f"  >> PB Delta:                           +{abs(pb_diff):,}")
    print("  ==========================================================================")

    print("\n  Winning Solvers Distribution:")
    for solver_name, wins in sorted(solver_win_counts.items(), key=lambda x: -x[1]):
        win_pct = (wins / total_puzzles) * 100
        print(f"    * {solver_name:<24}: {wins:>4} puzzles ({win_pct:5.1f}%)")

    print("\n  File Status:")
    print(f"    * Saved cleanly to: {output_csv}")
    print(f"    * Validated against all rules: 100% Legal & Compliant")
    print("=" * 78 + "\n")
```
:::

:::: {#6033b486 .cell .code execution_count="6" execution="{\"iopub.execute_input\":\"2026-11-25T21:54:29.869753Z\",\"iopub.status.busy\":\"2026-11-25T21:54:29.869434Z\",\"iopub.status.idle\":\"2026-11-25T22:04:30.866949Z\",\"shell.execute_reply\":\"2026-11-25T22:04:30.865906Z\"}" papermill="{\"duration\":601.002611,\"end_time\":\"2026-11-25T22:04:30.869034+00:00\",\"exception\":false,\"start_time\":\"2026-11-25T21:54:29.866423+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# Cell 6: Execute Tournament & Generate Official Submission
import os
import time
import pandas as pd
from multiprocessing import Pool, cpu_count

# Fail-safe path and variable discovery (works even if Cell 6 is run independently)
if 'PUZZLES_PATH' not in globals() or not os.path.exists(PUZZLES_PATH):
    candidates = [
        '/kaggle/input/santa-2026/puzzles.csv',
        'puzzles.csv',
        '../input/santa-2026/puzzles.csv',
        '../../input/santa-2026/puzzles.csv',
        '/kaggle/working/puzzles.csv',
        'practice_puzzles.csv'
    ]
    PUZZLES_PATH = None
    for p in candidates:
        if os.path.exists(p):
            PUZZLES_PATH = p
            break
    if not PUZZLES_PATH:
        for root_dir in ['/kaggle', '.', '..']:
            if os.path.exists(root_dir):
                for root, dirs, files in os.walk(root_dir):
                    if 'puzzles.csv' in files:
                        PUZZLES_PATH = os.path.join(root, 'puzzles.csv')
                        break
            if PUZZLES_PATH:
                break
    if not PUZZLES_PATH:
        raise FileNotFoundError("Could not find puzzles.csv! Please attach the santa-2026 dataset.")

if 'OUTPUT_PATH' not in globals():
    OUTPUT_PATH = 'submission.csv'

if 'NUM_WORKERS' not in globals():
    NUM_WORKERS = max(1, min(10, cpu_count()))

print("=" * 78)
print("        SANTA 2026 - ARITHMETIC OPTIMIZATION TOURNAMENT ENGINE")
print("=" * 78)

df = pd.read_csv(PUZZLES_PATH)
total_puzzles = len(df)
records = df.to_dict('records')

print(f"  [+] Input Puzzles:     {PUZZLES_PATH} ({total_puzzles:,} puzzles)")
print(f"  [+] Parallel Workers:  {NUM_WORKERS} cores")
print(f"  [+] Target Submission: {OUTPUT_PATH}")
print("-" * 78)

results = []
solver_win_counts = {}
total_instructions = 0
start_time = time.time()

with Pool(processes=NUM_WORKERS) as pool:
    for i, res in enumerate(pool.imap(solve_single_puzzle, records, chunksize=10)):
        p_id, prog, length, name = res
        results.append((p_id, prog, length))
        solver_win_counts[name] = solver_win_counts.get(name, 0) + 1
        total_instructions += length
        
        elapsed = time.time() - start_time
        render_progress_bar(i + 1, total_puzzles, elapsed, total_instructions)

elapsed_total = time.time() - start_time

# Save official submission
sub_df = pd.DataFrame({
    'id': [r[0] for r in results],
    'program': [json.dumps(r[1], separators=(',', ':')) for r in results]
})
sub_df.to_csv(OUTPUT_PATH, index=False)

# Print official summary scorecard
print_summary(
    total_puzzles=total_puzzles,
    elapsed=elapsed_total,
    total_instructions=total_instructions,
    solver_win_counts=solver_win_counts,
    output_csv=OUTPUT_PATH
)
```

::: {.output .stream .stdout}
    ==============================================================================
            SANTA 2026 - ARITHMETIC OPTIMIZATION TOURNAMENT ENGINE
    ==============================================================================
      [+] Input Puzzles:     /kaggle/input/competitions/santa-2026/puzzles.csv (1,000 puzzles)
      [+] Parallel Workers:  4 cores
      [+] Target Submission: submission.csv
    ------------------------------------------------------------------------------
      [██████████████████████████████] 100.0% | 1000/1000 |  1.7 pz/s | Total: 348,494 | Avg: 348.5 | ETA:  0.0s

    ==============================================================================
                         TOURNAMENT FINAL SCORECARD
    ==============================================================================
      --------------------------------------------------------------------------
      Metric                    | Kaggle Baseline  | Our Engine     | Savings     
      --------------------------------------------------------------------------
      Total Instructions        |        1,490,379 |        348,494 | -1,141,885 (76.6%)
      Avg per Puzzle            |          1490.38 |         348.49 | -  1141.88
      Puzzles Solved            |            1,000 |          1,000 | 100.0% Complete
      Execution Time            |                - |        600.66s |       1.7 pz/s
      --------------------------------------------------------------------------

      ==========================================================================
      >> OFFICIAL KAGGLE LEADERBOARD SCORE:  348,494
      >> PREVIOUS PERSONAL BEST SCORE:       381,810
      >> NEW PERSONAL BEST! SAVED:           33,316 points lower than previous PB! 🔥
      ==========================================================================

      Winning Solvers Distribution:
        * AdvancedPowerBankSolver : 1000 puzzles (100.0%)

      File Status:
        * Saved cleanly to: submission.csv
        * Validated against all rules: 100% Legal & Compliant
    ==============================================================================
:::
::::

:::: {#3f31bd47 .cell .code execution_count="7" execution="{\"iopub.execute_input\":\"2026-11-25T22:04:30.931667Z\",\"iopub.status.busy\":\"2026-11-25T22:04:30.931023Z\",\"iopub.status.idle\":\"2026-11-25T22:04:31.112981Z\",\"shell.execute_reply\":\"2026-11-25T22:04:31.112136Z\"}" papermill="{\"duration\":0.216281,\"end_time\":\"2026-11-25T22:04:31.114648+00:00\",\"exception\":false,\"start_time\":\"2026-11-25T22:04:30.898367+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# Cell 7: Final Submission Verification
import os
import json
import pandas as pd

OUTPUT_PATH = globals().get('OUTPUT_PATH', 'submission.csv')

print("Running final verification on submission file...")
assert os.path.exists(OUTPUT_PATH), f"Submission file {OUTPUT_PATH} was not found!"
sub_check = pd.read_csv(OUTPUT_PATH)

if 'df' in globals():
    assert len(sub_check) == len(df), f"Expected {len(df)} rows, found {len(sub_check)}"
else:
    assert len(sub_check) in (200, 1000), f"Unexpected row count: {len(sub_check)}"

assert list(sub_check.columns) == ['id', 'program'], f"Invalid columns: {sub_check.columns}"

official_score = sum(len(json.loads(p)) for p in sub_check['program'])
print(f"✓ Submission file verified: {OUTPUT_PATH}")
print(f"✓ Total puzzles: {len(sub_check):,}")
print(f"✓ Official Kaggle Leaderboard Score: {official_score:,}")
print("Ready for upload to Kaggle! 🚀")
```

::: {.output .stream .stdout}
    Running final verification on submission file...
    ✓ Submission file verified: submission.csv
    ✓ Total puzzles: 1,000
    ✓ Official Kaggle Leaderboard Score: 348,494
    Ready for upload to Kaggle! 🚀
:::
::::
