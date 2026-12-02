# Research Decision Log

## D-001 | 2026-11-30 | decision: PURSUE | Multi-agent research pipeline initialization
**Reasons:**
1. User provided `GEMINI_research.md` defining strict 6-agent research protocol, evidence ledger discipline, and separation of powers (cites E-001).
2. Installed and defined all five specialized subagents (`bottleneck-analyst`, `idea-researcher`, `claim-verifier`, `breakage-interrogator`, `research-goal-auditor`).
**Against:** `g++` compiler is currently unavailable on system path, which restricts running the native C++ `smoke_20` baseline directly.
**Agent verdicts:** All 5 subagents registered and ready for task delegation.
**Breaks & fixes:** Lack of `g++` flagged explicitly as required by Section 1 & 10.2; awaiting human direction / compiler setup before running baseline benchmarks.
**Predicted gain:** [PREDICTION] Strict enforcement of hard evidence gates, source skepticism, and break/fix interrogation prevents pseudo-improvements and ungrounded claims.
**Kill criterion:** Failure to adhere to evidence ledger tracking or silent fallbacks.
**Revisit if:** Changes to `GEMINI_research.md` protocol.

## D-002 | 2026-11-30 | decision: PURSUE | Target Independent Family via Stage 0 Algebraic Basis Synthesis
**Reasons:**
1. Forensic audit confirms `Independent` family accounts for 68.6% of all operations (23,353 ops) and 13.20x LB (cites E-003).
2. Stages 1-3 achieved only -469 ops (-1.38% total reduction) and 0 ops on Independent puzzles because of an architectural representation ceiling in Stage 0 (cites E-002, E-004).
3. Downstream tuning of MILP and LS cannot overcome bitwise NAF limitations; primary focus must be Stage 0 representation reform (cites E-004).
**Against:** Shifting focus to Stage 0 representation changes requires new mathematical synthesis algorithms rather than quick parameter sweeps.
**Agent verdicts:** `bottleneck-analyst` classified root cause as ARCHITECTURE with high confidence; recommended targeting `Independent` with shared algebraic hub/lattice synthesis.
**Breaks & fixes:** Identified silent failure in Paradigm 1 (cites E-005), dead code in SOUPER_WIN (cites E-006), and trace deduplication bug (cites E-007).
**Predicted gain:** [PREDICTION] Breaking the NAF bit-ladder ceiling on Independent puzzles can reduce operations from ~395 ops/puzzle down toward ~200 ops/puzzle, driving the 64,000+ op target reduction across the dataset.
**Kill criterion:** If new Stage 0 representation candidates fail to produce valid programs with lower total ops in toy verification or worsen register pressure beyond 48 registers.
**Revisit if:** Independent family ops drop below 30% of total score.

## D-003 | 2026-11-30 | decision: REJECT (Ideas 2, 4, 5) & PURSUE (Weakened Idea 3 + Idea 1)
**Reasons:**
1. `claim-verifier` conclusively proved metric and setting mismatches on Ideas 2, 4, 5:
   - Pippenger requires 32 distinct simultaneous accumulators, locking 32/48 registers and costing $\ge 357$ ops (cites E-017).
   - `egg` e-graphs suffer from infinite branching on concrete 60-bit integers with $\gcd = 1$ and yielded 0 ops in Stage 2 (cites E-019).
   - DBNS suffers from the free-shift ban and 2D grid point explosion (1,952 ops, cites E-020).
2. Pure Bos-Coster halving was killed (1,623 ops, cites E-016), but survives as a local adjacent difference reducer.
3. Single-anchor quotient-remainder was weakened due to 44-bit remainder dispersion (cites E-018), but survives when formulated as **Hierarchical Multi-Anchor Quotient-Remainder (2-3 hubs) with Local Difference Coupling**.
**Against:** Dismissing general e-graphs and Pippenger multi-exponentiation discards well-known optimization frameworks. However, Santa 2026's strict 48-register and multi-target simultaneous output rules make them mathematically inapplicable.
**Agent verdicts:** `claim-verifier` rated Ideas 2, 4, 5 `KILLED` and Ideas 1, 3 `WEAKENED`.
**Breaks & fixes:** Weakened Ideas 1 & 3 are fused into a single unified candidate: **Hierarchical Multi-Hub Quotient-Remainder + Local Difference Coupling (HMQ-LDC)**.
**Predicted gain:** [PREDICTION] Multi-hub clustering reduces remainder bit-lengths into the [16, 28]-bit range where a shared BPE/power bank synthesizes them in ~6-8 ops each, achieving ~180-210 ops total per Independent puzzle.
**Kill criterion:** If multi-hub remainders still require $> 300$ ops on `bench_100` Independent puzzles or exceed 48 registers.
**Revisit if:** An e-graph engine is demonstrated in C++ that bounds term rewrites on concrete 60-bit integers.

## D-004 | 2026-11-30 | decision: PURSUE (Audit HMQ-LDC with HODB + Sequential Scheduling)
**Reasons:**
1. `breakage-interrogator` identified that raw difference synthesis fails on 44.6-bit gaps without a shared doubling spine (cites E-021).
2. The High-Order Difference Basis (HODB) solution provides a shared 48-step doubling spine and bounds peak registers to 29 $\le 48$ through sequential cluster processing (cites E-022, E-023).
3. The silent fallback bug in `discover_global_shared_basis` was identified with a concrete fix (cites E-024).
**Against:** Requires generating a 48-step doubling spine in Stage 0, consuming ~48 initial instructions.
**Agent verdicts:** `breakage-interrogator` returned `FIXABLE` with 10/10 questions resolved.
**Breaks & fixes:** Breaks 1-3 resolved by HODB spine, sequential cluster execution, and monotonic difference accumulation.
**Predicted gain:** [PREDICTION] Expected reduction of 120-150 ops per Independent puzzle (from ~395 ops down to ~240-270 ops), yielding ~7,000-9,000 ops saved on `bench_100` and > 40,000 ops on the full suite.
**Kill criterion:** If hand-trace on a real benchmark Independent target (`scored_0001`) exceeds 300 ops or violates 48 registers.
**Revisit if:** Target differences fail to compress under joint BPE.

## D-005 | 2026-11-30 | decision: REJECT | HMQ-LDC with High-Order Doubling Spine
**Reasons:**
1. Hand-trace on benchmark puzzle `scored_0001` proved HODB requires 559 to 773 ops, regressing by +54% to +113% against the 363-op baseline (cites E-025).
2. Holding a 48-step doubling spine requires 48 registers, exceeding the 48-register file when accumulator and hub registers are added ($\ge 50 > 48$, cites E-026).
3. Evicting spine registers causes continuous recompute tax ($\ge 62$ ops, cites E-027).
4. Disassembly of the 363-op baseline champion revealed that the engine already utilizes a dense multi-target addition DAG achieving 10.3 ops/delta, which beats bitwise doubling spines by 2.2x (cites E-028).
**Against:** Doubling spines are ubiquitous in single-target exponentiation and NAF algorithms. However, in multi-target simultaneous synthesis under 48 registers, bitwise doubling spines are an uncompressed, register-exhausting trap.
**Agent verdicts:** `research-goal-auditor` issued verdict `MISALIGNED`.
**Breaks & fixes:** No viable fix for the doubling spine; the fundamental mathematical structure must be dense DAG increment synthesis, not bitwise power expansions.
**Predicted gain:** [PREDICTION] Rejecting doubling spines prevents committing to a 500+ op regression and preserves research focus on register-bounded dense DAG synthesis.
**Kill criterion:** Proven mathematically dead by E-025 and E-026.
**Revisit if:** Never for doubling-spine decomposition on high-magnitude Independent targets.
