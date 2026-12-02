# Santa 2026 — Practice Puzzles Forensic Analysis & Watchlist

> **File Analyzed:** [`practice_puzzles.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/practice_puzzles.csv)  
> **Date:** November 2026  
> **Status:** Read-only forensic analysis of baseline puzzle properties

---

## 1. High-Level Summary

* **Total Puzzles in Practice Dataset:** Exactly **200 puzzles** (`practice_0001` through `practice_0200`).
* **Comparison with Test Set:** The main competition test set ([`puzzles.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/puzzles.csv)) contains **1,000 scored puzzles**.
* **Overall Goal:** Deeply understand puzzle generation structure, target topologies, constraints, and structural complexity before building solvers or running optimization sweeps.

---

## 2. Dataset Schema

Each row in `practice_puzzles.csv` provides 8 core attributes:

| Column | Data Type | Description |
| :--- | :--- | :--- |
| `id` | String | Unique puzzle identifier (`practice_0001` .. `practice_0200`). |
| `starting_values` | JSON list of int | Initial constant values loaded into registers at start ($R_0, R_1, \dots$). |
| `targets` | JSON list of int | All target integers that must each appear at least once in a register during program execution (once created, the register may be overwritten). |
| `value_limit` | Int (64-bit) | Strict upper bound for all register values ($0 \le \text{val} \le \text{value\_limit}$). Intermediate overflow or underflow invalidates the program. |
| `registers` | Int | Total number of registers available on the VM. Fixed across the entire dataset. |
| `family` | String | Algorithmic generator archetype (`shared`, `mixed`, `independent`, `multiplicative`, `tiny`). |
| `design_tier` | String | Difficulty tier assigned by creators (`easy`, `medium`, `hard`). |
| `lower_bound` | Int | Theoretical minimum instruction lower bound (DAG lower bound). |

---

## 3. Dataset Distribution & Properties

### A. Register Hardware Constraint
* **Fixed at 48 registers** (`registers = 48`) across all 200 puzzles.
* The VM architecture never expands or contracts available storage.

### B. Puzzle Families & Difficulty Tiers

| Family | Easy | Medium | Hard | Total | Share | Archetype Intent |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **shared** | 0 | 5 | 46 | **51** | 25.5% | Targets generated from shared sub-expressions with high intermediate value reuse. |
| **mixed** | 0 | 4 | 44 | **48** | 24.0% | Combines addition, subtraction, and multiplication chains. |
| **independent**| 0 | 3 | 42 | **45** | 22.5% | Targets branch early with minimal shared factors. |
| **multiplicative**| 0 | 2 | 38 | **40** | 20.0% | Dominantly power, product, and prime-factor trees. |
| **tiny** | 16 | 0 | 0 | **16** | 8.0% | Small sandbox puzzles (1–9 targets, small integers). |
| **Total** | **16 (8%)** | **14 (7%)** | **170 (85%)** | **200** | **100%** | **Heavily skewed toward Hard tier (85%)** |

### C. Targets per Puzzle
* **Range:** **1** target (tiny easy puzzles) to **32** targets (hard puzzles).
* **Mean:** **26.47 targets** per puzzle.
* **Total Targets:** **5,294 targets** across all 200 puzzles.
* With 48 total registers, targets only need to appear once in any register and can be overwritten afterward (`vm.py`), leaving all 48 registers available as reusable working memory (subject only to keeping live intermediates).

### D. Starting Values (Seeds)
* **Range:** **1 to 8** starting values.
* **Mean:** **3.4 starting values** per puzzle.
* In most puzzles, seeds are small numbers like `[2, 3, 5, 7, 16]`. In some `independent` puzzles, seeds are large anchor values (e.g. `[776, 1324, 1429]`, `[1296, 1791]`).

### E. Theoretical Lower Bounds (`lower_bound`)
* **Range:** **1 to 32** instructions.
* **Mean:** **26.44 instructions** per puzzle.
* **Sum of Lower Bounds:** **5,288 instructions** across all 200 puzzles.
* *Observation:* The lower bound average ($26.44$) matches the target count average ($26.47$) almost exactly 1:1, reflecting the DAG lower bound where each target requires $\ge 1$ dedicated instruction if not already present in the initial seeds.

### F. Value Limits (`value_limit`)
* **Range:** From **7** (tiny easy puzzles) up to **$9.98 \times 10^{17}$** ($\approx 10^{18}$, fitting within unsigned 64-bit integers).

---

## 4. Critical Methodological Principle

> **"Independent" is a puzzle-generation label, not yet a measured property of the actual target set.**

Even if targets were generated under an `independent` tree branch, they might coincidentally or structurally share:
1. **Common Divisors & Shared Factors:** Targets may share prime factors or common moduli.
2. **Arithmetic Differences:** Target pairs $(T_j - T_i)$ may yield convenient small numbers or match other targets.
3. **Multiples & Power Alignments:** Targets may sit near powers of 2, 3, or the seeds themselves.
4. **Near-Identical Arithmetic Constructions:** Two seemingly distinct targets may share 80%+ of their computation path and diverge only in the final step.
5. **Shared Stepping Stones:** A single intermediate value could unlock multiple targets regardless of how the generator intended to separate them.

Therefore, we do not conclude that `independent` puzzles are mathematically irreducible or that other families are inherently easier. Labels are treated as metadata hints, pending empirical mathematical profiling.

---

## 5. Initial Difficulty Watchlist

This watchlist represents our **preliminary structural constraint ranking** based on observable parameters: target count (28–32), seed scarcity (1–2 seeds), scale explosion ($10^{15} \to 10^{18}$), and headroom tightness:

### Primary Watchlist: Top 10 Structurally Constrained Puzzles

| Rank | Puzzle ID | Family | Targets | Seeds | Seed Values | Max Target Value | Value Limit | Structural Constraint Profile |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **1** | **`practice_0191`** | `independent` | **28** | **1** | `[136]` | $9.83 \times 10^{17}$ | $9.88 \times 10^{17}$ | 1 seed, $10^{18}$ span, tightest headroom (max target is 99.5% of value limit). |
| **2** | **`practice_0122`** | `independent` | **29** | **1** | `[732]` | $8.87 \times 10^{17}$ | $9.15 \times 10^{17}$ | 1 seed, 29 targets across 17 orders of magnitude. |
| **3** | **`practice_0034`** | `independent` | **29** | **1** | `[1100]` | $9.21 \times 10^{17}$ | $9.85 \times 10^{17}$ | 1 seed, 29 targets, large seed starting point. |
| **4** | **`practice_0037`** | `independent` | **32** | **1** | `[591]` | $9.19 \times 10^{14}$ | $2.71 \times 10^{15}$ | **Maximum targets (32)** from a single seed number. |
| **5** | **`practice_0199`** | `independent` | **32** | **1** | `[724]` | $9.84 \times 10^{14}$ | $2.61 \times 10^{15}$ | **Maximum targets (32)** from a single seed number. |
| **6** | **`practice_0046`** | `independent` | **30** | **1** | `[657]` | $9.98 \times 10^{14}$ | $3.34 \times 10^{15}$ | 1 seed, 30 targets. |
| **7** | **`practice_0055`** | `independent` | **32** | **2** | `[362, 979]` | $9.49 \times 10^{17}$ | $9.49 \times 10^{17}$ | **Maximum targets (32)**, ceiling matches max target exactly. |
| **8** | **`practice_0100`** | `independent` | **31** | **2** | `[141, 473]` | $9.35 \times 10^{17}$ | $9.50 \times 10^{17}$ | 31 targets, scale to $10^{18}$, only 2 seeds. |
| **9** | **`practice_0195`** | `independent` | **29** | **1** | `[1782]` | $9.64 \times 10^{14}$ | $2.98 \times 10^{15}$ | 1 seed, 29 targets from single large seed. |
| **10** | **`practice_0054`** | `independent` | **32** | **2** | `[1296, 1791]` | $9.25 \times 10^{17}$ | $9.97 \times 10^{17}$ | **Maximum targets (32)**, scale to $10^{18}$, 2 large seeds. |

---

### Cross-Family Hardest Candidates

To test whether non-independent families present equal or greater computational challenges, we track the most structurally constrained candidates from each family:

| Family | Puzzle ID | Targets | Seeds | Seed Values | Max Target Value | Value Limit | Key Constraint Profile |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **`mixed`** | **`practice_0171`** | **32** | **2** | `[6, 33]` | $9.61 \times 10^{17}$ | $9.65 \times 10^{17}$ | Maximum targets (32), small seeds, $10^{18}$ span. |
| **`mixed`** | **`practice_0003`** | **31** | **2** | `[16, 31]` | $9.51 \times 10^{17}$ | $9.93 \times 10^{17}$ | 31 targets, mixed operations needed to reach arbitrary offsets. |
| **`shared`** | **`practice_0019`** | **32** | **2** | `[20, 34]` | $9.65 \times 10^{17}$ | $9.66 \times 10^{17}$ | Maximum targets (32), ceiling nearly matches max target. |
| **`multiplicative`**| **`practice_0155`** | **31** | **3** | `[6, 10, 26]` | $6.48 \times 10^{16}$ | $6.57 \times 10^{16}$ | 31 targets, deep prime factorization tree needed. |

---

## 6. Next Steps for Forensic Analysis

1. **Target-Level Factor & GCD Matrix:** Check actual prime factors and greatest common divisors across targets in the watchlist.
2. **Difference Matrix Analysis:** Measure $(T_j - T_i)$ to see if "independent" targets actually cluster around common differences.
3. **Baseline Instruction Forensics:** Reconstruct existing baseline solutions to determine how instructions are currently spent on these puzzles.
