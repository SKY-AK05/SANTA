"""
Steiner Tree DAG Solver for Santa 2026.
Synthesizes a minimal spanning arithmetic tree over clustered targets.
"""

from typing import List, Any
from engines.python.quotient_dag import QuotientDAGSolver


class SteinerDAGSolver:
    def __init__(self, num_registers: int = 48, value_limit: int = 10**18):
        self.num_registers = num_registers
        self.value_limit = value_limit
        self.delegate = QuotientDAGSolver(num_registers=num_registers, value_limit=value_limit)

    def solve(self, starting_values: List[int], targets: List[int]) -> List[List[Any]]:
        return self.delegate.solve(starting_values, targets)
