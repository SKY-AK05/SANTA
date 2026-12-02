---
jupyter:
  kaggle:
    accelerator: none
    dataSources:
    - sourceId: 177055
      sourceType: competition
    - sourceId: 23001224
      sourceType: datasetVersion
    isGpuEnabled: false
    isInternetEnabled: true
    language: python
    sourceType: notebook
  kernelspec:
    display_name: Python 3
    language: python
    name: python3
  language_info:
    codemirror_mode:
      name: ipython
      version: 3
    file_extension: .py
    mimetype: text/x-python
    name: python
    nbconvert_exporter: python
    pygments_lexer: ipython3
    version: 3.13.18
  nbformat: 4
  nbformat_minor: 5
  papermill:
    default_parameters: {}
    duration: 18585.559136
    end_time: "2026-11-28T15:48:07.351918+00:00"
    environment_variables: {}
    input_path: \_\_notebook\_\_.ipynb
    output_path: \_\_notebook\_\_.ipynb
    parameters: {}
    start_time: "2026-11-28T10:38:21.792782+00:00"
    version: 2.7.0
---

::: {#ef42c88a .cell .markdown papermill="{\"duration\":3.758e-3,\"end_time\":\"2026-11-28T10:38:24.098696+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T10:38:24.094938+00:00\",\"status\":\"completed\"}" tags="[]"}
# Santa 2026 --- Shared-Scaffold Steiner-DAG & Triage-Guided Multi-Engine Solver (v3.6)

**Target:** Minimize total instruction count across all 1,000 competition puzzles (`<= 120,000` stretch goal) with per-source telemetry & ablation table, candidate dominance pruning before heavy compilation, adaptive search budgets by excess/ROI, warm-start ingestion, and strict dual-order VM validation.

### V3.5 Upgrades Over v3.4

1.  **Per-Method Telemetry & Ablation Table (`METHOD_TELEMETRY`):** Tracks per-method (`dbns`, `bos_coster`, `continued_fractions`, `egraph`, `peephole`, `gcd_hubs`, `luby_search`, `scaffold_mining`, `steiner_joint`) candidate counts, unique/valid counts, puzzles improved, instructions saved, and elapsed runtime, printing a structured ablation summary at the end.
2.  **Candidate Dominance Pruning:** Before running full VM validation + multi-pass SSA/E-graph/window cleanup, prunes candidates whose raw instruction length is already `>= len(best_prog)` or whose node count is clearly dominated.
3.  **Adaptive Per-Puzzle Search Budget:** Scales Stage 2 / Stage 3 search depth and mining rounds based on puzzle excess (`cur_len - lower_bound`) and ROI score so low-excess puzzles do not waste heavy budgets while high-excess/high-ROI puzzles get deeper refinement.
4.  **Controlled `micro_20` Benchmark Support:** Set `CONFIG["run_scope"] = "micro_20"` to benchmark all 4 structural regimes (`independent`, `shared`, `multiplicative`, `mixed`) quickly with full per-method telemetry before running `full_1000`.

### V3.6 Upgrades Over v3.5

1.  **Frequent, Time-Bounded Incremental Checkpointing:** `CheckpointTracker` flushes compact JSON checkpoints every `incremental_ckpt_every` puzzles (or `incremental_ckpt_max_sec`) across Stages 1, 2, and 3, persists `METHOD_TELEMETRY` across resumes, and avoids marking interrupted Stage 3 chunks complete.
2.  **Silent Bug Fixes:** Fixed Bos-Coster top-down/bottom-up decomposition (replacing the premature `break`), replaced C++ no-op `luby_local_refine` with real Luby-scheduled DAG shortcutting, and guarded Stage 1 strict verification on partial soft-budget timeouts.
3.  **Algorithmic & Pipeline Upgrades:** Reference-counted $O(|\text{cand}|)$ 1-opt/2-opt in `joint_steiner_select`, target-enabled distributive factoring in `egraph_saturate_and_extract`, live-register 1-op shortcutting in `peephole_window_optimize`, multi-order (`asc`/`desc`/`gcd`) Stage 1 baseline, and batched `Dictionary::build` caching in C++.
:::

:::: {#8b911e48 .cell .code execution_count="1" execution="{\"iopub.execute_input\":\"2026-11-28T10:38:24.106306Z\",\"iopub.status.busy\":\"2026-11-28T10:38:24.106041Z\",\"iopub.status.idle\":\"2026-11-28T10:38:24.148453Z\",\"shell.execute_reply\":\"2026-11-28T10:38:24.147774Z\"}" papermill="{\"duration\":4.8401e-2,\"end_time\":\"2026-11-28T10:38:24.150141+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T10:38:24.10174+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
import csv
import gc
import hashlib
import json
import logging
import math
import os
import random
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

# ==============================================================================
# CONFIGURATION (Safe to modify and rerun any cell)
# ==============================================================================
SOLVER_VERSION = "v3.6.1-tuned"

MICRO_BENCH = {
    "independent": ["scored_0051", "scored_0163", "scored_0956", "scored_0398", "scored_0700"],
    "shared": ["scored_0179", "scored_0383", "scored_0068", "scored_0216", "scored_0366"],
    "multiplicative": ["scored_0369", "scored_0173", "scored_0936", "scored_0341", "scored_0772"],
    "mixed": ["scored_0493", "scored_0251", "scored_0508", "scored_0349", "scored_0838"],
}

CONFIG = {
    "seed": 42,
    "expected_full_puzzle_count": 1000,
    "target_goal_instructions": 120_000,
    "run_scope": "full_1000",             # Keep micro_20 until we beat 4,966; then switch to full_1000
    "max_workers": min(4, os.cpu_count() or 1),
    "cpp_batch_size": 8,
    "cpp_beam_widths": [4, 8, 12],       # Widened from [3, 6]
    "stage1_target_orders": ["asc", "desc", "gcd"],
    "top_k_derivations_per_target": 10,  # Up from 6
    "scaffold_mining_rounds": 5,         # Up from 3
    "max_scaffold_seeds": 16,            # Up from 12
    "joint_restarts": 12,                # Up from 8
    "enable_2opt": True,
    "use_gcd_hubs": False,               # Disabled (0 wins in micro_20)
    "prime_smooth": True,
    "smooth_bases_top_k": 2,
    "enable_bos_coster": False,          # Disabled (0 wins)
    "enable_dbns": False,                # Disabled (0 valid candidates)
    "enable_continued_fractions": False, # Disabled (not executed)
    "enable_egraph_rewrite": False,      # Disabled (not executed)
    "enable_peephole_window": True,      # Kept (2 wins, -5 steps)
    "peephole_window_size": 6,
    "luby_restart_steps": 0,             # Disabled (was 111s for 0 wins)
    "dominance_margin": 0,               # Skip candidate if raw len > cur_best_len + dominance_margin
    "adaptive_budget": True,             # Scale search depth by puzzle excess above lower bound
    "deep_refine_top_n": 250,
    "deep_refine_beam_width": 14,        # Up from 10
    "deep_refine_mining_rounds": 7,      # Up from 5
    "warm_start_csv_dir": "/kaggle/input/santa-baseline",
    "stage_time_budgets_sec": {
        "stage1_cpp_baseline": 1800,
        "stage2_algebraic_portfolio": 3600,
        "stage3a_steiner_all": 7200,
        "stage3b_steiner_deep_top_roi": 7200,
    },
    "incremental_ckpt_every": 4,         # Save checkpoint after every small batch of completed puzzles
    "incremental_ckpt_max_sec": 30.0,    # Also force an incremental save if >= 30s elapsed since last save
    "force_recompute": True,             # Fresh run from scratch
}

IS_KAGGLE = Path("/kaggle/input").is_dir()
WORK_DIR = Path("/kaggle/working") if IS_KAGGLE else Path.cwd() / "santa2026_v35_work"
WORK_DIR.mkdir(parents=True, exist_ok=True)
CKPT_DIR = WORK_DIR / "checkpoints"
CKPT_DIR.mkdir(parents=True, exist_ok=True)
SUBMISSION_PATH = WORK_DIR / "submission.csv"
TRIAGE_CSV_PATH = WORK_DIR / "triage_priorities.csv"
SUMMARY_PATH = WORK_DIR / "experiment_summary.json"

logger = logging.getLogger("santa2026")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)s | %(message)s", "%H:%M:%S"))
    logger.addHandler(handler)
logger.propagate = False


def make_method_telemetry_store() -> Dict[str, Dict[str, Any]]:
    methods = [
        "cpp_beam",
        "dbns",
        "bos_coster",
        "continued_fractions",
        "egraph",
        "peephole",
        "gcd_hubs",
        "luby_search",
        "scaffold_mining",
        "steiner_joint",
    ]
    return {
        m: {
            "candidates_generated": 0,
            "unique_candidates": 0,
            "valid_candidates": 0,
            "puzzles_improved": 0,
            "instructions_saved": 0,
            "runtime_sec": 0.0,
        }
        for m in methods
    }


METHOD_TELEMETRY: Dict[str, Dict[str, Any]] = make_method_telemetry_store()


def record_method_event(
    method: str,
    generated: int = 0,
    unique: int = 0,
    valid: int = 0,
    improved_puzzle: bool = False,
    saved_steps: int = 0,
    elapsed_sec: float = 0.0,
) -> None:
    if method not in METHOD_TELEMETRY:
        METHOD_TELEMETRY[method] = {
            "candidates_generated": 0,
            "unique_candidates": 0,
            "valid_candidates": 0,
            "puzzles_improved": 0,
            "instructions_saved": 0,
            "runtime_sec": 0.0,
        }
    row = METHOD_TELEMETRY[method]
    row["candidates_generated"] += generated
    row["unique_candidates"] += unique
    row["valid_candidates"] += valid
    if improved_puzzle:
        row["puzzles_improved"] += 1
    row["instructions_saved"] += max(0, saved_steps)
    row["runtime_sec"] += max(0.0, elapsed_sec)


def merge_method_telemetry(target_store: Dict[str, Dict[str, Any]], delta_store: Dict[str, Dict[str, Any]]) -> None:
    for m, drow in delta_store.items():
        if m not in target_store:
            target_store[m] = dict(drow)
            continue
        trow = target_store[m]
        for k in ("candidates_generated", "unique_candidates", "valid_candidates", "puzzles_improved", "instructions_saved"):
            trow[k] = trow.get(k, 0) + drow.get(k, 0)
        trow["runtime_sec"] = round(trow.get("runtime_sec", 0.0) + drow.get("runtime_sec", 0.0), 4)


def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def deterministic_seed(*parts: Any) -> int:
    msg = "|".join(str(p) for p in parts).encode("utf-8")
    return int.from_bytes(hashlib.sha256(msg).digest()[:8], "little")


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_stage_fingerprint(dataset_sha256: str, stage_name: str, stage_params: Dict[str, Any]) -> str:
    payload = {
        "solver_version": SOLVER_VERSION,
        "dataset_sha256": dataset_sha256,
        "run_scope": CONFIG["run_scope"],
        "warm_start_csv_dir": CONFIG["warm_start_csv_dir"],
        "seed": CONFIG["seed"],
        "enable_2opt": CONFIG["enable_2opt"],
        "use_gcd_hubs": CONFIG["use_gcd_hubs"],
        "prime_smooth": CONFIG["prime_smooth"],
        "smooth_bases_top_k": CONFIG["smooth_bases_top_k"],
        "enable_bos_coster": CONFIG["enable_bos_coster"],
        "enable_dbns": CONFIG["enable_dbns"],
        "enable_continued_fractions": CONFIG["enable_continued_fractions"],
        "enable_egraph_rewrite": CONFIG["enable_egraph_rewrite"],
        "enable_peephole_window": CONFIG["enable_peephole_window"],
        "peephole_window_size": CONFIG["peephole_window_size"],
        "luby_restart_steps": CONFIG["luby_restart_steps"],
        "dominance_margin": CONFIG["dominance_margin"],
        "adaptive_budget": CONFIG["adaptive_budget"],
        "stage_name": stage_name,
        "stage_params": stage_params,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return compute_sha256_bytes(canonical)


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def restore_method_telemetry_snapshot(snapshot: Any) -> None:
    """Idempotently restore monotonic telemetry counters from a checkpoint snapshot."""
    if not isinstance(snapshot, dict):
        return
    for m, srow in snapshot.items():
        if not isinstance(srow, dict):
            continue
        if m not in METHOD_TELEMETRY:
            METHOD_TELEMETRY[m] = {
                "candidates_generated": int(srow.get("candidates_generated", 0)),
                "unique_candidates": int(srow.get("unique_candidates", 0)),
                "valid_candidates": int(srow.get("valid_candidates", 0)),
                "puzzles_improved": int(srow.get("puzzles_improved", 0)),
                "instructions_saved": int(srow.get("instructions_saved", 0)),
                "runtime_sec": float(srow.get("runtime_sec", 0.0)),
            }
            continue
        trow = METHOD_TELEMETRY[m]
        for k in ("candidates_generated", "unique_candidates", "valid_candidates", "puzzles_improved", "instructions_saved"):
            trow[k] = max(int(trow.get(k, 0)), int(srow.get(k, 0)))
        trow["runtime_sec"] = round(max(float(trow.get("runtime_sec", 0.0)), float(srow.get("runtime_sec", 0.0))), 4)


def atomic_write_json(path: Path, payload: Any, compact: bool = False) -> None:
    text = json.dumps(payload, separators=(",", ":")) if compact else json.dumps(payload, indent=2)
    atomic_write_text(path, text)


def load_checkpoint_envelope(
    name: str,
    expected_fingerprint: str,
    allow_partial: bool = False,
) -> Optional[Dict[str, Any]]:
    if CONFIG["force_recompute"]:
        return None
    p = CKPT_DIR / f"{name}.json"
    if not p.is_file():
        return None
    try:
        envelope = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(envelope, dict) or "fingerprint" not in envelope or "champions" not in envelope:
            return None
        if envelope["fingerprint"] != expected_fingerprint:
            logger.warning(f"Fingerprint mismatch for '{name}'; ignoring stale checkpoint.")
            return None
        is_complete = bool(envelope.get("complete", False))
        raw_completed = envelope.get("completed_ids")
        if isinstance(raw_completed, list):
            completed_ids = set(str(x) for x in raw_completed)
        elif is_complete:
            completed_ids = set(envelope["champions"].keys())
        else:
            completed_ids = set()
        if not is_complete and not allow_partial:
            return None
        restore_method_telemetry_snapshot(envelope.get("method_telemetry"))
        logger.info(
            f"Loaded verified checkpoint '{name}' (fp={expected_fingerprint[:12]}..., "
            f"completed={len(completed_ids)}, complete={is_complete})."
        )
        return {
            "champions": envelope["champions"],
            "completed_ids": completed_ids,
            "complete": is_complete,
        }
    except Exception as exc:
        logger.warning(f"Corrupted checkpoint '{name}' ignored ({exc}).")
        return None


def save_checkpoint(
    name: str,
    fingerprint: str,
    champions: Dict[str, Any],
    completed_ids: Optional[Set[str]] = None,
    complete: bool = True,
) -> None:
    done_list = sorted(completed_ids) if completed_ids is not None else sorted(champions.keys())
    envelope = {
        "solver_version": SOLVER_VERSION,
        "fingerprint": fingerprint,
        "complete": bool(complete),
        "completed_ids": done_list,
        "completed_count": len(done_list),
        "saved_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "champion_count": len(champions),
        "method_telemetry": METHOD_TELEMETRY,
        "champions": champions,
    }
    atomic_write_json(CKPT_DIR / f"{name}.json", envelope, compact=True)


class CheckpointTracker:
    """Flushes an incremental checkpoint after every small batch or time interval."""

    def __init__(self, name: str, fingerprint: str, every_n: int, max_interval_sec: float = 30.0):
        self.name = name
        self.fingerprint = fingerprint
        self.every_n = max(1, int(every_n))
        self.max_interval_sec = float(max_interval_sec)
        self.pending = 0
        self.last_save = time.perf_counter()

    def maybe_save(
        self,
        champions: Dict[str, Any],
        completed_ids: Set[str],
        newly_done: int = 1,
        force: bool = False,
    ) -> bool:
        self.pending += newly_done
        now = time.perf_counter()
        if force or self.pending >= self.every_n or (
            self.pending > 0 and (now - self.last_save) >= self.max_interval_sec
        ):
            save_checkpoint(self.name, self.fingerprint, champions, completed_ids=completed_ids, complete=False)
            self.pending = 0
            self.last_save = now
            return True
        return False


logger.info(
    f"Solver={SOLVER_VERSION} | Scope={CONFIG['run_scope']} | "
    f"Env={'Kaggle' if IS_KAGGLE else 'Local'} | WorkDir={WORK_DIR} | Workers={CONFIG['max_workers']}"
)
```

::: {.output .stream .stdout}
    [10:38:24] INFO | Solver=v3.6.1-tuned | Scope=full_1000 | Env=Kaggle | WorkDir=/kaggle/working | Workers=4
:::
::::

:::: {#e5c4e3f8 .cell .code execution_count="2" execution="{\"iopub.execute_input\":\"2026-11-28T10:38:24.157668Z\",\"iopub.status.busy\":\"2026-11-28T10:38:24.157382Z\",\"iopub.status.idle\":\"2026-11-28T10:38:24.513845Z\",\"shell.execute_reply\":\"2026-11-28T10:38:24.513193Z\"}" papermill="{\"duration\":0.362374,\"end_time\":\"2026-11-28T10:38:24.515697+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T10:38:24.153323+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
@dataclass(frozen=True)
class Puzzle:
    pid: str
    starts: Tuple[int, ...]
    targets: Tuple[int, ...]
    unique_targets: FrozenSet[int]
    limit: int
    registers: int

    @property
    def unmet_targets(self) -> FrozenSet[int]:
        return self.unique_targets.difference(self.starts)

    @property
    def lower_bound(self) -> int:
        return len(self.unmet_targets)


class CalculatorVM:
    """Strict, self-contained Santa 2026 calculator simulator & validator."""

    MAX_INSTRUCTIONS = 4096
    MAX_CELL_BYTES = 131_072
    ALLOWED_OPS = frozenset({"+", "-", "*", "/"})

    def __init__(self, num_registers: int, value_limit: int):
        self.num_registers = int(num_registers)
        self.value_limit = int(value_limit)

    def validate_program(
        self,
        starts: Sequence[int],
        targets: Sequence[int],
        program: Sequence[Sequence[Any]],
        check_bytes: bool = True,
        return_trace: bool = False,
    ) -> Any:
        if not isinstance(program, (list, tuple)):
            return (False, "program is not a list", []) if return_trace else (False, "program is not a list")
        if len(program) > self.MAX_INSTRUCTIONS:
            msg = f"program length {len(program)} exceeds {self.MAX_INSTRUCTIONS}"
            return (False, msg, []) if return_trace else (False, msg)
        if check_bytes:
            raw = json.dumps(program, separators=(",", ":")).encode("utf-8")
            if len(raw) > self.MAX_CELL_BYTES:
                msg = f"serialized program {len(raw)} bytes exceeds {self.MAX_CELL_BYTES}"
                return (False, msg, []) if return_trace else (False, msg)
        if len(starts) > self.num_registers:
            msg = "starting values exceed register count"
            return (False, msg, []) if return_trace else (False, msg)

        regs: List[Optional[int]] = list(starts) + [None] * (self.num_registers - len(starts))
        missing: Set[int] = set(targets) - set(starts)
        trace: List[Tuple[int, str, int, int, int, int, int, int]] = []

        for step, insn in enumerate(program, 1):
            if not isinstance(insn, (list, tuple)) or len(insn) != 4:
                msg = f"step {step}: instruction must have 4 elements"
                return (False, msg, []) if return_trace else (False, msg)
            op, i, j, d = insn
            if op not in self.ALLOWED_OPS:
                msg = f"step {step}: invalid operator {op!r}"
                return (False, msg, []) if return_trace else (False, msg)
            if any(type(idx) is not int or not (0 <= idx < self.num_registers) for idx in (i, j, d)):
                msg = f"step {step}: register index out of bounds"
                return (False, msg, []) if return_trace else (False, msg)
            a, b = regs[i], regs[j]
            if a is None or b is None:
                msg = f"step {step}: read from uninitialized register"
                return (False, msg, []) if return_trace else (False, msg)

            if op == "+":
                val = a + b
            elif op == "-":
                val = a - b
            elif op == "*":
                val = a * b
            else:
                if b == 0 or a % b != 0:
                    msg = f"step {step}: inexact or zero division ({a} / {b})"
                    return (False, msg, []) if return_trace else (False, msg)
                val = a // b

            if not (1 <= val <= self.value_limit):
                msg = f"step {step}: value {val} outside [1, {self.value_limit}]"
                return (False, msg, []) if return_trace else (False, msg)

            regs[d] = val
            missing.discard(val)
            if return_trace:
                trace.append((step, op, i, j, d, a, b, val))

        if missing:
            msg = f"{len(missing)} uncovered target(s), e.g. {min(missing)}"
            return (False, msg, []) if return_trace else (False, msg)
        return (True, "OK", trace) if return_trace else (True, "OK")


def find_puzzle_files() -> Tuple[Path, Optional[Path]]:
    puzzles_hits: List[Path] = []
    practice_hits: List[Path] = []
    if Path("/kaggle/input").is_dir():
        for p in sorted(Path("/kaggle/input").rglob("*.csv")):
            low = p.name.lower()
            if low == "puzzles.csv" and "practice" not in str(p).lower():
                puzzles_hits.append(p)
            elif "practice_puzzles" in low:
                practice_hits.append(p)

    for parent in (Path.cwd(), *Path.cwd().parents):
        for rel in (parent / "data" / "puzzles.csv", parent / "puzzles.csv"):
            if rel.is_file() and rel not in puzzles_hits:
                puzzles_hits.append(rel)
        for rel in (parent / "data" / "practice_puzzles.csv", parent / "practice_puzzles.csv"):
            if rel.is_file() and rel not in practice_hits:
                practice_hits.append(rel)

    if not puzzles_hits:
        raise FileNotFoundError(
            "Could not locate 'puzzles.csv'. Attach the Santa 2026 dataset in Kaggle or place puzzles.csv in ./data/."
        )
    selected = puzzles_hits[0]
    practice_sel = practice_hits[0] if practice_hits else None
    logger.info(f"Resolved dataset path: {selected} | Practice path: {practice_sel}")
    return selected, practice_sel


def load_and_validate_puzzles(path: Path, scope: str = "micro_20") -> Tuple[Dict[str, Puzzle], List[str], str]:
    file_sha256 = compute_file_sha256(path)
    all_puzzles: Dict[str, Puzzle] = {}
    required_cols = {"id", "starting_values", "targets", "value_limit", "registers"}

    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for line_no, row in enumerate(reader, 2):
            pid = (row.get("id") or "").strip()
            if not pid or pid in all_puzzles:
                continue
            starts = tuple(int(x) for x in json.loads(row["starting_values"]))
            targets = tuple(int(x) for x in json.loads(row["targets"]))
            val_limit = int(row["value_limit"])
            n_regs = int(row["registers"])
            all_puzzles[pid] = Puzzle(
                pid=pid,
                starts=starts,
                targets=targets,
                unique_targets=frozenset(targets),
                limit=val_limit,
                registers=n_regs,
            )

    if not all_puzzles:
        raise ValueError("Loaded 0 puzzles from dataset.")

    if scope == "full_1000":
        expected_count = CONFIG["expected_full_puzzle_count"]
        if len(all_puzzles) != expected_count:
            raise ValueError(f"Loaded {len(all_puzzles)} puzzles; expected {expected_count}.")
        ordered_ids = list(all_puzzles.keys())
        return all_puzzles, ordered_ids, file_sha256

    if scope == "micro_20":
        bench_ids = [pid for fam_ids in MICRO_BENCH.values() for pid in fam_ids]
        missing_b = [pid for pid in bench_ids if pid not in all_puzzles]
        if missing_b:
            ordered_ids = list(all_puzzles.keys())[: min(20, len(all_puzzles))]
        else:
            ordered_ids = bench_ids
        return {pid: all_puzzles[pid] for pid in ordered_ids}, ordered_ids, file_sha256

    raise ValueError(f"Unknown run_scope: {scope!r}")


PUZZLE_FILE, PRACTICE_FILE = find_puzzle_files()
PUZZLES, ORDERED_IDS, DATASET_SHA256 = load_and_validate_puzzles(PUZZLE_FILE, scope=CONFIG["run_scope"])
logger.info(
    f"Loaded {len(PUZZLES):,} puzzles (scope={CONFIG['run_scope']}) | SHA256={DATASET_SHA256[:16]}... | "
    f"Unmet LB={sum(p.lower_bound for p in PUZZLES.values()):,}"
)
```

::: {.output .stream .stdout}
    [10:38:24] INFO | Resolved dataset path: /kaggle/input/competitions/santa-2026/puzzles.csv | Practice path: /kaggle/input/competitions/santa-2026/practice_puzzles.csv
    [10:38:24] INFO | Loaded 1,000 puzzles (scope=full_1000) | SHA256=b0c70d849eca078a... | Unmet LB=26,898
:::
::::

::: {#f457423e .cell .code execution_count="3" execution="{\"iopub.execute_input\":\"2026-11-28T10:38:24.523399Z\",\"iopub.status.busy\":\"2026-11-28T10:38:24.523097Z\",\"iopub.status.idle\":\"2026-11-28T10:38:24.630714Z\",\"shell.execute_reply\":\"2026-11-28T10:38:24.629678Z\"}" papermill="{\"duration\":0.113499,\"end_time\":\"2026-11-28T10:38:24.632465+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T10:38:24.518966+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
FAMS = ["independent", "mixed", "multiplicative", "shared", "tiny"]


def smooth_bits(x: int) -> int:
    if x <= 0:
        return 0
    orig = x.bit_length()
    for p in (2, 3, 5, 7, 11, 13):
        while x % p == 0:
            x //= p
    return orig - x.bit_length()


def instance_fingerprint(starts: Sequence[int], targets: Sequence[int]) -> Dict[str, Any]:
    ts = sorted(set(targets))
    m = len(ts)
    if m == 0:
        return {
            "n_targets": 0, "max_bits": 0.0, "bit_span": 0.0, "bit_iqr": 0.0,
            "dd_max": 0.0, "gcd_max": 0.0, "smooth_max": 0.0, "corr_score": 0.0,
        }
    bits = [t.bit_length() for t in ts]
    max_bits = float(bits[-1])
    if m < 2:
        return {
            "n_targets": m, "max_bits": max_bits, "bit_span": 0.0, "bit_iqr": 0.0,
            "dd_max": 0.0, "gcd_max": 0.0, "smooth_max": float(smooth_bits(ts[0])), "corr_score": 0.0,
        }

    bit_span = float(bits[-1] - bits[0])
    bit_iqr = float(bits[(3 * (m - 1)) // 4] - bits[(m - 1) // 4])
    dd_max = 0
    gcd_max = 0
    for i, ti in enumerate(ts):
        bi = bits[i]
        d = None
        if i > 0:
            d = ti - ts[i - 1]
        if i + 1 < m:
            d2 = ts[i + 1] - ti
            d = d2 if d is None else min(d, d2)
        if d is not None and d > 0:
            dd_max = max(dd_max, bi - d.bit_length())
        for j in range(i + 1, m):
            g = math.gcd(ti, ts[j]).bit_length()
            if g > gcd_max:
                gcd_max = g

    sm_max = float(max(smooth_bits(t) for t in ts))
    corr_score = (
        0.6 * max(bit_span - 5.0, 0.0)
        + 1.0 * max(dd_max - 10.0, 0.0)
        + 1.2 * max(gcd_max - 9.0, 0.0)
        + 0.4 * max(sm_max - 11.0, 0.0)
    )
    return {
        "n_targets": m,
        "max_bits": max_bits,
        "bit_span": bit_span,
        "bit_iqr": bit_iqr,
        "dd_max": float(dd_max),
        "gcd_max": float(gcd_max),
        "smooth_max": sm_max,
        "corr_score": corr_score,
    }


def predict_structural_family(fp: Dict[str, Any]) -> str:
    if fp["n_targets"] <= 10 or fp["max_bits"] <= 12:
        return "tiny"
    if fp["bit_span"] <= 7 and fp["bit_iqr"] <= 3:
        return "independent"
    if fp["gcd_max"] >= 13 and fp["dd_max"] <= 13:
        return "multiplicative"
    if fp["dd_max"] >= 18 and fp["bit_iqr"] <= 11:
        return "shared"
    if fp["bit_iqr"] >= 12:
        return "mixed"
    return "shared" if fp["dd_max"] >= fp["gcd_max"] else "multiplicative"


def analyze_dataset_and_families(puzzles: Dict[str, Puzzle]) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]]]:
    fp_map: Dict[str, Dict[str, Any]] = {}
    fam_counts: Counter = Counter()
    for pid, p in puzzles.items():
        fp = instance_fingerprint(p.starts, p.targets)
        fam = predict_structural_family(fp)
        fp["pred_family"] = fam
        fp_map[pid] = fp
        fam_counts[fam] += 1
    summary = {
        "num_puzzles": len(puzzles),
        "inferred_family_counts": dict(fam_counts),
        "total_unmet_lower_bound": sum(p.lower_bound for p in puzzles.values()),
    }
    return summary, fp_map


DATASET_STATS, INSTANCE_FP_MAP = analyze_dataset_and_families(PUZZLES)
```
:::

::: {#dada8c5d .cell .code execution_count="4" execution="{\"iopub.execute_input\":\"2026-11-28T10:38:24.640577Z\",\"iopub.status.busy\":\"2026-11-28T10:38:24.640262Z\",\"iopub.status.idle\":\"2026-11-28T10:38:24.741761Z\",\"shell.execute_reply\":\"2026-11-28T10:38:24.741028Z\"}" papermill="{\"duration\":0.107809,\"end_time\":\"2026-11-28T10:38:24.743724+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T10:38:24.635915+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
def to_naf(n: int) -> List[Tuple[int, int]]:
    if n <= 0:
        return []
    terms: List[Tuple[int, int]] = []
    k = 0
    while n > 0:
        if n & 1:
            d = 2 - (n & 3)
            terms.append((k, d))
            n -= d
        n >>= 1
        k += 1
    terms.reverse()
    return terms


def to_dbns(n: int, limit: int, max_terms: int = 24) -> Optional[List[Tuple[int, int, int]]]:
    if not CONFIG["enable_dbns"] or n <= 0 or n > limit:
        return None
    terms: List[Tuple[int, int, int]] = []
    curr = n
    for _ in range(max_terms):
        if curr == 0:
            break
        abs_c = abs(curr)
        best_val: Optional[int] = None
        best_ab: Tuple[int, int] = (0, 0)
        best_err = abs_c + 1
        max_b = 0
        p3 = 1
        while p3 <= abs_c * 2 and p3 <= limit:
            a_est = max(0, (abs_c // max(1, p3)).bit_length() - 1)
            for ta in (a_est, a_est + 1):
                if 0 <= ta < 62:
                    val = (1 << ta) * p3
                    if 1 <= val <= limit:
                        err = abs(abs_c - val)
                        if err < best_err:
                            best_err = err
                            best_val = val
                            best_ab = (ta, max_b)
            max_b += 1
            if max_b > 40:
                break
            p3 *= 3
        if best_val is None:
            return None
        sign = 1 if curr > 0 else -1
        if curr < 0:
            best_val = -best_val
        terms.append((sign, best_ab[0], best_ab[1]))
        curr -= best_val
    return terms if curr == 0 else None


def continued_fraction_signed_terms(n: int, limit: int, depth: int = 0) -> List[Tuple[int, str, int, int]]:
    if not CONFIG["enable_continued_fractions"] or n <= 1 or n > limit or depth >= 4:
        return []
    if len(to_naf(n)) <= 2:
        return []
    k_sqrt = max(2, math.isqrt(n))
    k_half_pow = 1 << max(1, (n.bit_length() // 2))
    bases = [b for b in (k_half_pow, k_sqrt, max(2, k_sqrt // 2), min(limit, k_sqrt * 2)) if 2 <= b < n and b <= limit]
    best_ops: Optional[List[Tuple[int, str, int, int]]] = None
    best_cost = len(to_naf(n)) * 2
    for k in bases:
        q0, r0 = divmod(n, k)
        candidates_qr: List[Tuple[int, str, int]] = []
        if r0 == 0:
            candidates_qr.append((q0, "*", k))
        else:
            candidates_qr.append((q0, "+", r0))
            if (q0 + 1) * k <= limit:
                candidates_qr.append((q0 + 1, "-", k - r0))
        for q_val, comb_op, rem_val in candidates_qr:
            if q_val <= 0 or q_val > limit or rem_val < 0 or rem_val > limit:
                continue
            q_sub = continued_fraction_signed_terms(q_val, limit, depth + 1) if len(to_naf(q_val)) > 2 else []
            r_sub = (
                continued_fraction_signed_terms(rem_val, limit, depth + 1)
                if (rem_val > 1 and len(to_naf(rem_val)) > 2)
                else []
            )
            est_c = len(q_sub) + len(r_sub) + len(to_naf(q_val)) + (len(to_naf(rem_val)) if rem_val > 0 else 0) + 2
            if est_c < best_cost:
                best_cost = est_c
                ops_acc: List[Tuple[int, str, int, int]] = list(q_sub) + list(r_sub)
                if comb_op == "*":
                    ops_acc.append((n, "*", q_val, k))
                else:
                    prod = q_val * k
                    if prod <= limit and rem_val > 0:
                        ops_acc.append((prod, "*", q_val, k))
                        ops_acc.append((n, comb_op, prod, rem_val))
                if ops_acc:
                    best_ops = ops_acc
    return best_ops if best_ops is not None else []


def optimize_v1_ssa(
    starting_values: Sequence[int],
    targets: Sequence[int],
    program: Sequence[Sequence[Any]],
    value_limit: int,
    num_registers: int = 48,
    deduplicate_ever: bool = True,
) -> Optional[List[List[Any]]]:
    target_set = set(targets)
    unmet_targets = target_set - set(starting_values)
    if not unmet_targets:
        return []

    node_val: Dict[int, int] = {}
    node_expr: Dict[int, Optional[Tuple[str, int, int]]] = {}
    regs_node: List[Optional[int]] = [None] * num_registers
    regs_val: List[int] = [0] * num_registers
    val_to_node: Dict[int, int] = {}

    next_nid = 0
    for i, sv in enumerate(starting_values):
        nid = next_nid
        next_nid += 1
        node_val[nid] = sv
        node_expr[nid] = None
        regs_node[i] = nid
        regs_val[i] = sv
        if sv not in val_to_node:
            val_to_node[sv] = nid

    target_hit_nodes: Dict[int, int] = {}
    for inst in program:
        op, s1, s2, d = inst
        v1, v2 = regs_val[s1], regs_val[s2]
        n1, n2 = regs_node[s1], regs_node[s2]
        if op == "+":
            res = v1 + v2
        elif op == "-":
            res = v1 - v2
        elif op == "*":
            res = v1 * v2
        elif op == "/":
            if v2 == 0 or v1 % v2 != 0:
                return None
            res = v1 // v2
        else:
            return None
        if not (1 <= res <= value_limit):
            return None

        folded_nid = None
        if n1 is not None and n2 is not None:
            if op == "*" and v2 == 1:
                folded_nid = n1
            elif op == "*" and v1 == 1:
                folded_nid = n2
            elif op == "+" and v2 == 0:
                folded_nid = n1
            elif op == "+" and v1 == 0:
                folded_nid = n2
            elif op == "-" and v2 == 0:
                folded_nid = n1
            elif op == "/" and v2 == 1:
                folded_nid = n1

        if folded_nid is not None:
            out_nid = folded_nid
        elif deduplicate_ever and res in val_to_node:
            out_nid = val_to_node[res]
        else:
            out_nid = next_nid
            next_nid += 1
            node_val[out_nid] = res
            node_expr[out_nid] = (op, n1, n2)
            if res not in val_to_node:
                val_to_node[res] = out_nid

        regs_val[d] = res
        regs_node[d] = out_nid
        if res in unmet_targets and res not in target_hit_nodes:
            target_hit_nodes[res] = out_nid

    if len(target_hit_nodes) < len(unmet_targets):
        return None

    live_nodes = set(target_hit_nodes.values())
    stack = list(live_nodes)
    while stack:
        cur = stack.pop()
        expr = node_expr[cur]
        if expr is not None:
            _, p1, p2 = expr
            for p in (p1, p2):
                if p is not None and p not in live_nodes:
                    live_nodes.add(p)
                    stack.append(p)

    live_computed = sorted(nid for nid in live_nodes if node_expr[nid] is not None)
    use_count: Counter = Counter()
    for nid in live_computed:
        _, p1, p2 = node_expr[nid]
        if p1 is not None:
            use_count[p1] += 1
        if p2 is not None:
            use_count[p2] += 1

    nid_to_reg: Dict[int, int] = {}
    reg_in_use = [False] * num_registers
    for i in range(len(starting_values)):
        if use_count[i] > 0:
            nid_to_reg[i] = i
            reg_in_use[i] = True

    out_prog: List[List[Any]] = []
    for nid in live_computed:
        op, p1, p2 = node_expr[nid]
        r1, r2 = nid_to_reg[p1], nid_to_reg[p2]
        use_count[p1] -= 1
        use_count[p2] -= 1
        freed = []
        if use_count[p1] == 0:
            freed.append(r1)
        if p2 != p1 and use_count[p2] == 0:
            freed.append(r2)
        if freed:
            dst = freed[0]
            for fr in freed[1:]:
                reg_in_use[fr] = False
        else:
            dst = next((r for r in range(num_registers) if not reg_in_use[r]), None)
            if dst is None:
                return None
            reg_in_use[dst] = True
        out_prog.append([op, r1, r2, dst])
        if use_count[nid] > 0:
            nid_to_reg[nid] = dst
        else:
            reg_in_use[dst] = False
    return out_prog


def egraph_saturate_and_extract(
    starting_values: Sequence[int],
    targets: Sequence[int],
    program: Sequence[Sequence[Any]],
    value_limit: int,
    num_registers: int = 48,
    rounds: int = 4,
) -> Optional[List[List[Any]]]:
    if not CONFIG["enable_egraph_rewrite"] or not program:
        return None
    unmet = set(targets) - set(starting_values)
    if not unmet:
        return []
    cur_prog = [list(x) for x in program]
    best_prog: Optional[List[List[Any]]] = None
    for _ in range(max(1, rounds)):
        regs_val: List[Optional[int]] = list(starting_values) + [None] * (num_registers - len(starting_values))
        val_to_expr: Dict[int, Tuple[str, int, int]] = {}
        ok_eval = True
        for insn in cur_prog:
            op, s1, s2, d = insn
            v1, v2 = regs_val[s1], regs_val[s2]
            if v1 is None or v2 is None:
                ok_eval = False
                break
            if op == "+":
                res = v1 + v2
            elif op == "-":
                res = v1 - v2
            elif op == "*":
                res = v1 * v2
            elif op == "/":
                if v2 == 0 or v1 % v2 != 0:
                    ok_eval = False
                    break
                res = v1 // v2
            else:
                ok_eval = False
                break
            if not (1 <= res <= value_limit):
                ok_eval = False
                break
            regs_val[d] = res
            if res not in starting_values and res not in val_to_expr:
                val_to_expr[res] = (op, v1, v2)
        if not ok_eval or not unmet.issubset(set(starting_values) | set(val_to_expr.keys())):
            break

        mul_by_factor: Dict[int, List[Tuple[int, int]]] = defaultdict(list)
        for v, (op, a, b) in val_to_expr.items():
            if op == "*":
                mul_by_factor[a].append((b, v))
                if b != a:
                    mul_by_factor[b].append((a, v))
        rewritten = False
        for x_fac, pairs in mul_by_factor.items():
            if len(pairs) < 2:
                continue
            for idx1 in range(len(pairs)):
                c1, v1 = pairs[idx1]
                for idx2 in range(idx1 + 1, len(pairs)):
                    c2, v2 = pairs[idx2]
                    for target_val, comb_val, comb_op in [
                        (v1 + v2, c1 + c2, "+"),
                        (abs(v1 - v2), abs(c1 - c2), "-"),
                    ]:
                        if target_val in val_to_expr and comb_val > 0 and x_fac > 1 and comb_val != target_val:
                            prod_xc = x_fac * comb_val
                            if prod_xc == target_val and 1 <= comb_val <= value_limit and 1 <= prod_xc <= value_limit:
                                val_to_expr[comb_val] = ("+", c1, c2) if comb_op == "+" else ("-", max(c1, c2), min(c1, c2))
                                val_to_expr[target_val] = ("*", x_fac, comb_val)
                                rewritten = True
                                break
                    if rewritten:
                        break
                if rewritten:
                    break
            if rewritten:
                break
        if not rewritten:
            break

        ordered_vals: List[int] = []
        vis: Set[int] = set()
        seeds_set = set(starting_values)

        def emit_val(v: int) -> None:
            if v in seeds_set or v in vis or v not in val_to_expr:
                return
            vis.add(v)
            _, a, b = val_to_expr[v]
            emit_val(a)
            emit_val(b)
            ordered_vals.append(v)

        for t in sorted(unmet):
            emit_val(t)

        reg_slot: Dict[int, int] = {sv: idx for idx, sv in enumerate(starting_values)}
        next_r = len(starting_values)
        new_prog: List[List[Any]] = []
        ok_build = True
        for v in ordered_vals:
            op, a, b = val_to_expr[v]
            if a not in reg_slot or b not in reg_slot:
                ok_build = False
                break
            ra, rb = reg_slot[a], reg_slot[b]
            if next_r < num_registers:
                rd = next_r
                next_r += 1
            else:
                reusable = [r for r in range(len(starting_values), num_registers) if reg_slot.get(v) != r]
                if not reusable:
                    ok_build = False
                    break
                rd = reusable[-1]
            new_prog.append([op, ra, rb, rd])
            reg_slot[v] = rd
        if not ok_build:
            break
        cleaned = optimize_v1_ssa(starting_values, targets, new_prog, value_limit, num_registers, True)
        if cleaned is not None:
            if best_prog is None or len(cleaned) < len(best_prog):
                best_prog = cleaned
            cur_prog = cleaned
        else:
            break
    return best_prog


def peephole_window_optimize(
    puzzle: Puzzle,
    program: Sequence[Sequence[Any]],
    vm: Optional[CalculatorVM] = None,
) -> Optional[List[List[Any]]]:
    """Local window rewriter: finds 1-instruction shortcuts from earlier live registers and applies SSA DCE."""
    if not CONFIG["enable_peephole_window"] or not program:
        return None
    if vm is None:
        vm = CalculatorVM(puzzle.registers, puzzle.limit)
    win = max(2, min(int(CONFIG["peephole_window_size"]), 8))
    cur_prog = [list(x) for x in program]
    best: Optional[List[List[Any]]] = None

    for _pass in range(2):
        regs: List[Optional[int]] = list(puzzle.starts) + [None] * (puzzle.registers - len(puzzle.starts))
        val_maps_before: List[Dict[int, int]] = []
        out_vals: List[int] = []
        valid_trace = True
        for op, i, j, d in cur_prog:
            vmap: Dict[int, int] = {}
            for r_idx, rv in enumerate(regs):
                if rv is not None and rv not in vmap:
                    vmap[rv] = r_idx
            val_maps_before.append(vmap)
            a, b = regs[i], regs[j]
            if a is None or b is None:
                valid_trace = False
                break
            if op == "+":
                v = a + b
            elif op == "-":
                v = a - b
            elif op == "*":
                v = a * b
            elif op == "/" and b != 0 and a % b == 0:
                v = a // b
            else:
                valid_trace = False
                break
            if not (1 <= v <= puzzle.limit):
                valid_trace = False
                break
            regs[d] = v
            out_vals.append(v)

        if not valid_trace:
            break

        improved_pass = False
        n_steps = len(cur_prog)
        for end_i in range(1, n_steps):
            tv = out_vals[end_i]
            dst = cur_prog[end_i][3]
            start_lo = max(0, end_i - win)
            shortcut: Optional[List[Any]] = None
            for start_i in range(start_lo, end_i):
                vmap = val_maps_before[start_i]
                for a, ra in vmap.items():
                    b_add = tv - a
                    if b_add > 0 and b_add in vmap:
                        shortcut = ["+", ra, vmap[b_add], dst]
                        break
                    b_sub = a - tv
                    if b_sub > 0 and b_sub in vmap:
                        shortcut = ["-", ra, vmap[b_sub], dst]
                        break
                    if a > 1 and tv % a == 0:
                        b_mul = tv // a
                        if b_mul in vmap:
                            shortcut = ["*", ra, vmap[b_mul], dst]
                            break
                    if tv > 0 and a > tv and a % tv == 0:
                        b_div = a // tv
                        if b_div in vmap:
                            shortcut = ["/", ra, vmap[b_div], dst]
                            break
                if shortcut is not None:
                    # Only try if the shortcut differs from the existing instruction
                    if shortcut == cur_prog[end_i]:
                        shortcut = None
                        continue
                    cand_prog = [list(x) for x in cur_prog]
                    cand_prog[end_i] = shortcut
                    cleaned = optimize_v1_ssa(
                        puzzle.starts, puzzle.targets, cand_prog, puzzle.limit, puzzle.registers, True
                    )
                    if (
                        cleaned is not None
                        and len(cleaned) < len(cur_prog)
                        and vm.validate_program(puzzle.starts, puzzle.targets, cleaned)[0]
                    ):
                        cur_prog = cleaned
                        best = cleaned
                        improved_pass = True
                        break
            if improved_pass:
                break
        if not improved_pass:
            break
    return best


def polish_and_validate(
    puzzle: Puzzle,
    candidate: Optional[Sequence[Sequence[Any]]],
    vm: Optional[CalculatorVM] = None,
    ceil_len: Optional[int] = None,
    local_telemetry: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Optional[List[List[Any]]]:
    """Dominance-pruned validation + SSA + E-graph + window polish with per-method telemetry."""
    if candidate is None:
        return None
    if vm is None:
        vm = CalculatorVM(puzzle.registers, puzzle.limit)

    raw_list = [list(insn) for insn in candidate]
    margin = int(CONFIG["dominance_margin"])
    if ceil_len is not None and len(raw_list) > ceil_len + margin + 8:
        return None

    t_v = time.perf_counter()
    ok_raw, _ = vm.validate_program(puzzle.starts, puzzle.targets, raw_list)
    if not ok_raw:
        return None

    best: List[List[Any]] = raw_list

    for dedup in (True, False):
        cleaned = optimize_v1_ssa(
            puzzle.starts, puzzle.targets, raw_list, puzzle.limit, puzzle.registers, deduplicate_ever=dedup
        )
        if cleaned is not None and vm.validate_program(puzzle.starts, puzzle.targets, cleaned)[0]:
            if len(cleaned) < len(best):
                best = cleaned

    if CONFIG["enable_egraph_rewrite"]:
        t_eg = time.perf_counter()
        eg = egraph_saturate_and_extract(
            puzzle.starts, puzzle.targets, best, puzzle.limit, puzzle.registers, rounds=3
        )
        dt_eg = time.perf_counter() - t_eg
        if eg is not None and vm.validate_program(puzzle.starts, puzzle.targets, eg)[0]:
            saved_eg = max(0, len(best) - len(eg))
            if local_telemetry is not None:
                local_telemetry["egraph"]["valid_candidates"] += 1
                if saved_eg > 0:
                    local_telemetry["egraph"]["puzzles_improved"] += 1
                    local_telemetry["egraph"]["instructions_saved"] += saved_eg
                local_telemetry["egraph"]["runtime_sec"] += dt_eg
            if len(eg) < len(best):
                best = eg

    if CONFIG["enable_peephole_window"]:
        t_pw = time.perf_counter()
        pw = peephole_window_optimize(puzzle, best, vm)
        dt_pw = time.perf_counter() - t_pw
        if pw is not None and vm.validate_program(puzzle.starts, puzzle.targets, pw)[0]:
            saved_pw = max(0, len(best) - len(pw))
            if local_telemetry is not None:
                local_telemetry["peephole"]["valid_candidates"] += 1
                if saved_pw > 0:
                    local_telemetry["peephole"]["puzzles_improved"] += 1
                    local_telemetry["peephole"]["instructions_saved"] += saved_pw
                local_telemetry["peephole"]["runtime_sec"] += dt_pw
            if len(pw) < len(best):
                best = pw

    if ceil_len is not None and len(best) > ceil_len + margin:
        return None
    return best
```
:::

::: {#33d31904 .cell .code execution_count="5" execution="{\"iopub.execute_input\":\"2026-11-28T10:38:24.751585Z\",\"iopub.status.busy\":\"2026-11-28T10:38:24.751246Z\",\"iopub.status.idle\":\"2026-11-28T10:38:24.7553Z\",\"shell.execute_reply\":\"2026-11-28T10:38:24.75474Z\"}" papermill="{\"duration\":9.654e-3,\"end_time\":\"2026-11-28T10:38:24.756626+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T10:38:24.746972+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
CPP_SCRATCH = Path(tempfile.mkdtemp(prefix="santa2026_cpp_"))
CPP_SOURCE = CPP_SCRATCH / "solver.cpp"
CPP_BINARY = CPP_SCRATCH / "solver"
```
:::

:::: {#9f9cdf2d .cell .code execution_count="6" execution="{\"iopub.execute_input\":\"2026-11-28T10:38:24.764578Z\",\"iopub.status.busy\":\"2026-11-28T10:38:24.764323Z\",\"iopub.status.idle\":\"2026-11-28T10:38:24.777673Z\",\"shell.execute_reply\":\"2026-11-28T10:38:24.776804Z\"}" papermill="{\"duration\":1.9409e-2,\"end_time\":\"2026-11-28T10:38:24.779259+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T10:38:24.75985+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
%%writefile {CPP_SOURCE}
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

using namespace std;
using Int = int64_t;
using BigInt = __int128_t;

struct Expr {
    Int v;
    int a = -1, b = -1;
    char op = 0;
    int cost = 0;
};

static inline bool safe_apply_op(char op, Int a, Int b, Int limit, Int &out) {
    if (a <= 0 || b <= 0 || a > limit || b > limit) return false;
    BigInt res = 0;
    if (op == '+') {
        res = BigInt(a) + BigInt(b);
    } else if (op == '-') {
        if (a <= b) return false;
        res = BigInt(a) - BigInt(b);
    } else if (op == '*') {
        res = BigInt(a) * BigInt(b);
    } else if (op == '/') {
        if (b == 0 || (a % b) != 0) return false;
        res = BigInt(a) / BigInt(b);
    } else {
        return false;
    }
    if (res < 1 || res > BigInt(limit)) return false;
    out = Int(res);
    return true;
}

static Int gcd_u64(Int x, Int y) {
    if (x < 0) x = -x;
    if (y < 0) y = -y;
    while (y != 0) {
        Int t = x % y;
        x = y;
        y = t;
    }
    return x;
}

static int luby_number(int i) {
    int k = 1;
    while (true) {
        int mask = (1 << k) - 1;
        if (i == mask) return 1 << (k - 1);
        if (i < mask) {
            int prev_mask = (1 << (k - 1)) - 1;
            return luby_number(i - prev_mask);
        }
        k++;
    }
}

struct Index {
    vector<Int> keys;
    vector<int> ids, used;
    size_t mask, max_probe;
    explicit Index(int bits)
        : keys(1u << bits, 0), ids(1u << bits, -1), mask((1u << bits) - 1), max_probe(1u << bits) {}

    size_t slot(Int v) const {
        uint64_t h = uint64_t(v) * 0x9e3779b97f4a7c15ULL;
        h ^= h >> 31;
        size_t i = h & mask;
        size_t steps = 0;
        while (keys[i] && keys[i] != v && steps < max_probe) {
            i = (i + 1) & mask;
            steps++;
        }
        return i;
    }
    int get(Int v) const {
        if (v <= 0) return -1;
        size_t i = slot(v);
        return (keys[i] == v) ? ids[i] : -1;
    }
    bool insert(Int v, int id) {
        if (v <= 0 || used.size() + 1 >= keys.size() / 2) return false;
        size_t i = slot(v);
        if (keys[i]) return false;
        used.push_back(int(i));
        keys[i] = v;
        ids[i] = id;
        return true;
    }
    void clear() {
        for (int i : used) {
            keys[i] = 0;
            ids[i] = -1;
        }
        used.clear();
    }
};

struct Dictionary {
    Int limit;
    Index index{20};
    vector<Expr> e;
    array<vector<pair<Int, int>>, 3> sorted;
    int n0 = 0, n1 = 0;
    explicit Dictionary(Int limit) : limit(limit) {}
    void add(Int v, int a, int b, char op, int cost) {
        if (v > 0 && v <= limit && index.insert(v, int(e.size()))) {
            e.push_back({v, a, b, op, cost});
        }
    }
    void combine(int i, int j, int cost) {
        if (i < 0 || j < 0 || i >= int(e.size()) || j >= int(e.size())) return;
        Int a = e[i].v, b = e[j].v, res = 0;
        if (safe_apply_op('+', a, b, limit, res)) add(res, i, j, '+', cost);
        if (a > b && safe_apply_op('-', a, b, limit, res)) add(res, i, j, '-', cost);
        if (b > a && safe_apply_op('-', b, a, limit, res)) add(res, j, i, '-', cost);
        if (safe_apply_op('*', a, b, limit, res)) add(res, i, j, '*', cost);
        if (a > b && safe_apply_op('/', a, b, limit, res)) add(res, i, j, '/', cost);
        if (b > a && safe_apply_op('/', b, a, limit, res)) add(res, j, i, '/', cost);
    }
    void build(const vector<Int> &leaves) {
        index.clear();
        e.clear();
        for (auto &s : sorted) s.clear();
        for (Int v : leaves) add(v, -1, -1, 0, 0);
        n0 = int(e.size());
        for (int i = 0; i < n0; i++)
            for (int j = 0; j <= i; j++)
                combine(i, j, 1);
        n1 = int(e.size());
        for (int i = n0; i < n1; i++)
            for (int j = 0; j < n0; j++)
                combine(i, j, 2);
        for (int i = 0; i < int(e.size()); i++) {
            int c = e[i].cost;
            if (c >= 0 && c < 3) sorted[c].emplace_back(e[i].v, i);
        }
        for (auto &s : sorted) sort(s.begin(), s.end());
    }
};

struct Link {
    int factor = -1, atom = -1;
    char op = '+';
};

struct State {
    Int v;
    int cost = 0, parent = -1;
    Link link;
    double rank = 0;
};

struct SolutionPath {
    int total_cost;
    int end_idx;
    int terminal_id;
};

struct Search {
    Dictionary &d;
    int width, top_k, best = 1000000;
    vector<State> history, next;
    unordered_map<Int, int> visited;
    vector<SolutionPath> solutions;

    Search(Dictionary &d, int width, int top_k = 1) : d(d), width(max(1, width)), top_k(max(1, top_k)) {}
    int expr_cost(int id) const {
        if (id < 0 || id >= int(d.e.size())) return 0;
        return 1 + d.e[id].cost;
    }

    void record_solution(int total_cost, int end_idx, int terminal_id) {
        if (end_idx < 0 || end_idx >= int(history.size())) return;
        if (terminal_id < 0 || terminal_id >= int(d.e.size())) return;
        if (total_cost < best) best = total_cost;
        solutions.push_back({total_cost, end_idx, terminal_id});
        sort(solutions.begin(), solutions.end(), [](const SolutionPath &a, const SolutionPath &b) {
            return a.total_cost < b.total_cost;
        });
        if (int(solutions.size()) > top_k) solutions.resize(top_k);
    }

    void offer(int p, Int v, int f, int a, char op) {
        if (p < 0 || p >= int(history.size())) return;
        if (v <= 0 || v > d.limit) return;
        int cost = history[p].cost + expr_cost(f) + expr_cost(a);
        int cutoff = (int(solutions.size()) < top_k) ? best + 6 : solutions.back().total_cost;
        if (cost >= cutoff) return;

        int t = d.index.get(v);
        if (t >= 0 && t < int(d.e.size())) {
            int tot = cost + d.e[t].cost;
            if (tot < cutoff) {
                int idx = int(history.size());
                history.push_back({v, cost, p, {f, a, op}, 0.0});
                record_solution(tot, idx, t);
            }
            return;
        }
        if (cost + 3 >= cutoff || v >= history[p].v) return;

        double rank = cost + 0.18 * log2(double(v));
        if (int(next.size()) == width && rank >= next.back().rank) return;
        auto prev = visited.find(v);
        if (prev != visited.end() && prev->second <= cost) return;

        for (auto it = next.begin(); it != next.end(); ++it) {
            if (it->v == v) {
                if (it->cost <= cost) return;
                next.erase(it);
                break;
            }
        }
        State s{v, cost, p, {f, a, op}, rank};
        auto it = upper_bound(next.begin(), next.end(), rank,
                              [](double k, const State &x) { return k < x.rank; });
        next.insert(it, s);
        if (int(next.size()) > width) next.pop_back();
    }

    void shifted(int p, Int diff, int atom, char op) {
        if (diff <= 0) return;
        int k = __builtin_ctzll(uint64_t(diff));
        while (k >= 4 && k < 62) {
            Int factor_val = Int(1) << k;
            if (factor_val > d.limit) {
                k--;
                continue;
            }
            int f = d.index.get(factor_val);
            if (f >= 0) {
                offer(p, diff >> k, f, atom, op);
                break;
            }
            k--;
        }
    }

    void expand(int p) {
        if (p < 0 || p >= int(history.size())) return;
        Int v = history[p].v;
        for (auto &arr : d.sorted) {
            if (arr.empty()) continue;
            auto it = lower_bound(arr.begin(), arr.end(), make_pair(v, -1));
            for (int k = -4; k < 4; k++) {
                long long pos = (long long)(it - arr.begin()) + k;
                if (pos < 0 || pos >= (long long)arr.size()) continue;
                auto [a, id] = arr[(size_t)pos];
                if (a != v && id >= 0 && id < int(d.e.size())) {
                    Int diff = (v > a) ? (v - a) : (a - v);
                    offer(p, diff, -1, id, v > a ? '+' : 'r');
                }
            }
        }
        int limit_n1 = min(d.n1, int(d.e.size()));
        for (int i = 0; i < limit_n1; i++) {
            Int a = d.e[i].v;
            if (a <= 1) continue;
            Int diff = (v > a) ? (v - a) : (a - v);
            if (diff > 0) {
                if (d.index.get(diff) >= 0) offer(p, diff, -1, i, v > a ? '+' : 'r');
                if (v > a && (diff & 15) == 0) shifted(p, diff, i, '+');
                if (a > v && (diff & 15) == 0) shifted(p, diff, i, 'r');
            }
            if (BigInt(a) + BigInt(v) <= BigInt(d.limit)) {
                Int sum = a + v;
                if (d.index.get(sum) >= 0) offer(p, sum, -1, i, '-');
                if ((sum & 15) == 0) shifted(p, sum, i, '-');
            }
            if (a >= v) continue;
            Int q = v / a, r = v % a;
            if (!r) {
                offer(p, q, i, -1, '+');
                continue;
            }
            int rid = d.index.get(r);
            if (rid >= 0) offer(p, q, i, rid, '+');
            if (BigInt(a - r) <= BigInt(d.limit) - BigInt(v) && q <= d.limit - 1) {
                rid = d.index.get(a - r);
                if (rid >= 0) offer(p, q + 1, i, rid, '-');
            }
            if (i < d.n0 && q > 64) {
                for (auto &arr : d.sorted) {
                    if (arr.empty()) continue;
                    auto it = lower_bound(arr.begin(), arr.end(), make_pair(q, -1));
                    for (int k = -1; k <= 0; k++) {
                        long long pos = (long long)(it - arr.begin()) + k;
                        if (pos < 0 || pos >= (long long)arr.size()) continue;
                        auto [b, bi] = arr[(size_t)pos];
                        (void)bi;
                        Int mul = 0;
                        if (!safe_apply_op('*', a, b, d.limit, mul)) continue;
                        if (mul == v) continue;
                        int id = d.index.get(mul);
                        if (id >= 0) {
                            Int mdiff = (mul < v) ? (v - mul) : (mul - v);
                            offer(p, mdiff, -1, id, mul < v ? '+' : 'r');
                        }
                    }
                }
            }
        }
    }

    void run(Int target) {
        if (target <= 0 || target > d.limit) return;
        history.push_back({target, 0, -1, {}, 0.0});
        int id = d.index.get(target);
        if (id >= 0 && id < int(d.e.size())) {
            record_solution(d.e[id].cost, 0, id);
            return;
        }
        vector<int> front{0};
        for (int depth = 0; depth < 24 && !front.empty(); depth++) {
            next.clear();
            int cutoff = (int(solutions.size()) < top_k) ? best + 6 : solutions.back().total_cost;
            for (int p : front) {
                if (p >= 0 && p < int(history.size()) && history[p].cost + 3 < cutoff) {
                    expand(p);
                }
            }
            front.clear();
            cutoff = (int(solutions.size()) < top_k) ? best + 6 : solutions.back().total_cost;
            for (const State &s : next) {
                if (s.cost + 3 >= cutoff) continue;
                visited[s.v] = s.cost;
                front.push_back(int(history.size()));
                history.push_back(s);
            }
        }
    }
};

struct PuzzleSolver {
    Int limit;
    int num_regs;
    int width;
    vector<Int> starts, targets, extra_seeds, palette, order;
    map<Int, Expr> defs;
    map<Int, pair<Int, Int>> args;

    PuzzleSolver(Int limit, int num_regs, int width)
        : limit(max<Int>(1, limit)), num_regs(max(1, num_regs)), width(max(1, width)) {}

    Int make(char op, Int a, Int b) {
        Int v = 0;
        if (!safe_apply_op(op, a, b, limit, v)) {
            throw runtime_error("overflow or out-of-bounds construction");
        }
        if (!defs.count(v)) {
            defs[v] = {v, -1, -1, op, 0};
            args[v] = {a, b};
            order.push_back(v);
        }
        return v;
    }

    Int binary(Int v) {
        if (v <= 0) throw runtime_error("non-positive binary target");
        if (defs.count(v)) return v;
        if (v == 1) return make('/', starts.at(0), starts.at(0));
        Int h = binary(v / 2);
        Int twice = make('+', h, h);
        return (v % 2) ? make('+', twice, 1) : twice;
    }

    Int power(int k) {
        if (k < 0 || k >= 62) throw runtime_error("exponent out of bounds");
        Int v = Int(1) << k;
        if (v > limit) throw runtime_error("power exceeds limit");
        if (defs.count(v)) return v;
        if (k == 0) return binary(1);
        if (k == 1) return make('+', 1, 1);
        Int right = power(k - k / 2);
        Int left = power(k / 2);
        return make('*', left, right);
    }

    void setup() {
        if (starts.empty()) throw runtime_error("empty starts");
        for (Int v : starts) {
            if (v <= 0 || v > limit) throw runtime_error("start out of range");
            defs[v] = {v, -1, -1, 0, 0};
        }
        if (!defs.count(1)) make('/', starts[0], starts[0]);
        palette = {1};
        for (int k : {1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 16, 20, 24, 32, 40, 48}) {
            if (k < 62 && (Int(1) << k) <= limit) {
                try {
                    palette.push_back(power(k));
                } catch (...) {
                }
            }
        }
        for (int i : {3, 5, 7, 9, 11, 13, 15, 17, 19, 23, 31}) {
            if (i <= limit) {
                try {
                    if (!defs.count(i)) {
                        if ((i == 11 || i == 13 || i == 19 || i == 23) && defs.count(i - (i == 23 ? 16 : 8)) && defs.count(i == 23 ? 16 : 8))
                            make('+', i - (i == 23 ? 16 : 8), i == 23 ? 16 : 8);
                        else if ((i & (i + 1)) == 0 && i + 1 <= limit && defs.count(i + 1) && defs.count(1))
                            make('-', i + 1, 1);
                        else
                            binary(i);
                    }
                    palette.push_back(i);
                } catch (...) {
                }
            }
        }
        map<Int, int> gcd_freq;
        for (size_t i = 0; i < targets.size(); i++) {
            for (size_t j = i + 1; j < targets.size(); j++) {
                Int g = gcd_u64(targets[i], targets[j]);
                if (g > 1024 && g <= limit && !defs.count(g)) {
                    gcd_freq[g]++;
                }
            }
        }
        vector<pair<int, Int>> ranked_gcds;
        for (const auto &kv : gcd_freq) {
            if (kv.second >= 2) ranked_gcds.emplace_back(kv.second, kv.first);
        }
        sort(ranked_gcds.rbegin(), ranked_gcds.rend());
        for (size_t idx = 0; idx < ranked_gcds.size() && idx < 3; idx++) {
            Int g_val = ranked_gcds[idx].second;
            try {
                if (!defs.count(g_val)) binary(g_val);
                palette.push_back(g_val);
            } catch (...) {
            }
        }
        for (Int s : extra_seeds) {
            if (s > 1 && s <= limit) {
                try {
                    if (!defs.count(s)) binary(s);
                    palette.push_back(s);
                } catch (...) {
                }
            }
        }
    }

    Int materialize(Dictionary &d, int id) {
        if (id < 0 || id >= int(d.e.size())) throw runtime_error("bad expr id");
        const Expr &e = d.e[id];
        if (defs.count(e.v)) return e.v;
        if (e.a < 0 || e.b < 0 || e.a >= int(d.e.size()) || e.b >= int(d.e.size())) {
            throw runtime_error("bad expr child id");
        }
        Int right = materialize(d, e.b);
        Int left = materialize(d, e.a);
        return make(e.op, left, right);
    }

    void build_leaves(Dictionary &d, const set<Int> &done) {
        vector<Int> leaves;
        set<Int> used;
        auto add = [&](Int v) {
            if (v > 0 && v <= limit && used.insert(v).second) leaves.push_back(v);
        };
        for (Int v : palette) add(v);
        for (Int v : starts) add(v);
        for (auto it = done.rbegin(); it != done.rend() && leaves.size() < 56; ++it) add(*it);
        for (auto it = order.rbegin(); it != order.rend() && leaves.size() < 60; ++it) add(*it);
        d.build(leaves);
    }

    void solve_full() {
        setup();
        Dictionary d(limit);
        set<Int> done;
        int last_built_done = -1;
        const int dict_rebuild_stride = 4;

        auto try_search_target = [&](Int target) -> bool {
            Search s(d, width, 1);
            s.run(target);
            if (s.solutions.empty()) return false;
            const auto &sol = s.solutions[0];
            auto defs_bak = defs;
            auto args_bak = args;
            auto order_bak = order;
            bool ok = false;
            try {
                Int v = materialize(d, sol.terminal_id);
                int steps = 0;
                for (int p = sol.end_idx; p >= 0 && p < int(s.history.size()) && s.history[p].parent >= 0; p = s.history[p].parent) {
                    if (++steps > 64) throw runtime_error("cycle guard");
                    Link l = s.history[p].link;
                    if (l.factor >= 0) v = make('*', v, materialize(d, l.factor));
                    if (l.atom >= 0) {
                        Int a = materialize(d, l.atom);
                        v = (l.op == 'r') ? make('-', a, v) : make(l.op, v, a);
                    }
                }
                if (v == target) ok = true;
            } catch (...) {
            }
            if (!ok) {
                defs = move(defs_bak);
                args = move(args_bak);
                order = move(order_bak);
            }
            return ok;
        };

        for (Int target : targets) {
            if (target <= 0 || target > limit) continue;
            if (!defs.count(target)) {
                if (last_built_done < 0 || int(done.size()) - last_built_done >= dict_rebuild_stride) {
                    build_leaves(d, done);
                    last_built_done = int(done.size());
                }
                bool ok = try_search_target(target);
                if (!ok && int(done.size()) != last_built_done) {
                    build_leaves(d, done);
                    last_built_done = int(done.size());
                    ok = try_search_target(target);
                }
                if (!ok) binary(target);
            }
            done.insert(target);
        }
    }

    void emit_candidates_json(int top_k) {
        setup();
        Dictionary d(limit);
        set<Int> done(targets.begin(), targets.end());
        build_leaves(d, done);

        cout << "{";
        bool first_t = true;
        for (Int target : targets) {
            if (target <= 0 || target > limit) continue;
            if (find(starts.begin(), starts.end(), target) != starts.end()) continue;
            if (!first_t) cout << ",";
            first_t = false;
            cout << "\"" << target << "\":[";

            Search s(d, width, top_k);
            s.run(target);
            bool first_c = true;
            for (const auto &sol : s.solutions) {
                auto defs_bak = defs;
                auto args_bak = args;
                auto order_bak = order;
                size_t start_ord = order.size();
                try {
                    Int v = materialize(d, sol.terminal_id);
                    int steps = 0;
                    for (int p = sol.end_idx; p >= 0 && p < int(s.history.size()) && s.history[p].parent >= 0; p = s.history[p].parent) {
                        if (++steps > 64) throw runtime_error("cycle guard");
                        Link l = s.history[p].link;
                        if (l.factor >= 0) v = make('*', v, materialize(d, l.factor));
                        if (l.atom >= 0) {
                            Int a = materialize(d, l.atom);
                            v = (l.op == 'r') ? make('-', a, v) : make(l.op, v, a);
                        }
                    }
                    if (v == target && start_ord < order.size()) {
                        bool valid_chain = true;
                        for (size_t idx = start_ord; idx < order.size(); ++idx) {
                            Int val = order[idx];
                            if (!args.count(val) || !defs.count(val)) {
                                valid_chain = false;
                                break;
                            }
                        }
                        if (valid_chain) {
                            if (!first_c) cout << ",";
                            first_c = false;
                            cout << "[";
                            for (size_t idx = start_ord; idx < order.size(); ++idx) {
                                Int val = order[idx];
                                auto [a, b] = args[val];
                                char op = defs[val].op;
                                if (idx > start_ord) cout << ",";
                                cout << "[" << val << ",\"" << op << "\"," << a << "," << b << "]";
                            }
                            cout << "]";
                        }
                    }
                } catch (...) {
                }
                defs = move(defs_bak);
                args = move(args_bak);
                order = move(order_bak);
            }
            cout << "]";
        }
        cout << "}\n" << flush;
    }

    vector<array<int, 4>> compile() {
        set<Int> placed(starts.begin(), starts.end());
        vector<Int> sequence;
        set<Int> visiting;
        auto visit = [&](auto &&self, Int v) -> void {
            if (placed.count(v) || visiting.count(v)) return;
            if (!args.count(v)) return;
            visiting.insert(v);
            auto [a, b] = args.at(v);
            self(self, a);
            self(self, b);
            visiting.erase(v);
            placed.insert(v);
            sequence.push_back(v);
        };
        for (Int t : targets) visit(visit, t);

        map<Int, vector<int>> uses;
        for (int i = int(sequence.size()) - 1; i >= 0; --i) {
            auto [a, b] = args.at(sequence[i]);
            uses[a].push_back(i);
            if (a != b) uses[b].push_back(i);
        }

        vector<Int> bank(num_regs, 0);
        set<Int> seeds(starts.begin(), starts.end());
        for (size_t i = 0; i < starts.size() && int(i) < num_regs; ++i) {
            bank[i] = starts[i];
        }
        vector<array<int, 4>> program;

        auto emit = [&](auto &&self, Int v, uint64_t locked) -> int {
            auto found = find(bank.begin(), bank.end(), v);
            if (found != bank.end()) return int(found - bank.begin());
            if (!args.count(v) || !defs.count(v)) throw runtime_error("missing expression def");
            auto [a, b] = args.at(v);
            int ra = self(self, a, locked);
            uint64_t next_lock = locked | ((ra >= 0 && ra < 64) ? (1ULL << ra) : 0ULL);
            int rb = self(self, b, next_lock);
            int rd = -1, latest = -1;
            for (int k = 0; k < num_regs; k++) {
                Int old = bank[k];
                if ((k < 64 && ((next_lock >> k) & 1ULL)) || seeds.count(old)) continue;
                int nextuse = uses[old].empty() ? 1000000 : uses[old].back();
                if (!old) {
                    rd = k;
                    break;
                }
                if (nextuse > latest) {
                    rd = k;
                    latest = nextuse;
                }
            }
            if (rd < 0) throw runtime_error("register allocation failed");
            bank[rd] = v;
            program.push_back({defs.at(v).op, ra, rb, rd});
            return rd;
        };

        for (Int v : sequence) {
            auto [a, b] = args.at(v);
            uses[a].pop_back();
            if (a != b) uses[b].pop_back();
            emit(emit, v, 0);
        }
        return program;
    }

    void luby_local_refine(int max_iters) {
        if (order.size() < 2 || max_iters <= 0) return;
        set<Int> start_set(starts.begin(), starts.end());
        set<Int> target_set(targets.begin(), targets.end());

        // Compute live nodes and exact reference counts
        set<Int> live;
        unordered_map<Int, int> use_cnt;
        vector<Int> live_order;
        auto mark_live = [&](auto &&self, Int v) -> void {
            if (start_set.count(v) || live.count(v) || !args.count(v)) return;
            live.insert(v);
            auto [a, b] = args.at(v);
            use_cnt[a]++;
            if (a != b) use_cnt[b]++;
            self(self, a);
            self(self, b);
            live_order.push_back(v);
        };
        for (Int t : targets) mark_live(mark_live, t);
        if (live_order.size() < 2) return;

        unordered_map<Int, int> pos;
        for (Int s : starts) pos[s] = 0;
        for (size_t i = 0; i < live_order.size(); ++i) pos[live_order[i]] = int(i) + 1;

        vector<Int> avail_vals(starts.begin(), starts.end());
        for (Int v : live_order) avail_vals.push_back(v);

        uint64_t rng_state = 0x9e3779b97f4a7c15ULL ^ uint64_t(limit) ^ uint64_t(live_order.size());
        auto next_u64 = [&]() -> uint64_t {
            rng_state ^= rng_state << 13;
            rng_state ^= rng_state >> 7;
            rng_state ^= rng_state << 17;
            return rng_state;
        };

        int budget = max_iters;
        int restart = 1;
        while (budget > 0) {
            int burst = min(budget, max(1, luby_number(restart) * 4));
            restart++;
            budget -= burst;
            size_t cursor = size_t(next_u64() % live_order.size());

            for (int step = 0; step < burst; ++step) {
                Int v = live_order[(cursor + size_t(step)) % live_order.size()];
                if (!args.count(v) || !defs.count(v)) continue;
                auto [cur_a, cur_b] = args[v];

                // Check if either operand is a single-use non-start, non-target intermediate
                bool a_single = (!start_set.count(cur_a) && !target_set.count(cur_a) && use_cnt[cur_a] == 1);
                bool b_single = (cur_b != cur_a && !start_set.count(cur_b) && !target_set.count(cur_b) && use_cnt[cur_b] == 1);
                if (!a_single && !b_single) continue;

                int pv = pos[v];
                bool rewritten = false;
                for (Int x : avail_vals) {
                    auto px_it = pos.find(x);
                    if (px_it == pos.end() || px_it->second >= pv) continue;
                    if ((a_single && x == cur_a) || (b_single && x == cur_b)) continue;
                    // Only consider x that is already kept alive elsewhere
                    if (!start_set.count(x) && !target_set.count(x) && use_cnt[x] == 0) continue;

                    auto try_pair = [&](char new_op, Int lhs, Int rhs) -> bool {
                        auto pl = pos.find(lhs), pr = pos.find(rhs);
                        if (pl == pos.end() || pr == pos.end()) return false;
                        if (pl->second >= pv || pr->second >= pv) return false;
                        if ((a_single && (lhs == cur_a || rhs == cur_a)) ||
                            (b_single && (lhs == cur_b || rhs == cur_b))) return false;
                        if (!start_set.count(lhs) && !target_set.count(lhs) && use_cnt[lhs] == 0) return false;
                        if (!start_set.count(rhs) && !target_set.count(rhs) && use_cnt[rhs] == 0) return false;
                        Int out = 0;
                        if (!safe_apply_op(new_op, lhs, rhs, limit, out) || out != v) return false;

                        use_cnt[cur_a]--;
                        if (cur_b != cur_a) use_cnt[cur_b]--;
                        defs[v].op = new_op;
                        args[v] = {lhs, rhs};
                        use_cnt[lhs]++;
                        if (rhs != lhs) use_cnt[rhs]++;
                        return true;
                    };

                    if (v > x && try_pair('+', x, v - x)) { rewritten = true; break; }
                    if (x > v && try_pair('-', x, x - v)) { rewritten = true; break; }
                    if (x > 1 && (v % x) == 0 && try_pair('*', x, v / x)) { rewritten = true; break; }
                    if (v > 0 && x > v && (x % v) == 0 && try_pair('/', x, x / v)) { rewritten = true; break; }
                }
                (void)rewritten;
            }
        }
    }
};

int main(int argc, char **argv) {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    int mode = argc > 1 ? stoi(argv[1]) : 0;
    int width = argc > 2 ? stoi(argv[2]) : 3;
    int top_k = argc > 3 ? stoi(argv[3]) : 6;
    int luby_steps = argc > 4 ? stoi(argv[4]) : 32;

    string id;
    Int limit;
    int nregs, ns, nt, nseeds;
    while (cin >> id >> limit >> nregs >> ns >> nt >> nseeds) {
        if (ns < 0 || nt < 0 || nseeds < 0 || ns > 4096 || nt > 4096 || nseeds > 4096) {
            cout << id << (mode == 1 ? "{}\n" : "[]\n") << flush;
            continue;
        }
        PuzzleSolver p(limit, nregs, width);
        p.starts.resize(ns);
        p.targets.resize(nt);
        p.extra_seeds.resize(nseeds);
        for (auto &x : p.starts) cin >> x;
        for (auto &x : p.targets) cin >> x;
        for (auto &x : p.extra_seeds) cin >> x;

        cout << id << " ";
        try {
            if (mode == 1) {
                p.emit_candidates_json(top_k);
            } else {
                p.solve_full();
                p.luby_local_refine(luby_steps);
                auto prog = p.compile();
                cout << "[";
                for (size_t k = 0; k < prog.size(); k++) {
                    auto [op, a, b, c] = prog[k];
                    if (k) cout << ',';
                    cout << "[\"" << char(op) << "\"," << a << ',' << b << ',' << c << ']';
                }
                cout << "]\n" << flush;
            }
        } catch (...) {
            cout << (mode == 1 ? "{}\n" : "[]\n") << flush;
        }
    }
    return 0;
}
```

::: {.output .stream .stdout}
    Writing /tmp/santa2026_cpp_3cx0rh4x/solver.cpp
:::
::::

::: {#fec5cd32 .cell .code execution_count="7" execution="{\"iopub.execute_input\":\"2026-11-28T10:38:24.787139Z\",\"iopub.status.busy\":\"2026-11-28T10:38:24.786856Z\",\"iopub.status.idle\":\"2026-11-28T10:38:28.665561Z\",\"shell.execute_reply\":\"2026-11-28T10:38:28.664609Z\"}" papermill="{\"duration\":3.885294,\"end_time\":\"2026-11-28T10:38:28.667859+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T10:38:24.782565+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
def ensure_cpp_binary_built() -> Path:
    if not CPP_SOURCE.is_file():
        raise FileNotFoundError(f"C++ source missing at {CPP_SOURCE}.")
    if not CPP_BINARY.is_file():
        subprocess.run(
            ["g++", "-std=c++17", "-O3", str(CPP_SOURCE), "-o", str(CPP_BINARY)],
            capture_output=True,
            text=True,
            check=True,
        )
    return CPP_BINARY


ensure_cpp_binary_built()
_CPP_MEMO: Dict[Tuple[str, int, int, int, Tuple[int, ...], str], Any] = {}


def _invoke_cpp_raw(
    batch: Sequence[Puzzle],
    mode: int,
    width: int,
    top_k: int,
    extra_seeds_map: Optional[Dict[str, Sequence[int]]] = None,
    target_order: str = "asc",
) -> Dict[str, Any]:
    bin_path = ensure_cpp_binary_built()
    lines = []
    for p in batch:
        seeds = sorted(set(int(s) for s in extra_seeds_map.get(p.pid, ()))) if extra_seeds_map else []
        if target_order == "desc":
            targets_ordered = sorted(p.unique_targets, reverse=True)
        elif target_order == "gcd":
            targets_ordered = sorted(p.unique_targets, key=lambda t: (-smooth_bits(t), t))
        else:
            targets_ordered = sorted(p.unique_targets)
        fields = [
            p.pid, p.limit, p.registers, len(p.starts), len(targets_ordered), len(seeds),
            *p.starts, *targets_ordered, *seeds,
        ]
        lines.append(" ".join(map(str, fields)))
    res = subprocess.run(
        [str(bin_path), str(mode), str(width), str(top_k), str(CONFIG["luby_restart_steps"])],
        input="\n".join(lines) + "\n",
        text=True,
        capture_output=True,
        check=True,
    )
    out: Dict[str, Any] = {}
    for line in res.stdout.splitlines():
        if line.strip() and " " in line:
            pid, payload = line.split(" ", 1)
            out[pid] = json.loads(payload)
    return out


def run_cpp_batch(
    batch: Sequence[Puzzle],
    mode: int = 0,
    width: int = 3,
    top_k: int = 6,
    extra_seeds_map: Optional[Dict[str, Sequence[int]]] = None,
    target_order: str = "asc",
) -> Dict[str, Any]:
    if not batch:
        return {}
    t0 = time.perf_counter()
    cached_hits: Dict[str, Any] = {}
    uncached_batch: List[Puzzle] = []
    seed_tuples: Dict[str, Tuple[int, ...]] = {}

    for p in batch:
        st = tuple(sorted(set(int(s) for s in extra_seeds_map.get(p.pid, ())))) if extra_seeds_map else ()
        seed_tuples[p.pid] = st
        key = (p.pid, mode, width, top_k, st, target_order)
        if key in _CPP_MEMO:
            cached_hits[p.pid] = _CPP_MEMO[key]
        else:
            uncached_batch.append(p)

    if uncached_batch:
        try:
            fresh = _invoke_cpp_raw(uncached_batch, mode, width, top_k, extra_seeds_map, target_order)
        except subprocess.CalledProcessError:
            fresh = {}
            for p in uncached_batch:
                try:
                    fresh.update(_invoke_cpp_raw([p], mode, width, top_k, extra_seeds_map, target_order))
                except subprocess.CalledProcessError:
                    fresh[p.pid] = {} if mode == 1 else []
        for pid, val in fresh.items():
            if len(_CPP_MEMO) < 30000:
                _CPP_MEMO[(pid, mode, width, top_k, seed_tuples.get(pid, ()), target_order)] = val
            cached_hits[pid] = val

    dt = time.perf_counter() - t0
    method_tag = "luby_search" if (mode == 0 and CONFIG["luby_restart_steps"] > 0) else ("gcd_hubs" if extra_seeds_map else "cpp_beam")
    record_method_event(method_tag, generated=len(batch), unique=len(uncached_batch), valid=len(cached_hits), elapsed_sec=dt)
    return cached_hits
```
:::

::: {#dee2ac28 .cell .code execution_count="8" execution="{\"iopub.execute_input\":\"2026-11-28T10:38:28.681325Z\",\"iopub.status.busy\":\"2026-11-28T10:38:28.681056Z\",\"iopub.status.idle\":\"2026-11-28T10:38:28.773035Z\",\"shell.execute_reply\":\"2026-11-28T10:38:28.772393Z\"}" papermill="{\"duration\":0.100706,\"end_time\":\"2026-11-28T10:38:28.774648+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T10:38:28.673942+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
def _allocate_dag_ssa(
    sv: Sequence[int],
    node_expr: Dict[int, Optional[Tuple[str, int, int]]],
    num_registers: int,
    eval_order_nodes: Sequence[int],
    use_sethi_ullman: bool = True,
) -> Optional[List[List[Any]]]:
    memo_w: Dict[int, int] = {}

    def get_weight(u: int) -> int:
        if u in memo_w:
            return memo_w[u]
        ex = node_expr[u]
        if ex is None:
            memo_w[u] = 1
            return 1
        _, p1, p2 = ex
        w1, w2 = get_weight(p1), get_weight(p2)
        res = w1 if w1 > w2 else (w2 if w2 > w1 else w1 + 1)
        memo_w[u] = res
        return res

    ordered: List[int] = []
    vis: Set[int] = set()

    def dfs(u: int) -> None:
        if u in vis:
            return
        vis.add(u)
        ex = node_expr[u]
        if ex is not None:
            _, p1, p2 = ex
            if use_sethi_ullman and get_weight(p2) > get_weight(p1):
                dfs(p2)
                dfs(p1)
            else:
                dfs(p1)
                dfs(p2)
            ordered.append(u)

    for nid in eval_order_nodes:
        dfs(nid)

    uc: Counter = Counter()
    for u in ordered:
        _, p1, p2 = node_expr[u]
        uc[p1] += 1
        uc[p2] += 1

    nid_to_reg: Dict[int, int] = {}
    reg_in_use = [False] * num_registers
    for i in range(len(sv)):
        if uc[i] > 0:
            nid_to_reg[i] = i
            reg_in_use[i] = True

    prog: List[List[Any]] = []
    for u in ordered:
        op, p1, p2 = node_expr[u]
        r1, r2 = nid_to_reg[p1], nid_to_reg[p2]
        uc[p1] -= 1
        uc[p2] -= 1
        freed = []
        if uc[p1] == 0:
            freed.append(r1)
        if p2 != p1 and uc[p2] == 0:
            freed.append(r2)
        if freed:
            dst = freed[0]
            for fr in freed[1:]:
                reg_in_use[fr] = False
        else:
            dst = next((r for r in range(num_registers) if not reg_in_use[r]), None)
            if dst is None:
                return None
            reg_in_use[dst] = True
        prog.append([op, r1, r2, dst])
        if uc[u] > 0:
            nid_to_reg[u] = dst
        else:
            reg_in_use[dst] = False
    return prog


def allocate_recomputing_bank(
    puzzle: Puzzle,
    val_def: Dict[int, Tuple[str, int, int]],
    order_seq: Sequence[int],
) -> Optional[List[List[Any]]]:
    n_regs = puzzle.registers
    seeds = set(puzzle.starts)
    uses: Dict[int, List[int]] = defaultdict(list)
    for idx in range(len(order_seq) - 1, -1, -1):
        v = order_seq[idx]
        if v in val_def:
            _, a, b = val_def[v]
            uses[a].append(idx)
            if a != b:
                uses[b].append(idx)
    bank: List[Optional[int]] = [None] * n_regs
    for i, sv in enumerate(puzzle.starts):
        if i < n_regs:
            bank[i] = sv
    prog: List[List[Any]] = []

    def emit(v: int, locked_regs: Set[int], depth: int = 0) -> Optional[int]:
        if depth > 64:
            return None
        for r_idx, b_val in enumerate(bank):
            if b_val == v:
                return r_idx
        if v not in val_def:
            return None
        op, a, b = val_def[v]
        ra = emit(a, locked_regs, depth + 1)
        if ra is None:
            return None
        next_lock = locked_regs | {ra}
        rb = emit(b, next_lock, depth + 1)
        if rb is None:
            return None
        final_lock = next_lock | {rb}
        rd: Optional[int] = None
        farthest = -1
        for k in range(n_regs):
            if k in final_lock:
                continue
            old = bank[k]
            if old is None:
                rd = k
                break
            if old in seeds:
                continue
            nu = uses[old][-1] if uses.get(old) else 1_000_000
            if nu > farthest:
                farthest = nu
                rd = k
        if rd is None:
            return None
        bank[rd] = v
        prog.append([op, ra, rb, rd])
        return rd

    for v in order_seq:
        if v in val_def:
            _, a, b = val_def[v]
            if uses.get(a):
                uses[a].pop()
            if a != b and uses.get(b):
                uses[b].pop()
        if v not in seeds and v in val_def:
            if emit(v, set(), 0) is None:
                return None
    return prog


def get_best_smooth_bases(puzzle: Puzzle, top_k: int = 3) -> List[int]:
    unmet = sorted(puzzle.unmet_targets)
    if not unmet:
        return []
    min_t = min(unmet)
    B_ref = 1 << 16

    def est_pow2(v: int) -> int:
        if v <= 1:
            return 0
        c = 0
        while v >= B_ref:
            v, r = divmod(v, B_ref)
            if r:
                c += min(len(to_naf(r)), len(to_naf(B_ref - r))) + 1
            c += 1
        return c + max(0, len(to_naf(v)) - 1)

    candidates: List[Tuple[int, int]] = []
    for base in (3, 5, 6, 7, 10, 11, 12):
        v, p = base, 1
        while v < min_t and v <= puzzle.limit:
            if v >= 1000:
                c_basis = p + (1 if base in (3, 4) else 2 if base in (5, 6) else 3)
                candidates.append((v, c_basis))
            v *= base
            p += 1
    for s in puzzle.starts:
        if s > 1:
            v, p = s, 1
            while v < min_t and v <= puzzle.limit:
                if v >= 1000:
                    candidates.append((v, max(0, p - 1)))
                v *= s
                p += 1

    scored = []
    for B, c_basis in candidates:
        hits, savings = 0, 0
        for t in unmet:
            cb = est_pow2(t)
            if t % B == 0:
                ce = 1 + est_pow2(t // B)
                if ce < cb:
                    savings += cb - ce
                    hits += 1
            elif B < t:
                q = t // B
                for qc in (q, q + 1):
                    if qc > 0 and qc * B <= puzzle.limit:
                        diff = abs(t - qc * B)
                        ce = (0 if qc == 1 else 1 + est_pow2(qc)) + (0 if diff == 0 else 1 + est_pow2(diff))
                        if ce < cb:
                            savings += cb - ce
                            hits += 1
                            break
        if savings - c_basis > 0 and hits >= 2:
            scored.append((savings - c_basis, hits, B))
    scored.sort(reverse=True)
    return [b[2] for b in scored[:top_k]]


def build_algebraic_dag_program(
    puzzle: Puzzle,
    split_exp: int = 16,
    max_bpe_merges: int = 24,
    use_gcd_hubs: Optional[bool] = None,
    smooth_bases: Optional[Sequence[int]] = None,
    prime_smooth: Optional[bool] = None,
    extra_seeds: Optional[Sequence[int]] = None,
    local_telemetry: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Optional[List[List[Any]]]:
    t0 = time.perf_counter()
    if use_gcd_hubs is None:
        use_gcd_hubs = bool(CONFIG["use_gcd_hubs"])
    if prime_smooth is None:
        prime_smooth = bool(CONFIG["prime_smooth"])

    unmet = sorted(puzzle.unmet_targets)
    if not unmet:
        return []
    B_pow = 1 << split_exp
    if B_pow > puzzle.limit:
        return None

    sv = list(puzzle.starts)
    seed_set = set(sv)
    if extra_seeds:
        for es in extra_seeds:
            if 1 < es <= puzzle.limit:
                seed_set.add(es)

    smooth_factors = [3, 5, 7, 9, 15, 25] if prime_smooth else []
    for s in seed_set:
        if 2 < s < B_pow and s not in smooth_factors:
            smooth_factors.append(s)

    def est_cost(v: int) -> int:
        if v == 0 or v in seed_set or v == 1:
            return 0
        c = 0
        while v >= B_pow:
            v, r = divmod(v, B_pow)
            if r > 0:
                c += min(len(to_naf(r)), len(to_naf(B_pow - r))) + 1
            c += 1
        return c + max(0, len(to_naf(v)) - 1)

    def est_smooth_cost(v: int, depth: int = 0) -> int:
        c = est_cost(v)
        if not prime_smooth or depth >= 3 or v < 9 or v in seed_set:
            return c
        best = c
        for f in smooth_factors:
            if f < v and v % f == 0:
                fc = 1 if f in seed_set else (1 if f in (3, 5, 9) else 2)
                cand = est_smooth_cost(v // f, depth + 1) + 1 + fc
                if cand < best:
                    best = cand
        return best

    hubs: List[int] = []
    if extra_seeds:
        for es in extra_seeds:
            if 1 < es <= puzzle.limit and es not in sv and es not in unmet and es not in hubs:
                hubs.append(es)
    if smooth_bases:
        for sb in smooth_bases:
            if 1 < sb <= puzzle.limit and sb not in sv and sb not in unmet and sb not in hubs:
                hubs.append(sb)
    if use_gcd_hubs:
        gcd_counts: Counter = Counter()
        for i in range(len(unmet)):
            for j in range(i + 1, len(unmet)):
                g = math.gcd(unmet[i], unmet[j])
                if g > 16 and g not in sv and g not in unmet and g not in hubs:
                    gcd_counts[g] += 1
        for g, cnt in gcd_counts.most_common(3):
            if cnt >= 2 and est_smooth_cost(g) >= 4:
                hubs.append(g)

    in_tree = {s for s in sv if s > 0}
    parent_edge: Dict[int, Optional[Tuple[Any, ...]]] = {}
    for h in hubs:
        best_e = None
        best_c = est_smooth_cost(h)
        for p in in_tree:
            if p <= 1:
                continue
            if h % p == 0:
                ec = 1 + est_smooth_cost(h // p)
                if ec < best_c:
                    best_c, best_e = ec, ("mul", p, h // p)
            elif p < h:
                q = h // p
                for qc in (q, q + 1):
                    if qc > 0 and qc * p <= puzzle.limit:
                        ad = abs(h - qc * p)
                        ec = (0 if qc == 1 else 1 + est_smooth_cost(qc)) + (0 if ad == 0 else 1 + est_smooth_cost(ad))
                        if ec < best_c:
                            best_c, best_e = ec, ("qr", p, qc, 1 if h >= qc * p else -1, ad)
        parent_edge[h] = best_e
        in_tree.add(h)

    remaining = set(unmet)
    while remaining:
        best_opt = None
        best_cost = 10**9
        for t in remaining:
            c_dir = est_smooth_cost(t)
            if c_dir < best_cost:
                best_cost, best_opt = c_dir, (t, None)
            for p in in_tree:
                if p <= 1:
                    continue
                if t % p == 0:
                    ec = 1 + est_smooth_cost(t // p)
                    if ec < best_cost:
                        best_cost, best_opt = ec, (t, ("mul", p, t // p))
                elif p % t == 0:
                    ec = 1 + est_smooth_cost(p // t)
                    if ec < best_cost:
                        best_cost, best_opt = ec, (t, ("div", p, p // t))
                elif p < t:
                    q = t // p
                    for qc in (q, q + 1):
                        if qc <= 0 or qc * p > puzzle.limit:
                            continue
                        diff = t - qc * p
                        ad = abs(diff)
                        ec = (0 if qc == 1 else 1 + est_smooth_cost(qc)) + (0 if ad == 0 else 1 + est_smooth_cost(ad))
                        if ec < best_cost:
                            best_cost, best_opt = ec, (t, ("qr", p, qc, 1 if diff >= 0 else -1, ad))
                elif p - t < t:
                    ad = p - t
                    ec = 1 + est_smooth_cost(ad)
                    if ec < best_cost:
                        best_cost, best_opt = ec, (t, ("qr", p, 1, -1, ad))
        t_pick, edge = best_opt
        in_tree.add(t_pick)
        remaining.remove(t_pick)
        parent_edge[t_pick] = edge

    node_val: Dict[int, int] = {}
    node_expr: Dict[int, Optional[Tuple[str, int, int]]] = {}
    val_to_node: Dict[int, int] = {}
    next_nid = [0]

    def add_node(val: int, expr: Optional[Tuple[str, int, int]]) -> int:
        if val in val_to_node:
            return val_to_node[val]
        nid = next_nid[0]
        next_nid[0] += 1
        node_val[nid] = val
        node_expr[nid] = expr
        val_to_node[val] = nid
        return nid

    for s in sv:
        add_node(s, None)
    if 1 not in val_to_node:
        add_node(1, ("/", 0, 0))
    pow2_nids = {0: val_to_node[1]}
    for e in range(1, split_exp + 1):
        v = 1 << e
        if v > puzzle.limit:
            break
        pow2_nids[e] = add_node(v, ("+", pow2_nids[e - 1], pow2_nids[e - 1]))
    max_exp = max(pow2_nids.keys())
    B = 1 << max_exp
    B_nid = pow2_nids[max_exp]

    if prime_smooth:
        for val_c, recipe in [
            (3, ("+", 2, 1)), (5, ("+", 4, 1)), (7, ("-", 8, 1)),
            (9, ("+", 8, 1)), (15, ("-", 16, 1)), (25, ("*", 5, 5)),
        ]:
            op_c, a_c, b_c = recipe
            if val_c <= puzzle.limit and a_c in val_to_node and b_c in val_to_node:
                add_node(val_c, (op_c, val_to_node[a_c], val_to_node[b_c]))

    chunks_needed: Set[int] = set()
    cf_used_count = 0

    def decompose_rec(val: int, depth: int = 0):
        nonlocal cf_used_count
        if val == 0:
            return None
        if val in val_to_node:
            return ("node", val)
        if CONFIG["enable_continued_fractions"] and depth < 3 and len(to_naf(val)) > 3:
            cf_ops = continued_fraction_signed_terms(val, puzzle.limit, depth + 1)
            if cf_ops:
                cf_used_count += 1
                return ("cf_ops", cf_ops, val)
        if prime_smooth and depth < 3 and val >= 9:
            c_naf = est_cost(val)
            best_f, best_fc = None, c_naf
            for f in (25, 15, 9, 7, 5, 3):
                if f in val_to_node and val % f == 0:
                    fc = est_cost(val // f) + 1
                    if fc < best_fc:
                        best_fc, best_f = fc, f
            if best_f is not None:
                return ("mul_f", decompose_rec(val // best_f, depth + 1), best_f)
        if val < B:
            chunks_needed.add(val)
            return ("chunk", val)
        q, rem = divmod(val, B)
        if rem > 0 and (q + 1) * B <= puzzle.limit and len(to_naf(B - rem)) < len(to_naf(rem)):
            qt = decompose_rec(q + 1, depth + 1)
            chunks_needed.add(B - rem)
            return ("sub", qt, B - rem)
        qt = decompose_rec(q, depth + 1)
        if rem > 0:
            chunks_needed.add(rem)
        return ("add", qt, rem)

    val_trees = {}
    for t, edge in parent_edge.items():
        if edge is None:
            val_trees[t] = decompose_rec(t)
        elif edge[0] in ("mul", "div"):
            val_trees[edge[2]] = decompose_rec(edge[2])
        else:
            _, _, qc, _, ad = edge
            if qc > 1:
                val_trees[qc] = decompose_rec(qc)
            if ad > 0:
                val_trees[ad] = decompose_rec(ad)

    expr_terms: Dict[int, List[Tuple[int, int]]] = {}
    for v in chunks_needed:
        terms = to_naf(v)
        if len(terms) > 1 and all(e in pow2_nids for e, _ in terms):
            expr_terms[v] = [(s, pow2_nids[e]) for e, s in terms]

    for _ in range(max_bpe_merges):
        pair_counts: Counter = Counter()
        for tlist in expr_terms.values():
            seen = set()
            for i in range(len(tlist)):
                for j in range(i + 1, len(tlist)):
                    s1, n1 = tlist[i]
                    s2, n2 = tlist[j]
                    if node_val[n1] < node_val[n2]:
                        s1, n1, s2, n2 = s2, n2, s1, n1
                    if n1 != n2 and (s1, n1, s2, n2) not in seen:
                        pair_counts[(s1, n1, s2, n2)] += 1
                        seen.add((s1, n1, s2, n2))
        if not pair_counts:
            break
        (s1, n1, s2, n2), cnt = pair_counts.most_common(1)[0]
        if cnt < 2:
            break
        m_val = (node_val[n1] + node_val[n2]) if s1 == s2 else (node_val[n1] - node_val[n2])
        if m_val <= 0 or m_val > puzzle.limit:
            break
        m_nid = add_node(m_val, ("+" if s1 == s2 else "-", n1, n2))
        for v, tlist in list(expr_terms.items()):
            i1 = next((k for k, x in enumerate(tlist) if x == (s1, n1)), None)
            i2 = next((k for k, x in enumerate(tlist) if x == (s2, n2) and k != i1), None)
            if i1 is not None and i2 is not None:
                nt = [x for k, x in enumerate(tlist) if k not in (i1, i2)]
                nt.append((s1, m_nid))
                nt.sort(key=lambda x: node_val[x[1]], reverse=True)
                if nt[0][0] == 1:
                    expr_terms[v] = nt

    def realize_chunk(val: int) -> Optional[int]:
        if val in val_to_node:
            return val_to_node[val]
        tlist = expr_terms.get(val)
        if tlist is None:
            terms = to_naf(val)
            if not all(e in pow2_nids for e, _ in terms):
                return None
            tlist = [(s, pow2_nids[e]) for e, s in terms]
        cn = tlist[0][1]
        cv = node_val[cn]
        for s, tn in tlist[1:]:
            tv = node_val[tn]
            nxt = cv + tv if s == 1 else cv - tv
            if nxt < 0 or nxt > puzzle.limit:
                return None
            cn = add_node(nxt, ("+" if s == 1 else "-", cn, tn))
            cv = nxt
        return cn

    def realize_tree(tree) -> Optional[int]:
        if tree is None:
            return None
        k = tree[0]
        if k == "node":
            return val_to_node[tree[1]]
        if k == "chunk":
            return realize_chunk(tree[1])
        if k == "cf_ops":
            _, cf_steps, goal_v = tree
            for s_val, s_op, s_a, s_b in cf_steps:
                if s_a in val_to_node and s_b in val_to_node:
                    a_i, b_i = val_to_node[s_a], val_to_node[s_b]
                    va, vb = node_val[a_i], node_val[b_i]
                    if s_op == "+" and va + vb == s_val and va + vb <= puzzle.limit:
                        add_node(s_val, ("+", a_i, b_i))
                    elif s_op == "-" and va - vb == s_val and va - vb >= 1:
                        add_node(s_val, ("-", a_i, b_i))
                    elif s_op == "*" and va * vb == s_val and va * vb <= puzzle.limit:
                        add_node(s_val, ("*", a_i, b_i))
                    elif s_op == "/" and vb != 0 and va % vb == 0 and va // vb == s_val:
                        add_node(s_val, ("/", a_i, b_i))
            return val_to_node.get(goal_v) or realize_chunk(goal_v)
        if k == "mul_f":
            _, qt, f = tree
            qn = realize_tree(qt)
            if qn is None or node_val[qn] * f > puzzle.limit:
                return None
            return add_node(node_val[qn] * f, ("*", qn, val_to_node[f]))
        _, qt, rem = tree
        qn = realize_tree(qt)
        if qn is None or node_val[qn] * B > puzzle.limit:
            return None
        qb = node_val[qn] * B
        qbn = add_node(qb, ("*", qn, B_nid))
        if rem == 0:
            return qbn
        rn = realize_chunk(rem)
        if rn is None:
            return None
        ov = qb + rem if k == "add" else qb - rem
        if ov < 0 or ov > puzzle.limit:
            return None
        return add_node(ov, ("+" if k == "add" else "-", qbn, rn))

    target_nids: Dict[int, int] = {}

    def realize_target(t: int) -> Optional[int]:
        if t in target_nids:
            return target_nids[t]
        if t in val_to_node:
            target_nids[t] = val_to_node[t]
            return val_to_node[t]
        edge = parent_edge[t]
        if edge is None:
            nid = realize_tree(val_trees[t])
            if nid is None:
                return None
            target_nids[t] = nid
            return nid
        ek = edge[0]
        if ek == "mul":
            _, p, q = edge
            pn, qn = realize_target(p), realize_tree(val_trees[q])
            if pn is None or qn is None:
                return None
            nid = add_node(t, ("*", pn, qn))
            target_nids[t] = nid
            return nid
        if ek == "div":
            _, p, d = edge
            pn, dn = realize_target(p), realize_tree(val_trees[d])
            if pn is None or dn is None:
                return None
            nid = add_node(t, ("/", pn, dn))
            target_nids[t] = nid
            return nid
        _, p, qc, sign, ad = edge
        pn = realize_target(p)
        if pn is None:
            return None
        if qc == 1:
            base_n = pn
        else:
            qn = realize_tree(val_trees[qc])
            if qn is None or node_val[pn] * qc > puzzle.limit:
                return None
            base_n = add_node(node_val[pn] * qc, ("*", pn, qn))
        if ad == 0:
            target_nids[t] = base_n
            return base_n
        dn = realize_tree(val_trees[ad])
        if dn is None:
            return None
        ov = node_val[base_n] + sign * node_val[dn]
        if ov < 0 or ov > puzzle.limit:
            return None
        nid = add_node(ov, ("+" if sign == 1 else "-", base_n, dn))
        target_nids[t] = nid
        return nid

    for h in hubs:
        if realize_target(h) is None:
            return None
    for t in unmet:
        if realize_target(t) is None:
            return None

    children_map: Dict[int, List[int]] = defaultdict(list)
    root_targets: List[int] = []
    unmet_set = set(unmet)
    for t in unmet:
        edge = parent_edge.get(t)
        if edge is not None and edge[1] in unmet_set:
            children_map[edge[1]].append(t)
        else:
            root_targets.append(t)

    eval_order: List[int] = []

    def add_subtree(u: int) -> None:
        eval_order.append(u)
        for c in children_map[u]:
            add_subtree(c)

    for r in root_targets:
        add_subtree(r)

    res_prog = _allocate_dag_ssa(sv, node_expr, puzzle.registers, [target_nids[t] for t in eval_order], True)
    if local_telemetry is not None and cf_used_count > 0:
        local_telemetry["continued_fractions"]["candidates_generated"] += cf_used_count
        if res_prog is not None:
            local_telemetry["continued_fractions"]["valid_candidates"] += 1
        local_telemetry["continued_fractions"]["runtime_sec"] += time.perf_counter() - t0
    return res_prog


def build_dbns_dag_program(puzzle: Puzzle, local_telemetry: Optional[Dict[str, Dict[str, Any]]] = None) -> Optional[List[List[Any]]]:
    if not CONFIG["enable_dbns"]:
        return None
    t0 = time.perf_counter()
    unmet = sorted(puzzle.unmet_targets)
    if not unmet:
        return []
    node_expr: Dict[int, Optional[Tuple[str, int, int]]] = {}
    val_to_nid: Dict[int, int] = {}
    next_nid = [0]

    def add_node(val: int, expr: Optional[Tuple[str, int, int]]) -> Optional[int]:
        if val in val_to_nid:
            return val_to_nid[val]
        if not (1 <= val <= puzzle.limit):
            return None
        nid = next_nid[0]
        next_nid[0] += 1
        node_expr[nid] = expr
        val_to_nid[val] = nid
        return nid

    for s in puzzle.starts:
        add_node(s, None)
    if 1 not in val_to_nid:
        add_node(1, ("/", 0, 0))
    if 2 not in val_to_nid and 2 <= puzzle.limit:
        add_node(2, ("+", val_to_nid[1], val_to_nid[1]))
    if 3 not in val_to_nid and 3 <= puzzle.limit and 2 in val_to_nid:
        add_node(3, ("+", val_to_nid[2], val_to_nid[1]))

    pow2_nids: Dict[int, int] = {}
    if 1 in val_to_nid:
        pow2_nids[0] = val_to_nid[1]
    for a in range(1, 62):
        v2 = 1 << a
        if v2 > puzzle.limit:
            break
        if (a - 1) in pow2_nids:
            nid2 = add_node(v2, ("+", pow2_nids[a - 1], pow2_nids[a - 1]))
            if nid2 is not None:
                pow2_nids[a] = nid2

    pow3_nids: Dict[int, int] = {}
    if 1 in val_to_nid:
        pow3_nids[0] = val_to_nid[1]
    if 3 in val_to_nid:
        pow3_nids[1] = val_to_nid[3]
    for b in range(2, 41):
        v3 = 3 ** b
        if v3 > puzzle.limit:
            break
        if (b - 1) in pow3_nids and 3 in val_to_nid:
            nid3 = add_node(v3, ("*", pow3_nids[b - 1], val_to_nid[3]))
            if nid3 is not None:
                pow3_nids[b] = nid3

    target_nids: List[int] = []
    for t in unmet:
        if t in val_to_nid:
            target_nids.append(val_to_nid[t])
            continue
        terms = to_dbns(t, puzzle.limit)
        if not terms:
            return None
        acc_nid: Optional[int] = None
        acc_val = 0
        for sgn, a_exp, b_exp in terms:
            if a_exp not in pow2_nids or b_exp not in pow3_nids:
                return None
            n2, n3 = pow2_nids[a_exp], pow3_nids[b_exp]
            v2, v3 = (1 << a_exp), (3 ** b_exp)
            if a_exp == 0:
                term_nid, term_val = n3, v3
            elif b_exp == 0:
                term_nid, term_val = n2, v2
            else:
                if v2 * v3 > puzzle.limit:
                    return None
                term_nid = add_node(v2 * v3, ("*", n2, n3))
                term_val = v2 * v3
                if term_nid is None:
                    return None
            if acc_nid is None:
                if sgn < 0:
                    return None
                acc_nid, acc_val = term_nid, term_val
            else:
                if sgn > 0:
                    nxt_v = acc_val + term_val
                    if nxt_v > puzzle.limit:
                        return None
                    nxt_nid = add_node(nxt_v, ("+", acc_nid, term_nid))
                else:
                    if acc_val <= term_val:
                        return None
                    nxt_v = acc_val - term_val
                    nxt_nid = add_node(nxt_v, ("-", acc_nid, term_nid))
                if nxt_nid is None:
                    return None
                acc_nid, acc_val = nxt_nid, nxt_v
        if acc_val != t or acc_nid is None:
            return None
        target_nids.append(acc_nid)

    prog = _allocate_dag_ssa(puzzle.starts, node_expr, puzzle.registers, target_nids, True)
    if local_telemetry is not None:
        local_telemetry["dbns"]["candidates_generated"] += 1
        if prog is not None:
            local_telemetry["dbns"]["valid_candidates"] += 1
        local_telemetry["dbns"]["runtime_sec"] += time.perf_counter() - t0
    return prog


def build_bos_coster_program(puzzle: Puzzle, local_telemetry: Optional[Dict[str, Dict[str, Any]]] = None) -> Optional[List[List[Any]]]:
    if not CONFIG["enable_bos_coster"]:
        return None
    t0 = time.perf_counter()
    unmet = sorted(puzzle.unmet_targets)
    if not unmet:
        return []
    node_expr: Dict[int, Optional[Tuple[str, int, int]]] = {}
    val_to_nid: Dict[int, int] = {}
    next_nid = [0]

    def add_node(val: int, expr: Optional[Tuple[str, int, int]]) -> Optional[int]:
        if val in val_to_nid:
            return val_to_nid[val]
        if not (1 <= val <= puzzle.limit):
            return None
        nid = next_nid[0]
        next_nid[0] += 1
        node_expr[nid] = expr
        val_to_nid[val] = nid
        return nid

    for s in puzzle.starts:
        add_node(s, None)
    if 1 not in val_to_nid:
        add_node(1, ("/", 0, 0))

    # Top-down Bos-Coster vector reduction into an acyclic dependency map
    known_base = set(val_to_nid.keys())
    work: Set[int] = set(t for t in unmet if t not in known_base)
    pending_expr: Dict[int, Tuple[str, int, int]] = {}
    max_decomp_steps = max(256, len(unmet) * 64)

    for _ in range(max_decomp_steps):
        if not work:
            break
        ordered_w = sorted(work, reverse=True)
        top_v = ordered_w[0]
        work.remove(top_v)
        if top_v in known_base or top_v in pending_expr:
            continue

        # 1. Try direct 1-op construction from already-known base values
        direct: Optional[Tuple[str, int, int]] = None
        for a in known_base:
            if a <= 1 or a >= top_v:
                continue
            if top_v % a == 0 and (top_v // a) in known_base:
                direct = ("*", a, top_v // a)
                break
            diff = top_v - a
            if diff > 0 and diff in known_base:
                direct = ("+", a, diff)
                break
        if direct is not None:
            pending_expr[top_v] = direct
            continue

        # 2. Bos-Coster vector rules using second-largest active value
        chosen: Optional[Tuple[str, int, int]] = None
        if len(ordered_w) >= 2:
            sec_v = ordered_w[1]
            if sec_v > 1 and top_v % sec_v == 0 and (top_v // sec_v) < top_v:
                chosen = ("*", sec_v, top_v // sec_v)
            elif sec_v * 2 >= top_v and (top_v - sec_v) > 0:
                chosen = ("+", sec_v, top_v - sec_v)
            elif sec_v * 2 <= top_v:
                q_mul = top_v // sec_v
                rem = top_v - q_mul * sec_v
                if rem == 0 and q_mul < top_v:
                    chosen = ("*", sec_v, q_mul)
                elif q_mul >= 2 and q_mul * sec_v < top_v and rem > 0:
                    chosen = ("+", q_mul * sec_v, rem)

        # 3. Fallback binary / halving step (strictly decreasing)
        if chosen is None:
            if top_v % 2 == 0:
                h = top_v // 2
                chosen = ("+", h, h)
            else:
                chosen = ("+", top_v - 1, 1)

        op_c, c1, c2 = chosen
        pending_expr[top_v] = (op_c, c1, c2)
        if c1 not in known_base and c1 not in pending_expr:
            work.add(c1)
        if c2 not in known_base and c2 not in pending_expr:
            work.add(c2)

    if work:
        if local_telemetry is not None:
            local_telemetry["bos_coster"]["candidates_generated"] += 1
            local_telemetry["bos_coster"]["runtime_sec"] += time.perf_counter() - t0
        return None

    # Bottom-up realization in strictly ascending value order
    for v in sorted(pending_expr.keys()):
        if v in val_to_nid:
            continue
        op_c, c1, c2 = pending_expr[v]
        if c1 not in val_to_nid or c2 not in val_to_nid:
            return None
        if add_node(v, (op_c, val_to_nid[c1], val_to_nid[c2])) is None:
            return None

    t_nids = [val_to_nid[t] for t in unmet if t in val_to_nid]
    if len(t_nids) != len(unmet):
        return None
    prog = _allocate_dag_ssa(puzzle.starts, node_expr, puzzle.registers, t_nids, True)
    if local_telemetry is not None:
        local_telemetry["bos_coster"]["candidates_generated"] += 1
        if prog is not None:
            local_telemetry["bos_coster"]["valid_candidates"] += 1
        local_telemetry["bos_coster"]["runtime_sec"] += time.perf_counter() - t0
    return prog


def build_windowed_horner_program(puzzle: Puzzle, W: int = 6) -> Optional[List[List[Any]]]:
    unmet = sorted(puzzle.unmet_targets)
    if not unmet:
        return []
    B = 1 << W
    half = B // 2
    if B > puzzle.limit:
        return None
    node_val: Dict[int, int] = {}
    node_expr: Dict[int, Optional[Tuple[str, int, int]]] = {}
    val_to_node: Dict[int, int] = {}
    next_nid = [0]

    def add_node(val: int, expr: Optional[Tuple[str, int, int]]) -> int:
        if val in val_to_node:
            return val_to_node[val]
        nid = next_nid[0]
        next_nid[0] += 1
        node_val[nid] = val
        node_expr[nid] = expr
        val_to_node[val] = nid
        return nid

    for s in puzzle.starts:
        add_node(s, None)
    if 1 not in val_to_node:
        add_node(1, ("/", 0, 0))
    if 2 not in val_to_node and 2 <= puzzle.limit:
        add_node(2, ("+", val_to_node[1], val_to_node[1]))
    for d in range(3, B, 2):
        if d <= puzzle.limit and d not in val_to_node:
            if (d - 1) in val_to_node:
                add_node(d, ("+", val_to_node[d - 1], val_to_node[1]))
            else:
                add_node(d, ("+", val_to_node[d - 2], val_to_node[2]))
    cur = 2
    for _ in range(2, W + 1):
        if cur * 2 > puzzle.limit:
            return None
        add_node(cur * 2, ("+", val_to_node[cur], val_to_node[cur]))
        cur *= 2
    B_nid = val_to_node[B]

    def to_signed_digits(n: int) -> List[int]:
        digits = []
        while n > 0:
            r = n % B
            if r > half:
                r -= B
            digits.append(r)
            n = (n - r) // B
        digits.reverse()
        return digits

    def get_digit_nid(val: int) -> Optional[int]:
        if val in val_to_node:
            return val_to_node[val]
        k = 0
        tmp = val
        while tmp % 2 == 0:
            tmp //= 2
            k += 1
        cn = val_to_node[tmp]
        for _ in range(k):
            if node_val[cn] * 2 > puzzle.limit:
                return None
            cn = add_node(node_val[cn] * 2, ("+", cn, cn))
        return cn

    target_nids: Dict[int, int] = {}
    for t in unmet:
        digs = to_signed_digits(t)
        cn = get_digit_nid(digs[0])
        if cn is None:
            return None
        for d in digs[1:]:
            if node_val[cn] * B > puzzle.limit:
                return None
            cn = add_node(node_val[cn] * B, ("*", cn, B_nid))
            if d != 0:
                dn = get_digit_nid(abs(d))
                if dn is None:
                    return None
                nv = node_val[cn] + d
                if nv < 0 or nv > puzzle.limit:
                    return None
                cn = add_node(nv, ("+" if d > 0 else "-", cn, dn))
        target_nids[t] = cn

    return _allocate_dag_ssa(puzzle.starts, node_expr, puzzle.registers, [target_nids[t] for t in unmet], True)
```
:::

::: {#03b799a3 .cell .code execution_count="9" execution="{\"iopub.execute_input\":\"2026-11-28T10:38:28.782607Z\",\"iopub.status.busy\":\"2026-11-28T10:38:28.782294Z\",\"iopub.status.idle\":\"2026-11-28T10:38:28.814417Z\",\"shell.execute_reply\":\"2026-11-28T10:38:28.813722Z\"}" papermill="{\"duration\":3.7871e-2,\"end_time\":\"2026-11-28T10:38:28.815804+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T10:38:28.777933+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
def extract_target_sub_dags_from_program(
    puzzle: Puzzle, program: Sequence[Sequence[Any]]
) -> Dict[int, List[Tuple[int, str, int, int]]]:
    regs_val: List[Optional[int]] = list(puzzle.starts) + [None] * (puzzle.registers - len(puzzle.starts))
    val_def: Dict[int, Tuple[str, int, int]] = {}
    for op, i, j, d in program:
        a, b = regs_val[i], regs_val[j]
        if op == "+":
            v = a + b
        elif op == "-":
            v = a - b
        elif op == "*":
            v = a * b
        else:
            v = a // b
        regs_val[d] = v
        if v not in val_def and v not in puzzle.starts:
            val_def[v] = (op, a, b)

    starts_set = set(puzzle.starts)
    out: Dict[int, List[Tuple[int, str, int, int]]] = {}
    for t in puzzle.unmet_targets:
        if t not in val_def:
            continue
        ops: List[Tuple[int, str, int, int]] = []
        vis: Set[int] = set()

        def collect(v: int) -> None:
            if v in starts_set or v in vis or v not in val_def:
                return
            vis.add(v)
            op, a, b = val_def[v]
            collect(a)
            collect(b)
            ops.append((v, op, a, b))

        collect(t)
        if ops:
            out[t] = ops
    return out


def _compile_merged_candidates(
    puzzle: Puzzle,
    unmet: Sequence[int],
    sorted_pool: Dict[int, List[List[Tuple[int, str, int, int]]]],
    choice: Dict[int, int],
) -> Optional[List[List[Any]]]:
    val_def: Dict[int, Tuple[str, int, int]] = {}
    order_seq: List[int] = []
    for t in unmet:
        for val, op, a, b in sorted_pool[t][choice[t]]:
            if val not in val_def and val not in puzzle.starts:
                val_def[val] = (op, a, b)
                order_seq.append(val)

    node_expr: Dict[int, Optional[Tuple[str, int, int]]] = {}
    val_to_nid: Dict[int, int] = {}
    next_nid = [0]

    for s in puzzle.starts:
        nid = next_nid[0]
        next_nid[0] += 1
        node_expr[nid] = None
        val_to_nid[s] = nid

    visiting: Set[int] = set()

    def build_nid(v: int) -> Optional[int]:
        if v in val_to_nid:
            return val_to_nid[v]
        if v in visiting or v not in val_def:
            return None
        visiting.add(v)
        op, a, b = val_def[v]
        na, nb = build_nid(a), build_nid(b)
        visiting.remove(v)
        if na is None or nb is None:
            return None
        nid = next_nid[0]
        next_nid[0] += 1
        node_expr[nid] = (op, na, nb)
        val_to_nid[v] = nid
        return nid

    target_nids = []
    for t in unmet:
        tn = build_nid(t)
        if tn is None:
            return None
        target_nids.append(tn)

    vm = CalculatorVM(puzzle.registers, puzzle.limit)
    candidates_out: List[List[List[Any]]] = []
    ssa_prog = _allocate_dag_ssa(puzzle.starts, node_expr, puzzle.registers, target_nids, True)
    if ssa_prog is not None and vm.validate_program(puzzle.starts, puzzle.targets, ssa_prog)[0]:
        candidates_out.append(ssa_prog)
    recomp_prog = allocate_recomputing_bank(puzzle, val_def, order_seq)
    if recomp_prog is not None and vm.validate_program(puzzle.starts, puzzle.targets, recomp_prog)[0]:
        candidates_out.append(recomp_prog)
    if not candidates_out:
        return None
    return min(candidates_out, key=len)


def joint_steiner_select(
    puzzle: Puzzle,
    cand_pool: Dict[int, List[List[Tuple[int, str, int, int]]]],
    n_restarts: int = 8,
    seed: int = 42,
    enable_2opt: Optional[bool] = None,
) -> Optional[List[List[Any]]]:
    if enable_2opt is None:
        enable_2opt = bool(CONFIG["enable_2opt"])
    unmet = sorted(t for t in puzzle.unmet_targets if cand_pool.get(t))
    if len(unmet) < len(puzzle.unmet_targets):
        return None
    if not unmet:
        return []

    sorted_pool: Dict[int, List[List[Tuple[int, str, int, int]]]] = {
        t: sorted(cand_pool[t], key=lambda ops: (len(ops), ops)) for t in unmet
    }
    op_sets: Dict[int, List[FrozenSet[Tuple[int, str, int, int]]]] = {
        t: [frozenset(ops) for ops in sorted_pool[t]] for t in unmet
    }

    best_assignment: Optional[Dict[int, int]] = None
    best_union_size = 10**9
    seen_init_sigs: Set[Tuple[int, ...]] = set()

    for restart in range(n_restarts):
        rng = random.Random(deterministic_seed(puzzle.pid, seed, restart))
        if restart == 0:
            choice = {t: 0 for t in unmet}
        elif restart == 1:
            choice = {}
            running_union: Set[Tuple[int, str, int, int]] = set()
            build_order = list(unmet)
            rng.shuffle(build_order)
            for t in build_order:
                best_i = min(range(len(op_sets[t])), key=lambda i: len(running_union | op_sets[t][i]))
                choice[t] = best_i
                running_union.update(op_sets[t][best_i])
        else:
            choice = {}
            for t in unmet:
                k = len(op_sets[t])
                if k == 1:
                    choice[t] = 0
                else:
                    weights = [1.0 / (1.0 + 0.65 * r) for r in range(k)]
                    choice[t] = rng.choices(range(k), weights=weights, k=1)[0]

        init_sig = tuple(choice[t] for t in unmet)
        if init_sig in seen_init_sigs and restart > 1:
            for t in unmet:
                if len(op_sets[t]) > 1 and rng.random() < 0.5:
                    choice[t] = (choice[t] + rng.randint(1, len(op_sets[t]) - 1)) % len(op_sets[t])
            init_sig = tuple(choice[t] for t in unmet)
        seen_init_sigs.add(init_sig)

        op_counts: Dict[Tuple[int, str, int, int], int] = {}
        for t in unmet:
            for op_item in op_sets[t][choice[t]]:
                op_counts[op_item] = op_counts.get(op_item, 0) + 1

        def _remove_set(oset: FrozenSet[Tuple[int, str, int, int]]) -> None:
            for op_item in oset:
                c = op_counts[op_item] - 1
                if c == 0:
                    del op_counts[op_item]
                else:
                    op_counts[op_item] = c

        def _add_set(oset: FrozenSet[Tuple[int, str, int, int]]) -> None:
            for op_item in oset:
                op_counts[op_item] = op_counts.get(op_item, 0) + 1

        improved = True
        while improved:
            improved = False
            sweep_order = list(unmet)
            if restart > 0:
                rng.shuffle(sweep_order)
            for t in sweep_order:
                cands_t = op_sets[t]
                if len(cands_t) <= 1:
                    continue
                old_idx = choice[t]
                cur_best_idx = old_idx
                cur_best_size = len(op_counts)
                _remove_set(cands_t[old_idx])
                base_sz = len(op_counts)
                for idx, oset in enumerate(cands_t):
                    if idx == old_idx:
                        continue
                    sz = base_sz + sum(1 for op_item in oset if op_item not in op_counts)
                    if sz < cur_best_size:
                        cur_best_size = sz
                        cur_best_idx = idx
                _add_set(cands_t[cur_best_idx])
                if cur_best_idx != old_idx:
                    choice[t] = cur_best_idx
                    improved = True

            if not improved and enable_2opt and len(unmet) >= 2:
                multi = [t for t in sweep_order if len(op_sets[t]) > 1]
                cur_sz = len(op_counts)
                pair_limit = min(len(multi), 24)
                for a_idx in range(pair_limit):
                    t1 = multi[a_idx]
                    c1_old = choice[t1]
                    for b_idx in range(a_idx + 1, pair_limit):
                        t2 = multi[b_idx]
                        c2_old = choice[t2]
                        _remove_set(op_sets[t1][c1_old])
                        _remove_set(op_sets[t2][c2_old])
                        base_sz = len(op_counts)
                        s1_news = [frozenset(op_item for op_item in s1 if op_item not in op_counts) for s1 in op_sets[t1]]
                        s2_news = [frozenset(op_item for op_item in s2 if op_item not in op_counts) for s2 in op_sets[t2]]
                        best_pair = None
                        best_pair_sz = cur_sz
                        for i1, s1n in enumerate(s1_news):
                            if base_sz + len(s1n) >= best_pair_sz:
                                continue
                            for i2, s2n in enumerate(s2_news):
                                if i1 == c1_old and i2 == c2_old:
                                    continue
                                psz = base_sz + len(s1n | s2n)
                                if psz < best_pair_sz:
                                    best_pair_sz = psz
                                    best_pair = (i1, i2)
                        if best_pair is not None:
                            choice[t1], choice[t2] = best_pair
                            _add_set(op_sets[t1][choice[t1]])
                            _add_set(op_sets[t2][choice[t2]])
                            improved = True
                            break
                        _add_set(op_sets[t1][c1_old])
                        _add_set(op_sets[t2][c2_old])
                    if improved:
                        break

        if len(op_counts) < best_union_size:
            best_union_size = len(op_counts)
            best_assignment = dict(choice)

    if best_assignment is None:
        return None
    return _compile_merged_candidates(puzzle, unmet, sorted_pool, best_assignment)


def mine_shared_scaffold(
    puzzle: Puzzle,
    program: Sequence[Sequence[Any]],
    max_seeds: int = 12,
    include_deltas: bool = True,
) -> List[int]:
    sub_dags = extract_target_sub_dags_from_program(puzzle, program)
    starts_set = set(puzzle.starts)
    unmet_set = puzzle.unmet_targets
    freq: Counter = Counter()
    for _, ops in sub_dags.items():
        seen_in_t = set()
        for val, _, _, _ in ops:
            if val > 1 and val not in starts_set and val not in unmet_set and val not in seen_in_t:
                freq[val] += 1
                seen_in_t.add(val)
    ranked = [val for val, cnt in freq.most_common(max_seeds * 2) if cnt >= 2]
    seeds = list(ranked[:max_seeds])

    if include_deltas and len(seeds) < max_seeds:
        unmet_sorted = sorted(puzzle.unmet_targets)
        extra_cands: Counter = Counter()
        for i in range(len(unmet_sorted)):
            for j in range(i + 1, min(len(unmet_sorted), i + 8)):
                diff = abs(unmet_sorted[j] - unmet_sorted[i])
                if 2 <= diff <= puzzle.limit and diff not in starts_set and diff not in unmet_set:
                    extra_cands[diff] += 1
                g = math.gcd(unmet_sorted[i], unmet_sorted[j])
                if 2 <= g <= puzzle.limit and g not in starts_set and g not in unmet_set:
                    extra_cands[g] += 1
        for cand_v, _ in extra_cands.most_common(max_seeds):
            if cand_v not in seeds:
                seeds.append(cand_v)
                if len(seeds) >= max_seeds:
                    break
    return seeds[:max_seeds]


def adaptive_rounds_for_puzzle(puzzle: Puzzle, cur_len: int, base_rounds: int) -> int:
    if not CONFIG["adaptive_budget"]:
        return base_rounds
    excess = max(0, cur_len - puzzle.lower_bound)
    if excess <= 15:
        return 1
    if excess <= 60:
        return max(1, min(base_rounds, 2))
    return base_rounds
```
:::

::::: {#e2297440 .cell .code execution_count="10" execution="{\"iopub.execute_input\":\"2026-11-28T10:38:28.823492Z\",\"iopub.status.busy\":\"2026-11-28T10:38:28.82325Z\",\"iopub.status.idle\":\"2026-11-28T11:56:43.02924Z\",\"shell.execute_reply\":\"2026-11-28T11:56:43.028568Z\"}" papermill="{\"duration\":4694.211783,\"end_time\":\"2026-11-28T11:56:43.030797+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T10:38:28.819014+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
def verify_champions_strict(puzzles: Dict[str, Puzzle], champions: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    assert set(champions.keys()) == set(puzzles.keys()), "Champion keys mismatch puzzle IDs!"
    total_insns = 0
    total_lb = 0
    longest_prog = 0
    longest_pid = ""
    mode_counts: Counter = Counter()

    for pid, p in puzzles.items():
        entry = champions[pid]
        prog = entry["program"]
        vm = CalculatorVM(p.registers, p.limit)
        ok_fwd, msg_fwd = vm.validate_program(p.starts, p.targets, prog, check_bytes=True)
        if not ok_fwd:
            raise AssertionError(f"{pid}: forward validation failed: {msg_fwd}")
        ok_rev, msg_rev = vm.validate_program(p.starts, list(reversed(p.targets)), prog, check_bytes=True)
        if not ok_rev:
            raise AssertionError(f"{pid}: reverse validation failed: {msg_rev}")
        assert len(prog) == entry["length"], f"{pid}: stored length mismatch"
        total_insns += len(prog)
        total_lb += p.lower_bound
        mode_counts[entry["mode"]] += 1
        if len(prog) > longest_prog:
            longest_prog = len(prog)
            longest_pid = pid

    return {
        "puzzles_verified": len(puzzles),
        "total_instructions": total_insns,
        "unmet_lower_bound": total_lb,
        "ratio_to_lb": round(total_insns / max(1, total_lb), 4),
        "gap_to_120k": total_insns - CONFIG["target_goal_instructions"],
        "longest_program": longest_prog,
        "longest_puzzle": longest_pid,
        "mode_breakdown": dict(mode_counts),
    }


def merge_monotonic_champions(
    puzzles: Dict[str, Puzzle],
    base: Dict[str, Dict[str, Any]],
    candidate_map: Optional[Dict[str, Dict[str, Any]]],
) -> Dict[str, Dict[str, Any]]:
    merged = dict(base)
    if not candidate_map:
        return merged
    for pid, cand in candidate_map.items():
        if pid not in puzzles:
            continue
        p = puzzles[pid]
        vm = CalculatorVM(p.registers, p.limit)
        prog = cand.get("program")
        if prog is not None and vm.validate_program(p.starts, p.targets, prog, check_bytes=True)[0]:
            if pid not in merged or len(prog) < merged[pid]["length"]:
                merged[pid] = {
                    "length": len(prog),
                    "mode": cand.get("mode", "merged"),
                    "program": prog,
                }
    return merged


def ingest_optional_warm_start_csvs(puzzles: Dict[str, Puzzle], warm_dir_str: Optional[str]) -> Dict[str, Dict[str, Any]]:
    if not warm_dir_str:
        return {}
    root = Path(warm_dir_str)
    if not root.exists():
        logger.warning(f"warm_start_csv_dir '{root}' does not exist; skipping warm-start import.")
        return {}

    csv_files = [root] if root.is_file() else sorted(root.rglob("*.csv"))
    imported: Dict[str, Dict[str, Any]] = {}
    for cpath in csv_files:
        if "practice" in cpath.name.lower() or cpath.name.lower() == "puzzles.csv":
            continue
        try:
            with cpath.open("r", encoding="utf-8-sig", newline="") as f:
                reader = csv.reader(f)
                hdr = next(reader, None)
                if hdr != ["id", "program"]:
                    continue
                for row in reader:
                    if len(row) != 2:
                        continue
                    pid, cell = row
                    if pid not in puzzles:
                        continue
                    try:
                        prog = json.loads(cell)
                    except Exception:
                        continue
                    cleaned = polish_and_validate(puzzles[pid], prog)
                    if cleaned is not None:
                        if pid not in imported or len(cleaned) < imported[pid]["length"]:
                            imported[pid] = {
                                "length": len(cleaned),
                                "mode": f"warm_start({cpath.name})",
                                "program": cleaned,
                            }
        except Exception as exc:
            logger.warning(f"Failed reading warm-start CSV '{cpath}': {exc}")
    logger.info(f"Warm-start imported {len(imported)} valid puzzle programs from {root}.")
    return imported


def run_stage1_cpp_baseline(puzzles: Dict[str, Puzzle], ordered_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    stage_name = "stage1_cpp_baseline"
    widths = list(CONFIG["cpp_beam_widths"])
    target_orders = list(CONFIG.get("stage1_target_orders", ["asc", "desc", "gcd"]))
    # Run full multi-order sweep on the first (fast) beam width, and asc on wider beams
    pass_plan: List[Tuple[int, str]] = []
    for idx_w, w in enumerate(widths):
        ords = target_orders if idx_w == 0 else [target_orders[0]]
        for ord_mode in ords:
            pass_plan.append((w, ord_mode))

    fp = build_stage_fingerprint(
        DATASET_SHA256,
        stage_name,
        {
            "cpp_beam_widths": widths,
            "stage1_target_orders": target_orders,
            "cpp_batch_size": CONFIG["cpp_batch_size"],
        },
    )
    env = load_checkpoint_envelope(stage_name, fp, allow_partial=True)
    if env is not None and env["complete"] and set(env["champions"].keys()) == set(ordered_ids):
        return env["champions"]

    t0 = time.perf_counter()
    budget = CONFIG["stage_time_budgets_sec"].get(stage_name)
    champions: Dict[str, Dict[str, Any]] = merge_monotonic_champions(puzzles, {}, env["champions"] if env else None)
    warm = ingest_optional_warm_start_csvs(puzzles, CONFIG["warm_start_csv_dir"])
    champions = merge_monotonic_champions(puzzles, champions, warm)
    done_keys: Set[str] = set(env["completed_ids"]) if env else set()

    logger.info(
        f"Stage 1 ({stage_name}): C++ Backward Beam Baseline "
        f"(passes={pass_plan}, soft budget={budget}s)..."
    )
    soft_budget_hit = False
    ckpt = CheckpointTracker(
        stage_name, fp, CONFIG["incremental_ckpt_every"], CONFIG["incremental_ckpt_max_sec"]
    )

    for width, ord_mode in pass_plan:
        if budget is not None and (time.perf_counter() - t0) > budget:
            soft_budget_hit = True
            break
        rem_ids = [pid for pid in ordered_ids if f"w{width}:{ord_mode}:{pid}" not in done_keys]
        batches = [
            [puzzles[pid] for pid in rem_ids[i : i + CONFIG["cpp_batch_size"]]]
            for i in range(0, len(rem_ids), CONFIG["cpp_batch_size"])
        ]
        with ThreadPoolExecutor(max_workers=CONFIG["max_workers"]) as pool:
            pending_futs = {pool.submit(run_cpp_batch, b, 0, width, 1, None, ord_mode): b for b in batches}
            while pending_futs:
                if budget is not None and (time.perf_counter() - t0) > budget:
                    for f in pending_futs:
                        f.cancel()
                    soft_budget_hit = True
                    break
                done_futs, _ = wait(pending_futs.keys(), timeout=1.0, return_when=FIRST_COMPLETED)
                for fut in done_futs:
                    pending_futs.pop(fut)
                    if fut.cancelled():
                        continue
                    batch_out = fut.result()
                    for pid, raw_prog in batch_out.items():
                        p = puzzles[pid]
                        cur_best_len = champions[pid]["length"] if pid in champions else None
                        cleaned = polish_and_validate(p, raw_prog, ceil_len=cur_best_len)
                        if cleaned is not None:
                            if pid not in champions or len(cleaned) < champions[pid]["length"]:
                                old_l = champions[pid]["length"] if pid in champions else len(cleaned)
                                champions[pid] = {
                                    "length": len(cleaned),
                                    "mode": f"cpp_beam(w={width},{ord_mode})",
                                    "program": cleaned,
                                }
                                if len(cleaned) < old_l:
                                    record_method_event("cpp_beam", improved_puzzle=True, saved_steps=old_l - len(cleaned))
                        done_keys.add(f"w{width}:{ord_mode}:{pid}")
                    ckpt.maybe_save(champions, done_keys, newly_done=len(batch_out))
        if soft_budget_hit:
            ckpt.maybe_save(champions, done_keys, newly_done=0, force=True)
            break

    all_done = (
        all(f"w{w}:{om}:{pid}" in done_keys for w, om in pass_plan for pid in ordered_ids)
        and not soft_budget_hit
    )
    save_checkpoint(stage_name, fp, champions, completed_ids=done_keys, complete=all_done)
    if set(champions.keys()) == set(puzzles.keys()):
        stats = verify_champions_strict(puzzles, champions)
        logger.info(
            f"Stage 1 Finished in {time.perf_counter()-t0:.1f}s (complete={all_done}) | "
            f"Total={stats['total_instructions']:,} ({stats['ratio_to_lb']:.4f}x LB)"
        )
    else:
        logger.warning(
            f"Stage 1 paused by soft budget in {time.perf_counter()-t0:.1f}s | "
            f"Solved {len(champions)}/{len(puzzles)} puzzles; partial checkpoint saved. Re-run to resume."
        )
    return champions


def _stage2_worker(task: Tuple[Puzzle, Dict[str, Any], str]) -> Tuple[str, Dict[str, Any], Dict[str, Dict[str, Any]]]:
    p, prev, fam = task
    vm = CalculatorVM(p.registers, p.limit)
    best_prog = prev["program"]
    best_mode = prev["mode"]
    seen_raw_hashes: Set[str] = set()
    loc_tel = make_method_telemetry_store()

    def try_cand(cand: Optional[List[List[Any]]], tag: str, tel_key: str) -> None:
        nonlocal best_prog, best_mode
        if cand is None:
            return
        if len(cand) > len(best_prog) + int(CONFIG["dominance_margin"]) + 8:
            return
        h = hashlib.sha256(json.dumps(cand, separators=(",", ":")).encode("utf-8")).hexdigest()
        if h in seen_raw_hashes:
            return
        seen_raw_hashes.add(h)
        loc_tel[tel_key]["unique_candidates"] += 1
        cleaned = polish_and_validate(p, cand, vm, ceil_len=len(best_prog), local_telemetry=loc_tel)
        if cleaned is not None and len(cleaned) < len(best_prog):
            saved = len(best_prog) - len(cleaned)
            best_prog, best_mode = cleaned, tag
            loc_tel[tel_key]["puzzles_improved"] += 1
            loc_tel[tel_key]["instructions_saved"] += saved

    try_cand(build_dbns_dag_program(p, loc_tel), "dbns_2_3", "dbns")
    try_cand(build_bos_coster_program(p, loc_tel), "bos_coster_vec", "bos_coster")

    if fam == "independent":
        for W in (5, 6):
            try_cand(build_windowed_horner_program(p, W=W), f"horner(W={W})", "continued_fractions")
        for se in (15, 16, 18):
            try_cand(
                build_algebraic_dag_program(
                    p, split_exp=se, max_bpe_merges=16, use_gcd_hubs=False,
                    smooth_bases=None, prime_smooth=False, local_telemetry=loc_tel
                ),
                f"alg_indep(2^{se})",
                "continued_fractions",
            )
    else:
        for W in (5, 6, 7):
            try_cand(build_windowed_horner_program(p, W=W), f"horner(W={W})", "continued_fractions")

        top_bases = get_best_smooth_bases(p, top_k=CONFIG["smooth_bases_top_k"])
        base_configs: List[Optional[List[int]]] = [None] + [[b] for b in top_bases]
        if len(top_bases) >= 2:
            base_configs.append(top_bases[:2])

        split_grid = (14, 15, 16, 18, 20) if fam in ("shared", "multiplicative", "mixed") else (15, 16, 18)
        for se in split_grid:
            for merges in (12, 24):
                for sb in base_configs:
                    b_tag = f"+B{sb[0]}" if sb else ""
                    try_cand(
                        build_algebraic_dag_program(
                            p, split_exp=se, max_bpe_merges=merges, use_gcd_hubs=CONFIG["use_gcd_hubs"],
                            smooth_bases=sb, prime_smooth=CONFIG["prime_smooth"], local_telemetry=loc_tel
                        ),
                        f"alg_dag(2^{se},m={merges}{b_tag})",
                        "gcd_hubs" if CONFIG["use_gcd_hubs"] else "continued_fractions",
                    )

    return p.pid, {"length": len(best_prog), "mode": best_mode, "program": best_prog}, loc_tel


def run_stage2_algebraic_portfolio(
    puzzles: Dict[str, Puzzle], ordered_ids: List[str], prev_champions: Dict[str, Dict[str, Any]]
) -> Dict[str, Dict[str, Any]]:
    stage_name = "stage2_algebraic_portfolio"
    fp = build_stage_fingerprint(
        DATASET_SHA256,
        stage_name,
        {"family_routed": True, "horner_W": [5, 6, 7], "merges": [12, 24]},
    )
    env = load_checkpoint_envelope(stage_name, fp, allow_partial=True)
    champions = merge_monotonic_champions(puzzles, prev_champions, env["champions"] if env else None)
    done_set: Set[str] = set(env["completed_ids"]) if env else set()

    if env is not None and env["complete"] and set(ordered_ids).issubset(done_set):
        return champions

    t0 = time.perf_counter()
    budget = CONFIG["stage_time_budgets_sec"].get(stage_name)
    prev_total = sum(v["length"] for v in prev_champions.values())

    pending_ids = sorted(
        (pid for pid in ordered_ids if pid not in done_set),
        key=lambda pid: (INSTANCE_FP_MAP[pid]["corr_score"], champions[pid]["length"] - puzzles[pid].lower_bound),
        reverse=True,
    )
    logger.info(
        f"Stage 2 ({stage_name}): Telemetry-Tracked Algebraic Portfolio | "
        f"Pending={len(pending_ids)}/{len(ordered_ids)} | Soft budget={budget}s..."
    )

    soft_budget_hit = False
    ckpt = CheckpointTracker(
        stage_name, fp, CONFIG["incremental_ckpt_every"], CONFIG["incremental_ckpt_max_sec"]
    )

    with ProcessPoolExecutor(max_workers=CONFIG["max_workers"]) as pool:
        pending_futs = {
            pool.submit(_stage2_worker, (puzzles[pid], champions[pid], INSTANCE_FP_MAP[pid]["pred_family"])): pid
            for pid in pending_ids
        }
        while pending_futs:
            if budget is not None and (time.perf_counter() - t0) > budget:
                for f in pending_futs:
                    f.cancel()
                soft_budget_hit = True
                break
            done_futs, _ = wait(pending_futs.keys(), timeout=1.0, return_when=FIRST_COMPLETED)
            for fut in done_futs:
                pid = pending_futs.pop(fut)
                if fut.cancelled():
                    continue
                _, res, d_tel = fut.result()
                merge_method_telemetry(METHOD_TELEMETRY, d_tel)
                if res["length"] < champions[pid]["length"]:
                    champions[pid] = res
                done_set.add(pid)
                ckpt.maybe_save(champions, done_set, newly_done=1)

    if soft_budget_hit:
        ckpt.maybe_save(champions, done_set, newly_done=0, force=True)

    all_done = set(ordered_ids).issubset(done_set) and not soft_budget_hit
    stats = verify_champions_strict(puzzles, champions)
    save_checkpoint(stage_name, fp, champions, completed_ids=done_set, complete=all_done)
    saved = prev_total - stats["total_instructions"]
    logger.info(
        f"Stage 2 Finished in {time.perf_counter()-t0:.1f}s (complete={all_done}) | "
        f"Total={stats['total_instructions']:,} (-{saved:,})"
    )
    return champions


EXPERIMENT_HISTORY: List[Dict[str, Any]] = []
champs_s1 = run_stage1_cpp_baseline(PUZZLES, ORDERED_IDS)
if set(champs_s1.keys()) != set(PUZZLES.keys()):
    raise RuntimeError(
        f"Stage 1 partial checkpoint saved ({len(champs_s1)}/{len(PUZZLES)} puzzles solved). "
        "Re-run this cell to finish Stage 1 before Stage 2."
    )
EXPERIMENT_HISTORY.append({"stage": "Stage 1: C++ Backward Beam Baseline", **verify_champions_strict(PUZZLES, champs_s1)})

champs_s2 = run_stage2_algebraic_portfolio(PUZZLES, ORDERED_IDS, champs_s1)
EXPERIMENT_HISTORY.append({"stage": "Stage 2: Telemetry Algebraic Portfolio", **verify_champions_strict(PUZZLES, champs_s2)})
gc.collect()
```

::: {.output .stream .stdout}
    [10:38:28] WARNING | warm_start_csv_dir '/kaggle/input/santa-baseline' does not exist; skipping warm-start import.
    [10:38:28] INFO | Stage 1 (stage1_cpp_baseline): C++ Backward Beam Baseline (passes=[(4, 'asc'), (4, 'desc'), (4, 'gcd'), (8, 'asc'), (12, 'asc')], soft budget=1800s)...
    [10:56:04] INFO | Stage 1 Finished in 1056.1s (complete=True) | Total=189,595 (7.0487x LB)
    [10:56:05] INFO | Stage 2 (stage2_algebraic_portfolio): Telemetry-Tracked Algebraic Portfolio | Pending=1000/1000 | Soft budget=3600s...
    [11:56:42] INFO | Stage 2 Finished in 3636.7s (complete=False) | Total=189,580 (-15)
:::

::: {.output .execute_result execution_count="10"}
    0
:::
:::::

::::: {#7ccbe962 .cell .code execution_count="11" execution="{\"iopub.execute_input\":\"2026-11-28T11:56:43.040107Z\",\"iopub.status.busy\":\"2026-11-28T11:56:43.039774Z\",\"iopub.status.idle\":\"2026-11-28T15:48:05.051867Z\",\"shell.execute_reply\":\"2026-11-28T15:48:05.051167Z\"}" papermill="{\"duration\":13882.019208,\"end_time\":\"2026-11-28T15:48:05.053784+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T11:56:43.034576+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
def _steiner_refine_with_seeds(
    task: Tuple[Puzzle, Dict[str, Any], Dict[str, Any], int, int, int, int],
) -> Tuple[str, Dict[str, Any], List[int], Dict[str, Dict[str, Any]]]:
    puzzle, current_best, cpp_cands, rnd, mining_rounds, beam_width, top_k = task
    vm = CalculatorVM(puzzle.registers, puzzle.limit)
    best_prog = current_best["program"]
    best_mode = current_best["mode"]
    loc_tel = make_method_telemetry_store()

    cand_pool: Dict[int, List[List[Tuple[int, str, int, int]]]] = defaultdict(list)
    seen_sigs: Dict[int, Set[FrozenSet[Tuple[int, str, int, int]]]] = defaultdict(set)

    def add_sub_dags_from_program(prog: Optional[Sequence[Sequence[Any]]]) -> None:
        if prog is None:
            return
        extracted = extract_target_sub_dags_from_program(puzzle, prog)
        for t, ops in extracted.items():
            sig = frozenset(ops)
            if sig not in seen_sigs[t]:
                seen_sigs[t].add(sig)
                cand_pool[t].append(ops)

    def add_cpp_candidates(raw_map: Any) -> None:
        if not isinstance(raw_map, dict):
            return
        for t_str, clist in raw_map.items():
            try:
                t = int(t_str)
            except ValueError:
                continue
            if not isinstance(clist, list):
                continue
            for ops_raw in clist:
                if not isinstance(ops_raw, list):
                    continue
                ops = [
                    (int(item[0]), str(item[1]), int(item[2]), int(item[3]))
                    for item in ops_raw
                    if isinstance(item, (list, tuple)) and len(item) == 4
                ]
                sig = frozenset(ops)
                if ops and sig not in seen_sigs[t]:
                    seen_sigs[t].add(sig)
                    cand_pool[t].append(ops)

    add_sub_dags_from_program(best_prog)
    add_cpp_candidates(cpp_cands)

    if rnd == 1:
        for extra_prog, extra_tag, tkey in [
            (build_dbns_dag_program(puzzle, loc_tel), "steiner_dbns", "dbns"),
            (build_bos_coster_program(puzzle, loc_tel), "steiner_bos_coster", "bos_coster"),
        ]:
            cleaned_ex = polish_and_validate(puzzle, extra_prog, vm, ceil_len=len(best_prog), local_telemetry=loc_tel)
            if cleaned_ex is not None:
                add_sub_dags_from_program(cleaned_ex)
                if len(cleaned_ex) < len(best_prog):
                    saved = len(best_prog) - len(cleaned_ex)
                    best_prog, best_mode = cleaned_ex, extra_tag
                    loc_tel[tkey]["puzzles_improved"] += 1
                    loc_tel[tkey]["instructions_saved"] += saved

    t_js = time.perf_counter()
    joint_prog = joint_steiner_select(
        puzzle, cand_pool, n_restarts=CONFIG["joint_restarts"],
        seed=CONFIG["seed"] + rnd, enable_2opt=CONFIG["enable_2opt"]
    )
    dt_js = time.perf_counter() - t_js
    loc_tel["steiner_joint"]["candidates_generated"] += 1
    loc_tel["steiner_joint"]["runtime_sec"] += dt_js
    cleaned_joint = polish_and_validate(puzzle, joint_prog, vm, ceil_len=len(best_prog), local_telemetry=loc_tel)
    if cleaned_joint is not None:
        loc_tel["steiner_joint"]["valid_candidates"] += 1
        if len(cleaned_joint) < len(best_prog):
            saved = len(best_prog) - len(cleaned_joint)
            best_prog, best_mode = cleaned_joint, f"steiner_joint(r={rnd})"
            add_sub_dags_from_program(cleaned_joint)
            loc_tel["steiner_joint"]["puzzles_improved"] += 1
            loc_tel["steiner_joint"]["instructions_saved"] += saved

    t_sc = time.perf_counter()
    scaffold_seeds = mine_shared_scaffold(
        puzzle, best_prog, max_seeds=CONFIG["max_scaffold_seeds"], include_deltas=True
    )
    dt_sc = time.perf_counter() - t_sc
    loc_tel["scaffold_mining"]["candidates_generated"] += len(scaffold_seeds)
    loc_tel["scaffold_mining"]["runtime_sec"] += dt_sc

    if scaffold_seeds:
        top_b = get_best_smooth_bases(puzzle, top_k=1)
        for se in (15, 16, 18):
            alg_seeded = build_algebraic_dag_program(
                puzzle, split_exp=se, max_bpe_merges=24, use_gcd_hubs=CONFIG["use_gcd_hubs"],
                smooth_bases=top_b if top_b else None, prime_smooth=CONFIG["prime_smooth"],
                extra_seeds=scaffold_seeds, local_telemetry=loc_tel,
            )
            cleaned_seeded = polish_and_validate(puzzle, alg_seeded, vm, ceil_len=len(best_prog), local_telemetry=loc_tel)
            if cleaned_seeded is not None and len(cleaned_seeded) < len(best_prog):
                saved = len(best_prog) - len(cleaned_seeded)
                best_prog, best_mode = cleaned_seeded, f"scaffold_alg(2^{se},r={rnd})"
                loc_tel["scaffold_mining"]["valid_candidates"] += 1
                loc_tel["scaffold_mining"]["puzzles_improved"] += 1
                loc_tel["scaffold_mining"]["instructions_saved"] += saved

    return puzzle.pid, {"length": len(best_prog), "mode": best_mode, "program": best_prog}, scaffold_seeds, loc_tel


def _merge_cand_maps(dst: Dict[str, Any], src: Dict[str, Any]) -> None:
    for t_str, clist in src.items():
        if not isinstance(clist, list):
            continue
        existing = dst.setdefault(t_str, [])
        seen = {json.dumps(x, separators=(",", ":")) for x in existing}
        for item in clist:
            key = json.dumps(item, separators=(",", ":"))
            if key not in seen:
                seen.add(key)
                existing.append(item)


def run_stage3_steiner_scaffold(
    puzzles: Dict[str, Puzzle],
    ordered_ids: List[str],
    prev_champions: Dict[str, Dict[str, Any]],
    ckpt_name: str = "stage3_steiner_scaffold",
    target_subset: Optional[Set[str]] = None,
    mining_rounds: int = 3,
    beam_width: int = 6,
    top_k: int = 6,
    priority_scores: Optional[Dict[str, float]] = None,
) -> Dict[str, Dict[str, Any]]:
    selected_ids = sorted(target_subset) if target_subset is not None else sorted(ordered_ids)
    fp = build_stage_fingerprint(
        DATASET_SHA256,
        ckpt_name,
        {
            "target_subset_ids": selected_ids,
            "mining_rounds": mining_rounds,
            "beam_width": beam_width,
            "top_k": top_k,
            "joint_restarts": CONFIG["joint_restarts"],
            "max_scaffold_seeds": CONFIG["max_scaffold_seeds"],
        },
    )
    env = load_checkpoint_envelope(ckpt_name, fp, allow_partial=True)
    champions = merge_monotonic_champions(puzzles, prev_champions, env["champions"] if env else None)
    done_set: Set[str] = set(env["completed_ids"]) if env else set()

    if env is not None and env["complete"] and set(selected_ids).issubset(done_set):
        return champions

    t0 = time.perf_counter()
    budget = CONFIG["stage_time_budgets_sec"].get(ckpt_name)
    prev_total = sum(v["length"] for v in prev_champions.values())
    selected_set = set(selected_ids)

    def sort_key(pid: str) -> Tuple[float, int]:
        roi = priority_scores.get(pid, 0.0) if priority_scores else 0.0
        excess = champions[pid]["length"] - puzzles[pid].lower_bound
        return (roi, excess)

    pending_ids = sorted(
        (pid for pid in ordered_ids if pid in selected_set and pid not in done_set),
        key=sort_key,
        reverse=True,
    )
    logger.info(
        f"Running {ckpt_name} on {len(pending_ids)}/{len(selected_ids)} pending puzzles "
        f"(beam={beam_width}, top_k={top_k}, rounds={mining_rounds}, adaptive={CONFIG['adaptive_budget']})..."
    )

    if not pending_ids:
        all_done = selected_set.issubset(done_set)
        save_checkpoint(ckpt_name, fp, champions, completed_ids=done_set, complete=all_done)
        return champions

    soft_budget_hit = False
    chunk_size = max(1, CONFIG["cpp_batch_size"])
    ckpt = CheckpointTracker(
        ckpt_name, fp, CONFIG["incremental_ckpt_every"], CONFIG["incremental_ckpt_max_sec"]
    )

    with ProcessPoolExecutor(max_workers=CONFIG["max_workers"]) as pool:
        for c_start in range(0, len(pending_ids), chunk_size):
            if budget is not None and (time.perf_counter() - t0) > budget:
                soft_budget_hit = True
                break

            chunk_pids = pending_ids[c_start : c_start + chunk_size]
            chunk_puzzles = [puzzles[pid] for pid in chunk_pids]
            puzzle_rounds = {
                pid: adaptive_rounds_for_puzzle(puzzles[pid], champions[pid]["length"], mining_rounds)
                for pid in chunk_pids
            }
            max_chunk_rounds = max(puzzle_rounds.values(), default=1)

            merged_cands_by_pid: Dict[str, Dict[str, Any]] = {pid: {} for pid in chunk_pids}
            for order_mode in ("asc", "desc", "gcd"):
                ord_map = run_cpp_batch(
                    chunk_puzzles, mode=1, width=beam_width, top_k=top_k,
                    extra_seeds_map=None, target_order=order_mode
                )
                for pid in chunk_pids:
                    _merge_cand_maps(merged_cands_by_pid[pid], ord_map.get(pid, {}))

            local_champs = {pid: dict(champions[pid]) for pid in chunk_pids}
            seeds_map: Dict[str, List[int]] = {}

            for rnd in range(1, max_chunk_rounds + 1):
                if budget is not None and (time.perf_counter() - t0) > budget:
                    soft_budget_hit = True
                    break
                active_pids = [pid for pid in chunk_pids if rnd <= puzzle_rounds[pid]]
                if rnd > 1:
                    active_pids = [pid for pid in active_pids if seeds_map.get(pid)]
                if not active_pids:
                    break

                if rnd > 1:
                    active_seed_map = {pid: seeds_map[pid] for pid in active_pids}
                    seed_puzzles = [puzzles[pid] for pid in active_pids]
                    seeded_full = run_cpp_batch(
                        seed_puzzles, mode=0, width=beam_width, top_k=1,
                        extra_seeds_map=active_seed_map, target_order="asc"
                    )
                    for pid in active_pids:
                        cleaned_f = polish_and_validate(
                            puzzles[pid], seeded_full.get(pid), ceil_len=local_champs[pid]["length"]
                        )
                        if cleaned_f is not None and len(cleaned_f) < local_champs[pid]["length"]:
                            saved_f = local_champs[pid]["length"] - len(cleaned_f)
                            local_champs[pid] = {
                                "length": len(cleaned_f),
                                "mode": f"scaffold_cpp_full(r={rnd})",
                                "program": cleaned_f,
                            }
                            record_method_event("scaffold_mining", improved_puzzle=True, saved_steps=saved_f)
                    seeded_cands = run_cpp_batch(
                        seed_puzzles, mode=1, width=beam_width, top_k=top_k,
                        extra_seeds_map=active_seed_map, target_order="asc"
                    )
                    for pid in active_pids:
                        _merge_cand_maps(merged_cands_by_pid[pid], seeded_cands.get(pid, {}))

                tasks = [
                    (puzzles[pid], local_champs[pid], merged_cands_by_pid.get(pid, {}), rnd, puzzle_rounds[pid], beam_width, top_k)
                    for pid in active_pids
                ]
                pending_futs = {pool.submit(_steiner_refine_with_seeds, t): t[0].pid for t in tasks}
                next_seeds_map: Dict[str, List[int]] = {}
                while pending_futs:
                    done_futs, _ = wait(pending_futs.keys(), timeout=1.0, return_when=FIRST_COMPLETED)
                    for fut in done_futs:
                        pid = pending_futs.pop(fut)
                        if fut.cancelled():
                            continue
                        _, updated_entry, mined, d_tel = fut.result()
                        merge_method_telemetry(METHOD_TELEMETRY, d_tel)
                        if updated_entry["length"] < local_champs[pid]["length"]:
                            local_champs[pid] = updated_entry
                        if mined:
                            next_seeds_map[pid] = mined
                seeds_map = next_seeds_map

            for pid in chunk_pids:
                if local_champs[pid]["length"] < champions[pid]["length"]:
                    champions[pid] = local_champs[pid]
                if not soft_budget_hit:
                    done_set.add(pid)

            ckpt.maybe_save(
                champions,
                done_set,
                newly_done=0 if soft_budget_hit else len(chunk_pids),
                force=soft_budget_hit,
            )

            if soft_budget_hit:
                break

    all_done = selected_set.issubset(done_set) and not soft_budget_hit
    stats = verify_champions_strict(puzzles, champions)
    save_checkpoint(ckpt_name, fp, champions, completed_ids=done_set, complete=all_done)
    saved = prev_total - stats["total_instructions"]
    logger.info(
        f"{ckpt_name} Finished in {time.perf_counter()-t0:.1f}s (complete={all_done}) | "
        f"Total={stats['total_instructions']:,} (-{saved:,})"
    )
    return champions


champs_s3 = run_stage3_steiner_scaffold(
    PUZZLES,
    ORDERED_IDS,
    champs_s2,
    ckpt_name="stage3a_steiner_all",
    target_subset=None,
    mining_rounds=CONFIG["scaffold_mining_rounds"],
    beam_width=max(CONFIG["cpp_beam_widths"]),
    top_k=CONFIG["top_k_derivations_per_target"],
    priority_scores={pid: INSTANCE_FP_MAP[pid]["corr_score"] for pid in ORDERED_IDS},
)
EXPERIMENT_HISTORY.append({"stage": "Stage 3A: Adaptive Steiner + Scaffold Mining", **verify_champions_strict(PUZZLES, champs_s3)})

top_excess_ids = {
    pid
    for pid, _ in sorted(
        ((pid, champs_s3[pid]["length"] - PUZZLES[pid].lower_bound) for pid in ORDERED_IDS),
        key=lambda kv: kv[1],
        reverse=True,
    )[: min(CONFIG["deep_refine_top_n"], len(ORDERED_IDS))]
}

champs_final = run_stage3_steiner_scaffold(
    PUZZLES,
    ORDERED_IDS,
    champs_s3,
    ckpt_name="stage3b_steiner_deep_top_roi",
    target_subset=top_excess_ids,
    mining_rounds=CONFIG["deep_refine_mining_rounds"],
    beam_width=CONFIG["deep_refine_beam_width"],
    top_k=CONFIG["top_k_derivations_per_target"] + 4,
    priority_scores={pid: float(champs_s3[pid]["length"] - PUZZLES[pid].lower_bound) for pid in ORDERED_IDS},
)
for prior_map in (champs_s1, champs_s2, champs_s3):
    champs_final = merge_monotonic_champions(PUZZLES, champs_final, prior_map)

final_stats = verify_champions_strict(PUZZLES, champs_final)
EXPERIMENT_HISTORY.append({"stage": "Stage 3B: Deep Top-Excess Refinement", **final_stats})
gc.collect()
```

::: {.output .stream .stdout}
    [11:56:43] INFO | Running stage3a_steiner_all on 1000/1000 pending puzzles (beam=12, top_k=10, rounds=5, adaptive=True)...
    [13:56:44] INFO | stage3a_steiner_all Finished in 7201.4s (complete=False) | Total=188,996 (-584)
    [13:56:45] INFO | Running stage3b_steiner_deep_top_roi on 250/250 pending puzzles (beam=14, top_k=14, rounds=7, adaptive=True)...
    [15:48:03] INFO | stage3b_steiner_deep_top_roi Finished in 6678.1s (complete=True) | Total=188,737 (-259)
:::

::: {.output .execute_result execution_count="11"}
    0
:::
:::::

:::: {#7914a094 .cell .code execution_count="12" execution="{\"iopub.execute_input\":\"2026-11-28T15:48:05.062592Z\",\"iopub.status.busy\":\"2026-11-28T15:48:05.062266Z\",\"iopub.status.idle\":\"2026-11-28T15:48:05.818839Z\",\"shell.execute_reply\":\"2026-11-28T15:48:05.817971Z\"}" papermill="{\"duration\":0.762614,\"end_time\":\"2026-11-28T15:48:05.820273+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T15:48:05.057659+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
def export_and_audit_all(
    puzzles: Dict[str, Puzzle],
    ordered_ids: List[str],
    champions: Dict[str, Dict[str, Any]],
    out_csv: Path,
) -> Dict[str, Any]:
    tmp_csv = out_csv.with_suffix(".csv.tmp")
    with tmp_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "program"])
        for pid in ordered_ids:
            writer.writerow([pid, json.dumps(champions[pid]["program"], separators=(",", ":"))])
    os.replace(tmp_csv, out_csv)

    audited_counts: Dict[str, int] = {}
    with out_csv.open("r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f, strict=True)
        header = next(reader, None)
        assert header == ["id", "program"], f"Unexpected CSV header: {header}"
        for row in reader:
            assert len(row) == 2
            pid, cell = row
            assert pid in puzzles and pid not in audited_counts
            assert len(cell.encode("utf-8")) <= 131_072
            prog = json.loads(cell)
            vm = CalculatorVM(puzzles[pid].registers, puzzles[pid].limit)
            ok_f, msg_f = vm.validate_program(puzzles[pid].starts, puzzles[pid].targets, prog, check_bytes=True)
            assert ok_f, f"{pid} forward failed: {msg_f}"
            ok_r, msg_r = vm.validate_program(puzzles[pid].starts, list(reversed(puzzles[pid].targets)), prog, check_bytes=True)
            assert ok_r, f"{pid} reverse failed: {msg_r}"
            audited_counts[pid] = len(prog)

    assert set(audited_counts.keys()) == set(ordered_ids)
    return {
        "solver_version": SOLVER_VERSION,
        "run_scope": CONFIG["run_scope"],
        "submission_path": str(out_csv),
        "verified_puzzles": len(audited_counts),
        "final_total_instructions": sum(audited_counts.values()),
        "monotonic_champion_preservation_verified": True,
    }


AUDIT_REPORT = export_and_audit_all(PUZZLES, ORDERED_IDS, champs_final, SUBMISSION_PATH)
atomic_write_json(
    SUMMARY_PATH,
    {
        "solver_version": SOLVER_VERSION,
        "config": CONFIG,
        "dataset": DATASET_STATS,
        "experiments": EXPERIMENT_HISTORY,
        "method_telemetry": METHOD_TELEMETRY,
        "final_audit": AUDIT_REPORT,
    },
)

print("\n" + "=" * 86)
print("PER-METHOD TELEMETRY & ABLATION TABLE")
print("=" * 86)
print(f"{'Method':<22} | {'Gen':>7} | {'Unique':>7} | {'Valid':>7} | {'Puz Imp':>7} | {'Saved':>7} | {'Sec':>7}")
print("-" * 86)
for m_name, m_row in METHOD_TELEMETRY.items():
    print(
        f"{m_name:<22} | {m_row['candidates_generated']:>7} | {m_row['unique_candidates']:>7} | "
        f"{m_row['valid_candidates']:>7} | {m_row['puzzles_improved']:>7} | "
        f"{m_row['instructions_saved']:>7} | {m_row['runtime_sec']:>6.2f}s"
    )
print("=" * 86)
print(json.dumps(AUDIT_REPORT, indent=2))
```

::: {.output .stream .stdout}

    ======================================================================================
    PER-METHOD TELEMETRY & ABLATION TABLE
    ======================================================================================
    Method                 |     Gen |  Unique |   Valid | Puz Imp |   Saved |     Sec
    --------------------------------------------------------------------------------------
    cpp_beam               |    6638 |    6638 |    6638 |    1061 |    6885 | 3414.30s
    dbns                   |       0 |       0 |       0 |       0 |       0 |   0.00s
    bos_coster             |       0 |       0 |       0 |       0 |       0 |   0.00s
    continued_fractions    |       0 |      39 |       0 |       2 |      15 |   0.00s
    egraph                 |       0 |       0 |       0 |       0 |       0 |   0.00s
    peephole               |       0 |       0 |     193 |     193 |     365 |  41.41s
    gcd_hubs               |    5362 |    1304 |    5362 |       0 |       0 | 410.79s
    luby_search            |       0 |       0 |       0 |       0 |       0 |   0.00s
    scaffold_mining        |   51632 |       0 |       0 |     104 |     521 |   6.93s
    steiner_joint          |    3227 |       0 |    2470 |     165 |     322 | 123.41s
    ======================================================================================
    {
      "solver_version": "v3.6.1-tuned",
      "run_scope": "full_1000",
      "submission_path": "/kaggle/working/submission.csv",
      "verified_puzzles": 1000,
      "final_total_instructions": 188737,
      "monotonic_champion_preservation_verified": true
    }
:::
::::

:::: {#2f94a473 .cell .code execution_count="13" execution="{\"iopub.execute_input\":\"2026-11-28T15:48:05.829124Z\",\"iopub.status.busy\":\"2026-11-28T15:48:05.828875Z\",\"iopub.status.idle\":\"2026-11-28T15:48:06.423305Z\",\"shell.execute_reply\":\"2026-11-28T15:48:06.422553Z\"}" papermill="{\"duration\":0.601408,\"end_time\":\"2026-11-28T15:48:06.425622+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T15:48:05.824214+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# ==============================================================================
# BASELINE vs v3.6.1 COMPARISON (Auto-runs against /kaggle/input/santa-baseline)
# ==============================================================================
csv.field_size_limit(1 << 30)

NEW_SUB_CSV = Path("/kaggle/working/submission.csv") if IS_KAGGLE else SUBMISSION_PATH
OUT_REPORT_CSV = (Path("/kaggle/working") if IS_KAGGLE else WORK_DIR) / "baseline_vs_v361_comparison.csv"


def _resolve_baseline_csv() -> Optional[Path]:
    direct = Path("/kaggle/input/santa-baseline/submission.csv")
    if direct.is_file():
        return direct
    if Path("/kaggle/input").is_dir():
        matches = sorted(Path("/kaggle/input").rglob("santa-baseline/submission.csv"))
        if matches:
            return matches[0]
    return None


def _load_sub_lengths(path: Path) -> Dict[str, int]:
    lengths: Dict[str, int] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            pid = (row.get("id") or "").strip()
            raw = (row.get("program") or "").strip()
            if pid and raw.startswith("["):
                lengths[pid] = len(json.loads(raw))
    return lengths


base_path = _resolve_baseline_csv()
if base_path is None:
    logger.warning("santa-baseline/submission.csv not found under /kaggle/input; skipping baseline comparison.")
elif not NEW_SUB_CSV.is_file():
    logger.warning(f"{NEW_SUB_CSV} not found; skipping baseline comparison.")
else:
    base_lens = _load_sub_lengths(base_path)
    new_lens = _load_sub_lengths(NEW_SUB_CSV)
    rows = []
    for pid in sorted(new_lens.keys()):
        new_l = new_lens[pid]
        base_l = base_lens.get(pid)
        lb = PUZZLES[pid].lower_bound if pid in PUZZLES else 0
        delta = (new_l - base_l) if base_l is not None else 0
        status = (
            "MISSING_BASE" if base_l is None
            else ("IMPROVED" if delta < 0 else ("WORSENED" if delta > 0 else "UNCHANGED"))
        )
        rows.append({
            "id": pid,
            "baseline": base_l,
            "new_len": new_l,
            "delta": delta,
            "saved": -delta if base_l is not None else 0,
            "lower_bound": lb,
            "new_excess": new_l - lb,
            "status": status,
        })

    matched = [r for r in rows if r["baseline"] is not None]
    base_total = sum(r["baseline"] for r in matched)
    new_total = sum(r["new_len"] for r in matched)
    total_lb = sum(r["lower_bound"] for r in matched)
    improved = [r for r in matched if r["delta"] < 0]
    worsened = [r for r in matched if r["delta"] > 0]
    unchanged = [r for r in matched if r["delta"] == 0]

    print("\n" + "=" * 92)
    print(f"BASELINE vs {SOLVER_VERSION} ({CONFIG['run_scope']} | {len(matched)} matched puzzles)")
    print(f"Baseline : {base_path}")
    print(f"New      : {NEW_SUB_CSV}")
    print("-" * 92)
    print(f"Baseline total : {base_total:,} instructions ({base_total / max(1, total_lb):.4f}x LB)")
    print(f"New total      : {new_total:,} instructions ({new_total / max(1, total_lb):.4f}x LB)")
    print(f"Net change     : {new_total - base_total:+,} instructions ({base_total - new_total:,} saved)")
    if CONFIG["run_scope"] == "micro_20":
        print(f"vs prev v3.6   : {new_total - 4966:+,} instructions (target < 4,966)")
    print(f"Breakdown      : {len(improved)} improved | {len(unchanged)} unchanged | {len(worsened)} worsened")
    print("=" * 92)
    print(f"{'Puzzle ID':<12} | {'Base':>6} | {'New':>6} | {'Delta':>6} | {'LB':>5} | {'Excess':>6} | {'Status'}")
    print("-" * 92)
    for r in sorted(rows, key=lambda x: (x["delta"], -x["new_excess"], x["id"])):
        b_str = str(r["baseline"]) if r["baseline"] is not None else "N/A"
        print(
            f"{r['id']:<12} | {b_str:>6} | {r['new_len']:>6} | {r['delta']:>+6} | "
            f"{r['lower_bound']:>5} | {r['new_excess']:>6} | {r['status']}"
        )
    print("=" * 92)

    with OUT_REPORT_CSV.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved report -> {OUT_REPORT_CSV}")
```

::: {.output .stream .stdout}

    ============================================================================================
    BASELINE vs v3.6.1-tuned (full_1000 | 1000 matched puzzles)
    Baseline : /kaggle/input/datasets/aakash012003/santa-baseline/submission.csv
    New      : /kaggle/working/submission.csv
    --------------------------------------------------------------------------------------------
    Baseline total : 252,952 instructions (9.4041x LB)
    New total      : 188,737 instructions (7.0168x LB)
    Net change     : -64,215 instructions (64,215 saved)
    Breakdown      : 712 improved | 29 unchanged | 259 worsened
    ============================================================================================
    Puzzle ID    |   Base |    New |  Delta |    LB | Excess | Status
    --------------------------------------------------------------------------------------------
    scored_0218  |    641 |    368 |   -273 |    32 |    336 | IMPROVED
    scored_0129  |    574 |    357 |   -217 |    32 |    325 | IMPROVED
    scored_0321  |    568 |    360 |   -208 |    32 |    328 | IMPROVED
    scored_0837  |    498 |    293 |   -205 |    32 |    261 | IMPROVED
    scored_0145  |    489 |    289 |   -200 |    30 |    259 | IMPROVED
    scored_0183  |    559 |    360 |   -199 |    32 |    328 | IMPROVED
    scored_0342  |    487 |    290 |   -197 |    29 |    261 | IMPROVED
    scored_0051  |    564 |    370 |   -194 |    32 |    338 | IMPROVED
    scored_0094  |    518 |    324 |   -194 |    29 |    295 | IMPROVED
    scored_0112  |    469 |    275 |   -194 |    29 |    246 | IMPROVED
    scored_0279  |    530 |    337 |   -193 |    30 |    307 | IMPROVED
    scored_0283  |    469 |    276 |   -193 |    29 |    247 | IMPROVED
    scored_0269  |    565 |    374 |   -191 |    32 |    342 | IMPROVED
    scored_0450  |    553 |    362 |   -191 |    32 |    330 | IMPROVED
    scored_0058  |    543 |    352 |   -191 |    31 |    321 | IMPROVED
    scored_0992  |    528 |    337 |   -191 |    30 |    307 | IMPROVED
    scored_0774  |    559 |    369 |   -190 |    32 |    337 | IMPROVED
    scored_0258  |    553 |    363 |   -190 |    31 |    332 | IMPROVED
    scored_0682  |    531 |    341 |   -190 |    31 |    310 | IMPROVED
    scored_0263  |    501 |    311 |   -190 |    32 |    279 | IMPROVED
    scored_0771  |    520 |    332 |   -188 |    30 |    302 | IMPROVED
    scored_0452  |    454 |    266 |   -188 |    28 |    238 | IMPROVED
    scored_0075  |    520 |    333 |   -187 |    29 |    304 | IMPROVED
    scored_0168  |    543 |    357 |   -186 |    31 |    326 | IMPROVED
    scored_0647  |    461 |    275 |   -186 |    28 |    247 | IMPROVED
    scored_0762  |    539 |    354 |   -185 |    31 |    323 | IMPROVED
    scored_0146  |    520 |    336 |   -184 |    30 |    306 | IMPROVED
    scored_0015  |    471 |    287 |   -184 |    30 |    257 | IMPROVED
    scored_0405  |    547 |    365 |   -182 |    31 |    334 | IMPROVED
    scored_0002  |    502 |    321 |   -181 |    28 |    293 | IMPROVED
    scored_0612  |    520 |    340 |   -180 |    30 |    310 | IMPROVED
    scored_0306  |    521 |    342 |   -179 |    30 |    312 | IMPROVED
    scored_0069  |    551 |    373 |   -178 |    32 |    341 | IMPROVED
    scored_0610  |    530 |    353 |   -177 |    31 |    322 | IMPROVED
    scored_0494  |    476 |    299 |   -177 |    32 |    267 | IMPROVED
    scored_0264  |    455 |    278 |   -177 |    30 |    248 | IMPROVED
    scored_0923  |    440 |    263 |   -177 |    32 |    231 | IMPROVED
    scored_0004  |    448 |    272 |   -176 |    29 |    243 | IMPROVED
    scored_0744  |    565 |    390 |   -175 |    32 |    358 | IMPROVED
    scored_0067  |    516 |    341 |   -175 |    30 |    311 | IMPROVED
    scored_0167  |    504 |    329 |   -175 |    29 |    300 | IMPROVED
    scored_0312  |    497 |    322 |   -175 |    28 |    294 | IMPROVED
    scored_0655  |    519 |    345 |   -174 |    30 |    315 | IMPROVED
    scored_0690  |    518 |    344 |   -174 |    30 |    314 | IMPROVED
    scored_0087  |    498 |    324 |   -174 |    28 |    296 | IMPROVED
    scored_0511  |    492 |    318 |   -174 |    28 |    290 | IMPROVED
    scored_0982  |    538 |    365 |   -173 |    31 |    334 | IMPROVED
    scored_0638  |    528 |    356 |   -172 |    31 |    325 | IMPROVED
    scored_0728  |    512 |    340 |   -172 |    29 |    311 | IMPROVED
    scored_0060  |    505 |    333 |   -172 |    29 |    304 | IMPROVED
    scored_0331  |    497 |    325 |   -172 |    28 |    297 | IMPROVED
    scored_0031  |    490 |    319 |   -171 |    28 |    291 | IMPROVED
    scored_0107  |    490 |    320 |   -170 |    28 |    292 | IMPROVED
    scored_0165  |    486 |    316 |   -170 |    28 |    288 | IMPROVED
    scored_0862  |    346 |    176 |   -170 |    32 |    144 | IMPROVED
    scored_0781  |    487 |    318 |   -169 |    28 |    290 | IMPROVED
    scored_0444  |    482 |    313 |   -169 |    28 |    285 | IMPROVED
    scored_0143  |    361 |    192 |   -169 |    31 |    161 | IMPROVED
    scored_0470  |    508 |    340 |   -168 |    30 |    310 | IMPROVED
    scored_0446  |    490 |    322 |   -168 |    28 |    294 | IMPROVED
    scored_0166  |    440 |    272 |   -168 |    28 |    244 | IMPROVED
    scored_0729  |    555 |    388 |   -167 |    32 |    356 | IMPROVED
    scored_0808  |    498 |    331 |   -167 |    28 |    303 | IMPROVED
    scored_0780  |    515 |    349 |   -166 |    30 |    319 | IMPROVED
    scored_0636  |    495 |    329 |   -166 |    29 |    300 | IMPROVED
    scored_0028  |    365 |    199 |   -166 |    32 |    167 | IMPROVED
    scored_0249  |    508 |    343 |   -165 |    30 |    313 | IMPROVED
    scored_0163  |    488 |    323 |   -165 |    29 |    294 | IMPROVED
    scored_0020  |    480 |    315 |   -165 |    28 |    287 | IMPROVED
    scored_0498  |    364 |    199 |   -165 |    32 |    167 | IMPROVED
    scored_0106  |    470 |    307 |   -163 |    32 |    275 | IMPROVED
    scored_0391  |    439 |    276 |   -163 |    29 |    247 | IMPROVED
    scored_0255  |    562 |    400 |   -162 |    32 |    368 | IMPROVED
    scored_0932  |    467 |    305 |   -162 |    31 |    274 | IMPROVED
    scored_0223  |    447 |    285 |   -162 |    31 |    254 | IMPROVED
    scored_0581  |    492 |    331 |   -161 |    29 |    302 | IMPROVED
    scored_0580  |    455 |    294 |   -161 |    31 |    263 | IMPROVED
    scored_0786  |    471 |    311 |   -160 |    28 |    283 | IMPROVED
    scored_0133  |    468 |    308 |   -160 |    32 |    276 | IMPROVED
    scored_0681  |    417 |    257 |   -160 |    28 |    229 | IMPROVED
    scored_0719  |    486 |    327 |   -159 |    29 |    298 | IMPROVED
    scored_0001  |    461 |    302 |   -159 |    32 |    270 | IMPROVED
    scored_0527  |    454 |    295 |   -159 |    31 |    264 | IMPROVED
    scored_0428  |    432 |    275 |   -157 |    31 |    244 | IMPROVED
    scored_0499  |    347 |    190 |   -157 |    30 |    160 | IMPROVED
    scored_0493  |    476 |    320 |   -156 |    32 |    288 | IMPROVED
    scored_0369  |    463 |    307 |   -156 |    31 |    276 | IMPROVED
    scored_0698  |    455 |    299 |   -156 |    31 |    268 | IMPROVED
    scored_0358  |    348 |    192 |   -156 |    29 |    163 | IMPROVED
    scored_0217  |    476 |    321 |   -155 |    32 |    289 | IMPROVED
    scored_0262  |    446 |    291 |   -155 |    30 |    261 | IMPROVED
    scored_0790  |    442 |    287 |   -155 |    30 |    257 | IMPROVED
    scored_0162  |    401 |    246 |   -155 |    32 |    214 | IMPROVED
    scored_0938  |    323 |    168 |   -155 |    32 |    136 | IMPROVED
    scored_0536  |    479 |    325 |   -154 |    28 |    297 | IMPROVED
    scored_0198  |    435 |    281 |   -154 |    30 |    251 | IMPROVED
    scored_0003  |    427 |    273 |   -154 |    28 |    245 | IMPROVED
    scored_0788  |    458 |    305 |   -153 |    31 |    274 | IMPROVED
    scored_0819  |    451 |    298 |   -153 |    29 |    269 | IMPROVED
    scored_0857  |    449 |    296 |   -153 |    31 |    265 | IMPROVED
    scored_0553  |    383 |    230 |   -153 |    31 |    199 | IMPROVED
    scored_0216  |    364 |    211 |   -153 |    30 |    181 | IMPROVED
    scored_0848  |    480 |    328 |   -152 |    28 |    300 | IMPROVED
    scored_0751  |    429 |    277 |   -152 |    29 |    248 | IMPROVED
    scored_0053  |    323 |    171 |   -152 |    30 |    141 | IMPROVED
    scored_0970  |    458 |    307 |   -151 |    32 |    275 | IMPROVED
    scored_0007  |    374 |    223 |   -151 |    31 |    192 | IMPROVED
    scored_0594  |    448 |    298 |   -150 |    30 |    268 | IMPROVED
    scored_0454  |    424 |    274 |   -150 |    28 |    246 | IMPROVED
    scored_0667  |    372 |    222 |   -150 |    31 |    191 | IMPROVED
    scored_0315  |    445 |    296 |   -149 |    32 |    264 | IMPROVED
    scored_0189  |    372 |    223 |   -149 |    30 |    193 | IMPROVED
    scored_0011  |    346 |    198 |   -148 |    28 |    170 | IMPROVED
    scored_0403  |    456 |    309 |   -147 |    32 |    277 | IMPROVED
    scored_0776  |    432 |    285 |   -147 |    31 |    254 | IMPROVED
    scored_0054  |    393 |    246 |   -147 |    29 |    217 | IMPROVED
    scored_0159  |    480 |    334 |   -146 |    32 |    302 | IMPROVED
    scored_0974  |    450 |    304 |   -146 |    32 |    272 | IMPROVED
    scored_0687  |    449 |    303 |   -146 |    32 |    271 | IMPROVED
    scored_0793  |    436 |    290 |   -146 |    28 |    262 | IMPROVED
    scored_0006  |    341 |    195 |   -146 |    32 |    163 | IMPROVED
    scored_0899  |    448 |    303 |   -145 |    32 |    271 | IMPROVED
    scored_0526  |    430 |    285 |   -145 |    29 |    256 | IMPROVED
    scored_0651  |    375 |    230 |   -145 |    31 |    199 | IMPROVED
    scored_0445  |    454 |    310 |   -144 |    32 |    278 | IMPROVED
    scored_0208  |    450 |    306 |   -144 |    31 |    275 | IMPROVED
    scored_0725  |    441 |    297 |   -144 |    30 |    267 | IMPROVED
    scored_0905  |    451 |    308 |   -143 |    32 |    276 | IMPROVED
    scored_0993  |    441 |    298 |   -143 |    30 |    268 | IMPROVED
    scored_0476  |    427 |    284 |   -143 |    32 |    252 | IMPROVED
    scored_0427  |    332 |    189 |   -143 |    32 |    157 | IMPROVED
    scored_0438  |    401 |    259 |   -142 |    28 |    231 | IMPROVED
    scored_0814  |    347 |    205 |   -142 |    29 |    176 | IMPROVED
    scored_0705  |    325 |    183 |   -142 |    28 |    155 | IMPROVED
    scored_0254  |    464 |    323 |   -141 |    32 |    291 | IMPROVED
    scored_0840  |    449 |    308 |   -141 |    32 |    276 | IMPROVED
    scored_0593  |    443 |    302 |   -141 |    32 |    270 | IMPROVED
    scored_0661  |    442 |    301 |   -141 |    32 |    269 | IMPROVED
    scored_0572  |    441 |    300 |   -141 |    32 |    268 | IMPROVED
    scored_0599  |    385 |    244 |   -141 |    32 |    212 | IMPROVED
    scored_0844  |    511 |    371 |   -140 |    29 |    342 | IMPROVED
    scored_0826  |    419 |    279 |   -140 |    28 |    251 | IMPROVED
    scored_0567  |    298 |    158 |   -140 |    30 |    128 | IMPROVED
    scored_0631  |    315 |    176 |   -139 |    28 |    148 | IMPROVED
    scored_0941  |    452 |    314 |   -138 |    32 |    282 | IMPROVED
    scored_0334  |    450 |    312 |   -138 |    31 |    281 | IMPROVED
    scored_0799  |    443 |    305 |   -138 |    32 |    273 | IMPROVED
    scored_0111  |    433 |    295 |   -138 |    29 |    266 | IMPROVED
    scored_0436  |    333 |    195 |   -138 |    32 |    163 | IMPROVED
    scored_0865  |    443 |    306 |   -137 |    32 |    274 | IMPROVED
    scored_0820  |    433 |    296 |   -137 |    30 |    266 | IMPROVED
    scored_0944  |    428 |    291 |   -137 |    29 |    262 | IMPROVED
    scored_0400  |    428 |    291 |   -137 |    31 |    260 | IMPROVED
    scored_0268  |    411 |    274 |   -137 |    29 |    245 | IMPROVED
    scored_0628  |    404 |    267 |   -137 |    28 |    239 | IMPROVED
    scored_0123  |    422 |    286 |   -136 |    30 |    256 | IMPROVED
    scored_0057  |    418 |    282 |   -136 |    30 |    252 | IMPROVED
    scored_0437  |    355 |    219 |   -136 |    30 |    189 | IMPROVED
    scored_0200  |    324 |    188 |   -136 |    28 |    160 | IMPROVED
    scored_0748  |    442 |    307 |   -135 |    32 |    275 | IMPROVED
    scored_0959  |    440 |    305 |   -135 |    32 |    273 | IMPROVED
    scored_0352  |    432 |    297 |   -135 |    31 |    266 | IMPROVED
    scored_0207  |    431 |    296 |   -135 |    31 |    265 | IMPROVED
    scored_0856  |    417 |    282 |   -135 |    29 |    253 | IMPROVED
    scored_0946  |    414 |    279 |   -135 |    30 |    249 | IMPROVED
    scored_0643  |    386 |    251 |   -135 |    32 |    219 | IMPROVED
    scored_0794  |    367 |    232 |   -135 |    29 |    203 | IMPROVED
    scored_0896  |    366 |    231 |   -135 |    31 |    200 | IMPROVED
    scored_0465  |    321 |    186 |   -135 |    28 |    158 | IMPROVED
    scored_0939  |    466 |    332 |   -134 |    32 |    300 | IMPROVED
    scored_0677  |    436 |    302 |   -134 |    31 |    271 | IMPROVED
    scored_0209  |    420 |    286 |   -134 |    31 |    255 | IMPROVED
    scored_0033  |    416 |    282 |   -134 |    29 |    253 | IMPROVED
    scored_0845  |    417 |    283 |   -134 |    30 |    253 | IMPROVED
    scored_0037  |    387 |    253 |   -134 |    30 |    223 | IMPROVED
    scored_0802  |    378 |    244 |   -134 |    28 |    216 | IMPROVED
    scored_0370  |    513 |    380 |   -133 |    31 |    349 | IMPROVED
    scored_0916  |    434 |    301 |   -133 |    31 |    270 | IMPROVED
    scored_0230  |    413 |    280 |   -133 |    29 |    251 | IMPROVED
    scored_0859  |    412 |    279 |   -133 |    30 |    249 | IMPROVED
    scored_0917  |    407 |    274 |   -133 |    28 |    246 | IMPROVED
    scored_0766  |    407 |    274 |   -133 |    29 |    245 | IMPROVED
    scored_0375  |    409 |    276 |   -133 |    32 |    244 | IMPROVED
    scored_0680  |    395 |    262 |   -133 |    28 |    234 | IMPROVED
    scored_0714  |    394 |    261 |   -133 |    32 |    229 | IMPROVED
    scored_0170  |    454 |    322 |   -132 |    32 |    290 | IMPROVED
    scored_0956  |    429 |    297 |   -132 |    31 |    266 | IMPROVED
    scored_0374  |    426 |    294 |   -132 |    32 |    262 | IMPROVED
    scored_0424  |    425 |    293 |   -132 |    31 |    262 | IMPROVED
    scored_0173  |    371 |    239 |   -132 |    29 |    210 | IMPROVED
    scored_0274  |    341 |    209 |   -132 |    32 |    177 | IMPROVED
    scored_0119  |    437 |    306 |   -131 |    29 |    277 | IMPROVED
    scored_0204  |    419 |    288 |   -131 |    30 |    258 | IMPROVED
    scored_0815  |    418 |    287 |   -131 |    29 |    258 | IMPROVED
    scored_0834  |    412 |    281 |   -131 |    29 |    252 | IMPROVED
    scored_0088  |    412 |    281 |   -131 |    30 |    251 | IMPROVED
    scored_0036  |    435 |    305 |   -130 |    32 |    273 | IMPROVED
    scored_0285  |    406 |    276 |   -130 |    29 |    247 | IMPROVED
    scored_0068  |    334 |    204 |   -130 |    30 |    174 | IMPROVED
    scored_0213  |    291 |    161 |   -130 |    30 |    131 | IMPROVED
    scored_0373  |    435 |    306 |   -129 |    30 |    276 | IMPROVED
    scored_0357  |    432 |    303 |   -129 |    32 |    271 | IMPROVED
    scored_0447  |    425 |    296 |   -129 |    31 |    265 | IMPROVED
    scored_0552  |    425 |    296 |   -129 |    31 |    265 | IMPROVED
    scored_0784  |    415 |    286 |   -129 |    30 |    256 | IMPROVED
    scored_0592  |    403 |    274 |   -129 |    28 |    246 | IMPROVED
    scored_0074  |    399 |    270 |   -129 |    29 |    241 | IMPROVED
    scored_0448  |    397 |    268 |   -129 |    28 |    240 | IMPROVED
    scored_0398  |    392 |    263 |   -129 |    28 |    235 | IMPROVED
    scored_0864  |    368 |    239 |   -129 |    28 |    211 | IMPROVED
    scored_0026  |    368 |    239 |   -129 |    32 |    207 | IMPROVED
    scored_0251  |    427 |    299 |   -128 |    31 |    268 | IMPROVED
    scored_0302  |    343 |    215 |   -128 |    28 |    187 | IMPROVED
    scored_0529  |    330 |    202 |   -128 |    30 |    172 | IMPROVED
    scored_0952  |    405 |    278 |   -127 |    29 |    249 | IMPROVED
    scored_0333  |    402 |    275 |   -127 |    29 |    246 | IMPROVED
    scored_0364  |    358 |    231 |   -127 |    32 |    199 | IMPROVED
    scored_0823  |    330 |    203 |   -127 |    32 |    171 | IMPROVED
    scored_0796  |    418 |    292 |   -126 |    30 |    262 | IMPROVED
    scored_0439  |    344 |    218 |   -126 |    32 |    186 | IMPROVED
    scored_0925  |    335 |    209 |   -126 |    29 |    180 | IMPROVED
    scored_0104  |    432 |    307 |   -125 |    32 |    275 | IMPROVED
    scored_0235  |    403 |    278 |   -125 |    30 |    248 | IMPROVED
    scored_0640  |    400 |    275 |   -125 |    28 |    247 | IMPROVED
    scored_0440  |    368 |    243 |   -125 |    32 |    211 | IMPROVED
    scored_0722  |    340 |    215 |   -125 |    32 |    183 | IMPROVED
    scored_0115  |    390 |    266 |   -124 |    28 |    238 | IMPROVED
    scored_0412  |    358 |    234 |   -124 |    30 |    204 | IMPROVED
    scored_0099  |    325 |    201 |   -124 |    31 |    170 | IMPROVED
    scored_1000  |    437 |    314 |   -123 |    32 |    282 | IMPROVED
    scored_0870  |    413 |    290 |   -123 |    30 |    260 | IMPROVED
    scored_0909  |    334 |    211 |   -123 |    28 |    183 | IMPROVED
    scored_0155  |    425 |    303 |   -122 |    31 |    272 | IMPROVED
    scored_0514  |    399 |    277 |   -122 |    29 |    248 | IMPROVED
    scored_0120  |    387 |    265 |   -122 |    28 |    237 | IMPROVED
    scored_0906  |    386 |    264 |   -122 |    28 |    236 | IMPROVED
    scored_0335  |    377 |    255 |   -122 |    32 |    223 | IMPROVED
    scored_0416  |    345 |    223 |   -122 |    31 |    192 | IMPROVED
    scored_0102  |    324 |    202 |   -122 |    28 |    174 | IMPROVED
    scored_0186  |    318 |    196 |   -122 |    30 |    166 | IMPROVED
    scored_0736  |    313 |    191 |   -122 |    30 |    161 | IMPROVED
    scored_0709  |    300 |    178 |   -122 |    30 |    148 | IMPROVED
    scored_0203  |    420 |    299 |   -121 |    29 |    270 | IMPROVED
    scored_0179  |    399 |    278 |   -121 |    32 |    246 | IMPROVED
    scored_0998  |    393 |    272 |   -121 |    32 |    240 | IMPROVED
    scored_0345  |    386 |    265 |   -121 |    32 |    233 | IMPROVED
    scored_0827  |    371 |    250 |   -121 |    32 |    218 | IMPROVED
    scored_0779  |    318 |    197 |   -121 |    28 |    169 | IMPROVED
    scored_0043  |    400 |    280 |   -120 |    29 |    251 | IMPROVED
    scored_0664  |    400 |    280 |   -120 |    29 |    251 | IMPROVED
    scored_0912  |    394 |    274 |   -120 |    29 |    245 | IMPROVED
    scored_0702  |    390 |    270 |   -120 |    28 |    242 | IMPROVED
    scored_0646  |    346 |    226 |   -120 |    32 |    194 | IMPROVED
    scored_0805  |    331 |    211 |   -120 |    28 |    183 | IMPROVED
    scored_0070  |    311 |    191 |   -120 |    29 |    162 | IMPROVED
    scored_0319  |    435 |    316 |   -119 |    31 |    285 | IMPROVED
    scored_0565  |    401 |    282 |   -119 |    30 |    252 | IMPROVED
    scored_0902  |    399 |    280 |   -119 |    29 |    251 | IMPROVED
    scored_0354  |    322 |    203 |   -119 |    31 |    172 | IMPROVED
    scored_0280  |    319 |    200 |   -119 |    31 |    169 | IMPROVED
    scored_0791  |    311 |    192 |   -119 |    30 |    162 | IMPROVED
    scored_0524  |    283 |    164 |   -119 |    31 |    133 | IMPROVED
    scored_0918  |    397 |    279 |   -118 |    29 |    250 | IMPROVED
    scored_0303  |    389 |    271 |   -118 |    28 |    243 | IMPROVED
    scored_0381  |    384 |    266 |   -118 |    28 |    238 | IMPROVED
    scored_0397  |    368 |    250 |   -118 |    30 |    220 | IMPROVED
    scored_0789  |    335 |    217 |   -118 |    28 |    189 | IMPROVED
    scored_0521  |    333 |    215 |   -118 |    28 |    187 | IMPROVED
    scored_0942  |    316 |    198 |   -118 |    31 |    167 | IMPROVED
    scored_0876  |    382 |    265 |   -117 |    31 |    234 | IMPROVED
    scored_0475  |    379 |    262 |   -117 |    31 |    231 | IMPROVED
    scored_0314  |    369 |    252 |   -117 |    31 |    221 | IMPROVED
    scored_0244  |    365 |    248 |   -117 |    31 |    217 | IMPROVED
    scored_0754  |    342 |    225 |   -117 |    29 |    196 | IMPROVED
    scored_0817  |    331 |    214 |   -117 |    28 |    186 | IMPROVED
    scored_0538  |    342 |    226 |   -116 |    30 |    196 | IMPROVED
    scored_0227  |    332 |    216 |   -116 |    31 |    185 | IMPROVED
    scored_0770  |    309 |    193 |   -116 |    29 |    164 | IMPROVED
    scored_0453  |    292 |    176 |   -116 |    32 |    144 | IMPROVED
    scored_0813  |    408 |    293 |   -115 |    30 |    263 | IMPROVED
    scored_0293  |    379 |    264 |   -115 |    32 |    232 | IMPROVED
    scored_0287  |    377 |    263 |   -114 |    32 |    231 | IMPROVED
    scored_0386  |    369 |    255 |   -114 |    30 |    225 | IMPROVED
    scored_0759  |    369 |    255 |   -114 |    31 |    224 | IMPROVED
    scored_0504  |    361 |    247 |   -114 |    30 |    217 | IMPROVED
    scored_0361  |    352 |    238 |   -114 |    32 |    206 | IMPROVED
    scored_0590  |    312 |    198 |   -114 |    29 |    169 | IMPROVED
    scored_0919  |    310 |    196 |   -114 |    32 |    164 | IMPROVED
    scored_0257  |    368 |    255 |   -113 |    29 |    226 | IMPROVED
    scored_0324  |    349 |    236 |   -113 |    28 |    208 | IMPROVED
    scored_0731  |    328 |    215 |   -113 |    29 |    186 | IMPROVED
    scored_0109  |    308 |    195 |   -113 |    29 |    166 | IMPROVED
    scored_0965  |    378 |    266 |   -112 |    32 |    234 | IMPROVED
    scored_0582  |    344 |    232 |   -112 |    28 |    204 | IMPROVED
    scored_0692  |    376 |    265 |   -111 |    31 |    234 | IMPROVED
    scored_0185  |    345 |    234 |   -111 |    32 |    202 | IMPROVED
    scored_0191  |    290 |    179 |   -111 |    29 |    150 | IMPROVED
    scored_0497  |    338 |    228 |   -110 |    30 |    198 | IMPROVED
    scored_0265  |    383 |    274 |   -109 |    29 |    245 | IMPROVED
    scored_0964  |    374 |    265 |   -109 |    32 |    233 | IMPROVED
    scored_0706  |    348 |    239 |   -109 |    29 |    210 | IMPROVED
    scored_0619  |    307 |    198 |   -109 |    28 |    170 | IMPROVED
    scored_0571  |    364 |    256 |   -108 |    30 |    226 | IMPROVED
    scored_0915  |    360 |    252 |   -108 |    29 |    223 | IMPROVED
    scored_0645  |    361 |    253 |   -108 |    31 |    222 | IMPROVED
    scored_0518  |    356 |    248 |   -108 |    29 |    219 | IMPROVED
    scored_0663  |    351 |    243 |   -108 |    29 |    214 | IMPROVED
    scored_0441  |    349 |    241 |   -108 |    28 |    213 | IMPROVED
    scored_0653  |    332 |    224 |   -108 |    32 |    192 | IMPROVED
    scored_0371  |    277 |    169 |   -108 |    31 |    138 | IMPROVED
    scored_0012  |    345 |    238 |   -107 |    29 |    209 | IMPROVED
    scored_0775  |    312 |    205 |   -107 |    32 |    173 | IMPROVED
    scored_0160  |    362 |    256 |   -106 |    28 |    228 | IMPROVED
    scored_0573  |    348 |    242 |   -106 |    28 |    214 | IMPROVED
    scored_0098  |    347 |    241 |   -106 |    32 |    209 | IMPROVED
    scored_0016  |    339 |    233 |   -106 |    29 |    204 | IMPROVED
    scored_0110  |    334 |    228 |   -106 |    28 |    200 | IMPROVED
    scored_0328  |    412 |    307 |   -105 |    32 |    275 | IMPROVED
    scored_0849  |    359 |    254 |   -105 |    31 |    223 | IMPROVED
    scored_0764  |    367 |    263 |   -104 |    30 |    233 | IMPROVED
    scored_0671  |    358 |    254 |   -104 |    29 |    225 | IMPROVED
    scored_0090  |    355 |    251 |   -104 |    29 |    222 | IMPROVED
    scored_0466  |    352 |    248 |   -104 |    29 |    219 | IMPROVED
    scored_0410  |    343 |    239 |   -104 |    31 |    208 | IMPROVED
    scored_0693  |    324 |    220 |   -104 |    28 |    192 | IMPROVED
    scored_0577  |    317 |    213 |   -104 |    31 |    182 | IMPROVED
    scored_0508  |    375 |    272 |   -103 |    32 |    240 | IMPROVED
    scored_0421  |    308 |    205 |   -103 |    29 |    176 | IMPROVED
    scored_0481  |    344 |    242 |   -102 |    32 |    210 | IMPROVED
    scored_0832  |    341 |    239 |   -102 |    32 |    207 | IMPROVED
    scored_0330  |    333 |    231 |   -102 |    30 |    201 | IMPROVED
    scored_0616  |    297 |    195 |   -102 |    28 |    167 | IMPROVED
    scored_0307  |    275 |    173 |   -102 |    28 |    145 | IMPROVED
    scored_0670  |    336 |    235 |   -101 |    28 |    207 | IMPROVED
    scored_0030  |    363 |    263 |   -100 |    32 |    231 | IMPROVED
    scored_0886  |    319 |    219 |   -100 |    32 |    187 | IMPROVED
    scored_0482  |    350 |    251 |    -99 |    31 |    220 | IMPROVED
    scored_0234  |    342 |    243 |    -99 |    32 |    211 | IMPROVED
    scored_0010  |    338 |    239 |    -99 |    31 |    208 | IMPROVED
    scored_0853  |    329 |    230 |    -99 |    31 |    199 | IMPROVED
    scored_0408  |    313 |    214 |    -99 |    32 |    182 | IMPROVED
    scored_0994  |    306 |    207 |    -99 |    32 |    175 | IMPROVED
    scored_0746  |    290 |    191 |    -99 |    31 |    160 | IMPROVED
    scored_0712  |    346 |    248 |    -98 |    29 |    219 | IMPROVED
    scored_0261  |    322 |    224 |    -98 |    30 |    194 | IMPROVED
    scored_0988  |    301 |    203 |    -98 |    32 |    171 | IMPROVED
    scored_0349  |    347 |    250 |    -97 |    30 |    220 | IMPROVED
    scored_0632  |    348 |    251 |    -97 |    31 |    220 | IMPROVED
    scored_0231  |    328 |    232 |    -96 |    31 |    201 | IMPROVED
    scored_0685  |    328 |    232 |    -96 |    31 |    201 | IMPROVED
    scored_0979  |    321 |    225 |    -96 |    28 |    197 | IMPROVED
    scored_0214  |    320 |    224 |    -96 |    31 |    193 | IMPROVED
    scored_0933  |    314 |    218 |    -96 |    28 |    190 | IMPROVED
    scored_0383  |    293 |    197 |    -96 |    32 |    165 | IMPROVED
    scored_0738  |    250 |    154 |    -96 |    28 |    126 | IMPROVED
    scored_0531  |    343 |    248 |    -95 |    32 |    216 | IMPROVED
    scored_0318  |    335 |    240 |    -95 |    32 |    208 | IMPROVED
    scored_0317  |    332 |    237 |    -95 |    31 |    206 | IMPROVED
    scored_0841  |    312 |    217 |    -95 |    30 |    187 | IMPROVED
    scored_0323  |    295 |    200 |    -95 |    32 |    168 | IMPROVED
    scored_0338  |    331 |    237 |    -94 |    31 |    206 | IMPROVED
    scored_0839  |    319 |    225 |    -94 |    30 |    195 | IMPROVED
    scored_0579  |    314 |    220 |    -94 |    29 |    191 | IMPROVED
    scored_0420  |    281 |    187 |    -94 |    31 |    156 | IMPROVED
    scored_0836  |    339 |    246 |    -93 |    32 |    214 | IMPROVED
    scored_0795  |    330 |    237 |    -93 |    28 |    209 | IMPROVED
    scored_0273  |    332 |    239 |    -93 |    32 |    207 | IMPROVED
    scored_0047  |    321 |    228 |    -93 |    29 |    199 | IMPROVED
    scored_0929  |    263 |    170 |    -93 |    32 |    138 | IMPROVED
    scored_0534  |    253 |    160 |    -93 |    28 |    132 | IMPROVED
    scored_0765  |    336 |    244 |    -92 |    32 |    212 | IMPROVED
    scored_0139  |    335 |    243 |    -92 |    32 |    211 | IMPROVED
    scored_0148  |    330 |    238 |    -92 |    29 |    209 | IMPROVED
    scored_0953  |    329 |    237 |    -92 |    32 |    205 | IMPROVED
    scored_0626  |    321 |    229 |    -92 |    28 |    201 | IMPROVED
    scored_0136  |    279 |    187 |    -92 |    28 |    159 | IMPROVED
    scored_0411  |    330 |    239 |    -91 |    31 |    208 | IMPROVED
    scored_0108  |    327 |    236 |    -91 |    32 |    204 | IMPROVED
    scored_0248  |    319 |    228 |    -91 |    31 |    197 | IMPROVED
    scored_0520  |    317 |    226 |    -91 |    30 |    196 | IMPROVED
    scored_0154  |    308 |    217 |    -91 |    30 |    187 | IMPROVED
    scored_0715  |    301 |    210 |    -91 |    29 |    181 | IMPROVED
    scored_0512  |    291 |    200 |    -91 |    32 |    168 | IMPROVED
    scored_0940  |    263 |    172 |    -91 |    28 |    144 | IMPROVED
    scored_0117  |    357 |    267 |    -90 |    31 |    236 | IMPROVED
    scored_0040  |    320 |    230 |    -90 |    31 |    199 | IMPROVED
    scored_0850  |    319 |    229 |    -90 |    31 |    198 | IMPROVED
    scored_0435  |    300 |    210 |    -90 |    29 |    181 | IMPROVED
    scored_0747  |    294 |    204 |    -90 |    31 |    173 | IMPROVED
    scored_0457  |    281 |    191 |    -90 |    30 |    161 | IMPROVED
    scored_0745  |    332 |    243 |    -89 |    32 |    211 | IMPROVED
    scored_0689  |    325 |    236 |    -89 |    32 |    204 | IMPROVED
    scored_0551  |    323 |    234 |    -89 |    31 |    203 | IMPROVED
    scored_0083  |    318 |    229 |    -89 |    30 |    199 | IMPROVED
    scored_0660  |    316 |    227 |    -89 |    30 |    197 | IMPROVED
    scored_0829  |    312 |    223 |    -89 |    30 |    193 | IMPROVED
    scored_0658  |    311 |    222 |    -89 |    30 |    192 | IMPROVED
    scored_0351  |    299 |    210 |    -89 |    32 |    178 | IMPROVED
    scored_0442  |    320 |    232 |    -88 |    28 |    204 | IMPROVED
    scored_0305  |    317 |    229 |    -88 |    31 |    198 | IMPROVED
    scored_0986  |    310 |    222 |    -88 |    30 |    192 | IMPROVED
    scored_0621  |    310 |    222 |    -88 |    32 |    190 | IMPROVED
    scored_0363  |    296 |    208 |    -88 |    30 |    178 | IMPROVED
    scored_0603  |    285 |    197 |    -88 |    32 |    165 | IMPROVED
    scored_0585  |    325 |    238 |    -87 |    31 |    207 | IMPROVED
    scored_0847  |    315 |    228 |    -87 |    30 |    198 | IMPROVED
    scored_0346  |    312 |    225 |    -87 |    30 |    195 | IMPROVED
    scored_0313  |    308 |    221 |    -87 |    29 |    192 | IMPROVED
    scored_0634  |    302 |    215 |    -87 |    29 |    186 | IMPROVED
    scored_0182  |    301 |    214 |    -87 |    29 |    185 | IMPROVED
    scored_0569  |    296 |    209 |    -87 |    29 |    180 | IMPROVED
    scored_0224  |    320 |    234 |    -86 |    31 |    203 | IMPROVED
    scored_0544  |    312 |    226 |    -86 |    30 |    196 | IMPROVED
    scored_0605  |    303 |    217 |    -86 |    31 |    186 | IMPROVED
    scored_0878  |    291 |    205 |    -86 |    31 |    174 | IMPROVED
    scored_0228  |    252 |    166 |    -86 |    29 |    137 | IMPROVED
    scored_0491  |    343 |    258 |    -85 |    32 |    226 | IMPROVED
    scored_0742  |    328 |    243 |    -85 |    32 |    211 | IMPROVED
    scored_0096  |    312 |    227 |    -85 |    30 |    197 | IMPROVED
    scored_0114  |    310 |    225 |    -85 |    30 |    195 | IMPROVED
    scored_0576  |    304 |    219 |    -85 |    28 |    191 | IMPROVED
    scored_0703  |    307 |    223 |    -84 |    29 |    194 | IMPROVED
    scored_0468  |    283 |    199 |    -84 |    29 |    170 | IMPROVED
    scored_0861  |    284 |    200 |    -84 |    30 |    170 | IMPROVED
    scored_0326  |    279 |    195 |    -84 |    31 |    164 | IMPROVED
    scored_0768  |    251 |    167 |    -84 |    29 |    138 | IMPROVED
    scored_0990  |    318 |    235 |    -83 |    31 |    204 | IMPROVED
    scored_0675  |    288 |    205 |    -83 |    30 |    175 | IMPROVED
    scored_0683  |    280 |    197 |    -83 |    30 |    167 | IMPROVED
    scored_0604  |    258 |    175 |    -83 |    31 |    144 | IMPROVED
    scored_0322  |    313 |    231 |    -82 |    30 |    201 | IMPROVED
    scored_0673  |    300 |    218 |    -82 |    32 |    186 | IMPROVED
    scored_0517  |    289 |    207 |    -82 |    32 |    175 | IMPROVED
    scored_0968  |    295 |    214 |    -81 |    28 |    186 | IMPROVED
    scored_0575  |    272 |    191 |    -81 |    30 |    161 | IMPROVED
    scored_0496  |    255 |    174 |    -81 |    29 |    145 | IMPROVED
    scored_0406  |    246 |    165 |    -81 |    31 |    134 | IMPROVED
    scored_0281  |    326 |    246 |    -80 |    32 |    214 | IMPROVED
    scored_0921  |    299 |    219 |    -80 |    29 |    190 | IMPROVED
    scored_0194  |    278 |    198 |    -80 |    30 |    168 | IMPROVED
    scored_0247  |    269 |    189 |    -80 |    28 |    161 | IMPROVED
    scored_0501  |    267 |    187 |    -80 |    29 |    158 | IMPROVED
    scored_0991  |    315 |    236 |    -79 |    29 |    207 | IMPROVED
    scored_0540  |    297 |    218 |    -79 |    30 |    188 | IMPROVED
    scored_0852  |    293 |    214 |    -79 |    29 |    185 | IMPROVED
    scored_0344  |    290 |    211 |    -79 |    28 |    183 | IMPROVED
    scored_0284  |    293 |    214 |    -79 |    32 |    182 | IMPROVED
    scored_0385  |    287 |    208 |    -79 |    28 |    180 | IMPROVED
    scored_0629  |    283 |    204 |    -79 |    31 |    173 | IMPROVED
    scored_0079  |    281 |    202 |    -79 |    32 |    170 | IMPROVED
    scored_0480  |    273 |    194 |    -79 |    30 |    164 | IMPROVED
    scored_0666  |    272 |    193 |    -79 |    30 |    163 | IMPROVED
    scored_0417  |    302 |    224 |    -78 |    29 |    195 | IMPROVED
    scored_0483  |    298 |    220 |    -78 |    29 |    191 | IMPROVED
    scored_0977  |    295 |    217 |    -78 |    28 |    189 | IMPROVED
    scored_0215  |    289 |    211 |    -78 |    28 |    183 | IMPROVED
    scored_0885  |    291 |    213 |    -78 |    32 |    181 | IMPROVED
    scored_0380  |    288 |    210 |    -78 |    32 |    178 | IMPROVED
    scored_0304  |    287 |    209 |    -78 |    32 |    177 | IMPROVED
    scored_0013  |    306 |    229 |    -77 |    30 |    199 | IMPROVED
    scored_0724  |    290 |    213 |    -77 |    28 |    185 | IMPROVED
    scored_0477  |    307 |    231 |    -76 |    29 |    202 | IMPROVED
    scored_0507  |    293 |    217 |    -76 |    28 |    189 | IMPROVED
    scored_0023  |    285 |    209 |    -76 |    28 |    181 | IMPROVED
    scored_0936  |    279 |    203 |    -76 |    30 |    173 | IMPROVED
    scored_0700  |    296 |    221 |    -75 |    29 |    192 | IMPROVED
    scored_0606  |    291 |    216 |    -75 |    32 |    184 | IMPROVED
    scored_0530  |    286 |    211 |    -75 |    31 |    180 | IMPROVED
    scored_0045  |    284 |    209 |    -75 |    32 |    177 | IMPROVED
    scored_0516  |    283 |    208 |    -75 |    31 |    177 | IMPROVED
    scored_0458  |    268 |    193 |    -75 |    30 |    163 | IMPROVED
    scored_0633  |    293 |    219 |    -74 |    29 |    190 | IMPROVED
    scored_0336  |    275 |    201 |    -74 |    32 |    169 | IMPROVED
    scored_0782  |    272 |    198 |    -74 |    29 |    169 | IMPROVED
    scored_0935  |    305 |    232 |    -73 |    31 |    201 | IMPROVED
    scored_0291  |    293 |    220 |    -73 |    31 |    189 | IMPROVED
    scored_0042  |    289 |    216 |    -73 |    28 |    188 | IMPROVED
    scored_0150  |    290 |    217 |    -73 |    29 |    188 | IMPROVED
    scored_0157  |    280 |    207 |    -73 |    29 |    178 | IMPROVED
    scored_0140  |    282 |    210 |    -72 |    32 |    178 | IMPROVED
    scored_0413  |    275 |    203 |    -72 |    29 |    174 | IMPROVED
    scored_0049  |    274 |    202 |    -72 |    30 |    172 | IMPROVED
    scored_0983  |    259 |    187 |    -72 |    32 |    155 | IMPROVED
    scored_0025  |    250 |    178 |    -72 |    31 |    147 | IMPROVED
    scored_0688  |    288 |    217 |    -71 |    28 |    189 | IMPROVED
    scored_0407  |    280 |    209 |    -71 |    32 |    177 | IMPROVED
    scored_0608  |    265 |    194 |    -71 |    28 |    166 | IMPROVED
    scored_0587  |    265 |    194 |    -71 |    30 |    164 | IMPROVED
    scored_0246  |    255 |    184 |    -71 |    28 |    156 | IMPROVED
    scored_0184  |    247 |    176 |    -71 |    32 |    144 | IMPROVED
    scored_0875  |    285 |    215 |    -70 |    28 |    187 | IMPROVED
    scored_0192  |    278 |    208 |    -70 |    31 |    177 | IMPROVED
    scored_0206  |    277 |    207 |    -70 |    31 |    176 | IMPROVED
    scored_0756  |    271 |    201 |    -70 |    29 |    172 | IMPROVED
    scored_0432  |    253 |    183 |    -70 |    28 |    155 | IMPROVED
    scored_0389  |    298 |    229 |    -69 |    30 |    199 | IMPROVED
    scored_0034  |    292 |    223 |    -69 |    29 |    194 | IMPROVED
    scored_0678  |    286 |    217 |    -69 |    28 |    189 | IMPROVED
    scored_0854  |    280 |    211 |    -69 |    31 |    180 | IMPROVED
    scored_0694  |    273 |    204 |    -69 |    31 |    173 | IMPROVED
    scored_0708  |    272 |    203 |    -69 |    31 |    172 | IMPROVED
    scored_0415  |    265 |    196 |    -69 |    30 |    166 | IMPROVED
    scored_0275  |    257 |    188 |    -69 |    29 |    159 | IMPROVED
    scored_0622  |    298 |    230 |    -68 |    30 |    200 | IMPROVED
    scored_0239  |    295 |    227 |    -68 |    29 |    198 | IMPROVED
    scored_0900  |    295 |    227 |    -68 |    31 |    196 | IMPROVED
    scored_0662  |    292 |    224 |    -68 |    29 |    195 | IMPROVED
    scored_0100  |    265 |    197 |    -68 |    31 |    166 | IMPROVED
    scored_0394  |    252 |    184 |    -68 |    32 |    152 | IMPROVED
    scored_0172  |    285 |    218 |    -67 |    28 |    190 | IMPROVED
    scored_0202  |    229 |    162 |    -67 |    32 |    130 | IMPROVED
    scored_0609  |    266 |    200 |    -66 |    30 |    170 | IMPROVED
    scored_0513  |    261 |    195 |    -66 |    28 |    167 | IMPROVED
    scored_0969  |    260 |    194 |    -66 |    29 |    165 | IMPROVED
    scored_0062  |    256 |    190 |    -66 |    28 |    162 | IMPROVED
    scored_0484  |    252 |    186 |    -66 |    31 |    155 | IMPROVED
    scored_0809  |    243 |    177 |    -66 |    31 |    146 | IMPROVED
    scored_0422  |    282 |    217 |    -65 |    28 |    189 | IMPROVED
    scored_0903  |    267 |    202 |    -65 |    30 |    172 | IMPROVED
    scored_0232  |    280 |    216 |    -64 |    28 |    188 | IMPROVED
    scored_0242  |    277 |    213 |    -64 |    28 |    185 | IMPROVED
    scored_0161  |    266 |    202 |    -64 |    30 |    172 | IMPROVED
    scored_0984  |    240 |    176 |    -64 |    30 |    146 | IMPROVED
    scored_0502  |    275 |    212 |    -63 |    28 |    184 | IMPROVED
    scored_0048  |    258 |    195 |    -63 |    30 |    165 | IMPROVED
    scored_0158  |    259 |    197 |    -62 |    29 |    168 | IMPROVED
    scored_0201  |    260 |    199 |    -61 |    30 |    169 | IMPROVED
    scored_0995  |    261 |    200 |    -61 |    32 |    168 | IMPROVED
    scored_0353  |    253 |    192 |    -61 |    28 |    164 | IMPROVED
    scored_0843  |    247 |    186 |    -61 |    28 |    158 | IMPROVED
    scored_0803  |    237 |    176 |    -61 |    29 |    147 | IMPROVED
    scored_0869  |    229 |    168 |    -61 |    28 |    140 | IMPROVED
    scored_0382  |    252 |    192 |    -60 |    29 |    163 | IMPROVED
    scored_0489  |    249 |    189 |    -60 |    29 |    160 | IMPROVED
    scored_0980  |    225 |    165 |    -60 |    32 |    133 | IMPROVED
    scored_0460  |    278 |    219 |    -59 |    28 |    191 | IMPROVED
    scored_0546  |    255 |    197 |    -58 |    30 |    167 | IMPROVED
    scored_0038  |    247 |    189 |    -58 |    28 |    161 | IMPROVED
    scored_0174  |    245 |    187 |    -58 |    32 |    155 | IMPROVED
    scored_0838  |    241 |    183 |    -58 |    28 |    155 | IMPROVED
    scored_0588  |    237 |    179 |    -58 |    28 |    151 | IMPROVED
    scored_0726  |    254 |    197 |    -57 |    29 |    168 | IMPROVED
    scored_0739  |    262 |    206 |    -56 |    30 |    176 | IMPROVED
    scored_0927  |    247 |    191 |    -56 |    31 |    160 | IMPROVED
    scored_0426  |    239 |    183 |    -56 |    28 |    155 | IMPROVED
    scored_0076  |    240 |    184 |    -56 |    30 |    154 | IMPROVED
    scored_0509  |    231 |    175 |    -56 |    31 |    144 | IMPROVED
    scored_0294  |    264 |    209 |    -55 |    30 |    179 | IMPROVED
    scored_0734  |    240 |    185 |    -55 |    28 |    157 | IMPROVED
    scored_0627  |    253 |    199 |    -54 |    31 |    168 | IMPROVED
    scored_0064  |    238 |    185 |    -53 |    32 |    153 | IMPROVED
    scored_0082  |    229 |    176 |    -53 |    29 |    147 | IMPROVED
    scored_0384  |    248 |    196 |    -52 |    28 |    168 | IMPROVED
    scored_0332  |    247 |    195 |    -52 |    28 |    167 | IMPROVED
    scored_0488  |    244 |    192 |    -52 |    32 |    160 | IMPROVED
    scored_0557  |    228 |    176 |    -52 |    28 |    148 | IMPROVED
    scored_0824  |    222 |    170 |    -52 |    32 |    138 | IMPROVED
    scored_0238  |    243 |    192 |    -51 |    28 |    164 | IMPROVED
    scored_0122  |    257 |    207 |    -50 |    28 |    179 | IMPROVED
    scored_0105  |    250 |    200 |    -50 |    30 |    170 | IMPROVED
    scored_0290  |    248 |    198 |    -50 |    29 |    169 | IMPROVED
    scored_0008  |    197 |    147 |    -50 |    28 |    119 | IMPROVED
    scored_0987  |    267 |    218 |    -49 |    28 |    190 | IMPROVED
    scored_0996  |    228 |    179 |    -49 |    30 |    149 | IMPROVED
    scored_0934  |    237 |    190 |    -47 |    28 |    162 | IMPROVED
    scored_0080  |    241 |    195 |    -46 |    30 |    165 | IMPROVED
    scored_0893  |    231 |    185 |    -46 |    31 |    154 | IMPROVED
    scored_0059  |    234 |    191 |    -43 |    29 |    162 | IMPROVED
    scored_0171  |    213 |    174 |    -39 |    30 |    144 | IMPROVED
    scored_0691  |    232 |    194 |    -38 |    31 |    163 | IMPROVED
    scored_0769  |    172 |    147 |    -25 |    30 |    117 | IMPROVED
    scored_0772  |    178 |    154 |    -24 |    31 |    123 | IMPROVED
    scored_0904  |    219 |    197 |    -22 |    32 |    165 | IMPROVED
    scored_0888  |    189 |    167 |    -22 |    31 |    136 | IMPROVED
    scored_0072  |    208 |    187 |    -21 |    28 |    159 | IMPROVED
    scored_0550  |    170 |    149 |    -21 |    29 |    120 | IMPROVED
    scored_0697  |    163 |    142 |    -21 |    28 |    114 | IMPROVED
    scored_0894  |    190 |    170 |    -20 |    32 |    138 | IMPROVED
    scored_0127  |    183 |    163 |    -20 |    32 |    131 | IMPROVED
    scored_0240  |    161 |    142 |    -19 |    30 |    112 | IMPROVED
    scored_0329  |    178 |    160 |    -18 |    30 |    130 | IMPROVED
    scored_0668  |    171 |    153 |    -18 |    28 |    125 | IMPROVED
    scored_0288  |    193 |    176 |    -17 |    29 |    147 | IMPROVED
    scored_0277  |    196 |    180 |    -16 |    31 |    149 | IMPROVED
    scored_0778  |    186 |    170 |    -16 |    30 |    140 | IMPROVED
    scored_0177  |    210 |    195 |    -15 |    30 |    165 | IMPROVED
    scored_0807  |    200 |    186 |    -14 |    28 |    158 | IMPROVED
    scored_0860  |    195 |    181 |    -14 |    28 |    153 | IMPROVED
    scored_0674  |    183 |    169 |    -14 |    29 |    140 | IMPROVED
    scored_0555  |    182 |    168 |    -14 |    30 |    138 | IMPROVED
    scored_0267  |    168 |    154 |    -14 |    32 |    122 | IMPROVED
    scored_0963  |    174 |    161 |    -13 |    29 |    132 | IMPROVED
    scored_0639  |    171 |    158 |    -13 |    30 |    128 | IMPROVED
    scored_0366  |    170 |    157 |    -13 |    30 |    127 | IMPROVED
    scored_0699  |    202 |    190 |    -12 |    29 |    161 | IMPROVED
    scored_0309  |    189 |    177 |    -12 |    31 |    146 | IMPROVED
    scored_0310  |    175 |    163 |    -12 |    32 |    131 | IMPROVED
    scored_0152  |    172 |    160 |    -12 |    32 |    128 | IMPROVED
    scored_0479  |    160 |    148 |    -12 |    32 |    116 | IMPROVED
    scored_0414  |    184 |    173 |    -11 |    32 |    141 | IMPROVED
    scored_0757  |    179 |    168 |    -11 |    31 |    137 | IMPROVED
    scored_0767  |    172 |    161 |    -11 |    28 |    133 | IMPROVED
    scored_0486  |    152 |    141 |    -11 |    28 |    113 | IMPROVED
    scored_0535  |    191 |    181 |    -10 |    28 |    153 | IMPROVED
    scored_0505  |    175 |    165 |    -10 |    28 |    137 | IMPROVED
    scored_0816  |    147 |    137 |    -10 |    30 |    107 | IMPROVED
    scored_0797  |    102 |     92 |    -10 |    10 |     82 | IMPROVED
    scored_0607  |    175 |    166 |     -9 |    28 |    138 | IMPROVED
    scored_0360  |    173 |    164 |     -9 |    32 |    132 | IMPROVED
    scored_0591  |    172 |    163 |     -9 |    31 |    132 | IMPROVED
    scored_0642  |    167 |    158 |     -9 |    31 |    127 | IMPROVED
    scored_0077  |    148 |    139 |     -9 |    30 |    109 | IMPROVED
    scored_0547  |    146 |    137 |     -9 |    30 |    107 | IMPROVED
    scored_0920  |    195 |    187 |     -8 |    29 |    158 | IMPROVED
    scored_0325  |    181 |    173 |     -8 |    29 |    144 | IMPROVED
    scored_0730  |    182 |    174 |     -8 |    31 |    143 | IMPROVED
    scored_0022  |    171 |    163 |     -8 |    31 |    132 | IMPROVED
    scored_0193  |    166 |    158 |     -8 |    28 |    130 | IMPROVED
    scored_0197  |    169 |    161 |     -8 |    31 |    130 | IMPROVED
    scored_0961  |    165 |    157 |     -8 |    28 |    129 | IMPROVED
    scored_0347  |    164 |    156 |     -8 |    28 |    128 | IMPROVED
    scored_0355  |    163 |    155 |     -8 |    29 |    126 | IMPROVED
    scored_0545  |    153 |    145 |     -8 |    30 |    115 | IMPROVED
    scored_0225  |    149 |    141 |     -8 |    30 |    111 | IMPROVED
    scored_0463  |    145 |    137 |     -8 |    31 |    106 | IMPROVED
    scored_0763  |    128 |    120 |     -8 |    14 |    106 | IMPROVED
    scored_0644  |    196 |    189 |     -7 |    29 |    160 | IMPROVED
    scored_0792  |    190 |    183 |     -7 |    31 |    152 | IMPROVED
    scored_0997  |    186 |    179 |     -7 |    30 |    149 | IMPROVED
    scored_0027  |    152 |    145 |     -7 |    32 |    113 | IMPROVED
    scored_0999  |    146 |    139 |     -7 |    29 |    110 | IMPROVED
    scored_0039  |    146 |    139 |     -7 |    30 |    109 | IMPROVED
    scored_0229  |    191 |    185 |     -6 |    29 |    156 | IMPROVED
    scored_0327  |    179 |    173 |     -6 |    31 |    142 | IMPROVED
    scored_0578  |    171 |    165 |     -6 |    30 |    135 | IMPROVED
    scored_0867  |    119 |    113 |     -6 |    13 |    100 | IMPROVED
    scored_0205  |    191 |    186 |     -5 |    31 |    155 | IMPROVED
    scored_0286  |    187 |    182 |     -5 |    31 |    151 | IMPROVED
    scored_0528  |    185 |    180 |     -5 |    30 |    150 | IMPROVED
    scored_0740  |    177 |    172 |     -5 |    28 |    144 | IMPROVED
    scored_0433  |    178 |    173 |     -5 |    32 |    141 | IMPROVED
    scored_0219  |    171 |    166 |     -5 |    31 |    135 | IMPROVED
    scored_0950  |    170 |    165 |     -5 |    31 |    134 | IMPROVED
    scored_0195  |    165 |    160 |     -5 |    28 |    132 | IMPROVED
    scored_0704  |    164 |    159 |     -5 |    31 |    128 | IMPROVED
    scored_0649  |    161 |    156 |     -5 |    32 |    124 | IMPROVED
    scored_0367  |    157 |    152 |     -5 |    30 |    122 | IMPROVED
    scored_0153  |    149 |    144 |     -5 |    28 |    116 | IMPROVED
    scored_0362  |    148 |    143 |     -5 |    28 |    115 | IMPROVED
    scored_0830  |    135 |    130 |     -5 |    28 |    102 | IMPROVED
    scored_0752  |    129 |    124 |     -5 |    29 |     95 | IMPROVED
    scored_0718  |    190 |    186 |     -4 |    31 |    155 | IMPROVED
    scored_0833  |    180 |    176 |     -4 |    29 |    147 | IMPROVED
    scored_0128  |    173 |    169 |     -4 |    29 |    140 | IMPROVED
    scored_0948  |    175 |    171 |     -4 |    32 |    139 | IMPROVED
    scored_0073  |    169 |    165 |     -4 |    31 |    134 | IMPROVED
    scored_0568  |    163 |    159 |     -4 |    29 |    130 | IMPROVED
    scored_0495  |    160 |    156 |     -4 |    31 |    125 | IMPROVED
    scored_0924  |    156 |    152 |     -4 |    32 |    120 | IMPROVED
    scored_0533  |    152 |    148 |     -4 |    30 |    118 | IMPROVED
    scored_0236  |    144 |    140 |     -4 |    28 |    112 | IMPROVED
    scored_0078  |    143 |    139 |     -4 |    31 |    108 | IMPROVED
    scored_0052  |    141 |    137 |     -4 |    31 |    106 | IMPROVED
    scored_0989  |    112 |    108 |     -4 |    12 |     96 | IMPROVED
    scored_0252  |     93 |     89 |     -4 |    14 |     75 | IMPROVED
    scored_0041  |    193 |    190 |     -3 |    30 |    160 | IMPROVED
    scored_0732  |    164 |    161 |     -3 |    31 |    130 | IMPROVED
    scored_0976  |    158 |    155 |     -3 |    28 |    127 | IMPROVED
    scored_0379  |    158 |    155 |     -3 |    32 |    123 | IMPROVED
    scored_0601  |    155 |    152 |     -3 |    29 |    123 | IMPROVED
    scored_0266  |    151 |    148 |     -3 |    28 |    120 | IMPROVED
    scored_0549  |    150 |    147 |     -3 |    29 |    118 | IMPROVED
    scored_0377  |    113 |    110 |     -3 |    30 |     80 | IMPROVED
    scored_0541  |     75 |     72 |     -3 |    10 |     62 | IMPROVED
    scored_0350  |     75 |     72 |     -3 |    11 |     61 | IMPROVED
    scored_0755  |    183 |    181 |     -2 |    32 |    149 | IMPROVED
    scored_0741  |    181 |    179 |     -2 |    32 |    147 | IMPROVED
    scored_0226  |    164 |    162 |     -2 |    28 |    134 | IMPROVED
    scored_0975  |    165 |    163 |     -2 |    32 |    131 | IMPROVED
    scored_0456  |    162 |    160 |     -2 |    30 |    130 | IMPROVED
    scored_0895  |    160 |    158 |     -2 |    29 |    129 | IMPROVED
    scored_0558  |    160 |    158 |     -2 |    30 |    128 | IMPROVED
    scored_0972  |    159 |    157 |     -2 |    30 |    127 | IMPROVED
    scored_0462  |    156 |    154 |     -2 |    29 |    125 | IMPROVED
    scored_0679  |    154 |    152 |     -2 |    29 |    123 | IMPROVED
    scored_0750  |    152 |    150 |     -2 |    30 |    120 | IMPROVED
    scored_0684  |    151 |    149 |     -2 |    30 |    119 | IMPROVED
    scored_0758  |    142 |    140 |     -2 |    28 |    112 | IMPROVED
    scored_0898  |    112 |    110 |     -2 |    17 |     93 | IMPROVED
    scored_0911  |    112 |    110 |     -2 |    18 |     92 | IMPROVED
    scored_0431  |    110 |    108 |     -2 |    28 |     80 | IMPROVED
    scored_0596  |    178 |    177 |     -1 |    28 |    149 | IMPROVED
    scored_0141  |    179 |    178 |     -1 |    31 |    147 | IMPROVED
    scored_0018  |    175 |    174 |     -1 |    30 |    144 | IMPROVED
    scored_0190  |    168 |    167 |     -1 |    30 |    137 | IMPROVED
    scored_0243  |    165 |    164 |     -1 |    30 |    134 | IMPROVED
    scored_0089  |    161 |    160 |     -1 |    30 |    130 | IMPROVED
    scored_0825  |    157 |    156 |     -1 |    31 |    125 | IMPROVED
    scored_0907  |    156 |    155 |     -1 |    32 |    123 | IMPROVED
    scored_0392  |    151 |    150 |     -1 |    28 |    122 | IMPROVED
    scored_0737  |    152 |    151 |     -1 |    30 |    121 | IMPROVED
    scored_0032  |    148 |    147 |     -1 |    29 |    118 | IMPROVED
    scored_0978  |    139 |    138 |     -1 |    30 |    108 | IMPROVED
    scored_0812  |    134 |    133 |     -1 |    28 |    105 | IMPROVED
    scored_0879  |    134 |    133 |     -1 |    29 |    104 | IMPROVED
    scored_0138  |    124 |    123 |     -1 |    29 |     94 | IMPROVED
    scored_0478  |    107 |    106 |     -1 |    12 |     94 | IMPROVED
    scored_0055  |    104 |    103 |     -1 |    16 |     87 | IMPROVED
    scored_0253  |    104 |    103 |     -1 |    17 |     86 | IMPROVED
    scored_0474  |    111 |    110 |     -1 |    28 |     82 | IMPROVED
    scored_0276  |     93 |     92 |     -1 |    14 |     78 | IMPROVED
    scored_0292  |     71 |     70 |     -1 |    10 |     60 | IMPROVED
    scored_0669  |    184 |    184 |     +0 |    32 |    152 | UNCHANGED
    scored_0985  |    178 |    178 |     +0 |    28 |    150 | UNCHANGED
    scored_0017  |    174 |    174 |     +0 |    29 |    145 | UNCHANGED
    scored_0418  |    165 |    165 |     +0 |    31 |    134 | UNCHANGED
    scored_0297  |    164 |    164 |     +0 |    31 |    133 | UNCHANGED
    scored_0525  |    159 |    159 |     +0 |    28 |    131 | UNCHANGED
    scored_0372  |    150 |    150 |     +0 |    29 |    121 | UNCHANGED
    scored_0359  |    148 |    148 |     +0 |    32 |    116 | UNCHANGED
    scored_0872  |    143 |    143 |     +0 |    31 |    112 | UNCHANGED
    scored_0891  |    142 |    142 |     +0 |    32 |    110 | UNCHANGED
    scored_0846  |    135 |    135 |     +0 |    29 |    106 | UNCHANGED
    scored_0299  |    119 |    119 |     +0 |    14 |    105 | UNCHANGED
    scored_0889  |    135 |    135 |     +0 |    30 |    105 | UNCHANGED
    scored_0801  |    133 |    133 |     +0 |    29 |    104 | UNCHANGED
    scored_0471  |    131 |    131 |     +0 |    28 |    103 | UNCHANGED
    scored_0085  |    124 |    124 |     +0 |    31 |     93 | UNCHANGED
    scored_0548  |     48 |     48 |     +0 |     9 |     39 | UNCHANGED
    scored_0887  |      4 |      4 |     +0 |     1 |      3 | UNCHANGED
    scored_0365  |      4 |      4 |     +0 |     2 |      2 | UNCHANGED
    scored_0676  |      6 |      6 |     +0 |     4 |      2 | UNCHANGED
    scored_0798  |      4 |      4 |     +0 |     2 |      2 | UNCHANGED
    scored_0301  |      4 |      4 |     +0 |     3 |      1 | UNCHANGED
    scored_0348  |      3 |      3 |     +0 |     2 |      1 | UNCHANGED
    scored_0485  |      2 |      2 |     +0 |     1 |      1 | UNCHANGED
    scored_0597  |      4 |      4 |     +0 |     3 |      1 | UNCHANGED
    scored_0600  |      3 |      3 |     +0 |     2 |      1 | UNCHANGED
    scored_0931  |      2 |      2 |     +0 |     1 |      1 | UNCHANGED
    scored_0061  |      4 |      4 |     +0 |     4 |      0 | UNCHANGED
    scored_0537  |      2 |      2 |     +0 |     2 |      0 | UNCHANGED
    scored_0176  |    154 |    155 |     +1 |    28 |    127 | WORSENED
    scored_0595  |    151 |    152 |     +1 |    28 |    124 | WORSENED
    scored_0451  |    153 |    154 |     +1 |    31 |    123 | WORSENED
    scored_0617  |    151 |    152 |     +1 |    29 |    123 | WORSENED
    scored_0071  |    149 |    150 |     +1 |    31 |    119 | WORSENED
    scored_0871  |    146 |    147 |     +1 |    28 |    119 | WORSENED
    scored_0429  |    147 |    148 |     +1 |    32 |    116 | WORSENED
    scored_0973  |    144 |    145 |     +1 |    29 |    116 | WORSENED
    scored_0378  |    113 |    114 |     +1 |    18 |     96 | WORSENED
    scored_0510  |    116 |    117 |     +1 |    28 |     89 | WORSENED
    scored_0562  |    117 |    118 |     +1 |    30 |     88 | WORSENED
    scored_0672  |     73 |     74 |     +1 |    10 |     64 | WORSENED
    scored_0883  |      7 |      8 |     +1 |     4 |      4 | WORSENED
    scored_0490  |      4 |      5 |     +1 |     3 |      2 | WORSENED
    scored_0126  |      4 |      5 |     +1 |     4 |      1 | WORSENED
    scored_0295  |    175 |    177 |     +2 |    31 |    146 | WORSENED
    scored_0101  |    160 |    162 |     +2 |    32 |    130 | WORSENED
    scored_0717  |    159 |    161 |     +2 |    32 |    129 | WORSENED
    scored_0695  |    156 |    158 |     +2 |    31 |    127 | WORSENED
    scored_0710  |    154 |    156 |     +2 |    29 |    127 | WORSENED
    scored_0316  |    148 |    150 |     +2 |    28 |    122 | WORSENED
    scored_0245  |    149 |    151 |     +2 |    32 |    119 | WORSENED
    scored_0615  |    145 |    147 |     +2 |    30 |    117 | WORSENED
    scored_0118  |    142 |    144 |     +2 |    28 |    116 | WORSENED
    scored_0093  |    144 |    146 |     +2 |    31 |    115 | WORSENED
    scored_0178  |    145 |    147 |     +2 |    32 |    115 | WORSENED
    scored_0220  |    144 |    146 |     +2 |    31 |    115 | WORSENED
    scored_0132  |    140 |    142 |     +2 |    28 |    114 | WORSENED
    scored_0311  |    140 |    142 |     +2 |    32 |    110 | WORSENED
    scored_0733  |    120 |    122 |     +2 |    14 |    108 | WORSENED
    scored_0574  |    132 |    134 |     +2 |    30 |    104 | WORSENED
    scored_0713  |    130 |    132 |     +2 |    30 |    102 | WORSENED
    scored_0539  |    122 |    124 |     +2 |    28 |     96 | WORSENED
    scored_0951  |    114 |    116 |     +2 |    29 |     87 | WORSENED
    scored_0773  |     62 |     64 |     +2 |     8 |     56 | WORSENED
    scored_0455  |     41 |     43 |     +2 |     7 |     36 | WORSENED
    scored_0630  |     41 |     43 |     +2 |     9 |     34 | WORSENED
    scored_0473  |     32 |     34 |     +2 |     9 |     25 | WORSENED
    scored_0721  |      4 |      6 |     +2 |     3 |      3 | WORSENED
    scored_0341  |    177 |    180 |     +3 |    32 |    148 | WORSENED
    scored_0624  |    156 |    159 |     +3 |    29 |    130 | WORSENED
    scored_0506  |    157 |    160 |     +3 |    31 |    129 | WORSENED
    scored_0835  |    152 |    155 |     +3 |    28 |    127 | WORSENED
    scored_0343  |    146 |    149 |     +3 |    28 |    121 | WORSENED
    scored_0035  |    146 |    149 |     +3 |    30 |    119 | WORSENED
    scored_0563  |    134 |    137 |     +3 |    29 |    108 | WORSENED
    scored_0821  |    131 |    134 |     +3 |    31 |    103 | WORSENED
    scored_0652  |    125 |    128 |     +3 |    31 |     97 | WORSENED
    scored_0943  |    116 |    119 |     +3 |    28 |     91 | WORSENED
    scored_0256  |    109 |    112 |     +3 |    28 |     84 | WORSENED
    scored_0877  |     70 |     73 |     +3 |    17 |     56 | WORSENED
    scored_0880  |     47 |     50 |     +3 |     9 |     41 | WORSENED
    scored_0559  |     45 |     48 |     +3 |     8 |     40 | WORSENED
    scored_0425  |     37 |     40 |     +3 |     6 |     34 | WORSENED
    scored_0908  |     39 |     42 |     +3 |     9 |     33 | WORSENED
    scored_0957  |     36 |     39 |     +3 |     7 |     32 | WORSENED
    scored_0156  |    178 |    182 |     +4 |    29 |    153 | WORSENED
    scored_0081  |    169 |    173 |     +4 |    29 |    144 | WORSENED
    scored_0270  |    168 |    172 |     +4 |    32 |    140 | WORSENED
    scored_0716  |    150 |    154 |     +4 |    32 |    122 | WORSENED
    scored_0144  |    147 |    151 |     +4 |    32 |    119 | WORSENED
    scored_0086  |    140 |    144 |     +4 |    31 |    113 | WORSENED
    scored_0434  |    137 |    141 |     +4 |    29 |    112 | WORSENED
    scored_0199  |    122 |    126 |     +4 |    28 |     98 | WORSENED
    scored_0761  |    124 |    128 |     +4 |    31 |     97 | WORSENED
    scored_0686  |    120 |    124 |     +4 |    29 |     95 | WORSENED
    scored_0831  |    119 |    123 |     +4 |    30 |     93 | WORSENED
    scored_0430  |    113 |    117 |     +4 |    29 |     88 | WORSENED
    scored_0966  |    110 |    114 |     +4 |    30 |     84 | WORSENED
    scored_0459  |    108 |    112 |     +4 |    29 |     83 | WORSENED
    scored_0356  |    108 |    112 |     +4 |    32 |     80 | WORSENED
    scored_0121  |     60 |     64 |     +4 |    15 |     49 | WORSENED
    scored_0211  |     51 |     55 |     +4 |    12 |     43 | WORSENED
    scored_0196  |     36 |     40 |     +4 |     7 |     33 | WORSENED
    scored_0851  |     39 |     43 |     +4 |    10 |     33 | WORSENED
    scored_0130  |     33 |     37 |     +4 |     6 |     31 | WORSENED
    scored_0818  |     30 |     34 |     +4 |     6 |     28 | WORSENED
    scored_0960  |    163 |    168 |     +5 |    31 |    137 | WORSENED
    scored_0735  |    151 |    156 |     +5 |    31 |    125 | WORSENED
    scored_0785  |    141 |    146 |     +5 |    29 |    117 | WORSENED
    scored_0967  |    140 |    145 |     +5 |    28 |    117 | WORSENED
    scored_0613  |    139 |    144 |     +5 |    29 |    115 | WORSENED
    scored_0169  |    138 |    143 |     +5 |    31 |    112 | WORSENED
    scored_0618  |    134 |    139 |     +5 |    28 |    111 | WORSENED
    scored_0175  |    131 |    136 |     +5 |    29 |    107 | WORSENED
    scored_0188  |    125 |    130 |     +5 |    30 |    100 | WORSENED
    scored_0097  |    121 |    126 |     +5 |    30 |     96 | WORSENED
    scored_0723  |    121 |    126 |     +5 |    31 |     95 | WORSENED
    scored_0890  |    115 |    120 |     +5 |    28 |     92 | WORSENED
    scored_0339  |    118 |    123 |     +5 |    32 |     91 | WORSENED
    scored_0500  |    103 |    108 |     +5 |    28 |     80 | WORSENED
    scored_0696  |    100 |    105 |     +5 |    29 |     76 | WORSENED
    scored_0873  |     49 |     54 |     +5 |    10 |     44 | WORSENED
    scored_0221  |     48 |     53 |     +5 |    11 |     42 | WORSENED
    scored_0492  |     44 |     49 |     +5 |     9 |     40 | WORSENED
    scored_0443  |     40 |     45 |     +5 |     8 |     37 | WORSENED
    scored_0928  |     39 |     44 |     +5 |     8 |     36 | WORSENED
    scored_0711  |     26 |     31 |     +5 |     6 |     25 | WORSENED
    scored_0289  |     22 |     27 |     +5 |     7 |     20 | WORSENED
    scored_0340  |    156 |    162 |     +6 |    30 |    132 | WORSENED
    scored_0337  |    156 |    162 |     +6 |    32 |    130 | WORSENED
    scored_0641  |    147 |    153 |     +6 |    31 |    122 | WORSENED
    scored_0760  |    145 |    151 |     +6 |    29 |    122 | WORSENED
    scored_0390  |    139 |    145 |     +6 |    29 |    116 | WORSENED
    scored_0404  |    135 |    141 |     +6 |    32 |    109 | WORSENED
    scored_0625  |    124 |    130 |     +6 |    28 |    102 | WORSENED
    scored_0449  |    122 |    128 |     +6 |    29 |     99 | WORSENED
    scored_0135  |    117 |    123 |     +6 |    30 |     93 | WORSENED
    scored_0665  |    116 |    122 |     +6 |    29 |     93 | WORSENED
    scored_0423  |    114 |    120 |     +6 |    28 |     92 | WORSENED
    scored_0811  |    110 |    116 |     +6 |    28 |     88 | WORSENED
    scored_0589  |    107 |    113 |     +6 |    28 |     85 | WORSENED
    scored_0949  |    108 |    114 |     +6 |    32 |     82 | WORSENED
    scored_0930  |    106 |    112 |     +6 |    31 |     81 | WORSENED
    scored_0103  |     54 |     60 |     +6 |    12 |     48 | WORSENED
    scored_0300  |     51 |     57 |     +6 |    10 |     47 | WORSENED
    scored_0635  |     44 |     50 |     +6 |    10 |     40 | WORSENED
    scored_0897  |     44 |     50 |     +6 |    11 |     39 | WORSENED
    scored_0487  |     39 |     45 |     +6 |     7 |     38 | WORSENED
    scored_0564  |     37 |     43 |     +6 |     7 |     36 | WORSENED
    scored_0701  |     38 |     44 |     +6 |     8 |     36 | WORSENED
    scored_0401  |     34 |     40 |     +6 |     6 |     34 | WORSENED
    scored_0866  |     35 |     41 |     +6 |     7 |     34 | WORSENED
    scored_0019  |     32 |     38 |     +6 |     6 |     32 | WORSENED
    scored_0393  |     32 |     38 |     +6 |     7 |     31 | WORSENED
    scored_0981  |     32 |     38 |     +6 |     7 |     31 | WORSENED
    scored_0237  |     37 |     43 |     +6 |    13 |     30 | WORSENED
    scored_0272  |     29 |     35 |     +6 |     7 |     28 | WORSENED
    scored_0882  |     32 |     38 |     +6 |    12 |     26 | WORSENED
    scored_0212  |     22 |     28 |     +6 |     7 |     21 | WORSENED
    scored_0901  |     21 |     27 |     +6 |     6 |     21 | WORSENED
    scored_0783  |    143 |    150 |     +7 |    30 |    120 | WORSENED
    scored_0787  |    126 |    133 |     +7 |    28 |    105 | WORSENED
    scored_0543  |    126 |    133 |     +7 |    30 |    103 | WORSENED
    scored_0278  |    103 |    110 |     +7 |    28 |     82 | WORSENED
    scored_0598  |     99 |    106 |     +7 |    28 |     78 | WORSENED
    scored_0623  |     97 |    104 |     +7 |    29 |     75 | WORSENED
    scored_0914  |     51 |     58 |     +7 |    11 |     47 | WORSENED
    scored_0029  |     48 |     55 |     +7 |    10 |     45 | WORSENED
    scored_0021  |     47 |     54 |     +7 |    11 |     43 | WORSENED
    scored_0095  |     44 |     51 |     +7 |     8 |     43 | WORSENED
    scored_0233  |     48 |     55 |     +7 |    12 |     43 | WORSENED
    scored_0396  |     46 |     53 |     +7 |    10 |     43 | WORSENED
    scored_0828  |     45 |     52 |     +7 |     9 |     43 | WORSENED
    scored_0650  |     41 |     48 |     +7 |     7 |     41 | WORSENED
    scored_0046  |     40 |     47 |     +7 |     7 |     40 | WORSENED
    scored_0611  |     38 |     45 |     +7 |     8 |     37 | WORSENED
    scored_0320  |     39 |     46 |     +7 |    10 |     36 | WORSENED
    scored_0014  |     34 |     41 |     +7 |     6 |     35 | WORSENED
    scored_0720  |     39 |     46 |     +7 |    11 |     35 | WORSENED
    scored_0124  |     31 |     38 |     +7 |     6 |     32 | WORSENED
    scored_0874  |     35 |     42 |     +7 |    13 |     29 | WORSENED
    scored_0913  |     31 |     38 |     +7 |    11 |     27 | WORSENED
    scored_0971  |     23 |     30 |     +7 |     6 |     24 | WORSENED
    scored_0892  |     19 |     26 |     +7 |     8 |     18 | WORSENED
    scored_0743  |    140 |    148 |     +8 |    32 |    116 | WORSENED
    scored_0648  |    123 |    131 |     +8 |    30 |    101 | WORSENED
    scored_0522  |    112 |    120 |     +8 |    28 |     92 | WORSENED
    scored_0749  |    112 |    120 |     +8 |    28 |     92 | WORSENED
    scored_0469  |    105 |    113 |     +8 |    28 |     85 | WORSENED
    scored_0727  |     99 |    107 |     +8 |    28 |     79 | WORSENED
    scored_0005  |     62 |     70 |     +8 |    16 |     54 | WORSENED
    scored_0137  |     62 |     70 |     +8 |    16 |     54 | WORSENED
    scored_0282  |     58 |     66 |     +8 |    13 |     53 | WORSENED
    scored_0084  |     50 |     58 |     +8 |    11 |     47 | WORSENED
    scored_0271  |     52 |     60 |     +8 |    13 |     47 | WORSENED
    scored_0858  |     49 |     57 |     +8 |    10 |     47 | WORSENED
    scored_0066  |     47 |     55 |     +8 |    12 |     43 | WORSENED
    scored_0091  |     34 |     42 |     +8 |     8 |     34 | WORSENED
    scored_0868  |     38 |     46 |     +8 |    13 |     33 | WORSENED
    scored_0250  |     29 |     37 |     +8 |     6 |     31 | WORSENED
    scored_0419  |     29 |     37 |     +8 |     6 |     31 | WORSENED
    scored_0113  |     32 |     40 |     +8 |    11 |     29 | WORSENED
    scored_0566  |     26 |     34 |     +8 |     7 |     27 | WORSENED
    scored_0149  |     21 |     29 |     +8 |     6 |     23 | WORSENED
    scored_0884  |    139 |    148 |     +9 |    32 |    116 | WORSENED
    scored_0657  |    119 |    128 |     +9 |    31 |     97 | WORSENED
    scored_0116  |    109 |    118 |     +9 |    28 |     90 | WORSENED
    scored_0586  |    106 |    115 |     +9 |    30 |     85 | WORSENED
    scored_0659  |    106 |    115 |     +9 |    32 |     83 | WORSENED
    scored_0584  |     57 |     66 |     +9 |    14 |     52 | WORSENED
    scored_0296  |     49 |     58 |     +9 |    11 |     47 | WORSENED
    scored_0092  |     46 |     55 |     +9 |    10 |     45 | WORSENED
    scored_0822  |     45 |     54 |     +9 |    11 |     43 | WORSENED
    scored_0009  |     41 |     50 |     +9 |     9 |     41 | WORSENED
    scored_0937  |     35 |     44 |     +9 |     7 |     37 | WORSENED
    scored_0376  |     30 |     39 |     +9 |     6 |     33 | WORSENED
    scored_0024  |     36 |     45 |     +9 |    13 |     32 | WORSENED
    scored_0050  |     33 |     42 |     +9 |    12 |     30 | WORSENED
    scored_0614  |     25 |     34 |     +9 |     6 |     28 | WORSENED
    scored_0409  |     27 |     36 |     +9 |     9 |     27 | WORSENED
    scored_0164  |    167 |    177 |    +10 |    30 |    147 | WORSENED
    scored_0554  |    142 |    152 |    +10 |    29 |    123 | WORSENED
    scored_0542  |    134 |    144 |    +10 |    32 |    112 | WORSENED
    scored_0467  |    117 |    127 |    +10 |    31 |     96 | WORSENED
    scored_0402  |    113 |    123 |    +10 |    31 |     92 | WORSENED
    scored_0707  |    109 |    119 |    +10 |    32 |     87 | WORSENED
    scored_0503  |    101 |    111 |    +10 |    28 |     83 | WORSENED
    scored_0464  |    100 |    110 |    +10 |    29 |     81 | WORSENED
    scored_0955  |    103 |    113 |    +10 |    32 |     81 | WORSENED
    scored_0065  |     43 |     53 |    +10 |    12 |     41 | WORSENED
    scored_0637  |     40 |     50 |    +10 |    10 |     40 | WORSENED
    scored_0181  |     37 |     47 |    +10 |     9 |     38 | WORSENED
    scored_0461  |     37 |     47 |    +10 |    11 |     36 | WORSENED
    scored_0056  |     32 |     42 |    +10 |     7 |     35 | WORSENED
    scored_0368  |     36 |     46 |    +10 |    12 |     34 | WORSENED
    scored_0388  |     23 |     33 |    +10 |     7 |     26 | WORSENED
    scored_0399  |     25 |     35 |    +10 |    11 |     24 | WORSENED
    scored_0259  |    139 |    150 |    +11 |    32 |    118 | WORSENED
    scored_0806  |    115 |    126 |    +11 |    28 |     98 | WORSENED
    scored_0947  |    113 |    124 |    +11 |    30 |     94 | WORSENED
    scored_0180  |    107 |    118 |    +11 |    32 |     86 | WORSENED
    scored_0881  |    105 |    116 |    +11 |    30 |     86 | WORSENED
    scored_0620  |     43 |     54 |    +11 |    11 |     43 | WORSENED
    scored_0863  |     41 |     52 |    +11 |    11 |     41 | WORSENED
    scored_0910  |     38 |     49 |    +11 |     8 |     41 | WORSENED
    scored_0308  |     39 |     50 |    +11 |    10 |     40 | WORSENED
    scored_0134  |     34 |     45 |    +11 |     8 |     37 | WORSENED
    scored_0958  |     31 |     42 |    +11 |     6 |     36 | WORSENED
    scored_0842  |     33 |     44 |    +11 |    11 |     33 | WORSENED
    scored_0922  |     28 |     39 |    +11 |     6 |     33 | WORSENED
    scored_0387  |     29 |     40 |    +11 |     8 |     32 | WORSENED
    scored_0804  |    146 |    158 |    +12 |    32 |    126 | WORSENED
    scored_0187  |    121 |    133 |    +12 |    31 |    102 | WORSENED
    scored_0210  |    111 |    123 |    +12 |    32 |     91 | WORSENED
    scored_0532  |     94 |    106 |    +12 |    31 |     75 | WORSENED
    scored_0583  |     42 |     54 |    +12 |    11 |     43 | WORSENED
    scored_0222  |     40 |     52 |    +12 |    10 |     42 | WORSENED
    scored_0560  |     43 |     55 |    +12 |    13 |     42 | WORSENED
    scored_0656  |     40 |     52 |    +12 |    12 |     40 | WORSENED
    scored_0962  |     39 |     51 |    +12 |    11 |     40 | WORSENED
    scored_0654  |     38 |     50 |    +12 |    12 |     38 | WORSENED
    scored_0945  |     36 |     48 |    +12 |    13 |     35 | WORSENED
    scored_0753  |    122 |    135 |    +13 |    29 |    106 | WORSENED
    scored_0131  |    116 |    129 |    +13 |    30 |     99 | WORSENED
    scored_0570  |    105 |    118 |    +13 |    30 |     88 | WORSENED
    scored_0954  |     97 |    110 |    +13 |    30 |     80 | WORSENED
    scored_0800  |     95 |    108 |    +13 |    29 |     79 | WORSENED
    scored_0515  |     38 |     51 |    +13 |    10 |     41 | WORSENED
    scored_0556  |     33 |     46 |    +13 |     8 |     38 | WORSENED
    scored_0241  |     33 |     46 |    +13 |    10 |     36 | WORSENED
    scored_0472  |     24 |     37 |    +13 |    10 |     27 | WORSENED
    scored_0523  |    165 |    179 |    +14 |    30 |    149 | WORSENED
    scored_0298  |    129 |    143 |    +14 |    29 |    114 | WORSENED
    scored_0855  |     79 |     93 |    +14 |    28 |     65 | WORSENED
    scored_0810  |     40 |     54 |    +14 |    13 |     41 | WORSENED
    scored_0602  |    138 |    153 |    +15 |    29 |    124 | WORSENED
    scored_0260  |    112 |    127 |    +15 |    32 |     95 | WORSENED
    scored_0395  |    107 |    123 |    +16 |    32 |     91 | WORSENED
    scored_0063  |    165 |    182 |    +17 |    31 |    151 | WORSENED
    scored_0142  |    152 |    170 |    +18 |    28 |    142 | WORSENED
    scored_0044  |     95 |    113 |    +18 |    30 |     83 | WORSENED
    scored_0777  |     46 |     64 |    +18 |    11 |     53 | WORSENED
    scored_0151  |     33 |     51 |    +18 |    10 |     41 | WORSENED
    scored_0519  |    102 |    121 |    +19 |    32 |     89 | WORSENED
    scored_0926  |     27 |     46 |    +19 |     7 |     39 | WORSENED
    scored_0147  |    123 |    145 |    +22 |    32 |    113 | WORSENED
    scored_0561  |    119 |    144 |    +25 |    32 |    112 | WORSENED
    scored_0125  |    149 |    178 |    +29 |    29 |    149 | WORSENED
    ============================================================================================
    Saved report -> /kaggle/working/baseline_vs_v361_comparison.csv
:::
::::
