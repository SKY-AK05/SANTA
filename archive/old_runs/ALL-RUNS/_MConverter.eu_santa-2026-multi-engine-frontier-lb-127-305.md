---
jupyter:
  kaggle:
    accelerator: none
    dataSources:
    - sourceId: 177055
      sourceType: competition
    - sourceId: 22951419
      sourceType: datasetVersion
    isGpuEnabled: false
    isInternetEnabled: false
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
    duration: 12.738756
    end_time: "2026-11-27T15:38:01.347569+00:00"
    environment_variables: {}
    input_path: \_\_notebook\_\_.ipynb
    output_path: \_\_notebook\_\_.ipynb
    parameters: {}
    start_time: "2026-11-27T15:37:48.608813+00:00"
    version: 2.7.0
---

::: {#8e49df0c .cell .markdown papermill="{\"duration\":2.909e-3,\"end_time\":\"2026-11-27T15:37:51.762764+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:37:51.759855+00:00\",\"status\":\"completed\"}" tags="[]"}
# 🎅 Santa 2026: SOTA Multi-Engine Frontier & Exact Referee (127,305 Steps)

### Verified SOTA Portfolio (127,305 Instructions) • Independent Referee • 48-Register Pressure & DAG Tax Profiler

[![Kaggle Competition](https://img.shields.io/badge/Kaggle-Competition-20beff.svg?logo=kaggle)](https://www.kaggle.com/competitions/santa-2026)
[![Verified Score](https://img.shields.io/badge/Verified%20Score-127%2C305-brightgreen.svg)]()
[![Referee](https://img.shields.io/badge/Referee-100%25%20Replayed-blue.svg)]()
[![Hardware Limit](https://img.shields.io/badge/Registers-48%20Certified-purple.svg)]()
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-orange.svg)](https://opensource.org/licenses/Apache-2.0)

------------------------------------------------------------------------

## 📌 Executive Summary

In **Santa 2026: The Elf Calculator**, the goal is to synthesize minimum-length 4-register instruction sequences (`[op, i, j, d]`) across **1,000 arithmetic puzzles** under a strict ceiling (`value_limit`) and an exact **48-register** hardware budget.

This notebook runs a complete end-to-end audit of our verified frontier portfolio (**127,305 total instructions**) built through our hybrid optimization stack:

- **Helper-Group Joint LNS & Cluster Destroy (`opt_helper_lns`, `opt_cluster_destroy`)**: Destroys coupled target cones while preserving live register snapshots to escape single-target local minima.
- **Tail-Virtual Lookahead & Deep Cone Rebuilds (`opt_tail_virtual`, `opt_deep_cone`)**: Compresses deep dependency chains with multi-step lookahead and Belady-style register scheduling.
- **Free-Order Lazy-Cycle HiGHS MILP Union (`opt_free_milp`)**: Pools operations across diverse candidate solutions and extracts cycle-free optimal sub-DAGs via Mixed-Integer Linear Programming.
- **Bidirectional Meet-in-the-Middle & Apple M4 GPU Bridge (`opt_d3_mitm`, `opt_mps_bridge`)**: Accelerates backward congruence and intermediate bridge discovery across high-headroom targets.

### 📑 Table of Contents

1.  [Data Discovery, Official Referee & Structural Profiler](#1)
2.  [Live Executive KPI Dashboard](#2)
3.  [Frontier Audit: 48-Register Scheduling Tax & Zero-Redundancy Check](#3)
4.  [Instruction Length Distribution & ECDF](#4)
5.  [Puzzle Complexity Scaling Laws](#5)
6.  [Operator Dynamics & Arithmetic Mix](#6)
7.  [The 48-Register Wall: True Live Register Pressure & Tax Anatomy](#7)
8.  [Case Study: Live Register Occupancy Wave on the Hardest Puzzle](#8)
9.  [Frontier Opportunity Tables (Hardest & Highest-Tax Puzzles)](#9)
10. [Multi-Engine Optimization Architecture](#10)
11. [Certified Submission Export & Byte-Level Integrity Check](#11)
:::

:::: {#4af41dfe .cell .code execution_count="1" execution="{\"iopub.execute_input\":\"2026-11-27T15:37:51.76994Z\",\"iopub.status.busy\":\"2026-11-27T15:37:51.769626Z\",\"iopub.status.idle\":\"2026-11-27T15:37:56.311776Z\",\"shell.execute_reply\":\"2026-11-27T15:37:56.310774Z\"}" papermill="{\"duration\":4.548418,\"end_time\":\"2026-11-27T15:37:56.313802+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:37:51.765384+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# 1. Data Discovery, Official Referee & Deep Structural Profiler
import csv
import json
import math
import time
from collections import Counter
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

try:
    from IPython.display import HTML, display
except ImportError:
    def HTML(x):
        return x
    def display(x):
        print(x)

plt.style.use('seaborn-v0_8-whitegrid' if 'seaborn-v0_8-whitegrid' in plt.style.available else 'default')
plt.rcParams.update({
    'font.sans-serif': 'DejaVu Sans',
    'axes.edgecolor': '#d0d7de',
    'axes.linewidth': 0.9,
    'figure.titlesize': 14,
    'axes.titlesize': 12,
    'axes.labelsize': 10.5,
    'figure.dpi': 110,
})

csv.field_size_limit(1 << 24)

INPUT_ROOT = Path('/kaggle/input')
WORK_ROOT = Path('/kaggle/working') if Path('/kaggle/working').is_dir() else Path.cwd()

def discover_file(filename: str, preferred_parent: str, local_fallbacks: list[Path]) -> Path:
    if INPUT_ROOT.exists():
        matches = sorted(INPUT_ROOT.rglob(filename))
        for p in matches:
            if preferred_parent in p.parts:
                return p
        if matches:
            return matches[0]
    for fb in local_fallbacks:
        if fb.exists():
            return fb
    raise FileNotFoundError(f"Could not locate {filename} in /kaggle/input or local fallbacks.")

puzzle_path = discover_file(
    'puzzles.csv',
    'santa-2026',
    [Path('data/puzzles.csv'), Path('puzzles.csv'), Path('../input/santa-2026/puzzles.csv')],
)
best_path = discover_file(
    'best_programs.csv',
    'santa-2026-verified-programs',
    [Path('kaggle_dataset/best_programs.csv'), Path('best/submission.csv'), Path('submission.csv')],
)

print(f"Puzzle source:  {puzzle_path}")
print(f"Program source: {best_path}")

puzzles = {}
with puzzle_path.open(encoding='utf-8-sig', newline='') as f:
    for r in csv.DictReader(f):
        puzzles[r['id']] = {
            'starting_values': tuple(json.loads(r['starting_values'])),
            'targets': tuple(json.loads(r['targets'])),
            'value_limit': int(r['value_limit']),
            'registers': int(r['registers']),
        }

def replay_and_profile(puzzle: dict, program: list) -> dict:
    """Exact competition referee plus SSA liveness, DAG uniqueness, and live-register pressure."""
    starts = puzzle['starting_values']
    targets = puzzle['targets']
    cap = puzzle['value_limit']
    nreg = puzzle['registers']

    if not isinstance(program, list) or len(program) > 4096:
        raise ValueError(f"Invalid program length: {len(program) if isinstance(program, list) else type(program)}")

    L = len(program)
    regs = list(starts) + [None] * (nreg - len(starts))
    seen = set(starts)

    # Track SSA producer nodes: -1-r for initial register r, t >= 0 for step t output
    reg_writer = [-1 - r if r < len(starts) else None for r in range(nreg)]
    step_deps = [None] * L
    step_val = [0] * L
    direct_users = [[] for _ in range(L)]
    last_read = {}

    op_counts = Counter()
    max_val = max(starts) if starts else 0

    for t, ins in enumerate(program):
        if not isinstance(ins, list) or len(ins) != 4:
            raise ValueError(f"Step {t}: malformed instruction {ins}")
        op, i, j, d = ins
        if any(type(x) is not int or not 0 <= x < nreg for x in (i, j, d)):
            raise ValueError(f"Step {t}: register index out of bounds [0, {nreg})")
        a, b = regs[i], regs[j]
        if a is None or b is None:
            raise ValueError(f"Step {t}: read from undefined register ({i}, {j})")

        if op == '+':
            v = a + b
        elif op == '-':
            v = a - b
        elif op == '*':
            v = a * b
        elif op == '/' and a % b == 0:
            v = a // b
        else:
            raise ValueError(f"Step {t}: invalid op {op!r} on ({a}, {b})")

        if not 1 <= v <= cap:
            raise ValueError(f"Step {t}: value {v} outside [1, {cap}]")

        pi, pj = reg_writer[i], reg_writer[j]
        step_deps[t] = (pi, pj)
        step_val[t] = v
        if pi is not None and pi >= 0:
            direct_users[pi].append(t)
        if pj is not None and pj >= 0 and pj != pi:
            direct_users[pj].append(t)
        if pi is not None:
            last_read[pi] = t
        if pj is not None:
            last_read[pj] = t

        regs[d] = v
        reg_writer[d] = t
        seen.add(v)
        op_counts[op] += 1
        if v > max_val:
            max_val = v

    missing = set(targets) - seen
    if missing:
        raise ValueError(f"Missing {len(missing)} target(s): {sorted(missing)[:5]}")

    # Backward SSA liveness from targets
    sset = set(starts)
    producers = {}
    for t, v in enumerate(step_val):
        producers.setdefault(v, []).append(t)

    live_steps = set()
    needed_targets = [tgt for tgt in targets if tgt not in sset]
    needed_targets.sort(key=lambda tgt: len(producers[tgt]))
    for tgt in needed_targets:
        plist = producers[tgt]
        if any(t in live_steps for t in plist):
            continue
        chosen = next((t for t in plist if direct_users[t]), plist[0])
        stk = [chosen]
        while stk:
            cur = stk.pop()
            if cur is None or cur < 0 or cur in live_steps:
                continue
            live_steps.add(cur)
            pi, pj = step_deps[cur]
            stk.append(pi)
            stk.append(pj)

    dead_instructions = L - len(live_steps)
    unique_dag_nodes = len({step_val[t] for t in live_steps} - sset)
    recompute_tax = L - unique_dag_nodes - dead_instructions

    # Exact forward scan of true live register occupancy (variables needed at future steps > t)
    rw = [-1 - r if r < len(starts) else None for r in range(nreg)]
    live_trace = []
    init_live = sum(1 for r in range(len(starts)) if last_read.get(-1 - r, -1) >= 0)
    peak_live = init_live
    for t, (op, i, j, d) in enumerate(program):
        rw[d] = t
        cur_live = sum(1 for w in rw if w is not None and last_read.get(w, -1) > t)
        live_trace.append(cur_live)
        if cur_live > peak_live:
            peak_live = cur_live

    target_bits = sum(math.log2(max(1, tgt)) for tgt in targets)
    steps_per_target = L / max(1, len(targets))
    bits_per_step = target_bits / max(1, L)

    return {
        'length': L,
        'unique_dag_nodes': unique_dag_nodes,
        'dead_instructions': dead_instructions,
        'recompute_tax': recompute_tax,
        'op_counts': op_counts,
        'max_val': max_val,
        'peak_live_regs': peak_live,
        'avg_live_regs': float(np.mean(live_trace)) if live_trace else float(init_live),
        'steps_per_target': steps_per_target,
        'bits_per_step': bits_per_step,
    }

t0 = time.time()
best_programs = {}
with best_path.open(encoding='utf-8', newline='') as f:
    reader = csv.reader(f)
    header = next(reader)
    assert header == ['id', 'program'], f"Unexpected header: {header}"
    for pid, prog_json in reader:
        assert len(prog_json.encode('utf-8')) <= 131072, f"{pid} exceeds 128 KiB limit"
        best_programs[pid] = json.loads(prog_json)

assert set(best_programs) == set(puzzles) and len(puzzles) == 1000, (
    f"Puzzle count mismatch: {len(best_programs)} programs vs {len(puzzles)} puzzles"
)

metrics_rows = []
for pid in sorted(puzzles):
    p_meta = puzzles[pid]
    prof = replay_and_profile(p_meta, best_programs[pid])
    metrics_rows.append({
        'id': pid,
        'length': prof['length'],
        'unique_dag_nodes': prof['unique_dag_nodes'],
        'dead_instructions': prof['dead_instructions'],
        'recompute_tax': prof['recompute_tax'],
        'n_starts': len(p_meta['starting_values']),
        'n_targets': len(p_meta['targets']),
        'value_limit': p_meta['value_limit'],
        'log10_limit': math.log10(p_meta['value_limit']),
        'ops_mul': prof['op_counts']['*'],
        'ops_add': prof['op_counts']['+'],
        'ops_sub': prof['op_counts']['-'],
        'ops_div': prof['op_counts']['/'],
        'peak_live_regs': prof['peak_live_regs'],
        'avg_live_regs': prof['avg_live_regs'],
        'steps_per_target': prof['steps_per_target'],
        'bits_per_step': prof['bits_per_step'],
    })

df_metrics = pd.DataFrame(metrics_rows)
assert len(df_metrics) == 1000
elapsed = time.time() - t0
total_instructions = int(df_metrics['length'].sum())

print(f"Verified 1,000 puzzles in {elapsed:.2f}s | Total Instructions = {total_instructions:,}")
```

::: {.output .stream .stdout}
    Puzzle source:  /kaggle/input/competitions/santa-2026/puzzles.csv
    Program source: /kaggle/input/datasets/ozertuu/santa-2026-verified-programs/best_programs.csv
    Verified 1,000 puzzles in 1.26s | Total Instructions = 127,305
:::
::::

:::: {#1acfa856 .cell .code execution_count="2" _kg_hide-input="true" execution="{\"iopub.execute_input\":\"2026-11-27T15:37:56.320772Z\",\"iopub.status.busy\":\"2026-11-27T15:37:56.32031Z\",\"iopub.status.idle\":\"2026-11-27T15:37:56.334979Z\",\"shell.execute_reply\":\"2026-11-27T15:37:56.333946Z\"}" papermill="{\"duration\":2.0518e-2,\"end_time\":\"2026-11-27T15:37:56.336952+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:37:56.316434+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# 2. Live Executive KPI Dashboard
total_dag = int(df_metrics['unique_dag_nodes'].sum())
total_tax = int(df_metrics['recompute_tax'].sum())
total_dead = int(df_metrics['dead_instructions'].sum())
total_targets_all = int(df_metrics['n_targets'].sum())
mean_len = float(df_metrics['length'].mean())
med_len = float(df_metrics['length'].median())
mean_peak = float(df_metrics['peak_live_regs'].mean())
mean_bps = float(df_metrics['bits_per_step'].mean())

mul_pct = 100.0 * df_metrics['ops_mul'].sum() / total_instructions
add_pct = 100.0 * df_metrics['ops_add'].sum() / total_instructions
sub_pct = 100.0 * df_metrics['ops_sub'].sum() / total_instructions
div_pct = 100.0 * df_metrics['ops_div'].sum() / total_instructions

dashboard_html = f"""
<div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
            color: #f8fafc; padding: 20px 24px; border-radius: 14px;
            border: 1px solid #334155; box-shadow: 0 8px 24px rgba(15,23,42,0.22);">
  <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; margin-bottom:16px;">
    <div>
      <div style="font-size:12px; text-transform:uppercase; letter-spacing:1.2px; color:#38bdf8; font-weight:700;">
        Santa 2026 • Independent Verified Audit
      </div>
      <div style="font-size:22px; font-weight:800; color:#ffffff; margin-top:2px;">
        SOTA Portfolio Telemetry Dashboard
      </div>
    </div>
    <div style="background:#10b981; color:#052e16; font-weight:800; padding:6px 14px; border-radius:999px; font-size:13px;">
      1,000 / 1,000 Puzzles Certified
    </div>
  </div>

  <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap:12px;">
    <div style="background:rgba(255,255,255,0.06); padding:14px; border-radius:10px; border:1px solid rgba(255,255,255,0.09);">
      <div style="font-size:11px; color:#94a3b8; text-transform:uppercase;">Total Instructions</div>
      <div style="font-size:24px; font-weight:800; color:#34d399; margin-top:4px;">{total_instructions:,}</div>
      <div style="font-size:11px; color:#cbd5e1; margin-top:2px;">Mean {mean_len:.2f} • Median {med_len:.1f}</div>
    </div>

    <div style="background:rgba(255,255,255,0.06); padding:14px; border-radius:10px; border:1px solid rgba(255,255,255,0.09);">
      <div style="font-size:11px; color:#94a3b8; text-transform:uppercase;">DAG Nodes vs Spill Tax</div>
      <div style="font-size:24px; font-weight:800; color:#60a5fa; margin-top:4px;">{total_dag:,}</div>
      <div style="font-size:11px; color:#cbd5e1; margin-top:2px;">Spill Tax: {total_tax:,} • Dead Ops: {total_dead:,}</div>
    </div>

    <div style="background:rgba(255,255,255,0.06); padding:14px; border-radius:10px; border:1px solid rgba(255,255,255,0.09);">
      <div style="font-size:11px; color:#94a3b8; text-transform:uppercase;">48-Reg Peak Pressure</div>
      <div style="font-size:24px; font-weight:800; color:#f472b6; margin-top:4px;">{mean_peak:.1f} <span style="font-size:14px; color:#94a3b8;">avg peak</span></div>
      <div style="font-size:11px; color:#cbd5e1; margin-top:2px;">Max {int(df_metrics['peak_live_regs'].max())} / 48 • {mean_bps:.2f} bits/step</div>
    </div>

    <div style="background:rgba(255,255,255,0.06); padding:14px; border-radius:10px; border:1px solid rgba(255,255,255,0.09);">
      <div style="font-size:11px; color:#94a3b8; text-transform:uppercase;">Global Operator Mix</div>
      <div style="font-size:15px; font-weight:700; color:#fbbf24; margin-top:6px;">
        * {mul_pct:.1f}% &nbsp;|&nbsp; + {add_pct:.1f}%
      </div>
      <div style="font-size:13px; color:#cbd5e1; margin-top:4px;">
        - {sub_pct:.1f}% &nbsp;|&nbsp; / {div_pct:.1f}% &nbsp;({total_targets_all:,} targets)
      </div>
    </div>
  </div>
</div>
"""
display(HTML(dashboard_html))
```

::: {.output .display_data}
    <IPython.core.display.HTML object>
:::
::::

::: {#0b665a06 .cell .markdown papermill="{\"duration\":2.511e-3,\"end_time\":\"2026-11-27T15:37:56.342203+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:37:56.339692+00:00\",\"status\":\"completed\"}" tags="[]"}

------------------------------------------------------------------------

`<a id="3">`{=html}`</a>`{=html}

## 🔬 3. Frontier Audit: 48-Register Scheduling Tax & Zero-Redundancy Check

Every instruction beyond the unique live dependency DAG nodes (`unique_dag_nodes`) falls into one of two buckets:

- **Dead Instructions (`dead_instructions`)**: Unreferenced outputs or redundant target hits removable without altering register feasibility.
- **48-Register Recomputation Tax (`recompute_tax`)**: Values forced out of the 48-register file by register pressure that must be recomputed downstream.
:::

:::: {#83e9e0bd .cell .code execution_count="3" execution="{\"iopub.execute_input\":\"2026-11-27T15:37:56.348943Z\",\"iopub.status.busy\":\"2026-11-27T15:37:56.34861Z\",\"iopub.status.idle\":\"2026-11-27T15:37:56.377051Z\",\"shell.execute_reply\":\"2026-11-27T15:37:56.375928Z\"}" papermill="{\"duration\":3.4337e-2,\"end_time\":\"2026-11-27T15:37:56.379082+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:37:56.344745+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# 3. Live Frontier Audit Summary
zero_spill = int((df_metrics['recompute_tax'] == 0).sum())
at_wall = int((df_metrics['peak_live_regs'] >= 46).sum())

print("=" * 68)
print("LIVE FRONTIER STRUCTURAL AUDIT")
print("=" * 68)
print(f"  • Total Verified Instructions:        {total_instructions:,}")
print(f"  • Total Unique Live DAG Nodes:        {total_dag:,}")
print(f"  • Global 48-Register Spill Tax:       {total_tax:,} steps")
print(f"  • Global Dead / Redundant Ops:        {total_dead:,} steps")
print(f"  • Zero-Spill Puzzles (tax == 0):      {zero_spill:,} / 1,000")
print(f"  • Register-Wall Puzzles (peak >= 46): {at_wall:,} / 1,000")
print(f"  • Mean Compression Efficiency:        {mean_bps:.2f} target-bits / step")
print("=" * 68)

taxed = df_metrics[df_metrics['recompute_tax'] > 0].sort_values(['recompute_tax', 'length'], ascending=False)
if len(taxed) > 0:
    print(f"\nPuzzles currently paying 48-register recomputation tax ({len(taxed)}):")
    print(taxed[['id', 'length', 'unique_dag_nodes', 'recompute_tax', 'peak_live_regs']].head(10).to_string(index=False))
else:
    print("\nAll 1,000 solutions currently execute with ZERO recomputation tax!")
```

::: {.output .stream .stdout}
    ====================================================================
    LIVE FRONTIER STRUCTURAL AUDIT
    ====================================================================
      • Total Verified Instructions:        127,305
      • Total Unique Live DAG Nodes:        127,304
      • Global 48-Register Spill Tax:       1 steps
      • Global Dead / Redundant Ops:        0 steps
      • Zero-Spill Puzzles (tax == 0):      999 / 1,000
      • Register-Wall Puzzles (peak >= 46): 359 / 1,000
      • Mean Compression Efficiency:        7.73 target-bits / step
    ====================================================================

    Puzzles currently paying 48-register recomputation tax (1):
             id  length  unique_dag_nodes  recompute_tax  peak_live_regs
    scored_0774     264               263              1              48
:::
::::

:::: {#dbf909cf .cell .code execution_count="4" execution="{\"iopub.execute_input\":\"2026-11-27T15:37:56.38585Z\",\"iopub.status.busy\":\"2026-11-27T15:37:56.385551Z\",\"iopub.status.idle\":\"2026-11-27T15:37:56.977099Z\",\"shell.execute_reply\":\"2026-11-27T15:37:56.976282Z\"}" papermill="{\"duration\":0.598253,\"end_time\":\"2026-11-27T15:37:56.980049+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:37:56.381796+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# 4. Instruction Length Distribution & Empirical CDF
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5))

sns.histplot(df_metrics['length'], kde=True, bins=36, color='#1d4ed8', edgecolor='white', alpha=0.78, ax=ax1)
med_len = df_metrics['length'].median()
mean_len = df_metrics['length'].mean()
p90_len = df_metrics['length'].quantile(0.90)
p99_len = df_metrics['length'].quantile(0.99)

ax1.axvline(med_len, color='#dc2626', linestyle='--', linewidth=2, label=f'Median: {med_len:.1f}')
ax1.axvline(mean_len, color='#f59e0b', linestyle='-', linewidth=2, label=f'Mean: {mean_len:.2f}')
ax1.axvline(p90_len, color='#0d9488', linestyle=':', linewidth=2, label=f'P90: {p90_len:.0f}')
ax1.axvline(p99_len, color='#7c3aed', linestyle='-.', linewidth=1.8, label=f'P99: {p99_len:.0f}')

ax1.set_title('Program Length Distribution Across 1,000 Puzzles', fontweight='bold')
ax1.set_xlabel('Instruction Count (Steps)')
ax1.set_ylabel('Puzzle Count')
ax1.legend(frameon=True, facecolor='white')

sorted_lens = np.sort(df_metrics['length'])
cdf = np.arange(1, len(sorted_lens) + 1) / len(sorted_lens)
ax2.plot(sorted_lens, cdf, color='#0f172a', linewidth=2.5)
ax2.fill_between(sorted_lens, cdf, color='#3b82f6', alpha=0.22)
ax2.set_title('Empirical Cumulative Distribution (ECDF)', fontweight='bold')
ax2.set_xlabel('Instruction Count (Steps)')
ax2.set_ylabel('Cumulative Fraction')
ax2.grid(True, linestyle='--', alpha=0.55)

plt.tight_layout()
plt.show()
```

::: {.output .display_data}
![](a19943c9812193d391fb00deb4cca4c9528c6cd0.png)
:::
::::

:::: {#dc0e4f5f .cell .code execution_count="5" execution="{\"iopub.execute_input\":\"2026-11-27T15:37:56.989708Z\",\"iopub.status.busy\":\"2026-11-27T15:37:56.989354Z\",\"iopub.status.idle\":\"2026-11-27T15:37:57.773284Z\",\"shell.execute_reply\":\"2026-11-27T15:37:57.772425Z\"}" papermill="{\"duration\":0.79293,\"end_time\":\"2026-11-27T15:37:57.777304+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:37:56.984374+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# 5. Puzzle Complexity Scaling Laws
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5))

target_summary = df_metrics.groupby('n_targets')['length'].agg(['count', 'mean']).reset_index()
sns.barplot(data=df_metrics, x='n_targets', y='length', hue='n_targets', palette='viridis', legend=False, errorbar=None, ax=ax1)
for i, row in target_summary.iterrows():
    ax1.text(i, row['mean'] + 3, f"{row['mean']:.1f}\n(n={int(row['count'])})", ha='center', fontsize=8.5, fontweight='bold', color='#1e293b')

ax1.set_title('Mean Instructions vs Number of Targets', fontweight='bold')
ax1.set_xlabel('Targets in Puzzle')
ax1.set_ylabel('Mean Instruction Count')
ax1.set_ylim(0, df_metrics['length'].max() * 1.05)

sns.regplot(
    data=df_metrics,
    x='log10_limit',
    y='length',
    scatter_kws={'alpha': 0.45, 'color': '#0d9488', 's': 28},
    line_kws={'color': '#e11d48', 'linewidth': 2.2},
    ax=ax2,
)
ax2.set_title('Instruction Count vs log10(value_limit)', fontweight='bold')
ax2.set_xlabel('log10(value_limit)')
ax2.set_ylabel('Instruction Count (Steps)')

plt.tight_layout()
plt.show()
```

::: {.output .display_data}
![](1baeb8edfffa82b94e2f43ff055e5680c93b9b89.png)
:::
::::

:::: {#f7dc004f .cell .code execution_count="6" execution="{\"iopub.execute_input\":\"2026-11-27T15:37:57.791701Z\",\"iopub.status.busy\":\"2026-11-27T15:37:57.790912Z\",\"iopub.status.idle\":\"2026-11-27T15:37:58.347174Z\",\"shell.execute_reply\":\"2026-11-27T15:37:58.346192Z\"}" papermill="{\"duration\":0.565119,\"end_time\":\"2026-11-27T15:37:58.349233+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:37:57.784114+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# 6. Operator Dynamics & Complexity Quintile Mix
total_ops = {
    'Multiplication (*)': int(df_metrics['ops_mul'].sum()),
    'Addition (+)': int(df_metrics['ops_add'].sum()),
    'Subtraction (-)': int(df_metrics['ops_sub'].sum()),
    'Division (/)': int(df_metrics['ops_div'].sum()),
}

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5))

palette = ['#ef4444', '#3b82f6', '#10b981', '#f59e0b']
wedges, texts, autotexts = ax1.pie(
    total_ops.values(),
    labels=total_ops.keys(),
    autopct='%1.1f%%',
    startangle=140,
    colors=palette,
    pctdistance=0.78,
    wedgeprops={'width': 0.45, 'edgecolor': 'white', 'linewidth': 2},
    textprops={'fontweight': 'bold', 'fontsize': 9.5},
)
for at in autotexts:
    at.set_color('#0f172a')
ax1.set_title('Global Operator Mix Across Portfolio', fontweight='bold')

df_metrics['length_quintile'] = pd.qcut(
    df_metrics['length'], q=5, labels=['Q1 Shortest', 'Q2 Short', 'Q3 Medium', 'Q4 Long', 'Q5 Frontier']
)
quintile_ops = df_metrics.groupby('length_quintile', observed=False)[['ops_mul', 'ops_add', 'ops_sub', 'ops_div']].mean()
quintile_ops.plot(kind='bar', stacked=True, color=palette, edgecolor='white', ax=ax2)
ax2.set_title('Average Operator Mix by Puzzle Length Quintile', fontweight='bold')
ax2.set_xlabel('Puzzle Complexity Quintile')
ax2.set_ylabel('Mean Instructions per Puzzle')
ax2.legend(['* (Mul)', '+ (Add)', '- (Sub)', '/ (Div)'], loc='upper left', frameon=True)
ax2.set_xticklabels(ax2.get_xticklabels(), rotation=12)

plt.tight_layout()
plt.show()
```

::: {.output .display_data}
![](45012d0768217194c07689109afaddd879e18be3.png)
:::
::::

:::: {#093182a6 .cell .code execution_count="7" execution="{\"iopub.execute_input\":\"2026-11-27T15:37:58.369121Z\",\"iopub.status.busy\":\"2026-11-27T15:37:58.368437Z\",\"iopub.status.idle\":\"2026-11-27T15:37:58.917009Z\",\"shell.execute_reply\":\"2026-11-27T15:37:58.916031Z\"}" papermill="{\"duration\":0.560821,\"end_time\":\"2026-11-27T15:37:58.919733+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:37:58.358912+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# 7. The 48-Register Wall: True Live Register Pressure & Tax Anatomy
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5))

min_p = int(df_metrics['peak_live_regs'].min())
sns.histplot(df_metrics['peak_live_regs'], bins=range(min_p, 50), discrete=True, color='#1e293b', alpha=0.85, ax=ax1)
ax1.axvline(48, color='#dc2626', linestyle='--', linewidth=2.2, label='48-Register Hardware Ceiling')
ax1.axvline(df_metrics['peak_live_regs'].mean(), color='#f59e0b', linestyle='-', linewidth=2.0,
            label=f"Mean Peak Live: {df_metrics['peak_live_regs'].mean():.1f}")
ax1.set_title('True Peak Live Register Occupancy Distribution', fontweight='bold')
ax1.set_xlabel('Peak Concurrently Live Registers (with future reads)')
ax1.set_ylabel('Puzzle Count')
ax1.legend(frameon=True, facecolor='white')

sc = ax2.scatter(
    df_metrics['unique_dag_nodes'],
    df_metrics['length'],
    c=df_metrics['recompute_tax'],
    cmap='magma_r',
    alpha=0.75,
    s=32,
    edgecolors='none',
)
lim_max = max(df_metrics['unique_dag_nodes'].max(), df_metrics['length'].max()) + 5
ax2.plot([0, lim_max], [0, lim_max], color='#2563eb', linestyle='--', linewidth=1.6, label='Zero-Spill Frontier (length == unique_dag)')
plt.colorbar(sc, ax=ax2, label='Recomputation Tax (Steps)')
ax2.set_title('Instruction Length vs Unique Live DAG Size', fontweight='bold')
ax2.set_xlabel('Unique Live DAG Nodes')
ax2.set_ylabel('Actual Executed Instructions')
ax2.legend(loc='upper left', frameon=True, facecolor='white')

plt.tight_layout()
plt.show()
```

::: {.output .display_data}
![](49f0c453873ab1a473e87f0d225d663b8ee84644.png)
:::
::::

::: {#51ebf850 .cell .markdown papermill="{\"duration\":8.894e-3,\"end_time\":\"2026-11-27T15:37:58.942794+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:37:58.9339+00:00\",\"status\":\"completed\"}" tags="[]"}

------------------------------------------------------------------------

`<a id="8">`{=html}`</a>`{=html}

## 📈 8. Case Study: Live Register Pressure Timeline on the Hardest Frontier Puzzle

Visualizing exact live-register occupancy step-by-step on our longest puzzle highlights where values stay alive for late targets and where Belady eviction frees headroom.
:::

:::: {#1dfd6156 .cell .code execution_count="8" execution="{\"iopub.execute_input\":\"2026-11-27T15:37:58.964949Z\",\"iopub.status.busy\":\"2026-11-27T15:37:58.964324Z\",\"iopub.status.idle\":\"2026-11-27T15:37:59.254324Z\",\"shell.execute_reply\":\"2026-11-27T15:37:59.253401Z\"}" papermill="{\"duration\":0.304049,\"end_time\":\"2026-11-27T15:37:59.256907+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:37:58.952858+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# 8. Case Study on Longest Frontier Puzzle
hardest_row = df_metrics.sort_values(['length', 'id'], ascending=[False, True]).iloc[0]
hp_id = hardest_row['id']
hp_meta = puzzles[hp_id]
hp_prog = best_programs[hp_id]
hp_L = len(hp_prog)

starts = hp_meta['starting_values']
targets_set = set(hp_meta['targets'])
nreg = hp_meta['registers']

regs = list(starts) + [None] * (nreg - len(starts))
rw = [-1 - r if r < len(starts) else None for r in range(nreg)]
deps = []
vals = []
last_r = {}
for t, (op, i, j, d) in enumerate(hp_prog):
    a, b = regs[i], regs[j]
    v = a + b if op == '+' else a - b if op == '-' else a * b if op == '*' else a // b
    pi, pj = rw[i], rw[j]
    deps.append((pi, pj))
    vals.append(v)
    if pi is not None:
        last_r[pi] = t
    if pj is not None:
        last_r[pj] = t
    regs[d] = v
    rw[d] = t

rw2 = [-1 - r if r < len(starts) else None for r in range(nreg)]
live_wave = []
target_steps = []
seen_t = set(starts)
for t, (op, i, j, d) in enumerate(hp_prog):
    rw2[d] = t
    live_wave.append(sum(1 for w in rw2 if w is not None and last_r.get(w, -1) > t))
    if vals[t] in targets_set and vals[t] not in seen_t:
        seen_t.add(vals[t])
        target_steps.append(t)

fig, ax = plt.subplots(figsize=(15, 4.5))
steps_x = np.arange(1, hp_L + 1)
ax.plot(steps_x, live_wave, color='#0f172a', linewidth=1.8, label='Live Registers Needed Downstream')
ax.fill_between(steps_x, live_wave, color='#6366f1', alpha=0.20)
ax.axhline(48, color='#dc2626', linestyle='--', linewidth=1.8, label='48-Register Hardware Wall')
for idx_ts, ts in enumerate(target_steps):
    ax.axvline(ts + 1, color='#10b981', alpha=0.35, linewidth=1.1, label='Target Synthesized' if idx_ts == 0 else None)

ax.set_title(
    f"Live Register Occupancy Wave — {hp_id} ({hp_L} steps, {len(hp_meta['targets'])} targets, peak={max(live_wave)}/48 regs)",
    fontweight='bold',
)
ax.set_xlabel('Execution Step')
ax.set_ylabel('Concurrently Live Registers')
ax.set_ylim(0, 51)
ax.legend(loc='upper left', frameon=True, facecolor='white')
plt.tight_layout()
plt.show()
```

::: {.output .display_data}
![](711ef5570d85ae47d3a748a86de294299ef78bba.png)
:::
::::

::::::: {#0529ccfe .cell .code execution_count="9" execution="{\"iopub.execute_input\":\"2026-11-27T15:37:59.283095Z\",\"iopub.status.busy\":\"2026-11-27T15:37:59.282178Z\",\"iopub.status.idle\":\"2026-11-27T15:37:59.325726Z\",\"shell.execute_reply\":\"2026-11-27T15:37:59.324733Z\"}" papermill="{\"duration\":5.8538e-2,\"end_time\":\"2026-11-27T15:37:59.327819+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:37:59.269281+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# 9. Frontier Opportunity Tables (Remaining Optimization Headroom)
cols = ['id', 'length', 'unique_dag_nodes', 'recompute_tax', 'n_targets', 'peak_live_regs', 'bits_per_step', 'ops_mul', 'ops_add', 'ops_sub', 'ops_div']

print("🔥 TOP 15 HARDEST FRONTIER PUZZLES (Highest Instruction Headroom):")
hardest_15 = df_metrics.nlargest(15, 'length')[cols].copy()
hardest_15['bits_per_step'] = hardest_15['bits_per_step'].round(2)
display(hardest_15.reset_index(drop=True))

print("\n🧩 TOP 15 SHORTEST / MOST COMPACT PUZZLES:")
compact_15 = df_metrics.nsmallest(15, 'length')[cols].copy()
compact_15['bits_per_step'] = compact_15['bits_per_step'].round(2)
display(compact_15.reset_index(drop=True))
```

::: {.output .stream .stdout}
    🔥 TOP 15 HARDEST FRONTIER PUZZLES (Highest Instruction Headroom):
:::

::: {.output .display_data}
                 id  length  unique_dag_nodes  recompute_tax  n_targets  \
    0   scored_0051     273               273              0         32   
    1   scored_0183     271               271              0         32   
    2   scored_0218     271               271              0         32   
    3   scored_0729     268               268              0         32   
    4   scored_0744     268               268              0         32   
    5   scored_0069     267               267              0         32   
    6   scored_0269     267               267              0         32   
    7   scored_0982     266               266              0         31   
    8   scored_0258     264               264              0         31   
    9   scored_0774     264               263              1         32   
    10  scored_0168     263               263              0         31   
    11  scored_0255     263               263              0         32   
    12  scored_0129     262               262              0         32   
    13  scored_0405     262               262              0         31   
    14  scored_0450     262               262              0         32   

        peak_live_regs  bits_per_step  ops_mul  ops_add  ops_sub  ops_div  
    0               48           6.91       98       94       79        2  
    1               48           6.94       98       82       88        3  
    2               48           6.94       87       97       82        5  
    3               48           7.00       88       82       92        6  
    4               48           7.01       81       96       89        2  
    5               48           7.04       88       96       73       10  
    6               48           7.06       86      108       70        3  
    7               48           6.85       83       81       94        8  
    8               48           6.88       85       96       76        7  
    9               48           7.11       91       94       76        3  
    10              48           6.94       97       81       81        4  
    11              48           7.18       81       97       82        3  
    12              48           7.14       90       88       82        2  
    13              48           6.94       91       83       86        2  
    14              48           7.15       79      100       79        4  
:::

::: {.output .stream .stdout}

    🧩 TOP 15 SHORTEST / MOST COMPACT PUZZLES:
:::

::: {.output .display_data}
                 id  length  unique_dag_nodes  recompute_tax  n_targets  \
    0   scored_0485       2                 2              0          1   
    1   scored_0537       2                 2              0          2   
    2   scored_0798       2                 2              0          3   
    3   scored_0931       2                 2              0          2   
    4   scored_0348       3                 3              0          3   
    5   scored_0597       3                 3              0          4   
    6   scored_0600       3                 3              0          2   
    7   scored_0887       3                 3              0          1   
    8   scored_0061       4                 4              0          4   
    9   scored_0126       4                 4              0          4   
    10  scored_0301       4                 4              0          3   
    11  scored_0365       4                 4              0          2   
    12  scored_0490       4                 4              0          3   
    13  scored_0721       4                 4              0          3   
    14  scored_0676       6                 6              0          4   

        peak_live_regs  bits_per_step  ops_mul  ops_add  ops_sub  ops_div  
    0                1           0.50        0        1        0        1  
    1                1           1.00        1        0        0        1  
    2                2           4.45        0        1        1        0  
    3                2           2.66        0        1        0        1  
    4                2           1.11        1        2        0        0  
    5                2           2.97        0        2        0        1  
    6                3           1.64        1        2        0        0  
    7                2           1.00        0        1        1        1  
    8                3           1.90        2        1        1        0  
    9                2           1.58        0        3        0        1  
    10               2           1.58        0        3        0        1  
    11               2           1.20        0        2        1        1  
    12               3           2.32        0        3        1        0  
    13               2           2.03        0        3        0        1  
    14               3           1.50        1        4        0        1  
:::
:::::::

::: {#1b46ceb6 .cell .markdown papermill="{\"duration\":1.1967e-2,\"end_time\":\"2026-11-27T15:37:59.352629+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:37:59.340662+00:00\",\"status\":\"completed\"}" tags="[]"}

------------------------------------------------------------------------

`<a id="10">`{=html}`</a>`{=html}

## 🏆 10. Multi-Engine Optimization Architecture (127,305 Frontier)

Pushing past public convergence plateaus down to **127,305 instructions** requires combining exact formal optimization, cross-trace MILP pooling, and hardware-aware scheduling:

    ┌─────────────────────────────────────────────────────────────────────────────┐
    │                   SANTA 2026 MULTI-ENGINE SOLVER STACK                      │
    │                                                                             │
    │  [1,000 Puzzles]                                                            │
    │         │                                                                   │
    │         ▼                                                                   │
    │  ┌─────────────────────────────────┐   ┌─────────────────────────────────┐  │
    │  │ 1. C++20 Multi-Solver Fleet     │   │ 2. Apple M4 MPS GPU Bridge      │  │
    │  │  • opt_helper_lns (48-reg snap) │   │  • Vectorized D2/D3 MITM        │  │
    │  │  • opt_cluster_destroy          │   │  • Fast Congruence Shortcuts    │  │
    │  │  • opt_tail_virtual (lookahead) │   └─────────────────────────────────┘  │
    │  │  • opt_deep_cone (cone rebuild) │                    │                   │
    │  └─────────────────────────────────┘                    │                   │
    │         │                                               │                   │
    │         └───────────────────────┬───────────────────────┘                   │
    │                                 ▼                                           │
    │               ┌───────────────────────────────────┐                         │
    │               │ 3. Cross-Trace Trace Pool Merger  │                         │
    │               │  • HiGHS Free-Order MILP Union    │                         │
    │               │  • Lazy Cycle Elimination Cuts    │                         │
    │               └───────────────────────────────────┘                         │
    │                                 │                                           │
    │                                 ▼                                           │
    │               ┌───────────────────────────────────┐                         │
    │               │ 4. Register Pressure Scheduler    │                         │
    │               │  • Belady Eviction (<= 48 regs)   │                         │
    │               │  • Exact Competition Replay Check │                         │
    │               └───────────────────────────────────┘                         │
    │                                 │                                           │
    │                                 ▼                                           │
    │                [Verified Submission Portfolio: 127,305]                 │
    └─────────────────────────────────────────────────────────────────────────────┘
:::

:::: {#29ef01d7 .cell .code execution_count="10" execution="{\"iopub.execute_input\":\"2026-11-27T15:37:59.378972Z\",\"iopub.status.busy\":\"2026-11-27T15:37:59.378129Z\",\"iopub.status.idle\":\"2026-11-27T15:38:00.687871Z\",\"shell.execute_reply\":\"2026-11-27T15:38:00.686789Z\"}" papermill="{\"duration\":1.325072,\"end_time\":\"2026-11-27T15:38:00.689807+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:37:59.364735+00:00\",\"status\":\"completed\"}" tags="[]"}
``` python
# 11. Certified Submission Export & Byte-Level Integrity Verification
out_path = WORK_ROOT / 'submission.csv'
total_steps = 0
max_cell_bytes = 0

with out_path.open('w', encoding='utf-8', newline='') as f:
    writer = csv.writer(f)
    writer.writerow(['id', 'program'])
    for pid in sorted(puzzles):
        prog = best_programs[pid]
        cell = json.dumps(prog, separators=(',', ':'))
        cell_bytes = len(cell.encode('utf-8'))
        assert cell_bytes <= 131072, f"{pid} exceeds 128 KiB limit: {cell_bytes}"
        if cell_bytes > max_cell_bytes:
            max_cell_bytes = cell_bytes
        total_steps += len(prog)
        writer.writerow([pid, cell])

# Re-read output CSV and double-verify every row
with out_path.open('r', encoding='utf-8', newline='') as f:
    r = csv.reader(f)
    out_header = next(r)
    assert out_header == ['id', 'program']
    re_rows = list(r)
    assert len(re_rows) == 1000, f"Expected 1000 rows, got {len(re_rows)}"
    re_total = 0
    for pid, cell in re_rows:
        assert len(cell.encode('utf-8')) <= 131072
        re_total += replay_and_profile(puzzles[pid], json.loads(cell))['length']
    assert re_total == total_steps

file_size_bytes = out_path.stat().st_size
print("=" * 68)
print(f"FINAL SUBMISSION CERTIFIED: {out_path}")
print(f"  • Total Verified Instructions: {re_total:,}")
print(f"  • Total Puzzles Certified:     {len(re_rows):,} / 1,000")
print(f"  • Max Single-Cell Size:        {max_cell_bytes:,} bytes (limit 131,072)")
print(f"  • Submission CSV Size:         {file_size_bytes / (1024 * 1024):.2f} MB ({file_size_bytes:,} bytes)")
print("=" * 68)
```

::: {.output .stream .stdout}
    ====================================================================
    FINAL SUBMISSION CERTIFIED: /kaggle/working/submission.csv
      • Total Verified Instructions: 127,305
      • Total Puzzles Certified:     1,000 / 1,000
      • Max Single-Cell Size:        3,909 bytes (limit 131,072)
      • Submission CSV Size:         1.96 MB (2,051,079 bytes)
    ====================================================================
:::
::::

::: {#d75f251d .cell .markdown papermill="{\"duration\":1.3316e-2,\"end_time\":\"2026-11-27T15:38:00.715439+00:00\",\"exception\":false,\"start_time\":\"2026-11-27T15:38:00.702123+00:00\",\"status\":\"completed\"}" tags="[]"}

------------------------------------------------------------------------

`<a id="11">`{=html}`</a>`{=html}

## 🤝 Reproducibility, Dataset & Discussion

- **Verified Public Dataset**: All 1,000 verified program traces are published cleanly in [`ozertuu/santa-2026-verified-programs`](https://www.kaggle.com/datasets/ozertuu/santa-2026-verified-programs).
- **100% Independent Verification**: Zero obfuscation---every step is replayed from scratch above and emitted cleanly to `submission.csv`.
- **Feedback Welcome**: Look closely at the *Top 15 Hardest Frontier Puzzles* and the *48-Register Wall* plots---where do you see the biggest remaining algebraic or scheduling savings? If you find this profiler useful, an **Upvote** helps keep the public frontier collaborative!
:::
