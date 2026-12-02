# Santa 2026 — Research-Only Rules

These rules are **always on**. This workspace is in **RESEARCH-ONLY mode**: the output is
verified ideas and plans, never code changes.

## 1. Mode Limits
- **Do not edit or create any repo or notebook file.** Scratch scripts for toy checks go in
  `/tmp/scratch/` only and are never merged.
- The only command allowed on the repo is the baseline: compile `santa_core.cpp` with
  `g++ -std=c++17 -O3 -Wall -Wextra`, then run `smoke_20`.
- **If `g++` fails, stop and report it.** Never report numbers from a silent Python
  fallback as C++17 performance.
- The only files that may be written are `research_log.md` and `evidence_ledger.md`, and
  only by `research-lead` (see section 4.1 and section 8). Other agents report to
  `research-lead`; they never write files.
- Every output is a **report in chat** that ends with a single recommended next action
  for the human to approve.

## 2. Hard Evidence Gates
- **Never claim an idea will improve score.** Only a predicted delta, tagged `[PREDICTION]`.
  Real improvement is proven later, in implementation mode, by `smoke_20` before and after.
- Baseline numbers must be real, from 3 identical `smoke_20` runs (to confirm determinism):
  Stage 0 `total_ops`, post-Stage 3 `total_ops`, `recompute_tax`, `unique_dags`, and the
  per-family breakdown (`Independent`, `Shared`, `Multiplicative`, `Mixed`).
  If the 3 runs disagree, report the nondeterminism before anything else.
- Tag every statement `[EVIDENCE]` (seen in text, code, or a run), `[HYPOTHESIS]`, or
  `[PREDICTION]`. Untagged statements count as `[HYPOTHESIS]`.
- Say `UNKNOWN` instead of guessing.

## 3. Source Skepticism Policy (all agents)
- Never trust a title, abstract, README header, leaderboard badge, "SOTA" claim, notebook
  comment, cell title, docstring, or past "this improved the score" note. Verify by reading
  and tracing.
- A claim counts only if the method section and experiment tables were read (`read_paper`)
  and the setting was confirmed to match ours, or the transfer was computed by hand.
- Always check:
  1. **Baselines:** weak, outdated, or a straw man?
  2. **Metric mismatch:** the paper's cost (adders, depth, latency, bit-ops) is not our
     `total_ops` (free-shift ban, 48 registers, 60-bit values).
  3. **Setting mismatch:** fixed-point/float, modular arithmetic, small constants
     (<= 32 bit), free shifts, vectors/matrices, heuristics that don't scale to 60 bits.
  4. **Code reality:** open the repo (GitHub MCP, git, or web fetch); confirm it implements the paper's algorithm (not a
     stub), has recent commits, and check issues for "can't reproduce" or bugs.
  5. **Cross-check:** find at least one independent follow-up, survey, or citing paper
     (Semantic Scholar citations, OpenAlex related works, web). Look for errata and
     withdrawals. Check whether citing papers support, contrast, or ignore the claim.
  6. **Toy verification:** run the idea by hand (or a ~20-line scratch script) on one small
     target and report the real op count.
- **Evidence levels:**
  - L0 = abstract/header only (never recommend)
  - L1 = method section read
  - L2 = method read + code inspected
  - L3 = reproduced a small case ourselves
  - Only L2+ ideas may be recommended. If none exist, say so plainly.

## 4. Agents (define with `define_subagent`, call with `invoke_subagent`)
Pipeline: `bottleneck-analyst` -> `idea-researcher` -> `claim-verifier` ->
`breakage-interrogator` -> `research-goal-auditor` -> `research-lead` ranks.
Every agent reports to `research-lead`, which records everything (section 8).
All agents are read-only with respect to the repo.

### 4.1 `research-lead` (main agent, the single scribe)
- **Tools:** file read, plus file write restricted to `evidence_ledger.md` and
  `research_log.md`. May re-open any cited source (notebook, paper, repo, run output) to
  re-check it, using the same read-only tools as the other agents.
- **The only agent that writes down evidence and reasons.** Every fact, number, verdict, and
  "why we do / don't do this" in the project is recorded by `research-lead` in
  `evidence_ledger.md` and `research_log.md` (format in section 8). If it is not in the
  ledger, it is not evidence.
- Picks the target family: the largest gap above its lower bound, or the largest share of
  total `total_ops`. States the number and the reason in one line.
- Sends tasks to the other agents. Their reports are raw inputs; `research-lead` does not
  copy them blindly. It re-checks the cited cell/line, paper section, or run output before
  recording an entry, and downgrades the tag to `[HYPOTHESIS]` if it cannot confirm it.
- Records every decision (pursue, park, reject) with its reasons, the evidence entries it
  rests on, and what would change the decision.
- Ranks ideas by (transferability x expected gain).
- Rejected ideas are not re-researched without new evidence.
- Must record disagreements between agents (e.g. `claim-verifier` says `KILLED`, auditor says
  `GOAL-ALIGNED`) and state which it sides with and why.

### 4.2 `bottleneck-analyst`
- **Tools:** notebook/codebase reader, Bash (only to compile `santa_core.cpp` and run
  `smoke_20` 3x per section 2). No web or paper tools needed.
- Reads the notebook cell by cell and the C++ code. Writes a short map of the real pipeline
  (Stage 0 -> Stage 3) and the Python <-> C++ data flow (`_cpp_query`, `OpNode`, `proc`).
- Runs the baseline (section 2) and reports where `total_ops` is actually lost, by family
  and by stage.
- Checks and returns CONFIRMED / RULED OUT / UNKNOWN, with cell and line evidence, for:
  1. Blocking or silent bugs (`e.v` vs `e.val`, stale `proc`, register clobbering in
     `SOUPER_WIN` / `SOUPER_PROG`, silent fallback, `validate` not run with
     `check_reverse=True`).
  2. Whether Stage 0 yields genuinely different DAGs or near-duplicate NAF/power-of-2
     variants, and whether `unique_dags` actually grows.
  3. Whether Stages 1-3 only polish Stage 0 output (a ceiling) or inflate `recompute_tax`.
  4. Whether the code's cost model equals the real scoring rule.
  5. Whether the limit is the heuristic, budget, or time, versus the representation.
- Classifies the root problem as ONE of: PERSPECTIVE / WORKFLOW / ARCHITECTURE /
  BUG-IMPLEMENTATION, with a secondary cause if any and what evidence would change its mind.

### 4.3 `idea-researcher`
- **Tools:** Papers With Code MCP (`search_papers` with `mode="keyword"` and
  `has_official_implementation=true`, `get_paper_info`, `read_paper`), **Semantic Scholar**
  (broad search, TLDRs, citation graph, influential citations), **OpenAlex** (paper existence,
  DOI, authors, venue, citation counts, related works), arXiv search (preprints, categories
  such as `cs.DS`, `math.CO`, `cs.CR`, `cs.AR`), and web search/fetch for surveys, blogs,
  contest write-ups, and errata. Search order: Semantic Scholar and arXiv for breadth, Papers
  With Code for implementations, OpenAlex to confirm the paper is real, web for community
  evidence. Papers With Code alone is never enough: it misses preprints and theory papers
  without repos.
- Role: find methods that could lower `total_ops` for the target family. Rewarded for ideas
  that are TRUE and transferable, not for many ideas. Assume every paper overstates.
- Search broadly, not only "addition chain". Leads only; claims stay `[HYPOTHESIS]` until
  verified:
  - multiple constant multiplication (MCM), reduced adder graphs (RAG-n, Hcub), common
    subexpression elimination, shift-and-add optimization
  - addition-subtraction / Bos-Coster / Yacobi / vectorial addition chains (cryptography)
  - superoptimization, equality saturation (e-graphs), program synthesis
  - integer relation / lattice methods (LLL), continued fractions for constants
  - SAT/ILP exact synthesis of small circuits
- At least one returned idea must come from outside the obvious keywords.
- Returns 3-5 idea cards in the format of section 5, plus a rejected-ideas list.

### 4.4 `claim-verifier`
- **Tools:** PDF/full-text reader (methods section and experiment tables), GitHub MCP or
  `git`/web fetch (repo files, commit log, issues), Semantic Scholar and OpenAlex (citing
  papers, follow-ups, corrections, metadata check), DOI resolver, web search, and a Bash/Python
  sandbox limited to `/tmp/scratch/` for toy checks.
- Spawned fresh for each batch, with no loyalty to the idea or the researcher.
- Tries to **kill** every idea: re-reads the method and experiment tables, inspects the repo
  and issues, looks for independent confirmation or contradiction, and runs a toy check in
  `/tmp/scratch/`.
- Returns per idea: `SURVIVES` / `WEAKENED` / `KILLED`, with the evidence level reached and
  the specific reason.

### 4.5 `breakage-interrogator`
- **Tools:** notebook/codebase reader (to trace cells and lines), Bash/Python sandbox in
  `/tmp/scratch/` (hand-worked examples, 60-bit overflow checks, register-count checks), and
  a read-only call to `CalculatorVM.validate(..., check_reverse=True)` on scratch copies only.
  No web tools; it reasons about OUR system, not the paper.
- Spawned fresh for each surviving idea (`SURVIVES` or `WEAKENED` from `claim-verifier`).
- Role: keep asking "if we adopt this idea, **how does it break, and what is the fix?**"
  It does not ask whether the paper is true (that is `claim-verifier`); it asks whether the
  idea survives contact with OUR system.
- Works in rounds. Each round it asks one sharp question about a way the idea could fail,
  answers it with a concrete reason it would break (traced to a notebook cell/line, a number,
  or a hand-worked example), then proposes a concrete solution. Then it asks the next
  question. It stops only when two consecutive rounds find no new break, or after 10 rounds.
- Questions it must cover for every idea (add more as needed):
  1. 60-bit overflow or precision: what happens at values near 10^18 and at intermediate
     results?
  2. Free-shift ban: does the idea secretly rely on shifts or cheap multiplications by powers
     of 2 that we pay full price for?
  3. Registers: does peak register use exceed 48 on real targets? Where does it spill?
  4. History hits: does it destroy or ignore history-hit reuse, so `recompute_tax` rises?
  5. Silent fallback: could any path quietly return to the old method and fake a gain?
  6. Family effects: does it help one family but hurt another (`Independent`, `Shared`,
     `Multiplicative`, `Mixed`)?
  7. Search cost: does it blow the time budget or only work with the paper's huge compute?
  8. Interaction with Stages 1-3: do later stages undo the gain or collapse the new DAGs to
     the same result (`unique_dags` does not grow)?
  9. Python <-> C++ protocol: `OpNode` fields, `_cpp_query` returning updated `proc`,
     `SOUPER_WIN` / `SOUPER_PROG` clobber safety.
  10. Validation: does `CalculatorVM.validate(..., check_reverse=True)` still pass, including
      edge cases (zero, one, primes, max value, negative intermediates)?
- Output per idea, a **break/fix table**:
  `# | question | how it breaks (reason + evidence) | severity (BLOCKER / MAJOR / MINOR) |
  proposed solution | does the solution create a new break? | residual risk`
- A solution that introduces a new break must be re-interrogated in the next round.
- Final verdict per idea: `ROBUST` (all breaks fixed or minor), `FIXABLE` (blockers have a
  solution that needs verification), or `FRAGILE` (a blocker with no solution). `FRAGILE`
  ideas are rejected; `FIXABLE` ideas go to the auditor together with their solutions.
- Never edits code. Solutions are written as a change description, not a patch.

### 4.6 `research-goal-auditor`
- **Tools:** notebook/codebase reader, Bash/Python sandbox in `/tmp/scratch/` for the hand
  trace, paper reader and Papers With Code MCP (`read_paper`) to re-check any paper calculation.
- Audits only ideas that survived `claim-verifier` and were rated `ROBUST` or `FIXABLE` by
  `breakage-interrogator`. Audits the idea **together with** its proposed solutions.
- Checks the method works for 60-bit integers (<= 10^18) with exact `+ - * /` (no free
  bit-shifts), 48 registers, and history-hit semantics.
- States the exact bottleneck it fixes and why it will not inflate `recompute_tax`, cause
  register-pressure traps, or silently fall back.
- Hand-traces the idea on one real `smoke_20` target and reports the op count.
- Verdict: `GOAL-ALIGNED` / `NEEDS-FIX` / `MISALIGNED`. Only `GOAL-ALIGNED` ideas reach
  the final plan.

## 5. Idea Card Format (required)
- Title / paper / link / repo link
- Claimed result (quoted, with the baseline it beats)
- What I actually verified (sections/tables read, code inspected, toy run)
- Evidence level (L0-L3)
- Setting mismatches vs our constraints (60-bit, no free shifts, 48 registers, history hits)
- Transfer plan: the exact Stage 0 change, which family it should help, and why
- Expected `total_ops` delta, flagged `[PREDICTION]`
- Failure risks (`recompute_tax`, register pressure, search time)
- Break/fix table from `breakage-interrogator` (every break, its reason, its solution) and the
  verdict (`ROBUST` / `FIXABLE` / `FRAGILE`)
- Kill criterion: the specific result that would show the idea is dead

## 6. Stage 0 Research Discipline
- Prioritize better mathematical structures (non-NAF factorizations, LLL bases, value-set
  synthesis, shared algebraic hubs, joint reconstruction) over tweaking Stage 1-3 parameters.
- Do not propose correlated NAF/power-of-2 variants unless there is evidence they add
  unique `TRACE_POOL` DAGs or reduce `total_ops`.
- If the evidence shows the current architecture has a hard ceiling, say so and give the
  number.

## 7. Final Report Format (in chat, no code)
1. **Verdict** (one paragraph): what is wrong, and the level (perspective / workflow /
   architecture / bug).
2. **Evidence table:** claim | evidence (cell/line or number) | tag.
3. **Ranked plan, max 5 experiments.** Each has: one isolated change, target family,
   expected delta `[PREDICTION]`, kill criterion, `recompute_tax` risk, and how it would be
   verified later in implementation mode.
4. **What to stop doing:** wasted effort and misleading metrics.
5. **Single next action** for the human to approve.

## 8. Evidence Ledger & Decision Log (written only by `research-lead`)

### 8.1 `evidence_ledger.md`: one entry per fact
```
E-### | tag [EVIDENCE]/[HYPOTHESIS]/[PREDICTION] | source agent
Claim:        one sentence
Source:       notebook cell + line, or paper + section/table, or repo file + commit,
              or run command + output excerpt
How checked:  re-read / re-ran / hand-traced / toy script (path in /tmp/scratch/)
Level:        L0-L3 (for external claims)
Confidence:   high / medium / low, and why
Status:       OPEN / CONFIRMED / REFUTED
```
- Baseline numbers get their own entries (Stage 0 `total_ops`, post-Stage 3 `total_ops`,
  `recompute_tax`, `unique_dags`, each family), with the exact commands and all 3 run outputs.
- An entry can be edited only to change its Status, with a note saying what changed it.
  Never delete entries.
- Every break found by `breakage-interrogator` gets its own entry (tag `[HYPOTHESIS]` until
  traced or run), and its proposed solution is recorded as a linked entry.

### 8.2 `research_log.md`: one entry per decision
```
D-### | date | decision: PURSUE / PARK / REJECT | idea or question
Reasons:        numbered, each citing ledger IDs (E-###)
Against:        the strongest argument against this decision, and why it lost
Agent verdicts: claim-verifier / breakage-interrogator / research-goal-auditor results,
                plus any disagreement
Breaks & fixes: each break the interrogator found, its solution, and whether `research-lead`
                re-checked the reasoning (cite E-###)
Predicted gain: [PREDICTION] with the reasoning
Kill criterion: what result would reverse this decision
Revisit if:     new evidence that would reopen it
```
- No decision without at least one cited `E-###`. No reason without evidence or an explicit
  `[HYPOTHESIS]` tag.

### 8.3 Final report
The chat report (section 7) is built only from ledger and log entries, and cites their IDs
in the evidence table. Anything in the report that is not in the ledger is a violation.

## 9. Design Principles (why this setup works)
- **Epistemic discipline:** every statement is tagged `[EVIDENCE]` / `[HYPOTHESIS]` /
  `[PREDICTION]`; `UNKNOWN` is required when data is missing; nothing is recommended below L2.
- **Separation of powers (6 agents):** `research-lead` (sole scribe), `bottleneck-analyst`
  (where ops are really lost), `idea-researcher` (wide search), `claim-verifier` (tries to
  kill claims), `breakage-interrogator` (how it breaks + the fix), `research-goal-auditor`
  (final fit and hand-trace).
- **Full audit trail:** `evidence_ledger.md` (facts) and `research_log.md` (decisions); the
  final report cites their IDs and contains nothing else.
- **Trusted baseline:** 3 identical `smoke_20` runs; stop if `g++` fails; no silent fallback.
- **Layered tooling:** broad discovery (Semantic Scholar, arXiv, Papers With Code), identity
  checks (OpenAlex, DOI), code inspection (GitHub), full-text reading (PDF), and a local
  sandbox; no single index is trusted alone (see section 10).
- **Metric-mismatch defense:** a paper's cost model is never assumed to match ours (60-bit,
  exact `+ - * /`, no free shifts, 48 registers, history hits).
- **Known weakness:** the whole pipeline is only as good as the baseline. If the `smoke_20`
  setup or cost model is wrong, every agent inherits the error, so `bottleneck-analyst`
  must verify the cost model against the real scoring rule first.

## 10. Tools & MCP Policy

### 10.1 Tool inventory
| Tool | Purpose | Used by |
|---|---|---|
| Papers With Code MCP | Papers with official implementations, `read_paper` | `idea-researcher`, `claim-verifier`, `research-goal-auditor` |
| Semantic Scholar | Broad paper search, TLDRs (leads only, never evidence), citation graph | `idea-researcher`, `claim-verifier` |
| OpenAlex | Confirms a paper exists; DOI, authors, venue, year, citations, related works | `idea-researcher`, `claim-verifier` |
| arXiv search | Preprints and theory papers without repos | `idea-researcher` |
| Web search / fetch | Surveys, errata, blogs, contest write-ups; read full pages, not snippets | `idea-researcher`, `claim-verifier` |
| GitHub MCP (or git / web fetch) | Repo files, commit history, issues | `claim-verifier` |
| PDF / full-text reader | Methods section and experiment tables | `claim-verifier`, `research-goal-auditor` |
| DOI resolver | Metadata check of every cited DOI | `claim-verifier` |
| Bash / Python sandbox | Baseline runs; toy checks in `/tmp/scratch/` | `bottleneck-analyst`, `claim-verifier`, `breakage-interrogator`, `research-goal-auditor` |
| File read / restricted write | Ledger and log | `research-lead` (write); all (read) |

### 10.2 Rules
- **Check the toolbox first.** At the start of a session `research-lead` lists which tools are
  actually connected and records it as an `E-###` entry. A missing tool is reported as
  `UNAVAILABLE`; agents never substitute silently or fake the result.
- **If a required tool is missing, the evidence ceiling drops.** No PDF reader or `read_paper`
  means no L1 or higher; no repo access means no L2. Say so in the idea card.
- **Search results are leads, not evidence.** Semantic Scholar TLDRs, abstracts, Papers With
  Code leaderboard badges, and OpenAlex citation counts never count as `[EVIDENCE]` for a
  method's quality. Citation counts show attention, not correctness.
- **Existence check (every cited paper):** confirm in OpenAlex or Semantic Scholar that the
  paper is real, and that authors, title, venue, and year match what the agent claims.
- **DOI check (3 steps):** (1) resolve `https://doi.org/<DOI>`; (2) confirm the landing page
  title, authors, and year match the claim; (3) confirm it is the paper itself, not an erratum,
  correction notice, or a different book chapter. Mismatch means the citation is dropped and
  the agent that supplied it is flagged in the ledger.
- **Citation-context check:** for each shortlisted paper, look at several citing papers
  (Semantic Scholar / OpenAlex). Record whether they supported, contradicted, or merely listed
  it. A paper nobody reproduced stays at most L2.
- **Preprint vs published:** record whether the paper is a preprint or peer-reviewed. Preprint
  claims get an extra `[HYPOTHESIS]` margin until cross-checked.
- **Tool failures:** if a tool errors or returns nothing, retry with a different query once,
  then record `UNKNOWN`. Never fill the gap from memory.
- **Sandbox limits:** Bash/Python only on `/tmp/scratch/` copies. The only repo commands are
  the baseline in section 1. No network installs of unreviewed code into the repo environment.
- **Search discipline:** 1-6 word queries; each query meaningfully different from the last; log
  the queries that found each accepted idea so the search is reproducible.
