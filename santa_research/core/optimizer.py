"""
Backward liveness analysis and dead code pruner for Santa 2026.
Removes instructions whose results never contribute to any target.
"""

from typing import List, Tuple, Set, Dict, Any
from core.vm import VM


def prune_dead_code(
    starting_values: List[int],
    targets: List[int],
    program: List[List[Any]],
    value_limit: int = 10**18,
    num_registers: int = 48
) -> List[List[Any]]:
    if not program:
        return []

    # 1. Forward simulation to record register values at each step
    regs = [0] * num_registers
    for i, sv in enumerate(starting_values):
        if i < num_registers:
            regs[i] = sv

    target_set = set(targets)
    step_records = []  # (inst, dst, val)

    for inst in program:
        op, s1, s2, d = inst
        v1 = regs[s1]
        v2 = regs[s2]
        if op == '+': res = v1 + v2
        elif op == '-': res = v1 - v2
        elif op == '*': res = v1 * v2
        elif op == '/': res = v1 // v2 if v2 != 0 and v1 % v2 == 0 else -1
        else: res = -1

        regs[d] = res
        step_records.append((inst, d, res))

    # 2. Backward reachability from unmet targets
    needed_regs: Dict[int, Set[int]] = {i: set() for i in range(len(program) + 1)}
    unmet_targets = set(target_set) - set(starting_values)
    live_indices = set()

    for step in reversed(range(len(program))):
        inst, d, val = step_records[step]
        op, s1, s2, _ = inst

        is_live = False
        if val in unmet_targets:
            is_live = True
            unmet_targets.remove(val)
        elif d in needed_regs[step + 1]:
            is_live = True

        if is_live:
            live_indices.add(step)
            needed_regs[step] = set(needed_regs[step + 1])
            needed_regs[step].discard(d)
            needed_regs[step].add(s1)
            needed_regs[step].add(s2)
        else:
            needed_regs[step] = set(needed_regs[step + 1])

    # 3. Assemble pruned program
    pruned = [program[i] for i in range(len(program)) if i in live_indices]

    # Verify pruned validity
    vm = VM(num_registers=num_registers, value_limit=value_limit)
    ok, _ = vm.validate_program(starting_values, targets, pruned)
    return pruned if ok else program
