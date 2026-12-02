#!/usr/bin/env python3
"""
Standalone Ground-Up Basis-Discovery & Joint Arithmetic Network Prototype.

Shifts from target-by-target expression construction to discovering a compact
shared generative basis B such that:
    Cost(S -> B) + sum_{t in T} dist_{1-2 op}(B -> t)
is minimized globally across all targets, followed by multi-producer MILP
network selection and register-aware compilation (exact DP pebbling for small
DAGs, Sethi-Ullman + Belady for larger DAGs).

Usage:
    python experiments/basis_discovery.py --controls
    python experiments/basis_discovery.py --bench64
"""
import argparse
import csv
import json
import math
import random
import sys
import time
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csc_matrix

csv.field_size_limit(1 << 24)
DECADES = (6, 9, 12, 15, 18)


# ==============================================================================
# 1. Independent Referee & Family Classifier (from e0_family_attribution.py)
# ==============================================================================
def referee(starts: Tuple[int, ...], targets: Tuple[int, ...], limit: int, nreg: int, prog: List[List[Any]]) -> Tuple[bool, str, int]:
    if not isinstance(prog, list) or len(prog) > 4096:
        return False, "length", len(prog) if isinstance(prog, list) else -1
    if len(json.dumps(prog, separators=(",", ":")).encode()) > 131072:
        return False, "bytes", len(prog)
    reg: List[Optional[int]] = [None] * nreg
    for k, s in enumerate(starts):
        reg[k] = s
    seen = set(starts)
    for n, ins in enumerate(prog):
        if not (isinstance(ins, list) and len(ins) == 4):
            return False, f"step {n}: shape", len(prog)
        op, i, j, d = ins
        if op not in "+-*/" or len(op) != 1 or any(type(x) is not int or not 0 <= x < nreg for x in (i, j, d)):
            return False, f"step {n}: op/index", len(prog)
        a, b = reg[i], reg[j]
        if a is None or b is None:
            return False, f"step {n}: undefined source", len(prog)
        if op == "+":
            v = a + b
        elif op == "-":
            v = a - b
        elif op == "*":
            v = a * b
        else:
            if b == 0 or a % b:
                return False, f"step {n}: inexact division", len(prog)
            v = a // b
        if not 1 <= v <= limit:
            return False, f"step {n}: value {v} out of range", len(prog)
        reg[d] = v
        seen.add(v)
    miss = [t for t in targets if t not in seen]
    return (not miss), ("ok" if not miss else f"missing {len(miss)} targets"), len(prog)


def classify_family(starts: Tuple[int, ...], targets: Tuple[int, ...]) -> str:
    unmet = [t for t in dict.fromkeys(targets) if t not in starts]
    if len(unmet) <= 4 and all(t.bit_length() <= 16 for t in unmet):
        return "tiny"
    if starts and max(starts) >= 100:
        return "independent"
    ts = sorted(unmet) or [1]
    if ts[0] > 0 and math.log2(ts[-1] / ts[0]) < 3.4:
        return "independent"
    for D in DECADES:
        inside = sum(10 ** (D - 1) <= t < 10 ** D for t in ts)
        below = sum(t < 10 ** (D - 1) for t in ts)
        if inside >= 0.38 * len(ts) and below >= 0.25 * len(ts):
            return "mixed"
    return "multiplicative" if float(np.median(ts)) < 2 ** 27.5 else "shared"


# ==============================================================================
# 2. Register-Aware Compilation: Exact Pebbling (Small) + Sethi-Ullman Belady
# ==============================================================================
def compile_exact_pebble(starts: Tuple[int, ...], targets: Tuple[int, ...], limit: int, nreg: int,
                         recipes: List[Tuple[int, str, int, int]], max_states: int = 8000) -> Optional[List[List[Any]]]:
    """Exact BFS/DP over (live_regs, achieved_mask) for small networks/register counts."""
    unmet = [t for t in dict.fromkeys(targets) if t not in starts]
    if not unmet:
        return []
    t_idx = {t: i for i, t in enumerate(unmet)}
    full_mask = (1 << len(unmet)) - 1

    # Restrict recipes to valid ones
    rec_by_val: Dict[int, List[Tuple[str, int, int]]] = defaultdict(list)
    for v, op, a, b in recipes:
        if 1 <= v <= limit:
            rec_by_val[v].append((op, a, b))

    init_regs = tuple(list(starts) + [0] * (nreg - len(starts)))
    init_mask = 0
    for s in starts:
        if s in t_idx:
            init_mask |= (1 << t_idx[s])
    if init_mask == full_mask:
        return []

    q = deque([(init_regs, init_mask)])
    parent: Dict[Tuple[Tuple[int, ...], int], Optional[Tuple[Tuple[Tuple[int, ...], int], List[Any]]]] = {(init_regs, init_mask): None}

    while q and len(parent) < max_states:
        regs, mask = q.popleft()
        val_to_reg: Dict[int, int] = {}
        for idx_r, rv in enumerate(regs):
            if rv > 0 and rv not in val_to_reg:
                val_to_reg[rv] = idx_r
        empty_regs = [idx_r for idx_r, rv in enumerate(regs) if rv == 0]
        dest_regs = empty_regs[:1] if empty_regs else list(range(nreg))

        # Generate all legal 1-op transitions from currently live registers
        vals = list(val_to_reg.keys())
        cand_ops: List[Tuple[str, int, int, int]] = []
        for i, a in enumerate(vals):
            ra = val_to_reg[a]
            for b in vals[i:]:
                rb = val_to_reg[b]
                if a + b <= limit:
                    cand_ops.append(("+", ra, rb, a + b))
                if a <= limit // max(1, b):
                    cand_ops.append(("*", ra, rb, a * b))
                if a > b:
                    cand_ops.append(("-", ra, rb, a - b))
                elif b > a:
                    cand_ops.append(("-", rb, ra, b - a))
                if b > 0 and a >= b and a % b == 0:
                    cand_ops.append(("/", ra, rb, a // b))
                if a > 0 and b > a and b % a == 0:
                    cand_ops.append(("/", rb, ra, b // a))

        # Prioritize operations that directly produce unmet targets or known recipe nodes
        useful_vals = set(unmet) | set(rec_by_val.keys())
        cand_ops.sort(key=lambda x: (0 if x[3] in t_idx else (1 if x[3] in useful_vals else 2)))

        for op, ra, rb, nv in cand_ops:
            nmask = mask | (1 << t_idx[nv]) if nv in t_idx else mask
            for rd in dest_regs:
                nregs_l = list(regs)
                nregs_l[rd] = nv
                nregs = tuple(nregs_l)
                state = (nregs, nmask)
                if state in parent:
                    continue
                parent[state] = ((regs, mask), [op, ra, rb, rd])
                if nmask == full_mask:
                    prog: List[List[Any]] = []
                    cur = state
                    while parent[cur] is not None:
                        prev, ins = parent[cur]
                        prog.append(ins)
                        cur = prev
                    prog.reverse()
                    return prog
                q.append(state)
    return None


def compile_dag_belady(starts: Tuple[int, ...], targets: Tuple[int, ...], limit: int, nreg: int,
                       defs: Dict[int, Tuple[str, int, int]]) -> Optional[List[List[Any]]]:
    unmet = [t for t in dict.fromkeys(targets) if t not in starts]
    if not unmet:
        return []
    sset = set(starts)
    # Prune dead nodes
    live: Dict[int, Tuple[str, int, int]] = {}
    stk = [t for t in unmet if t in defs]
    while stk:
        v = stk.pop()
        if v in sset or v in live or v not in defs:
            continue
        live[v] = defs[v]
        stk.append(defs[v][1])
        stk.append(defs[v][2])

    if any(t not in sset and t not in live for t in unmet):
        return None

    su_w: Dict[int, int] = {}
    def calc_w(v: int) -> int:
        if v in su_w:
            return su_w[v]
        if v in sset or v not in live:
            su_w[v] = 1
            return 1
        _, a, b = live[v]
        wa, wb = calc_w(a), calc_w(b)
        su_w[v] = wa + 1 if wa == wb else max(wa, wb)
        return su_w[v]
    for t in unmet:
        calc_w(t)

    def make_order(use_sethi: bool) -> List[int]:
        placed = set(sset)
        visiting: Set[int] = set()
        seq: List[int] = []
        def dfs(v: int):
            if v in placed or v in visiting or v not in live:
                return
            visiting.add(v)
            _, a, b = live[v]
            if use_sethi and su_w.get(b, 1) > su_w.get(a, 1):
                dfs(b); dfs(a)
            else:
                dfs(a); dfs(b)
            visiting.remove(v)
            placed.add(v)
            seq.append(v)
        t_ord = sorted(unmet, key=lambda x: -su_w.get(x, 1)) if use_sethi else list(unmet)
        for t in t_ord:
            dfs(t)
        return seq

    def emit_order(seq: List[int]) -> Optional[List[List[Any]]]:
        uses: Dict[int, List[int]] = defaultdict(list)
        for i in range(len(seq) - 1, -1, -1):
            _, a, b = live[seq[i]]
            uses[a].append(i)
            if b != a:
                uses[b].append(i)
        bank: List[Optional[int]] = list(starts) + [None] * (nreg - len(starts))
        prog: List[List[Any]] = []
        def ensure_reg(v: int, locked: Set[int], depth: int = 0) -> Optional[int]:
            if depth > 48:
                return None
            if v in bank:
                return bank.index(v)
            if v not in live:
                return None
            op, a, b = live[v]
            ra = ensure_reg(a, locked, depth + 1)
            if ra is None:
                return None
            rb = ensure_reg(b, locked | {ra}, depth + 1)
            if rb is None:
                return None
            forb = locked | {ra, rb}
            rd, latest = -1, -1
            for k in range(nreg):
                if k in forb:
                    continue
                old = bank[k]
                if old is None:
                    rd = k; break
                if old in sset and uses[old]:
                    continue
                nu = uses[old][-1] if uses[old] else 10 ** 9
                if nu > latest:
                    rd, latest = k, nu
            if rd < 0:
                for k in range(nreg):
                    if k not in forb and (bank[k] not in sset or bank.count(bank[k]) > 1):
                        rd = k; break
            if rd < 0:
                return None
            bank[rd] = v
            prog.append([op, ra, rb, rd])
            return rd
        for v in seq:
            _, a, b = live[v]
            uses[a].pop()
            if b != a:
                uses[b].pop()
            if ensure_reg(v, set()) is None:
                return None
        ok, _, _ = referee(starts, targets, limit, nreg, prog)
        return prog if ok else None

    cands = [p for p in (emit_order(make_order(True)), emit_order(make_order(False))) if p is not None]
    return min(cands, key=len) if cands else None


# ==============================================================================
# 3. OPT_BANK (0-1 BFS) & Multi-Producer Global Recipe Selector (HiGHS MILP)
# ==============================================================================
def build_opt_bank(starts: Tuple[int, ...], limit: int, max_val: int = 2048, max_depth: int = 4) -> Tuple[Dict[int, int], Dict[int, Tuple[str, int, int]]]:
    cap = min(limit, max_val)
    cost: Dict[int, int] = {}
    recipes: Dict[int, Tuple[str, int, int]] = {}
    frontier: List[int] = []
    for s in starts:
        if 1 <= s <= limit and s not in cost:
            cost[s] = 0; frontier.append(s)
    if 1 not in cost and starts:
        cost[1] = 1; recipes[1] = ("/", starts[0], starts[0]); frontier.append(1)
    for _ in range(max_depth):
        if not frontier or len(cost) >= 900:
            break
        cur = sorted(cost.keys())[:160]
        nf: List[int] = []
        for i, a in enumerate(cur):
            ca = cost[a]
            for b in cur[:i + 1]:
                c_new = (ca if a == b else ca + cost[b]) + 1
                for op, x, y, v in (("+", a, b, a + b), ("*", a, b, a * b), ("-", a, b, a - b), ("-", b, a, b - a)):
                    if 1 <= v <= cap and c_new < cost.get(v, 10 ** 9):
                        cost[v] = c_new; recipes[v] = (op, x, y); nf.append(v)
                if b > 0 and a > b and a % b == 0:
                    q = a // b
                    if 1 <= q <= cap and c_new < cost.get(q, 10 ** 9):
                        cost[q] = c_new; recipes[q] = ("/", a, b); nf.append(q)
                if a > 0 and b > a and b % a == 0:
                    q = b // a
                    if 1 <= q <= cap and c_new < cost.get(q, 10 ** 9):
                        cost[q] = c_new; recipes[q] = ("/", b, a); nf.append(q)
        frontier = nf
    return cost, recipes


def select_global_network_milp(starts: Tuple[int, ...], targets: Tuple[int, ...], limit: int, nreg: int,
                               all_recipes: List[Tuple[int, str, int, int]], time_limit: float = 4.0) -> Optional[List[List[Any]]]:
    """Select minimum-node acyclic arithmetic sub-network across alternative recipes."""
    sset = set(starts)
    unmet = set(t for t in targets if t not in sset)
    if not unmet:
        return []
    rec_by_v: Dict[int, List[Tuple[str, int, int]]] = defaultdict(list)
    seen_r: Set[Tuple[int, str, int, int]] = set()
    for v, op, a, b in all_recipes:
        if v in sset or not (1 <= v <= limit):
            continue
        key = (v, op, a, b)
        if key not in seen_r:
            seen_r.add(key)
            rec_by_v[v].append((op, a, b))

    # Iterative pruning of unproducible values
    changed = True
    while changed:
        changed = False
        avail = sset | set(rec_by_v.keys())
        for v in list(rec_by_v.keys()):
            valid = [(op, a, b) for op, a, b in rec_by_v[v] if a in avail and b in avail]
            if not valid:
                del rec_by_v[v]; changed = True
            elif len(valid) != len(rec_by_v[v]):
                rec_by_v[v] = valid; changed = True

    if any(t not in sset and t not in rec_by_v for t in unmet):
        return None

    nodes = sorted(rec_by_v.keys())
    if len(nodes) > 1200:
        return None
    node_idx = {v: i for i, v in enumerate(nodes)}
    recipes_flat: List[Tuple[int, str, int, int]] = [(v, op, a, b) for v in nodes for op, a, b in rec_by_v[v]]
    n_v, n_r = len(nodes), len(recipes_flat)
    n_vars = n_v + n_r

    rows, cols, vals = [], [], []
    lb, ub = [], []
    row = 0
    for v in unmet:
        if v in node_idx:
            rows.append(row); cols.append(node_idx[v]); vals.append(1.0); lb.append(1.0); ub.append(1.0); row += 1
    r_by_v: Dict[int, List[int]] = defaultdict(list)
    for r_i, (v, _, _, _) in enumerate(recipes_flat):
        r_by_v[v].append(n_v + r_i)
    for v in nodes:
        rows.append(row); cols.append(node_idx[v]); vals.append(-1.0)
        for ri in r_by_v[v]:
            rows.append(row); cols.append(ri); vals.append(1.0)
        lb.append(0.0); ub.append(0.0); row += 1
    for r_i, (_, _, a, b) in enumerate(recipes_flat):
        if a in node_idx:
            rows.extend([row, row]); cols.extend([n_v + r_i, node_idx[a]]); vals.extend([1.0, -1.0]); lb.append(-np.inf); ub.append(0.0); row += 1
        if b != a and b in node_idx:
            rows.extend([row, row]); cols.extend([n_v + r_i, node_idx[b]]); vals.extend([1.0, -1.0]); lb.append(-np.inf); ub.append(0.0); row += 1

    c_obj = np.array([1.0] * n_v + [0.0] * n_r, dtype=float)
    integrality = np.ones(n_vars, dtype=int)
    t_end = time.time() + time_limit
    for _ in range(16):
        if time.time() > t_end:
            break
        A = csc_matrix((vals, (rows, cols)), shape=(row, n_vars))
        res = milp(c=c_obj, integrality=integrality, bounds=Bounds(0, 1),
                   constraints=LinearConstraint(A, lb, ub), options={"time_limit": max(0.2, t_end - time.time())})
        if not res.success or res.x is None:
            break
        sel: Dict[int, Tuple[str, int, int]] = {}
        sel_ridx: Dict[int, int] = {}
        for r_i, (v, op, a, b) in enumerate(recipes_flat):
            if res.x[n_v + r_i] > 0.5:
                sel[v] = (op, a, b); sel_ridx[v] = r_i
        # Cycle detection
        state: Dict[int, int] = {}
        cyc: List[int] = []
        def find_cyc(u: int) -> bool:
            state[u] = 1
            _, a, b = sel[u]
            for dep in (a, b):
                if dep in sel:
                    if state.get(dep) == 1:
                        cyc.append(sel_ridx[u]); return True
                    if state.get(dep, 0) == 0 and find_cyc(dep):
                        cyc.append(sel_ridx[u]); return True
            state[u] = 2
            return False
        for v in list(sel.keys()):
            if state.get(v, 0) == 0 and find_cyc(v):
                break
        if not cyc:
            return compile_dag_belady(starts, targets, limit, nreg, sel)
        for ri in cyc:
            rows.append(row); cols.append(n_v + ri); vals.append(1.0)
        lb.append(-np.inf); ub.append(float(len(cyc) - 1)); row += 1
    return None


# ==============================================================================
# 4. Mechanism 1: Joint Multi-Target Backward MITM (Depth 1 & Depth 2)
# ==============================================================================
def joint_reverse_mitm_recipes(starts: Tuple[int, ...], targets: Tuple[int, ...], limit: int,
                               extra_avail: Optional[List[int]] = None) -> List[Tuple[int, str, int, int]]:
    unmet = [t for t in dict.fromkeys(targets) if t not in starts]
    if not unmet:
        return []
    bank_cost, bank_rec = build_opt_bank(starts, limit, max_val=2048, max_depth=4)
    avail = sorted(set(starts) | set(bank_cost.keys()) | set(extra_avail or []))[:80]
    recipes: List[Tuple[int, str, int, int]] = [(v, op, a, b) for v, (op, a, b) in bank_rec.items()]

    # 1-step & 2-step non-monotonic reverse frontier per target
    witness_hits: Dict[int, List[Tuple[int, str, int, int]]] = defaultdict(list)
    for t in unmet:
        seen_t: Set[int] = set()
        for a in avail:
            cands = []
            if t > a: cands.append((t - a, "+", t - a, a))
            if t + a <= limit: cands.append((t + a, "-", t + a, a))
            if a > t: cands.append((a - t, "-", a, a - t))
            if a > 1 and t % a == 0: cands.append((t // a, "*", t // a, a))
            if t <= limit // max(1, a): cands.append((t * a, "/", t * a, a))
            if t > 1 and a > t and a % t == 0: cands.append((a // t, "/", a, a // t))
            for h, op, lx, rx in cands:
                if 1 <= h <= limit and h not in seen_t:
                    seen_t.add(h)
                    witness_hits[h].append((t, op, lx, rx))
                    if h in bank_cost or h in starts:
                        recipes.append((t, op, lx, rx))

    # Emit witness hits for shared intermediates
    def wscore(kv):
        h, hits = kv
        hc = bank_cost.get(h, h.bit_length())
        ac = sum(bank_cost.get(x, 32) for _, _, lx, rx in hits for x in (lx, rx) if x != h)
        return (-len(hits), hc + ac)

    for h, hits in sorted(witness_hits.items(), key=wscore):
        if len(hits) >= 2:
            for t, op, lx, rx in hits:
                recipes.append((t, op, lx, rx))
            if h not in bank_rec and h not in starts:
                # Synthesize h via NAF or 2-op if small
                pass
    return recipes


# ==============================================================================
# 5. Mechanism 2: Ground-Up Basis-First Bilevel Annealing (B3)
# ==============================================================================
def _to_naf(n: int) -> List[Tuple[int, int]]:
    terms, k = [], 0
    while n > 0:
        if n & 1:
            d = 2 - (n & 3)
            terms.append((k, d))
            n -= d
        n >>= 1; k += 1
    terms.reverse()
    return terms


def _build_naf_into(x: int, limit: int, starts: Tuple[int, ...], defs: Dict[int, Tuple[str, int, int]], known: Set[int]) -> int:
    if x in known:
        return x
    if 1 not in known and starts:
        defs[1] = ("/", starts[0], starts[0]); known.add(1)
    if x >= (1 << 16) and (1 << 16) in known:
        q, r = divmod(x, 1 << 16)
        qh = _build_naf_into(q, limit, starts, defs, known)
        prod = qh * (1 << 16)
        if prod not in known and prod <= limit:
            defs[prod] = ("*", qh, 1 << 16); known.add(prod)
        if r == 0:
            return prod
        rh = _build_naf_into(r, limit, starts, defs, known)
        if prod + rh <= limit and prod + rh not in known:
            defs[prod + rh] = ("+", prod, rh); known.add(prod + rh)
        return prod + rh
    terms = _to_naf(x)
    for e, _ in terms:
        p2 = 1 << e
        if p2 not in known:
            cur = max((p for p in known if p & (p - 1) == 0 and p < p2), default=1)
            while cur < p2:
                nxt = cur * 2
                if nxt <= limit and nxt not in known:
                    defs[nxt] = ("+", cur, cur); known.add(nxt)
                cur = nxt
    acc = 1 << terms[0][0]
    for e, sgn in terms[1:]:
        p2 = 1 << e
        nxt = acc + p2 if sgn > 0 else acc - p2
        if not (1 <= nxt <= limit):
            bterms = [(i, 1) for i in range(x.bit_length() - 1, -1, -1) if (x >> i) & 1]
            acc = 1 << bterms[0][0]
            for eb, _ in bterms[1:]:
                pb = 1 << eb
                if acc + pb not in known:
                    defs[acc + pb] = ("+", acc, pb); known.add(acc + pb)
                acc += pb
            return acc
        if nxt not in known:
            defs[nxt] = ("+" if sgn > 0 else "-", acc, p2); known.add(nxt)
        acc = nxt
    return acc


def propose_candidate_hubs(starts: Tuple[int, ...], targets: Tuple[int, ...], limit: int) -> List[int]:
    """Generate rich structural hub candidates across all targets."""
    unmet = sorted(set(t for t in targets if t not in starts))
    if not unmet:
        return []
    scores: Counter = Counter()
    # 1. GCDs & differences
    for i in range(len(unmet)):
        ti = unmet[i]
        for j in range(i + 1, min(len(unmet), i + 10)):
            tj = unmet[j]
            g = math.gcd(ti, tj)
            if 2 <= g <= limit:
                scores[g] += 3
            diff = abs(tj - ti)
            if 2 <= diff <= limit:
                scores[diff] += 2
            # CF convergents
            a, b = tj, ti
            h0, h1, k0, k1 = 0, 1, 1, 0
            while b:
                q, r = divmod(a, b)
                h2, k2 = q * h1 + h0, q * k1 + k0
                if k2 > 32 or h2 > 32:
                    break
                if k2 >= 1 and h2 >= 1:
                    m_est = ti // k2
                    if 100 < m_est <= limit and abs(ti - k2 * m_est) + abs(tj - h2 * m_est) < (m_est >> 4):
                        scores[m_est] += 3
                h0, h1, k0, k1 = h1, h2, k1, k2
                a, b = b, r
        # 2. Shared bit-prefixes & small quotients
        for shift in (8, 12, 16, 20, 24, 28, 32):
            p = ti >> shift
            if 4 <= p <= limit:
                scores[p] += 1
        for k in range(2, 17):
            q = ti // k
            if 16 <= q <= limit:
                scores[q] += 1
    # 3. Powers of small bases & 2^k
    for k in range(1, 31):
        if (1 << k) <= limit:
            scores[1 << k] += 1
    for bbase in (3, 5, 6, 7, 10) + tuple(s for s in starts if 2 <= s <= 100):
        v = bbase
        while v <= limit // max(2, bbase):
            v *= bbase
            if v >= 100:
                scores[v] += 1
    sset = set(starts)
    return [h for h, _ in scores.most_common(96) if 2 <= h <= limit and h not in sset]


def solve_basis_discovery(starts: Tuple[int, ...], targets: Tuple[int, ...], limit: int, nreg: int,
                          seed: int = 42, budget_s: float = 2.0) -> Optional[List[List[Any]]]:
    """Ground-up basis discovery + multi-producer MILP + register compilation."""
    unmet = [t for t in dict.fromkeys(targets) if t not in starts]
    if not unmet:
        return []
    t_start = time.time()
    rng = random.Random(seed)
    bank_cost, bank_rec = build_opt_bank(starts, limit, max_val=2048, max_depth=4)
    small_vals = sorted(bank_cost.keys())[:48]
    hub_pool = propose_candidate_hubs(starts, targets, limit)

    def est_fast(v: int) -> int:
        if v in bank_cost:
            return bank_cost[v]
        if v < (1 << 16):
            return len(_to_naf(v)) + 2
        q, r = divmod(v, 1 << 16)
        return est_fast(q) + 1 + (est_fast(r) + 1 if r else 0)

    def eval_basis(basis: List[int]) -> int:
        # True basis cost (no artificial 18-op cap!) + sum of best 1-2 op connection costs
        bset = set(starts) | set(basis) | set(small_vals[:24])
        total = sum(est_fast(b) for b in basis)
        for t in unmet:
            if t in bset:
                continue
            best_t = est_fast(t)
            for b in basis:
                if b == t:
                    best_t = 0; break
                if b > 1 and t % b == 0:
                    best_t = min(best_t, 1 + est_fast(t // b))
                elif t > b:
                    d = t - b
                    best_t = min(best_t, 1 + est_fast(d))
                    if b > 16:
                        q, r = divmod(t, b)
                        if q > 1:
                            best_t = min(best_t, 2 + est_fast(q) + (est_fast(r) if r else -1))
                else:
                    best_t = min(best_t, 1 + est_fast(b - t))
            total += best_t
        return total

    # Start from EMPTY basis [] so only truly amortizing hubs survive!
    cur_B: List[int] = []
    cur_score = eval_basis(cur_B)
    best_B, best_score = [], cur_score

    step = 0
    while time.time() - t_start < budget_s * 0.45 and hub_pool:
        step += 1
        cand_B = list(cur_B)
        move = rng.random()
        if (not cand_B or move < 0.45) and len(cand_B) < 8:
            h = rng.choice(hub_pool)
            if h not in cand_B:
                cand_B.append(h)
        elif move < 0.75 and cand_B:
            idx = rng.randrange(len(cand_B))
            cand_B[idx] = rng.choice(hub_pool)
        elif cand_B:
            cand_B.pop(rng.randrange(len(cand_B)))
        cand_B = list(dict.fromkeys(cand_B))
        sc = eval_basis(cand_B)
        if sc < cur_score or rng.random() < math.exp((cur_score - sc) / max(0.5, 4.0 * (1.0 - step / 150.0))):
            cur_B, cur_score = cand_B, sc
            if sc < best_score:
                best_B, best_score = list(cand_B), sc

    # Prune any hub in best_B that doesn't strictly pay for itself
    improved = True
    while improved and best_B:
        improved = False
        for i in range(len(best_B)):
            trial = best_B[:i] + best_B[i + 1:]
            ts = eval_basis(trial)
            if ts <= best_score:
                best_B, best_score = trial, ts
                improved = True
                break

    # Realize best_B + targets into a shared multi-recipe DAG
    defs: Dict[int, Tuple[str, int, int]] = {}
    known: Set[int] = set(starts)
    for v, (op, a, b) in bank_rec.items():
        if bank_cost[v] <= 2 and v not in known:
            defs[v] = (op, a, b); known.add(v)
    if 1 not in known and starts:
        defs[1] = ("/", starts[0], starts[0]); known.add(1)
    for e in range(1, 17):
        p2 = 1 << e
        if p2 <= limit and p2 not in known:
            defs[p2] = ("+", 1 << (e - 1), 1 << (e - 1)); known.add(p2)

    for b in best_B:
        _build_naf_into(b, limit, starts, defs, known)

    # Connect targets to known basis (greedy cheapest-first so targets help later targets!)
    rem = set(unmet) - known
    anchors = sorted(known)
    while rem:
        best_c = None
        for t in rem:
            bc = est_fast(t)
            spec = ("naf", t)
            for a in anchors:
                if a > 1 and t % a == 0:
                    q = t // a; c = est_fast(q) + 1
                    if c < bc: bc = c; spec = ("*", a, q)
                elif t > a:
                    d = t - a; c = est_fast(d) + 1
                    if c < bc: bc = c; spec = ("+", a, d)
                    if a > 16:
                        q, r = divmod(t, a)
                        if q > 1 and r > 0:
                            c2 = est_fast(q) + est_fast(r) + 2
                            if c2 < bc: bc = c2; spec = ("qr+", a, q, r)
                else:
                    d = a - t; c = est_fast(d) + 1
                    if c < bc: bc = c; spec = ("-", a, d)
            if best_c is None or bc < best_c[0]:
                best_c = (bc, t, spec)
        _, t, spec = best_c
        rem.remove(t)
        if spec[0] == "naf":
            _build_naf_into(t, limit, starts, defs, known)
        elif spec[0] in ("*", "+", "-"):
            op, a, o = spec
            oh = _build_naf_into(o, limit, starts, defs, known)
            if t not in known:
                defs[t] = (op, a, oh); known.add(t)
        else:
            _, a, q, r = spec
            qh = _build_naf_into(q, limit, starts, defs, known)
            prod = qh * a
            if prod <= limit and prod not in known:
                defs[prod] = ("*", qh, a); known.add(prod)
            rh = _build_naf_into(r, limit, starts, defs, known)
            if t not in known and prod + rh <= limit:
                defs[t] = ("+", prod, rh); known.add(t)
        anchors.append(t)

    cands: List[List[List[Any]]] = []
    p_base = compile_dag_belady(starts, targets, limit, nreg, defs)
    if p_base is not None:
        cands.append(p_base)

    # Also feed joint MITM + basis recipes into global MILP selector when small enough
    all_recs = [(v, op, a, b) for v, (op, a, b) in defs.items()] + joint_reverse_mitm_recipes(starts, targets, limit, extra_avail=best_B)
    if len(all_recs) <= 1000:
        p_milp = select_global_network_milp(starts, targets, limit, nreg, all_recs, time_limit=max(0.4, budget_s * 0.4))
        if p_milp is not None:
            cands.append(p_milp)

    if len(unmet) <= 5 and nreg <= 8:
        p_exact = compile_exact_pebble(starts, targets, limit, nreg, all_recs, max_states=12000)
        if p_exact is not None:
            cands.append(p_exact)

    valid = [p for p in cands if referee(starts, targets, limit, nreg, p)[0]]
    return min(valid, key=len) if valid else None


# ==============================================================================
# 6. Positive Controls & 64-Puzzle Stratified Benchmark
# ==============================================================================
def run_controls():
    # Control 1: {3, 5} -> {21, 35} in 4 ops
    r1 = joint_reverse_mitm_recipes((3, 5), (21, 35), 1000)
    p1 = select_global_network_milp((3, 5), (21, 35), 1000, 48, r1)
    assert p1 is not None and len(p1) == 4 and referee((3, 5), (21, 35), 1000, 48, p1)[0], f"Control 1 failed: {p1}"
    print(f"[PASS] Control 1 ({{3,5}}->{{21,35}}): {len(p1)} ops (optimum=4) -> {p1}")

    # Control 2: {4, 12} -> {16, 8, 48, 3} in 4 ops
    r2 = joint_reverse_mitm_recipes((4, 12), (16, 8, 48, 3), 1000)
    p2 = select_global_network_milp((4, 12), (16, 8, 48, 3), 1000, 48, r2)
    assert p2 is not None and len(p2) == 4 and referee((4, 12), (16, 8, 48, 3), 1000, 48, p2)[0], f"Control 2 failed: {p2}"
    print(f"[PASS] Control 2 ({{4,12}}->{{16,8,48,3}}): {len(p2)} ops (optimum=4) -> {p2}")

    # Control 3: {2, 3} -> {4, 9, 6} with 2 registers (exact pebbling finds 3-op optimum!)
    r3 = joint_reverse_mitm_recipes((2, 3), (4, 9, 6), 1000)
    p3 = compile_exact_pebble((2, 3), (4, 9, 6), 1000, 2, r3)
    assert p3 is not None and len(p3) <= 4 and referee((2, 3), (4, 9, 6), 1000, 2, p3)[0], f"Control 3 failed: {p3}"
    print(f"[PASS] Control 3 ({{2,3}}->{{4,9,6}}, 2 regs): {len(p3)} ops (<= 4) -> {p3}")


def run_bench64(puzzles_csv: Path, baseline_sub_csv: Path):
    P = {}
    with puzzles_csv.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            st = tuple(json.loads(r["starting_values"]))
            tg = tuple(json.loads(r["targets"]))
            P[r["id"]] = (st, tg, int(r["value_limit"]), int(r["registers"]), classify_family(st, tg))
    B = {}
    with baseline_sub_csv.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            B[r["id"]] = json.loads(r["program"])

    rng = random.Random(42)
    by_fam: Dict[str, List[str]] = defaultdict(list)
    for pid, (_, _, _, _, fam) in P.items():
        if fam in ("independent", "shared", "mixed", "multiplicative"):
            by_fam[fam].append(pid)
    suite: List[str] = []
    for fam in ("independent", "shared", "mixed", "multiplicative"):
        pids = sorted(by_fam[fam])
        rng.shuffle(pids)
        suite.extend(pids[:16])

    print(f"\nRunning 64-puzzle stratified benchmark ({len(suite)} puzzles)...")
    t0 = time.time()
    fam_stats = defaultdict(lambda: [0, 0, 0, 0])  # count, base_len, new_len, wins
    for idx, pid in enumerate(suite, 1):
        st, tg, lim, nreg, fam = P[pid]
        base_prog = B[pid]
        base_len = len(base_prog)
        new_prog = solve_basis_discovery(st, tg, lim, nreg, seed=42, budget_s=1.5)
        ok = new_prog is not None and referee(st, tg, lim, nreg, new_prog)[0]
        new_len = len(new_prog) if ok else base_len
        s = fam_stats[fam]
        s[0] += 1; s[1] += base_len; s[2] += new_len
        if new_len < base_len:
            s[3] += 1
        if idx % 16 == 0:
            print(f"  [{idx}/64] elapsed={time.time() - t0:.1f}s")

    tot_b = sum(v[1] for v in fam_stats.values())
    tot_n = sum(v[2] for v in fam_stats.values())
    print(f"\n{'family':15s}{'n':>4s}{'base':>9s}{'new':>9s}{'delta':>9s}{'wins':>6s}")
    for fam, (n, bl, nl, w) in sorted(fam_stats.items()):
        print(f"{fam:15s}{n:4d}{bl:9,d}{nl:9,d}{nl - bl:+9,d}{w:6d}")
    print(f"{'TOTAL':15s}{len(suite):4d}{tot_b:9,d}{tot_n:9,d}{tot_n - tot_b:+9,d}{sum(v[3] for v in fam_stats.values()):6d}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--controls", action="store_true")
    ap.add_argument("--bench64", action="store_true")
    args = ap.parse_args()
    if args.controls or not args.bench64:
        run_controls()
    if args.bench64:
        run_bench64(Path("data/puzzles.csv"), Path("results (4)/submission.csv"))
