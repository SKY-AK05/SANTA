# 1,000-Puzzle Competition Run Report (V1 + V3 + V5)

**Input:** [`puzzles.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/puzzles.csv) (`1,000` puzzles)  
**Submission:** [`submission_1000_v1_v3_v5.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_v1_v3_v5.csv)  
**Validator:** [`vm.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/vm.py)  

---

## 1. Execution Summary

* **Puzzles Solved:** `1000 / 1,000`
* **Failed Puzzles:** `0`
* **Forward Validation:** `1000 / 1,000`
* **Reverse-Order Validation:** `1000 / 1,000`
* **Total Runtime:** `38.01` seconds

---

## 2. Score Summary

| Metric | Value |
|---|---:|
| **Theoretical Lower Bound** | 26,898 |
| **After V3 + V1 Cleanup** | 342,089 |
| **After V5 + V1 Cleanup** | **296,471** |
| **V5 Instructions Saved vs V3** | **45,618** |
| **V5 Win Count** | **904 / 1,000** |
| **Final Ratio to Lower Bound** | **11.02×** |

---

## 3. Top 10 V5 Gains

| Puzzle ID | V3 | V5 | Saved | Strategy |
|---|---:|---:|---:|---|
| `scored_0729` | 711 | 588 | 123 | `V5_lowreg(2^20,m=12)` |
| `scored_0051` | 691 | 569 | 122 | `V5_lowreg(2^20,m=12)` |
| `scored_0728` | 648 | 526 | 122 | `V5_lowreg(2^16,m=12)` |
| `scored_0218` | 709 | 591 | 118 | `V5_lowreg(2^16,m=12)` |
| `scored_0612` | 633 | 519 | 114 | `V5_lowreg(2^12,m=24)` |
| `scored_0450` | 703 | 597 | 106 | `V5_lowreg(2^16,m=12)` |
| `scored_0002` | 599 | 497 | 102 | `V5_lowreg(2^16,m=24)` |
| `scored_0170` | 565 | 464 | 101 | `V5_lowreg(2^12,m=24)` |
| `scored_0784` | 542 | 445 | 97 | `V5_lowreg(2^16,m=24)` |
| `scored_0088` | 505 | 410 | 95 | `V5_lowreg(2^12,m=24)` |
