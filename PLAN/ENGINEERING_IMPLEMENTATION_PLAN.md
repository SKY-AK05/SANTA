# Santa 2026 Arithmetic Optimization Engine — Engineering Implementation Plan
**Breakthrough Target:** Reduce total operations from ~187,408 (bench_100: 33,563 ops) to < 123,400 ops (> 64,000 op reduction)  
**Target Notebook:** `santa-2026-arithmetic-program-optimization-engin (7).ipynb`  
**C++ Native Engine:** `santa_core.cpp`  
**Audit Trail:** `evidence_ledger.md` (E-001 to E-028) & `research_log.md` (D-001 to D-005)  

---

## 1. System Architecture & Bottleneck Overview

### Empirical Baseline (bench_100 / 100 Puzzles)
- **Theoretical Lower Bound (LB):** 2,983 operations
- **Starting Score (Stage 0):** 34,032 ops (11.41× LB) in 4,207.5 seconds
- **Stage 0.4 (Discovery Lab):** 34,020 ops (-12 ops)
- **Stage 0.5 (Target Cones):** 34,020 ops (-0 ops)
- **Stage 1 (HiGHS MILP Union):** 34,020 ops (-0 ops, hit 300s soft budget)
- **Stage 2 (Local Search MITM):** 33,980 ops (-40 ops across 6 puzzles)
- **Stage 3 (SOUPER / STOKE):** 33,563 ops (-417 ops across 14 puzzles, +198 recompute ops)
- **Final Result:** 33,563 ops (Stages 1–3 combined only reduced 469 ops, or -1.38%).

### Bottleneck Identification by Family
- **`Independent` Family:** 59 out of 100 puzzles (59%), accounting for **23,353 ops (68.6% of all operations)**.
- **Ratio to LB:** **13.20×** (vs 6.27× for `Multiplicative`, 9.13× for `Shared`, 11.98× for `Mixed`).
- **Downstream Result:** Stages 1 & 2 achieved **0 ops reduction** on `Independent`.
- **Target Profile:** 30+ targets of magnitude $10^{14}$ to $10^{17}$ with narrow spread ($T_{\max} / T_{\min} < 10$) and pairwise $\gcd \le 131$ (mutually coprime). The engine builds 30 independent vertical bit-ladders (NAF / Horner), spending ~395 ops per puzzle.

---

## 2. Phase 1: Unblocking Dead Plumbing (The 4 Critical Bug Fixes)

An implementation agent must execute these 4 fixes first before running any new mathematical algorithms.

### Fix 1.1: Unblock `SOUPER_WIN` (2-Op C++ Window Synthesis)
- **File:** `santa-2026-arithmetic-program-optimization-engin (7).ipynb`
- **Location:** Cell 10, lines 83–85:
  ```python
  def optimize_program_window_stoke(puzzle: Puzzle, init_prog: List[List[Any]], time_limit: float = 1.2, seed: int = 42,
                                    proc: Optional[subprocess.Popen] = None):
      if proc is not None:
          best, proc = run_cpp_souper_prog(puzzle, init_prog, proc)
          return best, proc  # <-- BUG: Early return completely skips SOUPER_WIN!
  ```
- **Fix:** Remove the premature return or thread `best` directly into `run_cpp_souper_window`:
  ```python
  if proc is not None:
      best, proc = run_cpp_souper_prog(puzzle, init_prog, proc)
      best_win, proc = run_cpp_souper_window(puzzle, best, proc=proc, time_limit=time_limit)
      if best_win is not None and len(best_win) < len(best):
          best = best_win
      return best, proc
  ```
- **Also in `santa_core.cpp` (lines 1603–1612):** Ensure scratch register allocation in `SOUPER_WIN` checks that `tmp` does not clobber inputs:
  ```cpp
  for (int sr : scratch) {
      if (sr != dst && sr != ra && sr != o.a && sr != o.b && !keep[sr]) {
          tmp = sr;
          break;
      }
  }
  ```

### Fix 1.2: Scale Basis Discovery Guards to 60-Bit Integers
- **File:** `santa-2026-arithmetic-program-optimization-engin (7).ipynb`
- **Location:** Cell 6, line 1040 (`discover_global_shared_basis`):
  ```python
  # BUG: Hardcoded 16-bit and 12-bit thresholds reject 60-bit integers:
  elif abs(t - h) <= (1 << 16):
  if q <= 4096 and r <= 4096:
  ```
- **Fix:** Make thresholds relative to the puzzle target scale:
  ```python
  max_t = max(puzzle.targets)
  max_diff = max(1 << 24, max_t >> 20)
  max_q = 65536
  max_r = max(1 << 24, max_t >> 20)
  if abs(t - h) <= max_diff:
      ...
  if q <= max_q and r <= max_r:
      ...
  ```

### Fix 1.3: Replace Python `id(d)` with Structural Hashing in `map_elites_archive_traces`
- **File:** `santa-2026-arithmetic-program-optimization-engin (7).ipynb`
- **Location:** Cell 5, lines 1561–1565:
  ```python
  # BUG: id(d) checks object memory address, passing identical DAG dictionaries:
  seen_ids = {id(d) for d in out}
  for d in sorted(traces, key=len):
      if id(d) not in seen_ids:
          out.append(d); seen_ids.add(id(d))
  ```
- **Fix:** Hash canonical edge tuples:
  ```python
  def _dag_hash(d: Dict[int, Any]) -> Tuple[Any, ...]:
      return tuple(sorted((k, tuple(v) if isinstance(v, (list, tuple)) else v) for k, v in d.items()))

  seen_hashes = {_dag_hash(d) for d in out}
  for d in sorted(traces, key=len):
      h = _dag_hash(d)
      if h not in seen_hashes:
          out.append(d)
          seen_hashes.add(h)
  ```

### Fix 1.4: Provide Viable Solver Budget for CP-SAT / HiGHS Fallback
- **File:** `santa-2026-arithmetic-program-optimization-engin (7).ipynb`
- **Location:** Cell 1 line 104 (`cp_mcm_time_s = 0.6`) and Cell 5 lines 1838–1844 (`solve_cp_mcm_global`):
- **Fix:** Allocate at least 3.0s to 4.0s when falling back to HiGHS, or ensure `ortools` is installed in the execution environment so CP-SAT MCM actually solves.

---

## 3. Phase 2: Stage 0 Dense Incremental Addition-Chain Synthesis (The Core Breakthrough)

### Target Family: `Independent` (59% of puzzles, 68.6% of operations)

### Mathematical Foundation:
1. Targets $T_{(0)} < T_{(1)} < \dots < T_{(m-1)}$ are 47–50 bit integers ($10^{14}$ to $10^{15}$).
2. **DO NOT** use a bitwise doubling spine ($2^1..2^{47}$): Research audit ([E-025], [E-026]) proved this costs 559–773 ops and violates the 48-register machine constraint ($50 > 48$).
3. **DO USE** a **Dense Multi-Target Increment DAG**:
   - The 363-op champion achieved an average of **10.3 additions per delta increment** ($\Delta_i = T_{(i)} - T_{(i-1)}$) by synthesizing intermediate values shared across multiple increments.
   - We target reducing this to **4 to 6 additions per delta increment**, cutting total ops from ~363 to **~160–190 ops per puzzle** (-50% on Independent, saving > 64,000 ops globally).

### Step-by-Step Generator Specification (`solve_dense_increment_dag`):
1. **Sorted Target Order:**
   Sort targets $T_{(0)} \le T_{(1)} \le \dots \le T_{(m-1)}$.
2. **First Target Anchor ($T_{(0)}$):**
   Synthesize $T_{(0)}$ using the best existing low-register Horner / NAF chain (~25–30 ops).
3. **Delta Matrix Factorization:**
   Compute all 31 increments: $\Delta_i = T_{(i)} - T_{(i-1)}$ for $i \in [1, m-1]$.
   Identify common additive sub-components using greedy common subexpression mining:
   - For each $\Delta_i$, compute its signed NAF representation.
   - Extract recurring 2-op and 3-op sub-terms: $S_k = a \pm b$.
   - Prioritize materializing sub-terms $S_k$ that appear in $\ge 3$ different deltas.
4. **Register Lifetime & In-Place Telescoping:**
   - **Target Persistence Rule:** Target $T_{(i-1)}$ is satisfied the moment it is written to a register.
   - Immediately overwrite register $R_{\text{target}}$:
     $R_{\text{target}} \leftarrow R_{\text{target}} + R_{\Delta_i} \implies T_{(i)}$.
   - Peak active registers:
     - Starting seeds: 4 registers ($R_0..R_3$)
     - Shared sub-terms ($S_k$): 16 registers ($R_4..R_{19}$)
     - Scratch / assembly: 8 registers ($R_{20}..R_{27}$)
     - Target accumulator: 1 register ($R_{28}$)
     - **Total peak live registers: 29 $\le 48$** (Leaves 19 registers safety buffer).
5. **Recompute Tax Invariant:**
   Because deltas are synthesized once and added directly to the target accumulator, every instruction produces a unique, forward-progress value. `recompute_tax == 0`.

---

## 4. Phase 3: Composite Multi-Seed Smooth Anchor Factorization

### Target Family: `Independent` & `Mixed`

### Specification:
1. Search small integer combinations of starting seeds $s_a, s_b$ to find a composite base $B = s_a^x \cdot s_b^y \approx \sqrt{\text{median}(T)}$ (around $10^7$ to $10^8$, 24–27 bits).
2. Decompose every target as:
   $$T_i = Q_i \cdot B + R_i \quad \text{where } Q_i = \lfloor T_i / B \rfloor, \quad R_i = T_i \pmod B$$
   Both $Q_i$ and $R_i$ are $< 10^8$ (at most 27 bits).
3. Build base $B$ once (~12 ops).
4. Synthesize $Q_i$ and $R_i$ from a compact 24-step power bank ($2^1..2^{24}$, 24 registers).
5. Assemble target in 2 operations:
   $$R_{\text{temp}} = Q_i \cdot B, \quad R_{\text{target}} = R_{\text{temp}} + R_i$$
6. Overwrite target register immediately.

---

## 5. Phase 4: Downstream Monotonicity Guard & Validation

### Champion Monotonicity Guard (System-Wide Invariant)
At every stage transition (Stage 0 $\to$ 0.4 $\to$ 0.5 $\to$ 1 $\to$ 2 $\to$ 3), enforce:
```python
for pid in puzzle_ids:
    if pid in stage_result and len(stage_result[pid]) < len(CHAMPS[pid]):
        CHAMPS[pid] = stage_result[pid]
```
This guarantees downstream stages can only strictly improve, and never regress, upstream breakthroughs.

### Validation Gate:
Every emitted program must pass:
```python
ok, msg = CalculatorVM.validate(puzzle, prog, check_reverse=True)
assert ok, f"VM Validation failed for {puzzle.id}: {msg}"
```
Verify that `seen.issuperset(puzzle.targets)` is True.

---

## 6. Execution & Verification Protocol for Implementation Agent

1. **Step 1:** Apply Fixes 1.1, 1.2, 1.3, 1.4 in the notebook.
2. **Step 2:** Compile native engine:
   `g++ -std=c++17 -O3 -Wall -Wextra santa_core.cpp -o santa_core`
3. **Step 3:** Run `smoke_20` baseline:
   Verify determinism across 3 identical runs (confirming `total_ops`, `recompute_tax`, and per-family breakdown match).
4. **Step 4:** Implement `solve_dense_increment_dag` in Stage 0 for `Independent` puzzles.
5. **Step 5:** Benchmark on `bench_100`:
   - Confirm Independent ops drop from 23,353 toward ~14,000–16,000 ops.
   - Confirm total ops drop from 33,563 to < 26,000 ops on `bench_100`.
6. **Step 6:** Scale to full 1,000-puzzle submission (`puzzles.csv`), verifying score drops to < 123,400 ops (> 64,000 op reduction).
