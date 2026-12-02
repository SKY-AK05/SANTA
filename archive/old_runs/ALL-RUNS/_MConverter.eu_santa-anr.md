---
jupyter:
  kaggle:
    accelerator: none
    dataSources:
    - sourceId: 177055
      sourceType: competition
    - sourceId: 22998821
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
    duration: 5234.374222
    end_time: "2026-11-28T10:23:21.103134+00:00"
    environment_variables: {}
    input_path: \_\_notebook\_\_.ipynb
    output_path: \_\_notebook\_\_.ipynb
    parameters: {}
    start_time: "2026-11-28T08:56:06.728912+00:00"
    version: 2.7.0
---

::: {#c0ddafa6 .cell .markdown papermill="{\"duration\":3.865e-3,\"end_time\":\"2026-11-28T08:56:10.051388+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T08:56:10.047523+00:00\",\"status\":\"completed\"}" tags="[]"}
# Santa 2026 --- Detailed CSV Submission Analyzer, Ensemble Merger & Push Engine (v1.2)

**Goal:** Perform a full structural and parameter-level X-ray of **every discovered submission CSV/Excel file**, merge the best valid programs per puzzle, and push the combined score lower with crash-safe checkpointing, subprocess timeout protection, and ablation telemetry.

### What V1.2 Adds Over V1.1

1.  **Per-Puzzle & Per-Batch Checkpointing (`CKPT_DIR`):**
    - Stage A+B saves atomic checkpoints (`stage_ab_ckpt.json`) every `stage_ab_ckpt_interval` puzzles and on completion.
    - Stage C saves an atomic checkpoint (`stage_c_ckpt.json`) **after every batch**, allowing seamless resume if Kaggle interrupts the run.
2.  **Subprocess Timeout Protection (`run_cpp_batch`):**
    - Enforces hard timeouts on C++ batch (`cpp_batch_timeout_sec`) and single-puzzle (`cpp_single_timeout_sec`) calls, automatically bounded by remaining Stage C budget.
    - Timed-out or failed multi-puzzle batches automatically split into single-puzzle retries so one hard puzzle cannot stall a batch.
3.  **Per-Puzzle Worker Fallbacks:**
    - Stage A+B and Stage C catch worker exceptions per puzzle, log warnings, and fall back to the prior validated champion instead of crashing the run.
4.  **Composite Stage C Ranking:**
    - Ranks Stage C targets by a weighted score combining instruction excess (`excess_steps`), private-cone size (`private_ge3_steps`), inefficiency density (`instr_per_target`), and prior Stage A/B improvement signal (`prior_gain`).
5.  **Stage A/B/C Ablation Metrics, Runtime/Memory Telemetry & Staged Testing:**
    - Logs per-stage instruction savings, improved puzzle counts, timeouts, worker fallbacks, wall-clock runtime, and peak RSS memory.
    - Supports `CONFIG["puzzle_limit"]` (set to `20`, then `200`, then `None` for all 1,000 puzzles) and compares full runs against the `244,120` champion baseline.

> **Note on signed intermediates:** `CalculatorVM.validate_program` strictly enforces `1 <= val <= value_limit` at every step, so negative or zero intermediates are invalid under the competition VM rules and remain disallowed in the C++ solver.
:::

:::: {#ed32ea78 .cell .code execution_count="1" execution="{\"iopub.execute_input\":\"2026-11-28T08:56:10.060015Z\",\"iopub.status.busy\":\"2026-11-28T08:56:10.059702Z\",\"iopub.status.idle\":\"2026-11-28T08:56:10.686753Z\",\"shell.execute_reply\":\"2026-11-28T08:56:10.685578Z\"}" papermill="{\"duration\":0.634334,\"end_time\":\"2026-11-28T08:56:10.68906+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T08:56:10.054726+00:00\",\"status\":\"completed\"}" tags="[]"}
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
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

try:
    import resource
except ImportError:
    resource = None

try:
    import openpyxl
except ImportError:
    openpyxl = None

# ==============================================================================
# CONFIGURATION
# ==============================================================================
SOLVER_VERSION = "ensemble-analyzer-v1.2.0"

CONFIG = {
    "seed": 42,
    "expected_full_puzzle_count": 1000,
    # Staged test control: set to 20, then 200, then None for all 1,000 puzzles:
    "puzzle_limit": None,
    "champion_baseline_instructions": 244_120,
    "target_goal_instructions": 120_000,
    "max_workers": min(4, os.cpu_count() or 1),
    # Checkpoint & recovery controls:
    "resume_from_checkpoints": True,
    "stage_ab_ckpt_interval": 25,
    # Extra directories to scan in addition to /kaggle/input and current directory:
    "extra_submission_dirs": [],
    # Stage B: Cross-submission sub-DAG Steiner fusion across ALL puzzles
    "enable_cross_submission_steiner": True,
    "joint_restarts": 12,
    "enable_2opt": True,
    "enable_egraph_rewrite": True,
    "enable_peephole_window": True,
    "peephole_window_size": 6,
    # Stage C: Targeted C++ scaffold-seeded push on top-N highest-potential puzzles
    "enable_cpp_targeted_push": True,
    "cpp_push_top_n": 300,
    "cpp_push_beam_width": 10,
    "cpp_push_top_k": 10,
    "cpp_push_mining_rounds": 3,
    "max_scaffold_seeds": 14,
    "cpp_batch_size": 8,
    "cpp_batch_timeout_sec": 180,
    "cpp_single_timeout_sec": 45,
    "stage_c_time_budget_sec": 5400,
    "stage_c_rank_weights": {
        "excess": 1.0,
        "private_ge3": 0.75,
        "instr_per_target": 12.0,
        "prior_gain": 2.5,
    },
}

IS_KAGGLE = Path("/kaggle/input").is_dir()
WORK_DIR = Path("/kaggle/working") if IS_KAGGLE else Path.cwd() / "santa2026_ensemble_work"
WORK_DIR.mkdir(parents=True, exist_ok=True)
CKPT_DIR = WORK_DIR / "checkpoints"
CKPT_DIR.mkdir(parents=True, exist_ok=True)

SUBMISSION_PATH = WORK_DIR / "submission.csv"
TRIAGE_CSV_PATH = WORK_DIR / "triage_priorities.csv"
CSV_ANALYSIS_PATH = WORK_DIR / "csv_analysis_report.json"

logger = logging.getLogger("santa2026_analyzer")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)s | %(message)s", "%H:%M:%S"))
    logger.addHandler(handler)
logger.propagate = False

csv.field_size_limit(1 << 30)

PIPELINE_START_TIME = time.perf_counter()
TELEMETRY: Dict[str, Any] = {
    "stages": {},
    "cpp_timeouts": 0,
    "stage_ab_fallbacks": 0,
    "stage_c_fallbacks": 0,
}
ABLATION_METRICS: List[Dict[str, Any]] = []


def get_peak_rss_mb() -> float:
    if resource is None:
        return 0.0
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    divisor = (1024.0 * 1024.0) if sys.platform == "darwin" else 1024.0
    return round(usage / divisor, 1)


def deterministic_seed(*parts: Any) -> int:
    msg = "|".join(str(p) for p in parts).encode("utf-8")
    return int.from_bytes(hashlib.sha256(msg).digest()[:8], "little")


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def atomic_write_json(path: Path, payload: Any, indent: Optional[int] = 2) -> None:
    if indent is None:
        atomic_write_text(path, json.dumps(payload, separators=(",", ":")))
    else:
        atomic_write_text(path, json.dumps(payload, indent=indent))


def save_checkpoint(filename: str, payload: Dict[str, Any]) -> None:
    atomic_write_json(CKPT_DIR / filename, payload, indent=None)


def load_checkpoint(
    filename: str,
    expected_sha: str,
    expected_puzzle_limit: Optional[int],
) -> Optional[Dict[str, Any]]:
    if not CONFIG["resume_from_checkpoints"]:
        return None
    p = CKPT_DIR / filename
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if data.get("dataset_sha256") != expected_sha:
            logger.warning(f"Ignoring checkpoint '{filename}': dataset SHA256 mismatch.")
            return None
        if data.get("puzzle_limit") != expected_puzzle_limit:
            logger.warning(
                f"Ignoring checkpoint '{filename}': puzzle_limit mismatch "
                f"(ckpt={data.get('puzzle_limit')} vs current={expected_puzzle_limit})."
            )
            return None
        return data
    except Exception as exc:
        logger.warning(f"Could not load checkpoint '{filename}': {exc}")
        return None


def compute_stage_ablation(
    stage_name: str,
    ordered_ids: Sequence[str],
    before_map: Dict[str, Dict[str, Any]],
    after_map: Dict[str, Dict[str, Any]],
    elapsed_sec: float,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    before_sum = sum(before_map[pid]["length"] for pid in ordered_ids)
    after_sum = sum(after_map[pid]["length"] for pid in ordered_ids)
    deltas = [before_map[pid]["length"] - after_map[pid]["length"] for pid in ordered_ids]
    improved = [d for d in deltas if d > 0]
    regressed = [d for d in deltas if d < 0]
    entry: Dict[str, Any] = {
        "stage": stage_name,
        "before_instructions": before_sum,
        "after_instructions": after_sum,
        "instructions_saved": before_sum - after_sum,
        "puzzles_improved": len(improved),
        "puzzles_regressed": len(regressed),
        "avg_saving_per_improved": round(sum(improved) / len(improved), 2) if improved else 0.0,
        "max_single_puzzle_saving": max(improved) if improved else 0,
        "elapsed_sec": round(elapsed_sec, 2),
        "peak_rss_mb": get_peak_rss_mb(),
    }
    if extra:
        entry.update(extra)
    return entry


logger.info(
    f"Engine={SOLVER_VERSION} | Env={'Kaggle' if IS_KAGGLE else 'Local'} | "
    f"WorkDir={WORK_DIR} | Workers={CONFIG['max_workers']} | "
    f"PuzzleLimit={CONFIG['puzzle_limit']} | PeakRSS={get_peak_rss_mb()}MB"
)
```

::: {.output .stream .stdout}
    [08:56:10] INFO | Engine=ensemble-analyzer-v1.2.0 | Env=Kaggle | WorkDir=/kaggle/working | Workers=4 | PuzzleLimit=None | PeakRSS=163.2MB
:::
::::

:::: {#a1c84af0 .cell .code execution_count="2" execution="{\"iopub.execute_input\":\"2026-11-28T08:56:10.697737Z\",\"iopub.status.busy\":\"2026-11-28T08:56:10.697207Z\",\"iopub.status.idle\":\"2026-11-28T08:56:10.905122Z\",\"shell.execute_reply\":\"2026-11-28T08:56:10.904157Z\"}" papermill="{\"duration\":0.214584,\"end_time\":\"2026-11-28T08:56:10.906985+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T08:56:10.692401+00:00\",\"status\":\"completed\"}" tags="[]"}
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
    """Strict Santa 2026 48-register calculator simulator & validator."""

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


def find_puzzle_csv() -> Path:
    hits: List[Path] = []
    if Path("/kaggle/input").is_dir():
        for p in sorted(Path("/kaggle/input").rglob("puzzles.csv")):
            if "practice" not in str(p).lower():
                hits.append(p)
    for base in (Path.cwd(), *Path.cwd().parents, *map(Path, CONFIG["extra_submission_dirs"])):
        for rel in (base / "puzzles.csv", base / "data" / "puzzles.csv"):
            if rel.is_file() and rel not in hits:
                hits.append(rel)
    if not hits:
        raise FileNotFoundError("Could not find 'puzzles.csv'. Attach the Santa 2026 competition dataset.")
    logger.info(f"Resolved puzzles.csv: {hits[0]}")
    return hits[0]


def load_puzzles(path: Path) -> Tuple[Dict[str, Puzzle], List[str], str]:
    sha = compute_file_sha256(path)
    puzzles: Dict[str, Puzzle] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            pid = (row.get("id") or "").strip()
            if not pid:
                continue
            starts = tuple(int(x) for x in json.loads(row["starting_values"]))
            targets = tuple(int(x) for x in json.loads(row["targets"]))
            limit = int(row["value_limit"])
            regs = int(row["registers"])
            puzzles[pid] = Puzzle(
                pid=pid,
                starts=starts,
                targets=targets,
                unique_targets=frozenset(targets),
                limit=limit,
                registers=regs,
            )
    ordered_ids = sorted(puzzles.keys())
    if CONFIG["puzzle_limit"] is not None:
        limit_n = max(1, int(CONFIG["puzzle_limit"]))
        ordered_ids = ordered_ids[:limit_n]
        puzzles = {pid: puzzles[pid] for pid in ordered_ids}
        logger.warning(f"Staged test mode active: restricting run to first {len(ordered_ids)} puzzles.")
    return puzzles, ordered_ids, sha


PUZZLE_CSV_PATH = find_puzzle_csv()
PUZZLES, ORDERED_IDS, DATASET_SHA256 = load_puzzles(PUZZLE_CSV_PATH)
TOTAL_LB = sum(p.lower_bound for p in PUZZLES.values())
logger.info(
    f"Loaded {len(PUZZLES):,} puzzles | SHA256={DATASET_SHA256[:16]}... | "
    f"Unmet Target LB={TOTAL_LB:,} | Target Goal={CONFIG['target_goal_instructions']:,}"
)
```

::: {.output .stream .stdout}
    [08:56:10] INFO | Resolved puzzles.csv: /kaggle/input/competitions/santa-2026/puzzles.csv
    [08:56:10] INFO | Loaded 1,000 puzzles | SHA256=b0c70d849eca078a... | Unmet Target LB=26,898 | Target Goal=120,000
:::
::::

:::: {#28e13358 .cell .code execution_count="3" execution="{\"iopub.execute_input\":\"2026-11-28T08:56:10.915218Z\",\"iopub.status.busy\":\"2026-11-28T08:56:10.914884Z\",\"iopub.status.idle\":\"2026-11-28T08:56:21.242464Z\",\"shell.execute_reply\":\"2026-11-28T08:56:21.241352Z\"}" papermill="{\"duration\":10.334215,\"end_time\":\"2026-11-28T08:56:21.244391+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T08:56:10.910176+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
EXCLUDED_FILENAMES = frozenset({
    "puzzles.csv",
    "practice_puzzles.csv",
    "sample_submission.csv",
    "triage_priorities.csv",
})


def discover_all_submission_files() -> List[Path]:
    """Find all .csv, .xlsx, and .xls files across /kaggle/input, cwd, and extra_submission_dirs."""
    roots: List[Path] = []
    if Path("/kaggle/input").is_dir():
        roots.append(Path("/kaggle/input"))
    roots.append(Path.cwd())
    for d in CONFIG["extra_submission_dirs"]:
        p = Path(d)
        if p.exists():
            roots.append(p)

    discovered: List[Path] = []
    seen_resolved: Set[Path] = set()
    skip_dirs = {WORK_DIR.resolve(), CKPT_DIR.resolve()}

    for root in roots:
        if root.is_file():
            candidates = [root]
        else:
            candidates = sorted(
                p for p in root.rglob("*")
                if p.is_file() and p.suffix.lower() in {".csv", ".xlsx", ".xls"}
            )
        for p in candidates:
            res = p.resolve()
            if res in seen_resolved:
                continue
            if any(sd == res.parent or sd in res.parents for sd in skip_dirs):
                continue
            if p.name.lower() in EXCLUDED_FILENAMES:
                continue
            seen_resolved.add(res)
            discovered.append(p)

    return discovered


def _parse_program_cell(cell: Any) -> Optional[List[List[Any]]]:
    if cell is None:
        return None
    if isinstance(cell, (list, tuple)):
        return [list(x) for x in cell]
    if isinstance(cell, str):
        s = cell.strip()
        if not s or not s.startswith("["):
            return None
        try:
            parsed = json.loads(s)
            if isinstance(parsed, list):
                return parsed
        except Exception:
            return None
    return None


def read_submission_tables_from_file(path: Path) -> List[Tuple[str, Dict[str, List[List[Any]]]]]:
    suffix = path.suffix.lower()
    tables: List[Tuple[str, Dict[str, List[List[Any]]]]] = []

    if suffix == ".csv":
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as f:
                reader = csv.reader(f)
                header = next(reader, None)
                if not header:
                    return []
                norm_hdr = [h.strip().lower() for h in header]
                if "id" not in norm_hdr or "program" not in norm_hdr:
                    return []
                id_idx = norm_hdr.index("id")
                prog_idx = norm_hdr.index("program")
                mapping: Dict[str, List[List[Any]]] = {}
                for row in reader:
                    if len(row) <= max(id_idx, prog_idx):
                        continue
                    pid = row[id_idx].strip()
                    prog = _parse_program_cell(row[prog_idx])
                    if pid and prog is not None:
                        mapping[pid] = prog
                if mapping:
                    tables.append((path.name, mapping))
        except Exception as exc:
            logger.warning(f"Skipping unreadable CSV '{path}': {exc}")
        return tables

    if suffix in {".xlsx", ".xls"}:
        if openpyxl is None:
            logger.warning(f"openpyxl not installed; cannot read Excel file '{path}'.")
            return []
        try:
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                rows_iter = ws.iter_rows(values_only=True)
                header = next(rows_iter, None)
                if not header:
                    continue
                norm_hdr = [str(h).strip().lower() if h is not None else "" for h in header]
                if "id" not in norm_hdr or "program" not in norm_hdr:
                    continue
                id_idx = norm_hdr.index("id")
                prog_idx = norm_hdr.index("program")
                mapping = {}
                for row in rows_iter:
                    if row is None or len(row) <= max(id_idx, prog_idx):
                        continue
                    pid_raw = row[id_idx]
                    if pid_raw is None:
                        continue
                    pid = str(pid_raw).strip()
                    prog = _parse_program_cell(row[prog_idx])
                    if pid and prog is not None:
                        mapping[pid] = prog
                if mapping:
                    label = f"{path.name}[{sheet_name}]" if len(wb.sheetnames) > 1 else path.name
                    tables.append((label, mapping))
            wb.close()
        except Exception as exc:
            logger.warning(f"Skipping unreadable Excel file '{path}': {exc}")
        return tables

    return []


def _quantile(vals: Sequence[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    pos = (len(s) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(s[lo])
    return float(s[lo] + (s[hi] - s[lo]) * (pos - lo))


def analyze_all_csv_parameters(
    puzzles: Dict[str, Puzzle],
    ordered_ids: List[str],
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, List[Tuple[str, List[List[Any]]]]], Dict[str, Any]]:
    """
    Comprehensive parameter, length, small-solution, operator, register, and pairwise comparison
    analyzer across all discovered submission CSV/Excel files.
    """
    files = discover_all_submission_files()
    all_valid_by_pid: Dict[str, List[Tuple[str, List[List[Any]]]]] = defaultdict(list)
    valid_sources_map: Dict[str, Dict[str, List[List[Any]]]] = {}
    file_reports: List[Dict[str, Any]] = []

    for fpath in files:
        for label, raw_map in read_submission_tables_from_file(fpath):
            valid_progs: Dict[str, List[List[Any]]] = {}
            invalid_cnt = 0
            op_counts: Counter = Counter()
            lens: List[int] = []
            byte_sizes: List[int] = []
            max_reg_seen = -1
            dest_regs_used: Set[int] = set()
            total_writes = 0

            for pid, prog in raw_map.items():
                if pid not in puzzles:
                    continue
                p = puzzles[pid]
                vm = CalculatorVM(p.registers, p.limit)
                ok_f, _ = vm.validate_program(p.starts, p.targets, prog, check_bytes=True)
                ok_r, _ = vm.validate_program(p.starts, list(reversed(p.targets)), prog, check_bytes=True)
                if ok_f and ok_r:
                    valid_progs[pid] = prog
                    all_valid_by_pid[pid].append((label, prog))
                    lens.append(len(prog))
                    byte_sizes.append(len(json.dumps(prog, separators=(",", ":")).encode("utf-8")))
                    for insn in prog:
                        op, i, j, d = insn
                        op_counts[op] += 1
                        max_reg_seen = max(max_reg_seen, i, j, d)
                        dest_regs_used.add(d)
                        total_writes += 1
                else:
                    invalid_cnt += 1

            n_valid = len(lens)
            sum_insns = sum(lens)
            mean_l = (sum_insns / n_valid) if n_valid else 0.0
            std_l = (
                math.sqrt(sum((x - mean_l) ** 2 for x in lens) / n_valid) if n_valid else 0.0
            )
            tot_ops = sum(op_counts.values())
            div_cnt = op_counts.get("/", 0)
            small_le5 = sum(1 for x in lens if x <= 5)
            small_le10 = sum(1 for x in lens if x <= 10)
            reuse_ratio = 1.0 - (len(dest_regs_used) / max(1, total_writes))

            rep = {
                "source": label,
                "path": str(fpath),
                "valid_puzzles": n_valid,
                "invalid_puzzles": invalid_cnt,
                "complete_full_set": (n_valid == len(ordered_ids)),
                "total_instructions": sum_insns if n_valid == len(ordered_ids) else None,
                "valid_sum_instructions": sum_insns,
                "length_params": {
                    "min": min(lens) if lens else 0,
                    "p25": round(_quantile(lens, 0.25), 1),
                    "median": round(_quantile(lens, 0.50), 1),
                    "mean": round(mean_l, 2),
                    "std": round(std_l, 2),
                    "p75": round(_quantile(lens, 0.75), 1),
                    "p90": round(_quantile(lens, 0.90), 1),
                    "p99": round(_quantile(lens, 0.99), 1),
                    "max": max(lens) if lens else 0,
                },
                "small_solutions": {
                    "count_le_5_insns": small_le5,
                    "pct_le_5_insns": round(100.0 * small_le5 / max(1, n_valid), 2),
                    "count_le_10_insns": small_le10,
                    "pct_le_10_insns": round(100.0 * small_le10 / max(1, n_valid), 2),
                },
                "operator_params": {
                    "counts": dict(op_counts),
                    "div_count": div_cnt,
                    "div_share_pct": round(100.0 * div_cnt / max(1, tot_ops), 3),
                    "mul_share_pct": round(100.0 * op_counts.get("*", 0) / max(1, tot_ops), 2),
                    "add_share_pct": round(100.0 * op_counts.get("+", 0) / max(1, tot_ops), 2),
                    "sub_share_pct": round(100.0 * op_counts.get("-", 0) / max(1, tot_ops), 2),
                },
                "register_params": {
                    "max_reg_index_used": max_reg_seen,
                    "distinct_dest_regs": len(dest_regs_used),
                    "total_writes": total_writes,
                    "reg_overwrite_reuse_rate": round(reuse_ratio, 4),
                },
                "byte_size_params": {
                    "mean_bytes": round(sum(byte_sizes) / max(1, n_valid), 1),
                    "max_bytes": max(byte_sizes) if byte_sizes else 0,
                },
                "unique_strict_wins": 0,
                "tied_best_count": 0,
            }
            file_reports.append(rep)
            if valid_progs:
                valid_sources_map[label] = valid_progs

    if not valid_sources_map:
        raise RuntimeError("No valid submission files with matching puzzle IDs were found!")

    champions: Dict[str, Dict[str, Any]] = {}
    for pid in ordered_ids:
        cands = all_valid_by_pid.get(pid, [])
        if not cands:
            raise ValueError(f"Puzzle {pid} has 0 valid programs across all submission files!")
        min_l = min(len(prog) for _, prog in cands)
        winners = [(lbl, prog) for lbl, prog in cands if len(prog) == min_l]
        win_lbl, win_prog = winners[0]
        champions[pid] = {
            "length": min_l,
            "mode": f"ensemble_raw({win_lbl})",
            "program": win_prog,
        }
        for rep in file_reports:
            lbl = rep["source"]
            if lbl in valid_sources_map and pid in valid_sources_map[lbl]:
                if len(valid_sources_map[lbl][pid]) == min_l:
                    rep["tied_best_count"] += 1
                    if len(winners) == 1:
                        rep["unique_strict_wins"] += 1

    file_reports.sort(key=lambda r: (not r["complete_full_set"], r["total_instructions"] or 10**9, r["source"]))

    # Pairwise head-to-head comparison across complete sources
    complete_labels = [r["source"] for r in file_reports if r["complete_full_set"]]
    pairwise_wins: Dict[str, Dict[str, int]] = {}
    for a_lbl in complete_labels:
        pairwise_wins[a_lbl] = {}
        for b_lbl in complete_labels:
            if a_lbl == b_lbl:
                pairwise_wins[a_lbl][b_lbl] = 0
                continue
            a_better = sum(
                1 for pid in ordered_ids
                if len(valid_sources_map[a_lbl][pid]) < len(valid_sources_map[b_lbl][pid])
            )
            pairwise_wins[a_lbl][b_lbl] = a_better

    print("=" * 106)
    print("DETAILED CSV / WORKBOOK PARAMETER & STRUCTURE LOOPHOLE ANALYSIS")
    print("=" * 106)
    print(
        f"{'Source':<26} | {'Total':>8} | {'Min/Med/Max':>13} | {'<=5 Insn':>8} | "
        f"{'/ Share':>8} | {'MaxReg':>6} | {'UniqWin':>7}"
    )
    print("-" * 106)
    for rep in file_reports:
        lp = rep["length_params"]
        ss = rep["small_solutions"]
        op = rep["operator_params"]
        rp = rep["register_params"]
        tot_s = f"{rep['total_instructions']:,}" if rep["total_instructions"] is not None else "PARTIAL"
        mmm = f"{lp['min']}/{int(lp['median'])}/{lp['max']}"
        print(
            f"{rep['source']:<26} | {tot_s:>8} | {mmm:>13} | {ss['count_le_5_insns']:>8} | "
            f"{op['div_share_pct']:>7.2f}% | {rp['max_reg_index_used']:>6} | {rep['unique_strict_wins']:>7}"
        )
    print("=" * 106)

    analysis_bundle = {
        "file_count": len(file_reports),
        "files": file_reports,
        "pairwise_strict_wins": pairwise_wins,
        "raw_best_of_all_sum": sum(v["length"] for v in champions.values()),
    }
    return champions, all_valid_by_pid, analysis_bundle


_t0_stage0 = time.perf_counter()
CHAMPS_STAGE0_RAW, ALL_VALID_BY_PID, CSV_ANALYSIS_BUNDLE = analyze_all_csv_parameters(PUZZLES, ORDERED_IDS)
TELEMETRY["stages"]["stage_0_merge"] = {
    "elapsed_sec": round(time.perf_counter() - _t0_stage0, 2),
    "peak_rss_mb": get_peak_rss_mb(),
    "files_scanned": CSV_ANALYSIS_BUNDLE["file_count"],
}
```

::: {.output .stream .stdout}
    ==========================================================================================================
    DETAILED CSV / WORKBOOK PARAMETER & STRUCTURE LOOPHOLE ANALYSIS
    ==========================================================================================================
    Source                     |    Total |   Min/Med/Max | <=5 Insn |  / Share | MaxReg | UniqWin
    ----------------------------------------------------------------------------------------------------------
    submission (2).csv         |  185,440 |     2/187/375 |       12 |    2.51% |     47 |     115
    submission (3).csv         |  185,817 |     2/187/378 |       12 |    2.50% |     47 |      27
    submission_1000_phase7.csv |  244,120 |     2/242/533 |       12 |    0.41% |     47 |       0
    submission_1000_phase6.csv |  247,025 |     2/245/596 |       12 |    0.40% |     47 |       0
    submission_1000_phase4.csv |  248,832 |     2/248/596 |       12 |    0.40% |     47 |       0
    submission.csv             |  252,952 |     2/265/641 |       14 |    2.54% |     47 |     211
    submission (1).csv         |  296,471 |     2/306/676 |       12 |    0.34% |     47 |       0
    ==========================================================================================================
:::
::::

::: {#3f582cc4 .cell .code execution_count="4" execution="{\"iopub.execute_input\":\"2026-11-28T08:56:21.253025Z\",\"iopub.status.busy\":\"2026-11-28T08:56:21.252695Z\",\"iopub.status.idle\":\"2026-11-28T08:56:21.315075Z\",\"shell.execute_reply\":\"2026-11-28T08:56:21.314324Z\"}" papermill="{\"duration\":6.9136e-2,\"end_time\":\"2026-11-28T08:56:21.316917+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T08:56:21.247781+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
def optimize_v1_ssa(
    starting_values: Sequence[int],
    targets: Sequence[int],
    program: Sequence[Sequence[Any]],
    value_limit: int,
    num_registers: int = 48,
    deduplicate_ever: bool = True,
) -> Optional[List[List[Any]]]:
    """Copy-folding (*1, +0, -0, /1) + CSE value numbering + backward liveness + SSA register allocation."""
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
    rounds: int = 5,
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
                        if target_val in val_to_expr and comb_val > 0 and target_val not in unmet:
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
    if not CONFIG["enable_peephole_window"] or not program:
        return None
    if vm is None:
        vm = CalculatorVM(puzzle.registers, puzzle.limit)

    win = max(2, min(int(CONFIG["peephole_window_size"]), 8))
    best: Optional[List[List[Any]]] = None
    prog_list = [list(x) for x in program]

    for start_i in range(0, len(prog_list), max(1, win // 2)):
        end_i = min(len(prog_list), start_i + win)
        if end_i - start_i < 2:
            continue
        reduced = prog_list[:start_i] + prog_list[end_i:]
        cleaned = optimize_v1_ssa(puzzle.starts, puzzle.targets, reduced, puzzle.limit, puzzle.registers, True)
        if cleaned is not None and vm.validate_program(puzzle.starts, puzzle.targets, cleaned)[0]:
            if best is None or len(cleaned) < len(best):
                best = cleaned

    return best


def polish_and_validate(
    puzzle: Puzzle,
    candidate: Optional[Sequence[Sequence[Any]]],
    vm: Optional[CalculatorVM] = None,
) -> Optional[List[List[Any]]]:
    if candidate is None:
        return None
    if vm is None:
        vm = CalculatorVM(puzzle.registers, puzzle.limit)

    best: Optional[List[List[Any]]] = None
    raw_list = [list(insn) for insn in candidate]
    if vm.validate_program(puzzle.starts, puzzle.targets, raw_list)[0]:
        best = raw_list

    for dedup in (True, False):
        cleaned = optimize_v1_ssa(
            puzzle.starts, puzzle.targets, raw_list, puzzle.limit, puzzle.registers, deduplicate_ever=dedup
        )
        if cleaned is not None and vm.validate_program(puzzle.starts, puzzle.targets, cleaned)[0]:
            if best is None or len(cleaned) < len(best):
                best = cleaned

    if best is not None and CONFIG["enable_egraph_rewrite"]:
        eg = egraph_saturate_and_extract(
            puzzle.starts, puzzle.targets, best, puzzle.limit, puzzle.registers, rounds=4
        )
        if eg is not None and vm.validate_program(puzzle.starts, puzzle.targets, eg)[0]:
            if len(eg) < len(best):
                best = eg

    if best is not None and CONFIG["enable_peephole_window"]:
        pw = peephole_window_optimize(puzzle, best, vm)
        if pw is not None and len(pw) < len(best):
            best = pw

    return best


def dag_ownership_autopsy(puzzle: Puzzle, program: Sequence[Sequence[Any]], vm: Optional[CalculatorVM] = None) -> Dict[str, Any]:
    if vm is None:
        vm = CalculatorVM(puzzle.registers, puzzle.limit)
    ok, _, trace = vm.validate_program(puzzle.starts, puzzle.targets, program, check_bytes=False, return_trace=True)
    if not ok or not trace:
        return {
            "shared_steps": 0, "private_steps": 0, "private_ge3_steps": 0,
            "backbone_pct": 0.0, "max_depth": 0, "max_strahler": 1, "peak_live_regs": len(puzzle.starts),
        }

    tset = puzzle.unique_targets
    L = len(trace)
    reg_def = {r: -1 for r in range(len(puzzle.starts))}
    parents: List[List[int]] = [[] for _ in range(L)]
    depth_of = [-1] * L
    strahler_of = [1] * L
    target_owner: List[Set[int]] = [set() for _ in range(L)]
    seen_targets = set(puzzle.starts) & tset
    last_use = [-1] * L

    for step, _, i, j, dest, _, _, val in trace:
        s_idx = step - 1
        pa = reg_def.get(i, -1)
        pb = reg_def.get(j, -1)
        ps = []
        if pa >= 0:
            ps.append(pa)
            if s_idx > last_use[pa]:
                last_use[pa] = s_idx
        if pb >= 0 and pb != pa:
            ps.append(pb)
            if s_idx > last_use[pb]:
                last_use[pb] = s_idx
        parents[s_idx] = ps
        da = depth_of[pa] if pa >= 0 else 0
        db = depth_of[pb] if pb >= 0 else 0
        depth_of[s_idx] = max(da, db) + 1
        sa = strahler_of[pa] if pa >= 0 else 1
        sb = strahler_of[pb] if pb >= 0 else 1
        strahler_of[s_idx] = (sa + 1) if sa == sb else max(sa, sb)
        reg_def[dest] = s_idx
        if val in tset and val not in seen_targets:
            seen_targets.add(val)
            target_owner[s_idx].add(val)

    for s_idx in range(L - 1, -1, -1):
        owners = target_owner[s_idx]
        if owners:
            for p in parents[s_idx]:
                target_owner[p].update(owners)

    shared_steps = 0
    private_by_target: Counter = Counter()
    for s_idx in range(L):
        n_own = len(target_owner[s_idx])
        if n_own >= 2:
            shared_steps += 1
        elif n_own == 1:
            private_by_target[next(iter(target_owner[s_idx]))] += 1

    cone_lens = list(private_by_target.values())
    priv_ge3_steps = sum(k for k in cone_lens if k >= 3)
    priv_total_steps = sum(cone_lens)

    live_delta = [0] * (L + 2)
    for s_idx in range(L):
        end_s = max(s_idx, last_use[s_idx])
        live_delta[s_idx] += 1
        live_delta[end_s + 1] -= 1
    cur = len(puzzle.starts)
    peak_live = cur
    for s_idx in range(L):
        cur += live_delta[s_idx]
        if cur > peak_live:
            peak_live = cur

    return {
        "shared_steps": shared_steps,
        "private_steps": priv_total_steps,
        "private_ge3_steps": priv_ge3_steps,
        "backbone_pct": round(100.0 * shared_steps / max(L, 1), 2),
        "max_depth": max(depth_of) if depth_of else 0,
        "max_strahler": max(strahler_of) if strahler_of else 1,
        "peak_live_regs": min(puzzle.registers, peak_live),
    }
```
:::

::::: {#2adc922a .cell .code execution_count="5" execution="{\"iopub.execute_input\":\"2026-11-28T08:56:21.325504Z\",\"iopub.status.busy\":\"2026-11-28T08:56:21.325073Z\",\"iopub.status.idle\":\"2026-11-28T09:11:43.326368Z\",\"shell.execute_reply\":\"2026-11-28T09:11:43.325302Z\"}" papermill="{\"duration\":922.008194,\"end_time\":\"2026-11-28T09:11:43.32845+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T08:56:21.320256+00:00\",\"status\":\"completed\"}" tags="[]"}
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
    n_restarts: int = 12,
    seed: int = 42,
    enable_2opt: bool = True,
) -> Optional[List[List[Any]]]:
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

        improved = True
        while improved:
            improved = False
            sweep_order = list(unmet)
            if restart > 0:
                rng.shuffle(sweep_order)
            for t in sweep_order:
                if len(op_sets[t]) <= 1:
                    continue
                other_union: Set[Tuple[int, str, int, int]] = set()
                for t2 in unmet:
                    if t2 != t:
                        other_union.update(op_sets[t2][choice[t2]])
                cur_best_idx = choice[t]
                cur_best_size = len(other_union | op_sets[t][cur_best_idx])
                for idx, oset in enumerate(op_sets[t]):
                    sz = len(other_union | oset)
                    if sz < cur_best_size:
                        cur_best_size = sz
                        cur_best_idx = idx
                if cur_best_idx != choice[t]:
                    choice[t] = cur_best_idx
                    improved = True

            if not improved and enable_2opt and len(unmet) >= 2:
                multi = [t for t in sweep_order if len(op_sets[t]) > 1]
                cur_u: Set[Tuple[int, str, int, int]] = set()
                for t2 in unmet:
                    cur_u.update(op_sets[t2][choice[t2]])
                cur_sz = len(cur_u)
                pair_limit = min(len(multi), 24)
                for a_idx in range(pair_limit):
                    t1 = multi[a_idx]
                    for b_idx in range(a_idx + 1, pair_limit):
                        t2 = multi[b_idx]
                        base_u: Set[Tuple[int, str, int, int]] = set()
                        for t3 in unmet:
                            if t3 != t1 and t3 != t2:
                                base_u.update(op_sets[t3][choice[t3]])
                        best_pair = None
                        best_pair_sz = cur_sz
                        for i1, s1 in enumerate(op_sets[t1]):
                            for i2, s2 in enumerate(op_sets[t2]):
                                if i1 == choice[t1] and i2 == choice[t2]:
                                    continue
                                psz = len(base_u | s1 | s2)
                                if psz < best_pair_sz:
                                    best_pair_sz = psz
                                    best_pair = (i1, i2)
                        if best_pair is not None:
                            choice[t1], choice[t2] = best_pair
                            improved = True
                            break
                    if improved:
                        break

        total_union: Set[Tuple[int, str, int, int]] = set()
        for t in unmet:
            total_union.update(op_sets[t][choice[t]])
        if len(total_union) < best_union_size:
            best_union_size = len(total_union)
            best_assignment = dict(choice)

    if best_assignment is None:
        return None

    return _compile_merged_candidates(puzzle, unmet, sorted_pool, best_assignment)


def _stage_ab_worker(task: Tuple[Puzzle, Dict[str, Any], List[Tuple[str, List[List[Any]]]]]) -> Tuple[str, Dict[str, Any], Dict[str, Any]]:
    p, raw_best, all_file_progs = task
    vm = CalculatorVM(p.registers, p.limit)

    polished_best_prog = raw_best["program"]
    polished_best_mode = raw_best["mode"]

    cand_pool: Dict[int, List[List[Tuple[int, str, int, int]]]] = defaultdict(list)
    seen_sigs: Dict[int, Set[FrozenSet[Tuple[int, str, int, int]]]] = defaultdict(set)

    def register_program_dags(prog: Sequence[Sequence[Any]]) -> None:
        extracted = extract_target_sub_dags_from_program(p, prog)
        for t, ops in extracted.items():
            sig = frozenset(ops)
            if sig not in seen_sigs[t]:
                seen_sigs[t].add(sig)
                cand_pool[t].append(ops)

    for lbl, prog in all_file_progs:
        register_program_dags(prog)
        cleaned = polish_and_validate(p, prog, vm)
        if cleaned is not None:
            register_program_dags(cleaned)
            if len(cleaned) < len(polished_best_prog):
                polished_best_prog = cleaned
                polished_best_mode = f"polished({lbl})"

    stage_a_entry = {
        "length": len(polished_best_prog),
        "mode": polished_best_mode,
        "program": polished_best_prog,
    }

    stage_b_prog = polished_best_prog
    stage_b_mode = polished_best_mode
    if CONFIG["enable_cross_submission_steiner"] and len(all_file_progs) >= 2:
        joint_raw = joint_steiner_select(
            p, cand_pool, n_restarts=CONFIG["joint_restarts"], seed=CONFIG["seed"], enable_2opt=CONFIG["enable_2opt"]
        )
        cleaned_joint = polish_and_validate(p, joint_raw, vm)
        if cleaned_joint is not None and len(cleaned_joint) < len(stage_b_prog):
            stage_b_prog = cleaned_joint
            stage_b_mode = "cross_sub_steiner"

    stage_b_entry = {
        "length": len(stage_b_prog),
        "mode": stage_b_mode,
        "program": stage_b_prog,
    }
    return p.pid, stage_a_entry, stage_b_entry


def run_stages_ab_polish_and_cross_steiner(
    puzzles: Dict[str, Puzzle],
    ordered_ids: List[str],
    raw_champs: Dict[str, Dict[str, Any]],
    all_valid_by_pid: Dict[str, List[Tuple[str, List[List[Any]]]]],
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, Any]]:
    t0 = time.perf_counter()
    ckpt_name = "stage_ab_ckpt.json"
    champs_a: Dict[str, Dict[str, Any]] = {}
    champs_b: Dict[str, Dict[str, Any]] = {}
    fallbacks = 0

    ckpt = load_checkpoint(ckpt_name, DATASET_SHA256, CONFIG["puzzle_limit"])
    if ckpt is not None:
        loaded_a = ckpt.get("champs_a", {})
        loaded_b = ckpt.get("champs_b", {})
        for pid in ordered_ids:
            if pid in loaded_a and pid in loaded_b:
                champs_a[pid] = loaded_a[pid]
                champs_b[pid] = loaded_b[pid]
        fallbacks = int(ckpt.get("fallbacks", 0))
        logger.info(
            f"Resumed Stage A+B from checkpoint: {len(champs_b)}/{len(ordered_ids)} puzzles already complete."
        )

    remaining_ids = [pid for pid in ordered_ids if pid not in champs_b]
    ckpt_interval = max(1, int(CONFIG["stage_ab_ckpt_interval"]))

    def _flush_ab_ckpt() -> None:
        save_checkpoint(
            ckpt_name,
            {
                "solver_version": SOLVER_VERSION,
                "dataset_sha256": DATASET_SHA256,
                "puzzle_limit": CONFIG["puzzle_limit"],
                "completed_count": len(champs_b),
                "fallbacks": fallbacks,
                "champs_a": champs_a,
                "champs_b": champs_b,
            },
        )

    if remaining_ids:
        tasks = [(puzzles[pid], raw_champs[pid], all_valid_by_pid[pid]) for pid in remaining_ids]
        with ProcessPoolExecutor(max_workers=CONFIG["max_workers"]) as pool:
            pending_futs = {pool.submit(_stage_ab_worker, t): t[0].pid for t in tasks}
            done_cnt = len(champs_b)
            newly_done = 0
            log_step = max(1, len(ordered_ids) // 5)
            while pending_futs:
                done_futs, _ = wait(pending_futs.keys(), timeout=1.0, return_when=FIRST_COMPLETED)
                for fut in done_futs:
                    pid = pending_futs.pop(fut)
                    try:
                        _, ent_a, ent_b = fut.result()
                        champs_a[pid] = ent_a
                        champs_b[pid] = ent_b
                    except Exception as exc:
                        fallbacks += 1
                        logger.warning(f"Stage A+B worker failed on {pid}; falling back to Stage 0 raw champion: {exc}")
                        champs_a[pid] = dict(raw_champs[pid])
                        champs_b[pid] = dict(raw_champs[pid])
                    done_cnt += 1
                    newly_done += 1
                    if newly_done % ckpt_interval == 0 or not pending_futs:
                        _flush_ab_ckpt()
                    if done_cnt % log_step == 0 or not pending_futs:
                        tot_b = sum(v["length"] for v in champs_b.values())
                        logger.info(
                            f"  Stage A+B Progress [{done_cnt}/{len(ordered_ids)}] | "
                            f"Running total={tot_b:,} | Fallbacks={fallbacks} | "
                            f"Elapsed={time.perf_counter()-t0:.1f}s | PeakRSS={get_peak_rss_mb()}MB"
                        )
    else:
        logger.info("Stage A+B already 100% completed in checkpoint; skipping worker execution.")

    elapsed = time.perf_counter() - t0
    stats = {
        "elapsed_sec": round(elapsed, 2),
        "peak_rss_mb": get_peak_rss_mb(),
        "fallbacks": fallbacks,
        "resumed_puzzles": len(ordered_ids) - len(remaining_ids),
    }
    return champs_a, champs_b, stats


EXPERIMENT_HISTORY: List[Dict[str, Any]] = [
    {
        "stage": "Stage 0: Best-of-All Raw Merge",
        "total_instructions": sum(v["length"] for v in CHAMPS_STAGE0_RAW.values()),
        "ratio_to_lb": round(sum(v["length"] for v in CHAMPS_STAGE0_RAW.values()) / max(1, TOTAL_LB), 4),
        "longest_program": max(v["length"] for v in CHAMPS_STAGE0_RAW.values()),
    }
]

CHAMPS_STAGE_A, CHAMPS_STAGE_B, STAGE_AB_STATS = run_stages_ab_polish_and_cross_steiner(
    PUZZLES, ORDERED_IDS, CHAMPS_STAGE0_RAW, ALL_VALID_BY_PID
)
TELEMETRY["stages"]["stage_ab"] = STAGE_AB_STATS
TELEMETRY["stage_ab_fallbacks"] = STAGE_AB_STATS["fallbacks"]

ABLATION_METRICS.append(
    compute_stage_ablation(
        "Stage 0 -> Stage A (SSA + E-Graph + Window)",
        ORDERED_IDS,
        CHAMPS_STAGE0_RAW,
        CHAMPS_STAGE_A,
        STAGE_AB_STATS["elapsed_sec"],
        {"worker_fallbacks": STAGE_AB_STATS["fallbacks"]},
    )
)
ABLATION_METRICS.append(
    compute_stage_ablation(
        "Stage A -> Stage B (Cross-Submission Steiner)",
        ORDERED_IDS,
        CHAMPS_STAGE_A,
        CHAMPS_STAGE_B,
        STAGE_AB_STATS["elapsed_sec"],
        {"worker_fallbacks": STAGE_AB_STATS["fallbacks"]},
    )
)

for lbl_s, cmap in [
    ("Stage A: SSA + E-Graph + Window Polish", CHAMPS_STAGE_A),
    ("Stage B: Cross-Submission Steiner Fusion", CHAMPS_STAGE_B),
]:
    tot_s = sum(v["length"] for v in cmap.values())
    EXPERIMENT_HISTORY.append({
        "stage": lbl_s,
        "total_instructions": tot_s,
        "ratio_to_lb": round(tot_s / max(1, TOTAL_LB), 4),
        "longest_program": max(v["length"] for v in cmap.values()),
    })
    logger.info(f"{lbl_s} -> Total={tot_s:,} ({tot_s / max(1, TOTAL_LB):.4f}x LB)")
gc.collect()
```

::: {.output .stream .stdout}
    [08:59:37] INFO |   Stage A+B Progress [200/1000] | Running total=37,606 | Fallbacks=0 | Elapsed=196.3s | PeakRSS=298.0MB
    [09:02:41] INFO |   Stage A+B Progress [400/1000] | Running total=75,208 | Fallbacks=0 | Elapsed=380.1s | PeakRSS=306.4MB
    [09:05:38] INFO |   Stage A+B Progress [600/1000] | Running total=110,705 | Fallbacks=0 | Elapsed=557.4s | PeakRSS=312.3MB
    [09:08:48] INFO |   Stage A+B Progress [800/1000] | Running total=148,825 | Fallbacks=0 | Elapsed=747.1s | PeakRSS=320.7MB
    [09:11:42] INFO |   Stage A+B Progress [1000/1000] | Running total=184,144 | Fallbacks=0 | Elapsed=921.5s | PeakRSS=325.6MB
    [09:11:42] INFO | Stage A: SSA + E-Graph + Window Polish -> Total=184,155 (6.8464x LB)
    [09:11:42] INFO | Stage B: Cross-Submission Steiner Fusion -> Total=184,144 (6.8460x LB)
:::

::: {.output .execute_result execution_count="5"}
    0
:::
:::::

::: {#17fa53cc .cell .code execution_count="6" execution="{\"iopub.execute_input\":\"2026-11-28T09:11:43.338304Z\",\"iopub.status.busy\":\"2026-11-28T09:11:43.337909Z\",\"iopub.status.idle\":\"2026-11-28T09:11:43.343445Z\",\"shell.execute_reply\":\"2026-11-28T09:11:43.342537Z\"}" papermill="{\"duration\":1.2997e-2,\"end_time\":\"2026-11-28T09:11:43.345507+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T09:11:43.33251+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
CPP_SCRATCH = Path(tempfile.mkdtemp(prefix="santa2026_ens_cpp_"))
CPP_SOURCE = CPP_SCRATCH / "solver.cpp"
CPP_BINARY = CPP_SCRATCH / "solver"
```
:::

:::: {#cbf2db39 .cell .code execution_count="7" execution="{\"iopub.execute_input\":\"2026-11-28T09:11:43.357223Z\",\"iopub.status.busy\":\"2026-11-28T09:11:43.356618Z\",\"iopub.status.idle\":\"2026-11-28T09:11:43.374334Z\",\"shell.execute_reply\":\"2026-11-28T09:11:43.373121Z\"}" papermill="{\"duration\":2.6956e-2,\"end_time\":\"2026-11-28T09:11:43.376327+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T09:11:43.349371+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
%%writefile {CPP_SOURCE}
// Bounds- & Overflow-Safe Multi-Candidate Backward Quotient/Remainder Beam Search + GCD Super-Hubs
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
        for (Int target : targets) {
            if (target <= 0 || target > limit) continue;
            if (!defs.count(target)) {
                build_leaves(d, done);
                Search s(d, width, 1);
                s.run(target);
                bool ok = false;
                if (!s.solutions.empty()) {
                    const auto &sol = s.solutions[0];
                    auto defs_bak = defs;
                    auto args_bak = args;
                    auto order_bak = order;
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
};

int main(int argc, char **argv) {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    int mode = argc > 1 ? stoi(argv[1]) : 0;
    int width = argc > 2 ? stoi(argv[2]) : 3;
    int top_k = argc > 3 ? stoi(argv[3]) : 6;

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
    Writing /tmp/santa2026_ens_cpp_who1dtzx/solver.cpp
:::
::::

::::: {#00bedee6 .cell .code execution_count="8" execution="{\"iopub.execute_input\":\"2026-11-28T09:11:43.386Z\",\"iopub.status.busy\":\"2026-11-28T09:11:43.385664Z\",\"iopub.status.idle\":\"2026-11-28T10:23:18.498367Z\",\"shell.execute_reply\":\"2026-11-28T10:23:18.497272Z\"}" papermill="{\"duration\":4295.120997,\"end_time\":\"2026-11-28T10:23:18.501153+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T09:11:43.380156+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
def ensure_cpp_binary_built() -> Path:
    if not CPP_BINARY.is_file():
        subprocess.run(
            ["g++", "-std=c++17", "-O3", str(CPP_SOURCE), "-o", str(CPP_BINARY)],
            capture_output=True,
            text=True,
            check=True,
            timeout=120,
        )
    return CPP_BINARY


ensure_cpp_binary_built()


def _smooth_bits(x: int) -> int:
    if x <= 0:
        return 0
    orig = x.bit_length()
    for p in (2, 3, 5, 7, 11, 13):
        while x % p == 0:
            x //= p
    return orig - x.bit_length()


def run_cpp_batch(
    batch: Sequence[Puzzle],
    mode: int = 0,
    width: int = 10,
    top_k: int = 10,
    extra_seeds_map: Optional[Dict[str, Sequence[int]]] = None,
    target_order: str = "asc",
    timeout_sec: Optional[float] = None,
    stats: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    if not batch:
        return {}
    bin_path = ensure_cpp_binary_built()
    lines = []
    for p in batch:
        seeds = sorted(set(int(s) for s in extra_seeds_map.get(p.pid, ()))) if extra_seeds_map else []
        if target_order == "desc":
            t_ord = sorted(p.unique_targets, reverse=True)
        elif target_order == "gcd":
            t_ord = sorted(p.unique_targets, key=lambda t: (-_smooth_bits(t), t))
        else:
            t_ord = sorted(p.unique_targets)
        fields = [
            p.pid, p.limit, p.registers, len(p.starts), len(t_ord), len(seeds),
            *p.starts, *t_ord, *seeds,
        ]
        lines.append(" ".join(map(str, fields)))

    base_timeout = CONFIG["cpp_single_timeout_sec"] if len(batch) == 1 else CONFIG["cpp_batch_timeout_sec"]
    eff_timeout = base_timeout if timeout_sec is None else max(5.0, min(float(base_timeout), float(timeout_sec)))

    try:
        res = subprocess.run(
            [str(bin_path), str(mode), str(width), str(top_k)],
            input="\n".join(lines) + "\n",
            text=True,
            capture_output=True,
            check=True,
            timeout=eff_timeout,
        )
        out: Dict[str, Any] = {}
        for line in res.stdout.splitlines():
            if line.strip() and " " in line:
                pid, payload = line.split(" ", 1)
                try:
                    out[pid] = json.loads(payload)
                except json.JSONDecodeError:
                    out[pid] = {} if mode == 1 else []
        return out
    except subprocess.TimeoutExpired:
        if stats is not None:
            stats["timeouts"] = stats.get("timeouts", 0) + 1
        if len(batch) == 1:
            logger.warning(
                f"C++ timeout ({eff_timeout:.1f}s) on single puzzle {batch[0].pid} "
                f"(mode={mode}, order={target_order}); skipping."
            )
            return {batch[0].pid: ({} if mode == 1 else [])}
        logger.warning(
            f"C++ batch timeout ({eff_timeout:.1f}s) on {len(batch)} puzzles "
            f"(mode={mode}, order={target_order}); splitting into single-puzzle calls."
        )
        rec: Dict[str, Any] = {}
        for p in batch:
            rec.update(
                run_cpp_batch(
                    [p], mode, width, top_k, extra_seeds_map, target_order,
                    timeout_sec=min(float(CONFIG["cpp_single_timeout_sec"]), eff_timeout),
                    stats=stats,
                )
            )
        return rec
    except subprocess.CalledProcessError as exc:
        if len(batch) == 1:
            logger.warning(f"C++ error (rc={exc.returncode}) on puzzle {batch[0].pid}; skipping.")
            return {batch[0].pid: ({} if mode == 1 else [])}
        rec = {}
        for p in batch:
            rec.update(
                run_cpp_batch(
                    [p], mode, width, top_k, extra_seeds_map, target_order,
                    timeout_sec=min(float(CONFIG["cpp_single_timeout_sec"]), eff_timeout),
                    stats=stats,
                )
            )
        return rec


def mine_shared_scaffold(puzzle: Puzzle, program: Sequence[Sequence[Any]], max_seeds: int = 14) -> List[int]:
    sub_dags = extract_target_sub_dags_from_program(puzzle, program)
    starts_set = set(puzzle.starts)
    unmet_set = puzzle.unmet_targets
    freq: Counter = Counter()
    for _, ops in sub_dags.items():
        seen_t = set()
        for val, _, _, _ in ops:
            if val > 1 and val not in starts_set and val not in unmet_set and val not in seen_t:
                freq[val] += 1
                seen_t.add(val)
    seeds = [val for val, cnt in freq.most_common(max_seeds * 2) if cnt >= 2][:max_seeds]
    if len(seeds) < max_seeds:
        unmet_sorted = sorted(puzzle.unmet_targets)
        extra: Counter = Counter()
        for i in range(len(unmet_sorted)):
            for j in range(i + 1, min(len(unmet_sorted), i + 8)):
                diff = abs(unmet_sorted[j] - unmet_sorted[i])
                if 2 <= diff <= puzzle.limit and diff not in starts_set and diff not in unmet_set:
                    extra[diff] += 1
                g = math.gcd(unmet_sorted[i], unmet_sorted[j])
                if 2 <= g <= puzzle.limit and g not in starts_set and g not in unmet_set:
                    extra[g] += 1
        for v, _ in extra.most_common(max_seeds):
            if v not in seeds:
                seeds.append(v)
                if len(seeds) >= max_seeds:
                    break
    return seeds[:max_seeds]


def rank_stage_c_candidates(
    puzzles: Dict[str, Puzzle],
    ordered_ids: Sequence[str],
    champions: Dict[str, Dict[str, Any]],
    raw_champs: Dict[str, Dict[str, Any]],
    top_n: int,
) -> List[Tuple[str, float, Dict[str, Any]]]:
    """Composite Stage C priority: excess steps + private-cone size + inefficiency density + prior A/B gain."""
    w = CONFIG["stage_c_rank_weights"]
    scored: List[Tuple[str, float, Dict[str, Any]]] = []
    for pid in ordered_ids:
        p = puzzles[pid]
        cur_len = champions[pid]["length"]
        excess = max(0, cur_len - p.lower_bound)
        if excess == 0:
            continue
        au = dag_ownership_autopsy(p, champions[pid]["program"])
        priv_ge3 = au["private_ge3_steps"]
        ipt = cur_len / max(1, p.lower_bound)
        prior_gain = max(0, raw_champs[pid]["length"] - cur_len)
        score = (
            w["excess"] * excess
            + w["private_ge3"] * priv_ge3
            + w["instr_per_target"] * max(0.0, ipt - 1.0)
            + w["prior_gain"] * math.log1p(prior_gain)
        )
        scored.append((
            pid,
            round(score, 3),
            {
                "excess": excess,
                "private_ge3": priv_ge3,
                "ipt": round(ipt, 3),
                "prior_gain": prior_gain,
            },
        ))
    scored.sort(key=lambda item: (-item[1], -item[2]["excess"], item[0]))
    return scored[:top_n]


def _stage_c_fuse_worker(
    task: Tuple[Puzzle, Dict[str, Any], List[Tuple[str, List[List[Any]]]], Dict[str, Any], int],
) -> Tuple[str, Dict[str, Any], List[int]]:
    p, cur_best, file_progs, cpp_cand_map, rnd = task
    vm = CalculatorVM(p.registers, p.limit)
    best_prog = cur_best["program"]
    best_mode = cur_best["mode"]

    cand_pool: Dict[int, List[List[Tuple[int, str, int, int]]]] = defaultdict(list)
    seen_sigs: Dict[int, Set[FrozenSet[Tuple[int, str, int, int]]]] = defaultdict(set)

    def add_prog(prog: Optional[Sequence[Sequence[Any]]]) -> None:
        if prog is None:
            return
        for t, ops in extract_target_sub_dags_from_program(p, prog).items():
            sig = frozenset(ops)
            if sig not in seen_sigs[t]:
                seen_sigs[t].add(sig)
                cand_pool[t].append(ops)

    add_prog(best_prog)
    for _, fprog in file_progs:
        add_prog(fprog)

    if isinstance(cpp_cand_map, dict):
        for t_str, clist in cpp_cand_map.items():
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
                    (int(it[0]), str(it[1]), int(it[2]), int(it[3]))
                    for it in ops_raw
                    if isinstance(it, (list, tuple)) and len(it) == 4
                ]
                sig = frozenset(ops)
                if ops and sig not in seen_sigs[t]:
                    seen_sigs[t].add(sig)
                    cand_pool[t].append(ops)

    joint_prog = joint_steiner_select(
        p, cand_pool, n_restarts=CONFIG["joint_restarts"], seed=CONFIG["seed"] + rnd, enable_2opt=True
    )
    cleaned_joint = polish_and_validate(p, joint_prog, vm)
    if cleaned_joint is not None and len(cleaned_joint) < len(best_prog):
        best_prog = cleaned_joint
        best_mode = f"ensemble_cpp_steiner(r={rnd})"

    mined = mine_shared_scaffold(p, best_prog, max_seeds=CONFIG["max_scaffold_seeds"])
    return p.pid, {"length": len(best_prog), "mode": best_mode, "program": best_prog}, mined


def run_stage_c_targeted_cpp_push(
    puzzles: Dict[str, Puzzle],
    ordered_ids: List[str],
    base_champions: Dict[str, Dict[str, Any]],
    raw_champs: Dict[str, Dict[str, Any]],
    all_valid_by_pid: Dict[str, List[Tuple[str, List[List[Any]]]]],
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    champions = {pid: dict(entry) for pid, entry in base_champions.items()}
    if not CONFIG["enable_cpp_targeted_push"]:
        return champions, {"elapsed_sec": 0.0, "peak_rss_mb": get_peak_rss_mb(), "timeouts": 0, "fallbacks": 0, "puzzles_searched": 0}

    t0 = time.perf_counter()
    ckpt_name = "stage_c_ckpt.json"
    budget = CONFIG["stage_c_time_budget_sec"]
    top_n = min(CONFIG["cpp_push_top_n"], len(ordered_ids))
    cpp_stats: Dict[str, int] = {"timeouts": 0}
    fallbacks = 0
    completed_pids: Set[str] = set()

    ckpt = load_checkpoint(ckpt_name, DATASET_SHA256, CONFIG["puzzle_limit"])
    if ckpt is not None:
        ckpt_champs = ckpt.get("champions", {})
        for pid, ent in ckpt_champs.items():
            if pid in champions and ent["length"] < champions[pid]["length"]:
                champions[pid] = ent
        completed_pids = set(ckpt.get("completed_pids", []))
        cpp_stats["timeouts"] = int(ckpt.get("timeouts", 0))
        fallbacks = int(ckpt.get("fallbacks", 0))
        logger.info(
            f"Resumed Stage C from checkpoint: {len(completed_pids)} puzzles already searched | "
            f"Current sum={sum(v['length'] for v in champions.values()):,}"
        )

    ranked_scored = rank_stage_c_candidates(puzzles, ordered_ids, champions, raw_champs, top_n)
    ranked_ids = [pid for pid, _, _ in ranked_scored if pid not in completed_pids]

    if ranked_scored:
        top5_preview = ", ".join(
            f"{pid}(sc={sc},ex={meta['excess']},p3={meta['private_ge3']})"
            for pid, sc, meta in ranked_scored[:5]
        )
        logger.info(f"Stage C Top-5 Composite Targets: {top5_preview}")

    width = CONFIG["cpp_push_beam_width"]
    top_k = CONFIG["cpp_push_top_k"]
    rounds = CONFIG["cpp_push_mining_rounds"]
    chunk_size = CONFIG["cpp_batch_size"]

    logger.info(
        f"Stage C: Targeted C++ Scaffold-Seeded Push on {len(ranked_ids)} remaining / {len(ranked_scored)} ranked puzzles "
        f"(w={width}, top_k={top_k}, rounds={rounds}, budget={budget}s, "
        f"batch_timeout={CONFIG['cpp_batch_timeout_sec']}s)..."
    )

    def _flush_stage_c_ckpt() -> None:
        save_checkpoint(
            ckpt_name,
            {
                "solver_version": SOLVER_VERSION,
                "dataset_sha256": DATASET_SHA256,
                "puzzle_limit": CONFIG["puzzle_limit"],
                "completed_pids": sorted(completed_pids),
                "timeouts": cpp_stats["timeouts"],
                "fallbacks": fallbacks,
                "champions": champions,
            },
        )

    done_cnt = len(completed_pids)
    total_target = len(ranked_scored)
    with ProcessPoolExecutor(max_workers=CONFIG["max_workers"]) as pool:
        for c_start in range(0, len(ranked_ids), chunk_size):
            elapsed_now = time.perf_counter() - t0
            if budget is not None and elapsed_now >= budget:
                logger.warning(f"Stage C time budget ({budget}s) reached; stopping early.")
                break

            chunk_pids = ranked_ids[c_start : c_start + chunk_size]
            chunk_puzzles = [puzzles[pid] for pid in chunk_pids]
            seeds_map = {
                pid: mine_shared_scaffold(puzzles[pid], champions[pid]["program"], CONFIG["max_scaffold_seeds"])
                for pid in chunk_pids
            }

            budget_exhausted = False
            for rnd in range(1, rounds + 1):
                remaining_budget = (budget - (time.perf_counter() - t0)) if budget is not None else None
                if remaining_budget is not None and remaining_budget <= 5.0:
                    budget_exhausted = True
                    break

                order_mode = ("asc", "desc", "gcd")[(rnd - 1) % 3]
                full_out = run_cpp_batch(
                    chunk_puzzles, mode=0, width=width, top_k=1,
                    extra_seeds_map=seeds_map, target_order=order_mode,
                    timeout_sec=remaining_budget, stats=cpp_stats,
                )
                for pid in chunk_pids:
                    cleaned_f = polish_and_validate(puzzles[pid], full_out.get(pid))
                    if cleaned_f is not None and len(cleaned_f) < champions[pid]["length"]:
                        champions[pid] = {
                            "length": len(cleaned_f),
                            "mode": f"cpp_push_full({order_mode},r={rnd})",
                            "program": cleaned_f,
                        }

                remaining_budget = (budget - (time.perf_counter() - t0)) if budget is not None else None
                if remaining_budget is not None and remaining_budget <= 5.0:
                    budget_exhausted = True
                    break

                cand_out = run_cpp_batch(
                    chunk_puzzles, mode=1, width=width, top_k=top_k,
                    extra_seeds_map=seeds_map, target_order=order_mode,
                    timeout_sec=remaining_budget, stats=cpp_stats,
                )
                tasks = [
                    (puzzles[pid], champions[pid], all_valid_by_pid[pid], cand_out.get(pid, {}), rnd)
                    for pid in chunk_pids
                ]
                futs = {pool.submit(_stage_c_fuse_worker, t): t[0].pid for t in tasks}
                while futs:
                    dfuts, _ = wait(futs.keys(), timeout=1.0, return_when=FIRST_COMPLETED)
                    for fut in dfuts:
                        pid = futs.pop(fut)
                        try:
                            _, updated_ent, new_seeds = fut.result()
                            if updated_ent["length"] < champions[pid]["length"]:
                                champions[pid] = updated_ent
                            if new_seeds:
                                seeds_map[pid] = new_seeds
                        except Exception as exc:
                            fallbacks += 1
                            logger.warning(f"Stage C fuse worker failed on {pid} (r={rnd}); keeping current champion: {exc}")

            if not budget_exhausted:
                completed_pids.update(chunk_pids)
            _flush_stage_c_ckpt()

            done_cnt = len(completed_pids)
            tot_c = sum(v["length"] for v in champions.values())
            logger.info(
                f"  Stage C Batch Saved [{done_cnt}/{total_target}] | "
                f"Running sum={tot_c:,} | Timeouts={cpp_stats['timeouts']} | "
                f"Fallbacks={fallbacks} | Elapsed={time.perf_counter()-t0:.1f}s | PeakRSS={get_peak_rss_mb()}MB"
            )
            if budget_exhausted:
                logger.warning("Stage C budget exhausted mid-batch; progress saved to checkpoint.")
                break

    stats = {
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "peak_rss_mb": get_peak_rss_mb(),
        "timeouts": cpp_stats["timeouts"],
        "fallbacks": fallbacks,
        "puzzles_searched": len(completed_pids),
        "puzzles_ranked": len(ranked_scored),
    }
    return champions, stats


CHAMPS_FINAL, STAGE_C_STATS = run_stage_c_targeted_cpp_push(
    PUZZLES, ORDERED_IDS, CHAMPS_STAGE_B, CHAMPS_STAGE0_RAW, ALL_VALID_BY_PID
)

for pid in ORDERED_IDS:
    p = PUZZLES[pid]
    vm = CalculatorVM(p.registers, p.limit)
    for stage_map in (CHAMPS_STAGE0_RAW, CHAMPS_STAGE_A, CHAMPS_STAGE_B):
        cand = stage_map[pid]["program"]
        if len(cand) < CHAMPS_FINAL[pid]["length"] and vm.validate_program(p.starts, p.targets, cand)[0]:
            CHAMPS_FINAL[pid] = dict(stage_map[pid])

TELEMETRY["stages"]["stage_c"] = STAGE_C_STATS
TELEMETRY["cpp_timeouts"] = STAGE_C_STATS["timeouts"]
TELEMETRY["stage_c_fallbacks"] = STAGE_C_STATS["fallbacks"]

ABLATION_METRICS.append(
    compute_stage_ablation(
        "Stage B -> Stage C (Targeted C++ Push)",
        ORDERED_IDS,
        CHAMPS_STAGE_B,
        CHAMPS_FINAL,
        STAGE_C_STATS["elapsed_sec"],
        {
            "puzzles_searched": STAGE_C_STATS["puzzles_searched"],
            "cpp_timeouts": STAGE_C_STATS["timeouts"],
            "worker_fallbacks": STAGE_C_STATS["fallbacks"],
        },
    )
)

tot_final = sum(v["length"] for v in CHAMPS_FINAL.values())
EXPERIMENT_HISTORY.append({
    "stage": "Stage C: Targeted C++ Scaffold Push + Monotonic Guard",
    "total_instructions": tot_final,
    "ratio_to_lb": round(tot_final / max(1, TOTAL_LB), 4),
    "longest_program": max(v["length"] for v in CHAMPS_FINAL.values()),
})
gc.collect()
```

::: {.output .stream .stdout}
    [09:11:50] INFO | Stage C Top-5 Composite Targets: scored_0218(sc=560.0,ex=338,p3=127), scored_0051(sc=556.625,ex=335,p3=128), scored_0069(sc=550.75,ex=334,p3=122), scored_0638(sc=550.258,ex=321,p3=140), scored_0129(sc=549.75,ex=324,p3=139)
    [09:11:50] INFO | Stage C: Targeted C++ Scaffold-Seeded Push on 300 remaining / 300 ranked puzzles (w=10, top_k=10, rounds=3, budget=5400s, batch_timeout=180s)...
    [09:14:12] INFO |   Stage C Batch Saved [8/300] | Running sum=184,121 | Timeouts=0 | Fallbacks=0 | Elapsed=142.8s | PeakRSS=325.6MB
    [09:16:25] INFO |   Stage C Batch Saved [16/300] | Running sum=184,121 | Timeouts=0 | Fallbacks=0 | Elapsed=276.4s | PeakRSS=325.6MB
    [09:18:30] INFO |   Stage C Batch Saved [24/300] | Running sum=184,087 | Timeouts=0 | Fallbacks=0 | Elapsed=401.4s | PeakRSS=325.6MB
    [09:20:35] INFO |   Stage C Batch Saved [32/300] | Running sum=184,068 | Timeouts=0 | Fallbacks=0 | Elapsed=526.0s | PeakRSS=325.6MB
    [09:22:34] INFO |   Stage C Batch Saved [40/300] | Running sum=184,034 | Timeouts=0 | Fallbacks=0 | Elapsed=645.2s | PeakRSS=325.6MB
    [09:24:47] INFO |   Stage C Batch Saved [48/300] | Running sum=184,000 | Timeouts=0 | Fallbacks=0 | Elapsed=778.3s | PeakRSS=325.6MB
    [09:26:35] INFO |   Stage C Batch Saved [56/300] | Running sum=183,986 | Timeouts=0 | Fallbacks=0 | Elapsed=886.2s | PeakRSS=325.6MB
    [09:28:44] INFO |   Stage C Batch Saved [64/300] | Running sum=183,959 | Timeouts=0 | Fallbacks=0 | Elapsed=1014.9s | PeakRSS=325.6MB
    [09:30:45] INFO |   Stage C Batch Saved [72/300] | Running sum=183,957 | Timeouts=0 | Fallbacks=0 | Elapsed=1135.9s | PeakRSS=325.6MB
    [09:32:47] INFO |   Stage C Batch Saved [80/300] | Running sum=183,947 | Timeouts=0 | Fallbacks=0 | Elapsed=1258.3s | PeakRSS=325.6MB
    [09:34:59] INFO |   Stage C Batch Saved [88/300] | Running sum=183,945 | Timeouts=0 | Fallbacks=0 | Elapsed=1389.6s | PeakRSS=325.6MB
    [09:37:02] INFO |   Stage C Batch Saved [96/300] | Running sum=183,936 | Timeouts=0 | Fallbacks=0 | Elapsed=1512.8s | PeakRSS=325.6MB
    [09:39:03] INFO |   Stage C Batch Saved [104/300] | Running sum=183,920 | Timeouts=0 | Fallbacks=0 | Elapsed=1633.9s | PeakRSS=325.6MB
    [09:41:01] INFO |   Stage C Batch Saved [112/300] | Running sum=183,914 | Timeouts=0 | Fallbacks=0 | Elapsed=1752.2s | PeakRSS=325.6MB
    [09:43:02] INFO |   Stage C Batch Saved [120/300] | Running sum=183,902 | Timeouts=0 | Fallbacks=0 | Elapsed=1872.7s | PeakRSS=325.6MB
    [09:44:48] INFO |   Stage C Batch Saved [128/300] | Running sum=183,889 | Timeouts=0 | Fallbacks=0 | Elapsed=1978.4s | PeakRSS=325.6MB
    [09:46:39] INFO |   Stage C Batch Saved [136/300] | Running sum=183,885 | Timeouts=0 | Fallbacks=0 | Elapsed=2089.4s | PeakRSS=325.6MB
    [09:48:29] INFO |   Stage C Batch Saved [144/300] | Running sum=183,874 | Timeouts=0 | Fallbacks=0 | Elapsed=2199.7s | PeakRSS=325.6MB
    [09:50:22] INFO |   Stage C Batch Saved [152/300] | Running sum=183,867 | Timeouts=0 | Fallbacks=0 | Elapsed=2313.1s | PeakRSS=325.6MB
    [09:52:13] INFO |   Stage C Batch Saved [160/300] | Running sum=183,854 | Timeouts=0 | Fallbacks=0 | Elapsed=2423.5s | PeakRSS=325.6MB
    [09:54:06] INFO |   Stage C Batch Saved [168/300] | Running sum=183,854 | Timeouts=0 | Fallbacks=0 | Elapsed=2536.8s | PeakRSS=325.6MB
    [09:55:54] INFO |   Stage C Batch Saved [176/300] | Running sum=183,847 | Timeouts=0 | Fallbacks=0 | Elapsed=2645.2s | PeakRSS=325.6MB
    [09:58:02] INFO |   Stage C Batch Saved [184/300] | Running sum=183,842 | Timeouts=0 | Fallbacks=0 | Elapsed=2772.7s | PeakRSS=325.6MB
    [09:59:53] INFO |   Stage C Batch Saved [192/300] | Running sum=183,835 | Timeouts=0 | Fallbacks=0 | Elapsed=2884.1s | PeakRSS=325.6MB
    [10:01:36] INFO |   Stage C Batch Saved [200/300] | Running sum=183,835 | Timeouts=0 | Fallbacks=0 | Elapsed=2987.0s | PeakRSS=325.6MB
    [10:03:27] INFO |   Stage C Batch Saved [208/300] | Running sum=183,835 | Timeouts=0 | Fallbacks=0 | Elapsed=3097.4s | PeakRSS=325.6MB
    [10:05:20] INFO |   Stage C Batch Saved [216/300] | Running sum=183,826 | Timeouts=0 | Fallbacks=0 | Elapsed=3211.2s | PeakRSS=325.6MB
    [10:07:15] INFO |   Stage C Batch Saved [224/300] | Running sum=183,826 | Timeouts=0 | Fallbacks=0 | Elapsed=3325.6s | PeakRSS=325.6MB
    [10:09:11] INFO |   Stage C Batch Saved [232/300] | Running sum=183,821 | Timeouts=0 | Fallbacks=0 | Elapsed=3442.1s | PeakRSS=325.6MB
    [10:10:56] INFO |   Stage C Batch Saved [240/300] | Running sum=183,811 | Timeouts=0 | Fallbacks=0 | Elapsed=3547.1s | PeakRSS=325.6MB
    [10:12:42] INFO |   Stage C Batch Saved [248/300] | Running sum=183,803 | Timeouts=0 | Fallbacks=0 | Elapsed=3652.8s | PeakRSS=325.6MB
    [10:14:30] INFO |   Stage C Batch Saved [256/300] | Running sum=183,803 | Timeouts=0 | Fallbacks=0 | Elapsed=3760.7s | PeakRSS=325.6MB
    [10:16:06] INFO |   Stage C Batch Saved [264/300] | Running sum=183,795 | Timeouts=0 | Fallbacks=0 | Elapsed=3856.9s | PeakRSS=325.6MB
    [10:17:48] INFO |   Stage C Batch Saved [272/300] | Running sum=183,782 | Timeouts=0 | Fallbacks=0 | Elapsed=3959.1s | PeakRSS=325.6MB
    [10:19:30] INFO |   Stage C Batch Saved [280/300] | Running sum=183,767 | Timeouts=0 | Fallbacks=0 | Elapsed=4060.8s | PeakRSS=325.6MB
    [10:20:55] INFO |   Stage C Batch Saved [288/300] | Running sum=183,767 | Timeouts=0 | Fallbacks=0 | Elapsed=4145.4s | PeakRSS=325.6MB
    [10:22:26] INFO |   Stage C Batch Saved [296/300] | Running sum=183,759 | Timeouts=0 | Fallbacks=0 | Elapsed=4237.1s | PeakRSS=325.6MB
    [10:23:18] INFO |   Stage C Batch Saved [300/300] | Running sum=183,744 | Timeouts=0 | Fallbacks=0 | Elapsed=4288.5s | PeakRSS=325.6MB
:::

::: {.output .execute_result execution_count="8"}
    1105
:::
:::::

:::: {#611be021 .cell .code execution_count="9" execution="{\"iopub.execute_input\":\"2026-11-28T10:23:18.514443Z\",\"iopub.status.busy\":\"2026-11-28T10:23:18.514093Z\",\"iopub.status.idle\":\"2026-11-28T10:23:20.273246Z\",\"shell.execute_reply\":\"2026-11-28T10:23:20.271681Z\"}" papermill="{\"duration\":1.768631,\"end_time\":\"2026-11-28T10:23:20.275306+00:00\",\"exception\":false,\"start_time\":\"2026-11-28T10:23:18.506675+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
def export_and_audit_final(
    puzzles: Dict[str, Puzzle],
    ordered_ids: List[str],
    champions: Dict[str, Dict[str, Any]],
    out_csv: Path,
    triage_csv: Path,
) -> Dict[str, Any]:
    t0_audit = time.perf_counter()
    triage_rows: List[Dict[str, Any]] = []
    for pid in ordered_ids:
        p = puzzles[pid]
        steps = champions[pid]["length"]
        nt = max(p.lower_bound, 1)
        raw_bits = sum(math.log2(t) for t in p.unmet_targets if t > 1)
        bpi = raw_bits / max(steps, 1)
        au = dag_ownership_autopsy(p, champions[pid]["program"])
        triage_rows.append({
            "rank": 0,
            "id": pid,
            "steps": steps,
            "lower_bound": p.lower_bound,
            "excess_steps": steps - p.lower_bound,
            "instr_per_target": round(steps / nt, 3),
            "bits_per_instr": round(bpi, 3),
            "backbone_pct": au["backbone_pct"],
            "private_steps": au["private_steps"],
            "private_ge3_steps": au["private_ge3_steps"],
            "peak_live_regs": au["peak_live_regs"],
            "depth": au["max_depth"],
            "strahler": au["max_strahler"],
            "winning_mode": champions[pid]["mode"],
        })
    triage_rows.sort(key=lambda r: (-r["excess_steps"], -r["private_ge3_steps"], r["id"]))
    for idx, r in enumerate(triage_rows, 1):
        r["rank"] = idx

    tmp_triage = triage_csv.with_suffix(".csv.tmp")
    with tmp_triage.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(triage_rows[0].keys()))
        w.writeheader()
        w.writerows(triage_rows)
    os.replace(tmp_triage, triage_csv)

    tmp_csv = out_csv.with_suffix(".csv.tmp")
    with tmp_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "program"])
        for pid in ordered_ids:
            w.writerow([pid, json.dumps(champions[pid]["program"], separators=(",", ":"))])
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
            assert ok_f, f"{pid} forward replay failed: {msg_f}"
            ok_r, msg_r = vm.validate_program(puzzles[pid].starts, list(reversed(puzzles[pid].targets)), prog, check_bytes=True)
            assert ok_r, f"{pid} reverse replay failed: {msg_r}"
            assert len(prog) <= CHAMPS_STAGE0_RAW[pid]["length"], f"{pid} regressed vs best raw submission!"
            audited_counts[pid] = len(prog)

    assert set(audited_counts.keys()) == set(ordered_ids)
    mode_counts = Counter(champions[pid]["mode"] for pid in ordered_ids)

    complete_totals = [
        st["total_instructions"] for st in CSV_ANALYSIS_BUNDLE["files"] if st["total_instructions"] is not None
    ]
    best_single = min(complete_totals) if complete_totals else None
    final_total = sum(audited_counts.values())
    is_full_run = (len(ordered_ids) == CONFIG["expected_full_puzzle_count"])
    baseline = CONFIG["champion_baseline_instructions"]

    TELEMETRY["stages"]["final_audit"] = {
        "elapsed_sec": round(time.perf_counter() - t0_audit, 2),
        "peak_rss_mb": get_peak_rss_mb(),
    }
    TELEMETRY["total_wall_sec"] = round(time.perf_counter() - PIPELINE_START_TIME, 2)
    TELEMETRY["final_peak_rss_mb"] = get_peak_rss_mb()

    return {
        "solver_version": SOLVER_VERSION,
        "dataset_sha256": DATASET_SHA256,
        "puzzle_limit": CONFIG["puzzle_limit"],
        "is_full_run": is_full_run,
        "submission_path": str(out_csv),
        "triage_csv_path": str(triage_csv),
        "file_size_mb": round(out_csv.stat().st_size / (1024 * 1024), 4),
        "verified_puzzles": len(audited_counts),
        "best_single_file_instructions": best_single,
        "stage0_raw_merge_instructions": EXPERIMENT_HISTORY[0]["total_instructions"],
        "final_total_instructions": final_total,
        "net_savings_vs_best_single_file": (best_single - final_total) if best_single is not None else None,
        "champion_baseline_instructions": baseline if is_full_run else None,
        "delta_vs_champion_baseline": (final_total - baseline) if is_full_run else None,
        "beats_champion_baseline": (final_total < baseline) if is_full_run else None,
        "total_private_cone_steps": sum(r["private_steps"] for r in triage_rows),
        "max_program_length": max(audited_counts.values()),
        "min_program_length": min(audited_counts.values()),
        "mode_breakdown": dict(mode_counts),
        "monotonic_champion_preservation_verified": True,
    }


FINAL_AUDIT = export_and_audit_final(PUZZLES, ORDERED_IDS, CHAMPS_FINAL, SUBMISSION_PATH, TRIAGE_CSV_PATH)
atomic_write_json(
    CSV_ANALYSIS_PATH,
    {
        "csv_analysis": CSV_ANALYSIS_BUNDLE,
        "experiments": EXPERIMENT_HISTORY,
        "ablation_metrics": ABLATION_METRICS,
        "telemetry": TELEMETRY,
        "final_audit": FINAL_AUDIT,
    },
    indent=2,
)

print("\n" + "=" * 88)
print("ENSEMBLE PROGRESSION SUMMARY")
print("=" * 88)
print(f"{'Stage':<54} | {'Instructions':>12} | {'Ratio LB':>8} | {'Max Len':>7}")
print("-" * 88)
for row in EXPERIMENT_HISTORY:
    print(
        f"{row['stage']:<54} | {row['total_instructions']:>12,} | "
        f"{row['ratio_to_lb']:>7.4f}x | {row['longest_program']:>7}"
    )
print("=" * 88)

print("\n" + "=" * 96)
print("STAGE A/B/C ABLATION & TELEMETRY SUMMARY")
print("=" * 96)
print(
    f"{'Transition':<44} | {'Saved':>8} | {'Impr':>5} | {'AvgGain':>7} | {'Time(s)':>8} | {'RSS(MB)':>7}"
)
print("-" * 96)
for ab in ABLATION_METRICS:
    print(
        f"{ab['stage']:<44} | {ab['instructions_saved']:>8,} | {ab['puzzles_improved']:>5} | "
        f"{ab['avg_saving_per_improved']:>7.2f} | {ab['elapsed_sec']:>8.1f} | {ab['peak_rss_mb']:>7.1f}"
    )
print("=" * 96)
print(
    f"Total Wall Time: {TELEMETRY['total_wall_sec']:.1f}s | Peak RSS: {TELEMETRY['final_peak_rss_mb']:.1f}MB | "
    f"C++ Timeouts: {TELEMETRY['cpp_timeouts']} | Fallbacks (AB/C): "
    f"{TELEMETRY['stage_ab_fallbacks']}/{TELEMETRY['stage_c_fallbacks']}"
)
if FINAL_AUDIT["is_full_run"]:
    verdict = "NEW CHAMPION" if FINAL_AUDIT["beats_champion_baseline"] else "DID NOT BEAT BASELINE"
    print(
        f"Baseline Comparison ({FINAL_AUDIT['champion_baseline_instructions']:,}): "
        f"{FINAL_AUDIT['final_total_instructions']:,} "
        f"(delta={FINAL_AUDIT['delta_vs_champion_baseline']:+,}) -> {verdict}"
    )

print("\nFINAL AUDIT REPORT")
print(json.dumps(FINAL_AUDIT, indent=2))
print("\nWinning Source / Mode Breakdown:")
for mname, cnt in sorted(FINAL_AUDIT["mode_breakdown"].items(), key=lambda kv: kv[1], reverse=True):
    print(f"  {mname:<38} : {cnt:>4} puzzles")
```

::: {.output .stream .stdout}

    ========================================================================================
    ENSEMBLE PROGRESSION SUMMARY
    ========================================================================================
    Stage                                                  | Instructions | Ratio LB | Max Len
    ----------------------------------------------------------------------------------------
    Stage 0: Best-of-All Raw Merge                         |      184,155 |  6.8464x |     375
    Stage A: SSA + E-Graph + Window Polish                 |      184,155 |  6.8464x |     375
    Stage B: Cross-Submission Steiner Fusion               |      184,144 |  6.8460x |     375
    Stage C: Targeted C++ Scaffold Push + Monotonic Guard  |      183,744 |  6.8311x |     373
    ========================================================================================

    ================================================================================================
    STAGE A/B/C ABLATION & TELEMETRY SUMMARY
    ================================================================================================
    Transition                                   |    Saved |  Impr | AvgGain |  Time(s) | RSS(MB)
    ------------------------------------------------------------------------------------------------
    Stage 0 -> Stage A (SSA + E-Graph + Window)  |        0 |     0 |    0.00 |    921.6 |   325.6
    Stage A -> Stage B (Cross-Submission Steiner) |       11 |     6 |    1.83 |    921.6 |   325.6
    Stage B -> Stage C (Targeted C++ Push)       |      400 |    73 |    5.48 |   4288.5 |   325.6
    ================================================================================================
    Total Wall Time: 5229.6s | Peak RSS: 325.6MB | C++ Timeouts: 0 | Fallbacks (AB/C): 0/0
    Baseline Comparison (244,120): 183,744 (delta=-60,376) -> NEW CHAMPION

    FINAL AUDIT REPORT
    {
      "solver_version": "ensemble-analyzer-v1.2.0",
      "dataset_sha256": "b0c70d849eca078a0e1cf9a4f7b47fd40b7435663f6f84de6725f84724500428",
      "puzzle_limit": null,
      "is_full_run": true,
      "submission_path": "/kaggle/working/submission.csv",
      "triage_csv_path": "/kaggle/working/triage_priorities.csv",
      "file_size_mb": 2.8451,
      "verified_puzzles": 1000,
      "best_single_file_instructions": 185440,
      "stage0_raw_merge_instructions": 184155,
      "final_total_instructions": 183744,
      "net_savings_vs_best_single_file": 1696,
      "champion_baseline_instructions": 244120,
      "delta_vs_champion_baseline": -60376,
      "beats_champion_baseline": true,
      "total_private_cone_steps": 60532,
      "max_program_length": 373,
      "min_program_length": 2,
      "mode_breakdown": {
        "ensemble_raw(submission (2).csv)": 678,
        "ensemble_raw(submission.csv)": 211,
        "cpp_push_full(gcd,r=3)": 28,
        "ensemble_raw(submission (3).csv)": 23,
        "ensemble_cpp_steiner(r=3)": 3,
        "cpp_push_full(asc,r=1)": 14,
        "cross_sub_steiner": 6,
        "ensemble_cpp_steiner(r=2)": 25,
        "ensemble_raw(submission (1).csv)": 9,
        "cpp_push_full(desc,r=2)": 2,
        "ensemble_cpp_steiner(r=1)": 1
      },
      "monotonic_champion_preservation_verified": true
    }

    Winning Source / Mode Breakdown:
      ensemble_raw(submission (2).csv)       :  678 puzzles
      ensemble_raw(submission.csv)           :  211 puzzles
      cpp_push_full(gcd,r=3)                 :   28 puzzles
      ensemble_cpp_steiner(r=2)              :   25 puzzles
      ensemble_raw(submission (3).csv)       :   23 puzzles
      cpp_push_full(asc,r=1)                 :   14 puzzles
      ensemble_raw(submission (1).csv)       :    9 puzzles
      cross_sub_steiner                      :    6 puzzles
      ensemble_cpp_steiner(r=3)              :    3 puzzles
      cpp_push_full(desc,r=2)                :    2 puzzles
      ensemble_cpp_steiner(r=1)              :    1 puzzles
:::
::::
