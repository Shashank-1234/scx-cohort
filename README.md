# scx_cohort

scx_cohort is a Linux `sched_ext` scheduler, written in eBPF, for a barrier-synchronized worker pool that shares CPUs with independent tenants.
It puts workers and tenants into two shared dispatch queues (DSQs), one for each task class, and orders each DSQ by weighted virtual time.
All CPUs compute alternating preference windows (worker window G, tenant window T; 10 ms each by default) from the same clock. Each CPU selects the preferred DSQ locally and dispatches from the other DSQ when the preferred DSQ is empty (work-conserving fallback).
scx_cohort does not reserve CPU shares, does not guarantee that workers run at the same time, and does not improve performance for all synchronization methods.

## Supported environment

| Component | Requirement |
|---|---|
| Host | macOS on Apple Silicon, [Homebrew](https://brew.sh), Python 3, `git`. Linux hosts, Intel Macs and CI runners are not supported. |
| VM | Lima 2.0 or later (`vz` backend). VM `ebpf-gang-sched` ([`src/env/lima/ebpf-gang-sched.yaml`](src/env/lima/ebpf-gang-sched.yaml)): Ubuntu 25.10, 6 vCPUs, 12 GiB memory, 60 GiB disk. |
| Guest kernel | `6.17.0-41-generic`. The demonstration, the CG harness and the trace collector stop on any other kernel. The pinned image boots `6.17.0-40-generic`; `setup` installs `6.17.0-41`. |
| Network | `cloud-images.ubuntu.com`, `ports.ubuntu.com`, `github.com` (Linux v6.17 sources), `www.nas.nasa.gov` (NAS NPB). |

Limitation: `setup` on a new VM, including the kernel installation, is not tested from a fresh checkout. Each target is tested on an existing VM.

## Install and build

Run all commands from the repository root.

```bash
brew install lima uv
git clone https://github.com/Shashank-1234/scx-cohort.git
cd scx-cohort
make -C src/env setup
```

`setup` creates the VM, installs kernel 6.17.0-41, builds `scx_simple` and scx_cohort, loads scx_cohort for a 10 s check (`PASS: scx_cohort callback ran`), and builds NAS CG. The first run takes approximately 15–30 min.
Each step is also a separate target: `vm`, `kernel`, `kernel-check`, `sync`, `deps`, `simple-build`, `cohort-build`, `cohort-sanity`, `workloads`. List: `make -C src/env help`.
Loader options: `limactl shell ebpf-gang-sched /opt/gangsched/bin/scx_cohort -h`.

## Demonstration

```bash
python3 experiments/demo-terminal/run.py --color
python3 experiments/demo-terminal/run.py --color --animate
```

The demonstration runs four spin-barrier workers and four tenants on CPUs 1–4, first under EEVDF, then under scx_cohort. It prints live counters, 80 ms CPU timelines from `sched_switch` traces, and cleanup checks. It starts the VM if it is stopped, unloads scx_cohort, and returns the VM to its initial state. Duration: approximately 1 min; approximately 130 s with `--animate`.
With `--animate`, the host plays back the freshly recorded traces after the VM is restored. Playback is offline and needs an interactive terminal.

| Key or option | Function |
|---|---|
| Space | Pause or resume playback. |
| `n` | Pause and advance to the next `sched_switch` timestamp. |
| `q` | Stop the current capture and go to the next capture. |
| `--playback-speed S` | Trace seconds per wall-clock second (default `0.05`, 20 times slower than real time). |
| `--playback-limit L` | Maximum wall-clock seconds per capture, including pauses (default `60`, maximum `90`). |

## Repository navigation

| Path | Contents |
|---|---|
| [`src/scheduler/scx_cohort/`](src/scheduler/scx_cohort/) | BPF policy ([`scx_cohort.bpf.c`](src/scheduler/scx_cohort/scx_cohort.bpf.c)) and loader ([`scx_cohort.c`](src/scheduler/scx_cohort/scx_cohort.c)). |
| [`src/bench/`](src/bench/) | Synthetic benchmarks: barrier workers, CPU-bound tenants, user-space window simulator. |
| [`src/harness/`](src/harness/) | Experimental harness and workload adapters. |
| [`src/env/`](src/env/) | Host targets ([`Makefile`](src/env/Makefile)), guest scripts ([`guest/`](src/env/guest/)), VM configuration ([`lima/`](src/env/lima/)). |
| [`experiments/demo-terminal/`](experiments/demo-terminal/) | Terminal demonstration ([`run.py`](experiments/demo-terminal/run.py)) and trace playback ([`view_trace.py`](experiments/demo-terminal/view_trace.py), [`observer.py`](experiments/demo-terminal/observer.py)). |
| [`experiments/README.md`](experiments/README.md) | Experimental reproduction, binary provenance and reproduction status. |
| [`final_report/README.md`](final_report/README.md) | Figure regeneration, figure descriptions and input data. |

## Attribution

scx_cohort is derived from `scx_simple` in Linux `tools/sched_ext` (GPL-2.0; Copyright (c) 2022 Meta Platforms, Inc. and affiliates; Tejun Heo, David Vernet). The weighted virtual-time accounting and the loader structure come from `scx_simple`. Worker classification, preference windows, window enforcement and the statistics are new.
The CG workload is NAS Parallel Benchmarks 3.4.3 (NASA Advanced Supercomputing Division). `setup` downloads it; this repository does not redistribute it.
