#!/usr/bin/env bash
set -euo pipefail
D=${1:?}; cd "$D"; export PYTHONUNBUFFERED=1
[[ $(taskset -pc $$) == *': 0' ]]
T=/sys/kernel/tracing
cp "$T/set_event" root-events.before
cat /proc/cmdline > cmdline.before
systemctl is-active k3s > k3s.before || true
print_event=$(cat "$T/events/bpf_trace/bpf_trace_printk/enable")
cleanup(){
 rc=$?;trap - EXIT INT TERM HUP;set +e
 echo "$print_event" > "$T/events/bpf_trace/bpf_trace_printk/enable"
 cmp root-events.before "$T/set_event" || rc=1
 cmp cmdline.before /proc/cmdline || rc=1
 systemctl is-active k3s > k3s.after || true
 cmp k3s.before k3s.after || rc=1
 [[ $(cat /sys/kernel/sched_ext/state) == disabled ]] || rc=1
 echo "CLEANUP rc=$rc state=$(cat /sys/kernel/sched_ext/state) boot/services/root-events unchanged"
 exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP
[[ $(cat /sys/kernel/sched_ext/state) == disabled ]]
echo '=== 1. IDENTICAL WORKLOADS / LIVE UNTRACED SERVICE AND WORK ==='
python3 throughput.py "$D/throughput" &
TPUTPID=$!; echo "$TPUTPID" > child.pid
wait "$TPUTPID"
echo '=== 2. SEPARATE TRACE CAPTURES / IMMEDIATE TERMINAL RECONSTRUCTION ==='
OUT_ROOT="$D/traces" RUN_ID=pair TRACE_ARMS='eevdf ctick' BOOT_CONDITION=aligned TRACE_WARMUP=2 ITERS=10140 COHORT_BINARY=/opt/gangsched/final-controls/corrected TRACE_CHECK="$D/trace_check.py" bash "$D/cohort-trace-demo.sh" > "$D/trace-collector.log" 2>&1 & TRACEPID=$!
echo "$TRACEPID" > child.pid
# No extra monitor on1-4; wait for capture completion onCPU0.
wait "$TRACEPID" || { cat "$D/trace-collector.log";exit 1; }
python3 view_trace.py --checker "$D/trace_check.py" ${DEMO_COLOR:+--color} "$D/traces/pair/eevdf" "$D/traces/pair/ctick"
echo '=== 3. CLEAN UNLOAD ==='
cat "$D/traces/pair/ctick/loader.err"
[[ $(cat /sys/kernel/sched_ext/state) == disabled ]]
grep -q 'EXIT: unregistered from user space' "$D/traces/pair/ctick/loader.err"
python3 - <<'PY'
import pathlib,os,json
left=[]
for p in pathlib.Path('/proc').iterdir():
 if p.name.isdigit():
  try:
   if os.readlink(p/'exe').startswith(('/opt/gangsched/bin/p05/','/opt/gangsched/final-controls/')):left.append(p.name)
  except OSError:pass
print('Owned workload/control executable leftovers:',left);assert not left
pathlib.Path('process-check.json').write_text(json.dumps({'remaining':left})+'\n')
PY
