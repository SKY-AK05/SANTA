# Santa 2026 — Research Memory, Scoreboard, and Living Changelog

**Purpose:** Permanent, future-proof record of verified experiments, scores, rejected methods, active files, and next steps.  
**Rule:** Update this file after every validated experiment. Never overwrite original datasets or champion files.

---

## 1. Immutable Ground Truth & VM Rules

- **VM Validator:** [`vm.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/vm.py)
- **Registers:** `48` (`R0..R47`). `starting_values` load into `R0..R{k-1}`.
- **Operations:** `+`, `-`, `*`, exact `/` (`v1 % v2 == 0` and `v2 != 0`).
- **Bounds:** `0 <= res <= value_limit`, max `4,096` instructions per puzzle, max `128 KiB` JSON.
- **Target Persistence Rule:** A target is satisfied the moment it enters any register. Target registers can be overwritten afterward.
- **Datasets:**
  - [`practice_puzzles.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/practice_puzzles.csv): `200` puzzles, `5,294` targets, theoretical floor = **`5,288`**.
  - [`puzzles.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/puzzles.csv): `1,000` puzzles, `26,902` targets, theoretical floor = **`26,898`**.
  - [`sample_submission.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/sample_submission.csv): `id,program` format (`scored_0001..scored_1000`, compact JSON).

---

## 2. Verified Scoreboard (Chronological)

### A. 200 Practice Puzzles (`LB = 5,288`)

| Stage                            | Instructions |  Saved vs Baseline | Ratio to LB |         Valid | Notes                                                                                                                                           |
| -------------------------------- | -----------: | -----------------: | ----------: | ------------: | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| **Baseline Champions**           |       89,189 |                  — |      16.87× |     200 / 200 | [`champions_practice_puzzles.json`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/state/champions_practice_puzzles.json) |
| **V1 (Cleanup + CSE)**           |       77,575 |     11,614 (13.0%) |      14.67× |     200 / 200 | Fixed `_deduplicate_computations` stub                                                                                                          |
| **V3 (Signed NAF + MST)**        |       66,473 |     22,716 (25.5%) |      12.57× |     200 / 200 | Fwd & Rev valid                                                                                                                                 |
| **V5 (Low-Reg + BPE `m=12,24`)** |   **60,230** | **28,959 (32.5%)** |  **11.39×** | **200 / 200** | 175 / 200 wins vs V3                                                                                                                            |

### B. 1,000 Competition Puzzles (`LB = 26,898`)

| Stage                                                    | Instructions |        Saved vs V3 | Ratio to LB | Valid (Fwd & Rev) | Submission File                                                                                                      |
| -------------------------------------------------------- | -----------: | -----------------: | ----------: | ----------------: | -------------------------------------------------------------------------------------------------------------------- |
| **V3 + V1 Cleanup**                                      |      342,089 |                  — |      12.72× |     1,000 / 1,000 | —                                                                                                                    |
| **V5 (`m=12,24`) + V1**                                  |      296,471 |     45,618 (13.3%) |      11.02× |     1,000 / 1,000 | [`submission_1000_v1_v3_v5.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_v1_v3_v5.csv) |
| **Phase 1: Adaptive V5 (`m<=8`) + V6 Horner**            |      295,919 |     46,170 (13.5%) |      11.00× |     1,000 / 1,000 | [`submission_1000_v6.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_v6.csv)             |
| **Phase 2: `V5_MST` Linear Lattice + `2^15`/`2^18` BPE** |      270,570 |     71,519 (20.9%) |      10.06× |     1,000 / 1,000 | [`submission_1000_phase2.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_phase2.csv)     |
| **Phase 3: `V7` Quotient-Factor + Exact-Div `/` DAG**    |      252,573 |     89,516 (26.2%) |       9.39× |     1,000 / 1,000 | [`submission_1000_phase3.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_phase3.csv)     |
| **Phase 4: `V8` GCD Hubs + `2^14` + `m=24` BPE**         |      248,832 |     93,257 (27.3%) |       9.25× |     1,000 / 1,000 | [`submission_1000_phase4.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_phase4.csv)     |
| **Phase 6: Smooth Bases Inside `V8` DAG**                |      247,025 |     95,064 (27.8%) |       9.18× |     1,000 / 1,000 | [`submission_1000_phase6.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_phase6.csv)     |
| **Phase 7: Sethi-Ullman Register Scheduling**            |  **244,120** | **97,969 (28.6%)** |   **9.08×** | **1,000 / 1,000** | [`submission_1000_phase7.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_phase7.csv)     |

---

## 3. Method Registry (Do Not Repeat Rejected Tests)

### Proven Methods (Active in Pipeline)

- **V1 (`optimize_v1_ssa`):** Copy folding (`* 1`, `+ 0`, `- 0`, `/ 1`), live CSE, backward liveness, `48`-register reuse.
- **V3 (`build_v3_candidate`):** Signed NAF on `2^S` splits (`S in {24, 26, 28, 30}`) + cross-target MST.
- **V5 (`build_v5_lowreg_split` + `build_v5_factor_tree`):** Smaller power bank (`2^12`, `2^16`, `2^20`) freeing `20+` registers for BPE pair caching (`m in {0, 2, 4, 6, 8, 12, 24}`).
- **V6 (`build_v6_windowed_horner`):** Signed radix-`2^W` (`W in {5, 6, 7}`) Horner prefix trie. Won `23 / 1,000` puzzles in Phase 1 (including `scored_0249`: `611 -> 573`).
- **`V5_MST` (`build_v5_mst`):** Prim MST over targets (`T_j = c * T_i +/- delta`, `c in {1, 2, 3}`) combined with `2^12`/`2^15`/`2^16`/`2^18`/`2^20` low-register BPE. Saved **`25,349` instructions** across **`962 / 1,000` puzzles** in Phase 2 (`295,919 -> 270,570`).
- **`V7` (`build_v7_quotient_dag`):** Arbitrary-multiplier target-to-target quotient/remainder (`t = q * p +/- r`), exact multiplication (`t = p * q`), and exact division (`t = p / d`) DAG with low-register BPE. Saved **`17,997` instructions** across **`805 / 1,000` puzzles** in Phase 3 (`270,570 -> 252,573`).
- **`V8` (`build_v8_hub_dag`):** Adds non-target `gcd(T_i, T_j)` hub nodes, `2^14` base, and `m in {4, 20, 24}` BPE budgets to `V7`. Saved **`3,741` instructions** across **`677 / 1,000` puzzles** in Phase 4 (`252,573 -> 248,832`).
- **Phase 6 (`build_phase6_dag`):** Evaluates profitable smooth bases ($B \in \{3^k, 5^k, 6^k, 7^k, 10^k, 11^k, 12^k, s^k\}$ with $B \ge 1000$) as candidate DAG hubs alongside GCD hubs, signed NAF, and low-reg BPE. Saved **`1,807` instructions** across **`405 / 1,000` puzzles** in Phase 6 (**`248,832 -> 247,025`**, `1,000/1,000` forward and reverse valid).
- **Phase 7 (`build_phase7_dag`):** Replaces fixed sorted-target DFS with Sethi-Ullman register-weight scheduling and topological subtree clustering. Visits heavier subtrees first, reducing peak register pressure and unlocking BPE budgets up to `m=28` on puzzles that previously spilled at `m=20`. Saved **`2,905` instructions** across **`576 / 1,000` puzzles** in Phase 7 (**`247,025 -> 244,120`**, `1,000/1,000` forward and reverse valid).

### Rejected Methods (Verified Dead Ends)

- **V2 (Squaring Power Ladder):** `0` gain; `60` chunks touch nearly all powers `2^0..2^{30}`.
- **V4 (BPE Inside 31-Reg Bank):** `0` gain; `31` power registers + seeds hit the `48`-register ceiling.
- **Single-Basis `Q * B + R` Without NAF:** `3×` worse than champions (`15,266` vs `5,076` on Cohort 3).
- **Naive Delta Chaining (`T_{i+1} - T_i`):** Saves only `4.1%–9.3%`; gaps are `49–57` bits.
- **Small-Prime Target Factoring on `independent`:** Fails; `87%–94%` of bits sit in unique coprime `U`.
- **1-Step Bidirectional Bridge on `puzzles.csv`:** Rejected (`0.23%` hit rate across `26,902` targets).
- **Phase 5 Bounded Bidirectional Search (Depth-3 Forward + 2-Op Backward Pilot, 40 Puzzles):** Rejected (`9 / 1,125` = `0.80%` bridge hits, `3` shared bridges, **`0 / 40` wins** vs Phase 4 `15,351` instructions; `proto_phase5_bidir.py`). `V8` (`248,832`) already captures the useful target-to-target and `gcd` bridges.

---

## 4. Current Bottleneck Profile (`244,120` Baseline)

- **Phase 7 Top Gains (`247,025 -> 244,120`, `576 / 1,000` wins in `1208.4s`):**
  - `scored_0321`: `596 -> 533` (`-63`, `Phase7(2^16,m=16,B=5^7)`)
  - `scored_0106`: `436 -> 409` (`-27`, `Phase7(2^20,m=20)`)
  - `scored_0263`: `453 -> 431` (`-22`, `Phase7(2^12,m=28)`)
  - `scored_0183`: `533 -> 512` (`-21`, `Phase7(2^20,m=16)`)
  - `scored_0208`: `420 -> 399` (`-21`, `Phase7(2^18,m=28)`)
  - `scored_0129`: `526 -> 506` (`-20`, `Phase7(2^15,m=28)`)
  - `scored_0159`: `445 -> 425` (`-20`, `Phase7(2^16,m=16,B=seed(15)^8)`)
  - `scored_0450`: `540 -> 520` (`-20`, `Phase7(2^20,m=16)`)
  - `scored_0258`: `506 -> 487` (`-19`, `Phase7(2^16,m=28,B=seed(318)^2)`)
  - `scored_0636`: `480 -> 461` (`-19`, `Phase7(2^16,m=24)`)
  - `scored_0170`: `412 -> 394` (`-18`, `Phase7(2^16,m=24)`)
  - `scored_0370`: `494 -> 477` (`-17`, `Phase7(2^15,m=24,B=seed(293)^2)`)
  - `scored_0428`: `381 -> 364` (`-17`, `Phase7(2^15,m=28,B=seed(3)^10)`)
  - `scored_0580`: `411 -> 394` (`-17`, `Phase7(2^16,m=28,B=seed(21)^3)`)
  - `scored_0781`: `454 -> 437` (`-17`, `Phase7(2^20,m=24,B=5^6)`)

---

## 5. Key Files & Scripts Map

- **Reports:**
  - [`FINAL_FORENSIC_REPORT.md`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/FINAL_FORENSIC_REPORT.md) (Reports 1–8 on `200` practice puzzles)
  - [`STRESS_LAB_30_ASD_STE100_REPORT.md`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/STRESS_LAB_30_ASD_STE100_REPORT.md) (`30` Stress Lab + `200`-puzzle V1/V3/V5)
  - [`REPORT_1000_DETAILED_ANALYSIS.md`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/REPORT_1000_DETAILED_ANALYSIS.md) (`1,000`-puzzle concentration & `96`-puzzle analysis)
  - [`PHASES_1_TO_4_CODE_PROOF.md`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/PHASES_1_TO_4_CODE_PROOF.md) (Full Python source code & SHA-256 proof for Phases 1–4)
- **Submissions:**
  - Latest best: [`submission_1000_phase7.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_phase7.csv) (**244,120** instructions, `1,000/1,000` valid, SHA-256: `8532118e1f286b01b036c0129e8fb0a2d843154e96eaf857f163d5dd1ef1bdd0`)
  - Phase 6: [`submission_1000_phase6.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_phase6.csv) (`247,025` instructions)
  - Phase 4: [`submission_1000_phase4.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_phase4.csv) (`248,832` instructions)
  - Phase 3: [`submission_1000_phase3.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_phase3.csv) (`252,573` instructions)
  - Phase 2: [`submission_1000_phase2.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_phase2.csv) (`270,570` instructions)
  - Phase 1: [`submission_1000_v6.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_v6.csv) (`295,919` instructions)
  - Initial V5: [`submission_1000_v1_v3_v5.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_v1_v3_v5.csv) (`296,471` instructions)
- **Scratch Pipeline (`C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch\`):**
  - `v1_v3_v5_lib.py`: Core V1, V3, V5 functions
  - `proto_v8.py` & `run_phase4.py`: Phase 4 prototype and runner (`248,832`)
  - `proto_phase6.py` & `run_phase6.py`: Phase 6 prototype and runner (`247,025`)
  - `proto_phase7.py` & `run_phase7.py`: Phase 7 prototype and runner (`244,120`, outputs `champions_1000_phase7.json` & `summary_1000_phase7.json`)

---

## 6. Next Planned Phases (From `244,120`)

1. **Phase 8 — Prime-Smooth Residual Chains:**
   - **Why Chosen:** Multipliers `q` and remainders `r` are currently synthesized with binary `2^k` NAF only. Factoring `q` and `r` via `{2, 3, 5, 7, seeds}` (`*` and `/`) before falling back to NAF attacks `wide_exp` residuals.
2. **Phase 9 — Cost-Guided Beam Search (Top 100 Costliest Puzzles):**
   - **Why Chosen:** Greedy Prim MST picks locally cheap edges without seeing downstream BPE or register reuse. Beam search (`width = 8..16`) over root choices, bases, and parent edges finds globally shorter valid trees.
3. **Rule for Every Next Run:** Validate forward and reverse in [`vm.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/vm.py), write a versioned submission CSV, and append results to Section 2, Section 4, and Section 6 of this file.

---

## 7. Idea Audit & Decision Rationale (Why We Chose Phases 6–9)

| Proposed Idea                                    | Status in Our Research                                    | Decision & Reason                                                                              |
| ------------------------------------------------ | --------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| **Target-to-target delta (`T_j = T_i + Δ`)**     | Already done in Phase 2 (`V5_MST`) & Phase 3 (`V7`).      | **Do not repeat.** Already saved `43,346` instructions.                                        |
| **Multi-basis / smooth quotient grids**          | Tested inside `V8` with NAF/BPE in Phase 6.               | **Done (Phase 6).** Saved `1,807` instructions (`248,832 -> 247,025`).                         |
| **Target clustering & representative synthesis** | `V7`/`V8` already cluster by `q*p +/- r` and `gcd`.       | **Partial.** Exact `Q` collision clustering folded into Phase 6.                               |
| **Multiplication-chain discovery**               | `V8` still uses binary NAF for `q` and `r`.               | **Selected (Phase 8).** Targets `wide_exp` residuals.                                          |
| **Backward target construction**                 | Tested in Phase 5 (`proto_phase5_bidir.py`).              | **Rejected.** Got `0 / 40` wins vs `248,832`.                                                  |
| **Target-set-aware instruction scheduling**      | Tested in Phase 7 (`proto_phase7.py`).                    | **Done (Phase 7).** Sethi-Ullman scheduling saved `2,905` instructions (`247,025 -> 244,120`). |
| **Meet-in-the-middle search**                    | Tested in Phase 5 (`1,500`-node forward + 2-op backward). | **Rejected.** Only `0.80%` (`9 / 1,125`) hit rate.                                             |
| **Cost-guided beam search**                      | `V8` uses greedy Prim MST with estimated costs.           | **Selected (Phase 9).** Targets top `100` costliest puzzles.                                   |
