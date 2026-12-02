#!/usr/bin/env python3
"""
E0 - independent referee + generator-family gap attribution.

Usage:
    python e0_family_attribution.py puzzles.csv submission.csv
    python e0_family_attribution.py --selftest

What it does (no solver involved, seconds of CPU):
  1. Replays every program with a referee written separately from the notebook's CalculatorVM
     (operands read before the destination is written; 1 <= v <= limit; exact division; '-' needs a > b;
      targets only need to be *seen* once; <=4096 instructions; <=131072 UTF-8 bytes).
  2. Assigns each puzzle to a generator family using RULES TAKEN FROM A THIRD-PARTY REPO
     (Howdysuper/santa-2026-elf-calculator, research/generator/FINDINGS.md). Those rules are a
     hypothesis, not ground truth: validate them on practice_puzzles.csv before trusting the split.
  3. Reports instructions / unmet-target per family and the excess versus that repo's reported
     frontier rates (also third-party, as of 2026-11-25). Output tells you WHERE the gap lives.
"""
import csv, json, math, statistics, sys
from collections import defaultdict

csv.field_size_limit(1 << 24)
DECADES = (6, 9, 12, 15, 18)
# reported frontier instructions per unmet target (third-party, unverified by this script)
REF_RATE = {"independent": 6.92, "mixed": 6.11, "multiplicative": 3.42, "shared": 4.13}


def referee(starts, targets, limit, nreg, prog):
    """Return (ok, message, length). Independent re-implementation of the machine rules."""
    if not isinstance(prog, list) or len(prog) > 4096:
        return False, "length", len(prog) if isinstance(prog, list) else -1
    if len(json.dumps(prog, separators=(",", ":")).encode()) > 131072:
        return False, "bytes", len(prog)
    reg = [None] * nreg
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


def decade_of(t):
    for D in DECADES:
        if 10 ** (D - 1) <= t < 10 ** D:
            return D
    return None


def family(starts, targets):
    """Generator-family guess (rules from the third-party FINDINGS.md; validate on practice data)."""
    unmet = [t for t in dict.fromkeys(targets) if t not in starts]
    if len(unmet) <= 4 and all(t.bit_length() <= 16 for t in unmet):
        return "tiny"
    if max(starts) >= 100:
        return "independent"
    ts = sorted(unmet) or [1]
    if ts[0] > 0 and math.log2(ts[-1] / ts[0]) < 3.4:
        return "independent"
    for D in DECADES:
        inside = sum(10 ** (D - 1) <= t < 10 ** D for t in ts)
        below = sum(t < 10 ** (D - 1) for t in ts)
        if inside >= 0.38 * len(ts) and below >= 0.25 * len(ts):
            return "mixed"
    return "multiplicative" if statistics.median(ts) < 2 ** 27.5 else "shared"


def run(puzzles_path, sub_path):
    P = {}
    with open(puzzles_path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            P[r["id"]] = (json.loads(r["starting_values"]), json.loads(r["targets"]),
                          int(r["value_limit"]), int(r["registers"]))
    S = {}
    with open(sub_path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            S[r["id"]] = json.loads(r["program"])
    bad = 0
    agg = defaultdict(lambda: [0, 0, 0, []])  # puzzles, unmet targets, instr, per-target rates
    for pid, (st, tg, lim, nr) in P.items():
        ok, msg, L = referee(st, tg, lim, nr, S.get(pid, []))
        if not ok:
            bad += 1
            print(f"INVALID {pid}: {msg}")
            continue
        unmet = len(set(tg) - set(st))
        fam = family(st, tg)
        a = agg[fam]
        a[0] += 1; a[1] += unmet; a[2] += L; a[3].append(L / max(1, unmet))
    total = sum(a[2] for a in agg.values())
    print(f"\nreferee: {len(P) - bad}/{len(P)} valid | total instructions = {total:,}\n")
    print(f"{'family':15s}{'puzzles':>8s}{'targets':>9s}{'instr':>9s}{'i/target':>9s}{'p90':>7s}{'ref':>6s}{'excess':>9s}")
    for fam, (n, tg, ins, rates) in sorted(agg.items(), key=lambda kv: -kv[1][2]):
        ref = REF_RATE.get(fam)
        p90 = sorted(rates)[int(0.9 * (len(rates) - 1))]
        exc = f"{ins - ref * tg:+,.0f}" if ref else "-"
        print(f"{fam:15s}{n:8d}{tg:9d}{ins:9,d}{ins / max(1, tg):9.2f}{p90:7.2f}{(ref or 0):6.2f}{exc:>9s}")
    print("\nexcess = your instructions minus (reference rate x your unmet targets). "
          "Largest positive excess = where to build first.")


def selftest():
    R = referee
    assert R([3], [6, 9], 100, 4, [["+", 0, 0, 1], ["+", 1, 0, 2]])[:3:2] == (True, 2)
    assert R([3], [4], 100, 4, [["/", 0, 0, 1], ["+", 1, 1, 2], ["+", 2, 2, 2]])[0]           # 3/3=1, 2, 4
    assert not R([3], [5], 100, 4, [["+", 0, 0, 1]])[0]                                      # target never seen
    assert not R([3], [5], 100, 4, [["+", 1, 0, 2]])[0]                                      # undefined source
    assert not R([4], [2], 100, 4, [["-", 0, 0, 1]])[0]                                      # 4-4 = 0 not allowed
    assert not R([7, 2], [3], 100, 4, [["/", 0, 1, 2]])[0]                                   # inexact division
    assert not R([60], [120], 100, 4, [["+", 0, 0, 1]])[0]                                   # above value_limit
    assert R([3, 5], [8, 16], 100, 4, [["+", 0, 1, 0], ["+", 0, 0, 1]])[0]                   # read-before-write, overwrite ok
    assert family([5, 9], [3, 5, 7]) == "tiny"
    assert family([500, 900], list(range(10 ** 17, 10 ** 17 + 30 * 10 ** 15, 10 ** 15))) == "independent"
    print("selftest passed")


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "--selftest":
        selftest()
    elif len(sys.argv) == 3:
        run(sys.argv[1], sys.argv[2])
    else:
        print(__doc__)
