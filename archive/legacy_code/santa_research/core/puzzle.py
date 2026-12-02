"""
Dataset loader and puzzle dataclass for Santa 2026.
Parses CSV containing starting values, targets, value limit, and family.
"""

import ast
import pandas as pd
from dataclasses import dataclass
from typing import List, Dict, Optional


@dataclass
class Puzzle:
    id: str
    starting_values: List[int]
    targets: List[int]
    value_limit: int
    registers: int
    family: Optional[str] = None
    lower_bound: Optional[int] = None


def load_puzzles(csv_path: str) -> Dict[str, Puzzle]:
    df = pd.read_csv(csv_path)
    puzzles = {}

    for _, row in df.iterrows():
        pid = str(row['id']) if 'id' in row else str(row.name)

        sv_raw = row['starting_values']
        starting_values = ast.literal_eval(sv_raw) if isinstance(sv_raw, str) else list(sv_raw)

        tg_raw = row['targets'] if 'targets' in row else row['target_values']
        targets = ast.literal_eval(tg_raw) if isinstance(tg_raw, str) else list(tg_raw)

        val_limit = int(row.get('value_limit', 10**18))
        registers = int(row.get('registers', 48))
        family = str(row['family']) if 'family' in row and pd.notna(row['family']) else None

        lb = None
        for col in ['lower_bound', 'best_known', 'optimal_bound']:
            if col in row and pd.notna(row[col]):
                lb = int(row[col])
                break

        puzzles[pid] = Puzzle(
            id=pid,
            starting_values=starting_values,
            targets=targets,
            value_limit=val_limit,
            registers=registers,
            family=family,
            lower_bound=lb
        )

    return puzzles
