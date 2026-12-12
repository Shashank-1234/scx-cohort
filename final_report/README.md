# Report figures

This directory contains the figure-generation script for report Figures 1–5, its input data and the generated figures. It does not contain the report.
Installation is in the [root README](../README.md). Experiments are in [`experiments/README.md`](../experiments/README.md).

## Regenerate the figures

Run from the repository root. The VM is not used.

```bash
uv run --no-project --python 3.12 --with-requirements final_report/requirements.txt python final_report/make_figures.py
```

The script reads [`data/`](data/) and [`audit-supplement/results/`](audit-supplement/results/), and writes the five PDFs in [`figures/`](figures/).
Dependencies: [`uv`](https://docs.astral.sh/uv/) (`brew install uv`), Python 3.12, and the packages pinned in [`requirements.txt`](requirements.txt).
The figures use the Times New Roman font, which macOS supplies. On a host without this font, the PDFs differ from the committed files.
Status: tested from a clean clone on macOS.

## Figures

| File | Report figure | Content |
|---|---|---|
| [`motivation-design.pdf`](figures/motivation-design.pdf) | 1 | Design schematic (not measured). |
| [`overlap.pdf`](figures/overlap.pdf) | 2 | Worker coordination and full-worker overlap, EEVDF and scx_cohort. |
| [`efficiency.pdf`](figures/efficiency.pdf) | 3 | CPU share, computational efficiency and tenant throughput. |
| [`synchronization.pdf`](figures/synchronization.pdf) | 4 | CG normalized completion rate and CPU cost; synthetic spin and blocking barriers. |
| [`tick-interaction.pdf`](figures/tick-interaction.pdf) | 5 | Local tick enforcement and explicit boundary preemption, aligned and staggered ticks. |

## Input data

These files are the experimental data of the reported results.

| Path | Contents |
|---|---|
| [`data/records.json`](data/records.json) | Per-repetition records of the final measurements (block, repetition, arm). |
| [`data/cells.json`](data/cells.json) | Per-cell summaries (block and arm): planned, attempted, valid and censored counts. |
| [`data/traces/`](data/traces/) | `sched_switch` trace excerpts and capture metadata for Figure 2. |
| [`data/exploratory/assembly-summary.json`](data/exploratory/assembly-summary.json) | Exploratory worker assembly summary. |
| [`audit-supplement/results/assembly_per_capture.csv`](audit-supplement/results/assembly_per_capture.csv) | Per-capture worker assembly-time statistics (exploratory panel of Figure 5). |
| [`make_figures.py`](make_figures.py) | Figure-generation script. |
| [`requirements.txt`](requirements.txt) | Pinned Python packages. |
