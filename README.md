# SANTA

Santa 2026 arithmetic puzzle solver and research workspace.

## Directory Structure

- `run_all_phases.py` — Unified end-to-end solver pipeline (Phases 0–9) reading from `data/puzzles.csv`.
- `santa_research/` — Multi-language research system (`core/`, `engines/`, `output/`, `state/`, `run_research.py`).
- `data/` — Raw datasets (`puzzles.csv`, `practice_puzzles.csv`, `sample_submission.csv`).
- `submissions/` — Generated submission CSVs across pipeline phases.
- `docs/` — Research reports, forensic analyses, and phase documentation.

## Quick Start

```bash
python run_all_phases.py --limit 10
python santa_research/run_research.py --data data/puzzles.csv
```
