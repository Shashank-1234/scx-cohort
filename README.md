# scx_cohort

## Overview

scx_cohort is a Linux `sched_ext` scheduler, written in eBPF, for a barrier-synchronized worker pool that shares CPUs with independent tenants.
It puts workers and tenants into two shared dispatch queues (DSQs), one for each task class, and orders each DSQ by weighted virtual time.
All CPUs compute alternating preference windows (worker window G, tenant window T; 10 ms each by default) from the same clock and select the preferred DSQ locally; a CPU dispatches from the other DSQ when the preferred DSQ is empty (work-conserving fallback).
scx_cohort does not reserve CPU shares, does not guarantee that workers run at the same time, and does not improve performance for all synchronization methods.

scx_cohort is derived from `scx_simple` in Linux `tools/sched_ext` (GPL-2.0; Copyright (c) 2022 Meta Platforms, Inc. and affiliates; Tejun Heo, David Vernet). The weighted virtual-time accounting and the loader structure come from `scx_simple`. Worker classification, preference windows, window enforcement and the statistics are new.

The design schematic is report Figure 1, [`final_report/figures/motivation-design.pdf`](final_report/figures/motivation-design.pdf).
Measured worker coordination (full-worker overlap from `sched_switch` traces) is report Figure 2, [`final_report/figures/overlap.pdf`](final_report/figures/overlap.pdf).

## Build and run

### Supported environment

| Component | Requirement |
|---|---|
| Host | macOS on Apple Silicon, [Homebrew](https://brew.sh), Python 3, `git`. Linux hosts, Intel Macs and CI runners are not supported. |
| VM manager | Lima 2.0 or later (`vz` backend). |
| Guest | Lima VM `ebpf-gang-sched`, defined in [`src/env/lima/ebpf-gang-sched.yaml`](src/env/lima/ebpf-gang-sched.yaml): Ubuntu 25.10 cloud image `release-20260703` (digest pinned), 6 vCPUs, 12 GiB memory, 60 GiB disk. |
| Guest kernel | `6.17.0-41-generic`. The demonstration, the CG harness and the trace collector stop on any other kernel. The pinned image boots `6.17.0-40-generic`, so step 2 installs `6.17.0-41`. |
| Network | `cloud-images.ubuntu.com`, `ports.ubuntu.com`, `github.com` (Linux v6.17 sources), `www.nas.nasa.gov` (NAS NPB). |

Run all commands from the repository root.

### 1. Install host tools and clone

```bash
brew install lima uv
git clone https://github.com/Shashank-1234/scx-cohort.git
cd scx-cohort
```

### 2. Set up the VM and build scx_cohort

```bash
make -C src/env setup
```

The first run takes approximately 15–30 min, mostly downloads. `setup` runs these targets in sequence. Each target can also run alone.

| Target | Function | Pass condition |
|---|---|---|
| `vm` | Creates and starts the Lima VM `ebpf-gang-sched`. | `limactl list` shows `Running`. |
| `kernel` | Installs `linux-image-6.17.0-41-generic` and restarts the VM, if the VM runs another kernel. The build generates its BPF type information from the running kernel, so this step comes before the build. | No `STOP` line. |
| `kernel-check` | Checks `sched_ext`, BPF, BTF, cgroup v2, kernel 6.12 or later, 6 CPUs. | Exit status 0. The `sched_ext` state is `disabled`. |
| `sync deps` | Copies `src/` to `/opt/gangsched/src` in the VM. Installs the packages pinned in [`src/env/apt-build.lock`](src/env/apt-build.lock). | No error. |
| `simple-build cohort-build` | Builds `scx_simple` and scx_cohort in the Linux v6.17 `tools/sched_ext` tree. Installs them in `/opt/gangsched/bin/`. | `== installed` and a SHA-256 line. |
| `cohort-sanity` | Builds the benchmarks into `/opt/gangsched/bin/p05/`. Loads scx_cohort for 10 s with workers and tenants. | `PASS: scx_cohort callback ran` |
| `workloads` | Downloads NAS NPB 3.4.3 (SHA-256 checked). Builds CG classes A and B with `gfortran -O3 -fopenmp` into `/opt/gangsched/workloads/npb/`. | `OK: NPB CG installed` |

Logs: `phases/P1_platform/runs/<UTC>_<stage>.log`. Target list: `make -C src/env help`.
Loader options: `limactl shell ebpf-gang-sched /opt/gangsched/bin/scx_cohort -h`.
The main options are `-G`/`-T` (window lengths in µs), `-m` (managed CPUs), `-n` (worker pool size), `-c` (worker task-name prefix), `-p` (worker TGID), `-b` (explicit boundary preemption), `-w` (windows off), `-o` (statistics file) and `-t` (trace file).

### Scheduler binary identity

The demonstration, the CG experiment and the trace collector load the new build, `/opt/gangsched/bin/scx_cohort`.
They check the kernel version and record the SHA-256 of the binary in each new result. They do not require a specific hash.
The reported results used the binary with SHA-256 `2845c8acbb03844c51d152d64fbb87d0d559b8073e1bc52f294c440f164d395d`. A new build can have a different hash.
Results from these commands are new reproductions. They are not the reported results, which are in [`final_report/data/`](final_report/data/).

## Demonstration

```bash
python3 experiments/demo-terminal/run.py --color
python3 experiments/demo-terminal/run.py --color --animate
```

The demonstration runs one workload (four spin-barrier workers and four tenants on CPUs 1–4) under EEVDF, then under scx_cohort.
It starts the VM if it is stopped, unloads scx_cohort, and returns the VM to its initial state.
Duration: approximately 1 min without `--animate`, approximately 130 s with `--animate`.
Output: `experiments/demo-terminal/results/<UTC>_terminal/`.

The live part runs the workload and shows per-second counters and the kernel `sched_ext` state.
It then records 2 s of `sched_switch` events for each scheduler and prints the first 80 ms of each trace as a CPU timeline.
With `--animate`, the host plays back these freshly recorded traces after the VM is restored. Playback is offline; it does not run the workload.

| Key or option | Function |
|---|---|
| Space | Pause or resume playback. |
| `n` | Pause and advance to the next `sched_switch` timestamp. |
| `q` | Stop the current capture and go to the next capture. |
| `--playback-speed S` | Trace seconds per wall-clock second. Default `0.05` (20 times slower than real time). |
| `--playback-limit L` | Maximum wall-clock seconds per capture, including pauses. Default `60`, maximum `90`. |

Playback needs an interactive terminal. Without a terminal, it shows only the final state of each capture.
To show a saved capture again without the VM:

```bash
python3 experiments/demo-terminal/view_trace.py --animate --checker src/env/guest/trace_check.py \
  experiments/demo-terminal/results/<UTC>_terminal/guest/traces/pair/eevdf \
  experiments/demo-terminal/results/<UTC>_terminal/guest/traces/pair/ctick
```

## Experimental reproduction

Procedure classes:

- **Smoke test**: one short repetition. It checks that the harness, binaries and VM work. Its numbers are not results.
- **Exploratory experiment**: an earlier matrix. It is not the experimental matrix of the final report.
- **Full reproduction**: the configuration that produced the report data, with all repetitions.
- **Figure regeneration**: report Figures 1–5 from the data supplied in [`final_report/data/`](final_report/data/). It does not use the VM.

Before a VM experiment, start the VM (`make -C src/env vm`). If an experiment stops with `STOP: VM CPUs 1-4 busy` (exit 30), the VM has not finished boot. Wait 1 min and run the command again.

### Synthetic benchmark

```bash
make -C src/env p10-smoke
```

Smoke test of the exploratory P10-01 matrix: one short run for each arm with the spin barrier, approximately 1–2 min.
Arms: workers alone (`A0`), EEVDF (`E`), `scx_simple` (`S`), shared-queue baseline (`Coff`, `-w`), scx_cohort (`Ctick`), historical `Ckick` (`-b -k`), a blocking-barrier run with wake preemption (`Cwake`, `-k`), and tenants alone (`C0`).
Configuration: `configs()` in [`src/harness/p10.py`](src/harness/p10.py).
Output: `experiments/2026-11-04_P10-01_cohort-eval/results/<UTC>_P10-01_smoke/`.

`make -C src/env p10-run` runs the full exploratory matrix (57 configurations, 3 repetitions, approximately 37 min per repetition). It is not the synthetic matrix of the final report.

The report's synthetic measurements come from the final synthetic harness, `SET=final` in [`src/env/p10.sh`](src/env/p10.sh) and [`src/env/final_synthetic.py`](src/env/final_synthetic.py), with blocks `aligned-spin`, `aligned-block`, `aligned-boundary` and `skew-spin` (`BLOCKS` in [`src/harness/final_support.py`](src/harness/final_support.py)).
This harness verifies the preserved binaries of the reported results, including a pre-fix control (`/opt/gangsched/final-controls/`), and a final manifest (`FINAL_MANIFEST`). This repository does not supply them, so this harness does not run from a fresh checkout.

### Trace capture

```bash
make -C src/env cohort-trace
```

Smoke test of the `sched_switch` trace collector ([`src/env/guest/cohort-trace.sh`](src/env/guest/cohort-trace.sh)) and checker ([`src/env/guest/trace_check.py`](src/env/guest/trace_check.py)) that produced the Figure 2 traces. It records EEVDF and scx_cohort and prints the trace checks. Output stays in the VM: `/opt/gangsched/results/task2/<run_id>/`. `metadata.json` of each arm records `binary_sha256`.

### NAS Conjugate Gradient

```bash
make -C src/env exp E=experiments/final/cg SMOKE=1
make -C src/env exp E=experiments/final/cg
```

Specification: [`experiments/final/cg/spec.json`](experiments/final/cg/spec.json). CG class B, 4 OpenMP threads on CPUs 1–4, `OMP_WAIT_POLICY=active` and `passive`. Arms: CG alone, tenants alone, CG with tenants under EEVDF, CG with tenants under scx_cohort.
`SMOKE=1` runs 1 repetition (approximately 3 min). Without `SMOKE=1`, the command runs the arms, 5 repetitions and seed of the report's CG measurements, with the new build.
Output: `experiments/final/cg/results/<UTC>[_smoke]/`, with raw data and `summary.md`/`summary.csv`. Each batch's `metadata.json` records `scheduler_sha256`. Column `normalized_completion_rate` is standalone completion time divided by contended completion time.

### Report figures

```bash
uv run --no-project --python 3.12 --with-requirements final_report/requirements.txt python final_report/make_figures.py
```

The script reads [`final_report/data/`](final_report/data/) and [`final_report/audit-supplement/results/`](final_report/audit-supplement/results/), and writes the five PDFs in [`final_report/figures/`](final_report/figures/).
The packages are pinned in [`final_report/requirements.txt`](final_report/requirements.txt). The figures use the Times New Roman font, which macOS supplies. On a host without this font, the PDFs differ from the committed files.

| File | Report figure | Content |
|---|---|---|
| [`motivation-design.pdf`](final_report/figures/motivation-design.pdf) | 1 | Design schematic (not measured). |
| [`overlap.pdf`](final_report/figures/overlap.pdf) | 2 | Worker coordination and full-worker overlap, EEVDF and scx_cohort. |
| [`efficiency.pdf`](final_report/figures/efficiency.pdf) | 3 | CPU share, computational efficiency and tenant throughput. |
| [`synchronization.pdf`](final_report/figures/synchronization.pdf) | 4 | CG normalized completion rate and CPU cost; synthetic spin and blocking barriers. |
| [`tick-interaction.pdf`](final_report/figures/tick-interaction.pdf) | 5 | Local tick enforcement and explicit boundary preemption, aligned and staggered ticks. |

### Reproduction status

| Procedure | Status |
|---|---|
| `setup` on a new VM | Not tested from a fresh checkout. The individual targets are tested on an existing VM. The kernel installation of the `kernel` target is not tested. On the existing VM, a new build gave the SHA-256 of the binary of the reported results. |
| Demonstration with the new build | Tested on an existing VM. |
| Synthetic smoke test (`p10-smoke`) | Tested on an existing VM. |
| Final synthetic harness (`SET=final`) | Not reproducible from this repository: requires the preserved binaries and the final manifest. |
| Trace capture (`cohort-trace`) | Tested on an existing VM. |
| CG smoke test with the new build | Tested on an existing VM. |
| CG full run | Not run with this command. The report's CG data come from the same arms, repetitions and seed. |
| Figure regeneration | Tested from a clean clone on macOS. |

## Repository structure

| Path | Contents |
|---|---|
| [`src/scheduler/scx_cohort/scx_cohort.bpf.c`](src/scheduler/scx_cohort/scx_cohort.bpf.c) | BPF scheduling policy. |
| [`src/scheduler/scx_cohort/scx_cohort.c`](src/scheduler/scx_cohort/scx_cohort.c) | User-space loader and options. |
| [`src/bench/`](src/bench/) | Synthetic benchmarks: barrier workers (spin, adaptive, block), CPU-bound tenants, user-space window simulator. |
| [`src/harness/`](src/harness/) | Experimental harness: spec runner ([`runner.sh`](src/harness/runner.sh)), CG measurement ([`cg_service.py`](src/harness/cg_service.py)), synthetic runner ([`p10.py`](src/harness/p10.py), [`final_support.py`](src/harness/final_support.py)), summaries ([`summarize.py`](src/harness/summarize.py)), workload adapters ([`workloads/`](src/harness/workloads/)). |
| [`src/env/Makefile`](src/env/Makefile) | Host-side targets for VM, build, validation and experiments. |
| [`src/env/guest/`](src/env/guest/) | Scripts that run in the VM: build, sanity check, kernel check, NPB setup, trace collection and trace checker. |
| [`src/env/lima/ebpf-gang-sched.yaml`](src/env/lima/ebpf-gang-sched.yaml) | VM configuration. |
| [`src/env/apt-build.lock`](src/env/apt-build.lock) | Pinned guest build packages. |
| [`experiments/demo-terminal/`](experiments/demo-terminal/) | Terminal demonstration ([`run.py`](experiments/demo-terminal/run.py)) and trace playback ([`view_trace.py`](experiments/demo-terminal/view_trace.py), [`observer.py`](experiments/demo-terminal/observer.py)). |
| [`experiments/final/cg/spec.json`](experiments/final/cg/spec.json) | CG experiment specification. |
| [`final_report/make_figures.py`](final_report/make_figures.py) | Figure-generation script for report Figures 1–5. |
| [`final_report/data/`](final_report/data/) | Experimental data for the figures: summary records, trace excerpts and exploratory assembly data. |
| [`final_report/audit-supplement/results/`](final_report/audit-supplement/results/) | Per-capture worker assembly data. |
| [`final_report/figures/`](final_report/figures/) | Generated report figures (PDF). |
