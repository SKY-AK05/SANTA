# Detailed Analysis: 1,000-Puzzle Competition Run (V1 + V3 + V5) and Next Algorithms

**Input Dataset:** [`puzzles.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/puzzles.csv) (`1,000` puzzles, `26,902` targets, `26,898` lower bound)  
**Submission File:** [`submission_1000_v1_v3_v5.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_v1_v3_v5.csv)  
**Validator:** [`vm.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/vm.py)  

---

## 1. Executive Summary

The V1 + V3 + V5 pipeline solved all `1,000` competition puzzles in **`38.01` seconds** on `12` parallel workers.  
All `1,000` programs passed forward and reverse-order validation in [`vm.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/vm.py).

| Metric | Value |
|---|---:|
| **Theoretical Lower Bound** | 26,898 |
| **After V3 + V1 Cleanup** | 342,089 |
| **After V5 + V1 Cleanup** | **296,471** |
| **V5 Instructions Saved vs V3** | **45,618** |
| **V5 Wins / Losses-or-Ties** | **904 / 96** |
| **Final Ratio to Lower Bound** | **11.02×** |

---

## 2. Analysis of the 96 Puzzles Where V5 Lost or Tied V3

V5 beat V3 on `904` puzzles (`avg_len = 308.1`, `avg_maxbits = 46.1`, `11.14×` LB).  
V5 lost or tied on `96` puzzles (`avg_len = 187.2`, `avg_maxbits = 31.5`, `9.52×` LB).

### 2.1 Exact Breakdown of the 96 Puzzles

| Category | Count | Root Cause |
|---|---:|---|
| **Tied with V3** | 47 | V5 produced the same instruction count as V3. |
| **Tiny Puzzles (`LB <= 10`)** | 32 | V3 or `V5_factor_tree` already reached near-minimal length. |
| **Register / Limit Failure (`None`)** | 9 | Hardcoded `max_bpe_merges` (`12` or `24`) exceeded `48` registers on `60`-bit puzzles. |
| **V5 Longer Than V3** | 8 | Recursive `* B` assembly added `1` to `7` extra steps on `19`–`47`-bit targets. |
| **Total** | **96** | |

### 2.2 Why V5 Failed on the 9 Hardest `60`-Bit Puzzles

The `9` failed V5 puzzles include **all 8 of the highest-cost puzzles** in the entire `1,000`-puzzle dataset (`scored_0321`, `scored_0069`, `scored_0774`, `scored_0638`, `scored_0744`, `scored_0249`, `scored_0306`, `scored_0168`).

1. In V5, `build_v5_lowreg_split` only tested `max_bpe_merges` in `{12, 24}`.
2. On `60`-bit puzzles with `30`–`32` targets, keeping `12` to `24` BPE nodes plus `13` to `21` power-bank registers plus `1` to `6` seed registers exceeded the `48`-register limit.
3. Because V5 returned `None`, the pipeline fell back to V3 (`608` to `676` instructions).

### 2.3 Verification of the Register-Budget Fix

Testing `max_bpe_merges` in `{0, 2, 4, 6, 8}` on those `8` top puzzles immediately beat V3 on every puzzle (`371` instructions saved):

| Puzzle ID | Current V3 | Adaptive V5 (`m <= 8`) | Config `(split_exp, m)` | Saved |
|---|---:|---:|---|---:|
| `scored_0321` | 676 | **611** | `(20, 6)` | 65 |
| `scored_0069` | 657 | **614** | `(20, 8)` | 43 |
| `scored_0774` | 648 | **590** | `(20, 8)` | 58 |
| `scored_0638` | 644 | **597** | `(20, 8)` | 47 |
| `scored_0744` | 640 | **605** | `(20, 8)` | 35 |
| `scored_0249` | 611 | **574** | `(16, 4)` | 37 |
| `scored_0306` | 608 | **558** | `(20, 8)` | 50 |
| `scored_0168` | 599 | **563** | `(20, 8)` | 36 |

### 2.4 Why V5 Was Longer on the 8 Medium-Scale Puzzles

On `8` puzzles (`19` to `47` bits, e.g., `scored_0810` at `27` bits and `scored_0945` at `25` bits), V5 was `1` to `7` instructions longer than V3 (`V3(2^24)`).  
V3 splits a `25`-bit number once around `2^24`, whereas V5 (`2^12`, `2^16`, `2^20`) performs extra `* B` and `+ R` assembly steps that cost more than the saved BPE additions.

---

## 3. Where the 296,471 Instructions Are Concentrated

### 3.1 Cost Concentration by Puzzle Rank

* **Top 100 Puzzles:** `53,068` instructions (**17.9%** of total).
* **Top 200 Puzzles:** `97,098` instructions (**32.8%** of total).
* **Top 500 Puzzles:** `203,068` instructions (**68.5%** of total).

### 3.2 Cost Concentration by Structural Spread

| Structural Group | Puzzles | Lower Bound | Total Instructions | Share of 296,471 | Ratio to LB |
|---|---:|---:|---:|---:|---:|
| **`wide_exp` (`spread >= 10^4`)** | 637 | 19,022 | 192,229 | **64.8%** | 10.11× |
| **`flat_plateau` (`spread < 20`)** | 237 | 6,765 | 96,604 | **32.6%** | **14.28×** |
| **`tiny` (`LB <= 10`)** | 94 | 663 | 4,678 | 1.6% | 7.06× |
| **`mid_spread` (`20 .. 10^4`)** | 32 | 448 | 2,960 | 1.0% | 6.61× |

**Key Insight:**  
`wide_exp` puzzles hold `64.8%` of total instructions by volume.  
`flat_plateau` puzzles have the worst efficiency (`14.28×` LB) and hold `32.6%` of total instructions.

### 3.3 Winning Strategy and Operation Mix (`296,471` Instructions)

| Winning Strategy | Puzzles | Instructions | Share of Total |
|---|---:|---:|---:|
| `V5_lowreg(2^12,m=24)` | 383 | 120,457 | 40.6% |
| `V5_lowreg(2^16,m=24)` | 239 | 75,293 | 25.4% |
| `V5_lowreg(2^20,m=24)` | 155 | 42,444 | 14.3% |
| `V5_lowreg(2^12,m=12)` | 106 | 18,541 | 6.3% |
| `V5_lowreg(2^20,m=12)` | 37 | 17,646 | 6.0% |
| `V5_lowreg(2^16,m=12)` | 36 | 15,247 | 5.1% |
| `V3(2^30)` | 8 | 4,965 | 1.7% |
| `V3(2^24)` | 34 | 1,867 | 0.6% |
| `V5_factor_tree` | 2 | 11 | 0.0% |

* **Operation Breakdown:** `+` = `141,782` (**47.82%**), `-` = `105,677` (**35.64%**), `*` = `48,016` (**16.20%**), `/` = `996` (**0.34%**).

### 3.4 Top 15 Highest-Cost Puzzles

| Puzzle ID | Final | V3 | LB | Ratio | Winning Mode | Seeds | Bits | Spread |
|---|---:|---:|---:|---:|---|---:|---:|---:|
| `scored_0321` | 676 | 676 | 32 | 21.12× | `V3(2^24)` | 4 | 60 | 7.42× |
| `scored_0069` | 657 | 657 | 32 | 20.53× | `V3(2^30)` | 4 | 60 | 9.18× |
| `scored_0774` | 648 | 648 | 32 | 20.25× | `V3(2^30)` | 3 | 60 | 9.32× |
| `scored_0638` | 644 | 644 | 31 | 20.77× | `V3(2^30)` | 4 | 60 | 8.31× |
| `scored_0744` | 640 | 640 | 32 | 20.00× | `V3(2^30)` | 3 | 60 | 7.10× |
| `scored_0249` | 611 | 611 | 30 | 20.37× | `V3(2^30)` | 6 | 60 | 7.36× |
| `scored_0306` | 608 | 608 | 30 | 20.27× | `V3(2^30)` | 3 | 60 | 8.49× |
| `scored_0269` | 602 | 654 | 32 | 18.81× | `V5_lowreg(2^16,m=12)` | 3 | 60 | 7.47× |
| `scored_0405` | 602 | 672 | 31 | 19.42× | `V5_lowreg(2^20,m=12)` | 1 | 60 | 8.30× |
| `scored_0168` | 599 | 599 | 31 | 19.32× | `V3(2^30)` | 2 | 60 | 9.05× |
| `scored_0450` | 597 | 703 | 32 | 18.66× | `V5_lowreg(2^16,m=12)` | 5 | 60 | 7.23× |
| `scored_0129` | 592 | 664 | 32 | 18.50× | `V5_lowreg(2^20,m=12)` | 6 | 60 | 8.62× |
| `scored_0218` | 591 | 709 | 32 | 18.47× | `V5_lowreg(2^16,m=12)` | 1 | 60 | 8.18× |
| `scored_0183` | 590 | 649 | 32 | 18.44× | `V5_lowreg(2^20,m=12)` | 1 | 60 | 9.94× |
| `scored_0729` | 588 | 711 | 32 | 18.38× | `V5_lowreg(2^20,m=12)` | 2 | 60 | 7.95× |

All `15` highest-cost puzzles are **`60`-bit `flat_plateau` puzzles** (`spread` `7.10×` to `9.94×`).

---

## 4. New Construction Algorithms Beyond NAF and BPE

### 4.1 Algorithm 1 — Signed Windowed Horner with Prefix Trie (`V6`, Verified Prototype)

Instead of building `1..2^S` powers and adding NAF terms, **V6** represents targets in signed radix-$2^W$ (e.g., $W=6$, base $B=64$, signed digits in $[-32, 32]$).

* **How It Works:**  
  1. Build `1`, `2`, `B = 64`, and the `16` odd digits `{1, 3, 5, ..., 31}` once using `+ 2` chains.  
  2. Express each `60`-bit target as `10` signed base-`64` digits.  
  3. Build targets top-down using Horner's rule (`acc = acc * 64 +/- digit`).  
  4. Merge identical prefixes across targets automatically via value numbering.

* **Measured Prototype Results on Top 5 Hardest Puzzles (`vm.py` Validated):**

| Puzzle ID | Current Best (V3) | V6 (`W=6`, Base 64) | Saved vs V3 |
|---|---:|---:|---:|
| `scored_0321` | 676 | **612** | 64 |
| `scored_0069` | 657 | **617** | 40 |
| `scored_0774` | 648 | **609** | 39 |
| `scored_0638` | 644 | **598** | 46 |
| `scored_0744` | 640 | **618** | 22 |

`V6` beats `V3` on all `5` puzzles without using BPE or MST.  
`V6` uses only `~20` registers for its entire digit bank, leaving `28` registers for prefix sharing.

### 4.2 Algorithm 2 — Seed-First Factor and Exact-Division (`/`) DAG (`V7`)

`wide_exp` puzzles account for `192,229` instructions (`64.8%` of total), yet exact division `/` accounts for only `0.34%` of all operations.

* **Construction Method:**  
  1. Keep `starting_values` and their small powers/products live.  
  2. Factor targets by `gcd(T_i, T_j)` and seed products before falling back to radix-$64$ Horner.  
  3. Use exact `/` (`T_i / f`) to extract shared factors from large targets and reuse them to build smaller targets.

### 4.3 Algorithm 3 — Cross-Target Quotient Collision and Linear Lattice (`V8`)

`flat_plateau` puzzles (`237` puzzles, `96,604` instructions) have `spread < 20`.  
Top-bit prefixes and scaled differences ($T_j - c \cdot T_i$) cluster tightly.

* **Construction Method:**  
  1. Search non-power bases $B$ and small integer multipliers $c \in \{1, 2, 3, 4, 5\}$ that minimize `cost(T_j - c * T_i)`.  
  2. Combine **V6 Prefix Trie** (for top bits) with **Exact Quotient Collision** (for middle bits) inside a `48`-register lifetime-aware scheduler.
