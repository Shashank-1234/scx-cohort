# scx_cohort

A gang-aware Linux CPU scheduler written in eBPF with `sched_ext`. All CPUs share one clock-based schedule of time windows: one window gives priority to a barrier-synchronised thread pool, the next to everything else. Each job keeps its CPU share, but the pool's threads now run together instead of spinning on descheduled teammates.

Variants (names as in the report):

| Variant | Flags | How a CPU switches at a window edge |
|---|---|---|
| scx_cohort (tick enforcement, "Ctick" in the report) | default | at its own next scheduler tick |
| boundary preemption ("Cboundary" in the report) | `-b` | the first CPU to see the edge sends reschedule IPIs to the others; wake kick off |

Historical "Ckick" = `-b -k`: as `-b`, plus waking pool threads may preempt (`-k`).

## Layout

| Path | Contents |
|---|---|
| `src/scheduler/scx_cohort/` | BPF policy (`scx_cohort.bpf.c`) and loader (`scx_cohort.c`) |
| `src/bench/` | barrier benchmark (spin / adaptive / block), CPU-bound competitor, user-space gang controller |
| `src/harness/` | experiment runners, workload adapters (llama.cpp, NPB CG) and analysis scripts |
| `src/env/` | host-side `make` targets; `guest/` scripts run inside the VM; `lima/` VM definition |
| `experiments/demo-terminal/` | one-minute live demo: same workload under stock Linux, then under scx_cohort |
| `experiments/final/cg/spec.json` | NAS CG experiment definition (arms, reps, seed, timeouts) used for the report |
| `final_report/` | figure generator, its input data and the five report figures (not the report itself) |

## Quickstart

**Requires macOS on Apple Silicon** with the Lima VM defined here (Ubuntu 25.10, Linux 6.17 with `sched_ext`); it does not run on Linux hosts, Intel Macs or CI runners. Every command runs from the repository root. Copy one block at a time.

### 1. Prerequisites (once)

macOS on Apple Silicon, [Homebrew](https://brew.sh), Python 3.

```bash
brew install lima uv
git clone https://github.com/Shashank-1234/scx-cohort.git
cd scx-cohort
```

### 2. Create the VM, build and install scx_cohort (first time ≈ 15–30 min, mostly downloads)

The VM is Ubuntu 25.10, Linux 6.17 with `sched_ext`, 6 vCPUs, 12 GiB, defined in `src/env/lima/ebpf-gang-sched.yaml`.

```bash
make -C src/env vm
make -C src/env kernel-check
make -C src/env sync deps
make -C src/env simple-build cohort-build
make -C src/env cohort-sanity
limactl shell ebpf-gang-sched sudo install -D /opt/gangsched/bin/scx_cohort /opt/gangsched/final-controls/corrected
```

| Step | What it does | Pass looks like |
|---|---|---|
| `vm` | creates and starts the Lima VM `ebpf-gang-sched` (later runs just start it) | `limactl list` shows `Running` |
| `kernel-check` | checks sched_ext, BPF, BTF, cgroup v2, kernel ≥ 6.12, 6 CPUs | exits 0, prints `disabled` (no BPF scheduler loaded) |
| `sync deps` | copies `src/` to `/opt/gangsched/src` in the VM; installs pinned build packages | no errors |
| `simple-build cohort-build` | builds the Linux 6.17 `sched_ext` tree, then `/opt/gangsched/bin/scx_cohort` | `== installed` and the binary's sha256 |
| `cohort-sanity` | builds the benchmark, loads scx_cohort for 10 s with a gang workload, prints callback activity | `PASS: scx_cohort callback ran` |
| `install -D …` | copies the binary to the path the demo and final harness load it from | no output |

Logs: `phases/P1_platform/runs/<UTC>_<stage>.log`. `make -C src/env help` lists every target. Loader options: `limactl shell ebpf-gang-sched /opt/gangsched/bin/scx_cohort -h` (window lengths `-G/-T`, CPUs `-m`, pool by thread name `-c` or process `-p`, stats `-o`, trace `-t`).

### 3. Live demo (≈ 1 min)

```bash
python3 experiments/demo-terminal/run.py --color
```

Starts the VM if stopped, runs one barrier workload under stock Linux (EEVDF), loads scx_cohort, runs it again, unloads it, and prints the kernel's own `sched_ext` state, live counters, a trace check and a plain-words result. The VM is returned to the state it was in. Output: `experiments/demo-terminal/results/<UTC>_terminal/`.

### 4. Re-run the synthetic benchmark (≈ 1 min)

```bash
make -C src/env vm
make -C src/env p10-smoke
```

One short run per arm with the spinning barrier pool plus a CPU-bound competitor: pool alone, stock Linux (EEVDF), `scx_simple`, scx_cohort with coordination off (`-w`), scx_cohort (Ctick) and historical Ckick (`-b -k`); plus a blocking-barrier run with `-k` and the competitor alone. Uses only what steps 1–2 built. Raw results: `experiments/2026-11-04_P10-01_cohort-eval/results/<UTC>_P10-01_smoke/`. `make -C src/env p10-run` runs the full matrix (57 configurations × 3 reps, ≈ 37 min per rep).

If it prints `STOP: VM CPUs 1-4 busy` (exit 30), the VM is still finishing boot; wait a minute and run `make -C src/env p10-smoke` again.

### 5. Re-run the NAS CG experiment (≈ 3 min, plus a few seconds to build CG once)

```bash
make -C src/env vm
make -C src/env workloads
make -C src/env exp E=experiments/final/cg SMOKE=1
```

`workloads` downloads NAS NPB 3.4.3 from nas.nasa.gov (sha256-checked), builds CG classes A and B with gfortran `-O3 -fopenmp`, and installs them to `/opt/gangsched/workloads/npb/` in the VM. The experiment runs CG class B (4 OpenMP threads, CPUs 1–4) with `OMP_WAIT_POLICY=active` and `passive`: alone, then against a CPU-bound competitor under EEVDF and under scx_cohort. Results and `summary.md` (column `normalized_completion_rate` = solo time / completion time): `experiments/final/cg/results/<UTC>_smoke/`. Drop `SMOKE=1` for the full 5 repetitions used in the report.

### 6. Regenerate the report's figures (no VM, ≈ 5 s after a one-time download)

```bash
uv run --no-project --python 3.12 --with-requirements final_report/requirements.txt python final_report/make_figures.py
```

`uv` fetches Python 3.12 and the pinned packages in `final_report/requirements.txt` into a throwaway environment on first use. Rewrites the five figures in `final_report/figures/` from the summary data in `final_report/data/`; tested from a clean copy, output is byte-identical to the committed PDFs.

| File | Report figure | Shows |
|---|---|---|
| `motivation-design.pdf` | 1 | independent vs coordinated timelines; scx_cohort design (queues, shared windows, enforcement) |
| `overlap.pdf` | 2 | first 80 ms of real traces under EEVDF and scx_cohort; how often all four workers run together |
| `efficiency.pdf` | 3 | CPU share and useful barrier work per arm; competitor throughput |
| `synchronization.pdf` | 4 | NAS CG completion rate and kernel CPU cost, active vs passive waiting; synthetic spin/block support |
| `tick-interaction.pdf` | 5 | tick enforcement vs boundary preemption with aligned and staggered ticks |
