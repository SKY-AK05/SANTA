#!/usr/bin/env python3
"""
Autonomous Multi-Language Puzzle Optimization Research System for Santa 2026.
Non-time-based, opportunity-driven, convergence-oriented research engine.
Runs natively across CPU cores using Python orchestrator, Rust accelerator, and Julia solver.
Supports 100% fresh from-scratch runs (--fresh) with zero emoji, clean structured ASCII logging.
"""

import os
import sys
import time
import argparse
from multiprocessing import Pool, cpu_count
from collections import Counter
from typing import Dict, List, Any, Tuple, Optional

# Ensure project root and santa_research are on sys.path
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
PARENT_ROOT = os.path.dirname(PROJECT_ROOT)
for p in [PROJECT_ROOT, PARENT_ROOT]:
    if p not in sys.path:
        sys.path.insert(0, p)

from core.puzzle import load_puzzles, Puzzle
from core.vm import VM
from core.champion_store import ChampionStore
from core.optimizer import prune_dead_code
from core.scheduler import OpportunityScheduler, PuzzleState
from core.autopsy import batch_autopsy, PuzzleAutopsy
from core.hypothesis import HypothesisLab
from core.reduction_lab import ReductionLab
from core.diversity import DiversityMonitor
from core.discovery_memory import DiscoveryMemory
from engines.python.joint_optimizer import JointOptimizerSolver
from engines.python.power_bank import SafePowerBankSolver
from engines.python.advanced_solver import AdvancedPowerBankSolver
from engines.python.steiner_dag import SteinerDAGSolver
from engines.python.gcd_factor_tree import GCDFactorTreeSolver
from engines.python.quotient_dag import QuotientDAGSolver
from engines.python.factorization_solver import FactorizationSolver
from engines.julia.julia_solver import JuliaSolver


def solve_with_engine(puzzle: Puzzle, engine_name: str) -> Optional[List[List[Any]]]:
    s = puzzle.starting_values
    t = puzzle.targets
    lim = puzzle.value_limit
    regs = puzzle.registers

    def _try_engine(eng: str) -> Optional[List[List[Any]]]:
        try:
            if eng == "JointOptimizer":
                return JointOptimizerSolver(num_registers=regs, value_limit=lim).solve(s, t)
            elif eng in ("AdvancedPowerBank", "AdaptivePowerBank"):
                return AdvancedPowerBankSolver(num_registers=regs, value_limit=lim).solve_multi_start(s, t)
            elif eng == "QuotientDAG":
                return QuotientDAGSolver(num_registers=regs, value_limit=lim).solve(s, t)
            elif eng == "GCDFactorTree":
                return GCDFactorTreeSolver(num_registers=regs, value_limit=lim).solve(s, t)
            elif eng == "SteinerDAG":
                return SteinerDAGSolver(num_registers=regs, value_limit=lim).solve(s, t)
            elif eng == "Factorization":
                return FactorizationSolver(num_registers=regs, value_limit=lim).solve(s, t)
            elif eng == "JuliaMath":
                return JuliaSolver(num_registers=regs, value_limit=lim).solve(s, t)
            elif eng == "SafePowerBank":
                return SafePowerBankSolver(num_registers=regs, value_limit=lim).solve(s, t)
        except Exception:
            return None
        return None

    def _verify_and_reduce(raw_prog: Optional[List[List[Any]]]) -> Optional[List[List[Any]]]:
        if not raw_prog:
            return None
        try:
            pruned = prune_dead_code(s, t, raw_prog, value_limit=lim, num_registers=regs)
            reduction_lab = ReductionLab(num_registers=regs, value_limit=lim)
            reduced = reduction_lab.reduce(s, t, pruned)
            candidate = reduced if (reduced and len(reduced) < len(pruned)) else pruned
            vm = VM(num_registers=regs, value_limit=lim)
            ok, _ = vm.validate_program(s, t, candidate)
            if ok:
                return candidate
        except Exception:
            return None
        return None

    prog = _verify_and_reduce(_try_engine(engine_name))
    if prog:
        return prog

    if engine_name != "AdaptivePowerBank":
        prog = _verify_and_reduce(_try_engine("AdaptivePowerBank"))
        if prog:
            return prog

    return None


def worker_task(args: Tuple[Puzzle, str]) -> Tuple[str, str, Optional[List[List[Any]]], Optional[int]]:
    puzzle, engine_name = args
    prog = solve_with_engine(puzzle, engine_name)
    score = len(prog) if prog else None
    return puzzle.id, engine_name, prog, score


def render_progress_bar(current: int, total: int, width: int = 36) -> str:
    fraction = current / total if total > 0 else 1.0
    filled = int(fraction * width)
    bar = "=" * filled + (">" if filled < width else "")
    return f"[{bar:<{width}}] {fraction * 100.0:5.1f}%"


def main():
    parser = argparse.ArgumentParser(description="Santa 2026 Autonomous Research Engine")
    parser.add_argument("--data", default=os.path.join(PARENT_ROOT, "data", "puzzles.csv"), help="Path to puzzle CSV dataset (default: data/puzzles.csv)")
    parser.add_argument("--workers", type=int, default=10, help="Number of CPU worker threads")
    parser.add_argument("--max_sweeps", type=int, default=5, help="Number of adaptive sweeps over active puzzles")
    parser.add_argument("--fresh", action="store_true", help="Start fresh from scratch, ignoring previous checkpoints")
    args = parser.parse_args()

    data_path = os.path.abspath(args.data)
    dataset_name = os.path.basename(data_path)

    print("+-----------------------------------------------------------------------------+")
    print("|  SANTA 2026 : AUTONOMOUS ARITHMETIC RESEARCH SYSTEM                         |")
    print(f"|  Dataset : {dataset_name:<20} Workers : {args.workers:<3}  Mode : Adaptive Convergence    |")
    if args.fresh:
        print("|  Execution Mode : 100% FRESH FROM-SCRATCH RUN (No prior checkpoints borrowed)|")
    print("+-----------------------------------------------------------------------------+")

    # 1. Load Puzzles
    puzzles = load_puzzles(data_path)
    total_puzzles = len(puzzles)
    print(f"\n[INIT] Loaded {total_puzzles} puzzles from {dataset_name}")

    lower_bounds = {pid: p.lower_bound for pid, p in puzzles.items() if p.lower_bound is not None}
    total_floor = sum(lower_bounds.values()) if lower_bounds else None
    if total_floor:
        print(f"[INIT] Theoretical Lower Bound Floor : {total_floor:,} instructions across {len(lower_bounds)} puzzles")

    # 2. Champion Store & Discovery Memory
    store_file = os.path.join(PROJECT_ROOT, "state", f"champions_{os.path.splitext(dataset_name)[0]}.json")
    if args.fresh and os.path.exists(store_file):
        os.remove(store_file)
        print(f"[INIT] Fresh run requested: Wiped previous champion checkpoint ({os.path.basename(store_file)})")

    champ_store = ChampionStore(store_file)
    discovery_memory = DiscoveryMemory(fresh=args.fresh)

    # 3. Solver Arms
    engines = ["JointOptimizer", "AdaptivePowerBank", "QuotientDAG", "GCDFactorTree", "Factorization"]
    julia_test = JuliaSolver()
    if julia_test.solve([3, 5], [8]):
        engines.append("JuliaMath")
        print("[INIT] Julia Engine : ACTIVE (Linked)")
    else:
        print("[INIT] Julia Engine : STANDBY (Python & Native Rust acceleration active)")

    print(f"[INIT] Active Solver Arms ({len(engines)}) : {', '.join(engines)}")

    # 4. Phase 0 — Puzzle Autopsy & Structural Profiling
    print("\n+-----------------------------------------------------------------------------+")
    print("|  PHASE 0 : Puzzle Autopsy & Structural Profiling                            |")
    print("+-----------------------------------------------------------------------------+")
    t_auto_0 = time.time()
    autopsies = batch_autopsy(puzzles)
    t_auto = time.time() - t_auto_0
    archetype_counts = Counter(a.archetype for a in autopsies.values())
    print(f"[AUTOPSY] Completed structural profiling in {t_auto:.2f}s across {total_puzzles} puzzles:")
    for arch, cnt in sorted(archetype_counts.items(), key=lambda x: -x[1]):
        pct = (cnt / total_puzzles) * 100.0
        print(f"  - {arch:<24} : {cnt:>4} puzzles ({pct:5.1f}%)")

    # 5. Phase 1 — Hypothesis Lab & Baseline Coverage
    print("\n+-----------------------------------------------------------------------------+")
    print("|  PHASE 1 : Hypothesis Lab & Baseline Coverage Generation                    |")
    print("+-----------------------------------------------------------------------------+")
    hypothesis_lab = HypothesisLab()
    diversity_monitor = DiversityMonitor(list(puzzles.keys()), engines)
    scheduler = OpportunityScheduler(list(puzzles.keys()), engines, lower_bounds=lower_bounds)

    unsolved = [pid for pid in puzzles if champ_store.get_score(pid) is None]
    if unsolved:
        print(f"[PHASE 1] Generating fresh valid baseline across {len(unsolved)} puzzles...")
        sweep_tasks = []
        for pid in unsolved:
            hyps = hypothesis_lab.formulate_hypotheses(autopsies[pid])
            primary_eng = hyps[0].primary_engine if hyps else "AdaptivePowerBank"
            if primary_eng not in engines:
                primary_eng = "AdaptivePowerBank"
            sweep_tasks.append((puzzles[pid], primary_eng))

        t0 = time.time()
        completed = 0
        with Pool(processes=args.workers) as pool:
            for pid, eng, prog, score in pool.imap_unordered(worker_task, sweep_tasks, chunksize=4):
                completed += 1
                if prog and score:
                    champ_store.offer(pid, prog, eng)
                    scheduler.update_champion(pid, score)
                    diversity_monitor.record_attempt(pid, eng, improved=True)

                if completed % 50 == 0 or completed == len(unsolved):
                    bar = render_progress_bar(completed, len(unsolved))
                    print(f"  Progress : {bar} ({completed}/{len(unsolved)})", flush=True)

    for pid in puzzles:
        sc = champ_store.get_score(pid)
        if sc is not None:
            scheduler.update_champion(pid, sc)

    initial_total = champ_store.total_score()
    print(f"[PHASE 1] Initial Champion Total : {initial_total:,} instructions")
    if total_floor:
        print(f"[PHASE 1] Baseline Optimality Gap : +{initial_total - total_floor:,} instructions above theoretical floor")

    # 6. Phase 2 — Opportunity-Driven Research Sweeps
    print("\n+-----------------------------------------------------------------------------+")
    print("|  PHASE 2 : Opportunity-Driven Optimization Sweeps (Zero Time-Budget)        |")
    print("+-----------------------------------------------------------------------------+")

    sweep = 0
    total_crushed = 0

    while sweep < args.max_sweeps:
        sweep += 1
        batch = scheduler.get_prioritized_batch(batch_size=total_puzzles)
        if not batch:
            print("\n[CONVERGENCE] All puzzles have achieved local convergence across all engines.")
            break

        adjusted_batch = []
        for pid, eng in batch:
            forced = diversity_monitor.get_forced_engine(pid)
            chosen_eng = forced if (forced and forced in engines) else eng
            adjusted_batch.append((puzzles[pid], chosen_eng))

        print(f"\n[SWEEP {sweep}/{args.max_sweeps}] Prioritized Batch Size : {len(adjusted_batch)} tasks")

        sweep_improved = 0
        sweep_saved = 0
        processed = 0

        with Pool(processes=args.workers) as pool:
            for pid, eng, prog, score in pool.imap_unordered(worker_task, adjusted_batch, chunksize=4):
                processed += 1
                curr_score = champ_store.get_score(pid)
                if prog and score and curr_score:
                    saved = curr_score - score
                    if saved > 0:
                        champ_store.offer(pid, prog, eng)
                        scheduler.record_experiment(pid, eng, saved=saved, valid=True)
                        diversity_monitor.record_attempt(pid, eng, improved=True)
                        sweep_saved += saved
                        sweep_improved += 1
                        pct = (saved / curr_score) * 100.0
                        print(f"  [IMPROVED] {pid:<14} : {curr_score:>4} -> {score:>4}  (Saved -{saved:>2} | -{pct:4.1f}% | {eng})")
                    else:
                        scheduler.record_experiment(pid, eng, saved=0, valid=True)
                        diversity_monitor.record_attempt(pid, eng, improved=False)
                else:
                    scheduler.record_experiment(pid, eng, saved=0, valid=False)
                    diversity_monitor.record_attempt(pid, eng, improved=False)

                if processed % 50 == 0 or processed == len(adjusted_batch):
                    bar = render_progress_bar(processed, len(adjusted_batch))
                    status = scheduler.status_summary()
                    conv = status["converged"]
                    print(f"  Batch Progress : {bar} | Active: {total_puzzles - conv} | Converged: {conv}", flush=True)

        total_crushed += sweep_saved
        curr_total = champ_store.total_score()
        print(f"\n[SWEEP {sweep} SUMMARY]")
        print(f"  Puzzles Improved      : {sweep_improved}")
        print(f"  Instructions Saved    : -{sweep_saved:,}")
        print(f"  Current Champion Total: {curr_total:,} instructions (Cumulative Crushed: -{total_crushed:,})")
        if total_floor:
            gap = curr_total - total_floor
            print(f"  Remaining Floor Gap   : +{gap:,} instructions")

    # 7. Final Global Program Audit & Export
    out_csv = os.path.join(PROJECT_ROOT, "output", f"submission_{os.path.splitext(dataset_name)[0]}.csv")
    champ_store.export_csv(out_csv)

    print("\n+-----------------------------------------------------------------------------+")
    print("|  RESEARCH RUN COMPLETE                                                      |")
    print("+-----------------------------------------------------------------------------+")
    print(f"  Final Total Instructions : {champ_store.total_score():,}")
    print(f"  Total Instructions Saved : -{total_crushed:,}")
    print(f"  Saved Submission File    : {out_csv}")
    print("+-----------------------------------------------------------------------------+\n")


if __name__ == "__main__":
    main()
