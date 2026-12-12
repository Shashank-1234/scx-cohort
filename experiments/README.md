# Experimental reproduction

This document describes the experiments of scx_cohort: setup details, binary provenance, procedures, configurations, output paths and reproduction status.
Installation and the demonstration are in the [root README](../README.md). Figure regeneration is in [`final_report/README.md`](../final_report/README.md).
Run all commands from the repository root.

## Setup targets

`make -C src/env setup` runs these targets in sequence. Each target can also run alone.

| Target | Function | Pass condition |
|---|---|---|
| `vm` | Creates and starts the Lima VM `ebpf-gang-sched` from the Ubuntu 25.10 cloud image `release-20260703` (digest pinned). | `limactl list` shows `Running`. |
| `kernel` | Installs `linux-image-6.17.0-41-generic` and restarts the VM, if the VM runs another kernel. The build generates its BPF type information from the running kernel, so this step comes before the build. If `apt-get` waits for a lock, automatic updates are running after first boot. | No `STOP` line. |
| `kernel-check` | Checks `sched_ext`, BPF, BTF, cgroup v2, kernel 6.12 or later, 6 CPUs. | Exit status 0. The `sched_ext` state is `disabled`. |
| `sync deps` | Copies `src/` to `/opt/gangsched/src` in the VM. Installs the packages pinned in [`src/env/apt-build.lock`](../src/env/apt-build.lock). | No error. |
| `simple-build cohort-build` | Builds `scx_simple` and scx_cohort in the Linux v6.17 `tools/sched_ext` tree. Installs them in `/opt/gangsched/bin/`. | `== installed` and a SHA-256 line. |
| `cohort-sanity` | Builds the benchmarks into `/opt/gangsched/bin/p05/`. Loads scx_cohort for 10 s with workers and tenants. | `PASS: scx_cohort callback ran` |
| `workloads` | Downloads NAS NPB 3.4.3 (SHA-256 checked). Builds CG classes A and B with `gfortran -O3 -fopenmp` into `/opt/gangsched/workloads/npb/`. | `OK: NPB CG installed` |

Logs: `phases/P1_platform/runs/<UTC>_<stage>.log`.
Main loader options: `-G`/`-T` (window lengths in µs), `-m` (managed CPUs), `-n` (worker pool size), `-c` (worker task-name prefix), `-p` (worker TGID), `-b` (explicit boundary preemption), `-w` (windows off), `-o` (statistics file), `-t` (trace file).

## Scheduler binary identity

The demonstration, the CG experiment and the trace collector load the new build, `/opt/gangsched/bin/scx_cohort`.
They check the kernel version and record the SHA-256 of the binary in each new result. They do not require a specific hash.
The reported results used the binary with SHA-256 `2845c8acbb03844c51d152d64fbb87d0d559b8073e1bc52f294c440f164d395d`. A new build can have a different hash.
Results from these commands are new reproductions. They are not the reported results, which are in [`final_report/data/`](../final_report/data/).

## Procedure classes

- **Smoke test**: one short repetition. It checks that the harness, binaries and VM work. Its numbers are not results.
- **Exploratory experiment**: an earlier matrix. It is not the experimental matrix of the final report.
- **Full reproduction**: the configuration that produced the report data, with all repetitions.
- **Figure regeneration**: report Figures 1–5 from supplied data. See [`final_report/README.md`](../final_report/README.md).

Before a VM experiment, start the VM (`make -C src/env vm`). If an experiment stops with `STOP: VM CPUs 1-4 busy` (exit 30), the VM has not finished boot. Wait 1 min and run the command again.

## Synthetic benchmark

```bash
make -C src/env p10-smoke
```

Smoke test of the exploratory P10-01 matrix: one short run for each arm with the spin barrier, approximately 1–2 min.
Arms: workers alone (`A0`), EEVDF (`E`), `scx_simple` (`S`), shared-queue baseline (`Coff`, `-w`), scx_cohort (`Ctick`), historical `Ckick` (`-b -k`), a blocking-barrier run with wake preemption (`Cwake`, `-k`), and tenants alone (`C0`).
Configuration: `configs()` in [`src/harness/p10.py`](../src/harness/p10.py).
Output: `experiments/2026-11-04_P10-01_cohort-eval/results/<UTC>_P10-01_smoke/`.

`make -C src/env p10-run` runs the full exploratory matrix (57 configurations, 3 repetitions, approximately 37 min per repetition). It is not the synthetic matrix of the final report.

The report's synthetic measurements come from the final synthetic harness, `SET=final` in [`src/env/p10.sh`](../src/env/p10.sh) and [`src/env/final_synthetic.py`](../src/env/final_synthetic.py), with blocks `aligned-spin`, `aligned-block`, `aligned-boundary` and `skew-spin` (`BLOCKS` in [`src/harness/final_support.py`](../src/harness/final_support.py)).
This harness verifies the preserved binaries of the reported results, including a pre-fix control (`/opt/gangsched/final-controls/`), and a final manifest (`FINAL_MANIFEST`). This repository does not supply them, so this harness does not run from a fresh checkout.

## Trace capture

```bash
make -C src/env cohort-trace
```

Smoke test of the `sched_switch` trace collector ([`src/env/guest/cohort-trace.sh`](../src/env/guest/cohort-trace.sh)) and checker ([`src/env/guest/trace_check.py`](../src/env/guest/trace_check.py)) that produced the Figure 2 traces. It records EEVDF and scx_cohort and prints the trace checks.
Output stays in the VM: `/opt/gangsched/results/task2/<run_id>/`. `metadata.json` of each arm records `binary_sha256`.

## NAS Conjugate Gradient

```bash
make -C src/env exp E=experiments/final/cg SMOKE=1
make -C src/env exp E=experiments/final/cg
```

Specification: [`final/cg/spec.json`](final/cg/spec.json). CG class B, 4 OpenMP threads on CPUs 1–4, `OMP_WAIT_POLICY=active` and `passive`. Arms: CG alone, tenants alone, CG with tenants under EEVDF, CG with tenants under scx_cohort.
`SMOKE=1` runs 1 repetition (approximately 3 min). Without `SMOKE=1`, the command runs the arms, 5 repetitions and seed of the report's CG measurements, with the new build.
Output: `experiments/final/cg/results/<UTC>[_smoke]/`, with raw data and `summary.md`/`summary.csv`. Each batch's `metadata.json` records `scheduler_sha256`. Column `normalized_completion_rate` is standalone completion time divided by contended completion time.

## Demonstration output

Output: `experiments/demo-terminal/results/<UTC>_terminal/`. To play back a saved capture again without the VM:

```bash
python3 experiments/demo-terminal/view_trace.py --animate --checker src/env/guest/trace_check.py \
  experiments/demo-terminal/results/<UTC>_terminal/guest/traces/pair/eevdf \
  experiments/demo-terminal/results/<UTC>_terminal/guest/traces/pair/ctick
```

Playback has no wall-clock limit by default. Space pauses/resumes, `n` steps, and `q` skips the current capture. Use `--wall-limit` for an optional timeout.

Without an interactive terminal, playback shows only the final state of each capture.

## Reproduction status

| Procedure | Status |
|---|---|
| `setup` on a new VM | Tested from a fresh clone on a new VM, including the kernel installation. Not tested on a host without Homebrew, Lima or uv, or with an empty Lima image cache. The new build had a different SHA-256 from the binary of the reported results. |
| Demonstration with the new build | Tested on a new VM, with and without `--animate`. |
| Synthetic smoke test (`p10-smoke`) | Tested on a new VM. |
| Final synthetic harness (`SET=final`) | Not reproducible from this repository: requires the preserved binaries and the final manifest. |
| Trace capture (`cohort-trace`) | Tested on a new VM. |
| CG smoke test with the new build | Tested on a new VM. |
| CG full run | Not run with this command. The report's CG data come from the same arms, repetitions and seed. |
| Figure regeneration | Tested from a clean clone on macOS. See [`final_report/README.md`](../final_report/README.md). |

## Experimental harness files

| Path | Contents |
|---|---|
| [`src/harness/runner.sh`](../src/harness/runner.sh) | Guest-side specification runner. |
| [`src/harness/cg_service.py`](../src/harness/cg_service.py) | CG measurement. |
| [`src/harness/p10.py`](../src/harness/p10.py), [`src/harness/final_support.py`](../src/harness/final_support.py) | Synthetic runner. |
| [`src/harness/summarize.py`](../src/harness/summarize.py) | Result summaries. |
| [`src/harness/workloads/`](../src/harness/workloads/) | Workload adapters. |
| [`src/env/guest/`](../src/env/guest/) | Guest scripts: build, sanity check, kernel check, NPB setup, trace collection and trace checker. |
| [`src/env/apt-build.lock`](../src/env/apt-build.lock) | Pinned guest build packages. |
| [`final/cg/spec.json`](final/cg/spec.json) | CG experiment specification. |
