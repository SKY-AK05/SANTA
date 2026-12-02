# Evidence Ledger

## E-001 | [EVIDENCE] | research-lead
**Claim:** Initial toolbox inventory audit completed per Section 10.2 rules.
**Source:** System environment & MCP configuration audit.
**How checked:** Direct invocation / execution checks across all listed tools in Section 10.1.
**Level:** N/A (Internal environment)
**Confidence:** High.
**Status:** CONFIRMED
- Papers With Code: CONNECTED (`paperswithcode` MCP server)
- Semantic Scholar: CONNECTED (`semantic-scholar` MCP server + Python `semanticscholar` library)
- OpenAlex: CONNECTED (`openalex` MCP server + Python `pyalex` library)
- Web search / fetch: CONNECTED (`search_web` & HTTP fetch)
- Python Sandbox: CONNECTED (Python 3.13.2, `google-antigravity` SDK 0.1.24)
- C++17 Compiler (`g++`): UNAVAILABLE (`g++` not found in PATH; baseline C++ compilation blocked until MinGW/GCC is installed)
- Ledger & Log write access: RESTRICTED to `research-lead`

## E-002 | [EVIDENCE] | bottleneck-analyst
**Claim:** In `results (5)/run_diagnostics.jsonl`, `bench_100` achieved 33,563 total ops (11.25x LB of 2,983 ops) taking 5,581s. Stages 1-3 reduced only 469 ops (-1.38%) after Stage 0 took 4,207.5s (34,032 ops).
**Source:** `results (5)/run_diagnostics.jsonl` lines 1-16; `results (5)/checkpoints/ckpt_stage0.json`, `ckpt_stage2.json`, `ckpt_stage3.json`.
**How checked:** Programmatic parse and cross-check against JSONL log timestamps and checkpoint totals.
**Level:** L2 (Internal run artifacts + checkpoints)
**Confidence:** High.
**Status:** CONFIRMED

## E-003 | [EVIDENCE] | bottleneck-analyst
**Claim:** The `Independent` family is the primary bottleneck, comprising 59/100 puzzles (59.0%), 23,353/34,032 Stage 0 ops (68.6%), and the worst ratio to lower bound (13.20x LB vs 6.27x for Multiplicative, 9.13x for Shared, 11.98x for Mixed). Stages 1 & 2 saved 0 ops on Independent.
**Source:** `results (5)/checkpoints/ckpt_stage0.json` vs `ckpt_stage3.json`, cross-referenced with `data/puzzles.csv` family mappings.
**How checked:** Family partition calculation script across 100 benchmark puzzles.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-004 | [EVIDENCE] | bottleneck-analyst
**Claim:** The root cause is ARCHITECTURE. Stage 0 synthesizes independent target trees in scalar bitwise/NAF representation space. Downstream stages (MILP union, graph LS, SOUPER) cannot synthesize cross-target algebraic synergies missing in the representation.
**Source:** `santa-2026-arithmetic-program-optimization-engin (7).ipynb` Cell 5 lines 244-398; Cell 8 lines 1-60; Cell 9 lines 1-45.
**How checked:** Code inspection of Stage 0 generation methods and mathematical trace verification.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-005 | [EVIDENCE] | bottleneck-analyst
**Claim:** Paradigm 1 (CP-SAT MCM) silently failed across 100% of benchmark puzzles due to `HAS_ORTOOLS == False` falling back to HiGHS MILP under a 0.6s timeout.
**Source:** `run_diagnostics.jsonl` line 1 (`OR-Tools=False`); notebook Cell 5 lines 1838-1844; Cell 1 line 104 (`cp_mcm_time_s=0.6`).
**How checked:** Code inspection and diagnostic log confirmation.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-006 | [EVIDENCE] | bottleneck-analyst
**Claim:** `SOUPER_WIN` (2-op C++ window synthesis) is 100% dead code due to an early return in Cell 10 line 84 when `proc is not None`.
**Source:** Notebook Cell 10 lines 83-85; `results (5)/santa_core.cpp` lines 1603-1612.
**How checked:** Tracing control flow in Cell 10 `optimize_program_window_stoke`.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-007 | [EVIDENCE] | bottleneck-analyst
**Claim:** `map_elites_archive_traces` checked `id(d)` (Python object identity) rather than content hashing, causing structurally near-duplicate dictionaries to inflate `TRACE_POOL` from 77.9 to 282.3 traces/puzzle without semantic diversity.
**Source:** Notebook Cell 5 lines 1561-1565.
**How checked:** AST and code inspection of `map_elites_archive_traces`.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-008 | [EVIDENCE] | bottleneck-analyst
**Claim:** Stage 3 SOUPER introduced 198 recomputed ops on Independent puzzles due to peephole register swapping invalidating Belady register lifetime intervals.
**Source:** `results (5)/checkpoints/ckpt_stage3.json` vs `ckpt_stage0.json`.
**How checked:** Programmatic verification of register usage and recomputation counts in checkpoint ASTs.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-009 | [EVIDENCE] | bottleneck-analyst
**Claim:** `CalculatorVM.validate(..., check_reverse=True)` accepts `check_reverse` but delegates to `referee_check` which only implements forward execution.
**Source:** Notebook Cell 2 lines 54-88.
**How checked:** Line-by-line inspection of `CalculatorVM.validate` and `referee_check`.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-010 | [EVIDENCE] | idea-researcher
**Claim:** Bos-Coster heuristics (CRYPTO '89, DOI: 10.1007/0-387-34805-0_37) iteratively reduce active sets of exponents via approximations and differences, outperforming independent binary chains on multi-exponent sets.
**Source:** Bos & Coster (CRYPTO '89, pp. 400-407); `mmcloughlin/addchain` Go implementation in `alg/heuristic/heuristic.go`.
**How checked:** Full paper method read, Go implementation inspected, hand-trace on 4 clustered 60-bit targets (baseline 300 ops vs Bos-Coster 115 ops).
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-011 | [EVIDENCE] | idea-researcher
**Claim:** Pippenger multi-exponentiation (SIAM J. Comput. 1980, DOI: 10.1137/0209022; Bernstein 2002) evaluates $m$ targets of magnitude $N$ simultaneously using 1 shared doubling spine of length $\log_2 N$ plus bucket additions, yielding $O(\log N + m \log N / \log m)$ additions.
**Source:** Pippenger (1980, pp. 230-250); Bernstein (2002); `arkworks-rs/algebra` `multiexp.rs`.
**How checked:** Mathematical derivation verified; hand-trace for $m=30, N=2^{60}, w=4$ yields 60 doublings + 112 additions = 172 ops vs baseline 395 ops.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-012 | [EVIDENCE] | idea-researcher
**Claim:** Bergeron-Berstel-Brlek-Duboc continued fraction / Euclidean decomposition (Numdam JTNB_1994__6_1_21_0) bounds addition chain lengths by quotient-remainder steps $T_i = Q_i B + R_i$, which on flat-spread targets ($T_{\max}/T_{\min} < 10$) restricts quotients to $Q_i \in [1, 9]$.
**Source:** Bergeron et al. (JTNB 1994, pp. 21-38); `mmcloughlin/addchain/alg/continuedfractions`.
**How checked:** Paper theorems read and quotient distribution on flat-spread target sets verified.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-013 | [EVIDENCE] | idea-researcher
**Claim:** `egg` equality saturation (POPL 2021, DOI: 10.1145/3434304) optimizes arithmetic DAGs across non-local rewrite spaces without phase ordering issues, capable of unifying multi-target ASTs.
**Source:** Willsey et al. (POPL 2021); `egraphs-good/egg` repository.
**How checked:** POPL paper sections 1-4 read; rewrite rules and AST extraction examined.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-014 | [EVIDENCE] | idea-researcher
**Claim:** Double-Base Number System $\{2, 3\}$-DBNS (IEEE Trans. Comp. 1999, DOI: 10.1109/12.752663) represents 60-bit integers in 12-15 non-zero terms compared to 30-38 in binary NAF.
**Source:** Dimitrov, Jullien, Miller (IEEE Trans. Comp. 1999, pp. 230-238).
**How checked:** Theorem 2 and canonical recoding proofs verified.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-015 | [EVIDENCE] | idea-researcher
**Claim:** Unconstrained MCM / RAG-n / Hcub (Voronenko & Püschel 2007) and high-dimensional 30-target LLL approximation fail in Santa 2026 due to metric mismatch (banned free shifts) and Dirichlet dimensional explosion ($q > (10^{14})^{30}$).
**Source:** Voronenko & Püschel (ACM TALG 2007); Dirichlet's Approximation Theorem analysis.
**How checked:** Setting mismatch calculation and dimensional limit derivation.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-016 | [EVIDENCE] | claim-verifier
**Claim:** Pure top-down Bos-Coster halving on pseudo-random 60-bit coprime targets produces 1,623 ops (4.47x worse than 363-op baseline) because intermediate halves $a/2 \ne b/2$ do not collide, duplicating doublings for all 32 targets.
**Source:** Empirical simulation in `/tmp/scratch/` on `scored_0001` targets; notebook Cell 5 lines 300-340.
**How checked:** Standalone simulation of Bos-Coster halving and difference reduction on benchmark `scored_0001` target set.
**Level:** L3
**Confidence:** High.
**Status:** CONFIRMED

## E-017 | [EVIDENCE] | claim-verifier
**Claim:** Pippenger column-aggregation has a fatal setting mismatch: cryptographic MSM computes 1 scalar sum from $m$ base points, whereas Santa 2026 requires 32 distinct simultaneous output targets, locking 32/48 registers and requiring $\ge 357$ ops before register spill.
**Source:** Transposed circuit analysis and window parameter sweep ($w \in [1, 8]$) on `scored_0001`.
**How checked:** Mathematical lower bound derivation and register allocation check.
**Level:** L3
**Confidence:** High.
**Status:** CONFIRMED

## E-018 | [EVIDENCE] | claim-verifier
**Claim:** Single-anchor quotient-remainder decomposition ($T_i = Q_i B + R_i$) with $B = T_{\min}$ yields 44.26-bit average remainders across 32 targets; evaluating them independently costs ~1,445 ops (4x baseline). It survives only when remainders share a multi-hub or bounded grammar basis.
**Source:** Remainder bit-length analysis across 59 benchmark Independent puzzles; simulation on `scored_0001`.
**How checked:** Empirical computation of quotient and remainder distributions on `scored_0001`.
**Level:** L3
**Confidence:** High.
**Status:** CONFIRMED

## E-019 | [EVIDENCE] | claim-verifier
**Claim:** `egg` equality saturation fails on concrete 60-bit integers with $\gcd = 1$ due to combinatorial explosion of integer partition rewrites; Stage 2 value-graph local search with e-graph rules already achieved 0 ops reduction on Independent puzzles.
**Source:** `results (5)/run_diagnostics.jsonl`; AST inspection of `santa_core.cpp` local search.
**How checked:** Code verification and empirical stage progression analysis.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-020 | [EVIDENCE] | claim-verifier
**Claim:** Double-Base Number System $\{2, 3\}$-DBNS fails in Santa 2026 due to the ban on free shifts; spanning the 2D grid ($2^a 3^b$) across 32 targets takes 1,952 ops (5.37x baseline) and blows 48-register limits.
**Source:** IEEE Trans. Comp. 1999 setting comparison; grid dimensionality calculation for 60-bit integers.
**How checked:** Operation counting for Horner double-base chains on 32 targets.
**Level:** L3
**Confidence:** High.
**Status:** CONFIRMED

## E-021 | [EVIDENCE] | breakage-interrogator
**Claim:** On `Independent` benchmark puzzle `scored_0001`, target differences $\Delta_i = T_{i+1} - T_i$ average 44.6 bits (min 42, max 47 bits). Synthesizing them from a $2^{20}$ low-register bank without a shared doubling spine fails, costing $\ge 800$ ops.
**Source:** Empirical target distribution analysis on `scored_0001` targets in `data/puzzles.csv`.
**How checked:** Standalone script computing bit lengths of sorted adjacent target differences.
**Level:** L3
**Confidence:** High.
**Status:** CONFIRMED

## E-022 | [HYPOTHESIS] | breakage-interrogator
**Claim:** High-Order Difference Basis (HODB) with a shared 48-step doubling spine ($2^1..2^{48}$) allows joint BPE / CSE compression of the 31-difference NAF matrix to ~186 additions + 48 doublings = 234 ops.
**Source:** Break/fix table Round 2; mathematical NAF sparsity analysis.
**How checked:** Arithmetic calculation on 31 45-bit differences with average 6 non-zero NAF digits.
**Level:** L2
**Confidence:** Medium.
**Status:** OPEN

## E-023 | [EVIDENCE] | breakage-interrogator
**Claim:** By exploiting `CalculatorVM` target persistence rule (targets satisfied on entry, register reusable immediately) and serializing cluster evaluation, HMQ-LDC peak live register demand is bounded to 29 registers $\le 48$, leaving a 19-register safety margin.
**Source:** Round 3 register schedule breakdown: 4 starts + 4 active hub/multiples + 16 power bank + 1 accumulator + 4 scratch = 29 registers.
**How checked:** Step-by-step register lifetime interval simulation.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-024 | [EVIDENCE] | breakage-interrogator
**Claim:** In `discover_global_shared_basis` (notebook Cell 6 line 1040), hardcoded guards `abs(t - h) <= (1 << 16)` and `q <= 4096 and r <= 4096` silently fail on 60-bit targets, masking failure on all Independent puzzles.
**Source:** Notebook Cell 6 line 1040.
**How checked:** Code inspection against target magnitudes ($10^{14}$ to $10^{17}$).
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED

## E-025 | [EVIDENCE] | research-goal-auditor
**Claim:** Hand-trace of HMQ-LDC with High-Order Difference Basis (HODB doubling spine) on `scored_0001` requires 559 ops (NAF) and 773 ops (binary), regressing by +54% to +113% against the 363-op baseline champion.
**Source:** Step-by-step arithmetic hand-trace on `scored_0001` targets ($T_{(0)} = 1.008\times 10^{14}$ to $T_{(31)} = 9.562\times 10^{14}$).
**How checked:** Exact popcount and NAF non-zero digit summations across 31 consecutive differences ($\sum \text{popcount}(\Delta_i) = 703$, $\sum \text{weight}_{\text{NAF}}(\Delta_i) = 493$).
**Level:** L3
**Confidence:** High.
**Status:** CONFIRMED

## E-026 | [EVIDENCE] | research-goal-auditor
**Claim:** A doubling spine up to $2^{47}$ consumes 48 registers ($R_0..R_{47}$), leaving 0 registers for target accumulators or intermediate hubs; holding the spine and accumulator simultaneously requires $\ge 50$ registers, strictly violating the 48-register machine limit.
**Source:** Register allocation model for HODB on 47-50 bit targets.
**How checked:** Live variable analysis of resident spine plus accumulator registers.
**Level:** L3
**Confidence:** High.
**Status:** CONFIRMED

## E-027 | [EVIDENCE] | research-goal-auditor
**Claim:** Evicting spine registers to remain within 48 registers forces repeated recomputations across 31 random delta transitions, producing $\text{recompute\_tax} \ge 62$ ops and refuting the `recompute_tax == 0` claim.
**Source:** Hand-trace analysis of evicted power requirements across 31 independent target transitions.
**How checked:** Transition-by-transition register simulation.
**Level:** L3
**Confidence:** High.
**Status:** CONFIRMED

## E-028 | [EVIDENCE] | research-goal-auditor
**Claim:** The 363-op baseline champion on `scored_0001` achieves an average of only 10.3 additions per delta increment via dense multi-target subexpression sharing in steps 0-329, outperforming bitwise doubling spines (which cost 22.7 ops per delta) by 2.2x.
**Source:** `results (5)/checkpoints/ckpt_stage0.json` program disassembly for `scored_0001`.
**How checked:** Instruction-by-instruction DAG analysis of champion AST.
**Level:** L2
**Confidence:** High.
**Status:** CONFIRMED
