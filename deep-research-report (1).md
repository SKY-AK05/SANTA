# Santa 2026 Arithmetic Optimization: Research & Implementation Plan

## Current engine overview and gaps  
The existing engine (v6.4) implements many stages (NAF/Horner/Bos–Coster chains, beam search, meet-in-middle, backward search, shared-basis, arithmetic grammar, target-cone, MILP, local search, simulated annealing, scaffold discovery) to build each target value. It validates with a VM (48 registers, integer operations +/–/*/exact-div) and keeps a champion solution. Its major limitation is that it treats targets mostly independently. We need a systematic way to **build a shared arithmetic DAG** that serves many targets. The new plan retains the current engine as baseline, and adds one or more multi-target syntheses. 

From the competition rules: each puzzle has 48 registers (indexed 0–47) and allows +, –, *, exact ÷, all values positive, intermediate ≤ value_limit (≤10^18), and each instruction cost = 1. Starting values occupy the first registers, others empty. The score is total instructions. 

## 1. Multi-Target Shared DAG Synthesis  
**Idea:** Instead of solving each target separately, build one arithmetic DAG whose nodes compute intermediate values shared by many targets. This is akin to the **vector addition chain** problem.  

- **Vector addition chains:** Treat each target as a vector coordinate. The *vac* tool solves “shortest vector addition chains” where each step adds two previously built vectors. In vac’s example, targets (3,1), (1,3), (4,4) share a chain of length 6, reusing subexpressions. This proves that combining targets reduces work.  

- **Olivos duality (lower bound):** For a single target with nonzero digits \(a_1,\dots,a_r\), minimal chain length \(L = \ell(a_1,\dots,a_r) + r - 1\). Here \(\ell(\cdot)\) is the length of a minimal *scalar* addition chain containing those values. This means any algorithm must do at least \(\ell(\text{values}) + r - 1\) additions to build that one target’s digits. For multiple targets, each target’s ancestors form a valid chain on their own, so the same bound applies per target.  

- **Lower bounds for pruning:** Vac computes several provable bounds for multi-target chains:  
  - *Distinct-target bound:* One addition yields one new value, so at least \(\text{(non-unit targets)}\) additions are needed.  
  - *Sum bound:* If \(S(v)\) = sum of coordinates, \(S\) starts at the number of targets and grows additively, so \(L \ge \ell(S(\text{target}))\) using a scalar sum chain.  
  - *Projection bound:* Project onto each coordinate; each target coordinate \(t_i\) must appear, so \(L \ge \max_i \ell(t_i)\).  
  - *Support bound:* A target with \(r\) nonzero coords requires at least \(r-1\) additions because each addition can introduce at most one nonzero coordinate.  
  - *Olivos (ℓ + r – 1):* As above, \(L \ge \ell(a_1,\dots,a_r)+r-1\).  

These bounds can be adapted to Santa’s setting to prune search branches that cannot beat the current best solution. For example, if building all targets requires at least the max scalar-chain length plus total non-zeros minus one per target, we can stop any construction that would be too long. 

- **Search method:** Use a *best-first/beam-search* over partial DAGs (sets of built values).  At each step, maintain a *candidate pool* of intermediate values (initially the starting registers), and iteratively “expand” by combining two values with one of {+,–,*,/}. Each new value \(v\) gets a *score* based on global utility: how many targets it can help reach, its construction cost, register pressure, and recompute penalty.  Then keep a beam of best candidates (for diversity, use multiple beams or random restarts). Use a **transposition table** keyed by sets of computed values (order-independent) to avoid re-exploring the same DAG content. For example, vac uses a 128-bit hash of the set of chain elements to detect duplicates. 

**Pseudocode (sketch):**  
```python
function MultiTargetSynthesis(targets, start_values):
    let beam = [{values: set(start_values), cost:0}]
    best_solution = current_baseline
    best_cost = sum_of_baseline_cost
    while search_budget_not_exceeded:
        new_beam = []
        for state in beam:
            (Values, cost) = state
            for (x,y) in pairs(Values):
                for op in {+, -, *, /}:
                    z = apply_op(x,y,op)
                    if valid(z) and z not in Values:
                        new_values = Values ∪ {z}
                        if new_values in transposition_table: continue
                        new_cost = cost + 1  # one more instruction
                        score = evaluate_score(z, targets, new_cost)
                        new_state = {values:new_values, cost:new_cost, score:score}
                        new_beam.append(new_state)
                        add to transposition_table(new_values)
                        if covers_all_targets(new_values):
                            if new_cost < best_cost:
                                best_cost = new_cost
                                best_solution = build_program_from(new_values)
        beam = select_top_k(new_beam, key=lambda s: s.score)
    return best_solution
```
This search explores constructing intermediate values.  The function `evaluate_score(z, targets, cost)` implements a heuristic: high if `z` helps many targets at low cost. (We detail scoring below.)  

This algorithm must respect Santa’s VM constraints: only allow `z = x+y, x-y (if x>y)`, `x*y` (if result ≤ value_limit), `x/y` if exact.  We also track registers: each new value occupies a register, and we never exceed 48 live values simultaneously.  

- **Example:** If targets are {105,165,225,285}, note 105=15*7,165=15*11,225=15*15,285=15*19.  We could first build 15 (say by chain), then multiply by 7, 11, 15, 19. By sharing “15” in a DAG, we save many operations.  The search should detect “15” as a high-utility intermediate because it appears in all targets.  


## 2. Vector Addition Chain and MCM (Multiple-Constant Multiplication)  
The vector-chain approach mainly addresses addition. For multiplication and exact division, we need extensions:  

- **Multiple-Constant Multiplication (MCM):** In hardware design, MCM solves many constant multiplications with minimal adders.  It finds a directed acyclic graph (adder graph) that computes all constant-products from a single input.  While Santa allows general multiplication, MCM ideas apply when targets share factors. For instance, if targets are {k·a, k·b, k·c}, one might compute intermediate “k” and reuse it. No single reference covers Santa’s model, but the principle is the same: share multiplications by constants.  For example, if gcd(t1,t2)=g, then t1=g·a1, t2=g·a2. We should add node g (if not a start value) and then build a1,a2 before multiplying by g.  

- **Vector-chain with multiplication:** A target can be factorized: if target = u * v, we may compute u and v separately and multiply them. To incorporate that in search, we allow the “*” operation.  One could view multiplication as making a “vector product”: if value u and v are constructed, they immediately produce uv for all targets that have that product.  The algorithm above naturally does this: in each expansion, it tries “*” and “/” along with “+” and “-”.  

- **Heuristic ordering (Bos–Coster, window):** For pure addition chains, heuristics like *Bos–Coster* and *windowing* speed up finding short chains (they choose largest terms first). Similar ideas could apply: e.g. prefer subtracting big numbers (to do x-y) or combining large with small. In practice, vac uses random restarts with greedy selection rather than fixed heuristics, which suggests we can rely on randomized/beam search too.  

- **Code / Libraries:** We can leverage the open-source **vac** tool for addition chains. It provides functions `vac.lower_bound(vectors)` and can find minimal chains. We could integrate its logic (in Python or Rust) as a module. For multi-target Santa with multiplication, no existing tool covers exact division, so we embed similar logic in our code. But vac’s lower bounds (distinct/sum/projection/support) are directly applicable.  


## 3. Target Relationship Mining and Clustering  
Before synthesis, analyze targets to guide search and break the puzzle into clusters of related targets:  

- **Construct a target graph:** Create a graph with each target as a node. Connect targets by edges if they share a simple arithmetic relation:  
  - **Differences:** If \(t_i - t_j = d\) is small or equals one of the targets (or a starting value), connect them.  
  - **Ratios:** If \(t_i\mod t_j = 0\) or \(t_j\mod t_i=0\), i.e.\ one divides the other, connect.  
  - **GCD/Factors:** If \(\gcd(t_i,t_j) > 1\) (and not trivial), connect.  
  - **Linear combos:** If \(t_i + t_j\) equals some \(t_k\) (or a known intermediate), note it.  

- **Cluster targets:** Run a graph clustering (connected components or community detection) on this graph. Each connected component likely shares intermediates. Solve each cluster jointly using the above DAG search, then merge results. This avoids wasting effort trying to share between unrelated targets.  

- **Example:** If targets include {210,330,462}, note each is a multiple of 6 (210=6×35,330=6×55,462=6×77). The GCD edges would cluster them. The engine could first compute 6, then compute 35,55,77 (possibly with addition chains), and multiply. A heuristic: compute all pairwise gcds and differences up to a threshold and group accordingly. (This step is heuristic and needs tuning; we did not find a direct citation, but it is a practical graph-based approach.)  

## 4. Lower-Bound Pruning and Search Control  
Implement **admissible lower bounds** to prune expansions early:  

- **Remaining target growth:** Given a partial DAG, estimate the minimum remaining operations. For each unfinished target, compute the difference between the target and the nearest reachable value (via ℓ and nonzero count bounds). For example, use Olivos’ bound: if a target has nonzeros \(a_1,...,a_r\) and we have built a subset of those, \(L_{\min} ≥ ℓ(\text{remaining values}) + r-1\).  
- **Global lower bound:** A simple sum of the per-target ℓ + (nnz-1) bounds provides a lower bound on total additions. If (current cost + bound) ≥ best_cost, prune that branch.  
- **Transposition Table (TT):** As in vac, store explored states. We use a large hash table (size \(2^N\) with \(N\) around 20–30) keyed by the unordered set of built values. This avoids revisiting equivalent DAGs in different orders.  

- **Search strategies:** Use *beam search* with width \(W\) (e.g. 10–100) and *depth-limited or cost-limited search*. Also use *randomized restarts* or *anytime mode*: periodically restart the beam search from scratch with different random seeds or heuristics to avoid local traps. (Vac’s CLI supports `--restarts` for randomized greedy restarts.)  

## 5. Register-Aware DAG Scheduling  
Having a compact DAG (few operations) is not enough; we must ensure it executes under 48 registers without costly spills.  

- **Sethi–Ullman ordering:** For each arithmetic tree or DAG of a target, compute Sethi–Ullman numbers: for a node with left/right subtrees needing \(L\) and \(R\) registers, if \(L \neq R\), assign \(\max(L,R)\), else assign \(L+1\). Then schedule the subtree requiring more registers first. This heuristic minimizes the peak register use in *tree* evaluation. We can extend it to each DAG component.  

- **Greedy list scheduling:** Perform a topological sort and schedule ready operations, always selecting the node that introduces the least register pressure (fewest new live values) or yields a needed target. At each step, simulate liveness of values. Use a heuristic cost: e.g., if evaluating X first frees up its result quickly, do it.  

- **Cost evaluation:** Instead of focusing only on DAG size, count *execution instructions* by scheduling the DAG on 48 registers. A DAG of 120 nodes might take 160 instructions if values must be recomputed due to limited registers; another DAG of 130 nodes might take only 130 instructions. We compare these schedules and pick the lower actual instruction count. In practice, for each candidate solution, we can simulate execution: repeatedly pick a node whose dependencies are in registers (or can be recomputed cheaply), execute it, tracking register usage, and spill (recompute) when over 48. The total instructions (ops plus any recomputations) is the true cost.  

- **Register cost term:** In our value scoring, include a term for register pressure \(R(v)\) (e.g.\ number of live intermediates) and a recompute penalty \(P(v)\) for values likely to be spilled.  A possible composite cost for candidate intermediate \(v\) is:  
  \[
    \text{score}(v) = \alpha\,C(v) + \beta\,R(v) + \gamma\,P(v) - \delta\,S(v),
  \]
  where \(C(v)\) is the cost (steps) to compute \(v\), \(R(v)\) its register impact, \(P(v)\) a penalty if it is far from targets requiring recompute, and \(S(v)\) the expected savings (how many targets it helps).  Tune \(\alpha,\beta,\gamma,\delta\) empirically.  

## 6. Local DAG Rewrites and Arithmetic Identities  
After generating a candidate DAG, apply algebraic optimizations to shorten it:  

- **Common subexpression merging:** Merge identical intermediate nodes in the DAG so they compute once. E.g. if two targets independently compute (x+y) but we see it twice, unify them. (Our shared-DAG search already does this inherently.)  

- **Factoring/distributivity:** Identify patterns like `a*b + a*c = a*(b+c)`. In Santa’s model, distributivity is not automatic, but we can pattern-match post-synthesis. For example, if we have computed `p=a*b` and `q=a*c` in two branches, we could instead compute `d=b+c` then `a*d`, saving one operation. Implement a pass over the DAG to find small subgraphs that match \(a\cdot b\) and \(a\cdot c\) or \(x+y\) and \(x-y\) patterns and rewrite them. (This is advanced and optional, but could prune redundant adds.)  

- **Addition-subtraction chains:** Allow subtraction akin to addition chain heuristics. The presence of subtraction means we can build signed chains of constants. For example, to build a target \(N\), sometimes using \(+3, -1\) beats pure addition. Algorithmically, one can adapt continued-fraction or windowing methods to allow negative terms (there is literature on minimal addition-subtraction chains). For multiple targets, one could allow constructing values via \(v = a - b\) if \(a>b\). Use it in search: at each step also try `x-y` (with constraint). The literature confirms subtraction often shortens chains (Wikipedia confirms chain with negatives), though no simple off-the-shelf code covers multi-target.  

## 7. Beam Search, Diversity, and Restarts  
Adopt a structured beam search with diversity management:  

- **Beam width:** Keep a fixed number of best partial solutions (DAGs) at each depth, based on our score.  
- **Diversity:** To avoid beam lock-in, include a diversity heuristic. For example, maintain multiple beams with different random seeds or shuffle orders. Vac uses `--restarts 16` to do randomized runs. We can similarly run the beam search multiple times with different tie-breakers or random priorities.  
- **Anytime mode:** Run for a fixed time or until no improvement. The beam search is anytime: after any time, it has a best solution.  
- **Transposition table:** As noted, use a hash table to discard duplicate DAG states. Vac’s implementation uses a 128-bit hash (two 64-bit parts) that is order-independent. We can do the same for sets of values or whole DAG state.  

## 8. Scoring and Cost Model  
We need concrete formulas for cost and score:  

- **Instruction cost:** Each instruction (Add/Sub/Mul/Div) counts as 1. The objective is to minimize *total* instructions. After finding a DAG, simulate its execution to get true instruction count.  
- **Composite score:** For guiding search, we use a heuristic score combining:  
  - **Construction cost** \(C(v)\): steps used to create value \(v\).  
  - **Register pressure** \(R(v)\): e.g. how many values remain live after building \(v\).  
  - **Recompute penalty** \(P(v)\): estimated extra cost if `v` or its dependencies must be recomputed due to register spills.  
  - **Utility/Savings** \(S(v)\): how many targets will use \(v\). Could be number of targets reachable from \(v\) or sum of required steps saved.  

  One form is: \(\text{score}(v) = \alpha C(v) + \beta R(v) + \gamma P(v) - \delta S(v)\).  For example, set \(\delta\) large so values covering many targets are preferred, and \(\alpha\) small for easy computation. Tune via small experiments.  

- **Lower bound heuristic:** For partial solutions, maintain a lower bound \(L_{\min}\) on remaining cost (sum of ℓ+r-1 for unfinished targets). Only continue expanding a partial DAG if `current_cost + L_min < best_cost`.  

## 9. Integration and Experiments  
We must integrate the new methods carefully and test them incrementally:  

1. **Baseline analysis:** Run the existing engine on puzzles to identify hard cases. Focus on puzzles where independent targets had no sharing, as these likely benefit most from multi-target search (e.g. "independent" family).  

2. **Separate module:** Implement the multi-target DAG synthesizer as a new module (e.g. Stage 0.6). It should operate in parallel or fallback to Stage 0 methods. Do not remove existing solvers yet.  

3. **Cluster-first approach:** For each puzzle, use the target relationship graph to identify clusters. Then run the new synth on each cluster separately. Merge results (just union their programs).  

4. **Benchmarking:** Compare the new module against baseline on the same puzzles. Record metrics: total instructions, puzzles improved, puzzles worsened, runtime. Use practice set families to see where it helps (e.g. “shared” or “multiplicative” families).  

5. **A–B testing:** Use the established ablation framework (A–E) to test increments: e.g. (A) baseline, (B) +multi-target add, (C) +mult/sub, (D) +scheduler, etc.  

6. **Resource budgeting:** The multi-target search is computationally heavy. Limit its time (e.g. few seconds per puzzle) and beam width. Since we have 1000 puzzles, focus on puzzles where baseline is high-cost. Possibly run overnight and use results next day.  

7. **Safety checks:** Every candidate program must pass the exact VM verifier (positive ints, exact divisions, ≤value_limit). Reuse existing VM validation. Always keep a fallback to the old solution if the new one fails or is worse.  

8. **Deployment:** Only integrate a new method if it shows consistent net improvement (more puzzles helped than hurt). Maintain existing pipelines and metrics (targets covered, instruction count) for direct comparison.  

## 10. Prioritized Experiments and Risks  
- **Priority 1: Multi-Target Shared DAG Synthesizer.** Build and test the above algorithm. Start with addition-only version (like vac) on small clusters to verify correctness and benefit.  
- **Priority 2: Lower-Bound Pruning.** Implement and verify Olivos and others (using vac’s proofs). This is crucial to cut search.  
- **Priority 3: Register-Aware Scheduling.** Write a scheduler that simulates VM execution and counts actual instruction cost. Compare alternative DAGs not just by node count. Use Sethi–Ullman ordering as a heuristic within it.  
- **Priority 4: Target Graph Clustering.** Code the cluster detection; test if it breaks tasks usefully. Check no regression on puzzles with genuinely independent targets.  
- **Priority 5: Diversity and Restarts.** Implement random restarts or beam diversity (based on vac’s design) if search stalls.  
- **Priority 6: Local Rewrites (optional).** Explore algebraic patterns (especially using multiplication/distribution) for a small set of cases.  

*Risks:* Multi-target search may be very slow on large puzzles. Mitigate by tight pruning and timeouts. Lower bounds must be *provable* (no aggressive heuristics that might drop optimal solutions). Combining heuristics incorrectly could hurt easy puzzles; always fall back to baseline for any loss. The plan is staged and modular to isolate issues.  

## 11. Actionable Pseudocode and Formulas  

- **Vector ℓ+r-1 bound:** For a target with digits \(a_i\):  
  \[
    L_{\min} = \ell(\{a_1,\dots,a_r\}) + (r-1),
  \]  
  where \(\ell(S)\) is the minimal length of an addition chain containing all elements of \(S\). We approximate \(\ell\) by \(\max_i \ell(a_i)\) or use a small table of precomputed scalar chains. This gives a per-target lower bound.  

- **Sethi–Ullman node weight:** For a node with left subtree needing \(L\) regs and right \(R\):  
  \[
    \text{weight} = 
    \begin{cases}
      \max(L,R), & L\neq R,\\
      L+1,       & L=R. 
    \end{cases}
  \]  
  Evaluate subtree with larger weight first.  

- **Heuristic score example:** Let \(u\) be a candidate intermediate, covering \(k\) yet-uncovered targets, with build-cost \(c\) and max-live \(r\). Then a possible score:  
  \(\text{score}(u) = k^2 - \lambda(c + r)\) for some \(\lambda>0\). (This favors covering many targets, penalizes high cost/reg use.)  

- **Target clustering pseudocode:**  
  ```python
  G = Graph()
  for each target t: G.add_node(t)
  for each pair (t1,t2):
      if gcd(t1,t2)>1: G.add_edge(t1,t2)
      if abs(t1-t2) in {some small set or already target}: G.add_edge(t1,t2)
      if (t1 % t2 == 0 or t2 % t1 == 0): G.add_edge(t1,t2)
  clusters = connected_components(G)
  for each cluster: solve as subproblem
  ```  

This completes the detailed plan. The core is to **find and implement concrete multi-target algorithms and integrate them carefully**. Key references are the “vac” vector addition chain work (for shared-chain concepts and bounds) and compiler scheduling theory (for register-cost heuristics). We will validate each step experimentally against the baseline.  

**Sources:** Santa 2026 rules; vector addition chain research and code; Sethi–Ullman scheduling. All algorithms are adapted to Santa’s 48-register VM.