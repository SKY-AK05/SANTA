# Technical Report: Optimization Passes V1 to V5 on 30 Stress Lab and 200 Practice Puzzles (ASD-STE100)

**Document ID:** `STRESS_LAB_30_ASD_STE100_REPORT.md`  
**Source Data:** [`practice_puzzles.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/practice_puzzles.csv), [`champions_practice_puzzles.json`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/state/champions_practice_puzzles.json), [`stress_lab_30.json`](file:///C:/Users/Aakash/.gemini/antigravity/brain/c5e0e6de-68e3-4951-abfe-9074a4913d93/scratch/stress_lab_30.json)  
**Validator:** [`vm.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/vm.py)  

---

## 1. Purpose and Scope

This report records the test results for five optimization passes: **V1**, **V2**, **V3**, **V4**, and **V5**.  
Tests covered the **30-puzzle Stress Laboratory** and all **200 practice puzzles**.  
No original dataset file or production solver file was changed during these tests.  
All output programs passed exact arithmetic validation in [`vm.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/vm.py).

---

## 2. Test Group Definition

The 30 test puzzles come from three disjoint groups of 10 puzzles each:

1. **Group A (Hardest 10):** Puzzles with the highest instruction-to-lower-bound ratio (`28.22×` to `33.69×`) in the baseline set.
2. **Group B (Messiest 10):** Puzzles with wide value spreads (`1.0` to `9.4` orders of magnitude) and partial factor overlap (`40.4%` to `57.9%` pairwise GCD density).
3. **Group C (Outliers 10):** Puzzles with extreme boundary values, such as `8` starting values, `~100%` value-limit usage, or minimum/maximum target gaps.

---

## 3. Summary of Results Across All 30 Puzzles

| Group | Puzzles | Lower Bound | Original Baseline | After V1 | After V2 | After V3 (`min(V1, V3)`) | After V4 | Total Saved | Reduction (%) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Group A (Hardest)** | 10 | 302 | 9,478 | 8,788 | 8,788 | **5,873** | 5,873 | 3,605 | **38.0%** |
| **Group B (Messiest)** | 10 | 297 | 6,450 | 5,613 | 5,613 | **4,303** | 4,303 | 2,147 | **33.3%** |
| **Group C (Outliers)** | 10 | 253 | 4,129 | 3,631 | 3,631 | **3,201** | 3,201 | 928 | **22.5%** |
| **TOTAL** | **30** | **852** | **20,057** | **18,032** | **18,032** | **13,377** | **13,377** | **6,680** | **33.3%** |

*Note:* For `practice_0018` in Group C, V1 without global deduplication produced `603` instructions, while V3 produced `666` instructions. The combined column retains the shorter valid program (`603`).

### Pass V5 Update on the 30 Stress Lab Puzzles

* **After V3:** `13,377` instructions (`15.70×` lower bound).
* **After V5:** `11,899` instructions (`13.97×` lower bound).
* **V5 Wins:** `28` of `30` puzzles improved beyond V3.
* **V5 Gain vs V3:** `1,478` instructions removed.
* **Total Gain vs Original Baseline (`20,057`):** `8,158` instructions removed (`40.7%` reduction).

---

## 4. Technical Description and Analysis of Each Pass

### 4.1 Pass V1 — Cleanup, Copy Folding, and Value Numbering

**Method:**
1. Trace the baseline program symbolically from the starting registers.
2. Fold identity instructions (`* 1`, `+ 0`, `- 0`, `/ 1`) directly into their source register node.
3. Merge duplicate calculations that produce a value already computed earlier.
4. Remove dead nodes by backward liveness analysis from the unmet targets.
5. Assign 48 VM registers by exact register-lifetime reuse.

**Result:**
* Baseline instructions decreased from **20,057** to **18,032**.
* V1 removed **2,025 instructions** (**10.1%** reduction).
* Group A dropped by **690** instructions (**7.3%**).
* Group B dropped by **837** instructions (**13.0%**).
* Group C dropped by **498** instructions (**12.1%**).

**Cause of Reduction:**  
The baseline programs contained identity copy instructions (`R_pow * 1 -> R_scratch`) and repeated calculations that the existing [`reduction_lab.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/reduction_lab.py) stub did not remove.

---

### 4.2 Pass V2 — Adaptive Power-of-2 Bank

**Method:**
1. Identify the exact powers of 2 used by non-power instructions after V1.
2. Check whether squaring (`*`) skips unused intermediate powers of 2 in fewer steps than sequential doubling (`+`).

**Result:**
* Instructions remained at **18,032** (**0** additional instructions removed).

**Cause of Zero Gain:**  
Each 30-target puzzle splits targets into approximately 60 large quotients and remainders. Those 60 numbers use nearly every power of 2 from $2^0$ to $2^{30}$. Sequential doubling remains the shortest way to build the full set.

---

### 4.3 Pass V3 — Signed Non-Adjacent Form (NAF) and Cross-Target Tree

**Method:**
1. Split each target $T$ by a power-of-2 base $B = 2^S$ (testing $S \in \{24, 26, 28, 30\}$) into $Q = \lfloor T / B \rfloor$ and $R = T \bmod B$.
2. Construct $Q$ and $R$ with signed Non-Adjacent Form (`+` and `-`), starting directly from the two highest powers to avoid `* 1` copies.
3. Build a Minimum Spanning Tree across targets to select the cheaper option: direct NAF synthesis or derivation from a parent target (`+`, `-`, `*`).
4. Run V1 cleanup on each candidate and validate with [`vm.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/vm.py).

**Result:**
* Instructions decreased from **18,032** (V1) to **13,377** (`min(V1, V3)`).
* V3 removed **4,655** more instructions beyond V1.
* Total reduction against the original baseline (**20,057**) reached **6,680 instructions** (**33.3%**).
* Group A achieved the largest drop: **9,478** to **5,873** (**38.0%** reduction).

**Cause of Reduction:**  
All 10 puzzles in Group A originally used `JointOptimizer`, which used `95.9%` `+` operations and only `0.2%` `-` operations. Signed NAF reduces non-zero binary terms from `~50%` to `~33%` per 30-bit half.

---

### 4.4 Pass V4 — Signed Split, NAF Pair Caching, and Seed Powers

**Method:**
1. Test the alternative signed split $T = (Q + 1) B - (B - R)$ whenever $(Q + 1) B \le \text{value\_limit}$.
2. Mine repeated signed power pairs across all $Q$ and $R$ terms (Byte-Pair Encoding) and cache them as shared nodes.
3. Add seed powers ($s^k \le \text{value\_limit}$) and pairwise seed products ($s_i \times s_j$) to the Minimum Spanning Tree.

**Result:**
* Instructions remained at **13,377** (**0** additional instructions removed beyond V3).

**Cause of Zero Gain:**
1. **Register Limit:** The $2^0 \dots 2^{30}$ power bank occupies `31` of the `48` registers, and starting seeds occupy `1` to `8` registers. Adding `6` to `20` persistent sub-expression nodes exceeds the `48`-register limit and causes allocation failure.
2. **Existing Value Numbering:** Pass V1 already merges exact repeated partial sums across $Q$ and $R$.
3. **Seed Tree Limitation:** Single-seed powers $s^k$ do not match mixed prime products ($2^a \times 3^b \times 5^c$) in `multiplicative` puzzles.

---

### 4.5 Pass V5 — Low-Register Representation and BPE Pair Caching

**Method:**
1. Replace the `31`-register $2^0 \dots 2^{30}$ bank with a smaller power bank (`2^12`, `2^16`, or `2^20`).
2. Free `20+` registers for persistent sub-expression storage.
3. Cache frequent Byte-Pair Encoding (BPE) pairs (`m=24`) and build factor trees across targets.
4. Validate every candidate program in [`vm.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/vm.py).

**Result:**
* On the **30 Stress Lab puzzles**, instructions decreased from **13,377** (V3) to **11,899** (V5).
* V5 won on **28 of 30** Stress Lab puzzles and saved **1,478** instructions beyond V3.
* On **all 200 puzzles**, instructions decreased from **66,473** (V3) to **60,230** (V5).
* V5 won on **175 of 200** puzzles and saved **6,243** instructions beyond V3.

**Cause of Reduction:**  
The smaller power bank removes the `48`-register ceiling that blocked V4. Freed registers hold shared BPE pairs across multiple targets.

---

## 5. Complete Puzzle-by-Puzzle Results (All 30 Puzzles)

### Group A — Hardest 10

| Puzzle ID | Family | Baseline Solver | LB | Orig | V1 | V2 | V3 | V4 | Saved vs Orig | Reduction (%) | Valid |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| `practice_0034` | `independent` | `JointOptimizer` | 29 | 977 | 918 | 918 | **611** | 611 | 366 | 37.5% | True |
| `practice_0151` | `independent` | `JointOptimizer` | 30 | 991 | 930 | 930 | **626** | 626 | 365 | 36.8% | True |
| `practice_0055` | `independent` | `JointOptimizer` | 32 | 1,056 | 991 | 991 | **647** | 647 | 409 | 38.7% | True |
| `practice_0054` | `independent` | `JointOptimizer` | 32 | 1,055 | 990 | 990 | **648** | 648 | 407 | 38.6% | True |
| `practice_0062` | `independent` | `JointOptimizer` | 29 | 945 | 886 | 886 | **579** | 579 | 366 | 38.7% | True |
| `practice_0191` | `independent` | `JointOptimizer` | 28 | 902 | 769 | 769 | **565** | 565 | 337 | 37.4% | True |
| `practice_0161` | `mixed` | `JointOptimizer` | 28 | 838 | 781 | 781 | **529** | 529 | 309 | 36.9% | True |
| `practice_0183` | `mixed` | `JointOptimizer` | 30 | 898 | 837 | 837 | **555** | 555 | 343 | 38.2% | True |
| `practice_0199` | `independent` | `JointOptimizer` | 32 | 913 | 848 | 848 | **546** | 546 | 367 | 40.2% | True |
| `practice_0037` | `independent` | `JointOptimizer` | 32 | 903 | 838 | 838 | **567** | 567 | 336 | 37.2% | True |

### Group B — Messiest 10

| Puzzle ID | Family | Baseline Solver | LB | Orig | V1 | V2 | V3 | V4 | Saved vs Orig | Reduction (%) | Valid |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| `practice_0060` | `mixed` | `JointOptimizer` | 29 | 805 | 747 | 747 | **517** | 517 | 288 | 35.8% | True |
| `practice_0028` | `mixed` | `JointOptimizer` | 31 | 758 | 620 | 620 | **465** | 465 | 293 | 38.7% | True |
| `practice_0002` | `mixed` | `JointOptimizer` | 29 | 816 | 757 | 757 | **532** | 532 | 284 | 34.8% | True |
| `practice_0012` | `mixed` | `JointOptimizer` | 29 | 765 | 707 | 707 | **504** | 504 | 261 | 34.1% | True |
| `practice_0027` | `shared` | `JointOptimizer` | 31 | 668 | 547 | 547 | **417** | 417 | 251 | 37.6% | True |
| `practice_0032` | `multiplicative` | `JointOptimizer` | 31 | 402 | 333 | 333 | **333** | 333 | 69 | 17.2% | True |
| `practice_0071` | `shared` | `JointOptimizer` | 28 | 617 | 561 | 561 | **405** | 405 | 212 | 34.4% | True |
| `practice_0101` | `shared` | `JointOptimizer` | 29 | 536 | 434 | 434 | **304** | 304 | 232 | 43.3% | True |
| `practice_0063` | `multiplicative` | `JointOptimizer` | 28 | 420 | 339 | 339 | **258** | 258 | 162 | 38.6% | True |
| `practice_0179` | `independent` | `AdaptivePowerBank` | 32 | 663 | 568 | 568 | **568** | 568 | 95 | 14.3% | True |

### Group C — Structural Outliers 10

| Puzzle ID | Family | Baseline Solver | LB | Orig | V1 | V2 | V3 (`min(V1,V3)`) | V4 | Saved vs Orig | Reduction (%) | Valid |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| `practice_0056` | `tiny` | `AdaptivePowerBank` | 4 | 11 | 7 | 7 | **7** | 7 | 4 | 36.4% | True |
| `practice_0045` | `multiplicative` | `AdaptivePowerBank` | 32 | 302 | 262 | 262 | **257** | 257 | 45 | 14.9% | True |
| `practice_0145` | `shared` | `JointOptimizer` | 32 | 706 | 644 | 644 | **441** | 441 | 265 | 37.5% | True |
| `practice_0155` | `multiplicative` | `QuotientDAG` | 31 | 319 | 269 | 269 | **269** | 269 | 50 | 15.7% | True |
| `practice_0186` | `independent` | `QuotientDAG` | 15 | 252 | 211 | 211 | **211** | 211 | 41 | 16.3% | True |
| `practice_0074` | `shared` | `GCDFactorTree` | 32 | 522 | 440 | 440 | **440** | 440 | 82 | 15.7% | True |
| `practice_0114` | `mixed` | `AdaptivePowerBank` | 13 | 100 | 85 | 85 | **85** | 85 | 15 | 15.0% | True |
| `practice_0005` | `independent` | `JointOptimizer` | 32 | 724 | 659 | 659 | **437** | 437 | 287 | 39.6% | True |
| `practice_0058` | `independent` | `QuotientDAG` | 30 | 526 | 451 | 451 | **451** | 451 | 75 | 14.3% | True |
| `practice_0018` | `independent` | `AdaptivePowerBank` | 32 | 667 | 603 | 603 | **603** | 603 | 64 | 9.6% | True |

---

## 6. Full 200-Puzzle Sweep Results

### 6.1 Overall Progression and Validation

| Stage | Total Instructions | Saved vs Orig | Reduction (%) | Ratio to LB (`5,288`) | Valid Programs |
|---|---:|---:|---:|---:|:---:|
| **Original Baseline** | 89,189 | — | — | 16.87× | 200 / 200 |
| **After V1 (Cleanup + CSE)** | 77,575 | 11,614 | 13.0% | 14.67× | 200 / 200 |
| **After V3 (Signed NAF + MST)** | 66,473 | 22,716 | 25.5% | 12.57× | 200 / 200 |
| **After V5 (Low-Register + BPE)** | **60,230** | **28,959** | **32.5%** | **11.39×** | **200 / 200** |

* **Reverse-Order Verification:** All `200` puzzles passed [`vm.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/vm.py) validation in forward order and reverse order for V1 + V3 (`66,473`).
* **V5 Win Rate:** V5 improved **175 of 200** puzzles beyond V3 and saved **6,243** instructions.

### 6.2 Results by Puzzle Family (Orig to V3)

| Family | Puzzles | Lower Bound | Original | After V1 | After V3 | V3 Reduction (%) | V3 Ratio to LB |
|---|---:|---:|---:|---:|---:|---:|---:|
| `tiny` | 16 | 36 | 110 | 72 | 69 | 37.3% | 1.92× |
| `multiplicative` | 40 | 1,161 | 11,181 | 9,379 | 8,631 | 22.8% | 7.43× |
| `shared` | 51 | 1,428 | 21,631 | 18,424 | 16,391 | 24.2% | 11.48× |
| `mixed` | 48 | 1,356 | 27,877 | 24,503 | 20,095 | 27.9% | 14.82× |
| `independent` | 45 | 1,307 | 28,390 | 25,197 | 21,287 | 25.0% | 16.29× |

### 6.3 Results by Baseline Solver (Orig to V3)

| Baseline Solver | Puzzles | Original | After V1 | After V3 | V3 Reduction (%) |
|---|---:|---:|---:|---:|---:|
| `GCDFactorTree` | 36 | 14,363 | 12,231 | 12,230 | 14.9% |
| `JointOptimizer` | 83 | 45,145 | 39,920 | 28,828 | 36.1% |
| `QuotientDAG` | 39 | 16,007 | 13,701 | 13,699 | 14.4% |
| `AdaptivePowerBank` | 42 | 13,674 | 11,723 | 11,716 | 14.3% |

### 6.4 Top 10 V5 Wins Across 200 Puzzles

| Puzzle ID | Family | After V3 | After V5 | Saved vs V3 | Winning Strategy |
|---|---|---:|---:|---:|---|
| `practice_0082` | `mixed` | 610 | 387 | 223 | `V5_lowreg(2^12,m=24)` |
| `practice_0132` | `mixed` | 513 | 295 | 218 | `V5_lowreg(2^12,m=24)` |
| `practice_0157` | `shared` | 403 | 269 | 134 | `V5_lowreg(2^16,m=24)` |
| `practice_0073` | `shared` | 381 | 259 | 122 | `V5_lowreg(2^16,m=24)` |
| `practice_0032` | `multiplicative` | 333 | 228 | 105 | `V5_lowreg(2^20,m=24)` |
| `practice_0037` | `independent` | 567 | 466 | 101 | `V5_lowreg(2^16,m=24)` |
| `practice_0002` | `mixed` | 532 | 438 | 94 | `V5_lowreg(2^16,m=24)` |
| `practice_0065` | `mixed` | 480 | 395 | 85 | `V5_lowreg(2^20,m=24)` |
| `practice_0181` | `independent` | 535 | 451 | 84 | `V5_lowreg(2^16,m=24)` |
| `practice_0060` | `mixed` | 517 | 435 | 82 | `V5_lowreg(2^12,m=24)` |

---

## 7. Key Findings and Next Actions

1. **V1 removes immediate waste across all solvers:** Copy folding, live CSE, and dead-node removal cut **11,614** instructions (`13.0%`) across all `200` puzzles.
2. **V3 solves the `JointOptimizer` unsigned-addition bottleneck:** Signed NAF and cross-target MST cut `JointOptimizer` puzzles by **36.1%** (`45,145` to `28,828`).
3. **V2 and V4 fail under the 31-register power bank:** Full $2^0 \dots 2^{30}$ banks leave too few free registers for persistent sub-expression caching.
4. **V5 breaks the register ceiling:** Using `2^12`, `2^16`, or `2^20` bases frees `20+` registers for BPE pair caching (`m=24`). V5 wins on **175 of 200** puzzles and lowers the 200-puzzle total to **60,230** (**32.5%** below baseline).
5. **Next Actions:**
   * Apply the **V1 + V3 + V5** pipeline to the `1,000` competition puzzles in [`puzzles.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/puzzles.csv).
   * Target `independent` (`16.29×` LB at V3) and `mixed` (`14.82×` LB at V3) puzzles with deeper cross-target factoring and prime-tree search.
