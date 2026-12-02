"""
Thread-safe, Windows-safe atomic champion storage for Santa 2026.
Maintains best-known valid programs across research iterations.
"""

import os
import json
import time
import pandas as pd
from typing import Dict, List, Optional, Any


class ChampionStore:
    def __init__(self, filepath: str):
        self.filepath = filepath
        self.champions: Dict[str, Dict[str, Any]] = {}
        self.load()

    def load(self):
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, 'r', encoding='utf-8') as f:
                    self.champions = json.load(f)
            except Exception:
                self.champions = {}

    def save(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.filepath)), exist_ok=True)
        # Windows-safe atomic replace with exponential retry
        tmp_file = f"{self.filepath}.tmp_{os.getpid()}_{time.time()}"
        with open(tmp_file, 'w', encoding='utf-8') as f:
            json.dump(self.champions, f, indent=2)

        for attempt in range(10):
            try:
                os.replace(tmp_file, self.filepath)
                return
            except PermissionError:
                time.sleep(0.02 * (1.5 ** attempt))
            except Exception:
                break
        try:
            with open(self.filepath, 'w', encoding='utf-8') as f:
                json.dump(self.champions, f, indent=2)
            if os.path.exists(tmp_file):
                os.remove(tmp_file)
        except Exception:
            pass

    def offer(self, puzzle_id: str, program: List[List[Any]], solver_name: str) -> bool:
        new_len = len(program)
        curr = self.champions.get(puzzle_id)
        if curr is None or new_len < curr['length']:
            self.champions[puzzle_id] = {
                'length': new_len,
                'solver': solver_name,
                'program': program
            }
            self.save()
            return True
        return False

    def get_score(self, puzzle_id: str) -> Optional[int]:
        champ = self.champions.get(puzzle_id)
        return champ['length'] if champ else None

    def get_program(self, puzzle_id: str) -> Optional[List[List[Any]]]:
        champ = self.champions.get(puzzle_id)
        return champ['program'] if champ else None

    def total_score(self) -> int:
        return sum(c['length'] for c in self.champions.values())

    def export_csv(self, out_csv: str):
        os.makedirs(os.path.dirname(os.path.abspath(out_csv)), exist_ok=True)
        rows = []
        for pid in sorted(self.champions.keys()):
            prog = self.champions[pid]['program']
            prog_str = str(prog).replace(" ", "")
            rows.append({"id": pid, "program": prog_str})
        pd.DataFrame(rows).to_csv(out_csv, index=False)
