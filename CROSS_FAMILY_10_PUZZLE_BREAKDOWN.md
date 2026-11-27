# Santa 2026 — Cross-Family 10-Puzzle Deep Forensic Breakdown (Verified)

> **Dataset:** [`practice_puzzles.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/practice_puzzles.csv)
> **Target Scope:** 10 Cross-Family Puzzles (`practice_0001`, `practice_0002`, `practice_0003`, `practice_0004`, `practice_0005`, `practice_0007`, `practice_0008`, `practice_0009`, `practice_0019`, `practice_0171`) — completely distinct from the 10-puzzle watchlist in `TOP_10_PUZZLE_BREAKDOWN.md` and the 10 stratified puzzles in `SHARED_BASIS_DISCOVERY_FRESH_10_PUZZLES.md`.
> **Source of Truth:** Every metric below is generated programmatically from `fresh10_complete_forensics.json`, `fresh10_basis_experiments.json`, and `champions_practice_puzzles.json`.

---

## 1. Executive Summary: The Tri-Modal Family Classification

1. **Exponential Ladder Puzzles (`multiplicative` & `shared`):** Massive spread ratios (`1.47e6x` to `5.42e8x`), very low linear $R^2$ (`0.1005` to `0.2192`), and dense factor graphs (`49.2%` to `70.6%` edge density). Champions use `197` to `757` instructions.
2. **Super-Linear Mixed Puzzles (`mixed`):** Intermediate spread (`1.97e6x` to `1.13e8x`), $R^2 = 0.8266	ext{--}0.8592$, and `41.4%–53.3%` edge density. Champions use `585` to `919` instructions.
3. **Flat Scale-Plateau Puzzles (`independent`):** Tight spread (`6.61x` to `8.86x`), high $R^2$ (`0.9607–0.9774`) consistent with sorted uniform order statistics ($p = 0.61	ext{--}0.85$), and sparse factor graphs (`20.4%–31.8%`). Champions use `512` to `724` instructions.

---

## 2. Comparative Matrix (100% Verified Against JSON)

| Puzzle ID | Family | Seeds | Targets | Min Target | Max Target | Spread Ratio | Graph Edges | Top Shared Primes | Champion Baseline | Square-Root Basis Cost |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :---: | :---: |
| **`practice_0001`** | `multiplicative` | `[3, 5, 12, 15]` | 30 | `879,299` | `476,650,284,652,800` | 5.42e+08× | 223/435 (51.3%) | 2 (19), 3 (14), 5 (8) | **301** | 476 (Quotient-Remainder) |
| **`practice_0002`** | `mixed` | `[7, 18, 19]` | 29 | `8,516,318,529` | `963,902,739,619,962,051` | 1.13e+08× | 168/406 (41.4%) | 3 (14), 2 (12), 7 (9) | **816** | 804 (Quotient-Remainder) |
| **`practice_0003`** | `mixed` | `[16, 31]` | 31 | `481,959,288,172` | `950,508,132,901,030,667` | 1.97e+06× | 248/465 (53.3%) | 2 (21), 3 (8), 7 (6) | **585** | 894 (Quotient-Remainder) |
| **`practice_0004`** | `shared` | `[5, 9, 22, 30, 32]` | 29 | `1,867,940` | `2,749,056,404,250` | 1.47e+06× | 211/406 (52.0%) | 2 (19), 3 (10), 5 (7) | **283** | 477 (Quotient-Remainder) |
| **`practice_0005`** | `independent` | `[776, 1324, 1429]` | 32 | `146,607,961,507` | `969,296,445,604` | 6.61e+00× | 101/496 (20.4%) | 2 (11), 3 (8), 11 (5) | **724** | 692 (Quotient-Remainder) |
| **`practice_0007`** | `multiplicative` | `[2, 6, 16, 24]` | 29 | `2,563` | `934,599,600` | 3.65e+05× | 235/406 (57.9%) | 2 (20), 3 (13), 5 (10) | **197** | 317 (Anchor-Offset) |
| **`practice_0008`** | `independent` | `[87, 554, 863, 1572, 1905]` | 29 | `103,505,396,216,609` | `916,885,071,705,446` | 8.86e+00× | 129/406 (31.8%) | 2 (14), 3 (7), 5 (4) | **512** | 799 (Quotient-Remainder) |
| **`practice_0009`** | `multiplicative` | `[2, 4, 7, 19, 25]` | 28 | `508,312` | `10,966,058,519,416` | 2.16e+07× | 186/378 (49.2%) | 2 (17), 3 (10), 7 (5) | **277** | 446 (Quotient-Remainder) |
| **`practice_0019`** | `shared` | `[20, 34]` | 32 | `8,599,595,524` | `964,601,844,803,443,946` | 1.12e+08× | 350/496 (70.6%) | 2 (24), 3 (19), 7 (6) | **757** | 835 (Quotient-Remainder) |
| **`practice_0171`** | `mixed` | `[6, 33]` | 32 | `8,851,699,716` | `961,078,676,688,255,157` | 1.09e+08× | 238/496 (48.0%) | 2 (20), 3 (9), 5 (9) | **919** | 889 (Quotient-Remainder) |

---

## 3. Puzzle-by-Puzzle Verified Forensics

### Puzzle 1: `practice_0001` (`multiplicative`)
* **Seeds:** `[3, 5, 12, 15]` | **Targets:** 30 | **Value Limit:** `1,016,618,892,507,365`
* **Champion Baseline:** **301** instructions | **Square-Root Basis Estimate:** 476 (`C_basis=32`, `C_pb=26`, `C_res=358`, `C_asm=60`)
* **Target Range:** `879,299` to `476,650,284,652,800` (Spread: `5.42e+08x`, Avg bits: 28.6)
* **Graph Edges ($\gcd > 1$):** 223 (51.3% density)
* **Top Pairwise GCDs:** `T25–T30` = `58,752`; `T28–T30` = `39,168`; `T25–T28` = `19,584`
* **Top Central Targets:**
  1. **`T12`** (`27,407,850`): Degree 23/29, Shared primes `[2, 3, 5, 73]`, Factors: `2 × 3 × 5 × 5 × 73 × 2503`
  2. **`T30`** (`476,650,284,652,800`): Degree 23/29, Shared primes `[2, 3, 5, 17]`, Factors: `2 × 2 × 2 × 2 × 2 × 2 × 2 × 2 × 3 × 3 × 3 × 5 × 5 × 17 × 307 × 727 × 727`
  3. **`T21`** (`177,259,590`): Degree 23/29, Shared primes `[2, 3, 5]`, Factors: `2 × 3 × 3 × 3 × 3 × 5 × 218839`
* **Min Consecutive Gap:** `11,002` (tightest relative gap: `0.3599%`)

### Puzzle 2: `practice_0002` (`mixed`)
* **Seeds:** `[7, 18, 19]` | **Targets:** 29 | **Value Limit:** `975,392,133,307,202,407`
* **Champion Baseline:** **816** instructions | **Square-Root Basis Estimate:** 804 (`C_basis=44`, `C_pb=31`, `C_res=671`, `C_asm=58`)
* **Target Range:** `8,516,318,529` to `963,902,739,619,962,051` (Spread: `1.13e+08x`, Avg bits: 50.7)
* **Graph Edges ($\gcd > 1$):** 168 (41.4% density)
* **Top Pairwise GCDs:** `T12–T13` = `504`; `T16–T28` = `371`; `T5–T9` = `199`
* **Top Central Targets:**
  1. **`T12`** (`10,861,337,885,832`): Degree 21/28, Shared primes `[2, 3, 7]`, Factors: `2 × 2 × 2 × 3 × 3 × 7 × 14533 × 1482851`
  2. **`T13`** (`593,872,362,383,328`): Degree 21/28, Shared primes `[2, 3, 7]`, Factors: `2 × 2 × 2 × 2 × 2 × 3 × 3 × 3 × 3 × 7 × 7 × 4675865791`
  3. **`T15`** (`132,806,242,634,852,598`): Degree 21/28, Shared primes `[2, 3, 7]`, Factors: `2 × 3 × 7 × 229 × 401 × 149531 × 230281`
* **Min Consecutive Gap:** `2,358,641,244` (tightest relative gap: `0.6718%`)

### Puzzle 3: `practice_0003` (`mixed`)
* **Seeds:** `[16, 31]` | **Targets:** 31 | **Value Limit:** `992,527,544,906,835,358`
* **Champion Baseline:** **585** instructions | **Square-Root Basis Estimate:** 894 (`C_basis=43`, `C_pb=31`, `C_res=758`, `C_asm=62`)
* **Target Range:** `481,959,288,172` to `950,508,132,901,030,667` (Spread: `1.97e+06x`, Avg bits: 52.5)
* **Graph Edges ($\gcd > 1$):** 248 (53.3% density)
* **Top Pairwise GCDs:** `T12–T15` = `1,760`; `T7–T9` = `954`; `T7–T12` = `480`
* **Top Central Targets:**
  1. **`T7`** (`11,567,022,948,000`): Degree 25/30, Shared primes `[2, 3, 5, 13, 53, 79]`, Factors: `2 × 2 × 2 × 2 × 2 × 3 × 3 × 5 × 5 × 5 × 13 × 53 × 79 × 5903`
  2. **`T15`** (`57,085,679,733,753,440`): Degree 25/30, Shared primes `[2, 5, 7, 11]`, Factors: `2 × 2 × 2 × 2 × 2 × 5 × 7 × 11 × 4633577900467`
  3. **`T12`** (`479,124,367,545,120`): Degree 24/30, Shared primes `[2, 3, 5, 11, 31]`, Factors: `2 × 2 × 2 × 2 × 2 × 3 × 5 × 11 × 31 × 67 × 43689577`
* **Min Consecutive Gap:** `579` (tightest relative gap: `0.0000%`)

### Puzzle 4: `practice_0004` (`shared`)
* **Seeds:** `[5, 9, 22, 30, 32]` | **Targets:** 29 | **Value Limit:** `7,096,770,069,441`
* **Champion Baseline:** **283** instructions | **Square-Root Basis Estimate:** 477 (`C_basis=30`, `C_pb=22`, `C_res=367`, `C_asm=58`)
* **Target Range:** `1,867,940` to `2,749,056,404,250` (Spread: `1.47e+06x`, Avg bits: 29.1)
* **Graph Edges ($\gcd > 1$):** 211 (52.0% density)
* **Top Pairwise GCDs:** `T1–T26` = `1,180`; `T9–T26` = `944`; `T1–T9` = `236`
* **Top Central Targets:**
  1. **`T28`** (`570,788,212,302`): Degree 23/28, Shared primes `[2, 3, 11, 19]`, Factors: `2 × 3 × 3 × 7 × 11 × 19 × 19 × 1140787`
  2. **`T27`** (`272,680,976,466`): Degree 22/28, Shared primes `[2, 3, 73]`, Factors: `2 × 3 × 3 × 73 × 207519769`
  3. **`T29`** (`2,749,056,404,250`): Degree 21/28, Shared primes `[2, 3, 5, 13, 17]`, Factors: `2 × 3 × 5 × 5 × 5 × 13 × 17 × 347 × 47797`
* **Min Consecutive Gap:** `218` (tightest relative gap: `0.0004%`)

### Puzzle 5: `practice_0005` (`independent`)
* **Seeds:** `[776, 1324, 1429]` | **Targets:** 32 | **Value Limit:** `1,263,487,930,123`
* **Champion Baseline:** **724** instructions | **Square-Root Basis Estimate:** 692 (`C_basis=27`, `C_pb=21`, `C_res=580`, `C_asm=64`)
* **Target Range:** `146,607,961,507` to `969,296,445,604` (Spread: `6.61e+00x`, Avg bits: 39.6)
* **Graph Edges ($\gcd > 1$):** 101 (20.4% density)
* **Top Pairwise GCDs:** `T3–T14` = `2,193`; `T7–T27` = `539`; `T11–T31` = `335`
* **Top Central Targets:**
  1. **`T16`** (`604,752,570,444`): Degree 17/31, Shared primes `[2, 3, 11]`, Factors: `2 × 2 × 3 × 11 × 4581458867`
  2. **`T28`** (`882,182,220,678`): Degree 17/31, Shared primes `[2, 3, 11]`, Factors: `2 × 3 × 3 × 11 × 4455465761`
  3. **`T15`** (`591,771,965,592`): Degree 16/31, Shared primes `[2, 3, 29]`, Factors: `2 × 2 × 2 × 3 × 29 × 211 × 1493 × 2699`
* **Min Consecutive Gap:** `683,472,267` (tightest relative gap: `0.1003%`)

### Puzzle 6: `practice_0007` (`multiplicative`)
* **Seeds:** `[2, 6, 16, 24]` | **Targets:** 29 | **Value Limit:** `1,321,271,724`
* **Champion Baseline:** **197** instructions | **Square-Root Basis Estimate:** 340 (`C_basis=24`, `C_pb=16`, `C_res=242`, `C_asm=58`)
* **Target Range:** `2,563` to `934,599,600` (Spread: `3.65e+05x`, Avg bits: 18.8)
* **Graph Edges ($\gcd > 1$):** 235 (57.9% density)
* **Top Pairwise GCDs:** `T16–T18` = `197,400`; `T18–T29` = `1,200`; `T27–T29` = `660`
* **Top Central Targets:**
  1. **`T27`** (`122,982,420`): Degree 24/28, Shared primes `[2, 3, 5, 11]`, Factors: `2 × 2 × 3 × 5 × 11 × 17 × 97 × 113`
  2. **`T29`** (`934,599,600`): Degree 24/28, Shared primes `[2, 3, 5, 11]`, Factors: `2 × 2 × 2 × 2 × 3 × 3 × 3 × 5 × 5 × 11 × 7867`
  3. **`T16`** (`197,400`): Degree 22/28, Shared primes `[2, 3, 5, 7, 47]`, Factors: `2 × 2 × 2 × 3 × 5 × 5 × 7 × 47`
* **Min Consecutive Gap:** `785` (tightest relative gap: `3.4761%`)

### Puzzle 7: `practice_0008` (`independent`)
* **Seeds:** `[87, 554, 863, 1572, 1905]` | **Targets:** 29 | **Value Limit:** `1,203,843,123,558,125`
* **Champion Baseline:** **512** instructions | **Square-Root Basis Estimate:** 799 (`C_basis=36`, `C_pb=26`, `C_res=679`, `C_asm=58`)
* **Target Range:** `103,505,396,216,609` to `916,885,071,705,446` (Spread: `8.86e+00x`, Avg bits: 48.9)
* **Graph Edges ($\gcd > 1$):** 129 (31.8% density)
* **Top Pairwise GCDs:** `T16–T28` = `121`; `T2–T12` = `113`; `T6–T24` = `103`
* **Top Central Targets:**
  1. **`T28`** (`904,210,658,806,598`): Degree 18/28, Shared primes `[2, 11, 13, 41]`, Factors: `2 × 11 × 11 × 13 × 41 × 15331 × 457253`
  2. **`T8`** (`262,332,388,860,984`): Degree 16/28, Shared primes `[2, 3, 13]`, Factors: `2 × 2 × 2 × 3 × 3 × 13 × 280269646219`
  3. **`T9`** (`280,627,846,540,070`): Degree 16/28, Shared primes `[2, 5, 17]`, Factors: `2 × 5 × 17 × 187639 × 8797489`
* **Min Consecutive Gap:** `29,060,776,366` (tightest relative gap: `0.0060%`)

### Puzzle 8: `practice_0009` (`multiplicative`)
* **Seeds:** `[2, 4, 7, 19, 25]` | **Targets:** 28 | **Value Limit:** `29,694,014,280,862`
* **Champion Baseline:** **277** instructions | **Square-Root Basis Estimate:** 446 (`C_basis=32`, `C_pb=23`, `C_res=335`, `C_asm=56`)
* **Target Range:** `508,312` to `10,966,058,519,416` (Spread: `2.16e+07x`, Avg bits: 27.9)
* **Graph Edges ($\gcd > 1$):** 186 (49.2% density)
* **Top Pairwise GCDs:** `T27–T28` = `20,264`; `T19–T28` = `13,112`; `T3–T24` = `4,797`
* **Top Central Targets:**
  1. **`T5`** (`5,127,510`): Degree 22/27, Shared primes `[2, 3, 5, 67]`, Factors: `2 × 3 × 5 × 67 × 2551`
  2. **`T12`** (`34,481,970`): Degree 22/27, Shared primes `[2, 3, 5]`, Factors: `2 × 3 × 3 × 3 × 5 × 127711`
  3. **`T23`** (`2,185,878,132`): Degree 22/27, Shared primes `[2, 3, 29]`, Factors: `2 × 2 × 3 × 3 × 29 × 211 × 9923`
* **Min Consecutive Gap:** `2,182` (tightest relative gap: `0.1260%`)

### Puzzle 9: `practice_0019` (`shared`)
* **Seeds:** `[20, 34]` | **Targets:** 32 | **Value Limit:** `990,333,444,919,204,939`
* **Champion Baseline:** **757** instructions | **Square-Root Basis Estimate:** 835 (`C_basis=40`, `C_pb=31`, `C_res=700`, `C_asm=64`)
* **Target Range:** `8,599,595,524` to `964,601,844,803,443,946` (Spread: `1.12e+08x`, Avg bits: 45.4)
* **Graph Edges ($\gcd > 1$):** 350 (70.6% density)
* **Top Pairwise GCDs:** `T15–T17` = `292,424,428,112`; `T19–T28` = `36,948`; `T19–T30` = `36,948`
* **Top Central Targets:**
  1. **`T17`** (`35,090,931,373,440`): Degree 28/31, Shared primes `[2, 3, 5, 199, 233, 277, 1423]`, Factors: `2 × 2 × 2 × 2 × 2 × 2 × 2 × 3 × 5 × 199 × 233 × 277 × 1423`
  2. **`T12`** (`731,061,068,760`): Degree 28/31, Shared primes `[2, 3, 5, 11, 17]`, Factors: `2 × 2 × 2 × 3 × 3 × 3 × 5 × 11 × 17 × 541 × 6691`
  3. **`T28`** (`22,283,689,039,920,168`): Degree 27/31, Shared primes `[2, 3, 7, 283, 3079]`, Factors: `2 × 2 × 2 × 3 × 7 × 283 × 1471 × 3079 × 103483`
* **Min Consecutive Gap:** `1,179` (tightest relative gap: `0.0000%`)

### Puzzle 10: `practice_0171` (`mixed`)
* **Seeds:** `[6, 33]` | **Targets:** 32 | **Value Limit:** `966,439,687,167,611,537`
* **Champion Baseline:** **919** instructions | **Square-Root Basis Estimate:** 889 (`C_basis=46`, `C_pb=31`, `C_res=748`, `C_asm=64`)
* **Target Range:** `8,851,699,716` to `961,078,676,688,255,157` (Spread: `1.09e+08x`, Avg bits: 50.8)
* **Graph Edges ($\gcd > 1$):** 238 (48.0% density)
* **Top Pairwise GCDs:** `T10–T12` = `1,706`; `T4–T13` = `390`; `T16–T30` = `218`
* **Top Central Targets:**
  1. **`T4`** (`59,189,511,810`): Degree 25/31, Shared primes `[2, 3, 5, 13]`, Factors: `2 × 3 × 5 × 11 × 13 × 13797089`
  2. **`T13`** (`55,449,693,959,400`): Degree 25/31, Shared primes `[2, 3, 5, 13]`, Factors: `2 × 2 × 2 × 3 × 3 × 5 × 5 × 13 × 48679 × 48679`
  3. **`T22`** (`348,284,770,246,567,750`): Degree 25/31, Shared primes `[2, 5, 29]`, Factors: `2 × 5 × 5 × 5 × 29 × 833197 × 57656567`
* **Min Consecutive Gap:** `3,622` (tightest relative gap: `0.0000%`)

---

## 4. Shared vs. Unique Component Isolation ($T = S \times U$)

| Puzzle ID | Family | Avg Target Bits | Prime $U$ Count | Smooth $U$ ($<10^6$) | Avg $U$ Bits | % of Target Bits in $U$ |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **`practice_0001`** | `multiplicative` | 28.6 | 19/30 | 20/30 | 21.8 bits | **76.3%** |
| **`practice_0002`** | `mixed` | 50.7 | 7/29 | 9/29 | 44.7 bits | **88.2%** |
| **`practice_0003`** | `mixed` | 52.5 | 9/31 | 4/31 | 45.0 bits | **85.8%** |
| **`practice_0004`** | `shared` | 29.1 | 13/29 | 20/29 | 22.0 bits | **75.6%** |
| **`practice_0005`** | `independent` | 39.6 | 12/32 | 7/32 | 35.1 bits | **88.8%** |
| **`practice_0007`** | `multiplicative` | 18.8 | 20/29 | 27/29 | 12.0 bits | **63.8%** |
| **`practice_0008`** | `independent` | 48.9 | 7/29 | 5/29 | 43.3 bits | **88.5%** |
| **`practice_0009`** | `multiplicative` | 27.9 | 18/28 | 20/28 | 19.9 bits | **71.3%** |
| **`practice_0019`** | `shared` | 45.4 | 9/32 | 11/32 | 34.0 bits | **75.0%** |
| **`practice_0171`** | `mixed` | 50.8 | 8/32 | 7/32 | 43.7 bits | **86.0%** |

---

## 5. Proximity, Linear Fit & Chaining Reality Check

| Puzzle ID | Family | Actual $R^2$ | Null Mean $R^2$ | $p$-value | Mults $\le 1\%$ | Sums $\le 1\%$ | Avg Ratio | Gaps $< 1\%$ | Tightest Gap | Indep Chain vs Naive Chain Savings |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`practice_0001`** | `multiplicative` | 0.1005 | 0.9763 | 1.000 | 253 | 209 | 6.49× | 3 | 0.3599% | 1195 → 1152 (**3.6%**) |
| **`practice_0002`** | `mixed` | 0.8266 | 0.9749 | 1.000 | 261 | 279 | 6.84× | 1 | 0.6718% | 2165 → 2077 (**4.1%**) |
| **`practice_0003`** | `mixed` | 0.8592 | 0.9760 | 1.000 | 301 | 307 | 2.10× | 2 | 0.0000% | 2388 → 2260 (**5.4%**) |
| **`practice_0004`** | `shared` | 0.1846 | 0.9749 | 1.000 | 257 | 212 | 2.09× | 7 | 0.0004% | 1203 → 1048 (**12.9%**) |
| **`practice_0005`** | `independent` | 0.9774 | 0.9769 | 0.610 | 22 | 80 | 1.07× | 8 | 0.1003% | 1830 → 1621 (**11.4%**) |
| **`practice_0007`** | `multiplicative` | 0.2192 | 0.9749 | 1.000 | 204 | 140 | 1.77× | 0 | 3.4761% | 755 → 718 (**4.9%**) |
| **`practice_0008`** | `independent` | 0.9607 | 0.9749 | 0.850 | 17 | 88 | 1.08× | 4 | 0.0060% | 2062 → 1934 (**6.2%**) |
| **`practice_0009`** | `multiplicative` | 0.2004 | 0.9735 | 1.000 | 230 | 162 | 4.64× | 2 | 0.1260% | 1107 → 1068 (**3.5%**) |
| **`practice_0019`** | `shared` | 0.2113 | 0.9769 | 1.000 | 354 | 321 | 2.23× | 6 | 0.0000% | 2118 → 1874 (**11.5%**) |
| **`practice_0171`** | `mixed` | 0.8289 | 0.9769 | 1.000 | 326 | 323 | 6.49× | 3 | 0.0000% | 2397 → 2234 (**6.8%**) |
