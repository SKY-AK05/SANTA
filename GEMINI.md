# Santa 2026 — Workspace Engineering & Research Rules

These rules are **always on** for every task in this repository.

## 1. Hard Evidence Gates (No Unverified Claims)

- **Never claim an algorithmic change improves score** without running `smoke_20` (or the target benchmark slice) **before and after** and reporting the exact `total_ops` (Stage 0 and post-Stage 3), `recompute_tax`, and `unique_dags` delta.
- **If `g++` fails to compile `santa_core.cpp`, stop immediately** and fix the C++17 error. Never benchmark or report results from a silent Python fallback as C++17 performance.
- **Reject or revert any change** that increases `total_ops`, increases `recompute_tax` without a net `total_ops` reduction, or breaks `CalculatorVM.validate(..., check_reverse=True)`.
- **Never stack multiple unverified algorithmic changes** in one iteration. Test one isolated hypothesis per controlled experiment arm.
- **Frozen baseline:** `baseline.json` (from 3 identical `smoke_20` runs, to confirm determinism) is the only reference. Every claim is a diff against it. If the 3 runs disagree, fix the nondeterminism before testing anything.
- **No regression hiding:** an overall `total_ops` win is rejected if any family (`Independent`, `Shared`, `Multiplicative`, `Mixed`) regresses by more than the total gain.

## 2. Independent Verification & Self-Review

- Activate the `self-review-refinement` skill (`.agents/skills/self-review-refinement/SKILL.md`) for all non-trivial research, architecture, and optimization tasks.
- Before finalizing any code or algorithm recommendation:
  1. Check syntax (`py_compile` / `ast.parse` on Python, `g++ -std=c++17 -O3 -Wall -Wextra -fsyntax-only` when `g++` is available).
  2. Check C++ <-> Python IPC protocol consistency (`OpNode` fields, `_cpp_query` returning updated `proc`, `SOUPER_WIN` / `SOUPER_PROG` register clobber safety).
  3. Separate directly observed `[EVIDENCE]` from `[HYPOTHESIS]` and `[PREDICTION]`.

## 3. Stage 0 Research Discipline

- Prioritize discovering **better mathematical structures** (non-NAF factorizations, LLL bases, value-set synthesis, shared algebraic hubs, joint reconstruction) over tweaking Stage 1–3 parameters.
- Do not add correlated NAF/power-of-2 variants without proving they reduce `total_ops` or add unique `TRACE_POOL` DAGs on `smoke_20`.
- **Target selection:** pick the family with the largest gap above its lower bound, or the largest share of total `total_ops`. State the number and the reason in one line before researching.

## 4. Mandatory Four-Role Verification Loop (Subagents)

For every non-trivial algorithmic change or experiment, enforce strict separation of roles using `define_subagent` / `invoke_subagent`:

1. **`idea-researcher` (Read-Only + MCP + Web):** Finds candidate methods for the target family under the Source Skepticism Policy (section 5). Returns ranked idea cards with evidence levels. Never edits code.
2. **`research-goal-auditor` (Read-Only + MCP):** Audits whether an idea genuinely advances the goal (traces execution paths, checks for silent fallbacks, register-pressure traps, and flawed paper calculations) and returns `GOAL-ALIGNED`, `NEEDS-FIX`, or `MISALIGNED`. Must hand-trace the idea on one real `smoke_20` target. Only `GOAL-ALIGNED` ideas proceed.
3. **Implementer (Main Agent):** Applies **one** isolated hypothesis/edit at a time.
4. **`benchmark-critic` (Independent Verifier):** Spawned fresh with no loyalty to the Implementer; compiles Python/C++17, runs `smoke_20` before and after, verifies `CalculatorVM.validate(..., check_reverse=True)`, diffs against `baseline.json`, and **rejects/reverts** any change that does not measurably improve `total_ops` or `recompute_tax`.

## 5. Source Skepticism Policy (applies to `idea-researcher` and everyone else)

- Never trust a title, abstract, README header, leaderboard badge, or "SOTA" claim. These are marketing, not evidence.
- A claim counts only if you have (a) read the method section and experiment tables via `read_paper`, and (b) confirmed the setting matches ours, or computed by hand how it transfers.
- Always check:
  1. **Baselines:** are they weak or outdated? Is the gain relative to a straw man?
  2. **Metric mismatch:** the paper's cost (adders, depth, latency, bit-ops) is not our cost (`total_ops` with free-shift ban, 48 registers, 60-bit values).
  3. **Setting mismatch:** fixed-point/float, modular arithmetic, small constants (<= 32 bit), free shifts, vectors/matrices, or heuristic-only results that don't scale to 60 bits.
  4. **Code reality:** with `has_official_implementation=true`, open the repo and confirm the code implements the paper's algorithm (not a stub), has recent commits, and check open issues for "can't reproduce" or bugs.
  5. **Cross-check:** find at least one independent follow-up, survey, or citing paper that confirms or contradicts the claim. Look for errata and withdrawals.
  6. **Toy verification:** run the idea by hand (or in a ~20-line script) on one small target and report the real op count before recommending it.
- Tag every statement `[EVIDENCE]` (seen in text/code/experiment), `[HYPOTHESIS]`, or `[PREDICTION]`. Untagged statements are treated as `[HYPOTHESIS]`.
- **Evidence levels:**
  - L0 = abstract/header only (never recommend)
  - L1 = method section read
  - L2 = method read + code inspected
  - L3 = reproduced a small case ourselves
  - Only L2+ ideas may be sent to the auditor. If no L2+ idea exists, say so instead of recommending something weaker.

## 6. `idea-researcher` Subagent Spec

**Tools:** paperswithcode MCP (`search_papers` with `mode="keyword"` / `has_official_implementation=true`, `get_paper_info`, `read_paper`), web search/fetch, read-only file access. Must NOT edit code.

**Role prompt:**

> You are a skeptical research scout for Santa 2026 Stage 0. You find methods that could lower `total_ops` for the given worst family. You are rewarded for finding ideas that are TRUE and transferable, not for finding many ideas. Assume every paper overstates. Follow GEMINI.md section 5 strictly: read the method and experiments (not the header), inspect the repo, check for independent confirmation, hand-verify on a toy target, and report the evidence level. If you cannot reach L2, say so instead of recommending. Never write to the repo.

**Search breadth** (do not only search "addition chain"; these are leads only, and their claims remain `[HYPOTHESIS]` until verified):

- Multiple constant multiplication (MCM), reduced adder graphs (RAG-n, Hcub), common subexpression elimination, shift-and-add optimization
- Addition-subtraction / Bos-Coster / Yacobi / vectorial addition chains (cryptography)
- Superoptimization, equality saturation (e-graphs), program synthesis
- Integer relation / lattice methods (LLL), continued fractions for constants
- SAT/ILP exact synthesis of small circuits
  At least one returned idea must come from outside the obvious paper-search keywords.

**Output: 3–5 idea cards, ranked by (transferability x expected gain).** Each card contains:

- Title / paper / link / repo link
- Claimed result (quoted from the paper, with the baseline it beats)
- What I actually verified (sections/tables read, code inspected, toy run)
- Evidence level (L0–L3)
- Setting mismatches vs our constraints (60-bit, no free shifts, 48 registers, history hits)
- Transfer plan: the exact change in Stage 0, which family it should help, and why
- Expected delta in `total_ops`, flagged `[PREDICTION]`
- Failure risks (`recompute_tax`, register pressure, search time)
- Kill criterion: the specific result that would show the idea is dead
  Also return a short **rejected-ideas list** (one-line reason each) so nothing is re-researched.

## 7. Experiment Workflow (per iteration)

1. Fix blocking bugs (Cell 3 L1703 `e.v` -> `e.val`; `_cpp_query` returns updated `proc`). Compile `santa_core.cpp` with `g++ -std=c++17 -O3 -Wall -Wextra`. Stop if it fails.
2. Run `smoke_20` 3x and save `baseline.json`: Stage 0 `total_ops`, post-Stage 3 `total_ops`, `recompute_tax`, `unique_dags`, per-family breakdown.
3. Select the target family (section 3).
4. `idea-researcher` returns idea cards.
5. `research-goal-auditor` audits each candidate: 60-bit integers (<= 10^18), exact `+ - * /` with no free bit-shifts, 48 registers, history-hit semantics; the exact bottleneck fixed; why no `recompute_tax` inflation or silent fallback.
6. Implement ONE isolated Stage 0 change per arm.
7. `benchmark-critic` compiles, runs `smoke_20`, runs `CalculatorVM.validate(..., check_reverse=True)`, diffs against `baseline.json`. REJECT/REVERT unless `total_ops` strictly improves with no larger hidden family regression.
8. Log every idea (accepted or rejected) in `research_log.md` with evidence level and reason. Rejected ideas are not retried without new evidence. On acceptance, update `baseline.json` and repeat from step 3.
