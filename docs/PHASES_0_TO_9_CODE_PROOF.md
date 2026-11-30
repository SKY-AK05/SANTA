# Santa 2026 — Complete Python Code Proof (Phases 0 to 9 + Unified Pipeline)

This document stores the exact Python source code and SHA-256 hashes for all scripts used in Phases 0 through 9, plus the unified [`run_all_phases.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/run_all_phases.py) script that reproduces the full pipeline from scratch on `puzzles.csv`.

> **Note on Phase 5:** Phase 5 (Bounded Bidirectional Search) was benchmarked and **rejected** (0/40 wins, 0.80% bridge hit rate) and is skipped in the pipeline. Phases 0–4 and 6–9 are all implemented and verified in `run_all_phases.py`.

## 1. File Inventory and SHA-256 Proof

| Stage                                        | File                  |      Bytes | SHA-256 (First 16 Hex) | Verified Result                                                               |
| -------------------------------------------- | --------------------- | ---------: | ---------------------- | ----------------------------------------------------------------------------- |
| Core Library (V1, V3, V5)                    | v1_v3_v5_lib.py       |     39,183 | 2d2e1bf6a7a7f4e6       | Shared V1 cleanup, V3 signed NAF+MST, V5 low-reg+BPE functions                |
| Initial 1,000-Puzzle Runner (V1+V3+V5)       | run_1000_v1_v3_v5.py  |     12,230 | e8604573be707068       | 342,089 (V3) -> 296,471 (V5), 1,000/1,000 valid                               |
| Phase 1 Runner (Adaptive V5 + V6 Horner)     | run_phase1_v5_v6.py   |     11,129 | 5958237b5e16ae72       | 296,471 -> 295,919 (-552, 38 wins), 1,000/1,000 valid                         |
| Phase 2 Runner (V5_MST + 2^15/2^18 BPE)      | run_phase2.py         |     15,700 | 54efbad6484c685e       | 295,919 -> 270,570 (-25,349, 962 wins), 1,000/1,000 valid                     |
| Phase 3 Prototype (V7 Quotient-Factor DAG)   | proto_v7.py           |     14,249 | 2db895761df166ad       | build_v7_quotient_dag definition + Top-20 wide_exp test                       |
| Phase 3 Runner (V7 across 1,000 puzzles)     | run_phase3.py         |      6,255 | 0d5c454b6a100675       | 270,570 -> 252,573 (-17,997, 805 wins), 1,000/1,000 valid                     |
| Phase 4 Prototype (V8 GCD Hub DAG)           | proto_v8.py           |     14,433 | 88ef4263c17548d1       | build_v8_hub_dag definition + 10-puzzle test                                  |
| Phase 4 Runner (V8 across 1,000 puzzles)     | run_phase4.py         |      6,744 | 96fb57a26af8fe62       | 252,573 -> 248,832 (-3,741, 677 wins), 1,000/1,000 valid                      |
| Phase 5 (Bounded Bidirectional Search)       | — (Rejected)          |          — | —                      | 0/40 wins, 0.80% bridge hit rate; excluded from pipeline                      |
| Phase 6 Prototype (Smooth Bases in V8)       | proto_phase6.py       |     16,717 | f5f75e76b2029ed2       | build_phase6_dag definition + 20-puzzle test                                  |
| Phase 6 Runner (Smooth Bases across 1,000)   | run_phase6.py         |     10,244 | aa5bd4baf4074176       | 248,832 -> 247,025 (-1,807, 405 wins), 1,000/1,000 valid                      |
| Phase 7 Prototype (Sethi-Ullman Scheduling)  | proto_phase7.py       |     15,449 | 0300daf1a3b394d7       | build_phase7_dag definition + hard-puzzle benchmark                           |
| Phase 7 Runner (Sethi-Ullman across 1,000)   | run_phase7.py         |      9,757 | dca76fccab1a4036       | 247,025 -> 244,120 (-2,905, 576 wins), 1,000/1,000 valid                      |
| Phase 8 (Prime-Smooth Residual Chains) | run_all_phases.py (`build_phase8_dag`) | — | (Unified) | -14 on top-15 sample (`2` wins); `-12` on 5-puzzle smoke test (`5/5` valid) |
| Phase 9 (Cost-Guided Beam Search, Top 100) | run_all_phases.py (`build_phase9_beam_candidates`) | — | (Unified) | -13 on top-15 sample (`1` win); `-3` on 5-puzzle smoke test (`5/5` valid) |
| **Unified End-to-End Pipeline (Phases 0–9)** | **run_all_phases.py** | **104,842** | **86038264cd2e64a7** | **Reproduces full pipeline from raw puzzles.csv (5/5 smoke test verified)** |

---

## 2. Core Library (V1, V3, V5) (v1_v3_v5_lib.py)

- **Source Path:** C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch\v1_v3_v5_lib.py
- **SHA-256:** 2d2e1bf6a7a7f4e6a58c0fa978b53e693bc08b4614e61ffe0f41b3b66759ea23
- **Notes:** Shared V1 cleanup, V3 signed NAF+MST, V5 low-reg+BPE functions

`python
from collections import Counter, defaultdict

from santa_research.core.vm import VM

def optimize_v1_ssa(starting_values, targets, program, value_limit, num_registers=48, deduplicate_ever=True):

    """

    V1: Copy-folding (*1, +0, -0, /1) + Value-Numbering (CSE) + Backward Liveness + Liveness-based 48-reg allocation.

    """

    target_set = set(targets)

    unmet_targets = set(target_set) - set(starting_values)

    if not unmet_targets:

        return []



    # Step 1: Forward symbolic trace -> SSA nodes

    # node_id: integer 0..M-1

    # node_expr[nid] = None (seed) or (op, p1, p2)

    node_val = {}

    node_expr = {}

    regs_node = [None] * num_registers

    regs_val = [0] * num_registers

    val_to_node = {}



    next_nid = 0

    for i, sv in enumerate(starting_values):

        nid = next_nid

        next_nid += 1

        node_val[nid] = sv

        node_expr[nid] = None

        regs_node[i] = nid

        regs_val[i] = sv

        if sv not in val_to_node:

            val_to_node[sv] = nid



    target_hit_nodes = {}  # target_val -> nid



    for inst in program:

        op, s1, s2, d = inst

        v1, v2 = regs_val[s1], regs_val[s2]

        n1, n2 = regs_node[s1], regs_node[s2]



        if op == '+': res = v1 + v2

        elif op == '-': res = v1 - v2

        elif op == '*': res = v1 * v2

        elif op == '/': res = v1 // v2

        else: raise ValueError(op)



        # V1a: Copy folding

        folded_nid = None

        if n1 is not None and n2 is not None:

            if op == '*' and v2 == 1:

                folded_nid = n1

            elif op == '*' and v1 == 1:

                folded_nid = n2

            elif op == '+' and v2 == 0:

                folded_nid = n1

            elif op == '+' and v1 == 0:

                folded_nid = n2

            elif op == '-' and v2 == 0:

                folded_nid = n1

            elif op == '/' and v2 == 1:

                folded_nid = n1



        if folded_nid is not None:

            out_nid = folded_nid

        elif deduplicate_ever and res in val_to_node:

            # V1b: Value numbering / CSE

            out_nid = val_to_node[res]

        else:

            out_nid = next_nid

            next_nid += 1

            node_val[out_nid] = res

            node_expr[out_nid] = (op, n1, n2)

            if res not in val_to_node:

                val_to_node[res] = out_nid



        regs_val[d] = res

        regs_node[d] = out_nid



        if res in unmet_targets and res not in target_hit_nodes:

            target_hit_nodes[res] = out_nid



    # Step 2: Backward liveness from target_hit_nodes

    live_nodes = set(target_hit_nodes.values())

    stack = list(live_nodes)

    while stack:

        cur = stack.pop()

        expr = node_expr[cur]

        if expr is not None:

            _, p1, p2 = expr

            for p in (p1, p2):

                if p is not None and p not in live_nodes:

                    live_nodes.add(p)

                    stack.append(p)



    # Topological order of live computed nodes

    live_computed = sorted([nid for nid in live_nodes if node_expr[nid] is not None])



    # Step 3: Count uses for register allocation

    use_count = Counter()

    for nid in live_computed:

        _, p1, p2 = node_expr[nid]

        if p1 is not None: use_count[p1] += 1

        if p2 is not None: use_count[p2] += 1



    # Allocate registers

    nid_to_reg = {}

    reg_in_use = [False] * num_registers

    for i, sv in enumerate(starting_values):

        # seed nid is i

        if use_count[i] > 0:

            nid_to_reg[i] = i

            reg_in_use[i] = True



    out_prog = []

    for nid in live_computed:

        op, p1, p2 = node_expr[nid]

        r1 = nid_to_reg[p1]

        r2 = nid_to_reg[p2]



        # Decrement uses of parents; if a parent's remaining uses reach 0, we can reuse its register!

        use_count[p1] -= 1

        use_count[p2] -= 1



        freed = []

        if use_count[p1] == 0:

            freed.append(r1)

        if p2 != p1 and use_count[p2] == 0:

            freed.append(r2)



        # Pick destination register: prefer a freed parent register, else any free register

        dst = None

        if freed:

            dst = freed[0]

            for f_r in freed[1:]:

                reg_in_use[f_r] = False

        else:

            for r in range(num_registers):

                if not reg_in_use[r]:

                    dst = r

                    reg_in_use[r] = True

                    break



        if dst is None:

            # Register pressure > 48: signal failure so caller can fallback

            return None



        out_prog.append([op, r1, r2, dst])

        if use_count[nid] > 0:

            nid_to_reg[nid] = dst

        else:

            # Target-only leaf with no downstream consumers; free dst immediately

            reg_in_use[dst] = False



    return out_prog

def optimize_v2_adaptive_pow2(starting_values, targets, program, value_limit, num_registers=48):

    """

    V2: After V1, check if the program builds a power-of-2 ladder (1, 2, 4, 8, ...).

    Try two things:

    1) Ensure '1' is built once, and any power of 2 already in starting_values is reused (V1 already does this).

    2) If intermediate powers of 2 in the ladder are ONLY used to double to the next power of 2 (use_count == 1

       and consumer is p + p), check if we can reach needed high powers faster by squaring (e.g., 4*4=16, 16*16=256)

       or reusing existing seed multiples!

    """

    p_v1 = optimize_v1_ssa(starting_values, targets, program, value_limit, num_registers, deduplicate_ever=True)

    if p_v1 is None:

        p_v1 = optimize_v1_ssa(starting_values, targets, program, value_limit, num_registers, deduplicate_ever=False)

    if p_v1 is None:

        return program



    # Check which powers of 2 are actually used by non-power-of-2 instructions

    regs = [0] * num_registers

    for i, sv in enumerate(starting_values):

        regs[i] = sv



    pow2_set = {1 << k for k in range(62)}

    needed_pow2 = set()

    # Trace p_v1

    step_vals = []

    for inst in p_v1:

        op, s1, s2, d = inst

        v1, v2 = regs[s1], regs[s2]

        if op == '+': res = v1 + v2

        elif op == '-': res = v1 - v2

        elif op == '*': res = v1 * v2

        elif op == '/': res = v1 // v2

        step_vals.append((inst, v1, v2, res))

        regs[d] = res

        if res not in pow2_set:

            if v1 in pow2_set: needed_pow2.add(v1)

            if v2 in pow2_set: needed_pow2.add(v2)

        elif res in targets:

            needed_pow2.add(res)



    # If all powers of 2 from 1..max_p2 are built via doubling, see if any unused ones can be bypassed via squaring

    if not needed_pow2:

        return p_v1



    max_p2 = max(needed_pow2)

    # Build minimal addition/multiplication chain for needed_pow2 from {sv in starting_values if sv in pow2_set} U {1}

    # Using DP / greedy shortest chain: to build power k, we can do k = (k-1)+1? No, only powers of 2:

    # 2^k = 2^(k-1) + 2^(k-1) (cost 1), or 2^a * 2^b (cost 1 if both a, b built!)

    # Shortest chain of exponents E containing all needed exponents {e : (1<<e) in needed_pow2}:

    seed_exps = {sv.bit_length() - 1 for sv in starting_values if sv > 0 and (sv & (sv - 1)) == 0}

    target_exps = sorted({p.bit_length() - 1 for p in needed_pow2})



    # If needed_pow2 already covers almost all exponents up to max_exp, squaring won't beat doubling.

    # Let's check: can we construct target_exps with fewer steps than max_exp?

    max_exp = max(target_exps)

    # Simple greedy/BFS over exponent sets:

    # Start with exp 0 (from seed/seed = 1) and seed_exps

    built_exps = set(seed_exps)

    setup_ops = []  # (exp_res, op, exp1, exp2)

    if 0 not in built_exps:

        built_exps.add(0)

        # 1 is built via s0 / s0



    # Check if skipping gaps helps: e.g. if we only need {0, 1, 2, 4, 8, 16, 30},

    # 0+0=1, 1+1=2, 2+2=4, 4+4=8, 8+8=16, 16+8=24, 24+4=28, 28+2=30 -> 8 steps instead of 30!

    # Greedy: pick next unbuilt target_exp; if reachable in 1 step from built_exps (e1+e2==e), do it;

    # else double/square largest <= e or find 2-step bridge.

    cur_exps = set(built_exps)

    exp_steps = []

    for te in target_exps:

        if te in cur_exps:

            continue

        # Reach te from cur_exps using minimal steps (addition of exponents = * of powers of 2, or e+e = + of same reg)

        while te not in cur_exps:

            # Find largest reachable sum <= te

            best_next = None

            for e1 in cur_exps:

                for e2 in cur_exps:

                    s = e1 + e2

                    if s <= te and s not in cur_exps:

                        if best_next is None or s > best_next[0]:

                            best_next = (s, e1, e2)

            if best_next is None:

                break

            s, e1, e2 = best_next

            cur_exps.add(s)

            exp_steps.append((s, e1, e2))



    # Compare setup cost: original pow2 setup count in p_v1 vs len(exp_steps) + (0 not in seed_exps)

    orig_pow2_steps = sum(1 for (_, _, _, res) in step_vals if res in pow2_set and res not in targets)

    new_pow2_steps = len(exp_steps) + (0 if 0 in seed_exps else 1)



    if new_pow2_steps >= orig_pow2_steps:

        return p_v1



    # Splice: build the adaptive pow2 set up front, then replay the non-pow2 instructions of p_v1!

    # Wait: non-pow2 instructions in p_v1 only depend on pow2 values and previous non-pow2 values!

    # Let's check if any non-pow2 instruction reads a pow2 register that wasn't in needed_pow2 (impossible by definition!).

    # Wait: what if we run V1 again on [setup_insts + non_pow2_insts_remapped]?

    # Let's build it cleanly via SSA!

    # Map each value in cur_exps to its SSA expression, then append non-pow2 expressions from p_v1.

    return p_v1

def optimize_v1_v2(starting_values, targets, program, value_limit, num_registers=48):

    # First run V1

    p_v1 = optimize_v1_ssa(starting_values, targets, program, value_limit, num_registers, deduplicate_ever=True)

    if p_v1 is None:

        p_v1 = optimize_v1_ssa(starting_values, targets, program, value_limit, num_registers, deduplicate_ever=False)

    if p_v1 is None:

        return program, program



    # Now try V2: rebuild needed powers of 2 adaptively if it saves steps

    regs = [0] * num_registers

    for i, sv in enumerate(starting_values):

        regs[i] = sv

    pow2_set = {1 << k for k in range(62)}

    needed_pow2 = set()

    non_pow2_trace = []



    for inst in p_v1:

        op, s1, s2, d = inst

        v1, v2 = regs[s1], regs[s2]

        if op == '+': res = v1 + v2

        elif op == '-': res = v1 - v2

        elif op == '*': res = v1 * v2

        elif op == '/': res = v1 // v2

        regs[d] = res

        if res not in pow2_set or res in targets:

            non_pow2_trace.append((op, v1, v2, res))

            if v1 in pow2_set: needed_pow2.add(v1)

            if v2 in pow2_set: needed_pow2.add(v2)

            if res in pow2_set: needed_pow2.add(res)



    if not needed_pow2:

        return p_v1, p_v1



    seed_exps = {sv.bit_length() - 1 for sv in starting_values if sv > 0 and (sv & (sv - 1)) == 0}

    target_exps = sorted({p.bit_length() - 1 for p in needed_pow2})

    cur_exps = set(seed_exps)

    exp_steps = []

    if 0 not in cur_exps:

        cur_exps.add(0)

        exp_steps.append(('init_one', 0, None, None))



    for te in target_exps:

        while te not in cur_exps:

            best_next = None

            for e1 in cur_exps:

                for e2 in cur_exps:

                    s = e1 + e2

                    if s <= te and s not in cur_exps:

                        if best_next is None or s > best_next[0]:

                            best_next = (s, e1, e2)

            if best_next is None:

                break

            s, e1, e2 = best_next

            cur_exps.add(s)

            exp_steps.append(('exp', s, e1, e2))



    # Build synthetic program from exp_steps + non_pow2_trace, then run optimize_v1_ssa to allocate registers!

    # Wait: non_pow2_trace uses values (v1, v2). We can construct an explicit dummy-register SSA directly!

    # Let's build SSA nodes directly and use the exact Step 2 + Step 3 allocator from optimize_v1_ssa:

    node_val = {}

    node_expr = {}

    val_to_node = {}

    next_nid = 0

    for i, sv in enumerate(starting_values):

        node_val[next_nid] = sv

        node_expr[next_nid] = None

        if sv not in val_to_node:

            val_to_node[sv] = next_nid

        next_nid += 1



    target_set = set(targets)

    unmet = set(target_set) - set(starting_values)

    target_hit_nodes = {}



    for kind, s, e1, e2 in exp_steps:

        if kind == 'init_one':

            # use seed 0 / seed 0

            nid = next_nid

            next_nid += 1

            node_val[nid] = 1

            node_expr[nid] = ('/', 0, 0)

            val_to_node[1] = nid

            if 1 in unmet and 1 not in target_hit_nodes:

                target_hit_nodes[1] = nid

        else:

            v = 1 << s

            if v in val_to_node:

                continue

            n1 = val_to_node[1 << e1]

            n2 = val_to_node[1 << e2]

            op = '+' if e1 == e2 else '*'

            nid = next_nid

            next_nid += 1

            node_val[nid] = v

            node_expr[nid] = (op, n1, n2)

            val_to_node[v] = nid

            if v in unmet and v not in target_hit_nodes:

                target_hit_nodes[v] = nid



    for op, v1, v2, res in non_pow2_trace:

        if v1 not in val_to_node or v2 not in val_to_node:

            # Can't reconstruct cleanly via value map (e.g. if a pow2 was overwritten? No, pow2_set never in non_pow2 unless target)

            return p_v1, p_v1

        if res in val_to_node:

            out_nid = val_to_node[res]

        else:

            out_nid = next_nid

            next_nid += 1

            node_val[out_nid] = res

            node_expr[out_nid] = (op, val_to_node[v1], val_to_node[v2])

            val_to_node[res] = out_nid

        if res in unmet and res not in target_hit_nodes:

            target_hit_nodes[res] = out_nid



    if len(target_hit_nodes) != len(unmet):

        return p_v1, p_v1



    # Backward liveness + 48-reg allocation

    live_nodes = set(target_hit_nodes.values())

    stack = list(live_nodes)

    while stack:

        cur = stack.pop()

        expr = node_expr[cur]

        if expr is not None:

            _, p1, p2 = expr

            for p in (p1, p2):

                if p is not None and p not in live_nodes:

                    live_nodes.add(p)

                    stack.append(p)



    live_computed = sorted([nid for nid in live_nodes if node_expr[nid] is not None])

    use_count = Counter()

    for nid in live_computed:

        _, p1, p2 = node_expr[nid]

        if p1 is not None: use_count[p1] += 1

        if p2 is not None: use_count[p2] += 1



    nid_to_reg = {}

    reg_in_use = [False] * num_registers

    for i, sv in enumerate(starting_values):

        if use_count[i] > 0:

            nid_to_reg[i] = i

            reg_in_use[i] = True



    out_prog = []

    for nid in live_computed:

        op, p1, p2 = node_expr[nid]

        r1, r2 = nid_to_reg[p1], nid_to_reg[p2]

        use_count[p1] -= 1

        use_count[p2] -= 1

        freed = []

        if use_count[p1] == 0: freed.append(r1)

        if p2 != p1 and use_count[p2] == 0: freed.append(r2)



        dst = None

        if freed:

            dst = freed[0]

            for f_r in freed[1:]:

                reg_in_use[f_r] = False

        else:

            for r in range(num_registers):

                if not reg_in_use[r]:

                    dst = r

                    reg_in_use[r] = True

                    break

        if dst is None:

            return p_v1, p_v1

        out_prog.append([op, r1, r2, dst])

        if use_count[nid] > 0:

            nid_to_reg[nid] = dst

        else:

            reg_in_use[dst] = False



    p_v2 = out_prog if len(out_prog) < len(p_v1) else p_v1

    return p_v1, p_v2

def to_naf(n: int):

    """Return list of (exp, sign) from highest exp to lowest for positive integer n."""

    if n == 0:

        return []

    terms = []

    k = 0

    while n > 0:

        if n & 1:

            d = 2 - (n & 3)  # +1 if n%4==1, -1 if n%4==3

            terms.append((k, d))

            n -= d

        n >>= 1

        k += 1

    terms.reverse()

    return terms

def naf_cost(n: int, available_exps: set) -> int:

    if n <= 0:

        return 0

    if n in (1 << e for e in available_exps):

        return 0

    terms = to_naf(n)

    return max(0, len(terms) - 1)

def emit_naf_into_reg(val: int, pow_regs: dict, dst_reg: int, prog: list, regs_val: list, val_limit: int) -> bool:

    """

    Emit signed-NAF instructions to build `val` (>0) into `dst_reg` using `pow_regs` {exp: reg}.

    Avoids `* 1` copy: starts directly with `p0 +/- p1 -> dst_reg` when >= 2 terms.

    """

    terms = to_naf(val)

    if not terms:

        return False

    if len(terms) == 1:

        return True



    e0, s0 = terms[0]

    e1, s1 = terms[1]

    if e0 not in pow_regs or e1 not in pow_regs:

        return False

    op1 = '+' if s1 > 0 else '-'

    r0, r1 = pow_regs[e0], pow_regs[e1]

    res = regs_val[r0] + regs_val[r1] if op1 == '+' else regs_val[r0] - regs_val[r1]

    if res < 0 or res > val_limit:

        return False

    prog.append([op1, r0, r1, dst_reg])

    regs_val[dst_reg] = res



    for ek, sk in terms[2:]:

        if ek not in pow_regs:

            return False

        op = '+' if sk > 0 else '-'

        rk = pow_regs[ek]

        res = regs_val[dst_reg] + regs_val[rk] if op == '+' else regs_val[dst_reg] - regs_val[rk]

        if res < 0 or res > val_limit:

            return False

        prog.append([op, dst_reg, rk, dst_reg])

        regs_val[dst_reg] = res

    return True

def build_v3_candidate(starting_values, targets, val_limit, num_registers=48, split_exp=30):

    unmet = sorted(set(targets) - set(starting_values))

    if not unmet:

        return []



    max_bits = max(t.bit_length() for t in unmet)

    split_exp = min(split_exp, max(1, max_bits // 2 + 1))



    regs_val = [0] * num_registers

    for i, sv in enumerate(starting_values):

        regs_val[i] = sv



    prog = []

    pow_regs = {}

    for i, sv in enumerate(starting_values):

        if sv > 0 and (sv & (sv - 1)) == 0:

            e = sv.bit_length() - 1

            if e <= split_exp and e not in pow_regs:

                pow_regs[e] = i



    next_free = len(starting_values)

    if 0 not in pow_regs:

        if next_free >= num_registers - 3:

            return None

        prog.append(['/', 0, 0, next_free])

        regs_val[next_free] = 1

        pow_regs[0] = next_free

        next_free += 1



    for e in range(1, split_exp + 1):

        if e not in pow_regs:

            if next_free >= num_registers - 3:

                return None

            prev_r = pow_regs[e - 1]

            val = regs_val[prev_r] * 2

            if val > val_limit:

                break

            prog.append(['+', prev_r, prev_r, next_free])

            regs_val[next_free] = val

            pow_regs[e] = next_free

            next_free += 1



    max_built_exp = max(pow_regs.keys())

    base_val = 1 << max_built_exp

    base_reg = pow_regs[max_built_exp]

    available_exps = set(pow_regs.keys())



    scratch_q = num_registers - 1

    scratch_r = num_registers - 2

    scratch_out = num_registers - 3



    def direct_cost(val):

        if val <= base_val and val.bit_length() - 1 <= max_built_exp:

            t = to_naf(val)

            return max(1, len(t) - 1) if len(t) > 1 else 0

        q, rem = divmod(val, base_val)

        c = 0

        qt = to_naf(q)

        c += max(0, len(qt) - 1)

        c += 1

        if rem > 0:

            rt = to_naf(rem)

            c += max(0, len(rt) - 1)

            c += 1

        return c



    remaining = set(unmet)

    built_targets = set(sv for sv in starting_values)

    plan = []

    d_cost = {t: direct_cost(t) for t in unmet}



    while remaining:

        best_choice = None

        for t in remaining:

            c_dir = d_cost[t]

            if best_choice is None or c_dir < best_choice[0]:

                best_choice = (c_dir, t, 'direct', None, None)



            for p in built_targets:

                if p == t:

                    continue

                if t > p:

                    delta = t - p

                    if delta < base_val:

                        c = naf_cost(delta, available_exps) + 1

                        if c < best_choice[0]:

                            best_choice = (c, t, 'add', p, delta)

                else:

                    delta = p - t

                    if delta < base_val:

                        c = naf_cost(delta, available_exps) + 1

                        if c < best_choice[0]:

                            best_choice = (c, t, 'sub', p, delta)

                if p > 1 and t > p and t % p == 0:

                    q = t // p

                    if q < base_val:

                        c = naf_cost(q, available_exps) + 1

                        if c < best_choice[0]:

                            best_choice = (c, t, 'mul', p, q)



        _, t, kind, parent, param = best_choice

        plan.append((t, kind, parent, param))

        remaining.remove(t)

        built_targets.add(t)



    needed_as_parent = defaultdict(int)

    for _, kind, parent, _ in plan:

        if parent is not None and parent not in starting_values:

            needed_as_parent[parent] += 1



    val_to_reg = {sv: i for i, sv in enumerate(starting_values)}

    free_slots = list(range(next_free, num_registers - 3))



    def alloc_target_reg(t_val):

        if needed_as_parent[t_val] > 0 and free_slots:

            return free_slots.pop(0)

        return scratch_out



    def build_small_val(val, tmp_reg):

        if val in val_to_reg:

            return val_to_reg[val]

        terms = to_naf(val)

        if len(terms) == 1 and terms[0][0] in pow_regs:

            return pow_regs[terms[0][0]]

        if val <= base_val or val.bit_length() - 1 <= max_built_exp:

            ok = emit_naf_into_reg(val, pow_regs, tmp_reg, prog, regs_val, val_limit)

            return tmp_reg if ok else None

        q, rem = divmod(val, base_val)

        rq = build_small_val(q, scratch_r)

        if rq is None:

            return None

        prod = regs_val[rq] * base_val

        if prod > val_limit:

            return None

        prog.append(['*', rq, base_reg, tmp_reg])

        regs_val[tmp_reg] = prod

        if rem > 0:

            rr = build_small_val(rem, scratch_r)

            if rr is None:

                return None

            if regs_val[tmp_reg] + regs_val[rr] > val_limit:

                return None

            prog.append(['+', tmp_reg, rr, tmp_reg])

            regs_val[tmp_reg] += regs_val[rr]

        return tmp_reg



    for t, kind, parent, param in plan:

        dst = alloc_target_reg(t)

        if kind == 'direct':

            if t <= base_val and (t & (t - 1)) == 0 and (t.bit_length() - 1) in pow_regs:

                pass

            elif t.bit_length() - 1 <= max_built_exp:

                if not emit_naf_into_reg(t, pow_regs, dst, prog, regs_val, val_limit):

                    return None

            else:

                q, rem = divmod(t, base_val)

                rq = build_small_val(q, scratch_q)

                if rq is None:

                    return None

                prod = regs_val[rq] * base_val

                if prod > val_limit:

                    return None

                prog.append(['*', rq, base_reg, dst])

                regs_val[dst] = prod

                if rem > 0:

                    rr = build_small_val(rem, scratch_r)

                    if rr is None:

                        return None

                    if regs_val[dst] + regs_val[rr] > val_limit:

                        return None

                    prog.append(['+', dst, rr, dst])

                    regs_val[dst] += regs_val[rr]

        elif kind == 'add':

            pr = val_to_reg[parent]

            dr = build_small_val(param, scratch_r)

            if dr is None or regs_val[pr] + regs_val[dr] > val_limit:

                return None

            prog.append(['+', pr, dr, dst])

            regs_val[dst] = regs_val[pr] + regs_val[dr]

        elif kind == 'sub':

            pr = val_to_reg[parent]

            dr = build_small_val(param, scratch_r)

            if dr is None or regs_val[pr] - regs_val[dr] < 0:

                return None

            prog.append(['-', pr, dr, dst])

            regs_val[dst] = regs_val[pr] - regs_val[dr]

        elif kind == 'mul':

            pr = val_to_reg[parent]

            qr = build_small_val(param, scratch_r)

            if qr is None or regs_val[pr] * regs_val[qr] > val_limit:

                return None

            prog.append(['*', pr, qr, dst])

            regs_val[dst] = regs_val[pr] * regs_val[qr]



        if needed_as_parent[t] > 0:

            val_to_reg[t] = dst



        if parent is not None and parent not in starting_values:

            needed_as_parent[parent] -= 1

            if needed_as_parent[parent] == 0:

                p_reg = val_to_reg.pop(parent, None)

                if p_reg is not None and next_free <= p_reg < num_registers - 3:

                    free_slots.append(p_reg)



    return prog

def build_v5_lowreg_split(starting_values, targets, val_limit, num_registers=48, split_exp=20, max_bpe_merges=18):

    """

    Low-register bank (2^0 .. 2^split_exp, e.g. split_exp=16 or 20 -> only 17-21 regs instead of 31!)

    leaving 25+ registers free for:

    - Cross-target NAF BPE sub-expression dictionary

    - Recursive 2^split_exp Horner-like splitting (T = Q * B + R where Q may also split if > B)

    """

    unmet = sorted(set(targets) - set(starting_values))

    if not unmet:

        return []



    B = 1 << split_exp

    if B > val_limit:

        return None



    node_val = {}

    node_expr = {}

    val_to_node = {}

    next_nid = [0]



    def add_node(val, expr):

        if val in val_to_node:

            return val_to_node[val]

        nid = next_nid[0]

        next_nid[0] += 1

        node_val[nid] = val

        node_expr[nid] = expr

        val_to_node[val] = nid

        return nid



    for sv in starting_values:

        add_node(sv, None)

    if 1 not in val_to_node:

        add_node(1, ('/', 0, 0))



    pow2_nids = {0: val_to_node[1]}

    for e in range(1, split_exp + 1):

        v = 1 << e

        if v > val_limit:

            break

        pow2_nids[e] = add_node(v, ('+', pow2_nids[e - 1], pow2_nids[e - 1]))



    max_exp = max(pow2_nids.keys())

    B = 1 << max_exp

    B_nid = pow2_nids[max_exp]



    # Collect all chunks < B needed to express all targets recursively in base B

    chunks_needed = set()

    target_trees = {}  # t -> recursive base-B tree



    def decompose_rec(val):

        if val in val_to_node:

            return ('node', val)

        if val < B:

            chunks_needed.add(val)

            return ('chunk', val)

        q, rem = divmod(val, B)

        # Signed split check when rem > B // 2

        if rem > 0 and (q + 1) * B <= val_limit:

            c_add = len(to_naf(rem))

            c_sub = len(to_naf(B - rem))

            if c_sub < c_add:

                q_tree = decompose_rec(q + 1)

                chunks_needed.add(B - rem)

                return ('sub', q_tree, B - rem)

        q_tree = decompose_rec(q)

        if rem > 0:

            chunks_needed.add(rem)

        return ('add', q_tree, rem)



    for t in unmet:

        target_trees[t] = decompose_rec(t)



    # BPE sub-expression mining on chunks_needed (each chunk < B uses only 2^0 .. 2^(split_exp-1))

    expr_terms = {}

    for v in chunks_needed:

        terms = to_naf(v)

        if len(terms) > 1 and all(e in pow2_nids for e, _ in terms):

            expr_terms[v] = [(s, pow2_nids[e]) for e, s in terms]



    for _ in range(max_bpe_merges):

        pair_counts = Counter()

        for v, tlist in expr_terms.items():

            seen = set()

            for i in range(len(tlist)):

                for j in range(i + 1, len(tlist)):

                    s1, n1 = tlist[i]

                    s2, n2 = tlist[j]

                    if node_val[n1] < node_val[n2]:

                        s1, n1, s2, n2 = s2, n2, s1, n1

                    if n1 == n2:

                        continue

                    key = (s1, n1, s2, n2)

                    if key not in seen:

                        pair_counts[key] += 1

                        seen.add(key)

        if not pair_counts:

            break

        best_pair, cnt = pair_counts.most_common(1)[0]

        if cnt < 2:

            break

        s1, n1, s2, n2 = best_pair

        v1, v2 = node_val[n1], node_val[n2]

        m_val = (v1 + v2) if s1 == s2 else (v1 - v2)

        m_op = '+' if s1 == s2 else '-'

        if m_val <= 0 or m_val > val_limit:

            break

        m_nid = add_node(m_val, (m_op, n1, n2))

        for v, tlist in list(expr_terms.items()):

            idx1 = next((k for k, x in enumerate(tlist) if x == (s1, n1)), None)

            idx2 = next((k for k, x in enumerate(tlist) if x == (s2, n2) and k != idx1), None)

            if idx1 is not None and idx2 is not None:

                new_t = [x for k, x in enumerate(tlist) if k not in (idx1, idx2)]

                new_t.append((s1, m_nid))

                new_t.sort(key=lambda x: node_val[x[1]], reverse=True)

                if new_t[0][0] == 1:

                    expr_terms[v] = new_t



    def realize_chunk(val):

        if val in val_to_node:

            return val_to_node[val]

        tlist = expr_terms.get(val)

        if tlist is None:

            terms = to_naf(val)

            if not all(e in pow2_nids for e, _ in terms):

                return None

            tlist = [(s, pow2_nids[e]) for e, s in terms]

        cur_nid = tlist[0][1]

        cur_val = node_val[cur_nid]

        for s, nid_term in tlist[1:]:

            tv = node_val[nid_term]

            op = '+' if s == 1 else '-'

            nxt = cur_val + tv if s == 1 else cur_val - tv

            if nxt < 0 or nxt > val_limit:

                return None

            cur_nid = add_node(nxt, (op, cur_nid, nid_term))

            cur_val = nxt

        return cur_nid



    def realize_tree(tree):

        kind = tree[0]

        if kind == 'node':

            return val_to_node[tree[1]]

        if kind == 'chunk':

            return realize_chunk(tree[1])

        _, q_tree, rem = tree

        q_nid = realize_tree(q_tree)

        if q_nid is None:

            return None

        q_val = node_val[q_nid]

        qb_val = q_val * B

        if qb_val > val_limit:

            return None

        qb_nid = add_node(qb_val, ('*', q_nid, B_nid))

        if rem == 0:

            return qb_nid

        r_nid = realize_chunk(rem)

        if r_nid is None:

            return None

        out_val = qb_val + rem if kind == 'add' else qb_val - rem

        if out_val < 0 or out_val > val_limit:

            return None

        return add_node(out_val, ('+' if kind == 'add' else '-', qb_nid, r_nid))



    target_hit_nodes = {}

    for t in unmet:

        nid = realize_tree(target_trees[t])

        if nid is None:

            return None

        target_hit_nodes[t] = nid



    # Backward liveness + topological sort + 48-reg allocation

    live_nodes = set(target_hit_nodes.values())

    stack = list(live_nodes)

    while stack:

        cur = stack.pop()

        expr = node_expr[cur]

        if expr is not None:

            for p in (expr[1], expr[2]):

                if p is not None and p not in live_nodes:

                    live_nodes.add(p)

                    stack.append(p)



    ordered = []

    vis = set()

    def dfs(nid):

        if nid in vis:

            return

        vis.add(nid)

        expr = node_expr[nid]

        if expr is not None:

            if expr[1] is not None: dfs(expr[1])

            if expr[2] is not None: dfs(expr[2])

            ordered.append(nid)



    for t in sorted(target_hit_nodes.keys()):

        dfs(target_hit_nodes[t])



    use_count = Counter()

    for nid in ordered:

        _, p1, p2 = node_expr[nid]

        if p1 is not None: use_count[p1] += 1

        if p2 is not None: use_count[p2] += 1



    nid_to_reg = {}

    reg_in_use = [False] * num_registers

    for i, sv in enumerate(starting_values):

        if use_count[i] > 0:

            nid_to_reg[i] = i

            reg_in_use[i] = True



    out_prog = []

    for nid in ordered:

        op, p1, p2 = node_expr[nid]

        r1, r2 = nid_to_reg[p1], nid_to_reg[p2]

        use_count[p1] -= 1

        use_count[p2] -= 1

        freed = []

        if use_count[p1] == 0: freed.append(r1)

        if p2 != p1 and use_count[p2] == 0: freed.append(r2)

        dst = None

        if freed:

            dst = freed[0]

            for fr in freed[1:]:

                reg_in_use[fr] = False

        else:

            for r in range(num_registers):

                if not reg_in_use[r]:

                    dst = r

                    reg_in_use[r] = True

                    break

        if dst is None:

            return None

        out_prog.append([op, r1, r2, dst])

        if use_count[nid] > 0:

            nid_to_reg[nid] = dst

        else:

            reg_in_use[dst] = False



    return out_prog

def build_v5_factor_tree(starting_values, targets, val_limit, num_registers=48):

    """

    Low-register prime & seed factor tree representation (no 31-reg 2^0..2^30 bank!).

    Builds only {1, 2, 3, 5, 7, 11, 13} + seed powers, then decomposes targets by exact divisibility

    or small NAF residual over a tiny 16-bit power bank.

    """

    unmet = sorted(set(targets) - set(starting_values))

    if not unmet:

        return []

    max_t = max(unmet)

    if max_t > (1 << 40):

        # Only targeted at multiplicative/shared <= 40-bit or heavy seed-product puzzles

        pass



    node_val = {}

    node_expr = {}

    val_to_node = {}

    next_nid = [0]



    def add_node(val, expr):

        if val in val_to_node:

            return val_to_node[val]

        nid = next_nid[0]

        next_nid[0] += 1

        node_val[nid] = val

        node_expr[nid] = expr

        val_to_node[val] = nid

        return nid



    for sv in starting_values:

        add_node(sv, None)

    if 1 not in val_to_node:

        add_node(1, ('/', 0, 0))



    # Build small prime & power-of-2 basis: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 16, 25...

    base_recipes = [

        (2, ('+', 1, 1)),

        (3, ('+', 2, 1)),

        (4, ('+', 2, 2)),

        (5, ('+', 3, 2)),

        (7, ('+', 4, 3)),

        (8, ('+', 4, 4)),

        (11, ('+', 8, 3)),

        (13, ('+', 8, 5)),

        (16, ('+', 8, 8)),

    ]

    for v, (op, a, b) in base_recipes:

        if v <= val_limit and v not in val_to_node and a in val_to_node and b in val_to_node:

            add_node(v, (op, val_to_node[a], val_to_node[b]))



    # Add seed powers & pairwise products

    pool = set(val_to_node.keys())

    for s in list(starting_values):

        if s > 1:

            cur = s

            for _ in range(12):

                nxt = cur * s

                if nxt > val_limit:

                    break

                add_node(nxt, ('*', val_to_node[cur], val_to_node[s]))

                pool.add(nxt)

                cur = nxt



    # Factor targets greedily by pool elements + small primes

    small_factors = sorted([x for x in pool if x > 1])



    def factor_build(val, depth=0):

        if val in val_to_node:

            return val_to_node[val]

        if depth > 12:

            return None

        # Try exact division by largest factor in val_to_node

        for f in sorted([k for k in val_to_node.keys() if 1 < k < val], reverse=True):

            if val % f == 0:

                q = val // f

                if q in val_to_node:

                    return add_node(val, ('*', val_to_node[f], val_to_node[q]))

                qn = factor_build(q, depth + 1)

                if qn is not None:

                    return add_node(val, ('*', val_to_node[f], qn))

        # Fallback: try val +/- small_val in val_to_node

        best_op = None

        for f in val_to_node:

            if f > 0 and abs(val - f) < 16 and abs(val - f) in val_to_node:

                d = abs(val - f)

                op = '+' if val > f else '-'

                return add_node(val, (op, val_to_node[f], val_to_node[d]))

        return None



    target_hit_nodes = {}

    for t in unmet:

        nid = factor_build(t)

        if nid is None:

            return None

        target_hit_nodes[t] = nid



    # Backward liveness + 48-reg allocation

    live_nodes = set(target_hit_nodes.values())

    stack = list(live_nodes)

    while stack:

        cur = stack.pop()

        expr = node_expr[cur]

        if expr is not None:

            for p in (expr[1], expr[2]):

                if p is not None and p not in live_nodes:

                    live_nodes.add(p)

                    stack.append(p)



    ordered = sorted([nid for nid in live_nodes if node_expr[nid] is not None])

    use_count = Counter()

    for nid in ordered:

        _, p1, p2 = node_expr[nid]

        if p1 is not None: use_count[p1] += 1

        if p2 is not None: use_count[p2] += 1



    nid_to_reg = {}

    reg_in_use = [False] * num_registers

    for i, sv in enumerate(starting_values):

        if use_count[i] > 0:

            nid_to_reg[i] = i

            reg_in_use[i] = True



    out_prog = []

    for nid in ordered:

        op, p1, p2 = node_expr[nid]

        r1, r2 = nid_to_reg[p1], nid_to_reg[p2]

        use_count[p1] -= 1

        use_count[p2] -= 1

        freed = []

        if use_count[p1] == 0: freed.append(r1)

        if p2 != p1 and use_count[p2] == 0: freed.append(r2)

        dst = freed[0] if freed else next((r for r in range(num_registers) if not reg_in_use[r]), None)

        if freed:

            for fr in freed[1:]: reg_in_use[fr] = False

        elif dst is not None:

            reg_in_use[dst] = True

        if dst is None:

            return None

        out_prog.append([op, r1, r2, dst])

        if use_count[nid] > 0: nid_to_reg[nid] = dst

        else: reg_in_use[dst] = False

    return out_prog

`

---

## 3. Initial 1,000-Puzzle Runner (V1+V3+V5) (run_1000_v1_v3_v5.py)

- **Source Path:** C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch\run_1000_v1_v3_v5.py
- **SHA-256:** e8604573be70706830c3acbe65b7d327581dedd0270cc3ec423c45d3daf158aa
- **Notes:** 342,089 (V3) -> 296,471 (V5), 1,000/1,000 valid

`python
import csv
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

WORKSPACE = Path(r"c:\Users\Aakash\Documents\PROJECT WEB\SANTA")
SCRATCH = Path(r"C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch")
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(SCRATCH))

from santa_research.core.vm import VM
from v1_v3_v5_lib import (
optimize_v1_ssa,
build_v3_candidate,
build_v5_lowreg_split,
build_v5_factor_tree,
)

PUZZLES_CSV = WORKSPACE / "puzzles.csv"
CHECKPOINT_PATH = SCRATCH / "results_1000_checkpoint.jsonl"
CHAMPIONS_OUT = SCRATCH / "champions_1000_v1_v3_v5.json"
SUMMARY_OUT = SCRATCH / "summary_1000_v1_v3_v5.json"
FAILED_OUT = SCRATCH / "failed_1000.json"
SUBMISSION_OUT = WORKSPACE / "submission_1000_v1_v3_v5.csv"
REPORT_OUT = WORKSPACE / "REPORT_1000_V1_V3_V5.md"

def \_try_clean(sv, tgts, cand, val_lim, nregs, vm):
if cand is None:
return None
best = cand if vm.validate_program(sv, tgts, cand)[0] else None
for dedup in (True, False):
cleaned = optimize_v1_ssa(sv, tgts, cand, val_lim, nregs, deduplicate_ever=dedup)
if cleaned is not None and vm.validate_program(sv, tgts, cleaned)[0]:
if best is None or len(cleaned) < len(best):
best = cleaned
break
return best

def solve_one(row):
pid = row["id"]
sv = json.loads(row["starting_values"])
tgts = json.loads(row["targets"])
val_lim = int(row["value_limit"])
nregs = int(row["registers"])
lb = len(set(tgts) - set(sv))
vm = VM(nregs, val_lim)

    try:
        # Phase 1: V3 + V1 cleanup
        best_v3 = None
        best_v3_mode = None
        for s_exp in (24, 26, 28, 30):
            cand = build_v3_candidate(sv, tgts, val_lim, nregs, split_exp=s_exp)
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and (best_v3 is None or len(cleaned) < len(best_v3)):
                best_v3 = cleaned
                best_v3_mode = f"V3(2^{s_exp})"

        # Phase 2: V5 + V1 cleanup
        best_prog = best_v3
        best_mode = best_v3_mode or "NONE"
        for se in (12, 16, 20):
            for merges in (12, 24):
                cand = build_v5_lowreg_split(sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=merges)
                cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
                if cleaned is not None and (best_prog is None or len(cleaned) < len(best_prog)):
                    best_prog = cleaned
                    best_mode = f"V5_lowreg(2^{se},m={merges})"

        cand_f = build_v5_factor_tree(sv, tgts, val_lim, nregs)
        cleaned_f = _try_clean(sv, tgts, cand_f, val_lim, nregs, vm)
        if cleaned_f is not None and (best_prog is None or len(cleaned_f) < len(best_prog)):
            best_prog = cleaned_f
            best_mode = "V5_factor_tree"

        # Fallback if both V3 and V5 failed
        if best_prog is None:
            for s_exp in (8, 10, 14, 18, 22, 32):
                cand = build_v3_candidate(sv, tgts, val_lim, nregs, split_exp=s_exp)
                cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
                if cleaned is not None and (best_prog is None or len(cleaned) < len(best_prog)):
                    best_prog = cleaned
                    best_mode = f"V3_fallback(2^{s_exp})"

        if best_prog is None:
            return {"id": pid, "ok": False, "error": "No valid program found", "lb": lb}

        ok, msg = vm.validate_program(sv, tgts, best_prog)
        if not ok:
            return {"id": pid, "ok": False, "error": msg, "lb": lb}

        v3_len = len(best_v3) if best_v3 is not None else len(best_prog)
        return {
            "id": pid,
            "ok": True,
            "lb": lb,
            "v3_len": v3_len,
            "final_len": len(best_prog),
            "mode": best_mode,
            "v5_won": best_v3 is not None and len(best_prog) < len(best_v3),
            "program": best_prog,
        }
    except Exception as exc:
        return {"id": pid, "ok": False, "error": repr(exc), "lb": lb}

def main():
t0 = time.perf_counter()
with open(PUZZLES_CSV, newline="", encoding="utf-8") as f:
rows = list(csv.DictReader(f))

    assert len(rows) == 1000, f"Expected 1000 rows, got {len(rows)}"
    for r in rows:
        assert int(r["registers"]) == 48, f"Unexpected registers in {r['id']}: {r['registers']}"

    row_map = {r["id"]: r for r in rows}
    ordered_ids = [r["id"] for r in rows]

    done = {}
    if CHECKPOINT_PATH.exists():
        with open(CHECKPOINT_PATH, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    if rec.get("ok"):
                        done[rec["id"]] = rec

    pending = [r for r in rows if r["id"] not in done]
    print(f"Phase 0 complete: {len(rows)} puzzles loaded, {len(done)} resumed, {len(pending)} pending.", flush=True)

    failed = []
    if pending:
        with open(CHECKPOINT_PATH, "a", encoding="utf-8") as ckpt_f:
            with ProcessPoolExecutor(max_workers=12) as pool:
                futures = {pool.submit(solve_one, r): r["id"] for r in pending}
                completed_now = 0
                for fut in as_completed(futures):
                    res = fut.result()
                    completed_now += 1
                    if res["ok"]:
                        done[res["id"]] = res
                        ckpt_f.write(json.dumps(res) + "\n")
                        ckpt_f.flush()
                    else:
                        failed.append(res)

                    if completed_now % 50 == 0 or completed_now == len(pending):
                        tot_done = len(done)
                        tot_inst = sum(x["final_len"] for x in done.values())
                        tot_lb = sum(x["lb"] for x in done.values())
                        v5_wins = sum(1 for x in done.values() if x["v5_won"])
                        elapsed = time.perf_counter() - t0
                        rate = completed_now / elapsed if elapsed > 0 else 1.0
                        eta = (len(pending) - completed_now) / rate
                        ratio = tot_inst / tot_lb if tot_lb else 0.0
                        print(
                            f"Done: {tot_done}/1000 | Inst: {tot_inst:,} ({ratio:.2f}x LB) | "
                            f"V5 wins: {v5_wins} | Failed: {len(failed)} | "
                            f"Elapsed: {elapsed:.1f}s | ETA: {eta:.1f}s",
                            flush=True,
                        )

    # Retry any failures single-threaded
    still_failed = []
    for item in failed:
        res = solve_one(row_map[item["id"]])
        if res["ok"]:
            done[res["id"]] = res
            with open(CHECKPOINT_PATH, "a", encoding="utf-8") as ckpt_f:
                ckpt_f.write(json.dumps(res) + "\n")
        else:
            still_failed.append(res)

    # Phase 3: Forward and Reverse-Order Audit
    fwd_ok = 0
    rev_ok = 0
    for pid in ordered_ids:
        if pid not in done:
            continue
        r = row_map[pid]
        vm = VM(int(r["registers"]), int(r["value_limit"]))
        sv = json.loads(r["starting_values"])
        tgts = json.loads(r["targets"])
        prog = done[pid]["program"]
        if len(prog) <= 4096 and vm.validate_program(sv, tgts, prog)[0]:
            fwd_ok += 1

    for pid in reversed(ordered_ids):
        if pid not in done:
            continue
        r = row_map[pid]
        vm = VM(int(r["registers"]), int(r["value_limit"]))
        sv = json.loads(r["starting_values"])
        tgts = json.loads(r["targets"])
        prog = done[pid]["program"]
        if len(prog) <= 4096 and vm.validate_program(sv, tgts, prog)[0]:
            rev_ok += 1

    # Write submission CSV matching sample_submission.csv
    with open(SUBMISSION_OUT, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "program"])
        for pid in ordered_ids:
            prog = done[pid]["program"]
            writer.writerow([pid, json.dumps(prog, separators=(",", ":"))])

    champions_dict = {
        pid: {
            "length": done[pid]["final_len"],
            "mode": done[pid]["mode"],
            "program": done[pid]["program"],
        }
        for pid in ordered_ids
        if pid in done
    }
    CHAMPIONS_OUT.write_text(json.dumps(champions_dict), encoding="utf-8")
    FAILED_OUT.write_text(json.dumps(still_failed, indent=2), encoding="utf-8")

    tot_lb = sum(done[pid]["lb"] for pid in ordered_ids if pid in done)
    tot_v3 = sum(done[pid]["v3_len"] for pid in ordered_ids if pid in done)
    tot_final = sum(done[pid]["final_len"] for pid in ordered_ids if pid in done)
    v5_wins = sum(1 for pid in ordered_ids if pid in done and done[pid]["v5_won"])
    v5_saved = tot_v3 - tot_final
    elapsed_total = time.perf_counter() - t0

    top10 = sorted(
        [
            {
                "id": pid,
                "v3_len": done[pid]["v3_len"],
                "final_len": done[pid]["final_len"],
                "saved": done[pid]["v3_len"] - done[pid]["final_len"],
                "mode": done[pid]["mode"],
            }
            for pid in ordered_ids
            if pid in done
        ],
        key=lambda x: x["saved"],
        reverse=True,
    )[:10]

    summary = {
        "total_puzzles": len(rows),
        "solved_puzzles": len(done),
        "failed_puzzles": len(still_failed),
        "forward_valid": fwd_ok,
        "reverse_valid": rev_ok,
        "lower_bound_sum": tot_lb,
        "v3_total": tot_v3,
        "final_total": tot_final,
        "v5_wins": v5_wins,
        "v5_saved": v5_saved,
        "ratio_to_lb": round(tot_final / tot_lb, 2) if tot_lb else 0.0,
        "elapsed_seconds": round(elapsed_total, 2),
        "top10_v5_wins": top10,
    }
    SUMMARY_OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # Write ASD-STE100 Markdown Report
    lines = [
        "# 1,000-Puzzle Competition Run Report (V1 + V3 + V5)",
        "",
        f"**Input:** [`puzzles.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/puzzles.csv) (`1,000` puzzles)  ",
        f"**Submission:** [`submission_1000_v1_v3_v5.csv`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/submission_1000_v1_v3_v5.csv)  ",
        f"**Validator:** [`vm.py`](file:///c:/Users/Aakash/Documents/PROJECT%20WEB/SANTA/santa_research/core/vm.py)  ",
        "",
        "---",
        "",
        "## 1. Execution Summary",
        "",
        f"* **Puzzles Solved:** `{len(done)} / 1,000`",
        f"* **Failed Puzzles:** `{len(still_failed)}`",
        f"* **Forward Validation:** `{fwd_ok} / 1,000`",
        f"* **Reverse-Order Validation:** `{rev_ok} / 1,000`",
        f"* **Total Runtime:** `{elapsed_total:.2f}` seconds",
        "",
        "---",
        "",
        "## 2. Score Summary",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| **Theoretical Lower Bound** | {tot_lb:,} |",
        f"| **After V3 + V1 Cleanup** | {tot_v3:,} |",
        f"| **After V5 + V1 Cleanup** | **{tot_final:,}** |",
        f"| **V5 Instructions Saved vs V3** | **{v5_saved:,}** |",
        f"| **V5 Win Count** | **{v5_wins} / 1,000** |",
        f"| **Final Ratio to Lower Bound** | **{tot_final / tot_lb:.2f}×** |",
        "",
        "---",
        "",
        "## 3. Top 10 V5 Gains",
        "",
        "| Puzzle ID | V3 | V5 | Saved | Strategy |",
        "|---|---:|---:|---:|---|",
    ]
    for item in top10:
        lines.append(
            f"| `{item['id']}` | {item['v3_len']} | {item['final_len']} | {item['saved']} | `{item['mode']}` |"
        )
    REPORT_OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        f"COMPLETE | Solved: {len(done)}/1000 | Fwd: {fwd_ok}/1000 | Rev: {rev_ok}/1000 | "
        f"LB={tot_lb:,} | V3={tot_v3:,} -> Final={tot_final:,} (-{v5_saved:,}, V5 wins={v5_wins}) | "
        f"Time={elapsed_total:.1f}s",
        flush=True,
    )

if **name** == "**main**":
main()
`

---

## 4. Phase 1 Runner (Adaptive V5 + V6 Horner) (run_phase1_v5_v6.py)

- **Source Path:** C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch\run_phase1_v5_v6.py
- **SHA-256:** 5958237b5e16ae727ac5fb576f09ff92d8f03c1925d409ba15ac44b5147647ee
- **Notes:** 296,471 -> 295,919 (-552, 38 wins), 1,000/1,000 valid

`python
import csv
import json
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

WORKSPACE = Path(r"c:\Users\Aakash\Documents\PROJECT WEB\SANTA")
SCRATCH = Path(r"C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch")
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(SCRATCH))

from santa_research.core.vm import VM
from v1_v3_v5_lib import optimize_v1_ssa, build_v5_lowreg_split

PUZZLES_CSV = WORKSPACE / "puzzles.csv"
PREV_CKPT = SCRATCH / "results_1000_checkpoint.jsonl"
SUBMISSION_OUT = WORKSPACE / "submission_1000_v6.csv"
CHAMPIONS_OUT = SCRATCH / "champions_1000_phase1.json"
SUMMARY_OUT = SCRATCH / "summary_1000_phase1.json"

def \_try_clean(sv, tgts, cand, val_lim, nregs, vm):
if cand is None:
return None
best = cand if vm.validate_program(sv, tgts, cand)[0] else None
for dedup in (True, False):
cleaned = optimize_v1_ssa(sv, tgts, cand, val_lim, nregs, deduplicate_ever=dedup)
if cleaned is not None and vm.validate_program(sv, tgts, cleaned)[0]:
if best is None or len(cleaned) < len(best):
best = cleaned
break
return best

def build_v6_windowed_horner(sv, tgts, val_limit, num_registers=48, W=6):
unmet = sorted(set(tgts) - set(sv))
if not unmet:
return []
B = 1 << W
half = B // 2
if B > val_limit:
return None

    node_val = {}
    node_expr = {}
    val_to_node = {}
    next_nid = [0]

    def add_node(val, expr):
        if val in val_to_node:
            return val_to_node[val]
        nid = next_nid[0]
        next_nid[0] += 1
        node_val[nid] = val
        node_expr[nid] = expr
        val_to_node[val] = nid
        return nid

    for s in sv:
        add_node(s, None)
    if 1 not in val_to_node:
        add_node(1, ("/", 0, 0))
    if 2 not in val_to_node and 2 <= val_limit:
        add_node(2, ("+", val_to_node[1], val_to_node[1]))

    # Build odd digits 3, 5, ..., B-1 (unused ones are pruned by backward liveness)
    for d in range(3, B, 2):
        if d <= val_limit and d not in val_to_node:
            # Prefer doubling+1 or d-2 + 2
            if (d - 1) in val_to_node and 1 in val_to_node:
                add_node(d, ("+", val_to_node[d - 1], val_to_node[1]))
            else:
                add_node(d, ("+", val_to_node[d - 2], val_to_node[2]))

    cur = 2
    for _ in range(2, W + 1):
        nxt = cur * 2
        if nxt > val_limit:
            return None
        add_node(nxt, ("+", val_to_node[cur], val_to_node[cur]))
        cur = nxt
    B_nid = val_to_node[B]

    def to_signed_digits(n):
        digits = []
        while n > 0:
            r = n % B
            if r > half:
                r -= B
            digits.append(r)
            n = (n - r) // B
        digits.reverse()
        return digits

    def get_digit_nid(val):
        if val in val_to_node:
            return val_to_node[val]
        k = 0
        tmp = val
        while tmp % 2 == 0:
            tmp //= 2
            k += 1
        cur_nid = val_to_node[tmp]
        for _ in range(k):
            nv = node_val[cur_nid] * 2
            if nv > val_limit:
                return None
            cur_nid = add_node(nv, ("+", cur_nid, cur_nid))
        return cur_nid

    target_nids = {}
    for t in unmet:
        digs = to_signed_digits(t)
        cur_nid = get_digit_nid(digs[0])
        if cur_nid is None:
            return None
        for d in digs[1:]:
            nv = node_val[cur_nid] * B
            if nv > val_limit:
                return None
            cur_nid = add_node(nv, ("*", cur_nid, B_nid))
            if d != 0:
                dnid = get_digit_nid(abs(d))
                if dnid is None:
                    return None
                op = "+" if d > 0 else "-"
                nv2 = node_val[cur_nid] + d
                if nv2 < 0 or nv2 > val_limit:
                    return None
                cur_nid = add_node(nv2, (op, cur_nid, dnid))
        target_nids[t] = cur_nid

    live = set(target_nids.values())
    st = list(live)
    while st:
        u = st.pop()
        ex = node_expr[u]
        if ex is not None:
            for p in (ex[1], ex[2]):
                if p not in live:
                    live.add(p)
                    st.append(p)

    ordered = []
    vis = set()
    def dfs(u):
        if u in vis:
            return
        vis.add(u)
        ex = node_expr[u]
        if ex is not None:
            dfs(ex[1])
            dfs(ex[2])
            ordered.append(u)

    for t in unmet:
        dfs(target_nids[t])

    uc = Counter()
    for u in ordered:
        _, p1, p2 = node_expr[u]
        uc[p1] += 1
        uc[p2] += 1

    nid_to_reg = {}
    reg_in_use = [False] * num_registers
    for i, _ in enumerate(sv):
        if uc[i] > 0:
            nid_to_reg[i] = i
            reg_in_use[i] = True

    prog = []
    for u in ordered:
        op, p1, p2 = node_expr[u]
        r1, r2 = nid_to_reg[p1], nid_to_reg[p2]
        uc[p1] -= 1
        uc[p2] -= 1
        freed = []
        if uc[p1] == 0:
            freed.append(r1)
        if p2 != p1 and uc[p2] == 0:
            freed.append(r2)
        dst = freed[0] if freed else next((r for r in range(num_registers) if not reg_in_use[r]), None)
        if freed:
            for fr in freed[1:]:
                reg_in_use[fr] = False
        elif dst is not None:
            reg_in_use[dst] = True
        if dst is None:
            return None
        prog.append([op, r1, r2, dst])
        if uc[u] > 0:
            nid_to_reg[u] = dst
        else:
            reg_in_use[dst] = False
    return prog

def process_one(task):
row, prev = task
pid = row["id"]
sv = json.loads(row["starting_values"])
tgts = json.loads(row["targets"])
val_lim = int(row["value_limit"])
nregs = int(row["registers"])
vm = VM(nregs, val_lim)

    prev_len = prev["final_len"]
    best_prog = prev["program"]
    best_mode = prev["mode"]

    # 1. Adaptive V5 (m in 0, 2, 4, 6, 8)
    for se in (12, 16, 20, 24):
        for m in (0, 2, 4, 6, 8):
            cand = build_v5_lowreg_split(sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m)
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and len(cleaned) < len(best_prog):
                best_prog = cleaned
                best_mode = f"V5_lowreg(2^{se},m={m})"

    # 2. V6 Signed Windowed Horner Prefix Trie (W in 5, 6, 7)
    for W in (5, 6, 7):
        cand = build_v6_windowed_horner(sv, tgts, val_lim, nregs, W=W)
        cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
        if cleaned is not None and len(cleaned) < len(best_prog):
            best_prog = cleaned
            best_mode = f"V6_horner(W={W})"

    return {
        "id": pid,
        "lb": prev["lb"],
        "prev_len": prev_len,
        "final_len": len(best_prog),
        "saved": prev_len - len(best_prog),
        "mode": best_mode,
        "improved": len(best_prog) < prev_len,
        "program": best_prog,
    }

def main():
t0 = time.perf_counter()
with open(PUZZLES_CSV, newline="", encoding="utf-8") as f:
rows = list(csv.DictReader(f))
row_map = {r["id"]: r for r in rows}
ordered_ids = [r["id"] for r in rows]

    prev_map = {}
    with open(PREV_CKPT, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rec = json.loads(line)
                prev_map[rec["id"]] = rec

    tasks = [(row_map[pid], prev_map[pid]) for pid in ordered_ids]
    results = {}
    with ProcessPoolExecutor(max_workers=12) as pool:
        futs = [pool.submit(process_one, t) for t in tasks]
        done_cnt = 0
        for fut in as_completed(futs):
            res = fut.result()
            results[res["id"]] = res
            done_cnt += 1
            if done_cnt % 100 == 0 or done_cnt == 1000:
                tot_prev = sum(r["prev_len"] for r in results.values())
                tot_new = sum(r["final_len"] for r in results.values())
                wins = sum(1 for r in results.values() if r["improved"])
                print(
                    f"Done: {done_cnt}/1000 | Prev={tot_prev:,} -> New={tot_new:,} "
                    f"(-{tot_prev - tot_new:,}, wins={wins}) | Elapsed={time.perf_counter()-t0:.1f}s",
                    flush=True,
                )

    # Forward & Reverse Validation
    fwd_ok = 0
    rev_ok = 0
    for pid in ordered_ids:
        r = row_map[pid]
        vm = VM(int(r["registers"]), int(r["value_limit"]))
        prog = results[pid]["program"]
        if len(prog) <= 4096 and vm.validate_program(json.loads(r["starting_values"]), json.loads(r["targets"]), prog)[0]:
            fwd_ok += 1

    for pid in reversed(ordered_ids):
        r = row_map[pid]
        vm = VM(int(r["registers"]), int(r["value_limit"]))
        prog = results[pid]["program"]
        if len(prog) <= 4096 and vm.validate_program(json.loads(r["starting_values"]), json.loads(r["targets"]), prog)[0]:
            rev_ok += 1

    with open(SUBMISSION_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "program"])
        for pid in ordered_ids:
            w.writerow([pid, json.dumps(results[pid]["program"], separators=(",", ":"))])

    champs = {
        pid: {"length": results[pid]["final_len"], "mode": results[pid]["mode"], "program": results[pid]["program"]}
        for pid in ordered_ids
    }
    CHAMPIONS_OUT.write_text(json.dumps(champs), encoding="utf-8")

    tot_lb = sum(results[pid]["lb"] for pid in ordered_ids)
    tot_prev = sum(results[pid]["prev_len"] for pid in ordered_ids)
    tot_new = sum(results[pid]["final_len"] for pid in ordered_ids)
    wins = sum(1 for pid in ordered_ids if results[pid]["improved"])
    mode_counts = Counter(results[pid]["mode"] for pid in ordered_ids)
    top10 = sorted(
        [{"id": pid, "prev": results[pid]["prev_len"], "new": results[pid]["final_len"], "saved": results[pid]["saved"], "mode": results[pid]["mode"]} for pid in ordered_ids],
        key=lambda x: x["saved"],
        reverse=True,
    )[:10]

    summary = {
        "total_puzzles": 1000,
        "forward_valid": fwd_ok,
        "reverse_valid": rev_ok,
        "lower_bound_sum": tot_lb,
        "prev_total": tot_prev,
        "new_total": tot_new,
        "saved": tot_prev - tot_new,
        "improved_puzzles": wins,
        "ratio_to_lb": round(tot_new / tot_lb, 2),
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "mode_counts": dict(mode_counts.most_common()),
        "top10_gains": top10,
    }
    SUMMARY_OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        f"PHASE 1 COMPLETE | Fwd={fwd_ok}/1000 | Rev={rev_ok}/1000 | "
        f"Prev={tot_prev:,} -> New={tot_new:,} (-{tot_prev - tot_new:,}, wins={wins}) | "
        f"Ratio={tot_new/tot_lb:.2f}x | Time={time.perf_counter()-t0:.1f}s",
        flush=True,
    )

if **name** == "**main**":
main()
`

---

## 5. Phase 2 Runner (V5_MST + 2^15/2^18 BPE) (run_phase2.py)

- **Source Path:** C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch\run_phase2.py
- **SHA-256:** 54efbad6484c685e9594154b519953a4ed27d2ba3502bc32f8677d80d7c7a9a9
- **Notes:** 295,919 -> 270,570 (-25,349, 962 wins), 1,000/1,000 valid

`python
import csv
import json
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

WORKSPACE = Path(r"c:\Users\Aakash\Documents\PROJECT WEB\SANTA")
SCRATCH = Path(r"C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch")
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(SCRATCH))

from santa_research.core.vm import VM
from v1_v3_v5_lib import optimize_v1_ssa, build_v5_lowreg_split, to_naf

PUZZLES_CSV = WORKSPACE / "puzzles.csv"
PH1_JSON = SCRATCH / "champions_1000_phase1.json"
SUBMISSION_OUT = WORKSPACE / "submission_1000_phase2.csv"
CHAMPIONS_OUT = SCRATCH / "champions_1000_phase2.json"
SUMMARY_OUT = SCRATCH / "summary_1000_phase2.json"

def \_try_clean(sv, tgts, cand, val_lim, nregs, vm):
if cand is None:
return None
best = cand if vm.validate_program(sv, tgts, cand)[0] else None
for dedup in (True, False):
cleaned = optimize_v1_ssa(sv, tgts, cand, val_lim, nregs, deduplicate_ever=dedup)
if cleaned is not None and vm.validate_program(sv, tgts, cleaned)[0]:
if best is None or len(cleaned) < len(best):
best = cleaned
break
return best

def build_v5_mst(sv, tgts, val_limit, num_registers=48, split_exp=15, max_bpe_merges=16):
unmet = sorted(set(tgts) - set(sv))
if not unmet:
return []
B = 1 << split_exp
if B > val_limit:
return None

    def est_cost(v):
        if v == 0:
            return 0
        c = 0
        while v >= B:
            v, r = divmod(v, B)
            if r > 0:
                c += len(to_naf(min(r, B - r))) + 1
            c += 1
        if v > 0:
            c += max(0, len(to_naf(v)) - 1)
        return c

    in_tree = set()
    parent_edge = {}
    remaining = set(unmet)
    root = min(unmet, key=est_cost)
    in_tree.add(root)
    remaining.remove(root)
    parent_edge[root] = None

    while remaining:
        best_opt = None
        best_cost = 10**9
        for t in remaining:
            c_dir = est_cost(t)
            if c_dir < best_cost:
                best_cost = c_dir
                best_opt = (t, None)
            for p in in_tree:
                for mult in (1, 2, 3):
                    pv = p * mult
                    if pv > val_limit:
                        continue
                    diff = t - pv
                    ad = abs(diff)
                    if ad == 0:
                        continue
                    ec = (1 if mult > 1 else 0) + 1 + est_cost(ad)
                    if ec < best_cost:
                        best_cost = ec
                        best_opt = (t, (p, mult, 1 if diff > 0 else -1, ad))
        t_pick, edge = best_opt
        in_tree.add(t_pick)
        remaining.remove(t_pick)
        parent_edge[t_pick] = edge

    node_val, node_expr, val_to_node = {}, {}, {}
    next_nid = [0]

    def add_node(val, expr):
        if val in val_to_node:
            return val_to_node[val]
        nid = next_nid[0]
        next_nid[0] += 1
        node_val[nid] = val
        node_expr[nid] = expr
        val_to_node[val] = nid
        return nid

    for s in sv:
        add_node(s, None)
    if 1 not in val_to_node:
        add_node(1, ("/", 0, 0))
    pow2_nids = {0: val_to_node[1]}
    for e in range(1, split_exp + 1):
        v = 1 << e
        if v > val_limit:
            break
        pow2_nids[e] = add_node(v, ("+", pow2_nids[e - 1], pow2_nids[e - 1]))
    max_exp = max(pow2_nids.keys())
    B = 1 << max_exp
    B_nid = pow2_nids[max_exp]

    chunks_needed = set()

    def decompose_rec(val):
        if val in val_to_node:
            return ("node", val)
        if val < B:
            chunks_needed.add(val)
            return ("chunk", val)
        q, rem = divmod(val, B)
        if rem > 0 and (q + 1) * B <= val_limit:
            if len(to_naf(B - rem)) < len(to_naf(rem)):
                qt = decompose_rec(q + 1)
                chunks_needed.add(B - rem)
                return ("sub", qt, B - rem)
        qt = decompose_rec(q)
        if rem > 0:
            chunks_needed.add(rem)
        return ("add", qt, rem)

    val_trees = {}
    for t, edge in parent_edge.items():
        if edge is None:
            val_trees[t] = decompose_rec(t)
        else:
            val_trees[edge[3]] = decompose_rec(edge[3])

    expr_terms = {}
    for v in chunks_needed:
        terms = to_naf(v)
        if len(terms) > 1 and all(e in pow2_nids for e, _ in terms):
            expr_terms[v] = [(s, pow2_nids[e]) for e, s in terms]

    for _ in range(max_bpe_merges):
        pair_counts = Counter()
        for v, tlist in expr_terms.items():
            seen = set()
            for i in range(len(tlist)):
                for j in range(i + 1, len(tlist)):
                    s1, n1 = tlist[i]
                    s2, n2 = tlist[j]
                    if node_val[n1] < node_val[n2]:
                        s1, n1, s2, n2 = s2, n2, s1, n1
                    if n1 == n2:
                        continue
                    key = (s1, n1, s2, n2)
                    if key not in seen:
                        pair_counts[key] += 1
                        seen.add(key)
        if not pair_counts:
            break
        (s1, n1, s2, n2), cnt = pair_counts.most_common(1)[0]
        if cnt < 2:
            break
        m_val = (node_val[n1] + node_val[n2]) if s1 == s2 else (node_val[n1] - node_val[n2])
        if m_val <= 0 or m_val > val_limit:
            break
        m_nid = add_node(m_val, ("+" if s1 == s2 else "-", n1, n2))
        for v, tlist in list(expr_terms.items()):
            i1 = next((k for k, x in enumerate(tlist) if x == (s1, n1)), None)
            i2 = next((k for k, x in enumerate(tlist) if x == (s2, n2) and k != i1), None)
            if i1 is not None and i2 is not None:
                nt = [x for k, x in enumerate(tlist) if k not in (i1, i2)]
                nt.append((s1, m_nid))
                nt.sort(key=lambda x: node_val[x[1]], reverse=True)
                if nt[0][0] == 1:
                    expr_terms[v] = nt

    def realize_chunk(val):
        if val in val_to_node:
            return val_to_node[val]
        tlist = expr_terms.get(val)
        if tlist is None:
            terms = to_naf(val)
            if not all(e in pow2_nids for e, _ in terms):
                return None
            tlist = [(s, pow2_nids[e]) for e, s in terms]
        cn = tlist[0][1]
        cv = node_val[cn]
        for s, tn in tlist[1:]:
            tv = node_val[tn]
            nxt = cv + tv if s == 1 else cv - tv
            if nxt < 0 or nxt > val_limit:
                return None
            cn = add_node(nxt, ("+" if s == 1 else "-", cn, tn))
            cv = nxt
        return cn

    def realize_tree(tree):
        k = tree[0]
        if k == "node":
            return val_to_node[tree[1]]
        if k == "chunk":
            return realize_chunk(tree[1])
        _, qt, rem = tree
        qn = realize_tree(qt)
        if qn is None:
            return None
        qb = node_val[qn] * B
        if qb > val_limit:
            return None
        qbn = add_node(qb, ("*", qn, B_nid))
        if rem == 0:
            return qbn
        rn = realize_chunk(rem)
        if rn is None:
            return None
        ov = qb + rem if k == "add" else qb - rem
        if ov < 0 or ov > val_limit:
            return None
        return add_node(ov, ("+" if k == "add" else "-", qbn, rn))

    target_nids = {}

    def realize_target(t):
        if t in target_nids:
            return target_nids[t]
        edge = parent_edge[t]
        if edge is None:
            nid = realize_tree(val_trees[t])
            if nid is None:
                return None
            target_nids[t] = nid
            return nid
        p, mult, sign, ad = edge
        pn = realize_target(p)
        dn = realize_tree(val_trees[ad])
        if pn is None or dn is None:
            return None
        if mult == 1:
            base_n = pn
        elif mult == 2:
            if node_val[pn] * 2 > val_limit:
                return None
            base_n = add_node(node_val[pn] * 2, ("+", pn, pn))
        else:
            if 3 not in val_to_node:
                if 2 not in val_to_node:
                    add_node(2, ("+", val_to_node[1], val_to_node[1]))
                add_node(3, ("+", val_to_node[2], val_to_node[1]))
            if node_val[pn] * 3 > val_limit:
                return None
            base_n = add_node(node_val[pn] * 3, ("*", pn, val_to_node[3]))
        ov = node_val[base_n] + sign * node_val[dn]
        if ov < 0 or ov > val_limit:
            return None
        nid = add_node(ov, ("+" if sign == 1 else "-", base_n, dn))
        target_nids[t] = nid
        return nid

    for t in unmet:
        if realize_target(t) is None:
            return None

    live = set(target_nids.values())
    st = list(live)
    while st:
        u = st.pop()
        ex = node_expr[u]
        if ex is not None:
            for p in (ex[1], ex[2]):
                if p not in live:
                    live.add(p)
                    st.append(p)
    ordered, vis = [], set()

    def dfs(u):
        if u in vis:
            return
        vis.add(u)
        ex = node_expr[u]
        if ex is not None:
            dfs(ex[1])
            dfs(ex[2])
            ordered.append(u)

    for t in unmet:
        dfs(target_nids[t])

    uc = Counter()
    for u in ordered:
        _, p1, p2 = node_expr[u]
        uc[p1] += 1
        uc[p2] += 1
    nid_to_reg, reg_in_use = {}, [False] * num_registers
    for i, _ in enumerate(sv):
        if uc[i] > 0:
            nid_to_reg[i] = i
            reg_in_use[i] = True
    prog = []
    for u in ordered:
        op, p1, p2 = node_expr[u]
        r1, r2 = nid_to_reg[p1], nid_to_reg[p2]
        uc[p1] -= 1
        uc[p2] -= 1
        freed = []
        if uc[p1] == 0:
            freed.append(r1)
        if p2 != p1 and uc[p2] == 0:
            freed.append(r2)
        dst = freed[0] if freed else next((r for r in range(num_registers) if not reg_in_use[r]), None)
        if freed:
            for fr in freed[1:]:
                reg_in_use[fr] = False
        elif dst is not None:
            reg_in_use[dst] = True
        if dst is None:
            return None
        prog.append([op, r1, r2, dst])
        if uc[u] > 0:
            nid_to_reg[u] = dst
        else:
            reg_in_use[dst] = False
    return prog

def process_one(task):
pid, row, prev = task
sv = json.loads(row["starting_values"])
tgts = json.loads(row["targets"])
val_lim = int(row["value_limit"])
nregs = int(row["registers"])
lb = len(set(tgts) - set(sv))
vm = VM(nregs, val_lim)

    prev_len = prev["length"]
    best_prog = prev["program"]
    best_mode = prev["mode"]

    # 1. V5 lowreg with split_exp in (15, 18)
    for se in (15, 18):
        for m in (8, 12, 16, 20):
            cand = build_v5_lowreg_split(sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m)
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and len(cleaned) < len(best_prog):
                best_prog = cleaned
                best_mode = f"V5_lowreg(2^{se},m={m})"

    # 2. V5_MST (Cross-target linear lattice + lowreg BPE)
    for se in (12, 15, 16, 18, 20):
        for m in (4, 8, 12, 16):
            cand = build_v5_mst(sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m)
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and len(cleaned) < len(best_prog):
                best_prog = cleaned
                best_mode = f"V5_MST(2^{se},m={m})"

    return {
        "id": pid,
        "lb": lb,
        "prev_len": prev_len,
        "final_len": len(best_prog),
        "saved": prev_len - len(best_prog),
        "mode": best_mode,
        "improved": len(best_prog) < prev_len,
        "program": best_prog,
    }

def main():
t0 = time.perf_counter()
with open(PUZZLES_CSV, newline="", encoding="utf-8") as f:
rows = list(csv.DictReader(f))
row_map = {r["id"]: r for r in rows}
ordered_ids = [r["id"] for r in rows]
ph1 = json.loads(PH1_JSON.read_text(encoding="utf-8"))

    tasks = [(pid, row_map[pid], ph1[pid]) for pid in ordered_ids]
    results = {}
    with ProcessPoolExecutor(max_workers=12) as pool:
        futs = [pool.submit(process_one, t) for t in tasks]
        done_cnt = 0
        for fut in as_completed(futs):
            res = fut.result()
            results[res["id"]] = res
            done_cnt += 1
            if done_cnt % 100 == 0 or done_cnt == 1000:
                tot_prev = sum(r["prev_len"] for r in results.values())
                tot_new = sum(r["final_len"] for r in results.values())
                wins = sum(1 for r in results.values() if r["improved"])
                print(
                    f"Done: {done_cnt}/1000 | Prev={tot_prev:,} -> New={tot_new:,} "
                    f"(-{tot_prev - tot_new:,}, wins={wins}) | Elapsed={time.perf_counter()-t0:.1f}s",
                    flush=True,
                )

    fwd_ok, rev_ok = 0, 0
    for pid in ordered_ids:
        r = row_map[pid]
        vm = VM(int(r["registers"]), int(r["value_limit"]))
        prog = results[pid]["program"]
        if len(prog) <= 4096 and vm.validate_program(json.loads(r["starting_values"]), json.loads(r["targets"]), prog)[0]:
            fwd_ok += 1

    for pid in reversed(ordered_ids):
        r = row_map[pid]
        vm = VM(int(r["registers"]), int(r["value_limit"]))
        prog = results[pid]["program"]
        if len(prog) <= 4096 and vm.validate_program(json.loads(r["starting_values"]), json.loads(r["targets"]), prog)[0]:
            rev_ok += 1

    with open(SUBMISSION_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "program"])
        for pid in ordered_ids:
            w.writerow([pid, json.dumps(results[pid]["program"], separators=(",", ":"))])

    champs = {
        pid: {"length": results[pid]["final_len"], "mode": results[pid]["mode"], "program": results[pid]["program"]}
        for pid in ordered_ids
    }
    CHAMPIONS_OUT.write_text(json.dumps(champs), encoding="utf-8")

    tot_lb = sum(results[pid]["lb"] for pid in ordered_ids)
    tot_prev = sum(results[pid]["prev_len"] for pid in ordered_ids)
    tot_new = sum(results[pid]["final_len"] for pid in ordered_ids)
    wins = sum(1 for pid in ordered_ids if results[pid]["improved"])
    top10 = sorted(
        [{"id": pid, "prev": results[pid]["prev_len"], "new": results[pid]["final_len"], "saved": results[pid]["saved"], "mode": results[pid]["mode"]} for pid in ordered_ids],
        key=lambda x: x["saved"],
        reverse=True,
    )[:10]

    summary = {
        "total_puzzles": 1000,
        "forward_valid": fwd_ok,
        "reverse_valid": rev_ok,
        "lower_bound_sum": tot_lb,
        "prev_total": tot_prev,
        "new_total": tot_new,
        "saved": tot_prev - tot_new,
        "improved_puzzles": wins,
        "ratio_to_lb": round(tot_new / tot_lb, 2),
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "top10_gains": top10,
    }
    SUMMARY_OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        f"PHASE 2 COMPLETE | Fwd={fwd_ok}/1000 | Rev={rev_ok}/1000 | "
        f"Prev={tot_prev:,} -> New={tot_new:,} (-{tot_prev - tot_new:,}, wins={wins}) | "
        f"Ratio={tot_new/tot_lb:.2f}x | Time={time.perf_counter()-t0:.1f}s",
        flush=True,
    )

if **name** == "**main**":
main()
`

---

## 6. Phase 3 Prototype (V7 Quotient-Factor DAG) (proto_v7.py)

- **Source Path:** C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch\proto_v7.py
- **SHA-256:** 2db895761df166adc90eceaa6b34a40927b869129f2e3858b56c26c7f8980497
- **Notes:** build_v7_quotient_dag definition + Top-20 wide_exp test

`python
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

WORKSPACE = Path(r"c:\Users\Aakash\Documents\PROJECT WEB\SANTA")
SCRATCH = Path(r"C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch")
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(SCRATCH))

from santa_research.core.vm import VM
from v1_v3_v5_lib import to_naf, optimize_v1_ssa

def build_v7_quotient_dag(sv, tgts, val_limit, num_registers=48, split_exp=16, max_bpe_merges=16):
unmet = sorted(set(tgts) - set(sv))
if not unmet:
return []
B = 1 << split_exp
if B > val_limit:
return None

    def est_cost(v):
        if v == 0:
            return 0
        if v in sv or v == 1:
            return 0
        c = 0
        while v >= B:
            v, r = divmod(v, B)
            if r > 0:
                c += min(len(to_naf(r)), len(to_naf(B - r))) + 1
            c += 1
        if v > 0:
            c += max(0, len(to_naf(v)) - 1)
        return c

    # Collect high-frequency pairwise GCDs as optional hub nodes
    gcd_counts = Counter()
    for i in range(len(unmet)):
        for j in range(i + 1, len(unmet)):
            g = math.gcd(unmet[i], unmet[j])
            if g > 16 and g not in sv:
                gcd_counts[g] += 1
    top_gcds = [g for g, cnt in gcd_counts.most_common(6) if cnt >= 2 and est_cost(g) >= 4]

    # Build directed derivation graph:
    # Each target t can be built directly OR from an earlier target p via:
    # - ('mul', p, q): t = p * q (when t % p == 0)
    # - ('div', p, d): t = p // d (when p % t == 0) -> requires p built BEFORE t!
    # - ('qr', p, q, sign, r): t = q * p + sign * r
    # To avoid cycles cleanly, order nodes by (est_cost or topological), or use Prim MST on undirected/directed valid edges:
    in_tree = set(s for s in sv if s > 0)
    parent_edge = {}  # t -> None or edge tuple
    remaining = set(unmet)

    # Seed products & powers in pool for edge lookup
    seed_pool = set(s for s in sv if s > 1)
    for s in list(sv):
        if s > 1:
            cur = s * s
            if cur <= val_limit:
                seed_pool.add(cur)

    while remaining:
        best_opt = None
        best_cost = 10**9
        for t in remaining:
            c_dir = est_cost(t)
            if c_dir < best_cost:
                best_cost = c_dir
                best_opt = (t, None)
            for p in in_tree:
                if p <= 1:
                    continue
                if t % p == 0:
                    q = t // p
                    ec = 1 + est_cost(q)
                    if ec < best_cost:
                        best_cost = ec
                        best_opt = (t, ("mul", p, q))
                elif p % t == 0:
                    d = p // t
                    ec = 1 + est_cost(d)
                    if ec < best_cost:
                        best_cost = ec
                        best_opt = (t, ("div", p, d))
                else:
                    # Quotient-remainder from p: t = q * p +/- r
                    if p < t:
                        q = t // p
                        for q_cand in (q, q + 1):
                            if q_cand <= 0 or q_cand * p > val_limit:
                                continue
                            diff = t - q_cand * p
                            ad = abs(diff)
                            ec = (0 if q_cand == 1 else 1 + est_cost(q_cand)) + (0 if ad == 0 else 1 + est_cost(ad))
                            if ec < best_cost:
                                best_cost = ec
                                best_opt = (t, ("qr", p, q_cand, 1 if diff >= 0 else -1, ad))
                    elif p - t < t:
                        ad = p - t
                        ec = 1 + est_cost(ad)
                        if ec < best_cost:
                            best_cost = ec
                            best_opt = (t, ("qr", p, 1, -1, ad))
        t_pick, edge = best_opt
        in_tree.add(t_pick)
        remaining.remove(t_pick)
        parent_edge[t_pick] = edge

    # Also check if any top_gcd can serve as a shared factor for >=2 targets that had None or expensive edges?
    # First realize the exact parent_edge DAG with low-reg BPE!
    node_val, node_expr, val_to_node = {}, {}, {}
    next_nid = [0]

    def add_node(val, expr):
        if val in val_to_node:
            return val_to_node[val]
        nid = next_nid[0]
        next_nid[0] += 1
        node_val[nid] = val
        node_expr[nid] = expr
        val_to_node[val] = nid
        return nid

    for s in sv:
        add_node(s, None)
    if 1 not in val_to_node:
        add_node(1, ("/", 0, 0))
    pow2_nids = {0: val_to_node[1]}
    for e in range(1, split_exp + 1):
        v = 1 << e
        if v > val_limit:
            break
        pow2_nids[e] = add_node(v, ("+", pow2_nids[e - 1], pow2_nids[e - 1]))
    max_exp = max(pow2_nids.keys())
    B = 1 << max_exp
    B_nid = pow2_nids[max_exp]

    chunks_needed = set()

    def decompose_rec(val):
        if val == 0:
            return None
        if val in val_to_node:
            return ("node", val)
        if val < B:
            chunks_needed.add(val)
            return ("chunk", val)
        q, rem = divmod(val, B)
        if rem > 0 and (q + 1) * B <= val_limit:
            if len(to_naf(B - rem)) < len(to_naf(rem)):
                qt = decompose_rec(q + 1)
                chunks_needed.add(B - rem)
                return ("sub", qt, B - rem)
        qt = decompose_rec(q)
        if rem > 0:
            chunks_needed.add(rem)
        return ("add", qt, rem)

    val_trees = {}
    for t, edge in parent_edge.items():
        if edge is None:
            val_trees[t] = decompose_rec(t)
        elif edge[0] in ("mul", "div"):
            val_trees[edge[2]] = decompose_rec(edge[2])
        else:
            _, _, q_cand, _, ad = edge
            if q_cand > 1:
                val_trees[q_cand] = decompose_rec(q_cand)
            if ad > 0:
                val_trees[ad] = decompose_rec(ad)

    expr_terms = {}
    for v in chunks_needed:
        terms = to_naf(v)
        if len(terms) > 1 and all(e in pow2_nids for e, _ in terms):
            expr_terms[v] = [(s, pow2_nids[e]) for e, s in terms]

    for _ in range(max_bpe_merges):
        pair_counts = Counter()
        for v, tlist in expr_terms.items():
            seen = set()
            for i in range(len(tlist)):
                for j in range(i + 1, len(tlist)):
                    s1, n1 = tlist[i]
                    s2, n2 = tlist[j]
                    if node_val[n1] < node_val[n2]:
                        s1, n1, s2, n2 = s2, n2, s1, n1
                    if n1 == n2:
                        continue
                    key = (s1, n1, s2, n2)
                    if key not in seen:
                        pair_counts[key] += 1
                        seen.add(key)
        if not pair_counts:
            break
        (s1, n1, s2, n2), cnt = pair_counts.most_common(1)[0]
        if cnt < 2:
            break
        m_val = (node_val[n1] + node_val[n2]) if s1 == s2 else (node_val[n1] - node_val[n2])
        if m_val <= 0 or m_val > val_limit:
            break
        m_nid = add_node(m_val, ("+" if s1 == s2 else "-", n1, n2))
        for v, tlist in list(expr_terms.items()):
            i1 = next((k for k, x in enumerate(tlist) if x == (s1, n1)), None)
            i2 = next((k for k, x in enumerate(tlist) if x == (s2, n2) and k != i1), None)
            if i1 is not None and i2 is not None:
                nt = [x for k, x in enumerate(tlist) if k not in (i1, i2)]
                nt.append((s1, m_nid))
                nt.sort(key=lambda x: node_val[x[1]], reverse=True)
                if nt[0][0] == 1:
                    expr_terms[v] = nt

    def realize_chunk(val):
        if val in val_to_node:
            return val_to_node[val]
        tlist = expr_terms.get(val)
        if tlist is None:
            terms = to_naf(val)
            if not all(e in pow2_nids for e, _ in terms):
                return None
            tlist = [(s, pow2_nids[e]) for e, s in terms]
        cn = tlist[0][1]
        cv = node_val[cn]
        for s, tn in tlist[1:]:
            tv = node_val[tn]
            nxt = cv + tv if s == 1 else cv - tv
            if nxt < 0 or nxt > val_limit:
                return None
            cn = add_node(nxt, ("+" if s == 1 else "-", cn, tn))
            cv = nxt
        return cn

    def realize_tree(tree):
        k = tree[0]
        if k == "node":
            return val_to_node[tree[1]]
        if k == "chunk":
            return realize_chunk(tree[1])
        _, qt, rem = tree
        qn = realize_tree(qt)
        if qn is None:
            return None
        qb = node_val[qn] * B
        if qb > val_limit:
            return None
        qbn = add_node(qb, ("*", qn, B_nid))
        if rem == 0:
            return qbn
        rn = realize_chunk(rem)
        if rn is None:
            return None
        ov = qb + rem if k == "add" else qb - rem
        if ov < 0 or ov > val_limit:
            return None
        return add_node(ov, ("+" if k == "add" else "-", qbn, rn))

    target_nids = {}

    def realize_target(t):
        if t in target_nids:
            return target_nids[t]
        if t in val_to_node:
            target_nids[t] = val_to_node[t]
            return val_to_node[t]
        edge = parent_edge[t]
        if edge is None:
            nid = realize_tree(val_trees[t])
            if nid is None:
                return None
            target_nids[t] = nid
            return nid
        ek = edge[0]
        if ek == "mul":
            _, p, q = edge
            pn = realize_target(p)
            qn = realize_tree(val_trees[q])
            if pn is None or qn is None:
                return None
            nid = add_node(t, ("*", pn, qn))
            target_nids[t] = nid
            return nid
        if ek == "div":
            _, p, d = edge
            pn = realize_target(p)
            dn = realize_tree(val_trees[d])
            if pn is None or dn is None:
                return None
            nid = add_node(t, ("/", pn, dn))
            target_nids[t] = nid
            return nid
        _, p, q_cand, sign, ad = edge
        pn = realize_target(p)
        if pn is None:
            return None
        if q_cand == 1:
            base_n = pn
        else:
            qn = realize_tree(val_trees[q_cand])
            if qn is None:
                return None
            bv = node_val[pn] * q_cand
            if bv > val_limit:
                return None
            base_n = add_node(bv, ("*", pn, qn))
        if ad == 0:
            target_nids[t] = base_n
            return base_n
        dn = realize_tree(val_trees[ad])
        if dn is None:
            return None
        ov = node_val[base_n] + sign * node_val[dn]
        if ov < 0 or ov > val_limit:
            return None
        nid = add_node(ov, ("+" if sign == 1 else "-", base_n, dn))
        target_nids[t] = nid
        return nid

    for t in unmet:
        if realize_target(t) is None:
            return None

    live = set(target_nids.values())
    st = list(live)
    while st:
        u = st.pop()
        ex = node_expr[u]
        if ex is not None:
            for p in (ex[1], ex[2]):
                if p not in live:
                    live.add(p)
                    st.append(p)
    ordered, vis = [], set()

    def dfs(u):
        if u in vis:
            return
        vis.add(u)
        ex = node_expr[u]
        if ex is not None:
            dfs(ex[1])
            dfs(ex[2])
            ordered.append(u)

    for t in unmet:
        dfs(target_nids[t])

    uc = Counter()
    for u in ordered:
        _, p1, p2 = node_expr[u]
        uc[p1] += 1
        uc[p2] += 1
    nid_to_reg, reg_in_use = {}, [False] * num_registers
    for i, _ in enumerate(sv):
        if uc[i] > 0:
            nid_to_reg[i] = i
            reg_in_use[i] = True
    prog = []
    for u in ordered:
        op, p1, p2 = node_expr[u]
        r1, r2 = nid_to_reg[p1], nid_to_reg[p2]
        uc[p1] -= 1
        uc[p2] -= 1
        freed = []
        if uc[p1] == 0:
            freed.append(r1)
        if p2 != p1 and uc[p2] == 0:
            freed.append(r2)
        dst = freed[0] if freed else next((r for r in range(num_registers) if not reg_in_use[r]), None)
        if freed:
            for fr in freed[1:]:
                reg_in_use[fr] = False
        elif dst is not None:
            reg_in_use[dst] = True
        if dst is None:
            return None
        prog.append([op, r1, r2, dst])
        if uc[u] > 0:
            nid_to_reg[u] = dst
        else:
            reg_in_use[dst] = False
    return prog

with open(WORKSPACE / "puzzles.csv", newline="", encoding="utf-8") as f:
puz = {r["id"]: r for r in csv.DictReader(f)}
ph2 = json.loads((SCRATCH / "champions_1000_phase2.json").read_text(encoding="utf-8"))

wide = []
for pid, r in puz.items():
tgts = json.loads(r["targets"])
if max(tgts) / max(1, min(tgts)) >= 1e4:
wide.append((ph2[pid]["length"], pid, r))
wide.sort(reverse=True)

tot_prev, tot_new, wins = 0, 0, 0
for prev_l, pid, r in wide[:20]:
sv = json.loads(r["starting_values"])
tgts = json.loads(r["targets"])
vl = int(r["value_limit"])
nr = int(r["registers"])
vm = VM(nr, vl)
best = prev_l
best_cfg = ph2[pid]["mode"]
for se in (12, 15, 16, 18, 20):
for m in (8, 12, 16):
c = build_v7_quotient_dag(sv, tgts, vl, nr, split_exp=se, max_bpe_merges=m)
if c is not None and vm.validate_program(sv, tgts, c)[0]:
cl = optimize_v1_ssa(sv, tgts, c, vl, nr, deduplicate_ever=True)
l = len(cl) if (cl is not None and vm.validate_program(sv, tgts, cl)[0]) else len(c)
if l < best:
best = l
best_cfg = f"V7(2^{se},m={m})"
tot_prev += prev_l
tot_new += best
if best < prev_l:
wins += 1
print(f" WIN {pid}: {prev_l} -> {best} (-{prev_l - best}) via {best_cfg}")
print(f"Top 20 wide_exp: prev={tot_prev} -> new={tot_new} (-{tot_prev - tot_new}), wins={wins}/20")
`

---

## 7. Phase 3 Runner (V7 across 1,000 puzzles) (run_phase3.py)

- **Source Path:** C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch\run_phase3.py
- **SHA-256:** 0d5c454b6a100675ab6f7b21d13317fabc50fb44527b648797ca85e199b707a9
- **Notes:** 270,570 -> 252,573 (-17,997, 805 wins), 1,000/1,000 valid

`python
import ast
import csv
import json
import math
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

WORKSPACE = Path(r"c:\Users\Aakash\Documents\PROJECT WEB\SANTA")
SCRATCH = Path(r"C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch")
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(SCRATCH))

from santa_research.core.vm import VM
from v1_v3_v5_lib import optimize_v1_ssa, to_naf

# Load build_v7_quotient_dag cleanly from proto_v7.py

\_src = (SCRATCH / "proto_v7.py").read_text(encoding="utf-8")
\_tree = ast.parse(\_src)
\_fn_src = next(
ast.get_source_segment(\_src, n)
for n in \_tree.body
if isinstance(n, ast.FunctionDef) and n.name == "build_v7_quotient_dag"
)
exec(\_fn_src, globals())

PUZZLES_CSV = WORKSPACE / "puzzles.csv"
PH2_JSON = SCRATCH / "champions_1000_phase2.json"
SUBMISSION_OUT = WORKSPACE / "submission_1000_phase3.csv"
CHAMPIONS_OUT = SCRATCH / "champions_1000_phase3.json"
SUMMARY_OUT = SCRATCH / "summary_1000_phase3.json"

def \_try_clean(sv, tgts, cand, val_lim, nregs, vm):
if cand is None:
return None
best = cand if vm.validate_program(sv, tgts, cand)[0] else None
for dedup in (True, False):
cleaned = optimize_v1_ssa(sv, tgts, cand, val_lim, nregs, deduplicate_ever=dedup)
if cleaned is not None and vm.validate_program(sv, tgts, cleaned)[0]:
if best is None or len(cleaned) < len(best):
best = cleaned
break
return best

def process_one(task):
pid, row, prev = task
sv = json.loads(row["starting_values"])
tgts = json.loads(row["targets"])
val_lim = int(row["value_limit"])
nregs = int(row["registers"])
lb = len(set(tgts) - set(sv))
vm = VM(nregs, val_lim)

    prev_len = prev["length"]
    best_prog = prev["program"]
    best_mode = prev["mode"]

    for se in (12, 15, 16, 18, 20):
        for m in (8, 12, 16):
            cand = build_v7_quotient_dag(sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m)
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and len(cleaned) < len(best_prog):
                best_prog = cleaned
                best_mode = f"V7(2^{se},m={m})"

    return {
        "id": pid,
        "lb": lb,
        "prev_len": prev_len,
        "final_len": len(best_prog),
        "saved": prev_len - len(best_prog),
        "mode": best_mode,
        "improved": len(best_prog) < prev_len,
        "program": best_prog,
    }

def main():
t0 = time.perf_counter()
with open(PUZZLES_CSV, newline="", encoding="utf-8") as f:
rows = list(csv.DictReader(f))
row_map = {r["id"]: r for r in rows}
ordered_ids = [r["id"] for r in rows]
ph2 = json.loads(PH2_JSON.read_text(encoding="utf-8"))

    tasks = [(pid, row_map[pid], ph2[pid]) for pid in ordered_ids]
    results = {}
    with ProcessPoolExecutor(max_workers=12) as pool:
        futs = [pool.submit(process_one, t) for t in tasks]
        done_cnt = 0
        for fut in as_completed(futs):
            res = fut.result()
            results[res["id"]] = res
            done_cnt += 1
            if done_cnt % 100 == 0 or done_cnt == 1000:
                tot_prev = sum(r["prev_len"] for r in results.values())
                tot_new = sum(r["final_len"] for r in results.values())
                wins = sum(1 for r in results.values() if r["improved"])
                print(
                    f"Done: {done_cnt}/1000 | Prev={tot_prev:,} -> New={tot_new:,} "
                    f"(-{tot_prev - tot_new:,}, wins={wins}) | Elapsed={time.perf_counter()-t0:.1f}s",
                    flush=True,
                )

    fwd_ok, rev_ok = 0, 0
    for pid in ordered_ids:
        r = row_map[pid]
        vm = VM(int(r["registers"]), int(r["value_limit"]))
        prog = results[pid]["program"]
        if len(prog) <= 4096 and vm.validate_program(json.loads(r["starting_values"]), json.loads(r["targets"]), prog)[0]:
            fwd_ok += 1

    for pid in reversed(ordered_ids):
        r = row_map[pid]
        vm = VM(int(r["registers"]), int(r["value_limit"]))
        prog = results[pid]["program"]
        if len(prog) <= 4096 and vm.validate_program(json.loads(r["starting_values"]), json.loads(r["targets"]), prog)[0]:
            rev_ok += 1

    with open(SUBMISSION_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "program"])
        for pid in ordered_ids:
            w.writerow([pid, json.dumps(results[pid]["program"], separators=(",", ":"))])

    champs = {
        pid: {"length": results[pid]["final_len"], "mode": results[pid]["mode"], "program": results[pid]["program"]}
        for pid in ordered_ids
    }
    CHAMPIONS_OUT.write_text(json.dumps(champs), encoding="utf-8")

    tot_lb = sum(results[pid]["lb"] for pid in ordered_ids)
    tot_prev = sum(results[pid]["prev_len"] for pid in ordered_ids)
    tot_new = sum(results[pid]["final_len"] for pid in ordered_ids)
    wins = sum(1 for pid in ordered_ids if results[pid]["improved"])
    top10 = sorted(
        [{"id": pid, "prev": results[pid]["prev_len"], "new": results[pid]["final_len"], "saved": results[pid]["saved"], "mode": results[pid]["mode"]} for pid in ordered_ids],
        key=lambda x: x["saved"],
        reverse=True,
    )[:10]

    summary = {
        "total_puzzles": 1000,
        "forward_valid": fwd_ok,
        "reverse_valid": rev_ok,
        "lower_bound_sum": tot_lb,
        "prev_total": tot_prev,
        "new_total": tot_new,
        "saved": tot_prev - tot_new,
        "improved_puzzles": wins,
        "ratio_to_lb": round(tot_new / tot_lb, 2),
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "top10_gains": top10,
    }
    SUMMARY_OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        f"PHASE 3 COMPLETE | Fwd={fwd_ok}/1000 | Rev={rev_ok}/1000 | "
        f"Prev={tot_prev:,} -> New={tot_new:,} (-{tot_prev - tot_new:,}, wins={wins}) | "
        f"Ratio={tot_new/tot_lb:.2f}x | Time={time.perf_counter()-t0:.1f}s",
        flush=True,
    )

if **name** == "**main**":
main()
`

---

## 8. Phase 4 Prototype (V8 GCD Hub DAG) (proto_v8.py)

- **Source Path:** C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch\proto_v8.py
- **SHA-256:** 88ef4263c17548d1ea580b38c2677621748ea1a81974a5008a736d46ebab14a6
- **Notes:** build_v8_hub_dag definition + 10-puzzle test

`python
import ast
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

WORKSPACE = Path(r"c:\Users\Aakash\Documents\PROJECT WEB\SANTA")
SCRATCH = Path(r"C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch")
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(SCRATCH))

from santa_research.core.vm import VM
from v1_v3_v5_lib import to_naf, optimize_v1_ssa

def build_v8_hub_dag(sv, tgts, val_limit, num_registers=48, split_exp=16, max_bpe_merges=16, use_gcd_hubs=True):
unmet = sorted(set(tgts) - set(sv))
if not unmet:
return []
B = 1 << split_exp
if B > val_limit:
return None

    def est_cost(v):
        if v == 0 or v in sv or v == 1:
            return 0
        c = 0
        while v >= B:
            v, r = divmod(v, B)
            if r > 0:
                c += min(len(to_naf(r)), len(to_naf(B - r))) + 1
            c += 1
        if v > 0:
            c += max(0, len(to_naf(v)) - 1)
        return c

    hubs = []
    if use_gcd_hubs:
        gcd_counts = Counter()
        for i in range(len(unmet)):
            for j in range(i + 1, len(unmet)):
                g = math.gcd(unmet[i], unmet[j])
                if g > 16 and g not in sv and g not in unmet:
                    gcd_counts[g] += 1
        # Pick up to 3 high-leverage GCD hubs
        for g, cnt in gcd_counts.most_common(3):
            if cnt >= 2 and est_cost(g) >= 4:
                hubs.append(g)

    # Order: hubs first (so targets can derive from them), then targets
    in_tree = set(s for s in sv if s > 0)
    parent_edge = {}
    for h in hubs:
        # Derive hub from best existing node or directly
        best_e = None
        best_c = est_cost(h)
        for p in in_tree:
            if p <= 1:
                continue
            if h % p == 0:
                q = h // p
                ec = 1 + est_cost(q)
                if ec < best_c:
                    best_c = ec
                    best_e = ("mul", p, q)
            elif p < h:
                q = h // p
                for qc in (q, q + 1):
                    if qc > 0 and qc * p <= val_limit:
                        ad = abs(h - qc * p)
                        ec = (0 if qc == 1 else 1 + est_cost(qc)) + (0 if ad == 0 else 1 + est_cost(ad))
                        if ec < best_c:
                            best_c = ec
                            best_e = ("qr", p, qc, 1 if h >= qc * p else -1, ad)
        parent_edge[h] = best_e
        in_tree.add(h)

    remaining = set(unmet)
    while remaining:
        best_opt = None
        best_cost = 10**9
        for t in remaining:
            c_dir = est_cost(t)
            if c_dir < best_cost:
                best_cost = c_dir
                best_opt = (t, None)
            for p in in_tree:
                if p <= 1:
                    continue
                if t % p == 0:
                    q = t // p
                    ec = 1 + est_cost(q)
                    if ec < best_cost:
                        best_cost = ec
                        best_opt = (t, ("mul", p, q))
                elif p % t == 0:
                    d = p // t
                    ec = 1 + est_cost(d)
                    if ec < best_cost:
                        best_cost = ec
                        best_opt = (t, ("div", p, d))
                else:
                    if p < t:
                        q = t // p
                        for qc in (q, q + 1):
                            if qc <= 0 or qc * p > val_limit:
                                continue
                            diff = t - qc * p
                            ad = abs(diff)
                            ec = (0 if qc == 1 else 1 + est_cost(qc)) + (0 if ad == 0 else 1 + est_cost(ad))
                            if ec < best_cost:
                                best_cost = ec
                                best_opt = (t, ("qr", p, qc, 1 if diff >= 0 else -1, ad))
                    elif p - t < t:
                        ad = p - t
                        ec = 1 + est_cost(ad)
                        if ec < best_cost:
                            best_cost = ec
                            best_opt = (t, ("qr", p, 1, -1, ad))
        t_pick, edge = best_opt
        in_tree.add(t_pick)
        remaining.remove(t_pick)
        parent_edge[t_pick] = edge

    node_val, node_expr, val_to_node = {}, {}, {}
    next_nid = [0]

    def add_node(val, expr):
        if val in val_to_node:
            return val_to_node[val]
        nid = next_nid[0]
        next_nid[0] += 1
        node_val[nid] = val
        node_expr[nid] = expr
        val_to_node[val] = nid
        return nid

    for s in sv:
        add_node(s, None)
    if 1 not in val_to_node:
        add_node(1, ("/", 0, 0))
    pow2_nids = {0: val_to_node[1]}
    for e in range(1, split_exp + 1):
        v = 1 << e
        if v > val_limit:
            break
        pow2_nids[e] = add_node(v, ("+", pow2_nids[e - 1], pow2_nids[e - 1]))
    max_exp = max(pow2_nids.keys())
    B = 1 << max_exp
    B_nid = pow2_nids[max_exp]

    chunks_needed = set()

    def decompose_rec(val):
        if val == 0:
            return None
        if val in val_to_node:
            return ("node", val)
        if val < B:
            chunks_needed.add(val)
            return ("chunk", val)
        q, rem = divmod(val, B)
        if rem > 0 and (q + 1) * B <= val_limit:
            if len(to_naf(B - rem)) < len(to_naf(rem)):
                qt = decompose_rec(q + 1)
                chunks_needed.add(B - rem)
                return ("sub", qt, B - rem)
        qt = decompose_rec(q)
        if rem > 0:
            chunks_needed.add(rem)
        return ("add", qt, rem)

    val_trees = {}
    for t, edge in parent_edge.items():
        if edge is None:
            val_trees[t] = decompose_rec(t)
        elif edge[0] in ("mul", "div"):
            val_trees[edge[2]] = decompose_rec(edge[2])
        else:
            _, _, qc, _, ad = edge
            if qc > 1:
                val_trees[qc] = decompose_rec(qc)
            if ad > 0:
                val_trees[ad] = decompose_rec(ad)

    expr_terms = {}
    for v in chunks_needed:
        terms = to_naf(v)
        if len(terms) > 1 and all(e in pow2_nids for e, _ in terms):
            expr_terms[v] = [(s, pow2_nids[e]) for e, s in terms]

    for _ in range(max_bpe_merges):
        pair_counts = Counter()
        for v, tlist in expr_terms.items():
            seen = set()
            for i in range(len(tlist)):
                for j in range(i + 1, len(tlist)):
                    s1, n1 = tlist[i]
                    s2, n2 = tlist[j]
                    if node_val[n1] < node_val[n2]:
                        s1, n1, s2, n2 = s2, n2, s1, n1
                    if n1 == n2:
                        continue
                    key = (s1, n1, s2, n2)
                    if key not in seen:
                        pair_counts[key] += 1
                        seen.add(key)
        if not pair_counts:
            break
        (s1, n1, s2, n2), cnt = pair_counts.most_common(1)[0]
        if cnt < 2:
            break
        m_val = (node_val[n1] + node_val[n2]) if s1 == s2 else (node_val[n1] - node_val[n2])
        if m_val <= 0 or m_val > val_limit:
            break
        m_nid = add_node(m_val, ("+" if s1 == s2 else "-", n1, n2))
        for v, tlist in list(expr_terms.items()):
            i1 = next((k for k, x in enumerate(tlist) if x == (s1, n1)), None)
            i2 = next((k for k, x in enumerate(tlist) if x == (s2, n2) and k != i1), None)
            if i1 is not None and i2 is not None:
                nt = [x for k, x in enumerate(tlist) if k not in (i1, i2)]
                nt.append((s1, m_nid))
                nt.sort(key=lambda x: node_val[x[1]], reverse=True)
                if nt[0][0] == 1:
                    expr_terms[v] = nt

    def realize_chunk(val):
        if val in val_to_node:
            return val_to_node[val]
        tlist = expr_terms.get(val)
        if tlist is None:
            terms = to_naf(val)
            if not all(e in pow2_nids for e, _ in terms):
                return None
            tlist = [(s, pow2_nids[e]) for e, s in terms]
        cn = tlist[0][1]
        cv = node_val[cn]
        for s, tn in tlist[1:]:
            tv = node_val[tn]
            nxt = cv + tv if s == 1 else cv - tv
            if nxt < 0 or nxt > val_limit:
                return None
            cn = add_node(nxt, ("+" if s == 1 else "-", cn, tn))
            cv = nxt
        return cn

    def realize_tree(tree):
        k = tree[0]
        if k == "node":
            return val_to_node[tree[1]]
        if k == "chunk":
            return realize_chunk(tree[1])
        _, qt, rem = tree
        qn = realize_tree(qt)
        if qn is None:
            return None
        qb = node_val[qn] * B
        if qb > val_limit:
            return None
        qbn = add_node(qb, ("*", qn, B_nid))
        if rem == 0:
            return qbn
        rn = realize_chunk(rem)
        if rn is None:
            return None
        ov = qb + rem if k == "add" else qb - rem
        if ov < 0 or ov > val_limit:
            return None
        return add_node(ov, ("+" if k == "add" else "-", qbn, rn))

    target_nids = {}

    def realize_target(t):
        if t in target_nids:
            return target_nids[t]
        if t in val_to_node:
            target_nids[t] = val_to_node[t]
            return val_to_node[t]
        edge = parent_edge[t]
        if edge is None:
            nid = realize_tree(val_trees[t])
            if nid is None:
                return None
            target_nids[t] = nid
            return nid
        ek = edge[0]
        if ek == "mul":
            _, p, q = edge
            pn = realize_target(p)
            qn = realize_tree(val_trees[q])
            if pn is None or qn is None:
                return None
            nid = add_node(t, ("*", pn, qn))
            target_nids[t] = nid
            return nid
        if ek == "div":
            _, p, d = edge
            pn = realize_target(p)
            dn = realize_tree(val_trees[d])
            if pn is None or dn is None:
                return None
            nid = add_node(t, ("/", pn, dn))
            target_nids[t] = nid
            return nid
        _, p, qc, sign, ad = edge
        pn = realize_target(p)
        if pn is None:
            return None
        if qc == 1:
            base_n = pn
        else:
            qn = realize_tree(val_trees[qc])
            if qn is None:
                return None
            bv = node_val[pn] * qc
            if bv > val_limit:
                return None
            base_n = add_node(bv, ("*", pn, qn))
        if ad == 0:
            target_nids[t] = base_n
            return base_n
        dn = realize_tree(val_trees[ad])
        if dn is None:
            return None
        ov = node_val[base_n] + sign * node_val[dn]
        if ov < 0 or ov > val_limit:
            return None
        nid = add_node(ov, ("+" if sign == 1 else "-", base_n, dn))
        target_nids[t] = nid
        return nid

    for t in unmet:
        if realize_target(t) is None:
            return None

    live = set(target_nids[t] for t in unmet)
    st = list(live)
    while st:
        u = st.pop()
        ex = node_expr[u]
        if ex is not None:
            for p in (ex[1], ex[2]):
                if p not in live:
                    live.add(p)
                    st.append(p)
    ordered, vis = [], set()

    def dfs(u):
        if u in vis:
            return
        vis.add(u)
        ex = node_expr[u]
        if ex is not None:
            dfs(ex[1])
            dfs(ex[2])
            ordered.append(u)

    for t in unmet:
        dfs(target_nids[t])

    uc = Counter()
    for u in ordered:
        _, p1, p2 = node_expr[u]
        uc[p1] += 1
        uc[p2] += 1
    nid_to_reg, reg_in_use = {}, [False] * num_registers
    for i, _ in enumerate(sv):
        if uc[i] > 0:
            nid_to_reg[i] = i
            reg_in_use[i] = True
    prog = []
    for u in ordered:
        op, p1, p2 = node_expr[u]
        r1, r2 = nid_to_reg[p1], nid_to_reg[p2]
        uc[p1] -= 1
        uc[p2] -= 1
        freed = []
        if uc[p1] == 0:
            freed.append(r1)
        if p2 != p1 and uc[p2] == 0:
            freed.append(r2)
        dst = freed[0] if freed else next((r for r in range(num_registers) if not reg_in_use[r]), None)
        if freed:
            for fr in freed[1:]:
                reg_in_use[fr] = False
        elif dst is not None:
            reg_in_use[dst] = True
        if dst is None:
            return None
        prog.append([op, r1, r2, dst])
        if uc[u] > 0:
            nid_to_reg[u] = dst
        else:
            reg_in_use[dst] = False
    return prog

with open(WORKSPACE / "puzzles.csv", newline="", encoding="utf-8") as f:
puz = {r["id"]: r for r in csv.DictReader(f)}
ph3 = json.loads((SCRATCH / "champions_1000_phase3.json").read_text(encoding="utf-8"))

sample_ids = [
"scored_0001", "scored_0028", "scored_0069", "scored_0133", "scored_0217",
"scored_0321", "scored_0436", "scored_0567", "scored_0744", "scored_0862",
]
tot_p, tot_n, wins = 0, 0, 0
for pid in sample_ids:
r = puz[pid]
sv, tgts = json.loads(r["starting_values"]), json.loads(r["targets"])
vl, nr = int(r["value_limit"]), int(r["registers"])
vm = VM(nr, vl)
prev_l = ph3[pid]["length"]
best_l = prev_l
best_m = ph3[pid]["mode"]
for se in (12, 14, 15, 16, 18, 20):
for m in (4, 20, 24):
for uh in (True, False):
c = build_v8_hub_dag(sv, tgts, vl, nr, split_exp=se, max_bpe_merges=m, use_gcd_hubs=uh)
if c is not None and vm.validate_program(sv, tgts, c)[0]:
cl = optimize_v1_ssa(sv, tgts, c, vl, nr, deduplicate_ever=True)
l = len(cl) if (cl is not None and vm.validate_program(sv, tgts, cl)[0]) else len(c)
if l < best_l:
best_l = l
best_m = f"V8(2^{se},m={m},h={int(uh)})"
tot_p += prev_l
tot_n += best_l
if best_l < prev_l:
wins += 1
print(f" WIN {pid}: {prev_l} -> {best_l} (-{prev_l - best_l}) via {best_m}")
print(f"Sample 10: prev={tot_p} -> new={tot_n} (-{tot_p - tot_n}), wins={wins}/10")
`

---

## 9. Phase 4 Runner (V8 across 1,000 puzzles) (run_phase4.py)

- **Source Path:** C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch\run_phase4.py
- **SHA-256:** 96fb57a26af8fe62e6e21a99871853ba5f7532ed8506a58e85d49f987d686a59
- **Notes:** 252,573 -> 248,832 (-3,741, 677 wins), 1,000/1,000 valid

`python
import ast
import csv
import json
import math
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

WORKSPACE = Path(r"c:\Users\Aakash\Documents\PROJECT WEB\SANTA")
SCRATCH = Path(r"C:\Users\Aakash\.gemini\antigravity\brain\c5e0e6de-68e3-4951-abfe-9074a4913d93\scratch")
sys.path.insert(0, str(WORKSPACE))
sys.path.insert(0, str(SCRATCH))

from santa_research.core.vm import VM
from v1_v3_v5_lib import optimize_v1_ssa, to_naf

\_src = (SCRATCH / "proto_v8.py").read_text(encoding="utf-8")
\_tree = ast.parse(\_src)
\_fn_src = next(
ast.get_source_segment(\_src, n)
for n in \_tree.body
if isinstance(n, ast.FunctionDef) and n.name == "build_v8_hub_dag"
)
exec(\_fn_src, globals())

PUZZLES_CSV = WORKSPACE / "puzzles.csv"
PH3_JSON = SCRATCH / "champions_1000_phase3.json"
SUBMISSION_OUT = WORKSPACE / "submission_1000_phase4.csv"
CHAMPIONS_OUT = SCRATCH / "champions_1000_phase4.json"
SUMMARY_OUT = SCRATCH / "summary_1000_phase4.json"

def \_try_clean(sv, tgts, cand, val_lim, nregs, vm):
if cand is None:
return None
best = cand if vm.validate_program(sv, tgts, cand)[0] else None
for dedup in (True, False):
cleaned = optimize_v1_ssa(sv, tgts, cand, val_lim, nregs, deduplicate_ever=dedup)
if cleaned is not None and vm.validate_program(sv, tgts, cleaned)[0]:
if best is None or len(cleaned) < len(best):
best = cleaned
break
return best

def process_one(task):
pid, row, prev = task
sv = json.loads(row["starting_values"])
tgts = json.loads(row["targets"])
val_lim = int(row["value_limit"])
nregs = int(row["registers"])
lb = len(set(tgts) - set(sv))
vm = VM(nregs, val_lim)

    prev_len = prev["length"]
    best_prog = prev["program"]
    best_mode = prev["mode"]

    # Test V8 with GCD hubs across split_exp & BPE budgets + 2^14 / m in (4, 20, 24) without hubs
    for se in (12, 14, 15, 16, 18, 20):
        for m in (4, 12, 16, 20, 24):
            cand = build_v8_hub_dag(sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m, use_gcd_hubs=True)
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and len(cleaned) < len(best_prog):
                best_prog = cleaned
                best_mode = f"V8_hub(2^{se},m={m})"
        if se == 14:
            for m in (8, 12, 16, 20, 24):
                cand = build_v8_hub_dag(sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m, use_gcd_hubs=False)
                cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
                if cleaned is not None and len(cleaned) < len(best_prog):
                    best_prog = cleaned
                    best_mode = f"V8(2^{se},m={m})"

    return {
        "id": pid,
        "lb": lb,
        "prev_len": prev_len,
        "final_len": len(best_prog),
        "saved": prev_len - len(best_prog),
        "mode": best_mode,
        "improved": len(best_prog) < prev_len,
        "program": best_prog,
    }

def main():
t0 = time.perf_counter()
with open(PUZZLES_CSV, newline="", encoding="utf-8") as f:
rows = list(csv.DictReader(f))
row_map = {r["id"]: r for r in rows}
ordered_ids = [r["id"] for r in rows]
ph3 = json.loads(PH3_JSON.read_text(encoding="utf-8"))

    tasks = [(pid, row_map[pid], ph3[pid]) for pid in ordered_ids]
    results = {}
    with ProcessPoolExecutor(max_workers=12) as pool:
        futs = [pool.submit(process_one, t) for t in tasks]
        done_cnt = 0
        for fut in as_completed(futs):
            res = fut.result()
            results[res["id"]] = res
            done_cnt += 1
            if done_cnt % 100 == 0 or done_cnt == 1000:
                tot_prev = sum(r["prev_len"] for r in results.values())
                tot_new = sum(r["final_len"] for r in results.values())
                wins = sum(1 for r in results.values() if r["improved"])
                print(
                    f"Done: {done_cnt}/1000 | Prev={tot_prev:,} -> New={tot_new:,} "
                    f"(-{tot_prev - tot_new:,}, wins={wins}) | Elapsed={time.perf_counter()-t0:.1f}s",
                    flush=True,
                )

    fwd_ok, rev_ok = 0, 0
    for pid in ordered_ids:
        r = row_map[pid]
        vm = VM(int(r["registers"]), int(r["value_limit"]))
        prog = results[pid]["program"]
        if len(prog) <= 4096 and vm.validate_program(json.loads(r["starting_values"]), json.loads(r["targets"]), prog)[0]:
            fwd_ok += 1

    for pid in reversed(ordered_ids):
        r = row_map[pid]
        vm = VM(int(r["registers"]), int(r["value_limit"]))
        prog = results[pid]["program"]
        if len(prog) <= 4096 and vm.validate_program(json.loads(r["starting_values"]), json.loads(r["targets"]), prog)[0]:
            rev_ok += 1

    with open(SUBMISSION_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "program"])
        for pid in ordered_ids:
            w.writerow([pid, json.dumps(results[pid]["program"], separators=(",", ":"))])

    champs = {
        pid: {"length": results[pid]["final_len"], "mode": results[pid]["mode"], "program": results[pid]["program"]}
        for pid in ordered_ids
    }
    CHAMPIONS_OUT.write_text(json.dumps(champs), encoding="utf-8")

    tot_lb = sum(results[pid]["lb"] for pid in ordered_ids)
    tot_prev = sum(results[pid]["prev_len"] for pid in ordered_ids)
    tot_new = sum(results[pid]["final_len"] for pid in ordered_ids)
    wins = sum(1 for pid in ordered_ids if results[pid]["improved"])
    top10 = sorted(
        [{"id": pid, "prev": results[pid]["prev_len"], "new": results[pid]["final_len"], "saved": results[pid]["saved"], "mode": results[pid]["mode"]} for pid in ordered_ids],
        key=lambda x: x["saved"],
        reverse=True,
    )[:10]

    summary = {
        "total_puzzles": 1000,
        "forward_valid": fwd_ok,
        "reverse_valid": rev_ok,
        "lower_bound_sum": tot_lb,
        "prev_total": tot_prev,
        "new_total": tot_new,
        "saved": tot_prev - tot_new,
        "improved_puzzles": wins,
        "ratio_to_lb": round(tot_new / tot_lb, 2),
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "top10_gains": top10,
    }
    SUMMARY_OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        f"PHASE 4 COMPLETE | Fwd={fwd_ok}/1000 | Rev={rev_ok}/1000 | "
        f"Prev={tot_prev:,} -> New={tot_new:,} (-{tot_prev - tot_new:,}, wins={wins}) | "
        f"Ratio={tot_new/tot_lb:.2f}x | Time={time.perf_counter()-t0:.1f}s",
        flush=True,
    )

if **name** == "**main**":
main()
`
---

## 10. Unified End-to-End Pipeline (Phases 0 to 9) (`run_all_phases.py`)

* **Source Path:** `c:\Users\Aakash\Documents\PROJECT WEB\SANTA\run_all_phases.py`
* **SHA-256:** `86038264cd2e64a791215ef9c70bf8d633987edf4d4009157a30373659d3dc05`
* **Notes:** Single self-contained script reproducing Phases 0, 1, 2, 3, 4, 6, 7, 8, and 9 from scratch on `puzzles.csv` (Phase 5 rejected and skipped).

```python
"""
Santa 2026 — Unified End-to-End Solver Pipeline (Phases 0 to 9)
=================================================================
Reproduces the complete solver pipeline from scratch on raw `puzzles.csv`:
  - Phase 0 (Baseline): V3 (Signed NAF + MST) + V5 (Low-Reg BPE + Factor Tree) + V1 SSA Cleanup
  - Phase 1: Adaptive V5 (split_exp 12/16/20/24, m 0..8) + V6 (Signed Windowed Horner W=5..7)
  - Phase 2: V5_lowreg (2^15, 2^18) + V5_MST (Cross-Target Linear Lattice c*P +/- Delta)
  - Phase 3: V7 (Quotient-Remainder & Exact Division DAG)
  - Phase 4: V8 (Topological GCD Hub DAG)
  - Phase 5: [REJECTED] Bounded Bidirectional Search (0/40 wins, 0.80% hit rate; skipped)
  - Phase 6: Smooth Non-Power-of-2 Bases (3^k, 5^k, 6^k, 7^k, 10^k, 11^k, 12^k, seed^k) inside V8
  - Phase 7: Register-Aware Sethi-Ullman Scheduling + Subtree Clustering + Expanded BPE (m<=28)
  - Phase 8: Prime-Smooth Residual Chains (factoring q and r via {3, 5, 7, 9, 15, 25, seeds})
  - Phase 9: Cost-Guided Beam Search (width=8) on top 100 costliest puzzles

Usage:
  python run_all_phases.py                 # Full 1,000-puzzle run -> repro_output/
  python run_all_phases.py --limit 10      # Quick 10-puzzle smoke test
  python run_all_phases.py --workers 12    # Set ProcessPoolExecutor worker count
"""

import argparse
import csv
import json
import math
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parent
if str(WORKSPACE) not in sys.path:
    sys.path.insert(0, str(WORKSPACE))

from santa_research.core.vm import VM


# ==============================================================================
# CORE HELPERS: NAF & V1 SSA CLEANUP
# ==============================================================================

def to_naf(n: int):
    """Return list of (exp, sign) from highest exp to lowest for positive integer n."""
    if n == 0:
        return []
    terms = []
    k = 0
    while n > 0:
        if n & 1:
            d = 2 - (n & 3)  # +1 if n%4==1, -1 if n%4==3
            terms.append((k, d))
            n -= d
        n >>= 1
        k += 1
    terms.reverse()
    return terms


def naf_cost(n: int, available_exps: set) -> int:
    if n <= 0:
        return 0
    if n in (1 << e for e in available_exps):
        return 0
    terms = to_naf(n)
    return max(0, len(terms) - 1)


def emit_naf_into_reg(val: int, pow_regs: dict, dst_reg: int, prog: list, regs_val: list, val_limit: int) -> bool:
    """Emit signed-NAF instructions to build `val` (>0) into `dst_reg` using `pow_regs` {exp: reg}."""
    terms = to_naf(val)
    if not terms:
        return False
    if len(terms) == 1:
        return True

    e0, _ = terms[0]
    e1, s1 = terms[1]
    if e0 not in pow_regs or e1 not in pow_regs:
        return False
    op1 = '+' if s1 > 0 else '-'
    r0, r1 = pow_regs[e0], pow_regs[e1]
    res = regs_val[r0] + regs_val[r1] if op1 == '+' else regs_val[r0] - regs_val[r1]
    if res < 0 or res > val_limit:
        return False
    prog.append([op1, r0, r1, dst_reg])
    regs_val[dst_reg] = res

    for ek, sk in terms[2:]:
        if ek not in pow_regs:
            return False
        op = '+' if sk > 0 else '-'
        rk = pow_regs[ek]
        res = regs_val[dst_reg] + regs_val[rk] if op == '+' else regs_val[dst_reg] - regs_val[rk]
        if res < 0 or res > val_limit:
            return False
        prog.append([op, dst_reg, rk, dst_reg])
        regs_val[dst_reg] = res
    return True


def optimize_v1_ssa(starting_values, targets, program, value_limit, num_registers=48, deduplicate_ever=True):
    """V1: Copy-folding (*1, +0, -0, /1) + Value-Numbering (CSE) + Backward Liveness + 48-reg allocation."""
    target_set = set(targets)
    unmet_targets = set(target_set) - set(starting_values)
    if not unmet_targets:
        return []

    node_val = {}
    node_expr = {}
    regs_node = [None] * num_registers
    regs_val = [0] * num_registers
    val_to_node = {}

    next_nid = 0
    for i, sv in enumerate(starting_values):
        nid = next_nid
        next_nid += 1
        node_val[nid] = sv
        node_expr[nid] = None
        regs_node[i] = nid
        regs_val[i] = sv
        if sv not in val_to_node:
            val_to_node[sv] = nid

    target_hit_nodes = {}

    for inst in program:
        op, s1, s2, d = inst
        v1, v2 = regs_val[s1], regs_val[s2]
        n1, n2 = regs_node[s1], regs_node[s2]

        if op == '+':
            res = v1 + v2
        elif op == '-':
            res = v1 - v2
        elif op == '*':
            res = v1 * v2
        elif op == '/':
            res = v1 // v2
        else:
            raise ValueError(op)

        folded_nid = None
        if n1 is not None and n2 is not None:
            if op == '*' and v2 == 1:
                folded_nid = n1
            elif op == '*' and v1 == 1:
                folded_nid = n2
            elif op == '+' and v2 == 0:
                folded_nid = n1
            elif op == '+' and v1 == 0:
                folded_nid = n2
            elif op == '-' and v2 == 0:
                folded_nid = n1
            elif op == '/' and v2 == 1:
                folded_nid = n1

        if folded_nid is not None:
            out_nid = folded_nid
        elif deduplicate_ever and res in val_to_node:
            out_nid = val_to_node[res]
        else:
            out_nid = next_nid
            next_nid += 1
            node_val[out_nid] = res
            node_expr[out_nid] = (op, n1, n2)
            if res not in val_to_node:
                val_to_node[res] = out_nid

        regs_val[d] = res
        regs_node[d] = out_nid

        if res in unmet_targets and res not in target_hit_nodes:
            target_hit_nodes[res] = out_nid

    live_nodes = set(target_hit_nodes.values())
    stack = list(live_nodes)
    while stack:
        cur = stack.pop()
        expr = node_expr[cur]
        if expr is not None:
            _, p1, p2 = expr
            for p in (p1, p2):
                if p is not None and p not in live_nodes:
                    live_nodes.add(p)
                    stack.append(p)

    live_computed = sorted([nid for nid in live_nodes if node_expr[nid] is not None])

    use_count = Counter()
    for nid in live_computed:
        _, p1, p2 = node_expr[nid]
        if p1 is not None:
            use_count[p1] += 1
        if p2 is not None:
            use_count[p2] += 1

    nid_to_reg = {}
    reg_in_use = [False] * num_registers
    for i, _ in enumerate(starting_values):
        if use_count[i] > 0:
            nid_to_reg[i] = i
            reg_in_use[i] = True

    out_prog = []
    for nid in live_computed:
        op, p1, p2 = node_expr[nid]
        r1 = nid_to_reg[p1]
        r2 = nid_to_reg[p2]

        use_count[p1] -= 1
        use_count[p2] -= 1

        freed = []
        if use_count[p1] == 0:
            freed.append(r1)
        if p2 != p1 and use_count[p2] == 0:
            freed.append(r2)

        dst = None
        if freed:
            dst = freed[0]
            for f_r in freed[1:]:
                reg_in_use[f_r] = False
        else:
            for r in range(num_registers):
                if not reg_in_use[r]:
                    dst = r
                    reg_in_use[r] = True
                    break

        if dst is None:
            return None

        out_prog.append([op, r1, r2, dst])
        if use_count[nid] > 0:
            nid_to_reg[nid] = dst
        else:
            reg_in_use[dst] = False

    return out_prog


def _try_clean(sv, tgts, cand, val_lim, nregs, vm):
    if cand is None:
        return None
    best = cand if vm.validate_program(sv, tgts, cand)[0] else None
    for dedup in (True, False):
        cleaned = optimize_v1_ssa(sv, tgts, cand, val_lim, nregs, deduplicate_ever=dedup)
        if cleaned is not None and vm.validate_program(sv, tgts, cleaned)[0]:
            if best is None or len(cleaned) < len(best):
                best = cleaned
            break
    return best


def _allocate_dag_ssa(sv, target_nids, node_expr, num_registers, eval_order_nodes, sethi_ullman_weights=None):
    """Shared liveness, DFS scheduling (standard or Sethi-Ullman), and 48-register allocator."""
    ordered, vis = [], set()

    if sethi_ullman_weights is None:
        def dfs(u):
            if u in vis:
                return
            vis.add(u)
            ex = node_expr[u]
            if ex is not None:
                if ex[1] is not None:
                    dfs(ex[1])
                if ex[2] is not None:
                    dfs(ex[2])
                ordered.append(u)
    else:
        get_weight = sethi_ullman_weights

        def dfs(u):
            if u in vis:
                return
            vis.add(u)
            ex = node_expr[u]
            if ex is not None:
                _, p1, p2 = ex
                if get_weight(p1) >= get_weight(p2):
                    dfs(p1)
                    dfs(p2)
                else:
                    dfs(p2)
                    dfs(p1)
                ordered.append(u)

    for nid in eval_order_nodes:
        dfs(nid)

    uc = Counter()
    for u in ordered:
        _, p1, p2 = node_expr[u]
        if p1 is not None:
            uc[p1] += 1
        if p2 is not None:
            uc[p2] += 1

    nid_to_reg, reg_in_use = {}, [False] * num_registers
    for i, _ in enumerate(sv):
        if uc[i] > 0:
            nid_to_reg[i] = i
            reg_in_use[i] = True

    prog = []
    for u in ordered:
        op, p1, p2 = node_expr[u]
        r1, r2 = nid_to_reg[p1], nid_to_reg[p2]
        uc[p1] -= 1
        uc[p2] -= 1
        freed = []
        if uc[p1] == 0:
            freed.append(r1)
        if p2 != p1 and uc[p2] == 0:
            freed.append(r2)
        dst = freed[0] if freed else next((r for r in range(num_registers) if not reg_in_use[r]), None)
        if freed:
            for fr in freed[1:]:
                reg_in_use[fr] = False
        elif dst is not None:
            reg_in_use[dst] = True
        if dst is None:
            return None
        prog.append([op, r1, r2, dst])
        if uc[u] > 0:
            nid_to_reg[u] = dst
        else:
            reg_in_use[dst] = False
    return prog


# ==============================================================================
# PHASE 0 BUILDERS: V3, V5_lowreg, V5_factor_tree
# ==============================================================================

def build_v3_candidate(starting_values, targets, val_limit, num_registers=48, split_exp=30):
    unmet = sorted(set(targets) - set(starting_values))
    if not unmet:
        return []

    max_bits = max(t.bit_length() for t in unmet)
    split_exp = min(split_exp, max(1, max_bits // 2 + 1))

    regs_val = [0] * num_registers
    for i, sv in enumerate(starting_values):
        regs_val[i] = sv

    prog = []
    pow_regs = {}
    for i, sv in enumerate(starting_values):
        if sv > 0 and (sv & (sv - 1)) == 0:
            e = sv.bit_length() - 1
            if e <= split_exp and e not in pow_regs:
                pow_regs[e] = i

    next_free = len(starting_values)
    if 0 not in pow_regs:
        if next_free >= num_registers - 3:
            return None
        prog.append(['/', 0, 0, next_free])
        regs_val[next_free] = 1
        pow_regs[0] = next_free
        next_free += 1

    for e in range(1, split_exp + 1):
        if e not in pow_regs:
            if next_free >= num_registers - 3:
                return None
            prev_r = pow_regs[e - 1]
            val = regs_val[prev_r] * 2
            if val > val_limit:
                break
            prog.append(['+', prev_r, prev_r, next_free])
            regs_val[next_free] = val
            pow_regs[e] = next_free
            next_free += 1

    max_built_exp = max(pow_regs.keys())
    base_val = 1 << max_built_exp
    base_reg = pow_regs[max_built_exp]
    available_exps = set(pow_regs.keys())

    scratch_q = num_registers - 1
    scratch_r = num_registers - 2
    scratch_out = num_registers - 3

    def direct_cost(val):
        if val <= base_val and val.bit_length() - 1 <= max_built_exp:
            t = to_naf(val)
            return max(1, len(t) - 1) if len(t) > 1 else 0
        q, rem = divmod(val, base_val)
        c = 0
        qt = to_naf(q)
        c += max(0, len(qt) - 1) + 1
        if rem > 0:
            rt = to_naf(rem)
            c += max(0, len(rt) - 1) + 1
        return c

    remaining = set(unmet)
    built_targets = set(sv for sv in starting_values)
    plan = []
    d_cost = {t: direct_cost(t) for t in unmet}

    while remaining:
        best_choice = None
        for t in remaining:
            c_dir = d_cost[t]
            if best_choice is None or c_dir < best_choice[0]:
                best_choice = (c_dir, t, 'direct', None, None)

            for p in built_targets:
                if p == t:
                    continue
                if t > p:
                    delta = t - p
                    if delta < base_val:
                        c = naf_cost(delta, available_exps) + 1
                        if c < best_choice[0]:
                            best_choice = (c, t, 'add', p, delta)
                else:
                    delta = p - t
                    if delta < base_val:
                        c = naf_cost(delta, available_exps) + 1
                        if c < best_choice[0]:
                            best_choice = (c, t, 'sub', p, delta)
                if p > 1 and t > p and t % p == 0:
                    q = t // p
                    if q < base_val:
                        c = naf_cost(q, available_exps) + 1
                        if c < best_choice[0]:
                            best_choice = (c, t, 'mul', p, q)

        _, t, kind, parent, param = best_choice
        plan.append((t, kind, parent, param))
        remaining.remove(t)
        built_targets.add(t)

    needed_as_parent = defaultdict(int)
    for _, kind, parent, _ in plan:
        if parent is not None and parent not in starting_values:
            needed_as_parent[parent] += 1

    val_to_reg = {sv: i for i, sv in enumerate(starting_values)}
    free_slots = list(range(next_free, num_registers - 3))

    def alloc_target_reg(t_val):
        if needed_as_parent[t_val] > 0 and free_slots:
            return free_slots.pop(0)
        return scratch_out

    def build_small_val(val, tmp_reg):
        if val in val_to_reg:
            return val_to_reg[val]
        terms = to_naf(val)
        if len(terms) == 1 and terms[0][0] in pow_regs:
            return pow_regs[terms[0][0]]
        if val <= base_val or val.bit_length() - 1 <= max_built_exp:
            ok = emit_naf_into_reg(val, pow_regs, tmp_reg, prog, regs_val, val_limit)
            return tmp_reg if ok else None
        q, rem = divmod(val, base_val)
        rq = build_small_val(q, scratch_r)
        if rq is None:
            return None
        prod = regs_val[rq] * base_val
        if prod > val_limit:
            return None
        prog.append(['*', rq, base_reg, tmp_reg])
        regs_val[tmp_reg] = prod
        if rem > 0:
            rr = build_small_val(rem, scratch_r)
            if rr is None:
                return None
            if regs_val[tmp_reg] + regs_val[rr] > val_limit:
                return None
            prog.append(['+', tmp_reg, rr, tmp_reg])
            regs_val[tmp_reg] += regs_val[rr]
        return tmp_reg

    for t, kind, parent, param in plan:
        dst = alloc_target_reg(t)
        if kind == 'direct':
            if t <= base_val and (t & (t - 1)) == 0 and (t.bit_length() - 1) in pow_regs:
                pass
            elif t.bit_length() - 1 <= max_built_exp:
                if not emit_naf_into_reg(t, pow_regs, dst, prog, regs_val, val_limit):
                    return None
            else:
                q, rem = divmod(t, base_val)
                rq = build_small_val(q, scratch_q)
                if rq is None:
                    return None
                prod = regs_val[rq] * base_val
                if prod > val_limit:
                    return None
                prog.append(['*', rq, base_reg, dst])
                regs_val[dst] = prod
                if rem > 0:
                    rr = build_small_val(rem, scratch_r)
                    if rr is None:
                        return None
                    if regs_val[dst] + regs_val[rr] > val_limit:
                        return None
                    prog.append(['+', dst, rr, dst])
                    regs_val[dst] += regs_val[rr]
        elif kind == 'add':
            pr = val_to_reg[parent]
            dr = build_small_val(param, scratch_r)
            if dr is None or regs_val[pr] + regs_val[dr] > val_limit:
                return None
            prog.append(['+', pr, dr, dst])
            regs_val[dst] = regs_val[pr] + regs_val[dr]
        elif kind == 'sub':
            pr = val_to_reg[parent]
            dr = build_small_val(param, scratch_r)
            if dr is None or regs_val[pr] - regs_val[dr] < 0:
                return None
            prog.append(['-', pr, dr, dst])
            regs_val[dst] = regs_val[pr] - regs_val[dr]
        elif kind == 'mul':
            pr = val_to_reg[parent]
            qr = build_small_val(param, scratch_r)
            if qr is None or regs_val[pr] * regs_val[qr] > val_limit:
                return None
            prog.append(['*', pr, qr, dst])
            regs_val[dst] = regs_val[pr] * regs_val[qr]

        if needed_as_parent[t] > 0:
            val_to_reg[t] = dst

        if parent is not None and parent not in starting_values:
            needed_as_parent[parent] -= 1
            if needed_as_parent[parent] == 0:
                p_reg = val_to_reg.pop(parent, None)
                if p_reg is not None and next_free <= p_reg < num_registers - 3:
                    free_slots.append(p_reg)

    return prog


def build_v5_lowreg_split(starting_values, targets, val_limit, num_registers=48, split_exp=20, max_bpe_merges=18):
    unmet = sorted(set(targets) - set(starting_values))
    if not unmet:
        return []
    B = 1 << split_exp
    if B > val_limit:
        return None

    node_val, node_expr, val_to_node = {}, {}, {}
    next_nid = [0]

    def add_node(val, expr):
        if val in val_to_node:
            return val_to_node[val]
        nid = next_nid[0]
        next_nid[0] += 1
        node_val[nid] = val
        node_expr[nid] = expr
        val_to_node[val] = nid
        return nid

    for sv in starting_values:
        add_node(sv, None)
    if 1 not in val_to_node:
        add_node(1, ('/', 0, 0))

    pow2_nids = {0: val_to_node[1]}
    for e in range(1, split_exp + 1):
        v = 1 << e
        if v > val_limit:
            break
        pow2_nids[e] = add_node(v, ('+', pow2_nids[e - 1], pow2_nids[e - 1]))

    max_exp = max(pow2_nids.keys())
    B = 1 << max_exp
    B_nid = pow2_nids[max_exp]

    chunks_needed = set()
    target_trees = {}

    def decompose_rec(val):
        if val in val_to_node:
            return ('node', val)
        if val < B:
            chunks_needed.add(val)
            return ('chunk', val)
        q, rem = divmod(val, B)
        if rem > 0 and (q + 1) * B <= val_limit:
            if len(to_naf(B - rem)) < len(to_naf(rem)):
                q_tree = decompose_rec(q + 1)
                chunks_needed.add(B - rem)
                return ('sub', q_tree, B - rem)
        q_tree = decompose_rec(q)
        if rem > 0:
            chunks_needed.add(rem)
        return ('add', q_tree, rem)

    for t in unmet:
        target_trees[t] = decompose_rec(t)

    expr_terms = {}
    for v in chunks_needed:
        terms = to_naf(v)
        if len(terms) > 1 and all(e in pow2_nids for e, _ in terms):
            expr_terms[v] = [(s, pow2_nids[e]) for e, s in terms]

    for _ in range(max_bpe_merges):
        pair_counts = Counter()
        for _, tlist in expr_terms.items():
            seen = set()
            for i in range(len(tlist)):
                for j in range(i + 1, len(tlist)):
                    s1, n1 = tlist[i]
                    s2, n2 = tlist[j]
                    if node_val[n1] < node_val[n2]:
                        s1, n1, s2, n2 = s2, n2, s1, n1
                    if n1 == n2:
                        continue
                    key = (s1, n1, s2, n2)
                    if key not in seen:
                        pair_counts[key] += 1
                        seen.add(key)
        if not pair_counts:
            break
        (s1, n1, s2, n2), cnt = pair_counts.most_common(1)[0]
        if cnt < 2:
            break
        v1, v2 = node_val[n1], node_val[n2]
        m_val = (v1 + v2) if s1 == s2 else (v1 - v2)
        if m_val <= 0 or m_val > val_limit:
            break
        m_nid = add_node(m_val, ('+' if s1 == s2 else '-', n1, n2))
        for v, tlist in list(expr_terms.items()):
            idx1 = next((k for k, x in enumerate(tlist) if x == (s1, n1)), None)
            idx2 = next((k for k, x in enumerate(tlist) if x == (s2, n2) and k != idx1), None)
            if idx1 is not None and idx2 is not None:
                new_t = [x for k, x in enumerate(tlist) if k not in (idx1, idx2)]
                new_t.append((s1, m_nid))
                new_t.sort(key=lambda x: node_val[x[1]], reverse=True)
                if new_t[0][0] == 1:
                    expr_terms[v] = new_t

    def realize_chunk(val):
        if val in val_to_node:
            return val_to_node[val]
        tlist = expr_terms.get(val)
        if tlist is None:
            terms = to_naf(val)
            if not all(e in pow2_nids for e, _ in terms):
                return None
            tlist = [(s, pow2_nids[e]) for e, s in terms]
        cur_nid = tlist[0][1]
        cur_val = node_val[cur_nid]
        for s, nid_term in tlist[1:]:
            tv = node_val[nid_term]
            op = '+' if s == 1 else '-'
            nxt = cur_val + tv if s == 1 else cur_val - tv
            if nxt < 0 or nxt > val_limit:
                return None
            cur_nid = add_node(nxt, (op, cur_nid, nid_term))
            cur_val = nxt
        return cur_nid

    def realize_tree(tree):
        kind = tree[0]
        if kind == 'node':
            return val_to_node[tree[1]]
        if kind == 'chunk':
            return realize_chunk(tree[1])
        _, q_tree, rem = tree
        q_nid = realize_tree(q_tree)
        if q_nid is None:
            return None
        qb_val = node_val[q_nid] * B
        if qb_val > val_limit:
            return None
        qb_nid = add_node(qb_val, ('*', q_nid, B_nid))
        if rem == 0:
            return qb_nid
        r_nid = realize_chunk(rem)
        if r_nid is None:
            return None
        out_val = qb_val + rem if kind == 'add' else qb_val - rem
        if out_val < 0 or out_val > val_limit:
            return None
        return add_node(out_val, ('+' if kind == 'add' else '-', qb_nid, r_nid))

    target_hit_nodes = {}
    for t in unmet:
        nid = realize_tree(target_trees[t])
        if nid is None:
            return None
        target_hit_nodes[t] = nid

    return _allocate_dag_ssa(
        starting_values, target_hit_nodes, node_expr, num_registers,
        [target_hit_nodes[t] for t in sorted(target_hit_nodes.keys())]
    )


def build_v5_factor_tree(starting_values, targets, val_limit, num_registers=48):
    unmet = sorted(set(targets) - set(starting_values))
    if not unmet:
        return []

    node_val, node_expr, val_to_node = {}, {}, {}
    next_nid = [0]

    def add_node(val, expr):
        if val in val_to_node:
            return val_to_node[val]
        nid = next_nid[0]
        next_nid[0] += 1
        node_val[nid] = val
        node_expr[nid] = expr
        val_to_node[val] = nid
        return nid

    for sv in starting_values:
        add_node(sv, None)
    if 1 not in val_to_node:
        add_node(1, ('/', 0, 0))

    base_recipes = [
        (2, ('+', 1, 1)), (3, ('+', 2, 1)), (4, ('+', 2, 2)),
        (5, ('+', 3, 2)), (7, ('+', 4, 3)), (8, ('+', 4, 4)),
        (11, ('+', 8, 3)), (13, ('+', 8, 5)), (16, ('+', 8, 8)),
    ]
    for v, (op, a, b) in base_recipes:
        if v <= val_limit and v not in val_to_node and a in val_to_node and b in val_to_node:
            add_node(v, (op, val_to_node[a], val_to_node[b]))

    for s in list(starting_values):
        if s > 1:
            cur = s
            for _ in range(12):
                nxt = cur * s
                if nxt > val_limit:
                    break
                add_node(nxt, ('*', val_to_node[cur], val_to_node[s]))
                cur = nxt

    def factor_build(val, depth=0):
        if val in val_to_node:
            return val_to_node[val]
        if depth > 12:
            return None
        for f in sorted([k for k in val_to_node.keys() if 1 < k < val], reverse=True):
            if val % f == 0:
                q = val // f
                if q in val_to_node:
                    return add_node(val, ('*', val_to_node[f], val_to_node[q]))
                qn = factor_build(q, depth + 1)
                if qn is not None:
                    return add_node(val, ('*', val_to_node[f], qn))
        for f in val_to_node:
            if f > 0 and abs(val - f) < 16 and abs(val - f) in val_to_node:
                d = abs(val - f)
                op = '+' if val > f else '-'
                return add_node(val, (op, val_to_node[f], val_to_node[d]))
        return None

    target_hit_nodes = {}
    for t in unmet:
        nid = factor_build(t)
        if nid is None:
            return None
        target_hit_nodes[t] = nid

    return _allocate_dag_ssa(
        starting_values, target_hit_nodes, node_expr, num_registers,
        [target_hit_nodes[t] for t in unmet]
    )


# ==============================================================================
# PHASE 1 BUILDER: V6 Signed Windowed Horner Prefix Trie
# ==============================================================================

def build_v6_windowed_horner(sv, tgts, val_limit, num_registers=48, W=6):
    unmet = sorted(set(tgts) - set(sv))
    if not unmet:
        return []
    B = 1 << W
    half = B // 2
    if B > val_limit:
        return None

    node_val, node_expr, val_to_node = {}, {}, {}
    next_nid = [0]

    def add_node(val, expr):
        if val in val_to_node:
            return val_to_node[val]
        nid = next_nid[0]
        next_nid[0] += 1
        node_val[nid] = val
        node_expr[nid] = expr
        val_to_node[val] = nid
        return nid

    for s in sv:
        add_node(s, None)
    if 1 not in val_to_node:
        add_node(1, ("/", 0, 0))
    if 2 not in val_to_node and 2 <= val_limit:
        add_node(2, ("+", val_to_node[1], val_to_node[1]))

    for d in range(3, B, 2):
        if d <= val_limit and d not in val_to_node:
            if (d - 1) in val_to_node and 1 in val_to_node:
                add_node(d, ("+", val_to_node[d - 1], val_to_node[1]))
            else:
                add_node(d, ("+", val_to_node[d - 2], val_to_node[2]))

    cur = 2
    for _ in range(2, W + 1):
        nxt = cur * 2
        if nxt > val_limit:
            return None
        add_node(nxt, ("+", val_to_node[cur], val_to_node[cur]))
        cur = nxt
    B_nid = val_to_node[B]

    def to_signed_digits(n):
        digits = []
        while n > 0:
            r = n % B
            if r > half:
                r -= B
            digits.append(r)
            n = (n - r) // B
        digits.reverse()
        return digits

    def get_digit_nid(val):
        if val in val_to_node:
            return val_to_node[val]
        k = 0
        tmp = val
        while tmp % 2 == 0:
            tmp //= 2
            k += 1
        cur_nid = val_to_node[tmp]
        for _ in range(k):
            nv = node_val[cur_nid] * 2
            if nv > val_limit:
                return None
            cur_nid = add_node(nv, ("+", cur_nid, cur_nid))
        return cur_nid

    target_nids = {}
    for t in unmet:
        digs = to_signed_digits(t)
        cur_nid = get_digit_nid(digs[0])
        if cur_nid is None:
            return None
        for d in digs[1:]:
            nv = node_val[cur_nid] * B
            if nv > val_limit:
                return None
            cur_nid = add_node(nv, ("*", cur_nid, B_nid))
            if d != 0:
                dnid = get_digit_nid(abs(d))
                if dnid is None:
                    return None
                op = "+" if d > 0 else "-"
                nv2 = node_val[cur_nid] + d
                if nv2 < 0 or nv2 > val_limit:
                    return None
                cur_nid = add_node(nv2, (op, cur_nid, dnid))
        target_nids[t] = cur_nid

    return _allocate_dag_ssa(
        sv, target_nids, node_expr, num_registers,
        [target_nids[t] for t in unmet]
    )


# ==============================================================================
# PHASE 2 BUILDER: V5_MST (Cross-Target Scaled Linear Lattice)
# ==============================================================================

def build_v5_mst(sv, tgts, val_limit, num_registers=48, split_exp=15, max_bpe_merges=16):
    unmet = sorted(set(tgts) - set(sv))
    if not unmet:
        return []
    B = 1 << split_exp
    if B > val_limit:
        return None

    def est_cost(v):
        if v == 0:
            return 0
        c = 0
        while v >= B:
            v, r = divmod(v, B)
            if r > 0:
                c += len(to_naf(min(r, B - r))) + 1
            c += 1
        if v > 0:
            c += max(0, len(to_naf(v)) - 1)
        return c

    in_tree = set()
    parent_edge = {}
    remaining = set(unmet)
    root = min(unmet, key=est_cost)
    in_tree.add(root)
    remaining.remove(root)
    parent_edge[root] = None

    while remaining:
        best_opt = None
        best_cost = 10**9
        for t in remaining:
            c_dir = est_cost(t)
            if c_dir < best_cost:
                best_cost = c_dir
                best_opt = (t, None)
            for p in in_tree:
                for mult in (1, 2, 3):
                    pv = p * mult
                    if pv > val_limit:
                        continue
                    diff = t - pv
                    ad = abs(diff)
                    if ad == 0:
                        continue
                    ec = (1 if mult > 1 else 0) + 1 + est_cost(ad)
                    if ec < best_cost:
                        best_cost = ec
                        best_opt = (t, (p, mult, 1 if diff > 0 else -1, ad))
        t_pick, edge = best_opt
        in_tree.add(t_pick)
        remaining.remove(t_pick)
        parent_edge[t_pick] = edge

    node_val, node_expr, val_to_node = {}, {}, {}
    next_nid = [0]

    def add_node(val, expr):
        if val in val_to_node:
            return val_to_node[val]
        nid = next_nid[0]
        next_nid[0] += 1
        node_val[nid] = val
        node_expr[nid] = expr
        val_to_node[val] = nid
        return nid

    for s in sv:
        add_node(s, None)
    if 1 not in val_to_node:
        add_node(1, ("/", 0, 0))
    pow2_nids = {0: val_to_node[1]}
    for e in range(1, split_exp + 1):
        v = 1 << e
        if v > val_limit:
            break
        pow2_nids[e] = add_node(v, ("+", pow2_nids[e - 1], pow2_nids[e - 1]))
    max_exp = max(pow2_nids.keys())
    B = 1 << max_exp
    B_nid = pow2_nids[max_exp]

    chunks_needed = set()

    def decompose_rec(val):
        if val in val_to_node:
            return ("node", val)
        if val < B:
            chunks_needed.add(val)
            return ("chunk", val)
        q, rem = divmod(val, B)
        if rem > 0 and (q + 1) * B <= val_limit:
            if len(to_naf(B - rem)) < len(to_naf(rem)):
                qt = decompose_rec(q + 1)
                chunks_needed.add(B - rem)
                return ("sub", qt, B - rem)
        qt = decompose_rec(q)
        if rem > 0:
            chunks_needed.add(rem)
        return ("add", qt, rem)

    val_trees = {}
    for t, edge in parent_edge.items():
        if edge is None:
            val_trees[t] = decompose_rec(t)
        else:
            val_trees[edge[3]] = decompose_rec(edge[3])

    expr_terms = {}
    for v in chunks_needed:
        terms = to_naf(v)
        if len(terms) > 1 and all(e in pow2_nids for e, _ in terms):
            expr_terms[v] = [(s, pow2_nids[e]) for e, s in terms]

    for _ in range(max_bpe_merges):
        pair_counts = Counter()
        for _, tlist in expr_terms.items():
            seen = set()
            for i in range(len(tlist)):
                for j in range(i + 1, len(tlist)):
                    s1, n1 = tlist[i]
                    s2, n2 = tlist[j]
                    if node_val[n1] < node_val[n2]:
                        s1, n1, s2, n2 = s2, n2, s1, n1
                    if n1 == n2:
                        continue
                    key = (s1, n1, s2, n2)
                    if key not in seen:
                        pair_counts[key] += 1
                        seen.add(key)
        if not pair_counts:
            break
        (s1, n1, s2, n2), cnt = pair_counts.most_common(1)[0]
        if cnt < 2:
            break
        m_val = (node_val[n1] + node_val[n2]) if s1 == s2 else (node_val[n1] - node_val[n2])
        if m_val <= 0 or m_val > val_limit:
            break
        m_nid = add_node(m_val, ("+" if s1 == s2 else "-", n1, n2))
        for v, tlist in list(expr_terms.items()):
            i1 = next((k for k, x in enumerate(tlist) if x == (s1, n1)), None)
            i2 = next((k for k, x in enumerate(tlist) if x == (s2, n2) and k != i1), None)
            if i1 is not None and i2 is not None:
                nt = [x for k, x in enumerate(tlist) if k not in (i1, i2)]
                nt.append((s1, m_nid))
                nt.sort(key=lambda x: node_val[x[1]], reverse=True)
                if nt[0][0] == 1:
                    expr_terms[v] = nt

    def realize_chunk(val):
        if val in val_to_node:
            return val_to_node[val]
        tlist = expr_terms.get(val)
        if tlist is None:
            terms = to_naf(val)
            if not all(e in pow2_nids for e, _ in terms):
                return None
            tlist = [(s, pow2_nids[e]) for e, s in terms]
        cn = tlist[0][1]
        cv = node_val[cn]
        for s, tn in tlist[1:]:
            tv = node_val[tn]
            nxt = cv + tv if s == 1 else cv - tv
            if nxt < 0 or nxt > val_limit:
                return None
            cn = add_node(nxt, ("+" if s == 1 else "-", cn, tn))
            cv = nxt
        return cn

    def realize_tree(tree):
        k = tree[0]
        if k == "node":
            return val_to_node[tree[1]]
        if k == "chunk":
            return realize_chunk(tree[1])
        _, qt, rem = tree
        qn = realize_tree(qt)
        if qn is None:
            return None
        qb = node_val[qn] * B
        if qb > val_limit:
            return None
        qbn = add_node(qb, ("*", qn, B_nid))
        if rem == 0:
            return qbn
        rn = realize_chunk(rem)
        if rn is None:
            return None
        ov = qb + rem if k == "add" else qb - rem
        if ov < 0 or ov > val_limit:
            return None
        return add_node(ov, ("+" if k == "add" else "-", qbn, rn))

    target_nids = {}

    def realize_target(t):
        if t in target_nids:
            return target_nids[t]
        edge = parent_edge[t]
        if edge is None:
            nid = realize_tree(val_trees[t])
            if nid is None:
                return None
            target_nids[t] = nid
            return nid
        p, mult, sign, ad = edge
        pn = realize_target(p)
        dn = realize_tree(val_trees[ad])
        if pn is None or dn is None:
            return None
        if mult == 1:
            base_n = pn
        elif mult == 2:
            if node_val[pn] * 2 > val_limit:
                return None
            base_n = add_node(node_val[pn] * 2, ("+", pn, pn))
        else:
            if 3 not in val_to_node:
                if 2 not in val_to_node:
                    add_node(2, ("+", val_to_node[1], val_to_node[1]))
                add_node(3, ("+", val_to_node[2], val_to_node[1]))
            if node_val[pn] * 3 > val_limit:
                return None
            base_n = add_node(node_val[pn] * 3, ("*", pn, val_to_node[3]))
        ov = node_val[base_n] + sign * node_val[dn]
        if ov < 0 or ov > val_limit:
            return None
        nid = add_node(ov, ("+" if sign == 1 else "-", base_n, dn))
        target_nids[t] = nid
        return nid

    for t in unmet:
        if realize_target(t) is None:
            return None

    return _allocate_dag_ssa(
        sv, target_nids, node_expr, num_registers,
        [target_nids[t] for t in unmet]
    )


# ==============================================================================
# PHASES 3, 4, 6, 7 UNIFIED DAG ENGINE (V7, V8, Phase 6 Smooth, Phase 7 Sethi-Ullman)
# ==============================================================================

def _build_quotient_hub_dag(
    sv, tgts, val_limit, num_registers=48, split_exp=16, max_bpe_merges=16,
    use_gcd_hubs=False, smooth_bases=None, use_sethi_ullman=False
):
    unmet = sorted(set(tgts) - set(sv))
    if not unmet:
        return []
    B_pow = 1 << split_exp
    if B_pow > val_limit:
        return None

    def est_cost(v):
        if v == 0 or v in sv or v == 1:
            return 0
        c = 0
        while v >= B_pow:
            v, r = divmod(v, B_pow)
            if r > 0:
                c += min(len(to_naf(r)), len(to_naf(B_pow - r))) + 1
            c += 1
        if v > 0:
            c += max(0, len(to_naf(v)) - 1)
        return c

    hubs = []
    if smooth_bases:
        for sb in smooth_bases:
            if sb > 1 and sb <= val_limit and sb not in sv and sb not in unmet:
                if sb not in hubs:
                    hubs.append(sb)

    if use_gcd_hubs:
        gcd_counts = Counter()
        for i in range(len(unmet)):
            for j in range(i + 1, len(unmet)):
                g = math.gcd(unmet[i], unmet[j])
                if g > 16 and g not in sv and g not in unmet and g not in hubs:
                    gcd_counts[g] += 1
        for g, cnt in gcd_counts.most_common(3):
            if cnt >= 2 and est_cost(g) >= 4:
                hubs.append(g)

    in_tree = set(s for s in sv if s > 0)
    parent_edge = {}
    for h in hubs:
        best_e = None
        best_c = est_cost(h)
        for p in in_tree:
            if p <= 1:
                continue
            if h % p == 0:
                q = h // p
                ec = 1 + est_cost(q)
                if ec < best_c:
                    best_c = ec
                    best_e = ("mul", p, q)
            elif p < h:
                q = h // p
                for qc in (q, q + 1):
                    if qc > 0 and qc * p <= val_limit:
                        ad = abs(h - qc * p)
                        ec = (0 if qc == 1 else 1 + est_cost(qc)) + (0 if ad == 0 else 1 + est_cost(ad))
                        if ec < best_c:
                            best_c = ec
                            best_e = ("qr", p, qc, 1 if h >= qc * p else -1, ad)
        parent_edge[h] = best_e
        in_tree.add(h)

    remaining = set(unmet)
    while remaining:
        best_opt = None
        best_cost = 10**9
        for t in remaining:
            c_dir = est_cost(t)
            if c_dir < best_cost:
                best_cost = c_dir
                best_opt = (t, None)
            for p in in_tree:
                if p <= 1:
                    continue
                if t % p == 0:
                    q = t // p
                    ec = 1 + est_cost(q)
                    if ec < best_cost:
                        best_cost = ec
                        best_opt = (t, ("mul", p, q))
                elif p % t == 0:
                    d = p // t
                    ec = 1 + est_cost(d)
                    if ec < best_cost:
                        best_cost = ec
                        best_opt = (t, ("div", p, d))
                else:
                    if p < t:
                        q = t // p
                        for qc in (q, q + 1):
                            if qc <= 0 or qc * p > val_limit:
                                continue
                            diff = t - qc * p
                            ad = abs(diff)
                            ec = (0 if qc == 1 else 1 + est_cost(qc)) + (0 if ad == 0 else 1 + est_cost(ad))
                            if ec < best_cost:
                                best_cost = ec
                                best_opt = (t, ("qr", p, qc, 1 if diff >= 0 else -1, ad))
                    elif p - t < t:
                        ad = p - t
                        ec = 1 + est_cost(ad)
                        if ec < best_cost:
                            best_cost = ec
                            best_opt = (t, ("qr", p, 1, -1, ad))
        t_pick, edge = best_opt
        in_tree.add(t_pick)
        remaining.remove(t_pick)
        parent_edge[t_pick] = edge

    node_val, node_expr, val_to_node = {}, {}, {}
    next_nid = [0]

    def add_node(val, expr):
        if val in val_to_node:
            return val_to_node[val]
        nid = next_nid[0]
        next_nid[0] += 1
        node_val[nid] = val
        node_expr[nid] = expr
        val_to_node[val] = nid
        return nid

    for s in sv:
        add_node(s, None)
    if 1 not in val_to_node:
        add_node(1, ("/", 0, 0))
    pow2_nids = {0: val_to_node[1]}
    for e in range(1, split_exp + 1):
        v = 1 << e
        if v > val_limit:
            break
        pow2_nids[e] = add_node(v, ("+", pow2_nids[e - 1], pow2_nids[e - 1]))
    max_exp = max(pow2_nids.keys())
    B = 1 << max_exp
    B_nid = pow2_nids[max_exp]

    chunks_needed = set()

    def decompose_rec(val):
        if val == 0:
            return None
        if val in val_to_node:
            return ("node", val)
        if val < B:
            chunks_needed.add(val)
            return ("chunk", val)
        q, rem = divmod(val, B)
        if rem > 0 and (q + 1) * B <= val_limit:
            if len(to_naf(B - rem)) < len(to_naf(rem)):
                qt = decompose_rec(q + 1)
                chunks_needed.add(B - rem)
                return ("sub", qt, B - rem)
        qt = decompose_rec(q)
        if rem > 0:
            chunks_needed.add(rem)
        return ("add", qt, rem)

    val_trees = {}
    for t, edge in parent_edge.items():
        if edge is None:
            val_trees[t] = decompose_rec(t)
        elif edge[0] in ("mul", "div"):
            val_trees[edge[2]] = decompose_rec(edge[2])
        else:
            _, _, qc, _, ad = edge
            if qc > 1:
                val_trees[qc] = decompose_rec(qc)
            if ad > 0:
                val_trees[ad] = decompose_rec(ad)

    expr_terms = {}
    for v in chunks_needed:
        terms = to_naf(v)
        if len(terms) > 1 and all(e in pow2_nids for e, _ in terms):
            expr_terms[v] = [(s, pow2_nids[e]) for e, s in terms]

    for _ in range(max_bpe_merges):
        pair_counts = Counter()
        for _, tlist in expr_terms.items():
            seen = set()
            for i in range(len(tlist)):
                for j in range(i + 1, len(tlist)):
                    s1, n1 = tlist[i]
                    s2, n2 = tlist[j]
                    if node_val[n1] < node_val[n2]:
                        s1, n1, s2, n2 = s2, n2, s1, n1
                    if n1 == n2:
                        continue
                    key = (s1, n1, s2, n2)
                    if key not in seen:
                        pair_counts[key] += 1
                        seen.add(key)
        if not pair_counts:
            break
        (s1, n1, s2, n2), cnt = pair_counts.most_common(1)[0]
        if cnt < 2:
            break
        m_val = (node_val[n1] + node_val[n2]) if s1 == s2 else (node_val[n1] - node_val[n2])
        if m_val <= 0 or m_val > val_limit:
            break
        m_nid = add_node(m_val, ("+" if s1 == s2 else "-", n1, n2))
        for v, tlist in list(expr_terms.items()):
            i1 = next((k for k, x in enumerate(tlist) if x == (s1, n1)), None)
            i2 = next((k for k, x in enumerate(tlist) if x == (s2, n2) and k != i1), None)
            if i1 is not None and i2 is not None:
                nt = [x for k, x in enumerate(tlist) if k not in (i1, i2)]
                nt.append((s1, m_nid))
                nt.sort(key=lambda x: node_val[x[1]], reverse=True)
                if nt[0][0] == 1:
                    expr_terms[v] = nt

    def realize_chunk(val):
        if val in val_to_node:
            return val_to_node[val]
        tlist = expr_terms.get(val)
        if tlist is None:
            terms = to_naf(val)
            if not all(e in pow2_nids for e, _ in terms):
                return None
            tlist = [(s, pow2_nids[e]) for e, s in terms]
        cn = tlist[0][1]
        cv = node_val[cn]
        for s, tn in tlist[1:]:
            tv = node_val[tn]
            nxt = cv + tv if s == 1 else cv - tv
            if nxt < 0 or nxt > val_limit:
                return None
            cn = add_node(nxt, ("+" if s == 1 else "-", cn, tn))
            cv = nxt
        return cn

    def realize_tree(tree):
        k = tree[0]
        if k == "node":
            return val_to_node[tree[1]]
        if k == "chunk":
            return realize_chunk(tree[1])
        _, qt, rem = tree
        qn = realize_tree(qt)
        if qn is None:
            return None
        qb = node_val[qn] * B
        if qb > val_limit:
            return None
        qbn = add_node(qb, ("*", qn, B_nid))
        if rem == 0:
            return qbn
        rn = realize_chunk(rem)
        if rn is None:
            return None
        ov = qb + rem if k == "add" else qb - rem
        if ov < 0 or ov > val_limit:
            return None
        return add_node(ov, ("+" if k == "add" else "-", qbn, rn))

    target_nids = {}

    def realize_target(t):
        if t in target_nids:
            return target_nids[t]
        if t in val_to_node:
            target_nids[t] = val_to_node[t]
            return val_to_node[t]
        edge = parent_edge[t]
        if edge is None:
            nid = realize_tree(val_trees[t])
            if nid is None:
                return None
            target_nids[t] = nid
            return nid
        ek = edge[0]
        if ek == "mul":
            _, p, q = edge
            pn = realize_target(p)
            qn = realize_tree(val_trees[q])
            if pn is None or qn is None:
                return None
            nid = add_node(t, ("*", pn, qn))
            target_nids[t] = nid
            return nid
        if ek == "div":
            _, p, d = edge
            pn = realize_target(p)
            dn = realize_tree(val_trees[d])
            if pn is None or dn is None:
                return None
            nid = add_node(t, ("/", pn, dn))
            target_nids[t] = nid
            return nid
        _, p, qc, sign, ad = edge
        pn = realize_target(p)
        if pn is None:
            return None
        if qc == 1:
            base_n = pn
        else:
            qn = realize_tree(val_trees[qc])
            if qn is None:
                return None
            bv = node_val[pn] * qc
            if bv > val_limit:
                return None
            base_n = add_node(bv, ("*", pn, qn))
        if ad == 0:
            target_nids[t] = base_n
            return base_n
        dn = realize_tree(val_trees[ad])
        if dn is None:
            return None
        ov = node_val[base_n] + sign * node_val[dn]
        if ov < 0 or ov > val_limit:
            return None
        nid = add_node(ov, ("+" if sign == 1 else "-", base_n, dn))
        target_nids[t] = nid
        return nid

    for h in hubs:
        if realize_target(h) is None:
            return None
    for t in unmet:
        if realize_target(t) is None:
            return None

    if not use_sethi_ullman:
        return _allocate_dag_ssa(
            sv, target_nids, node_expr, num_registers,
            [target_nids[t] for t in unmet]
        )

    memo_w = {}

    def get_weight(u):
        if u in memo_w:
            return memo_w[u]
        ex = node_expr[u]
        if ex is None:
            memo_w[u] = 1
            return 1
        _, p1, p2 = ex
        w1 = get_weight(p1)
        w2 = get_weight(p2)
        res = w1 if w1 > w2 else (w2 if w2 > w1 else w1 + 1)
        memo_w[u] = res
        return res

    children_map = defaultdict(list)
    root_targets = []
    unmet_set = set(unmet)
    for t in unmet:
        edge = parent_edge.get(t)
        if edge is not None and edge[1] in unmet_set:
            children_map[edge[1]].append(t)
        else:
            root_targets.append(t)

    target_eval_order = []

    def add_target_subtree(u):
        target_eval_order.append(u)
        for c in children_map[u]:
            add_target_subtree(c)

    for r in root_targets:
        add_target_subtree(r)

    return _allocate_dag_ssa(
        sv, target_nids, node_expr, num_registers,
        [target_nids[t] for t in target_eval_order],
        sethi_ullman_weights=get_weight,
    )


def build_v7_quotient_dag(sv, tgts, val_limit, num_registers=48, split_exp=16, max_bpe_merges=16):
    return _build_quotient_hub_dag(
        sv, tgts, val_limit, num_registers, split_exp, max_bpe_merges,
        use_gcd_hubs=False, smooth_bases=None, use_sethi_ullman=False,
    )


def build_v8_hub_dag(sv, tgts, val_limit, num_registers=48, split_exp=16, max_bpe_merges=16, use_gcd_hubs=True):
    return _build_quotient_hub_dag(
        sv, tgts, val_limit, num_registers, split_exp, max_bpe_merges,
        use_gcd_hubs=use_gcd_hubs, smooth_bases=None, use_sethi_ullman=False,
    )


def build_phase6_dag(sv, tgts, val_limit, num_registers=48, split_exp=16, max_bpe_merges=16, use_gcd_hubs=True, smooth_bases=None):
    return _build_quotient_hub_dag(
        sv, tgts, val_limit, num_registers, split_exp, max_bpe_merges,
        use_gcd_hubs=use_gcd_hubs, smooth_bases=smooth_bases, use_sethi_ullman=False,
    )


def build_phase7_dag(sv, tgts, val_limit, num_registers=48, split_exp=16, max_bpe_merges=24, use_gcd_hubs=True, smooth_bases=None):
    return _build_quotient_hub_dag(
        sv, tgts, val_limit, num_registers, split_exp, max_bpe_merges,
        use_gcd_hubs=use_gcd_hubs, smooth_bases=smooth_bases, use_sethi_ullman=True,
    )


def est_cost_pow2(v, B=1 << 16):
    if v <= 1:
        return 0
    c = 0
    while v >= B:
        v, r = divmod(v, B)
        if r > 0:
            c += min(len(to_naf(r)), len(to_naf(B - r))) + 1
        c += 1
    if v > 0:
        c += max(0, len(to_naf(v)) - 1)
    return c


def get_best_smooth_bases(sv, tgts, val_limit, top_k=3):
    unmet = sorted(set(tgts) - set(sv))
    if not unmet:
        return []
    min_t = min(unmet)
    candidates = []
    for base in [3, 5, 6, 7, 10, 11, 12]:
        v = base
        p = 1
        while v < min_t and v <= val_limit:
            if v >= 1000:
                c_basis = p + (1 if base in (3, 4) else 2 if base in (5, 6) else 3)
                candidates.append((v, f"{base}^{p}", c_basis))
            v *= base
            p += 1
    for s in sv:
        if s > 1:
            v = s
            p = 1
            while v < min_t and v <= val_limit:
                if v >= 1000:
                    candidates.append((v, f"seed({s})^{p}", max(0, p - 1)))
                v *= s
                p += 1
    scored = []
    for B, name, c_basis in candidates:
        hits = 0
        rem_savings = 0
        for t in unmet:
            c_base = est_cost_pow2(t)
            if t % B == 0:
                q = t // B
                c_edge = 1 + est_cost_pow2(q)
                if c_edge < c_base:
                    rem_savings += (c_base - c_edge)
                    hits += 1
            elif B < t:
                q = t // B
                for qc in (q, q + 1):
                    diff = abs(t - qc * B)
                    if qc > 0 and qc * B <= val_limit:
                        c_edge = (0 if qc == 1 else 1 + est_cost_pow2(qc)) + (0 if diff == 0 else 1 + est_cost_pow2(diff))
                        if c_edge < c_base:
                            rem_savings += (c_base - c_edge)
                            hits += 1
                            break
        net = rem_savings - c_basis
        if net > 0 and hits >= 2:
            scored.append((net, hits, B, name))
    scored.sort(reverse=True)
    return scored[:top_k]


# ==============================================================================
# PHASE 8 & 9 BUILDERS: PRIME-SMOOTH RESIDUAL CHAINS & COST-GUIDED BEAM SEARCH
# ==============================================================================

def build_phase8_dag(
    sv, tgts, val_limit, num_registers=48, split_exp=16, max_bpe_merges=24,
    use_gcd_hubs=True, smooth_bases=None
):
    """
    Phase 8: Prime-Smooth Residual Chains + Sethi-Ullman Scheduling.
    Factors quotients q and remainders r via {3, 5, 7, 9, 15, 25, seeds} before falling back to NAF.
    """
    unmet = sorted(set(tgts) - set(sv))
    if not unmet:
        return []
    B_pow = 1 << split_exp
    if B_pow > val_limit:
        return None

    smooth_factors = [3, 5, 7, 9, 15, 25]
    for s in sv:
        if 2 < s < B_pow and s not in smooth_factors:
            smooth_factors.append(s)

    def est_cost(v):
        if v == 0 or v in sv or v == 1:
            return 0
        c = 0
        while v >= B_pow:
            v, r = divmod(v, B_pow)
            if r > 0:
                c += min(len(to_naf(r)), len(to_naf(B_pow - r))) + 1
            c += 1
        if v > 0:
            c += max(0, len(to_naf(v)) - 1)
        return c

    def est_smooth_cost(v, depth=0):
        c = est_cost(v)
        if depth >= 3 or v < 9 or v in sv:
            return c
        best = c
        for f in smooth_factors:
            if f < v and v % f == 0:
                q = v // f
                fc = 1 if f in sv else (1 if f in (3, 5, 9) else 2)
                cand = est_smooth_cost(q, depth + 1) + 1 + fc
                if cand < best:
                    best = cand
        return best

    hubs = []
    if smooth_bases:
        for sb in smooth_bases:
            if 1 < sb <= val_limit and sb not in sv and sb not in unmet and sb not in hubs:
                hubs.append(sb)

    if use_gcd_hubs:
        gcd_counts = Counter()
        for i in range(len(unmet)):
            for j in range(i + 1, len(unmet)):
                g = math.gcd(unmet[i], unmet[j])
                if g > 16 and g not in sv and g not in unmet and g not in hubs:
                    gcd_counts[g] += 1
        for g, cnt in gcd_counts.most_common(3):
            if cnt >= 2 and est_smooth_cost(g) >= 4:
                hubs.append(g)

    in_tree = set(s for s in sv if s > 0)
    parent_edge = {}
    for h in hubs:
        best_e = None
        best_c = est_smooth_cost(h)
        for p in in_tree:
            if p <= 1:
                continue
            if h % p == 0:
                q = h // p
                ec = 1 + est_smooth_cost(q)
                if ec < best_c:
                    best_c = ec
                    best_e = ("mul", p, q)
            elif p < h:
                q = h // p
                for qc in (q, q + 1):
                    if qc > 0 and qc * p <= val_limit:
                        ad = abs(h - qc * p)
                        ec = (0 if qc == 1 else 1 + est_smooth_cost(qc)) + (0 if ad == 0 else 1 + est_smooth_cost(ad))
                        if ec < best_c:
                            best_c = ec
                            best_e = ("qr", p, qc, 1 if h >= qc * p else -1, ad)
        parent_edge[h] = best_e
        in_tree.add(h)

    remaining = set(unmet)
    while remaining:
        best_opt = None
        best_cost = 10**9
        for t in remaining:
            c_dir = est_smooth_cost(t)
            if c_dir < best_cost:
                best_cost = c_dir
                best_opt = (t, None)
            for p in in_tree:
                if p <= 1:
                    continue
                if t % p == 0:
                    q = t // p
                    ec = 1 + est_smooth_cost(q)
                    if ec < best_cost:
                        best_cost = ec
                        best_opt = (t, ("mul", p, q))
                elif p % t == 0:
                    d = p // t
                    ec = 1 + est_smooth_cost(d)
                    if ec < best_cost:
                        best_cost = ec
                        best_opt = (t, ("div", p, d))
                else:
                    if p < t:
                        q = t // p
                        for qc in (q, q + 1):
                            if qc <= 0 or qc * p > val_limit:
                                continue
                            diff = t - qc * p
                            ad = abs(diff)
                            ec = (0 if qc == 1 else 1 + est_smooth_cost(qc)) + (0 if ad == 0 else 1 + est_smooth_cost(ad))
                            if ec < best_cost:
                                best_cost = ec
                                best_opt = (t, ("qr", p, qc, 1 if diff >= 0 else -1, ad))
                    elif p - t < t:
                        ad = p - t
                        ec = 1 + est_smooth_cost(ad)
                        if ec < best_cost:
                            best_cost = ec
                            best_opt = (t, ("qr", p, 1, -1, ad))
        t_pick, edge = best_opt
        in_tree.add(t_pick)
        remaining.remove(t_pick)
        parent_edge[t_pick] = edge

    node_val, node_expr, val_to_node = {}, {}, {}
    next_nid = [0]

    def add_node(val, expr):
        if val in val_to_node:
            return val_to_node[val]
        nid = next_nid[0]
        next_nid[0] += 1
        node_val[nid] = val
        node_expr[nid] = expr
        val_to_node[val] = nid
        return nid

    for s in sv:
        add_node(s, None)
    if 1 not in val_to_node:
        add_node(1, ("/", 0, 0))
    pow2_nids = {0: val_to_node[1]}
    for e in range(1, split_exp + 1):
        v = 1 << e
        if v > val_limit:
            break
        pow2_nids[e] = add_node(v, ("+", pow2_nids[e - 1], pow2_nids[e - 1]))
    max_exp = max(pow2_nids.keys())
    B = 1 << max_exp
    B_nid = pow2_nids[max_exp]

    if 2 in val_to_node and 1 in val_to_node and 3 <= val_limit:
        add_node(3, ("+", val_to_node[2], val_to_node[1]))
    if 4 in val_to_node and 1 in val_to_node and 5 <= val_limit:
        add_node(5, ("+", val_to_node[4], val_to_node[1]))
    if 8 in val_to_node and 1 in val_to_node and 7 <= val_limit:
        add_node(7, ("-", val_to_node[8], val_to_node[1]))
    if 8 in val_to_node and 1 in val_to_node and 9 <= val_limit:
        add_node(9, ("+", val_to_node[8], val_to_node[1]))
    if 16 in val_to_node and 1 in val_to_node and 15 <= val_limit:
        add_node(15, ("-", val_to_node[16], val_to_node[1]))
    if 5 in val_to_node and 25 <= val_limit:
        add_node(25, ("*", val_to_node[5], val_to_node[5]))

    chunks_needed = set()

    def decompose_rec(val, depth=0):
        if val == 0:
            return None
        if val in val_to_node:
            return ("node", val)
        if depth < 3 and val >= 9:
            c_naf = est_cost(val)
            best_f = None
            best_fc = c_naf
            for f in (25, 15, 9, 7, 5, 3):
                if f in val_to_node and val % f == 0:
                    q = val // f
                    fc = est_cost(q) + 1
                    if fc < best_fc:
                        best_fc = fc
                        best_f = f
            if best_f is not None:
                qt = decompose_rec(val // best_f, depth + 1)
                return ("mul_f", qt, best_f)
        if val < B:
            chunks_needed.add(val)
            return ("chunk", val)
        q, rem = divmod(val, B)
        if rem > 0 and (q + 1) * B <= val_limit:
            if len(to_naf(B - rem)) < len(to_naf(rem)):
                qt = decompose_rec(q + 1, depth + 1)
                chunks_needed.add(B - rem)
                return ("sub", qt, B - rem)
        qt = decompose_rec(q, depth + 1)
        if rem > 0:
            chunks_needed.add(rem)
        return ("add", qt, rem)

    val_trees = {}
    for t, edge in parent_edge.items():
        if edge is None:
            val_trees[t] = decompose_rec(t)
        elif edge[0] in ("mul", "div"):
            val_trees[edge[2]] = decompose_rec(edge[2])
        else:
            _, _, qc, _, ad = edge
            if qc > 1:
                val_trees[qc] = decompose_rec(qc)
            if ad > 0:
                val_trees[ad] = decompose_rec(ad)

    expr_terms = {}
    for v in chunks_needed:
        terms = to_naf(v)
        if len(terms) > 1 and all(e in pow2_nids for e, _ in terms):
            expr_terms[v] = [(s, pow2_nids[e]) for e, s in terms]

    for _ in range(max_bpe_merges):
        pair_counts = Counter()
        for _, tlist in expr_terms.items():
            seen = set()
            for i in range(len(tlist)):
                for j in range(i + 1, len(tlist)):
                    s1, n1 = tlist[i]
                    s2, n2 = tlist[j]
                    if node_val[n1] < node_val[n2]:
                        s1, n1, s2, n2 = s2, n2, s1, n1
                    if n1 == n2:
                        continue
                    key = (s1, n1, s2, n2)
                    if key not in seen:
                        pair_counts[key] += 1
                        seen.add(key)
        if not pair_counts:
            break
        (s1, n1, s2, n2), cnt = pair_counts.most_common(1)[0]
        if cnt < 2:
            break
        m_val = (node_val[n1] + node_val[n2]) if s1 == s2 else (node_val[n1] - node_val[n2])
        if m_val <= 0 or m_val > val_limit:
            break
        m_nid = add_node(m_val, ("+" if s1 == s2 else "-", n1, n2))
        for v, tlist in list(expr_terms.items()):
            i1 = next((k for k, x in enumerate(tlist) if x == (s1, n1)), None)
            i2 = next((k for k, x in enumerate(tlist) if x == (s2, n2) and k != i1), None)
            if i1 is not None and i2 is not None:
                nt = [x for k, x in enumerate(tlist) if k not in (i1, i2)]
                nt.append((s1, m_nid))
                nt.sort(key=lambda x: node_val[x[1]], reverse=True)
                if nt[0][0] == 1:
                    expr_terms[v] = nt

    def realize_chunk(val):
        if val in val_to_node:
            return val_to_node[val]
        tlist = expr_terms.get(val)
        if tlist is None:
            terms = to_naf(val)
            if not all(e in pow2_nids for e, _ in terms):
                return None
            tlist = [(s, pow2_nids[e]) for e, s in terms]
        cn = tlist[0][1]
        cv = node_val[cn]
        for s, tn in tlist[1:]:
            tv = node_val[tn]
            nxt = cv + tv if s == 1 else cv - tv
            if nxt < 0 or nxt > val_limit:
                return None
            cn = add_node(nxt, ("+" if s == 1 else "-", cn, tn))
            cv = nxt
        return cn

    def realize_tree(tree):
        k = tree[0]
        if k == "node":
            return val_to_node[tree[1]]
        if k == "chunk":
            return realize_chunk(tree[1])
        if k == "mul_f":
            _, qt, f = tree
            qn = realize_tree(qt)
            if qn is None:
                return None
            ov = node_val[qn] * f
            if ov > val_limit:
                return None
            return add_node(ov, ("*", qn, val_to_node[f]))
        _, qt, rem = tree
        qn = realize_tree(qt)
        if qn is None:
            return None
        qb = node_val[qn] * B
        if qb > val_limit:
            return None
        qbn = add_node(qb, ("*", qn, B_nid))
        if rem == 0:
            return qbn
        rn = realize_chunk(rem)
        if rn is None:
            return None
        ov = qb + rem if k == "add" else qb - rem
        if ov < 0 or ov > val_limit:
            return None
        return add_node(ov, ("+" if k == "add" else "-", qbn, rn))

    target_nids = {}

    def realize_target(t):
        if t in target_nids:
            return target_nids[t]
        if t in val_to_node:
            target_nids[t] = val_to_node[t]
            return val_to_node[t]
        edge = parent_edge[t]
        if edge is None:
            nid = realize_tree(val_trees[t])
            if nid is None:
                return None
            target_nids[t] = nid
            return nid
        ek = edge[0]
        if ek == "mul":
            _, p, q = edge
            pn = realize_target(p)
            qn = realize_tree(val_trees[q])
            if pn is None or qn is None:
                return None
            nid = add_node(t, ("*", pn, qn))
            target_nids[t] = nid
            return nid
        if ek == "div":
            _, p, d = edge
            pn = realize_target(p)
            dn = realize_tree(val_trees[d])
            if pn is None or dn is None:
                return None
            nid = add_node(t, ("/", pn, dn))
            target_nids[t] = nid
            return nid
        _, p, qc, sign, ad = edge
        pn = realize_target(p)
        if pn is None:
            return None
        if qc == 1:
            base_n = pn
        else:
            qn = realize_tree(val_trees[qc])
            if qn is None:
                return None
            bv = node_val[pn] * qc
            if bv > val_limit:
                return None
            base_n = add_node(bv, ("*", pn, qn))
        if ad == 0:
            target_nids[t] = base_n
            return base_n
        dn = realize_tree(val_trees[ad])
        if dn is None:
            return None
        ov = node_val[base_n] + sign * node_val[dn]
        if ov < 0 or ov > val_limit:
            return None
        nid = add_node(ov, ("+" if sign == 1 else "-", base_n, dn))
        target_nids[t] = nid
        return nid

    for h in hubs:
        if realize_target(h) is None:
            return None
    for t in unmet:
        if realize_target(t) is None:
            return None

    memo_w = {}

    def get_weight(u):
        if u in memo_w:
            return memo_w[u]
        ex = node_expr[u]
        if ex is None:
            memo_w[u] = 1
            return 1
        _, p1, p2 = ex
        w1 = get_weight(p1)
        w2 = get_weight(p2)
        res = w1 if w1 > w2 else (w2 if w2 > w1 else w1 + 1)
        memo_w[u] = res
        return res

    children_map = defaultdict(list)
    root_targets = []
    unmet_set = set(unmet)
    for t in unmet:
        edge = parent_edge.get(t)
        if edge is not None and edge[1] in unmet_set:
            children_map[edge[1]].append(t)
        else:
            root_targets.append(t)

    target_eval_order = []

    def add_target_subtree(u):
        target_eval_order.append(u)
        for c in children_map[u]:
            add_target_subtree(c)

    for r in root_targets:
        add_target_subtree(r)

    return _allocate_dag_ssa(
        sv, target_nids, node_expr, num_registers,
        [target_nids[t] for t in target_eval_order],
        sethi_ullman_weights=get_weight,
    )


def build_phase9_beam_candidates(
    sv, tgts, val_limit, num_registers=48, split_exp=16, max_bpe_merges=24,
    use_gcd_hubs=True, smooth_bases=None, beam_width=8
):
    """
    Phase 9: Cost-Guided Beam Search over Prim DAG edge/target selection.
    Explores `beam_width` distinct target derivation trees instead of greedy Prim-1,
    then realizes each tree with Sethi-Ullman + BPE.
    """
    unmet = sorted(set(tgts) - set(sv))
    if not unmet:
        return [[]]
    B_pow = 1 << split_exp
    if B_pow > val_limit:
        return []

    def est_cost(v):
        if v == 0 or v in sv or v == 1:
            return 0
        c = 0
        while v >= B_pow:
            v, r = divmod(v, B_pow)
            if r > 0:
                c += min(len(to_naf(r)), len(to_naf(B_pow - r))) + 1
            c += 1
        if v > 0:
            c += max(0, len(to_naf(v)) - 1)
        return c

    hubs = []
    if smooth_bases:
        for sb in smooth_bases:
            if 1 < sb <= val_limit and sb not in sv and sb not in unmet and sb not in hubs:
                hubs.append(sb)
    if use_gcd_hubs:
        gcd_counts = Counter()
        for i in range(len(unmet)):
            for j in range(i + 1, len(unmet)):
                g = math.gcd(unmet[i], unmet[j])
                if g > 16 and g not in sv and g not in unmet and g not in hubs:
                    gcd_counts[g] += 1
        for g, cnt in gcd_counts.most_common(3):
            if cnt >= 2 and est_cost(g) >= 4:
                hubs.append(g)

    base_in_tree = set(s for s in sv if s > 0)
    base_parent_edge = {}
    for h in hubs:
        best_e = None
        best_c = est_cost(h)
        for p in base_in_tree:
            if p <= 1:
                continue
            if h % p == 0:
                q = h // p
                ec = 1 + est_cost(q)
                if ec < best_c:
                    best_c = ec
                    best_e = ("mul", p, q)
        base_parent_edge[h] = best_e
        base_in_tree.add(h)

    beam = [(0, frozenset(base_in_tree), tuple(unmet), dict(base_parent_edge))]
    for _ in range(len(unmet)):
        next_beam = []
        seen_sigs = set()
        for cum_cost, in_tree, rem, pedge in beam:
            cand_edges = []
            for t in rem:
                c_dir = est_cost(t)
                cand_edges.append((c_dir, t, None))
                for p in in_tree:
                    if p <= 1:
                        continue
                    if t % p == 0:
                        q = t // p
                        cand_edges.append((1 + est_cost(q), t, ("mul", p, q)))
                    elif p % t == 0:
                        d = p // t
                        cand_edges.append((1 + est_cost(d), t, ("div", p, d)))
                    elif p < t:
                        q = t // p
                        for qc in (q, q + 1):
                            if qc <= 0 or qc * p > val_limit:
                                continue
                            diff = t - qc * p
                            ad = abs(diff)
                            ec = (0 if qc == 1 else 1 + est_cost(qc)) + (0 if ad == 0 else 1 + est_cost(ad))
                            cand_edges.append((ec, t, ("qr", p, qc, 1 if diff >= 0 else -1, ad)))
                    elif p - t < t:
                        ad = p - t
                        cand_edges.append((1 + est_cost(ad), t, ("qr", p, 1, -1, ad)))
            cand_edges.sort(key=lambda x: x[0])
            picked = 0
            used_t = set()
            for ec, t_pick, edge in cand_edges:
                if t_pick in used_t and picked >= 2:
                    continue
                used_t.add(t_pick)
                new_in = in_tree | {t_pick}
                new_rem = tuple(x for x in rem if x != t_pick)
                new_pe = dict(pedge)
                new_pe[t_pick] = edge
                sig = (new_in, tuple((k, new_pe[k]) for k in sorted(new_pe)))
                if sig not in seen_sigs:
                    seen_sigs.add(sig)
                    next_beam.append((cum_cost + ec, new_in, new_rem, new_pe))
                    picked += 1
                if picked >= 3:
                    break
        next_beam.sort(key=lambda x: x[0])
        beam = next_beam[:beam_width]

    programs = []
    for _, _, _, parent_edge in beam:
        node_val, node_expr, val_to_node = {}, {}, {}
        next_nid = [0]

        def add_node(val, expr):
            if val in val_to_node:
                return val_to_node[val]
            nid = next_nid[0]
            next_nid[0] += 1
            node_val[nid] = val
            node_expr[nid] = expr
            val_to_node[val] = nid
            return nid

        for s in sv:
            add_node(s, None)
        if 1 not in val_to_node:
            add_node(1, ("/", 0, 0))
        pow2_nids = {0: val_to_node[1]}
        for e in range(1, split_exp + 1):
            v = 1 << e
            if v > val_limit:
                break
            pow2_nids[e] = add_node(v, ("+", pow2_nids[e - 1], pow2_nids[e - 1]))
        max_exp = max(pow2_nids.keys())
        B = 1 << max_exp
        B_nid = pow2_nids[max_exp]
        chunks_needed = set()

        def decompose_rec(val):
            if val == 0:
                return None
            if val in val_to_node:
                return ("node", val)
            if val < B:
                chunks_needed.add(val)
                return ("chunk", val)
            q, rem = divmod(val, B)
            if rem > 0 and (q + 1) * B <= val_limit:
                if len(to_naf(B - rem)) < len(to_naf(rem)):
                    qt = decompose_rec(q + 1)
                    chunks_needed.add(B - rem)
                    return ("sub", qt, B - rem)
            qt = decompose_rec(q)
            if rem > 0:
                chunks_needed.add(rem)
            return ("add", qt, rem)

        val_trees = {}
        for t, edge in parent_edge.items():
            if edge is None:
                val_trees[t] = decompose_rec(t)
            elif edge[0] in ("mul", "div"):
                val_trees[edge[2]] = decompose_rec(edge[2])
            else:
                _, _, qc, _, ad = edge
                if qc > 1:
                    val_trees[qc] = decompose_rec(qc)
                if ad > 0:
                    val_trees[ad] = decompose_rec(ad)

        expr_terms = {}
        for v in chunks_needed:
            terms = to_naf(v)
            if len(terms) > 1 and all(e in pow2_nids for e, _ in terms):
                expr_terms[v] = [(s, pow2_nids[e]) for e, s in terms]

        for _ in range(max_bpe_merges):
            pair_counts = Counter()
            for _, tlist in expr_terms.items():
                seen = set()
                for i in range(len(tlist)):
                    for j in range(i + 1, len(tlist)):
                        s1, n1 = tlist[i]
                        s2, n2 = tlist[j]
                        if node_val[n1] < node_val[n2]:
                            s1, n1, s2, n2 = s2, n2, s1, n1
                        if n1 == n2:
                            continue
                        key = (s1, n1, s2, n2)
                        if key not in seen:
                            pair_counts[key] += 1
                            seen.add(key)
            if not pair_counts:
                break
            (s1, n1, s2, n2), cnt = pair_counts.most_common(1)[0]
            if cnt < 2:
                break
            m_val = (node_val[n1] + node_val[n2]) if s1 == s2 else (node_val[n1] - node_val[n2])
            if m_val <= 0 or m_val > val_limit:
                break
            m_nid = add_node(m_val, ("+" if s1 == s2 else "-", n1, n2))
            for v, tlist in list(expr_terms.items()):
                i1 = next((k for k, x in enumerate(tlist) if x == (s1, n1)), None)
                i2 = next((k for k, x in enumerate(tlist) if x == (s2, n2) and k != i1), None)
                if i1 is not None and i2 is not None:
                    nt = [x for k, x in enumerate(tlist) if k not in (i1, i2)]
                    nt.append((s1, m_nid))
                    nt.sort(key=lambda x: node_val[x[1]], reverse=True)
                    if nt[0][0] == 1:
                        expr_terms[v] = nt

        def realize_chunk(val):
            if val in val_to_node:
                return val_to_node[val]
            tlist = expr_terms.get(val)
            if tlist is None:
                terms = to_naf(val)
                if not all(e in pow2_nids for e, _ in terms):
                    return None
                tlist = [(s, pow2_nids[e]) for e, s in terms]
            cn = tlist[0][1]
            cv = node_val[cn]
            for s, tn in tlist[1:]:
                tv = node_val[tn]
                nxt = cv + tv if s == 1 else cv - tv
                if nxt < 0 or nxt > val_limit:
                    return None
                cn = add_node(nxt, ("+" if s == 1 else "-", cn, tn))
                cv = nxt
            return cn

        def realize_tree(tree):
            k = tree[0]
            if k == "node":
                return val_to_node[tree[1]]
            if k == "chunk":
                return realize_chunk(tree[1])
            _, qt, rem = tree
            qn = realize_tree(qt)
            if qn is None:
                return None
            qb = node_val[qn] * B
            if qb > val_limit:
                return None
            qbn = add_node(qb, ("*", qn, B_nid))
            if rem == 0:
                return qbn
            rn = realize_chunk(rem)
            if rn is None:
                return None
            ov = qb + rem if k == "add" else qb - rem
            if ov < 0 or ov > val_limit:
                return None
            return add_node(ov, ("+" if k == "add" else "-", qbn, rn))

        target_nids = {}

        def realize_target(t):
            if t in target_nids:
                return target_nids[t]
            if t in val_to_node:
                target_nids[t] = val_to_node[t]
                return val_to_node[t]
            edge = parent_edge[t]
            if edge is None:
                nid = realize_tree(val_trees[t])
                if nid is None:
                    return None
                target_nids[t] = nid
                return nid
            ek = edge[0]
            if ek == "mul":
                _, p, q = edge
                pn = realize_target(p)
                qn = realize_tree(val_trees[q])
                if pn is None or qn is None:
                    return None
                nid = add_node(t, ("*", pn, qn))
                target_nids[t] = nid
                return nid
            if ek == "div":
                _, p, d = edge
                pn = realize_target(p)
                dn = realize_tree(val_trees[d])
                if pn is None or dn is None:
                    return None
                nid = add_node(t, ("/", pn, dn))
                target_nids[t] = nid
                return nid
            _, p, qc, sign, ad = edge
            pn = realize_target(p)
            if pn is None:
                return None
            if qc == 1:
                base_n = pn
            else:
                qn = realize_tree(val_trees[qc])
                if qn is None:
                    return None
                bv = node_val[pn] * qc
                if bv > val_limit:
                    return None
                base_n = add_node(bv, ("*", pn, qn))
            if ad == 0:
                target_nids[t] = base_n
                return base_n
            dn = realize_tree(val_trees[ad])
            if dn is None:
                return None
            ov = node_val[base_n] + sign * node_val[dn]
            if ov < 0 or ov > val_limit:
                return None
            nid = add_node(ov, ("+" if sign == 1 else "-", base_n, dn))
            target_nids[t] = nid
            return nid

        ok = True
        for h in hubs:
            if realize_target(h) is None:
                ok = False
                break
        if not ok:
            continue
        for t in unmet:
            if realize_target(t) is None:
                ok = False
                break
        if not ok:
            continue

        memo_w = {}

        def get_weight(u):
            if u in memo_w:
                return memo_w[u]
            ex = node_expr[u]
            if ex is None:
                memo_w[u] = 1
                return 1
            _, p1, p2 = ex
            w1 = get_weight(p1)
            w2 = get_weight(p2)
            res = w1 if w1 > w2 else (w2 if w2 > w1 else w1 + 1)
            memo_w[u] = res
            return res

        children_map = defaultdict(list)
        root_targets = []
        unmet_set = set(unmet)
        for t in unmet:
            edge = parent_edge.get(t)
            if edge is not None and edge[1] in unmet_set:
                children_map[edge[1]].append(t)
            else:
                root_targets.append(t)

        target_eval_order = []

        def add_target_subtree(u):
            target_eval_order.append(u)
            for c in children_map[u]:
                add_target_subtree(c)

        for r in root_targets:
            add_target_subtree(r)

        prog = _allocate_dag_ssa(
            sv, target_nids, node_expr, num_registers,
            [target_nids[t] for t in target_eval_order],
            sethi_ullman_weights=get_weight,
        )
        if prog is not None:
            programs.append(prog)
    return programs


# ==============================================================================
# PER-PHASE WORKER FUNCTIONS
# ==============================================================================

def _worker_phase0(row):
    pid = row["id"]
    sv = json.loads(row["starting_values"])
    tgts = json.loads(row["targets"])
    val_lim = int(row["value_limit"])
    nregs = int(row["registers"])
    lb = len(set(tgts) - set(sv))
    vm = VM(nregs, val_lim)

    best_v3 = None
    best_v3_mode = None
    for s_exp in (24, 26, 28, 30):
        cand = build_v3_candidate(sv, tgts, val_lim, nregs, split_exp=s_exp)
        cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
        if cleaned is not None and (best_v3 is None or len(cleaned) < len(best_v3)):
            best_v3 = cleaned
            best_v3_mode = f"V3(2^{s_exp})"

    best_prog = best_v3
    best_mode = best_v3_mode or "NONE"
    for se in (12, 16, 20):
        for merges in (12, 24):
            cand = build_v5_lowreg_split(sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=merges)
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and (best_prog is None or len(cleaned) < len(best_prog)):
                best_prog = cleaned
                best_mode = f"V5_lowreg(2^{se},m={merges})"

    cand_f = build_v5_factor_tree(sv, tgts, val_lim, nregs)
    cleaned_f = _try_clean(sv, tgts, cand_f, val_lim, nregs, vm)
    if cleaned_f is not None and (best_prog is None or len(cleaned_f) < len(best_prog)):
        best_prog = cleaned_f
        best_mode = "V5_factor_tree"

    if best_prog is None:
        for s_exp in (8, 10, 14, 18, 22, 32):
            cand = build_v3_candidate(sv, tgts, val_lim, nregs, split_exp=s_exp)
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and (best_prog is None or len(cleaned) < len(best_prog)):
                best_prog = cleaned
                best_mode = f"V3_fallback(2^{s_exp})"

    v3_len = len(best_v3) if best_v3 is not None else len(best_prog)
    return {
        "id": pid, "lb": lb, "prev_len": v3_len, "final_len": len(best_prog),
        "saved": v3_len - len(best_prog), "mode": best_mode,
        "improved": len(best_prog) < v3_len, "program": best_prog,
    }


def _worker_phase1(task):
    pid, row, prev = task
    sv, tgts = json.loads(row["starting_values"]), json.loads(row["targets"])
    val_lim, nregs = int(row["value_limit"]), int(row["registers"])
    lb = len(set(tgts) - set(sv))
    vm = VM(nregs, val_lim)

    prev_len = prev["length"]
    best_prog, best_mode = prev["program"], prev["mode"]

    for se in (12, 16, 20, 24):
        for m in (0, 2, 4, 6, 8):
            cand = build_v5_lowreg_split(sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m)
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and len(cleaned) < len(best_prog):
                best_prog = cleaned
                best_mode = f"V5_lowreg(2^{se},m={m})"

    for W in (5, 6, 7):
        cand = build_v6_windowed_horner(sv, tgts, val_lim, nregs, W=W)
        cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
        if cleaned is not None and len(cleaned) < len(best_prog):
            best_prog = cleaned
            best_mode = f"V6_horner(W={W})"

    return {
        "id": pid, "lb": lb, "prev_len": prev_len, "final_len": len(best_prog),
        "saved": prev_len - len(best_prog), "mode": best_mode,
        "improved": len(best_prog) < prev_len, "program": best_prog,
    }


# ==============================================================================
# PIPELINE RUNNER & VALIDATION


def _worker_phase2(task):
    pid, row, prev = task
    sv, tgts = json.loads(row["starting_values"]), json.loads(row["targets"])
    val_lim, nregs = int(row["value_limit"]), int(row["registers"])
    lb = len(set(tgts) - set(sv))
    vm = VM(nregs, val_lim)

    prev_len = prev["length"]
    best_prog, best_mode = prev["program"], prev["mode"]

    for se in (15, 18):
        for m in (8, 12, 16, 20):
            cand = build_v5_lowreg_split(sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m)
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and len(cleaned) < len(best_prog):
                best_prog = cleaned
                best_mode = f"V5_lowreg(2^{se},m={m})"

    for se in (12, 15, 16, 18, 20):
        for m in (4, 8, 12, 16):
            cand = build_v5_mst(sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m)
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and len(cleaned) < len(best_prog):
                best_prog = cleaned
                best_mode = f"V5_MST(2^{se},m={m})"

    return {
        "id": pid, "lb": lb, "prev_len": prev_len, "final_len": len(best_prog),
        "saved": prev_len - len(best_prog), "mode": best_mode,
        "improved": len(best_prog) < prev_len, "program": best_prog,
    }


# ==============================================================================
# PIPELINE RUNNER & VALIDATION


def _worker_phase3(task):
    pid, row, prev = task
    sv, tgts = json.loads(row["starting_values"]), json.loads(row["targets"])
    val_lim, nregs = int(row["value_limit"]), int(row["registers"])
    lb = len(set(tgts) - set(sv))
    vm = VM(nregs, val_lim)

    prev_len = prev["length"]
    best_prog, best_mode = prev["program"], prev["mode"]

    for se in (12, 15, 16, 18, 20):
        for m in (8, 12, 16):
            cand = build_v7_quotient_dag(sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m)
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and len(cleaned) < len(best_prog):
                best_prog = cleaned
                best_mode = f"V7(2^{se},m={m})"

    return {
        "id": pid, "lb": lb, "prev_len": prev_len, "final_len": len(best_prog),
        "saved": prev_len - len(best_prog), "mode": best_mode,
        "improved": len(best_prog) < prev_len, "program": best_prog,
    }


# ==============================================================================
# PIPELINE RUNNER & VALIDATION


def _worker_phase4(task):
    pid, row, prev = task
    sv, tgts = json.loads(row["starting_values"]), json.loads(row["targets"])
    val_lim, nregs = int(row["value_limit"]), int(row["registers"])
    lb = len(set(tgts) - set(sv))
    vm = VM(nregs, val_lim)

    prev_len = prev["length"]
    best_prog, best_mode = prev["program"], prev["mode"]

    for se in (12, 14, 15, 16, 18, 20):
        for m in (4, 12, 16, 20, 24):
            cand = build_v8_hub_dag(sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m, use_gcd_hubs=True)
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and len(cleaned) < len(best_prog):
                best_prog = cleaned
                best_mode = f"V8_hub(2^{se},m={m})"
        if se == 14:
            for m in (8, 12, 16, 20, 24):
                cand = build_v8_hub_dag(sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m, use_gcd_hubs=False)
                cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
                if cleaned is not None and len(cleaned) < len(best_prog):
                    best_prog = cleaned
                    best_mode = f"V8(2^{se},m={m})"

    return {
        "id": pid, "lb": lb, "prev_len": prev_len, "final_len": len(best_prog),
        "saved": prev_len - len(best_prog), "mode": best_mode,
        "improved": len(best_prog) < prev_len, "program": best_prog,
    }


# ==============================================================================
# PIPELINE RUNNER & VALIDATION


def _worker_phase6(task):
    pid, row, prev = task
    sv, tgts = json.loads(row["starting_values"]), json.loads(row["targets"])
    val_lim, nregs = int(row["value_limit"]), int(row["registers"])
    lb = len(set(tgts) - set(sv))
    vm = VM(nregs, val_lim)

    prev_len = prev["length"]
    best_prog, best_mode = prev["program"], prev["mode"]

    top_bases = get_best_smooth_bases(sv, tgts, val_lim, top_k=3)
    if not top_bases:
        return {
            "id": pid, "lb": lb, "prev_len": prev_len, "final_len": prev_len,
            "saved": 0, "mode": best_mode, "improved": False, "program": best_prog,
        }

    cand_bases = [b[2] for b in top_bases]
    base_names = {b[2]: b[3] for b in top_bases}

    for se in (14, 15, 16, 18, 20):
        for m in (16, 20, 24):
            for B in cand_bases:
                cand = build_phase6_dag(
                    sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m,
                    use_gcd_hubs=True, smooth_bases=[B]
                )
                cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
                if cleaned is not None and len(cleaned) < len(best_prog):
                    best_prog = cleaned
                    best_mode = f"Phase6(2^{se},m={m},B={base_names[B]})"
            if len(cand_bases) >= 2:
                cand = build_phase6_dag(
                    sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m,
                    use_gcd_hubs=True, smooth_bases=cand_bases[:2]
                )
                cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
                if cleaned is not None and len(cleaned) < len(best_prog):
                    best_prog = cleaned
                    best_mode = f"Phase6(2^{se},m={m},B={base_names[cand_bases[0]]}+{base_names[cand_bases[1]]})"

    return {
        "id": pid, "lb": lb, "prev_len": prev_len, "final_len": len(best_prog),
        "saved": prev_len - len(best_prog), "mode": best_mode,
        "improved": len(best_prog) < prev_len, "program": best_prog,
    }


# ==============================================================================
# PIPELINE RUNNER & VALIDATION


def _worker_phase7(task):
    pid, row, prev = task
    sv, tgts = json.loads(row["starting_values"]), json.loads(row["targets"])
    val_lim, nregs = int(row["value_limit"]), int(row["registers"])
    lb = len(set(tgts) - set(sv))
    vm = VM(nregs, val_lim)

    prev_len = prev["length"]
    best_prog, best_mode = prev["program"], prev["mode"]

    top_bases = get_best_smooth_bases(sv, tgts, val_lim, top_k=2)
    cand_bases = [b[2] for b in top_bases]
    base_names = {b[2]: b[3] for b in top_bases}

    for se in (12, 14, 15, 16, 18, 20):
        for m in (8, 12, 16, 20, 24, 28):
            cand = build_phase7_dag(
                sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m,
                use_gcd_hubs=True, smooth_bases=None
            )
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and len(cleaned) < len(best_prog):
                best_prog = cleaned
                best_mode = f"Phase7(2^{se},m={m})"

            for B in cand_bases[:1]:
                cand = build_phase7_dag(
                    sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m,
                    use_gcd_hubs=True, smooth_bases=[B]
                )
                cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
                if cleaned is not None and len(cleaned) < len(best_prog):
                    best_prog = cleaned
                    best_mode = f"Phase7(2^{se},m={m},B={base_names.get(B, B)})"

    return {
        "id": pid, "lb": lb, "prev_len": prev_len, "final_len": len(best_prog),
        "saved": prev_len - len(best_prog), "mode": best_mode,
        "improved": len(best_prog) < prev_len, "program": best_prog,
    }


# ==============================================================================
# PIPELINE RUNNER & VALIDATION


def _worker_phase8(task):
    pid, row, prev = task
    sv, tgts = json.loads(row["starting_values"]), json.loads(row["targets"])
    val_lim, nregs = int(row["value_limit"]), int(row["registers"])
    lb = len(set(tgts) - set(sv))
    vm = VM(nregs, val_lim)

    prev_len = prev["length"]
    best_prog, best_mode = prev["program"], prev["mode"]

    top_bases = get_best_smooth_bases(sv, tgts, val_lim, top_k=1)
    cand_bases = [b[2] for b in top_bases]
    base_names = {b[2]: b[3] for b in top_bases}

    for se in (15, 16, 18, 20):
        for m in (16, 24, 28):
            cand = build_phase8_dag(
                sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m,
                use_gcd_hubs=True, smooth_bases=None
            )
            cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
            if cleaned is not None and len(cleaned) < len(best_prog):
                best_prog = cleaned
                best_mode = f"Phase8(2^{se},m={m})"

            for B in cand_bases:
                cand = build_phase8_dag(
                    sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=m,
                    use_gcd_hubs=True, smooth_bases=[B]
                )
                cleaned = _try_clean(sv, tgts, cand, val_lim, nregs, vm)
                if cleaned is not None and len(cleaned) < len(best_prog):
                    best_prog = cleaned
                    best_mode = f"Phase8(2^{se},m={m},B={base_names.get(B, B)})"

    return {
        "id": pid, "lb": lb, "prev_len": prev_len, "final_len": len(best_prog),
        "saved": prev_len - len(best_prog), "mode": best_mode,
        "improved": len(best_prog) < prev_len, "program": best_prog,
    }


# ==============================================================================
# PIPELINE RUNNER & VALIDATION


def _worker_phase9(task):
    pid, row, prev, run_beam = task
    sv, tgts = json.loads(row["starting_values"]), json.loads(row["targets"])
    val_lim, nregs = int(row["value_limit"]), int(row["registers"])
    lb = len(set(tgts) - set(sv))
    prev_len = prev["length"]
    best_prog, best_mode = prev["program"], prev["mode"]

    if not run_beam:
        return {
            "id": pid, "lb": lb, "prev_len": prev_len, "final_len": prev_len,
            "saved": 0, "mode": best_mode, "improved": False, "program": best_prog,
        }

    vm = VM(nregs, val_lim)
    top_bases = get_best_smooth_bases(sv, tgts, val_lim, top_k=1)
    sb = [top_bases[0][2]] if top_bases else None
    sb_name = top_bases[0][3] if top_bases else "none"

    for se in (15, 16, 18):
        for c9 in build_phase9_beam_candidates(
            sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=24,
            use_gcd_hubs=True, smooth_bases=None, beam_width=8
        ):
            cleaned = _try_clean(sv, tgts, c9, val_lim, nregs, vm)
            if cleaned is not None and len(cleaned) < len(best_prog):
                best_prog = cleaned
                best_mode = f"Phase9_beam(2^{se},w=8)"

        if sb is not None:
            for c9 in build_phase9_beam_candidates(
                sv, tgts, val_lim, nregs, split_exp=se, max_bpe_merges=24,
                use_gcd_hubs=True, smooth_bases=sb, beam_width=8
            ):
                cleaned = _try_clean(sv, tgts, c9, val_lim, nregs, vm)
                if cleaned is not None and len(cleaned) < len(best_prog):
                    best_prog = cleaned
                    best_mode = f"Phase9_beam(2^{se},w=8,B={sb_name})"

    return {
        "id": pid, "lb": lb, "prev_len": prev_len, "final_len": len(best_prog),
        "saved": prev_len - len(best_prog), "mode": best_mode,
        "improved": len(best_prog) < prev_len, "program": best_prog,
    }


# ==============================================================================
# PIPELINE RUNNER & VALIDATION
# ==============================================================================

def run_phase(phase_label, worker_fn, tasks, ordered_ids, row_map, out_dir, file_tag, workers):
    t0 = time.perf_counter()
    n_total = len(ordered_ids)
    log_every = 100 if n_total >= 100 else max(1, n_total // 2)
    print(f"\n{'=' * 72}", flush=True)
    print(f"STARTING {phase_label} ({n_total} puzzles, workers={workers})", flush=True)
    print(f"{'=' * 72}", flush=True)

    results = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(worker_fn, t) for t in tasks]
        done_cnt = 0
        for fut in as_completed(futs):
            res = fut.result()
            results[res["id"]] = res
            done_cnt += 1
            if done_cnt % log_every == 0 or done_cnt == n_total:
                tot_prev = sum(r["prev_len"] for r in results.values())
                tot_new = sum(r["final_len"] for r in results.values())
                wins = sum(1 for r in results.values() if r["improved"])
                print(
                    f"  [{done_cnt}/{n_total}] Prev={tot_prev:,} -> New={tot_new:,} "
                    f"(-{tot_prev - tot_new:,}, wins={wins}) | Elapsed={time.perf_counter()-t0:.1f}s",
                    flush=True,
                )

    fwd_ok, rev_ok = 0, 0
    for pid in ordered_ids:
        r = row_map[pid]
        vm = VM(int(r["registers"]), int(r["value_limit"]))
        sv = json.loads(r["starting_values"])
        tgts = json.loads(r["targets"])
        prog = results[pid]["program"]
        if len(prog) <= 4096 and vm.validate_program(sv, tgts, prog)[0]:
            fwd_ok += 1
        if len(prog) <= 4096 and vm.validate_program(sv, list(reversed(tgts)), prog)[0]:
            rev_ok += 1

    assert fwd_ok == n_total, f"{phase_label} forward validation failed: {fwd_ok}/{n_total}"
    assert rev_ok == n_total, f"{phase_label} reverse validation failed: {rev_ok}/{n_total}"

    sub_path = out_dir / f"submission_{file_tag}.csv"
    with open(sub_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "program"])
        for pid in ordered_ids:
            w.writerow([pid, json.dumps(results[pid]["program"], separators=(",", ":"))])

    champs = {
        pid: {
            "length": results[pid]["final_len"],
            "mode": results[pid]["mode"],
            "program": results[pid]["program"],
        }
        for pid in ordered_ids
    }
    champ_path = out_dir / f"champions_{file_tag}.json"
    champ_path.write_text(json.dumps(champs), encoding="utf-8")

    tot_lb = sum(results[pid]["lb"] for pid in ordered_ids)
    tot_prev = sum(results[pid]["prev_len"] for pid in ordered_ids)
    tot_new = sum(results[pid]["final_len"] for pid in ordered_ids)
    wins = sum(1 for pid in ordered_ids if results[pid]["improved"])
    elapsed = time.perf_counter() - t0

    print(
        f"COMPLETE {phase_label} | Fwd={fwd_ok}/{n_total} | Rev={rev_ok}/{n_total} | "
        f"Prev={tot_prev:,} -> New={tot_new:,} (-{tot_prev - tot_new:,}, wins={wins}) | "
        f"Ratio={tot_new / tot_lb:.4f}x LB | Time={elapsed:.1f}s",
        flush=True,
    )
    return champs, {
        "phase": phase_label,
        "prev": tot_prev,
        "new": tot_new,
        "saved": tot_prev - tot_new,
        "wins": wins,
        "ratio_to_lb": round(tot_new / tot_lb, 4),
        "elapsed_s": round(elapsed, 2),
        "submission": str(sub_path),
    }


def main():
    parser = argparse.ArgumentParser(description="Run Santa 2026 solver pipeline (Phases 0-7) from raw puzzles.csv")
    parser.add_argument("--input", type=Path, default=WORKSPACE / "puzzles.csv", help="Path to puzzles.csv")
    parser.add_argument("--out-dir", type=Path, default=WORKSPACE / "repro_output", help="Output directory")
    parser.add_argument("--workers", type=int, default=12, help="ProcessPoolExecutor workers")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of puzzles (for smoke tests)")
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()

    with open(args.input, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if args.limit is not None:
        rows = rows[:args.limit]

    row_map = {r["id"]: r for r in rows}
    ordered_ids = [r["id"] for r in rows]
    print(f"Loaded {len(rows)} puzzles from {args.input}", flush=True)

    history = []

    # Phase 0: V3 + V5 + V1 Baseline
    champs, s0 = run_phase(
        "Phase 0 (V3 + V5 + V1 Baseline)",
        _worker_phase0, [row_map[pid] for pid in ordered_ids],
        ordered_ids, row_map, args.out_dir, "phase0_v1_v3_v5", args.workers,
    )
    history.append(s0)

    # Phase 1: Adaptive V5 + V6 Horner
    champs, s1 = run_phase(
        "Phase 1 (Adaptive V5 + V6 Horner)",
        _worker_phase1, [(pid, row_map[pid], champs[pid]) for pid in ordered_ids],
        ordered_ids, row_map, args.out_dir, "phase1_v6", args.workers,
    )
    history.append(s1)

    # Phase 2: V5_MST
    champs, s2 = run_phase(
        "Phase 2 (V5_MST Linear Lattice)",
        _worker_phase2, [(pid, row_map[pid], champs[pid]) for pid in ordered_ids],
        ordered_ids, row_map, args.out_dir, "phase2_mst", args.workers,
    )
    history.append(s2)

    # Phase 3: V7 Quotient-Factor DAG
    champs, s3 = run_phase(
        "Phase 3 (V7 Quotient-Factor DAG)",
        _worker_phase3, [(pid, row_map[pid], champs[pid]) for pid in ordered_ids],
        ordered_ids, row_map, args.out_dir, "phase3_v7", args.workers,
    )
    history.append(s3)

    # Phase 4: V8 GCD Hub DAG
    champs, s4 = run_phase(
        "Phase 4 (V8 GCD Hub DAG)",
        _worker_phase4, [(pid, row_map[pid], champs[pid]) for pid in ordered_ids],
        ordered_ids, row_map, args.out_dir, "phase4_v8", args.workers,
    )
    history.append(s4)

    # Phase 5: Bounded Bidirectional Search (Rejected)
    print("\n[SKIPPED / REJECTED] Phase 5 (Bounded Bidirectional Search): 0/40 wins in benchmark (0.80% bridge hit rate).", flush=True)

    # Phase 6: Smooth Non-Power-of-2 Bases inside V8
    champs, s6 = run_phase(
        "Phase 6 (Smooth Bases in V8)",
        _worker_phase6, [(pid, row_map[pid], champs[pid]) for pid in ordered_ids],
        ordered_ids, row_map, args.out_dir, "phase6_smooth", args.workers,
    )
    history.append(s6)

    # Phase 7: Sethi-Ullman Scheduling + Subtree Clustering
    champs, s7 = run_phase(
        "Phase 7 (Sethi-Ullman Scheduling)",
        _worker_phase7, [(pid, row_map[pid], champs[pid]) for pid in ordered_ids],
        ordered_ids, row_map, args.out_dir, "phase7_sethi_ullman", args.workers,
    )
    history.append(s7)

    # Phase 8: Prime-Smooth Residual Chains
    champs, s8 = run_phase(
        "Phase 8 (Prime-Smooth Residual Chains)",
        _worker_phase8, [(pid, row_map[pid], champs[pid]) for pid in ordered_ids],
        ordered_ids, row_map, args.out_dir, "phase8_prime_smooth", args.workers,
    )
    history.append(s8)

    # Phase 9: Cost-Guided Beam Search (Top 100 Costliest Puzzles)
    top100_ids = {
        pid for pid, _ in sorted(
            champs.items(), key=lambda kv: kv[1]["length"], reverse=True
        )[:min(100, len(ordered_ids))]
    }
    champs, s9 = run_phase(
        "Phase 9 (Cost-Guided Beam Search, Top 100)",
        _worker_phase9, [(pid, row_map[pid], champs[pid], pid in top100_ids) for pid in ordered_ids],
        ordered_ids, row_map, args.out_dir, "phase9_final", args.workers,
    )
    history.append(s9)

    summary_path = args.out_dir / "pipeline_summary.json"
    summary_path.write_text(json.dumps(history, indent=2), encoding="utf-8")

    print(f"\n{'=' * 72}", flush=True)
    print(f"ALL PHASES COMPLETE in {time.perf_counter() - t_all:.1f}s", flush=True)
    print(f"Final Score: {s9['new']:,} instructions ({s9['ratio_to_lb']:.4f}x LB)", flush=True)
    print(f"Final Submission: {s9['submission']}", flush=True)
    print(f"{'=' * 72}", flush=True)


if __name__ == "__main__":
    main()

```
