#!/usr/bin/env bash
# Independent sched_switch smoke; no scheduler builds or BPF instrumentation.
# Capture in a private tracefs instance. Only owned PIDs/SHM/instance are cleaned.
# Host entry point: experiments/final/task2/capture.sh (also pulls failed attempts).
set -euo pipefail
G=/opt/gangsched; B=$G/bin/p05; T=/sys/kernel/tracing
S=${COHORT_BINARY:-$G/bin/scx_cohort}
CHECK=${TRACE_CHECK:-$G/src/env/guest/trace_check.py}
reported=2845c8acbb03844c51d152d64fbb87d0d559b8073e1bc52f294c440f164d395d # binary of the reported results
boot=${BOOT_CONDITION:-aligned}
trace_arms=${TRACE_ARMS:-"eevdf ctick"}
trace_warmup=${TRACE_WARMUP:-3}
[[ $boot == aligned || $boot == skewed ]]
for a in $trace_arms; do [[ $a == eevdf || $a == ctick || $a == boundary ]] || exit 2; done
run_id=${RUN_ID:-$(date -u +%Y%m%dT%H%M%SZ)_$(cat /proc/sys/kernel/random/uuid | cut -c1-8)}
[[ $run_id =~ ^[A-Za-z0-9_-]+$ ]]
out=${OUT_ROOT:-$G/results/task2}/$run_id
mkdir -p "$(dirname "$out")"; mkdir "$out" # Never overwrite a run.
SPID= WPID= CPID= instance= instance_created=0
shm_w=/dev/shm/t2_${run_id}_w; shm_c=/dev/shm/t2_${run_id}_c
state() { cat /sys/kernel/sched_ext/state; }
stop_owned() {
  local p
  for p in $WPID $CPID; do kill -KILL "$p" 2>/dev/null || true; done
  for p in $WPID $CPID; do wait "$p" 2>/dev/null || true; done
  WPID= CPID=
  if [[ -n $SPID ]]; then
    kill -INT "$SPID" 2>/dev/null || true
    for _ in {1..40}; do kill -0 "$SPID" 2>/dev/null || break; sleep .1; done
    if kill -0 "$SPID" 2>/dev/null; then
      echo 'FAIL: loader did not stop gracefully' >&2
      kill -KILL "$SPID" 2>/dev/null || true
    fi
    wait "$SPID" 2>/dev/null || true; SPID=
  fi
  rm -f "$shm_w" "$shm_c"
}
restore_helper_event() {
  # Loading a program containing bpf_printk can auto-enable this root event,
  # even when its runtime debug flag is false. Restore only that known side effect.
  [[ -f $out/global-before-set_event.txt ]] || return 0
  if ! grep -qx 'bpf_trace:bpf_trace_printk' "$out/global-before-set_event.txt"; then
    if [[ -f $T/events/bpf_trace/bpf_trace_printk/enable ]]; then
      cat "$T/events/bpf_trace/bpf_trace_printk/enable" >> "$out/helper-event-before-restore.txt"
      echo 0 > "$T/events/bpf_trace/bpf_trace_printk/enable"
    fi
  fi
}
cleanup() {
  rc=$?; trap - EXIT INT TERM HUP; set +e
  if [[ $instance_created == 1 && -d $instance ]]; then
    echo 0 > "$instance/tracing_on"
    echo 0 > "$instance/events/sched/sched_switch/enable"
    echo 0 > "$instance/events/timer/hrtimer_expire_entry/enable"
  fi
  stop_owned
  restore_helper_event
  [[ $instance_created != 1 || ! -d $instance ]] || rmdir "$instance"
  echo "exit=$rc sched_ext=$(state) private_instance_removed=$([[ ! -d $instance ]] && echo yes || echo no)" | tee "$out/cleanup.txt"
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP
[[ $(state) == disabled ]] || { echo 'STOP: scheduler already active'; exit 21; }
[[ -x $S ]] || { echo "STOP: no scheduler binary $S"; exit 22; }
actual=$(sha256sum "$S" | cut -d' ' -f1)
echo "scheduler $S sha256 $actual ($([[ $actual == "$reported" ]] && echo 'binary of the reported results' || echo 'new build, not the binary of the reported results'))"
[[ $(uname -r) == 6.17.0-41-generic ]] || { echo 'STOP: unexpected kernel'; exit 23; }
if [[ $boot == skewed ]]; then
  grep -qw skew_tick=1 /proc/cmdline || { echo 'STOP: expected skewed boot'; exit 24; }
else
  ! grep -qw skew_tick=1 /proc/cmdline || { echo 'STOP: expected aligned boot'; exit 24; }
fi
[[ -x $B/barrier && -x $B/competitor ]]
command -v trace-cmd > "$out/trace-cmd.path"
[[ -d $T/instances ]] || { echo 'STOP: tracefs instances unavailable'; exit 25; }
# Snapshot global settings to prove no root trace configuration changes.
for f in tracing_on trace_clock tracing_cpumask buffer_size_kb current_tracer set_event; do
  cat "$T/$f" > "$out/global-before-${f}.txt"
done
instance=$T/instances/t2_${run_id}; mkdir "$instance"; instance_created=1
echo 0 > "$instance/tracing_on"
echo mono > "$instance/trace_clock"
echo 16384 > "$instance/buffer_size_kb"
echo 1e > "$instance/tracing_cpumask"
echo 1 > "$instance/events/sched/sched_switch/enable"
echo 1 > "$instance/events/timer/hrtimer_expire_entry/enable"
# Preserve implementation and environment with each run.
cp "$CHECK" "$out/trace_check.py"
cp /opt/gangsched/src/env/guest/cohort-trace.sh "$out/cohort-trace.sh"
uname -a > "$out/kernel.txt"; cat /proc/cmdline > "$out/cmdline.txt"
lscpu > "$out/topology.txt"; cat /proc/cpuinfo > "$out/cpuinfo.txt"
trace-cmd report -h > "$out/trace-cmd-help.txt" 2>&1 || true
sha256sum "$S" "$B/barrier" "$B/competitor" "$CHECK" > "$out/SHA256SUMS"
iters=${ITERS:-105000} # Historical fallback; fixed identical work in both smoke arms.
for arm in $trace_arms; do
  armout=$out/$arm; mkdir "$armout"
  [[ $(state) == disabled ]]
  flags=()
  if [[ $arm != eevdf ]]; then
    flags=(-m 1-4 -G 10000 -T 10000)
    [[ $arm != boundary ]] || flags+=(-b)
    "$S" "${flags[@]}" > "$armout/loader.out" 2> "$armout/loader.err" < /dev/null & SPID=$!
    for _ in {1..40}; do [[ $(state) == enabled ]] && break; sleep .1; done
    [[ $(state) == enabled ]] || { cat "$armout/loader.err"; exit 26; }
  fi
  "$B/competitor" --threads 4 --cpus 1-4 --shm "$shm_c" > "$armout/competitor.out" 2>&1 < /dev/null & CPID=$!
  "$B/barrier" --threads 4 --cpus 1-4 --mode spin --iters "$iters" --shm "$shm_w" > "$armout/worker.out" 2>&1 < /dev/null & WPID=$!
  sleep "$trace_warmup" # Warm-up, outside analysis interval.
  python3 - "$armout" "$WPID" "$CPID" "$arm" "$S" "$instance" "$iters" "$boot" "$trace_warmup" <<'PY'
import hashlib,json,os,pathlib,platform,sys
out,wp,cp,arm,binary,instance,iters,boot,warmup=sys.argv[1:]; out=pathlib.Path(out); base=pathlib.Path('/sys/kernel/sched_ext')
def threads(pid,prefix):
    rows=[]
    for task in sorted(pathlib.Path('/proc',pid,'task').iterdir()):
        comm=(task/'comm').read_text().strip()
        if comm.startswith(prefix):
            status=(task/'status').read_text()
            mask=next(s.split(':',1)[1].strip() for s in status.splitlines() if s.startswith('Cpus_allowed_list:'))
            assert mask=='1-4',(task,mask)
            rows.append({'tid':int(task.name),'comm':comm,'cpus_allowed_list':mask})
    assert len(rows)==4,rows
    return rows
workers,competitors=threads(wp,'p05w'),threads(cp,'p05c')
ops=next((p.read_text().strip() for p in (base/'root/ops',base/'root_ops') if p.exists()),'')
meta={'schema':'cohort-switch-v2','arm':arm,'boot_condition':boot,'cpus':[1,2,3,4],
      'worker_tids':[r['tid'] for r in workers],'competitor_tids':[r['tid'] for r in competitors],
      'workers':workers,'competitors':competitors,'worker_tgid':int(wp),'competitor_tgid':int(cp),
      'kernel':platform.release(),'cmdline':pathlib.Path('/proc/cmdline').read_text().strip(),
      'binary_path':binary,'binary_sha256':hashlib.sha256(pathlib.Path(binary).read_bytes()).hexdigest(),
      'scheduler_flags':[] if arm=='eevdf' else ['-m','1-4','-G','10000','-T','10000']+(['-b'] if arm=='boundary' else []),
      'scheduler_state_at_capture':(base/'state').read_text().strip(),'scheduler_ops':ops,
      'workload':{'mode':'spin','threads':4,'competitor_threads':4,'iters':int(iters),'warmup_s':float(warmup),'requested_analysis_s':2},
      'clock':{'selected':'mono','available':pathlib.Path(instance,'trace_clock').read_text().strip(),
               'clocksource':pathlib.Path('/sys/devices/system/clocksource/clocksource0/current_clocksource').read_text().strip(),
               'timestamp_export_quantum_ns':1,'export':'trace-cmd report -t -r sched_switch'},
      'phase':{'verified':False,'reason':'No independent mapping from scx_bpf_now scheduler clock/window origin to trace_clock=mono was established. Switch fitting is prohibited.'},
      'capture_bounds':{'source':'T2_RECORD_BEGIN, T2_ANALYSIS_BEGIN, T2_ANALYSIS_END, T2_RECORD_END trace markers; exact ns saved in bounds.json'},
      'frequency':{}}
for cpu in meta['cpus']:
    fields={}
    for key in ('scaling_governor','scaling_cur_freq'):
        p=pathlib.Path(f'/sys/devices/system/cpu/cpu{cpu}/cpufreq',key)
        fields[key]=p.read_text().strip() if p.exists() else 'unavailable'
    meta['frequency'][str(cpu)]=fields
(out/'metadata.json').write_text(json.dumps(meta,indent=2)+'\n')
PY
  echo > "$instance/trace"
  echo 1 > "$instance/tracing_on"
  # One writer migrates causally across CPUs: trace mono timestamps must fit
  # independent monotonic syscall brackets on every measured CPU.
  python3 - "$instance/trace_marker" "$armout/clock-checks.json" <<'PY'
import json,os,sys,time
checks=[]
with open(sys.argv[1],'w',buffering=1) as f:
    os.sched_setaffinity(0,{1}); f.write('T2_RECORD_BEGIN\n')
    for seq in range(16):
        cpu=seq%4+1; os.sched_setaffinity(0,{cpu})
        before=time.monotonic_ns(); f.write(f'T2_CLOCK {seq}\n'); after=time.monotonic_ns()
        checks.append({'seq':seq,'cpu':cpu,'mono_before_ns':before,'mono_after_ns':after})
    time.sleep(.2)
    f.write('T2_ANALYSIS_BEGIN\n'); time.sleep(2); f.write('T2_ANALYSIS_END\n')
    time.sleep(.2); f.write('T2_RECORD_END\n')
open(sys.argv[2],'w').write(json.dumps(checks,indent=2)+'\n')
PY
  echo 0 > "$instance/tracing_on"
  cat /sys/kernel/sched_ext/state > "$armout/state-after-capture.txt"
  [[ $(state) == "$([[ $arm != eevdf ]] && echo enabled || echo disabled)" ]]
  kill -0 "$WPID"; kill -0 "$CPID"
  python3 - "$armout" <<'PYEND'
import json,pathlib,sys
out=pathlib.Path(sys.argv[1]); meta=json.loads((out/'metadata.json').read_text()); rows=[]
for tid in meta['worker_tids']+meta['competitor_tids']:
    p=pathlib.Path('/proc',str(tid)); rows.append({'tid':tid,'comm':(p/'comm').read_text().strip()})
(out/'threads-after-capture.json').write_text(json.dumps(rows,indent=2)+'\n')
PYEND
  python3 - "$instance" "$armout" <<'PY'
import json,pathlib,sys
instance,out=map(pathlib.Path,sys.argv[1:]); data={}
for cpu in range(1,5):
    text=(instance/f'per_cpu/cpu{cpu}/stats').read_text()
    (out/f'cpu{cpu}-stats.txt').write_text(text)
    data[str(cpu)]={k.strip():int(v.strip()) if v.strip().isdigit() else v.strip() for k,v in (s.split(':',1) for s in text.splitlines() if ':' in s)}
(out/'loss.json').write_text(json.dumps(data,indent=2)+'\n')
for name in ('trace_clock','tracing_cpumask','buffer_size_kb'):
    (out/f'{name}.txt').write_text((instance/name).read_text())
PY
  trace-cmd extract -k -B "${instance##*/}" -o "$armout/trace.dat" > "$armout/extract.log" 2>&1
  trace-cmd report -t -r sched_switch -i "$armout/trace.dat" > "$armout/trace.txt" 2> "$armout/report.err"
  python3 - "$CHECK" "$armout" <<'PY'
import importlib.util,json,pathlib,sys
spec=importlib.util.spec_from_file_location('checker',sys.argv[1]); module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
p=pathlib.Path(sys.argv[2]); _,markers,_=module.load_events(p/'trace.txt')
(p/'bounds.json').write_text(json.dumps(module.bounds_from_markers(markers),indent=2)+'\n')
PY
  stop_owned
  echo "$arm unloaded: $(state)" | tee "$armout/unload.txt"
  [[ $(state) == disabled ]]
  python3 "$CHECK" "$armout" --output "$armout/metrics.json"
  echo "PASS $arm capture=$armout"
done
restore_helper_event
for f in tracing_on trace_clock tracing_cpumask buffer_size_kb current_tracer set_event; do
  cat "$T/$f" > "$out/global-after-${f}.txt"
  if ! cmp -s "$out/global-before-${f}.txt" "$out/global-after-${f}.txt"; then
    [[ $f == buffer_size_kb ]] || { echo "FAIL global setting changed: $f"; exit 1; }
    python3 - "$out" <<'PYBUFFER'
import json,os,pathlib,re,sys
out=pathlib.Path(sys.argv[1]);before=(out/'global-before-buffer_size_kb.txt').read_text().strip();after=(out/'global-after-buffer_size_kb.txt').read_text().strip()
m=re.fullmatch(r'(\d+) \(expanded: (\d+)\)',before)
assert m and after.isdigit(),(before,after)
allowance=os.sysconf('SC_PAGE_SIZE')//1024
assert 0<=int(after)-int(m[2])<=allowance,(before,after,allowance)
(out/'kernel-lazy-buffer-allocation.json').write_text(json.dumps({'before':before,'after':after,'configured_default_kb':int(m[2]),'page_rounding_allowance_kb':allowance,'reason':'kernel lazy default buffer allocated during trace-cmd extraction; persistent configuration unchanged'},indent=2)+'\n')
PYBUFFER
  fi
done
echo 'PASS global configured trace settings preserved; kernel lazy allocation recorded if present' > "$out/global-restoration.txt"
echo "EVIDENCE_DIR=$out"
