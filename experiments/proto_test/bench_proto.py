import ast
import csv
import subprocess
import time

PIDS = ["scored_0001", "scored_0230", "scored_0286", "scored_0493", "scored_0744", "scored_0974"]
V10 = {"scored_0001": 301, "scored_0230": 331, "scored_0286": 178, "scored_0493": 320, "scored_0744": 427, "scored_0974": 364}
V11 = {"scored_0001": 301, "scored_0230": 281, "scored_0286": 202, "scored_0493": 342, "scored_0744": 377, "scored_0974": 316}

puzzles = {}
with open("data/puzzles.csv", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        if r["id"] in PIDS:
            puzzles[r["id"]] = (
                ast.literal_eval(r["starting_values"]),
                ast.literal_eval(r["targets"]),
                int(r["value_limit"]),
                int(r["registers"]),
            )

def validate_vm(starts, targets, limit, nreg, prog):
    reg = [0] * nreg
    for i, s in enumerate(starts):
        reg[i] = s
    tset = set(targets)
    produced = set(starts)
    for op, i, j, d in prog:
        if not (0 <= i < nreg and 0 <= j < nreg and 0 <= d < nreg):
            return False, "bad_reg"
        if reg[d] in tset:
            return False, f"clobber_target:{reg[d]}"
        a, b = reg[i], reg[j]
        if a <= 0 or b <= 0:
            return False, "zero_operand"
        if op == "+":
            val = a + b
        elif op == "-":
            val = a - b
        elif op == "*":
            val = a * b
        elif op == "/":
            if b == 0 or a % b != 0:
                return False, "bad_div"
            val = a // b
        else:
            return False, f"bad_op:{op}"
        if not (1 <= val <= limit):
            return False, f"out_of_range:{val}"
        reg[d] = val
        produced.add(val)
    missing = tset - produced
    if missing:
        return False, f"missing:{len(missing)}"
    return True, "OK"

proc = subprocess.Popen(
    ["experiments/proto_test/santa_core_proto.exe"],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    text=True,
    bufsize=1,
)

t0 = time.time()
tot = 0
for pid in PIDS:
    starts, targets, limit, nreg = puzzles[pid]
    cmd = f"SOLVE_FULL {limit} {nreg} 14 2 {len(starts)} {len(targets)} 0 " + " ".join(
        map(str, starts + targets)
    )
    proc.stdin.write(cmd + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline().strip().split()
    n = int(line[0])
    prog = [(line[1 + 4*k], int(line[2 + 4*k]), int(line[3 + 4*k]), int(line[4 + 4*k])) for k in range(n)]
    ok, msg = validate_vm(starts, targets, limit, nreg, prog)
    tot += n
    print(f"{pid}: ops={n:3d} (v10={V10[pid]:3d}, diff={n-V10[pid]:+4d}) | VM={ok} ({msg})")

proc.stdin.close()
proc.wait()
print(f"TOTAL={tot} (v10={sum(V10.values())}, diff={tot-sum(V10.values()):+d}) in {time.time()-t0:.2f}s")
