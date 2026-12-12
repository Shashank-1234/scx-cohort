# Terminal demo

Requires Python 3, Lima VM `ebpf-gang-sched`, Linux `6.17.0-41-generic`, and the
prepared benchmark/control binaries under `/opt/gangsched` (hashes checked).

```sh
python3 experiments/demo-terminal/run.py --color
python3 experiments/demo-terminal/run.py --color --animate
```

Animation replays freshly validated kernel traces after clean unload and VM
restoration. Space pauses/resumes, `n` steps one switch timestamp, `q` skips ahead.
Orange workers, cyan tenants; overlap uses exact timestamps, not display cells.
Untraced throughput and trace captures remain separate. Playback has no wall-clock limit, including pauses.
Saved-evidence validation scripts require local captures; data and reports are not included.
