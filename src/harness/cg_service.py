#!/usr/bin/env python3
"""Opt-in CG service accounting. Kernel wait4 accounting; no throughput imputation.

Invoked by runner.sh for measurement_schema=cg-service-v1; summarize.py dispatches
this schema to summarize(). Legacy measurement and analysis stay separate.
"""
import csv
import ctypes
from decimal import Decimal
import hashlib
import json
import mmap
import os
from pathlib import Path
import random
import resource
import select
import signal
import statistics
import struct
import subprocess
import sys
import time
import re

SCHEMA = 'cg-service-v1'
CORRECTED_SHA = '2845c8acbb03844c51d152d64fbb87d0d559b8073e1bc52f294c440f164d395d'
H = Path(__file__).resolve().parent


def save(path, data):
    Path(path).write_text(json.dumps(data, indent=2)+'\n')


def cpu_set(spec):
    result = set()
    for part in spec.split(','):
        a, _, b = part.partition('-')
        result.update(range(int(a), int(b or a)+1))
    return result


def usage(r):
    # wait4 returns timeval values in seconds; preserve kernel microsecond units.
    user = int(Decimal(str(r.ru_utime))*1_000_000)
    system = int(Decimal(str(r.ru_stime))*1_000_000)
    return {'user_cpu_us': user, 'system_cpu_us': system, 'total_cpu_ns': (user+system)*1000}


def competitor_snapshot(pid, shm):
    started = time.monotonic_ns()
    try:
        clock = ctypes.c_int()
        libc = ctypes.CDLL(None)
        error = libc.clock_getcpuclockid(int(pid), ctypes.byref(clock))
        if error:
            raise OSError(error, 'clock_getcpuclockid')
        cpu_before = time.monotonic_ns()
        cpu_ns = time.clock_gettime_ns(clock.value)
        cpu_after = time.monotonic_ns()
        work_before = time.monotonic_ns()
        with open(shm, 'rb') as f:
            with mmap.mmap(f.fileno(), 224, access=mmap.ACCESS_READ) as memory:
                work = sum(struct.unpack_from('<16Q', memory, 16))
        work_after = time.monotonic_ns()
        return {'status': 'observed', 'tgid': pid, 'cpu_runtime_ns': cpu_ns,
                'work_iterations': work, 'cpu_before_mono_ns': cpu_before,
                'cpu_after_mono_ns': cpu_after, 'work_before_mono_ns': work_before,
                'work_after_mono_ns': work_after, 'snapshot_before_mono_ns': started,
                'snapshot_after_mono_ns': time.monotonic_ns(),
                'cpu_method': 'clock_getcpuclockid(tgid) + clock_gettime_ns; all process threads',
                'work_method': 'sum of 16 atomic cumulative shared-memory iteration slots; reads are bracketed, not simultaneous'}
    except (OSError, ValueError) as exc:
        return {'status': 'missing', 'tgid': pid, 'reason': str(exc),
                'snapshot_before_mono_ns': started, 'snapshot_after_mono_ns': time.monotonic_ns()}


def competitor_interval(first, last, start, end, tolerance):
    if first is None:
        return {'status': 'not_present'}
    result = {'start_snapshot': first, 'end_snapshot': last, 'declared_start_mono_ns': start,
              'declared_end_mono_ns': end, 'endpoint_tolerance_ns': tolerance, 'exactly_aligned': False}
    if first['status'] != 'observed' or last['status'] != 'observed':
        result['status'] = 'missing'
        return result
    result.update({'start_offset_range_ns': [first['snapshot_before_mono_ns']-start, first['snapshot_after_mono_ns']-start],
                   'end_offset_range_ns': [last['snapshot_before_mono_ns']-end, last['snapshot_after_mono_ns']-end],
                   'cpu_runtime_ns': last['cpu_runtime_ns']-first['cpu_runtime_ns'],
                   'work_iterations': last['work_iterations']-first['work_iterations']})
    enclosing = first['snapshot_after_mono_ns'] <= start and last['snapshot_before_mono_ns'] >= end
    close = start-first['snapshot_before_mono_ns'] <= tolerance and last['snapshot_after_mono_ns']-end <= tolerance
    nonnegative = result['cpu_runtime_ns'] >= 0 and result['work_iterations'] >= 0
    result['status'] = 'bracketed_within_tolerance' if enclosing and close and nonnegative else 'misaligned'
    result['sample_midpoint_duration_ns'] = ((last['snapshot_before_mono_ns']+last['snapshot_after_mono_ns']) - (first['snapshot_before_mono_ns']+first['snapshot_after_mono_ns']))//2
    result['scope'] = 'actual enclosing snapshots, with explicit endpoint mismatch; no interpolation to workload endpoints'
    return result


def kill_group(pid):
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass  # Exited between the last alive check and signal; wait4 still owns it.


def measure_process(argv, env, cpus, timeout_s, out, competitor=None, scheduler_probe=None,
                    endpoint_tolerance_ns=5_000_000):
    """Direct child, stopped launch gate, wait4 through exit (all threads).

    No shell, taskset or timeout process is the measured child. The stopped-child
    CPU baseline removes fork/setup CPU before release. Minimal resume/exec and
    process startup/exit are inside the declared end-to-end process scope.
    """
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    executable = str(Path(argv[0]).resolve())
    identity = {'argv': argv, 'binary': executable, 'binary_sha256': hashlib.sha256(Path(executable).read_bytes()).hexdigest(),
                'requested_affinity': sorted(cpus), 'environment': {k: env.get(k) for k in sorted(set(k for k in env if k.startswith(('OMP_','GOMP_','KMP_'))) | {'OMP_NUM_THREADS','OMP_WAIT_POLICY'})},
                'role': 'actual workload process and all threads; no launcher/collector/timeout supervisor'}
    read_fd, write_fd = os.pipe2(os.O_CLOEXEC | os.O_NONBLOCK)
    stdout = open(out/'workload.out', 'wb'); stderr = open(out/'workload.err', 'wb')
    pid = os.fork()
    if pid == 0:
        try:
            os.close(read_fd); os.setsid(); os.sched_setaffinity(0, cpus)
            os.dup2(stdout.fileno(), 1); os.dup2(stderr.fileno(), 2)
            os.kill(os.getpid(), signal.SIGSTOP)
            os.execve(executable, argv, env)
        except BaseException as exc:
            os.write(write_fd, str(exc).encode()); os._exit(127)
    os.close(write_fd); stdout.close(); stderr.close()
    _, stopped, baseline = os.wait4(pid, os.WUNTRACED)
    if not os.WIFSTOPPED(stopped):
        os.close(read_fd)
        raise RuntimeError('child failed before stopped launch gate')
    identity.update({'tgid': pid, 'actual_affinity_at_gate': sorted(os.sched_getaffinity(pid)),
                     'collector_tgid': os.getpid(), 'actual_exe':None, 'identity_status':'not yet observed', 'observed_threads':[]})
    first = competitor_snapshot(*competitor) if competitor else None
    start = time.monotonic_ns(); deadline = start+int(Decimal(str(timeout_s))*1_000_000_000)
    os.kill(pid, signal.SIGCONT)
    released = time.monotonic_ns()
    pidfd = os.pidfd_open(pid)
    reason, last_alive, exec_error, exec_seen = 'exit', start, '', False
    observations, previous_probe, probe_count = [], None, 0
    last_alive_poll = {'before_mono_ns':start,'after_mono_ns':released}
    terminal_observed = None
    next_thread_sample = start
    try:
        while True:
            now = time.monotonic_ns()
            if scheduler_probe:
                probe = scheduler_probe(); probe_count += 1
                if probe != previous_probe:
                    observations.append({'mono_ns': now, 'value': probe}); previous_probe = probe
                if probe != 'enabled:cohort':
                    reason = 'scheduler_detach'
                    kill_group(pid)
                    _, status, final = os.wait4(pid, 0)
                    terminal_observed = time.monotonic_ns()
                    break
            poll_before = time.monotonic_ns()
            done, status, final = os.wait4(pid, os.WNOHANG)
            observed = time.monotonic_ns()
            if done:
                terminal_observed = observed
                if observed > deadline:
                    reason = 'deadline_ambiguous'
                break
            last_alive = poll_before
            last_alive_poll = {'before_mono_ns':poll_before,'after_mono_ns':observed}
            if not exec_seen:
                try:
                    data = os.read(read_fd, 4096)
                    if data:
                        exec_error += data.decode(errors='replace')
                    elif data == b'':
                        exec_seen = True
                        try:
                            identity['identity_status'] = 'observed after exec'
                            identity['actual_exe'] = os.readlink(f'/proc/{pid}/exe')
                            identity['actual_cmdline'] = Path(f'/proc/{pid}/cmdline').read_bytes().decode().split('\0')[:-1]
                            identity['identity_observed_mono_ns'] = time.monotonic_ns()
                        except OSError:
                            identity['identity_status'] = 'exited before proc snapshot'
                except BlockingIOError:
                    pass
            if exec_seen and observed >= next_thread_sample and len(identity['observed_threads']) < 4:
                try:
                    identity['observed_threads'] = [{'tid':int(p.name), 'comm':(p/'comm').read_text().strip(),
                                                    'affinity':sorted(os.sched_getaffinity(int(p.name))),
                                                    'observed_mono_ns':time.monotonic_ns()}
                                                   for p in Path(f'/proc/{pid}/task').iterdir()]
                except (OSError,ProcessLookupError): pass
                next_thread_sample = observed+100_000_000
            if poll_before >= deadline:
                # A check begun after the deadline proves censoring. A check
                # straddling the deadline is repeated, never rounded up.
                reason = 'timeout'
                kill_group(pid)
                _, status, final = os.wait4(pid, 0)
                terminal_observed = time.monotonic_ns()
                break
            select.select([pidfd], [], [], max(0, min(.005, (deadline-observed)/1e9)))
    except BaseException:
        try: kill_group(pid)
        except ProcessLookupError: pass
        os.wait4(pid, 0)
        raise
    finally:
        os.close(pidfd); os.close(read_fd)
    end = terminal_observed
    last = competitor_snapshot(*competitor) if competitor else None
    before, after = usage(baseline), usage(final)
    cpu = {key: after[key]-before[key] for key in after}
    cpu.update({'method': 'wait4(actual_tgid), final rusage minus stopped-child setup baseline',
                'units': {'user_cpu_us':'microseconds','system_cpu_us':'microseconds','total_cpu_ns':'nanoseconds (1 us source quantization)'},
                'scope': 'actual process and all its threads through exit; includes exited threads; excludes collector and sibling processes',
                'baseline': before, 'final': after, 'attribution': 'observed',
                'interval_start_mono_ns': start, 'interval_end_observed_mono_ns': end})
    result = {'schema': SCHEMA, 'identity': identity, 'termination_reason': reason,
              'exit_code': os.waitstatus_to_exitcode(status), 'exec_error': exec_error or None,
              'timing': {'clock':'CLOCK_MONOTONIC', 'launch_mono_ns':start, 'release_return_mono_ns': released,
                         'deadline_mono_ns':deadline, 'deadline_duration_ns':deadline-start,
                         'completion_observed_mono_ns':end if reason in ('exit','deadline_ambiguous') else None,
                         'termination_observed_mono_ns':end, 'last_alive_observed_mono_ns':last_alive, 'last_alive_poll':last_alive_poll,
                         'right_censored':reason=='timeout', 'censor_duration_ns':deadline-start if reason=='timeout' else None,
                         'deadline_overshoot_ns':max(0,end-deadline),
                         'completion_observation_limit_ns':end-last_alive,
                         'scope':'release of stopped child through reap observation; timeout CPU total includes kill/reap overshoot'},
              'workload_cpu':cpu, 'competitor':competitor_interval(first,last,start,end,endpoint_tolerance_ns),
              'scheduler_observations':observations, 'scheduler_probe_count':probe_count}
    save(out/'measurement.json', result)
    return result


def classify(record, text):
    reason = record['termination_reason']
    if reason=='competitor_reference': return 'competitor_reference',None,None
    mapping = {'timeout':'timeout','scheduler_detach':'scheduler_detach'}
    if reason in mapping:
        return mapping[reason], None, None
    if record['exit_code'] != 0 or record.get('exec_error'):
        return 'process_failure', None, None
    verification = re.search(r'Verification\s*=\s*(\w+)',text)
    verified = verification.group(1) if verification else None
    if verified != 'SUCCESSFUL':
        return 'verification_failure', None, verified
    if reason == 'deadline_ambiguous':
        return 'undetermined_deadline', None, verified
    mops = re.search(r'Mop/s total\s*=\s*([\d.]+)',text)
    return 'verified_completion', float(mops.group(1)) if mops else None, verified


def same_work(a,b):
    keys = ('binary_sha256','argv','requested_affinity','environment')
    return all(a['identity'].get(k)==b['identity'].get(k) for k in keys)


def add_rate_bounds(row, solo):
    row.update({'normalized_completion_rate':None,'normalized_rate_upper_bound':None,
                'comparison':'undetermined','bound_source':None})
    if row['outcome'] not in ('verified_completion','timeout'): return
    if not solo or solo.get('outcome')!='verified_completion' or not same_work(row,solo):
        row['comparison_reason']='missing verified same-repetition solo for identical work'
        return
    solo_duration = solo['timing']['completion_observed_mono_ns']-solo['timing']['launch_mono_ns']
    if row['outcome']=='verified_completion':
        duration = row['timing']['completion_observed_mono_ns']-row['timing']['launch_mono_ns']
        row['normalized_completion_rate']=solo_duration/duration
        row['comparison']='observed'
    elif row['outcome']=='timeout':
        row['normalized_rate_upper_bound']=solo_duration/row['timing']['deadline_duration_ns']
        row['comparison']='right_censored_upper_bound'
        row['bound_source']='same-rep verified solo completion duration / this arm deadline duration'


def compare_rates(test, ref):
    """Conservative interval comparison; bounds never become point estimates."""
    def bounds(row):
        if row.get('normalized_completion_rate') is not None:
            return (row['normalized_completion_rate'],)*2
        if row.get('normalized_rate_upper_bound') is not None:
            return 0, row['normalized_rate_upper_bound']
        return None
    a,b=bounds(test),bounds(ref)
    if a is None or b is None:
        return 'undetermined'
    if a[0]>b[1]: return 'test_faster'
    if a[1]<b[0]: return 'test_slower'
    if a[0]==a[1]==b[0]==b[1]: return 'equal_observed'
    return 'undetermined'


def summarize(root):
    root=Path(root); spec=json.loads((root/'spec.json').read_text()); rows=[]
    for batch in spec['batches']:
        path=root/batch['name']/'arms.jsonl'
        if not path.exists(): continue
        records=[json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        for item in records:
            d=root/batch['name']/item['dir']
            row=dict(item, batch=batch['name'])
            if (d/'measurement.json').exists():
                record=json.loads((d/'measurement.json').read_text())
                row.update(record)
                outcome,mops,verification=classify(record,(d/'workload.out').read_text(errors='replace') if (d/'workload.out').exists() else '')
                row.update(outcome=outcome,mops=mops,verification=verification)
            else:
                row.update(outcome=item.get('outcome','missing_measurement'),mops=None,verification=None)
            rows.append(row)
    by={(r['batch'],r['rep'],r['arm']):r for r in rows}
    base=spec.get('analysis',{}).get('baseline_arm','alone')
    ref=spec.get('analysis',{}).get('within_rep_ref','ctick')
    for row in rows:
        if 'timing' in row:
            add_rate_bounds(row,by.get((row['batch'],row['rep'],base)))
            reference=by.get((row['batch'],row['rep'],ref))
            row['within_rep_comparison']=compare_rates(row,reference) if reference else 'undetermined'
    for row in rows:
        comp=row.get('competitor',{})
        dt=comp.get('sample_midpoint_duration_ns',0)
        row['competitor_work_rate']=comp['work_iterations']/(dt/1e9) if comp.get('status')=='bracketed_within_tolerance' and dt>0 else None
    for row in rows:
        refrow=by.get((row['batch'],row['rep'],'comp_alone'))
        row['competitor_relative_progress']=row['competitor_work_rate']/refrow['competitor_work_rate'] if refrow and refrow.get('competitor_work_rate') and row.get('competitor_work_rate') else None
    # Comparisons above must run after all reference rate bounds are populated.
    for row in rows:
        reference=by.get((row['batch'],row['rep'],ref))
        row['within_rep_comparison']=compare_rates(row,reference) if reference else 'undetermined'
    save(root/'summary.json',{'schema':SCHEMA,'records':rows,'primary_metric':'fixed-work launch-to-completion-observed wall duration',
                              'censoring':'timeouts have missing completion/Mop/s, right-censored deadline and optional solo-derived upper bound',
                              'medians':'No ordinary medians of censored bounds; smoke records are not final statistical evaluation.'})
    columns=['batch','rep','arm','outcome','completion_s','deadline_s','workload_cpu_s','competitor_cpu_s','competitor_work','competitor_alignment','mops','normalized_completion_rate','normalized_rate_upper_bound','within_rep_comparison']
    flat=[]
    for r in rows:
        t=r.get('timing',{}); comp=r.get('competitor',{})
        completion=(t['completion_observed_mono_ns']-t['launch_mono_ns'])/1e9 if r['outcome']=='verified_completion' else None
        flat.append(dict(batch=r['batch'],rep=r['rep'],arm=r['arm'],outcome=r['outcome'],completion_s=completion,
                         deadline_s=t.get('deadline_duration_ns',0)/1e9 if t else None,
                         workload_cpu_s=r.get('workload_cpu',{}).get('total_cpu_ns',0)/1e9 if r.get('workload_cpu') else None,
                         competitor_cpu_s=comp['cpu_runtime_ns']/1e9 if 'cpu_runtime_ns' in comp else None,
                         competitor_work=comp.get('work_iterations'),competitor_alignment=comp.get('status'),mops=r.get('mops'),
                         **{k:r.get(k) for k in ('normalized_completion_rate','normalized_rate_upper_bound','within_rep_comparison')}))
    with (root/'summary.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,columns);writer.writeheader();writer.writerows(flat)
    lines=['# CG fixed-work service summary','', 'Validation records only. Timeouts are right-censored; missing values stay missing. No fixed throughput substitution or co-run counter.', '', '| '+' | '.join(columns)+' |','|'+'---|'*len(columns)]
    for r in flat:
        lines.append('| '+' | '.join('—' if r[k] is None else f'{r[k]:.6g}' if isinstance(r[k],float) else str(r[k]) for k in columns)+' |')
    lines += ['', 'Competitor values describe actual enclosing snapshot intervals. Read endpoint mismatch/alignment in summary.json; they are not claimed exactly simultaneous with workload endpoints.', 'No median includes timeout bounds. Failure, verification failure and detach remain distinct.']
    (root/'summary.md').write_text('\n'.join(lines)+'\n')
    return rows


def measure_reference(pid, shm, duration_s, out, tolerance=5_000_000):
    first=competitor_snapshot(pid,shm)
    start=time.monotonic_ns();time.sleep(duration_s);end=time.monotonic_ns()
    last=competitor_snapshot(pid,shm)
    record={'schema':SCHEMA,'identity':None,'termination_reason':'competitor_reference','exit_code':0,
            'timing':{'clock':'CLOCK_MONOTONIC','launch_mono_ns':start,'termination_observed_mono_ns':end,
                      'completion_observed_mono_ns':None,'deadline_duration_ns':0,'right_censored':False,
                      'scope':'declared competitor-only interval; no workload completion or CPU value'},
            'workload_cpu':None,'competitor':competitor_interval(first,last,start,end,tolerance)}
    save(Path(out)/'measurement.json',record)
    return record


def batch_run(spec_path, name, out_path, mode):
    spec=json.loads(Path(spec_path).read_text()); batch=next(b for b in spec['batches'] if b['name']==name)
    if spec.get('measurement_schema')!=SCHEMA or batch['workload']!='npb-cg':
        raise ValueError('CG service schema requires npb-cg')
    for arm in spec['arms']:
        if not arm.get('workload',True) and (not arm.get('competitor') or arm.get('sched')):
            raise ValueError('competitor reference requires competitor=true and no scheduler')
    params=dict(batch.get('params',{}))
    if mode=='smoke': params.update(spec.get('smoke',{}).get('params',{}).get('npb-cg',{}))
    if params.get('class','B')!='B' or int(params.get('threads',4))!=4 or batch['knob'] not in ('active','passive'):
        raise ValueError('CG service validation requires class B, four threads, active/passive')
    out=Path(out_path);out.mkdir(parents=True,exist_ok=True)
    if (out/'arms.jsonl').exists(): raise ValueError('refusing to overwrite batch')
    scheduler=Path(spec['scheduler_binary'])
    scheduler_sha=hashlib.sha256(scheduler.read_bytes()).hexdigest()  # recorded; CORRECTED_SHA is the binary of the reported results
    state_path=Path('/sys/kernel/sched_ext/state')
    if state_path.read_text().strip()!='disabled': raise RuntimeError('scheduler already active; refusing to replace it')
    # Adapter resolves workload configuration before the measured child is created.
    config=json.loads(subprocess.check_output(['bash','-c',
        'source "$1"; P_class=$2; P_threads=$3; wl_init "$4"; wl_service_config',
        'adapter',str(H/'workloads/npb-cg.sh'),str(params.get('class','B')),str(params.get('threads',4)),batch['knob']],text=True))
    cpus=cpu_set(spec['cpus']); environment=dict(os.environ)
    for key in config.get('unset_env',[]): environment.pop(key,None)
    environment.update(config['env'])
    # Keep monitoring and shell setup off the measured worker CPUs.
    housekeeping=os.sched_getaffinity(0)-cpus
    if housekeeping: os.sched_setaffinity(0,housekeeping)
    event=Path('/sys/kernel/tracing/events/bpf_trace/bpf_trace_printk/enable')
    initial_event=event.read_text().strip() if event.exists() else None
    k3s=subprocess.run(['systemctl','is-active','k3s'],capture_output=True,text=True).stdout.strip()
    meta={'schema':SCHEMA,'batch':batch,'params_used':params,'mode':mode,'kernel':os.uname().release,
          'cmdline':Path('/proc/cmdline').read_text().strip(),'scheduler_binary':str(scheduler),'scheduler_sha256':scheduler_sha,'reported_results_scheduler_sha256':CORRECTED_SHA,
          'workload_config':config,'collector_affinity':sorted(os.sched_getaffinity(0)), 'seed':spec['seed'],
          'k3s_before':k3s,'root_bpf_print_event_before':initial_event,'arm_order':[],
          'src_id':Path('/opt/gangsched/src/SRC_ID').read_text().strip(),
          'tool_versions':{'python':sys.version,'gcc':subprocess.check_output(['gcc','--version'],text=True).splitlines()[0]},
          'scheduler_source_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/opt/gangsched/src/scheduler/scx_cohort').glob('*.c')},
          'topology':subprocess.check_output(['lscpu'],text=True),'frequency':{}}
    for cpu in cpus:
        meta['frequency'][str(cpu)]={}
        for key in ('scaling_governor','scaling_cur_freq'):
            p=Path(f'/sys/devices/system/cpu/cpu{cpu}/cpufreq',key)
            meta['frequency'][str(cpu)][key]=p.read_text().strip() if p.exists() else 'unavailable'
    save(out/'metadata.json',meta)
    sched_proc=comp_proc=None; shm=Path(f'/dev/shm/cg_service_{os.getpid()}')
    def stop_owned():
        nonlocal sched_proc,comp_proc
        if comp_proc:
            if comp_proc.poll() is None: comp_proc.kill()
            comp_proc.wait();comp_proc=None
        if sched_proc:
            if sched_proc.poll() is None: sched_proc.send_signal(signal.SIGINT)
            try: sched_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                sched_proc.kill();sched_proc.wait();meta.setdefault('cleanup_errors',[]).append('scheduler required SIGKILL')
            sched_proc=None
        shm.unlink(missing_ok=True)
    try:
        if k3s=='active': subprocess.run(['systemctl','stop','k3s'],check=True)
        warm=measure_process(config['argv'],environment,cpus,spec['timeout'].get('warmup_cap_s',120),out/'warmup')
        warm_outcome,_,_=classify(warm,(out/'warmup/workload.out').read_text())
        meta['warmup_outcome']=warm_outcome;save(out/'metadata.json',meta)
        if warm_outcome!='verified_completion': raise RuntimeError('warm-up failed; keep evidence, stop batch')
        reps=spec.get('smoke',{}).get('reps',1) if mode=='smoke' else spec['reps']
        for rep in range(1,reps+1):
            arms=list(spec['arms']);random.Random(f"{spec['seed']}:{name}:{rep}").shuffle(arms)
            if spec.get('final_matrix'):
                import final_support
                from types import SimpleNamespace
                meta.setdefault('rep_speed_before',{})[str(rep)]=final_support.speed(SimpleNamespace(bin='/opt/gangsched/bin/p05'))
            meta['arm_order'].append({'rep':rep,'arms':[a['name'] for a in arms]});save(out/'metadata.json',meta)
            for arm in arms:
                d=out/f"r{rep}_{arm['name']}";d.mkdir()
                row={'arm':arm['name'],'rep':rep,'dir':d.name,'schema':SCHEMA}
                try:
                    if state_path.read_text().strip()!='disabled': raise RuntimeError('unexpected active scheduler before arm')
                    scheduler_flags=[]
                    if arm.get('sched'):
                        import shlex
                        cmd=shlex.split(arm['sched'].replace('{comm}',config['comm']).replace('{stats}',str(d/'stats.jsonl')))
                        if cmd[0]!='scx_cohort': raise ValueError('only corrected scx_cohort scheduler supported in CG service schema')
                        scheduler_flags=cmd[1:]
                        with (d/'sched.out').open('w') as stdout,(d/'sched.err').open('w') as stderr:
                            sched_proc=subprocess.Popen([str(scheduler),*scheduler_flags],stdout=stdout,stderr=stderr)
                        for _ in range(100):
                            if state_path.read_text().strip()=='enabled': break
                            if sched_proc.poll() is not None: break
                            time.sleep(.02)
                        if state_path.read_text().strip()!='enabled': raise RuntimeError('scheduler load failed')
                    comp_identity=None
                    if arm.get('competitor'):
                        competitor=Path('/opt/gangsched/bin')/spec['competitor']['bin']
                        command=[str(competitor),'--threads',str(spec['competitor']['threads']),'--cpus',spec['cpus'],'--shm',str(shm)]
                        with (d/'competitor.out').open('w') as stdout,(d/'competitor.err').open('w') as stderr:
                            comp_proc=subprocess.Popen(command,stdout=stdout,stderr=stderr)
                        for _ in range(200):
                            if shm.exists() and len(shm.read_bytes())>=224 and struct.unpack_from('<i',shm.read_bytes(),212)[0]==4: break
                            if comp_proc.poll() is not None: raise RuntimeError('competitor failed before ready')
                            time.sleep(.01)
                        else: raise RuntimeError('competitor did not become ready')
                        time.sleep(.1)
                        threads=[]
                        for p in Path(f'/proc/{comp_proc.pid}/task').iterdir():
                            comm=(p/'comm').read_text().strip()
                            if comm.startswith('p05c'): threads.append({'tid':int(p.name),'comm':comm,'affinity':sorted(os.sched_getaffinity(int(p.name)))})
                        if len(threads)!=4: raise RuntimeError('competitor worker identity missing')
                        comp_identity={'tgid':comp_proc.pid,'binary':str(competitor),'binary_sha256':hashlib.sha256(competitor.read_bytes()).hexdigest(),
                                       'argv':command,'threads':threads,'runtime_scope':'TGID and all threads; excludes collector'}
                    def probe():
                        st=state_path.read_text().strip()
                        ops=Path('/sys/kernel/sched_ext/root/ops')
                        return st+':'+(ops.read_text().strip() if ops.exists() else '') if sched_proc.poll() is None else 'loader_exited:'+st
                    save(d/'arm.json',{'scheduler_flags':scheduler_flags,'scheduler_binary_sha256':scheduler_sha,
                                      'competitor_identity':comp_identity,'frequency':final_support.frequency() if spec.get('final_matrix') else meta['frequency'],'class':'B','policy':batch['knob']})
                    if spec.get('per_arm_warmup_s',0):
                        if arm.get('workload',True):
                            warming=measure_process(config['argv'],environment,cpus,spec['per_arm_warmup_s'],d/'warmup',
                                                    (comp_proc.pid,str(shm)) if comp_proc else None,probe if sched_proc else None,
                                                    spec.get('endpoint_tolerance_ns',5_000_000))
                            warm_status,_,_=classify(warming,(d/'warmup/workload.out').read_text())
                            if warm_status not in ('verified_completion','timeout'): raise RuntimeError('arm warmup failed: '+warm_status)
                        else:time.sleep(spec['per_arm_warmup_s'])
                    if arm.get('workload',True):
                        record=measure_process(config['argv'],environment,cpus,arm.get('deadline_s',spec['timeout'].get('min_s',120)),d,
                                               (comp_proc.pid,str(shm)) if comp_proc else None,probe if sched_proc else None,
                                               spec.get('endpoint_tolerance_ns',5_000_000))
                    else:
                        record=measure_reference(comp_proc.pid,str(shm),spec['comp_alone_s'],d,spec.get('endpoint_tolerance_ns',5_000_000))
                    outcome,_,_=classify(record,(d/'workload.out').read_text() if (d/'workload.out').exists() else '')
                    row['outcome']=outcome
                except BaseException as exc:
                    row.update(outcome='interrupted' if isinstance(exc,KeyboardInterrupt) else 'harness_failure',error=str(exc))
                    save(d/'harness-error.json',row)
                finally:
                    stop_owned()
                    save(d/'cleanup.json',{'scheduler_state':state_path.read_text().strip(),'owned_processes_reaped':True})
                with (out/'arms.jsonl').open('a') as f: f.write(json.dumps(row)+'\n')
                print(f"{name} rep={rep} {arm['name']}: {row['outcome']}",flush=True)
                if row['outcome']=='interrupted': raise KeyboardInterrupt('batch interrupted')
            if spec.get('final_matrix'):
                meta.setdefault('rep_speed_after',{})[str(rep)]=final_support.speed(SimpleNamespace(bin='/opt/gangsched/bin/p05'))
                save(out/'metadata.json',meta)
    finally:
        # Finish owned cleanup/restoration even if another interrupt arrives.
        for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP): signal.signal(sig,signal.SIG_IGN)
        stop_owned()
        if initial_event is not None and event.exists(): event.write_text(initial_event+'\n')
        if k3s=='active': subprocess.run(['systemctl','start','k3s'],check=True)
        meta['k3s_after']=subprocess.run(['systemctl','is-active','k3s'],capture_output=True,text=True).stdout.strip()
        meta['root_bpf_print_event_after']=event.read_text().strip() if event.exists() else None
        meta['scheduler_state_after']=state_path.read_text().strip();save(out/'metadata.json',meta)


if __name__=='__main__':
    def interrupted(signum, frame): raise KeyboardInterrupt(f'signal {signum}')
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP): signal.signal(sig,interrupted)
    try:
        batch_run(*sys.argv[1:])
    except KeyboardInterrupt:
        sys.exit(130)
