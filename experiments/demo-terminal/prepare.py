"""Build demo-only collector derivative, leaving canonical/frozen source untouched."""
from pathlib import Path
import difflib
ROOT=Path(__file__).resolve().parents[2]
def collector():
 original=(ROOT/'src/env/guest/cohort-trace.sh').read_text();s=original
 replacements={
  'echo 1e > "$instance/tracing_cpumask"':'echo 1f > "$instance/tracing_cpumask" # CPU0 carries bounds; workload analysis remains1-4',
  'cp /opt/gangsched/src/env/guest/cohort-trace.sh "$out/cohort-trace.sh"':'cp "$0" "$out/cohort-trace.sh"',
  "    time.sleep(.2)\n    f.write('T2_ANALYSIS_BEGIN": "    os.sched_setaffinity(0,{0}) # clock probes finished; guard/analysis controls CPU0\n    time.sleep(.2)\n    f.write('T2_ANALYSIS_BEGIN",
  '  sleep "$trace_warmup" # Warm-up, outside analysis interval.':'''  # Workers reset affinity in their binaries; rebind only their join/main TIDs.
  python3 - "$WPID" "$CPID" <<'PINAUDIT'
import os,pathlib,sys,time
for pid,prefix in zip(map(int,sys.argv[1:]),['p05w','p05c']):
    deadline=time.monotonic()+5
    while True:
        tids=[int(p.name) for p in pathlib.Path('/proc',str(pid),'task').iterdir() if (p/'comm').read_text().startswith(prefix)]
        if len(tids)==4:break
        assert time.monotonic()<deadline;time.sleep(.01)
    os.sched_setaffinity(pid,{0})
    assert all(os.sched_getaffinity(t)=={1,2,3,4} for t in tids)
PINAUDIT
  sleep "$trace_warmup" # Warm-up, outside analysis interval.''',
  "workers,competitors=threads(wp,'p05w'),threads(cp,'p05c')": """workers,competitors=threads(wp,'p05w'),threads(cp,'p05c')
controls={'collector_shell':os.getppid(),'worker_main':int(wp),'competitor_main':int(cp)}
for task in pathlib.Path('/proc').iterdir():
    if not task.name.isdigit():continue
    try:
        if os.readlink(task/'exe')==binary:
            for td in (task/'task').iterdir():controls['loader_'+td.name]=int(td.name)
    except (FileNotFoundError,PermissionError,ProcessLookupError):pass
control_rows={key:{'tid':pid,'affinity':sorted(os.sched_getaffinity(pid))} for key,pid in controls.items()}
assert all(x['affinity']==[0] for x in control_rows.values()),control_rows
(out/'control-affinity.json').write_text(json.dumps(control_rows,indent=2)+'\\n')""",
 }
 for before,after in replacements.items():
  assert s.count(before)==1,before;s=s.replace(before,after)
 return s,''.join(difflib.unified_diff(original.splitlines(True),s.splitlines(True),fromfile='canonical/cohort-trace.sh',tofile='demo/cohort-trace.sh'))
if __name__=='__main__':
 import sys
 out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True);s,patch=collector();(out/'cohort-trace-demo.sh').write_text(s);(out/'collector.patch').write_text(patch)
