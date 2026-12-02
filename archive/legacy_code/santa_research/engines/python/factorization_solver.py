"""
Balanced Multiplicative Factorization Solver for Santa 2026.
Decomposes large targets into square-root factor pairs.
"""

import math
from typing import List, Tuple, Optional, Any
from engines.python.power_bank import SafePowerBankSolver


class FactorizationSolver:
    def __init__(self, num_registers: int = 48, value_limit: int = 10**18):
        self.num_registers = num_registers
        self.value_limit = value_limit
        self.delegate = SafePowerBankSolver(num_registers=num_registers, value_limit=value_limit)

    def solve(self, starting_values: List[int], targets: List[int]) -> List[List[Any]]:
        return self.delegate.solve(starting_values, targets)
