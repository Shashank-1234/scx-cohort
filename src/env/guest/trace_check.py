#!/usr/bin/env python3
"""Exact sched_switch reconstruction. No sampling and no phase fitting.

Usage: trace_check.py CAPTURE_DIR [CAPTURE_DIR ...] [--output derived.json]
Each capture supplies metadata.json, trace.txt (trace-cmd report -t -r sched_switch),
clock-checks.json and loss.json. See experiments/final/task2/README.md.
Durations are integer nanoseconds. Intervals are half-open [start, end).
"""
import argparse
from collections import defaultdict
from decimal import Decimal
import json
from pathlib import Path
import re
import sys


class InvalidCapture(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise InvalidCapture(message)


# Works with trace-cmd raw sched_switch output and ordinary ftrace field output.
PREFIX = re.compile(r'\[(\d+)\].*?\s(\d+\.\d+):\s+(.*)')
SWITCH = re.compile(r'prev_pid=(\d+).*?next_pid=(\d+)')
MARKER = re.compile(r'(?:tracing_mark_write|print):\s+(?:buf=)?(?:"?)(T2_[A-Z_]+)(?:\s+(\d+))?')


def load_events(path):
    switches = defaultdict(list)
    markers = defaultdict(list)
    ticks = []
    for number, line in enumerate(Path(path).read_text().splitlines(), 1):
        require(not re.search(r'(LOST\s+\d+\s+EVENT|EVENTS?\s+(?:LOST|DROPPED))', line, re.I),
                f'trace loss indicator at line {number}')
        m = PREFIX.search(line)
        if not m:
            require('sched_switch:' not in line, f'unparsed switch at line {number}')
            continue
        cpu, stamp, body = int(m[1]), m[2], m[3]
        require(len(stamp.split('.')[1]) == 9, 'trace timestamps must retain all nine decimal places (-t)')
        ts = int(Decimal(stamp) * 1_000_000_000)
        if 'sched_switch:' in body:
            s = SWITCH.search(body)
            require(s is not None, f'unparsed switch fields at line {number}; use -r sched_switch')
            switches[cpu].append((ts, int(s[1]), int(s[2])))
        mark = MARKER.search(body)
        if mark:
            markers[mark[1]].append({'ts_ns': ts, 'cpu': cpu, 'seq': int(mark[2]) if mark[2] else None})
        if 'hrtimer_expire_entry:' in body:
            function = re.search(r'function=(tick_\S+)', body)
            now = re.search(r'now=(\d+)', body)
            if function and now:
                ticks.append((cpu, int(now[1])))
    return switches, markers, ticks


def bounds_from_markers(markers):
    result = {}
    for key in ('RECORD_BEGIN', 'ANALYSIS_BEGIN', 'ANALYSIS_END', 'RECORD_END'):
        rows = markers['T2_' + key]
        require(len(rows) == 1, f'expected one {key} marker, got {len(rows)}')
        result[key.lower() + '_ns'] = rows[0]['ts_ns']
    r, a, b, e = result.values()
    require(r < a < b < e, 'invalid capture bounds')
    return result


def check_clock(meta, markers, checks):
    require(meta['clock']['selected'] == 'mono', 'cross-CPU analysis requires verified mono clock')
    require(meta['clock']['clocksource'], 'missing guest clocksource')
    rows = markers['T2_CLOCK']
    require(len(rows) == len(checks) and len(rows) >= 8, 'missing causal clock markers')
    indexed = {r['seq']: r for r in rows}
    require(len(indexed) == len(rows), 'duplicate clock sequence')
    before, after, last = [], [], -1
    seen = set()
    for seq, check in enumerate(checks):
        r = indexed.get(seq)
        require(r is not None and check['seq'] == seq and r['cpu'] == check['cpu'], 'clock marker CPU/sequence mismatch')
        lo, hi = check['mono_before_ns'], check['mono_after_ns']
        require(lo <= r['ts_ns'] <= hi, f'clock marker outside independent CLOCK_MONOTONIC bracket on CPU {r["cpu"]}')
        require(lo >= last, 'clock check causal order broken')
        if after:
            require(r['ts_ns'] >= after[-1], 'cross-CPU timestamp reversal')
        before.append(lo)
        after.append(r['ts_ns'])
        last = hi
        seen.add(r['cpu'])
    require(seen == set(meta['cpus']), 'clock checks do not cover all measured CPUs')
    return {'verified': True, 'selected': 'mono', 'clocksource': meta['clock']['clocksource'],
            'causal_markers': len(rows), 'method': 'each trace timestamp bracketed by independent CLOCK_MONOTONIC reads, sequential CPU affinity handoffs',
            'max_bracket_width_ns': max(c['mono_after_ns'] - c['mono_before_ns'] for c in checks)}


def check_loss(meta, loss):
    for cpu in meta['cpus']:
        require(str(cpu) in loss, f'missing loss counters CPU {cpu}')
        for key in ('overrun', 'commit overrun', 'dropped events'):
            require(key in loss[str(cpu)], f'missing {key} CPU {cpu}')
            require(loss[str(cpu)][key] == 0, f'trace loss: CPU {cpu} {key}={loss[str(cpu)][key]}')


def reconstruct(meta, switches, bounds):
    raw_start, raw_end = bounds['record_begin_ns'], bounds['record_end_ns']
    start, end = bounds['analysis_begin_ns'], bounds['analysis_end_ns']
    intervals = {}
    for cpu in meta['cpus']:
        events = switches.get(cpu, [])
        require(events, f'unknown CPU state: no switches on CPU {cpu}')
        require(all(events[i][0] <= events[i+1][0] for i in range(len(events)-1)), f'backward CPU {cpu} timestamps')
        # First prev_pid anchors CPU state backwards through the loss-free prefix.
        # Events include both guards; no state is invented for an eventless CPU.
        state = events[0][1]
        previous = min(raw_start, events[0][0])
        rows = []
        for stamp, prev_pid, next_pid in events:
            require(prev_pid == state, f'unknown CPU state/discontinuous switch chain CPU {cpu} at {stamp}: {state} != {prev_pid}')
            lo, hi = max(start, previous), min(end, stamp)
            if lo < hi:
                rows.append((lo, hi, state))
            state, previous = next_pid, stamp
        lo = max(start, previous)
        if lo < end:
            rows.append((lo, end, state))
        require(events[0][0] <= raw_end and events[-1][0] >= raw_start, f'no anchor inside capture CPU {cpu}')
        require(rows and rows[0][0] == start and rows[-1][1] == end, f'unknown CPU state at boundary CPU {cpu}')
        require(sum(b-a for a,b,_ in rows) == end-start, f'CPU {cpu} interval coverage gap')
        intervals[cpu] = rows
    return intervals


def occupancy(meta, intervals, start, end):
    workers = set(meta['worker_tids'])
    competitors = set(meta['competitor_tids'])
    require(len(competitors) == 4 and not workers.intersection(competitors), 'invalid competitor TIDs')
    require(len(workers) == 4 and len(meta['cpus']) == 4, 'expected four distinct workers and four CPUs')
    changes = defaultdict(list)
    for cpu, rows in intervals.items():
        for lo, hi, pid in rows:
            changes[lo].append((cpu, pid))
    points = sorted(set(changes) | {end})
    bins, segments, states = [0]*5, [], {}
    for i, t in enumerate(points[:-1]):
        for cpu, pid in changes[t]:
            states[cpu] = pid
        require(len(states) == len(meta['cpus']), 'unknown CPU state in sweep')
        running = [pid for pid in states.values() if pid != 0]
        require(len(running) == len(set(running)), f'task scheduled simultaneously on multiple CPUs at {t}')
        n = sum(pid in workers for pid in states.values())
        stop = points[i+1]
        bins[n] += stop-t
        segments.append({'start_ns': t, 'end_ns': stop, 'workers_running': n})
    duration = end-start
    gang_cpu = sum(b-a for rows in intervals.values() for a,b,pid in rows if pid in workers)
    require(gang_cpu == sum(n*ns for n,ns in enumerate(bins)), 'gang CPU-time disagrees with occupancy integral')
    require(sum(bins) == duration, 'occupancy bins do not sum to duration')
    require(4*bins[4] <= gang_cpu, 'all-four overlap exceeds gang scheduled CPU-time')
    return {'duration_ns': duration, 'occupancy_ns': {str(i): n for i,n in enumerate(bins)},
            'occupancy_fraction': {str(i): n/duration for i,n in enumerate(bins)},
            'gang_scheduled_cpu_time_ns': gang_cpu, 'all_four_overlap_ns': bins[4],
            'all_four_overlap_fraction': bins[4]/duration,
            'denominator': 'entire marked analysis interval, wall time; gang scheduled CPU-time is the sum across four CPUs',
            'invariants': {'bins_sum_to_duration': True, 'four_times_overlap_le_gang_cpu_time': True},
            'occupancy_intervals': segments}


def phase_metrics(meta, intervals, start, end, segments):
    phase = meta.get('phase', {})
    if not phase.get('verified'):
        return {'usable': False, 'reason': phase.get('reason', 'no independent scheduler-window phase evidence'),
                'gang_window_overlap_ns': None, 'edge_delay_and_skew': None}
    require(bool(phase.get('independent_evidence')), 'phase marked verified without independent evidence')
    origin, period, gang = phase['origin_ns'], phase['period_ns'], phase['gang_ns']
    require(0 < gang < period, 'invalid window lengths')
    workers, competitors = set(meta['worker_tids']), set(meta['competitor_tids'])
    gang_time, overlap, edges = 0, 0, []
    k = (start-origin)//period
    while origin+k*period < end:
        for offset, length in ((0, gang), (gang, period-gang)):
            preferred = lambda pid: pid in workers if offset == 0 else pid != 0 and pid not in workers
            edge = origin+k*period+offset
            stop = edge+length
            lo, hi = max(start,edge), min(end,stop)
            if lo >= hi:
                continue
            if offset == 0:
                gang_time += hi-lo
                for s in segments:
                    if s['workers_running'] == 4:
                        overlap += max(0, min(hi,s['end_ns'])-max(lo,s['start_ns']))
            # Censor neither truncated observation nor truncated window as a missed transition.
            # Only fully captured windows enter edge statistics.
            if edge < start or stop > end:
                continue
            delays = {}
            for cpu, rows in intervals.items():
                arrival = next((max(edge,a) for a,b,pid in rows if preferred(pid) and b>edge and a<stop), None)
                delays[str(cpu)] = {'delay_ns': None if arrival is None else arrival-edge,
                                    'censored': arrival is None, 'observation_limit_ns': length}
            known = [d['delay_ns'] for d in delays.values() if not d['censored']]
            edges.append({'edge_ns': edge, 'end_ns': stop, 'preferred': 'worker' if offset==0 else 'tenant',
                          'cpus': delays, 'skew_ns': max(known)-min(known) if len(known)==len(intervals) else None,
                          'observed_arrival_skew_ns': max(known)-min(known) if known else None,
                          'censored_cpus': sum(d['censored'] for d in delays.values())})
        k += 1
    return {'usable': True, 'independent_evidence': phase['independent_evidence'],
            'gang_window_duration_ns': gang_time, 'gang_window_overlap_ns': overlap,
            'gang_window_overlap_fraction': overlap/gang_time if gang_time else None,
            'edge_delay_and_skew': edges, 'edge_scope': 'complete windows only; half-open windows; no-arrival is censored'}


def tick_check(ticks, cpus, boot="aligned"):
    per = {cpu: [] for cpu in cpus}
    # Circular phase relative to the first event; keep values within +/- half a tick.
    selected = [t for c,t in ticks if c in per]
    require(selected, 'missing actual tick evidence')
    anchor = selected[0] % 1_000_000
    for cpu, t in ticks:
        if cpu in per:
            per[cpu].append((t-anchor+500_000)%1_000_000-500_000)
    require(all(len(v)>=100 for v in per.values()), 'insufficient actual tick observations per CPU')
    medians = {str(c): sorted(v)[len(v)//2] for c,v in per.items()}
    span = max(medians.values())-min(medians.values())
    relative={str(c):(medians[str(c)]-medians[str(cpus[0])]+500_000)%1_000_000-500_000 for c in cpus}
    if boot=='aligned': require(span <= 50_000, f'ticks not aligned: phase median span {span} ns')
    elif boot=='skewed':
        require(all(abs(relative[str(c)]-(c-cpus[0])*1_000_000/12)<=50_000 for c in cpus), f'unexpected skewed tick phases {relative}')
        require(span>=150_000, f'skewed boot did not show skewed ticks: {span}')
    else: require(False,'unknown boot condition')
    return {'aligned': boot=='aligned', 'declared_boot':boot, 'relative_to_cpu1_ns':relative, 'method': 'hrtimer tick_* function now field modulo 1 ms, circular relative phases',
            'reference_phase_ns': anchor, 'relative_phase_median_ns': medians,
            'phase_median_span_ns': span, 'counts': {str(c):len(v) for c,v in per.items()}}


def analyse(path):
    path = Path(path)
    meta = json.loads((path/'metadata.json').read_text())
    require(meta['schema'] == 'cohort-switch-v2', 'unknown capture schema')
    switches, markers, ticks = load_events(path/'trace.txt')
    bounds = bounds_from_markers(markers)
    if (path/'bounds.json').exists():
        require(json.loads((path/'bounds.json').read_text()) == bounds, 'saved capture bounds mismatch')
    check_loss(meta, json.loads((path/'loss.json').read_text()))
    clock = check_clock(meta, markers, json.loads((path/'clock-checks.json').read_text()))
    intervals = reconstruct(meta, switches, bounds)
    start, end = bounds['analysis_begin_ns'], bounds['analysis_end_ns']
    result = occupancy(meta, intervals, start, end)
    segments = result.pop('occupancy_intervals')
    result.update({'status': 'PASS', 'arm': meta['arm'], 'bounds': bounds,
                   'clock': clock, 'phase': phase_metrics(meta, intervals, start, end, segments),
                   'loss': 'zero required per-CPU loss counters',
                   'scope': 'sched_switch scheduled intervals, includes interrupt time while task remains current; no co-run counter or throughput input',
                   'on_cpu_intervals': {str(c): [{'start_ns':a,'end_ns':b,'tid':p} for a,b,p in v] for c,v in intervals.items()},
                   'occupancy_intervals': segments})
    if not meta.get('fixture'):
        require(meta['arm'] in ('eevdf', 'ctick', 'boundary') and meta['cpus'] == [1,2,3,4], 'unexpected smoke arm or CPU set')
        boot=meta.get('boot_condition','aligned')
        require(('skew_tick=1' in meta['cmdline'].split())==(boot=='skewed'), 'declared boot condition mismatch')
        result['ticks'] = tick_check(ticks, meta['cpus'],boot)
        flags=meta.get('scheduler_flags',[])
        require(('-b' in flags)==(meta['arm']=='boundary') and '-k' not in flags, 'trace scheduler flags mismatch')
        require(meta['binary_sha256'] == '2845c8acbb03844c51d152d64fbb87d0d559b8073e1bc52f294c440f164d395d', 'unexpected corrected scheduler hash')
        require(meta['scheduler_state_at_capture'] == ('disabled' if meta['arm']=='eevdf' else 'enabled'), 'unexpected scheduler attach state')
        require(meta['arm']=='eevdf' or meta['scheduler_ops']=='cohort', 'wrong active scheduler')
        require((path/'state-after-capture.txt').read_text().strip() == meta['scheduler_state_at_capture'], 'scheduler detached during capture')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('captures', nargs='+', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    try:
        output = {'schema': 'cohort-switch-metrics-v2', 'captures': {str(p): analyse(p) for p in args.captures}}
    except (InvalidCapture, OSError, KeyError, ValueError) as exc:
        print(json.dumps({'status': 'REJECTED', 'reason': str(exc)}), file=sys.stderr)
        return 1
    data = json.dumps(output, indent=2)+'\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(data)
    else:
        print(data, end='')
    return 0


if __name__ == '__main__':
    sys.exit(main())
