#!/usr/bin/env python3
"""
Window Restrict-and-Relax (LNS) + STOKE-style Slice Superoptimization.

Operates directly on compiled 48-register straight-line programs:
  1. Slides windows [k, k+W] over a valid program.
  2. Extracts exact live-in registers, live-out register requirements, and
     history-hit slice_targets (targets first seen inside [k, k+W]).
  3. Searches for a strictly shorter (<= W-1) valid instruction slice using
     exact 0/1/2-op MITM + STOKE-guided MCMC/beam over register instructions.
  4. Verifies every replacement end-to-end with the independent referee().

Usage:
    python experiments/window_stoke_lns.py
"""
import csv
import json
import math
import random
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

csv.field_size_limit(1 << 24)
DECADES = (6, 9, 12, 15, 18)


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
        if op == "+": v = a + b
        elif op == "-": v = a - b
        elif op == "*": v = a * b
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


def _exec_step(op: str, a: int, b: int, limit: int) -> Optional[int]:
    if op == "+": v = a + b
    elif op == "-": v = a - b
    elif op == "*": v = a * b
    else:
        if b == 0 or a % b != 0: return None
        v = a // b
    return v if 1 <= v <= limit else None


def extract_slice_spec(starts: Tuple[int, ...], targets: Tuple[int, ...], limit: int, nreg: int,
                       prog: List[List[Any]], k: int, w: int):
    """Return (reg_in, live_out_dict, slice_targets_set) for window [k, k+w)."""
    reg: List[Optional[int]] = [None] * nreg
    for idx, s in enumerate(starts):
        reg[idx] = s
    seen_before: Set[int] = set(starts)
    for op, i, j, d in prog[:k]:
        v = _exec_step(op, reg[i], reg[j], limit)
        reg[d] = v
        seen_before.add(v)
    reg_in = list(reg)

    seen_in_slice: Set[int] = set()
    for op, i, j, d in prog[k:k + w]:
        v = _exec_step(op, reg[i], reg[j], limit)
        reg[d] = v
        seen_in_slice.add(v)
    reg_after = list(reg)

    # Which registers are read-before-write in prog[k+w:]?
    written_after: Set[int] = set()
    live_out_regs: Set[int] = set()
    for _, i, j, d in prog[k + w:]:
        if i not in written_after:
            live_out_regs.add(i)
        if j not in written_after:
            live_out_regs.add(j)
        written_after.add(d)

    live_out = {r: reg_after[r] for r in live_out_regs if reg_after[r] is not None}
    # Only include live_out registers that actually changed or need to hold their value
    tset = set(targets)
    slice_targets = {v for v in seen_in_slice if v in tset and v not in seen_before}
    return reg_in, live_out, slice_targets


def compress_slice_exact_and_stoke(reg_in: List[Optional[int]], live_out: Dict[int, int], slice_targets: Set[int],
                                   limit: int, nreg: int, w: int, rng: random.Random) -> Optional[List[List[Any]]]:
    """Try to replace a w-op window with <= w-1 ops."""
    # Check 0-op collapse (dead slice: all live_out already match reg_in, no new slice_targets)
    if not slice_targets and all(reg_in[r] == val for r, val in live_out.items()):
        return []

    # Registers that MUST hold live_out values at the end vs scratch registers
    # A live_out register r whose reg_in[r] != live_out[r] must be written with live_out[r].
    # A live_out register r whose reg_in[r] == live_out[r] must NOT be overwritten (unless restored).
    must_produce_regs = {r: val for r, val in live_out.items() if reg_in[r] != val}
    keep_regs = {r for r, val in live_out.items() if reg_in[r] == val}
    needed_vals = set(must_produce_regs.values()) | set(slice_targets)

    # Free/scratch registers we can freely overwrite
    scratch_regs = [r for r in range(nreg) if r not in live_out]
    if not scratch_regs and not must_produce_regs:
        return None
    # If all needed_vals == 1..2 and we can do it in <= min(3, w-1) ops
    max_ops = w - 1
    if max_ops <= 0:
        return None

    # Active defined registers in reg_in
    val_to_regs: Dict[int, List[int]] = defaultdict(list)
    for r, v in enumerate(reg_in):
        if v is not None:
            val_to_regs[v].append(r)

    # 1-op check: can 1 instruction satisfy all must_produce_regs & slice_targets?
    if len(must_produce_regs) <= 1 and len(needed_vals) == 1:
        tgt_val = next(iter(needed_vals))
        dst = next(iter(must_produce_regs.keys())) if must_produce_regs else (scratch_regs[0] if scratch_regs else 0)
        if dst not in keep_regs:
            for a, ra_list in val_to_regs.items():
                ra = ra_list[0]
                if tgt_val > a and (tgt_val - a) in val_to_regs:
                    return [["+", ra, val_to_regs[tgt_val - a][0], dst]]
                if a > tgt_val and (a - tgt_val) in val_to_regs:
                    return [["-", ra, val_to_regs[a - tgt_val][0], dst]]
                if a > 0 and tgt_val % a == 0 and (tgt_val // a) in val_to_regs:
                    return [["*", ra, val_to_regs[tgt_val // a][0], dst]]
                if tgt_val > 0 and a % tgt_val == 0 and (a // tgt_val) in val_to_regs:
                    return [["/", ra, val_to_regs[a // tgt_val][0], dst]]

    # 2-op exact MITM when max_ops >= 2 and len(needed_vals) <= 2
    if max_ops >= 2 and len(needed_vals) <= 2 and (scratch_regs or must_produce_regs):
        # Generate useful 1-op intermediates from defined registers (capped for speed)
        active_vals = sorted(val_to_regs.keys())[:36]
        one_step: Dict[int, Tuple[str, int, int]] = {}
        for i, a in enumerate(active_vals):
            ra = val_to_regs[a][0]
            for b in active_vals[:i + 1]:
                rb = val_to_regs[b][0]
                for op, x, y, v in (("+", ra, rb, a + b), ("*", ra, rb, a * b), ("-", ra, rb, a - b), ("-", rb, ra, b - a)):
                    if 1 <= v <= limit and v not in val_to_regs and v not in one_step:
                        one_step[v] = (op, x, y)
                if b > 0 and a % b == 0 and (a // b) not in val_to_regs and (a // b) not in one_step:
                    one_step[a // b] = ("/", ra, rb)
                if a > 0 and b % a == 0 and (b // a) not in val_to_regs and (b // a) not in one_step:
                    one_step[b // a] = ("/", rb, ra)

        if len(needed_vals) == 1:
            tgt_val = next(iter(needed_vals))
            dst = next(iter(must_produce_regs.keys())) if must_produce_regs else scratch_regs[0]
            if dst not in keep_regs:
                # 1-op from one_step + existing reg_in
                tmp_r = scratch_regs[0] if scratch_regs and scratch_regs[0] != dst else (scratch_regs[1] if len(scratch_regs) > 1 else dst)
                if tmp_r not in keep_regs:
                    for a, ra_list in val_to_regs.items():
                        ra = ra_list[0]
                        if tgt_val > a and (tgt_val - a) in one_step:
                            op1, x1, y1 = one_step[tgt_val - a]
                            return [[op1, x1, y1, tmp_r], ["+", tmp_r, ra, dst]]
                        if a > tgt_val and (a - tgt_val) in one_step:
                            op1, x1, y1 = one_step[a - tgt_val]
                            return [[op1, x1, y1, tmp_r], ["-", ra, tmp_r, dst]]
                        if a > 1 and tgt_val % a == 0 and (tgt_val // a) in one_step:
                            op1, x1, y1 = one_step[tgt_val // a]
                            return [[op1, x1, y1, tmp_r], ["*", tmp_r, ra, dst]]
                        if tgt_val > 0 and a > tgt_val and a % tgt_val == 0 and (a // tgt_val) in one_step:
                            op1, x1, y1 = one_step[a // tgt_val]
                            return [[op1, x1, y1, tmp_r], ["/", ra, tmp_r, dst]]

    # STOKE-inspired short MCMC over candidate instruction slice of length L_try = max_ops
    if max_ops >= 3 and len(needed_vals) <= 3 and len(scratch_regs) >= 1:
        def_regs = [r for r, v in enumerate(reg_in) if v is not None]
        writable = [r for r in range(nreg) if r not in keep_regs]
        if not def_regs or not writable:
            return None

        def eval_slice(seq: List[List[Any]]) -> Tuple[float, int]:
            reg = list(reg_in)
            seen_s: Set[int] = set()
            pen = 0.0
            for op, i, j, d in seq:
                a, b = reg[i], reg[j]
                if a is None or b is None:
                    pen += 50.0; continue
                nv = _exec_step(op, a, b, limit)
                if nv is None:
                    pen += 20.0; continue
                reg[d] = nv
                seen_s.add(nv)
            miss_t = sum(1 for t in slice_targets if t not in seen_s)
            miss_out = sum(1 for r, val in live_out.items() if reg[r] != val)
            if miss_t == 0 and miss_out == 0 and pen == 0.0:
                return 0.0, 0
            # Smooth log-distance heuristic
            all_vals = list(seen_s) + [v for v in reg if v is not None]
            dist = 0.0
            for tv in (set(slice_targets) - seen_s) | {val for r, val in live_out.items() if reg[r] != val}:
                dist += min((math.log2(1 + abs(tv - av)) for av in all_vals), default=60.0)
            return pen + 10.0 * (miss_t + miss_out) + dist, miss_t + miss_out

        # Seed with random valid instructions
        L_try = max_ops
        cur_seq: List[List[Any]] = []
        for _ in range(L_try):
            cur_seq.append([rng.choice(["+", "-", "*", "/"]), rng.choice(def_regs), rng.choice(def_regs), rng.choice(writable)])
        cur_cost, cur_miss = eval_slice(cur_seq)
        if cur_cost == 0.0:
            return cur_seq
        for step in range(80):
            cand_seq = [list(ins) for ins in cur_seq]
            idx = rng.randrange(L_try)
            m = rng.random()
            if m < 0.35:
                cand_seq[idx][0] = rng.choice(["+", "-", "*", "/"])
            elif m < 0.7:
                cand_seq[idx][1] = rng.choice(def_regs + writable[:4])
            elif m < 0.9:
                cand_seq[idx][2] = rng.choice(def_regs + writable[:4])
            else:
                cand_seq[idx][3] = rng.choice(writable)
            cc, cm = eval_slice(cand_seq)
            if cc == 0.0:
                return cand_seq
            if cc < cur_cost or rng.random() < math.exp((cur_cost - cc) / max(0.2, 2.5 * (1.0 - step / 80.0))):
                cur_seq, cur_cost, cur_miss = cand_seq, cc, cm
    return None


def optimize_program_window_stoke(starts: Tuple[int, ...], targets: Tuple[int, ...], limit: int, nreg: int,
                                  init_prog: List[List[Any]], time_limit: float = 1.5, seed: int = 42) -> List[List[Any]]:
    t_end = time.time() + time_limit
    rng = random.Random(seed)
    best = [list(x) for x in init_prog]
    changed = True
    while changed and time.time() < t_end:
        changed = False
        for w in (3, 4, 5, 6, 8):
            k = 0
            while k + w <= len(best) and time.time() < t_end:
                reg_in, live_out, slice_targets = extract_slice_spec(starts, targets, limit, nreg, best, k, w)
                rep = compress_slice_exact_and_stoke(reg_in, live_out, slice_targets, limit, nreg, w, rng)
                if rep is not None and len(rep) < w:
                    trial = best[:k] + rep + best[k + w:]
                    ok, _, _ = referee(starts, targets, limit, nreg, trial)
                    if ok:
                        best = trial
                        changed = True
                        continue
                k += 1
    return best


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

    print(f"Running Window Restrict-and-Relax + STOKE on 64-puzzle stratified suite...")
    t0 = time.time()
    fam_stats = defaultdict(lambda: [0, 0, 0, 0])  # n, base, new, wins
    for idx, pid in enumerate(suite, 1):
        st, tg, lim, nreg, fam = P[pid]
        base_prog = B[pid]
        new_prog = optimize_program_window_stoke(st, tg, lim, nreg, base_prog, time_limit=1.2, seed=42)
        assert referee(st, tg, lim, nreg, new_prog)[0]
        s = fam_stats[fam]
        s[0] += 1; s[1] += len(base_prog); s[2] += len(new_prog)
        if len(new_prog) < len(base_prog):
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
    run_bench64(Path("data/puzzles.csv"), Path("results (4)/submission.csv"))
