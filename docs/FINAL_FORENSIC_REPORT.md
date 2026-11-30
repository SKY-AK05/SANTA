# Santa 2026 — Final Forensic Research Report (Reports 1–8)

> **Scope:** Complete competition mechanics audit, 200-puzzle baseline instruction forensics ([`champions_practice_puzzles.json`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/state/champions_practice_puzzles.json)), cross-cohort reconciliation across all three **distinct** 10-puzzle studies, and strict evidence classification (**Observed Facts · Interpretations · Hypotheses · Unknowns**).  
> **Target Philosophy:** `10,000` is treated as a directional moonshot; the real objective is driving total instructions **as close to the theoretical floor as mathematically possible**.

---

## Report 1 — Competition Mechanics, VM Rules & Scoring Floor

Verified directly against [`vm.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/vm.py), [`practice_puzzles.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/practice_puzzles.csv), and [`puzzles.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/puzzles.csv):

* **Machine Model:** 48 integer registers (`R0..R47`), initialized with `starting_values` in `R0..R{k-1}` and `0` elsewhere.
* **Allowed Instructions:** `[op, s1, s2, d]` where `op ∈ {'+', '-', '*', '/'}`.
  * Division `/` requires exact divisibility (`v1 % v2 == 0`) and `v2 != 0`.
  * All results must satisfy `0 <= res <= value_limit` (and public rules cap programs at 4,096 instructions / 128 KiB).
* **Critical Target Persistence Rule:** A target is marked satisfied **the moment it is written into any register** (`val in target_set -> satisfied.add(val)` in `vm.py`). **Targets do NOT need to remain in registers at termination.** In `champions_practice_puzzles.json`, **173 / 200 (86.5%)** valid programs overwrite target registers before finishing. All 48 registers are reusable scratch memory.
* **Scoring & True Theoretical Floors:** Score = sum of instruction counts across all puzzles (lower is better). Since each instruction produces 1 value:
  * **Practice Set (`practice_puzzles.csv`, 200 puzzles):** `5,294` total targets, theoretical floor = **`5,288` instructions** (`26.44`/puzzle). Current champions total **`89,189`** (`445.9`/puzzle, **`16.87×` floor**).
  * **Scored Set (`puzzles.csv`, 1,000 puzzles):** `26,902` total targets, theoretical floor = **`26,898` instructions** (`26.90`/puzzle). *(Thus, `10,000` is below the information-theoretic floor of `puzzles.csv`, making it a directional ambition rather than a reachable number on 1,000 puzzles.)*

---

## Report 2 — Baseline Dataset & Champion Profile (200 Practice Puzzles)

### A. By Puzzle Family (`champions_practice_puzzles.json`)

| Family | Puzzles | Targets | Floor (`LB`) | Total Champion Len | Avg Len | Inst / Target | Ratio (`Len / LB`) | Ops (`+ / - / * / /`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `tiny` | 16 | 42 | 36 | **110** | 6.9 | 2.62 | **3.06×** | 59.1% / 12.7% / 15.5% / 12.7% |
| `multiplicative` | 40 | 1,161 | 1,161 | **11,181** | 279.5 | 9.63 | **9.63×** | 68.9% / 20.6% / 10.2% / 0.4% |
| `shared` | 51 | 1,428 | 1,428 | **21,631** | 424.1 | 15.15 | **15.15×** | 69.4% / 18.8% / 11.6% / 0.2% |
| `mixed` | 48 | 1,356 | 1,356 | **27,877** | 580.8 | 20.56 | **20.56×** | 79.9% / 11.5% / 8.5% / 0.2% |
| `independent` | 45 | 1,307 | 1,307 | **28,390** | 630.9 | 21.72 | **21.72×** | 69.2% / 20.0% / 10.6% / 0.2% |
| **ALL 200** | **200** | **5,294** | **5,288** | **89,189** | **445.9** | **16.85** | **16.87×** | **72.5% / 17.1% / 10.1% / 0.2%** |

### B. Strict Separation of the Three 10-Puzzle Study Cohorts

Each prior markdown document analyzed **10 completely different puzzles** (zero overlap across all 30 puzzle IDs):

| Cohort | Source Document | Exact 10 Puzzle IDs | LB Sum | Champion Total | Champion Avg | `Len / LB` | Cohort Finding |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **Cohort 1 (Watchlist 10)** | [`TOP_10_PUZZLE_BREAKDOWN.md`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/TOP_10_PUZZLE_BREAKDOWN.md) | `0191, 0122, 0034, 0037, 0199, 0046, 0055, 0100, 0195, 0054` | 304 | **8,106** | 810.6 | **26.66×** | Hardest `independent` 1–2 seed plateaus; 87%–92% of bits sit in unique co-factors $U$. |
| **Cohort 2 (Cross-Family 10)** | [`CROSS_FAMILY_10_PUZZLE_BREAKDOWN.md`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/CROSS_FAMILY_10_PUZZLE_BREAKDOWN.md) & [`BASIS_DECOMPOSITION_STUDY.md`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/BASIS_DECOMPOSITION_STUDY.md) | `0001, 0002, 0003, 0004, 0005, 0007, 0008, 0009, 0019, 0171` | 301 | **5,371** | 537.1 | **17.84×** | Exposes tri-modal split (`multiplicative` $R^2 \approx 0.10\text{--}0.22$ vs `mixed` vs `independent`) and `C_residuals` = 82%–88%. |
| **Cohort 3 (Fresh Stratified 10)** | [`SHARED_BASIS_DISCOVERY_FRESH_10_PUZZLES.md`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/SHARED_BASIS_DISCOVERY_FRESH_10_PUZZLES.md) | `0013, 0030, 0066, 0083, 0084, 0090, 0095, 0160, 0167, 0181` | 303 | **5,076** | 507.6 | **16.75×** | Replayed `Q*B+R` (`15,266`) saves 6.77% over binary ref (`16,375`), but existing champions (`5,076`) are **3× better**! |

---

## Report 3 & 4 — Instruction Forensics & Arithmetic Behavior (Inside the 89,189 Instructions)

Dissecting every instruction in all 200 champion programs reveals **why** `89,189` is `16.87×` above the floor:

| Solver in Champions | Puzzles | Total Len | Avg Len | `Len / LB` | `+` % | `-` % | `*` % | `/` % | Feeds $\ge 2$ Targets | Dup Ever |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`JointOptimizer`** | **83** | **45,145** | 543.9 | **21.67×** | **95.9%** | **0.2%** | **3.8%** | 0.2% | **8.5%** | 17.7% |
| `AdaptivePowerBank` | 42 | 13,674 | 325.6 | **13.65×** | 48.4% | **34.9%** | 16.4% | 0.3% | **49.6%** | 14.9% |
| `QuotientDAG` | 39 | 16,007 | 410.4 | **14.09×** | 48.3% | **34.8%** | 16.7% | 0.2% | **49.3%** | 14.6% |
| `GCDFactorTree` | 36 | 14,363 | 399.0 | **13.46×** | 49.2% | **33.6%** | 16.9% | 0.3% | **49.5%** | 15.0% |

### Major Forensic Discoveries from the Actual Programs
1. **Only 5.9% of Instructions Hit Targets (`5,288 / 89,189`):** The remaining **94.1% (`83,894` instructions)** are intermediate scaffolding. Dead instructions are virtually zero (`7` total, all in `tiny`).
2. **All Four Solvers Are Variations of a 31-Step Power-of-2 Bank:** Tracing `practice_0191` (`JointOptimizer`), `practice_0013` (`GCDFactorTree`), and `practice_0090` (`QuotientDAG`) shows **all three** start by generating `1, 2, 4, ..., 2^30` (`5,796` setup instructions = `6.50%` of the entire dataset), **completely ignoring the actual starting seeds** (even when `2` is already in `R0`!).
3. **`JointOptimizer` Is the Single Biggest Source of Waste (`50.6%` of Total Score):**
   * It owns **all 10 of the least efficient puzzles** (`28.7×` to `33.7×` LB, e.g., `practice_0034` at `977` and `practice_0055` at `1,056`).
   * Unlike the other 3 solvers (which use signed Non-Adjacent Form `+`/`-` splitting at ~34% `-` and `2^30` chunking at ~16.7% `*`), `JointOptimizer` uses **95.9% `+` and 0.2% `-`**—paying full unsigned Hamming-weight additions!
4. **`9.79%` Pure Identity/Copy Waste (`8,735` Instructions):**
   * Across all 200 programs, **8,735 instructions (`9.79%`)** perform no-op copies like `R_pow * 1 -> R_scratch` (`* 1`, `+ 0`, `- 0`, `/ 1`) just to load an existing power of 2 into an accumulator register before adding/subtracting!
   * Even more broadly, **9,175 instructions (`10.3%`)** compute a value already sitting live in another register, and **14,534 (`16.3%`)** recompute a value previously computed.

---

## Report 5 & 6 — Intermediate Value Reuse & Efficiency Extremes

* **Target-Specific vs. Multi-Target Scaffolding:** Across the 200 champions, **`28.7%` (`25,603`)** of instructions feed $\ge 2$ targets, while **`65.4%`** are single-target-only scaffolding. Notice the split: in `AdaptivePowerBank`/`QuotientDAG`/`GCDFactorTree`, **49.3%–49.6%** of instructions feed $\ge 2$ targets (mostly the shared `2^30` power bank); in `JointOptimizer`, only **8.5%** do.
* **Best vs. Worst Efficiency (Non-Tiny):**
  * **Most Efficient:** `practice_0170` (`multiplicative`, `64` steps / `11` LB = **5.82×**), `practice_0007` (`197` / `29` = **6.79×**), `practice_0108` (`212` / `30` = **7.07×**).
  * **Least Efficient:** `practice_0034` (`independent`, `977` / `29` = **33.69×**), `practice_0151` (`991` / `30` = **33.03×**), `practice_0055` (`1,056` / `32` = **33.00×**), `practice_0054` (`1,055` / `32` = **32.97×**).

---

## Report 7 — Empirical Puzzle Classification (Across All 200 Puzzles)

1. **`tiny` (16 puzzles, `3.06×` LB):** 1–9 small targets, avg `6.9` instructions.
2. **`multiplicative` (40 puzzles, `9.63×` LB) & `shared` (51 puzzles, `15.15×` LB):** Wide exponential target spreads (`10^3×` to `10^8×`), high seed divisibility, dense pairwise GCD graphs (`49%–71%`). Targets step up from small to large.
3. **`mixed` (48 puzzles, `20.56×` LB):** Super-linear spreads (`10^6×–10^8×`), $R^2 \approx 0.82\text{--}0.86$, mixing small seed powers with large arbitrary offsets.
4. **`independent` (45 puzzles, `21.72×` LB):** Flat single-decade plateaus (`10^{11}`, `10^{14}`, or `10^{17}` with `<10×` spread), 87%–94% of bits locked in unique prime/coprime co-factors $U$, and `26.7×` LB on the hardest 1–2 seed watchlist.

---

## Report 8 — Opportunity Report (Facts vs. Interpretations vs. Hypotheses vs. Unknowns)

### Observed Facts (Directly Measured)
1. **Existing champion score (`89,189`) is `16.87×` the `5,288` floor**, while the scored `puzzles.csv` floor is `26,898`.
2. **`JointOptimizer` alone accounts for `45,145 / 89,189` (`50.6%`)** of the baseline score while almost never using `-` (`0.2%`) or multi-target sharing (`8.5%`).
3. **`8,735` instructions (`9.79%`)** are literal identity copies (`* 1`, `+ 0`, etc.), and **`5,796` (`6.50%`)** are blind `1..2^30` setup steps that ignore existing seeds.
4. **In all representation experiments (`TOP_10`, `CROSS_FAMILY_10`, `SHARED_BASIS_10`), `C_residuals` dominates:** small-prime GCDs leave `87%–94%` of bits in unique `U`s, naive delta chaining saves only `3.5%–12.9%`, and single-basis `Q*B+R` saves only `6.77%` because `C_residuals` is `95.7%` of total cost.

### Interpretations
1. **Why existing champions beat single-basis `Q*B+R` by 3× (`5,076` vs `15,266` on Cohort 3):** Because `2^30` signed-NAF quotient splitting + occasional target-to-target difference chaining (as seen in `practice_0090` steps `38–47`) cuts both half-sizes (`Q` and `R`) and signed non-zero digit density.
2. **Why `89,189` still sits far above `5,288`:** Even the best current solvers use a generic `2^30` power-of-2 bank (`31` registers locked for `1..2^30`), never factor/chain large shared bases across targets, never use `-`/`/` to jump from nearby targets globally, and waste ~10% of all instructions on `* 1` copies.

### Hypotheses (Actionable Research Leads to Drive Score Downward)
1. **Immediate Zero-Risk Floor Cut (`~15%–25%` estimated):** Eliminating `* 1` copy instructions (`-8,735`), replacing `JointOptimizer`'s unsigned `+`-only chains with signed NAF + multi-register reuse (all 48 registers are free to overwrite!), and keeping a puzzle's seeds in the base dictionary rather than rebuilding `2, 4, ...` blindly.
2. **True Seed- & Target-DAG Synthesis (Targeting `2×–4×` Deeper Compression):**
   * **On `multiplicative`/`shared`:** Actually build a **true seed-factor / product DAG** instead of falling back to `2^30` binary NAF.
   * **On flat plateaus (`independent`/`mixed`):** Choose bases `B` to **maximize exact `Q` collisions** (like `practice_0084` targets #6–#9 sharing `Q = 11,103,944`) or **cross-target delta-tree MSTs** (since `practice_0003` has `T4 - T3 = 579`, `practice_0083` has `T5 - T4 = 65`, `practice_0084` has `T13 - T12 = 138`) rather than sorted-index adjacent differences!
   * **Shared Binary-Prefix / Windowed-Base DAG:** Build a shared dictionary of 4–6 bit windows / multi-base components so `C_residuals` is synthesized jointly across all 30 targets instead of `30 × 2` isolated NAF chains.

### Unknowns
1. How far below `5,076` (Cohort 3) and `89,189` (all 200) a joint cross-target DAG + seed-aware solver can push—specifically, what the true practical addition-chain lower bound is for 30 independent 60-bit numbers.
2. Whether `practice_0037` (the lone $p < 0.001$ supra-linear puzzle on the watchlist) admits an exact compact arithmetic recurrence.
