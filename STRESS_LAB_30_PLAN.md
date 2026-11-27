# Santa 2026 — 30-Puzzle Stress Laboratory & Optimization Roadmap

> **Source Audit:** [`instruction_forensics_200.json`](file:///C:/Users/Aakash/.gemini/antigravity/brain/c5e0e6de-68e3-4951-abfe-9074a4913d93/scratch/instruction_forensics_200.json) & [`stress_lab_30.json`](file:///C:/Users/Aakash/.gemini/antigravity/brain/c5e0e6de-68e3-4951-abfe-9074a4913d93/scratch/stress_lab_30.json)  
> **Coverage:** 30 disjoint puzzles (`15%` of dataset) accounting for **`20,057` / `89,189` (`22.5%`)** of all baseline instructions.  
> **Core Principle:** Stress-driven discovery on the 30 hardest, messiest, and most structurally unusual puzzles before validating across all 200.

---

## 1. Key Diagnostic Discovery Before Optimizing

Inspecting [`reduction_lab.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/reduction_lab.py#L108-L141) alongside the 200 champion programs in [`champions_practice_puzzles.json`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/state/champions_practice_puzzles.json) revealed **two concrete, immediate defects** in the current stack:

1. **`_deduplicate_computations` in `reduction_lab.py` is an unimplemented stub:** Lines 137–139 compute `val_to_reg[res] = d` and then unconditionally execute `new_program.append(inst)` without eliminating or rewriting duplicates—leaving **9,175 live duplicate computations (`10.3%`)** and **8,735 identity/copy ops (`9.79%`, e.g., `R_pow * 1 -> R_scratch`)** intact.
2. **`JointOptimizer` (`83` puzzles, `45,145` instructions = `50.6%` of total score) never uses `-` NAF:** It uses `95.9% +` and `0.2% -`, inflating its cost to `21.67×` LB (`28×–34×` LB on hard `independent` plateaus) compared to `13.46×–14.09×` LB for the signed-NAF solvers.

---

## 2. The 30-Puzzle Stress Laboratory (Disjoint, Data-Driven Selection)

### Group A — Hardest 10 (`9,478` Champion Instructions | Avg `947.8` | LB Sum `302` | `31.4×` LB)
*Selected by highest `len / LB` combined with high duplicate rate and low multi-target reuse:*

| # | Puzzle ID | Family | Champion Solver | Len | LB | `Len / LB` | Dup % | Multi-Target % | Seeds |
|---:|---|---|---|---:|---:|---:|---:|---:|---|
| 1 | `practice_0034` | `independent` | `JointOptimizer` | **977** | 29 | **33.69×** | 16.7% | 3.3% | `[1100]` |
| 2 | `practice_0151` | `independent` | `JointOptimizer` | **991** | 30 | **33.03×** | 16.1% | 3.2% | `[390, 1846]` |
| 3 | `practice_0055` | `independent` | `JointOptimizer` | **1,056** | 32 | **33.00×** | 15.9% | 3.0% | `[362, 979]` |
| 4 | `practice_0054` | `independent` | `JointOptimizer` | **1,055** | 32 | **32.97×** | 15.8% | 3.0% | `[1296, 1791]` |
| 5 | `practice_0062` | `independent` | `JointOptimizer` | **945** | 29 | **32.59×** | 16.6% | 3.4% | `[719, 822, 1656]` |
| 6 | `practice_0191` | `independent` | `JointOptimizer` | **902** | 28 | **32.21×** | 14.6% | 3.5% | `[136]` |
| 7 | `practice_0161` | `mixed` | `JointOptimizer` | **838** | 28 | **29.93×** | 16.9% | 3.8% | `[7, 29]` |
| 8 | `practice_0183` | `mixed` | `JointOptimizer` | **898** | 30 | **29.93×** | 15.5% | 3.6% | `[7, 25, 27, 29]` |
| 9 | `practice_0199` | `independent` | `JointOptimizer` | **913** | 32 | **28.53×** | 18.9% | 3.5% | `[724]` |
| 10 | `practice_0037` | `independent` | `JointOptimizer` | **903** | 32 | **28.22×** | 20.0% | 3.5% | `[591]` |

---

### Group B — Messiest 10 (`6,450` Champion Instructions | Avg `645.0` | LB Sum `297` | `21.7×` LB)
*Selected for conflicting structure: multi-order magnitude spreads (`1–9.4` orders), partial pairwise GCD overlap (`40%–58%`), and partial seed divisibility (`6%–48%`):*

| # | Puzzle ID | Family | Champion Solver | Len | LB | `Len / LB` | Log10 Spread | GCD Edges % | Seed Div % |
|---:|---|---|---|---:|---:|---:|---:|---:|---:|
| 1 | `practice_0060` | `mixed` | `JointOptimizer` | 805 | 29 | 27.76× | 7.3 | 45.8% | 34.5% |
| 2 | `practice_0028` | `mixed` | `JointOptimizer` | 758 | 31 | 24.45× | 9.4 | 45.2% | 29.0% |
| 3 | `practice_0002` | `mixed` | `JointOptimizer` | 816 | 29 | 28.14× | 8.1 | 41.4% | 41.4% |
| 4 | `practice_0012` | `mixed` | `JointOptimizer` | 765 | 29 | 26.38× | 7.4 | 44.6% | 31.0% |
| 5 | `practice_0027` | `shared` | `JointOptimizer` | 668 | 31 | 21.55× | 9.3 | 50.8% | 22.6% |
| 6 | `practice_0032` | `multiplicative` | `JointOptimizer` | 402 | 31 | 12.97× | 9.1 | 49.2% | 35.5% |
| 7 | `practice_0071` | `shared` | `JointOptimizer` | 617 | 28 | 22.04× | 5.8 | 57.9% | 39.3% |
| 8 | `practice_0101` | `shared` | `JointOptimizer` | 536 | 29 | 18.48× | 6.9 | 40.4% | 48.3% |
| 9 | `practice_0063` | `multiplicative` | `JointOptimizer` | 420 | 28 | 15.00× | 7.0 | 43.1% | 21.4% |
| 10 | `practice_0179` | `independent` | `AdaptivePowerBank` | 663 | 32 | 20.72× | 1.0 | 41.3% | 6.2% |

---

### Group C — 10 Structural Outliers (`4,129` Champion Instructions | LB Sum `270`)
*Selected to stress boundary conditions and break solver assumptions:*

| # | Puzzle ID | Family | Champion Solver | Len | LB | `Len / LB` | Specific Outlier Property |
|---:|---|---|---|---:|---:|---:|---|
| 1 | `practice_0056` | `tiny` | `AdaptivePowerBank` | 11 | 4 | 2.75× | Tightest `value_limit` headroom (`~100%`) |
| 2 | `practice_0045` | `multiplicative` | `AdaptivePowerBank` | 302 | 32 | 9.44× | Largest magnitude spread (`max_t / min_t`) |
| 3 | `practice_0145` | `shared` | `JointOptimizer` | 706 | 32 | 22.06× | Smallest relative gap between adjacent targets |
| 4 | `practice_0155` | `multiplicative` | `QuotientDAG` | 319 | 31 | 10.29× | Largest relative jump between adjacent targets |
| 5 | `practice_0186` | `independent` | `QuotientDAG` | 252 | 15 | 16.80× | Maximum starting seeds (`8` seeds) |
| 6 | `practice_0074` | `shared` | `GCDFactorTree` | 522 | 32 | 16.31× | Highest pairwise GCD density (non-tiny) |
| 7 | `practice_0114` | `mixed` | `AdaptivePowerBank` | 100 | 13 | 7.69× | Lowest pairwise GCD density / most coprime (non-tiny) |
| 8 | `practice_0005` | `independent` | `JointOptimizer` | 724 | 32 | 22.62× | Highest duplicate-computation rate % (non-tiny) |
| 9 | `practice_0058` | `independent` | `QuotientDAG` | 526 | 30 | 17.53× | Highest multi-target reuse % (non-tiny) |
| 10 | `practice_0018` | `independent` | `AdaptivePowerBank` | 667 | 32 | 20.84× | Deepest instruction dependency chain |

---

## 3. Staged Optimization Plan (`200 → 30 → Discover → 200`)

Every stage is validated strictly via [`vm.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/vm.py) exact replay, keeping only strictly shorter valid programs:

* **V1 — Peephole & Copy/Duplicate Elimination (Zero Math Change):**
  * Implement real value-numbering & copy propagation in `reduction_lab.py` (eliminate `* 1`, `+ 0`, `- 0`, `/ 1` identity copies by folding the source register directly into the next consumer instruction).
  * Deduplicate live-register recomputations (`9,175` instances globally) and prune any dead steps.
* **V2 — Adaptive Seed-Aware Power Bank:**
  * Retain `starting_values` and useful seed multiples/divisors; build only the exact powers of 2 needed by that puzzle instead of a hardcoded `1..2^30` (`31`-step) ladder.
* **V3 — Signed NAF Across `JointOptimizer` Puzzles (`83` puzzles):**
  * Replace unsigned `+`-only chains (`95.9% +`) with signed `+`/`-` representations (exploiting the fact that all `48` registers can be recycled once targets are hit).
* **V4 — Cross-Target Shared DAG & Quotient/Delta Reuse:**
  * Exploit colliding quotients (`Q_i * B`), shared 4–6 bit window sums, and cross-target difference jumps (`T_j = T_i + Δ`) where `Δ` is cheaper than a full half-width NAF chain, evaluated on the 30-puzzle Stress Lab first and then swept across all 200 practice puzzles.
