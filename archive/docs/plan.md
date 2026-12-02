# Santa 2026: CPU-Only Unified Frontier Implementation Plan (Steps 1 + 2 + 3)

## 1. Objective & Verified Baselines
- **Goal:** Upgrade `experiments/build_kaggle_notebook.py` (`100%` from-scratch, `16`-cell Kaggle-ready notebook `experiments/santa_2026_unified_frontier.ipynb` with full local Python parity fallback) to fix all verified bottlenecks from `results (4)` and push `1,000`-puzzle instructions (`LB = 26,898`) well below the `~185k–187k` plateau.
- **Verified Baselines:**
  - `results (4)/santa-2026-arithmetic-program-optimization-engin (6).ipynb`: **`187,408`** (`6.97x LB`, `Independent = 151,534` = `80.9%`, `Stage 1` & `Stage 3` hit soft timeouts, `7` puzzles fell back to `364–427`-step Bos-Coster due to `compile()` `"regalloc fail"`).
  - `results (4)/santa (2).ipynb`: **`185,440`** (`6.89x LB`, `max_len = 375`).
  - `smoke_20` (`LB = 509`): **`4,809`** (local Python fallback) / **`4,031`** (Kaggle C++17 `g++ -O3`).
- **Realistic Expected Trajectory (CPU-Only, `4` cores, `6–10h`):**
  - Step 1 alone: `~179k–183k`
  - Steps 1 + 2 + 3 combined: **`~138k–152k`** (stretch `< 135k`, gated on `smoke_20` first).

---

## 2. Step-by-Step Engineering Design (Implementing All 3 Steps Together)

### Step 1: Reliability, 4-Core Parallelism & `regalloc`-Safe Compiler
1. **Persistent `CppWorker` Pool + Auto-Respawn (`build_kaggle_notebook.py`):**
   - Manage `4` independent `santa_core` subprocesses (`CONFIG["workers"] = min(4, cpu_count())`) across `ThreadPoolExecutor` / `ProcessPoolExecutor` so `Stage 0`, `Stage 1`, `Stage 2`, and `Stage 3` run `4x` faster (`Stage 0` ~`91 min` -> `~20 min`).
   - Wrap every `SOLVE_FULL`, `BEAM_TOPK`, and `LS` call with a `45s` per-puzzle timeout, `BrokenPipeError`/`EOFError` auto-respawn + `1x` retry + Python parity fallback, logging all fallbacks/timeouts to `run_diagnostics.jsonl`.
2. **Atomic Checkpointing (`WORK_ROOT/checkpoints/`):**
   - Save `ckpt_stage{0,1,2,3}.json.tmp -> os.replace(...)` every `50` puzzles (`full_1000`) with dataset/mode fingerprint and monotonic incumbent guard.
3. **Eliminate `"regalloc fail"` (`427`-Step Bos-Coster Fallbacks) in `santa_core.cpp`:**
   - Upgrade `PuzzleSolver::compile()`:
     - Order nodes with **Sethi-Ullman heaviest-subtree-first DFS** (plus standard `asc` fallback, picking shorter valid compilation).
     - Free target registers **immediately** after their last downstream read (`uses[v].empty()`), and protect `starts` only while `uses[old]` is non-empty.
     - Add **JIT 1-op constant rematerialization** if all `48` registers are occupied instead of throwing `"regalloc fail"` (`0\n`).
   - Run `SOLVE_FULL` at **`width = 4` AND `width = 14`** (so dense `w=14` never leaves a puzzle without a low-pressure C++ beam solution).
4. **Fix `PuzzleSolver::beam_topk_chains()`:**
   - Populate `done` incrementally across **`asc`, `desc`, and `gcd`** target passes so `BEAM_TOPK` emits genuine cross-target sub-DAGs into `TRACE_POOL` for HiGHS MILP (`16` lazy cycle cuts).

### Step 2: Attack `Independent` `60`-Bit Plateaus (`80.9%` of Score)
1. **Live-Bank `OPT_BANK[1..2048]` (`0-1 BFS` in C++ & Python):**
   - Multi-source `0-1 BFS` (`< 0.2 ms`/puzzle) initialized with all live bank values $L \cap [1, 2048]$ (`starts`, active powers, live hubs) at distance `0`, expanding `depth <= 4` (`+`, `-`, `*`, exact `/`) for exact marginal cost of small multipliers/residuals.
2. **Joint Radix-$2^W$ Prefix-Trie + Subword CSE (`W in {5, 6, 7, 8}`):**
   - Express all `unmet_targets` in signed radix-$2^W$, merge identical upper-limb prefix nodes `(acc * 2^W +/- digit)` into a single shared DAG across all `30` targets, and schedule with Sethi-Ullman Belady `<= 48` regs.
3. **Adaptive Quotient-Collision Bases + Multi-Target Lattice / Legal-Multiplier Diffs:**
   - Search candidate non-power bases $B \in \{\lfloor T_i / k \rfloor + \delta\}$ and legal small-multiplier differences $\{|c_1 T_i - c_2 T_j| : c_k T_k \le \text{limit}\}$ + multi-target approx-GCD (`__int128_t` safe).
   - Score every candidate hub $H$ by exact joint marginal gain using `OPT_BANK` + recursive NAF estimate; synthesize accepted hubs via `Search` + `OPT_BANK` (never `binary(H)`) and inject into `QuotientSmoothDAG` and `SOLVE_FULL(extra_seeds)`.

### Step 3: Backward-Peel Cluster LNS (`C_back`) + Joint Bridges + `48`-Reg Annealing
1. **Replace Downstream Random-Pair `LS` with Backward Private Peel (`C_back`):**
   - Select `2–3` coupled targets $T_S \subseteq U$ by: (a) quotient/bit-prefix proximity (`clz(t_i ^ t_j)` / Euclidean small remainder), (b) shared low-degree ancestor (`2 <= outdeg(h) <= 4`), or (c) high private-cone cost.
   - Peel $C_{\text{back}}(T_S)$ iteratively: start with $C = T_S$, add any parent $u \notin S$ whose **all** consumers in $G$ are already in $C$. Thus $|C_{\text{back}}|$ (`~8–28` ops) is the exact instruction budget.
2. **Joint Bridge-Conditioned Rebuild (`Depth-2 Dictionary + Search`):**
   - Build depth-`2` `Dictionary` from surviving pool $P_0 = S \cup (V \setminus C_{\text{back}})$.
   - Extract up to `6` candidate joint bridges $\mathcal{B}(T_S)$ (2D Euclidean small remainders $|u t_i - v t_j| \le 2^{32}$, common `>> s` prefixes, and overlapping intermediates across `top_k = 4` `Search` paths of $T_S$).
   - Evaluate permutations over $T_S$ with and without bridge $B$ materialized first, feeding earlier targets' chains into `P0` before rebuilding the next target.
   - Keep `E-Graph` distributive factoring (`x*c1 +/- x*c2 -> x*(c1 +/- c2)`) and `<=3`-op MITM fast pass for single-node cleanups.
3. **48-Register Schedule Annealing & Verification:**
   - Accept rewrites when `|added| <= |C_back|` (tie-break on fewer `outdeg==1` private nodes / lower peak register pressure) **only if** C++ Sethi-Ullman Belady (with block-move topological swap annealing when `peak_live_regs >= 46`) compiles validly in `<= 48` registers.
4. **Stage 3 Final Polish:**
   - Mine shared scaffolds from Stage 2 champions -> deep `SOLVE_FULL` (`width=14..18`) + `BEAM_TOPK` -> final HiGHS MILP re-union -> final `C_back` Cluster `LS` -> strict forward+reverse `CalculatorVM` certification.

---

## 3. Positive Control Suite (All 4 Must Pass Before `full_1000`)
| Control | Planted Problem | Pass Threshold |
|---|---|---|
| **PC1** | `starts=(7,)`, `target = 7*((1<<16)+3)+5` (`NAF = 20`) | `<= 12` ops |
| **PC2** | `2`-target MILP union (`30, 42` from `3`) across `2` asymmetric traces | `<= 6` ops |
| **PC3** | `2`-target `60`-bit coprime prefix puzzle ($T_1 = 2^{30} H + 19, T_2 = 2^{30}(H+3)+41$, initialized as `>= 38`-op NAF) | `C_back` Cluster LS compresses to `<= 22` ops |
| **PC4** | `50`-live-intermediate diamond DAG that spills under naive DFS | Sethi-Ullman / annealing achieves `recompute_tax == 0` in `<= 48` regs |

---

## 4. Verification & Execution Protocol
1. **Implement** all updates in `experiments/build_kaggle_notebook.py` (keeping clean Python parity for every C++ upgrade).
2. **Rebuild & Run Local `smoke_20` Gate:**
   ```powershell
   python experiments/build_kaggle_notebook.py
   $env:SANTA_RUN_MODE="smoke_20"
   jupyter nbconvert --to notebook --execute --inplace --ExecutePreprocessor.timeout=420 experiments/santa_2026_unified_frontier.ipynb
   ```
   - Verify `PC1..PC4` pass, `20/20` forward+reverse VM valid, `0` crashes, and clear improvement over `4,809` (Python) baseline.
3. **Kaggle `smoke_20` (`g++ -O3`) Gate:**
   - Run `SANTA_RUN_MODE="smoke_20"` on Kaggle CPU (`4` cores); verify improvement over `4,031` (`7.92x LB`).
4. **Kaggle `full_1000` Run:**
   - Switch `SANTA_RUN_MODE="full_1000"`, run with `4`-core parallelism + atomic checkpoints, and verify `1,000/1,000` certified `submission.csv` + `run_summary.json` + `run_diagnostics.jsonl`.
