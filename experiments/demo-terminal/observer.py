#!/usr/bin/env python3
"""ANSI playback of validated demo switches. Display time is never a metric clock."""
import bisect,json,math,os,select,shutil,sys,time
from pathlib import Path
from view_trace import display_arm

CPUS=('1','2','3','4')
COLORS={'W':'\033[38;5;208m','C':'\033[36m','o':'\033[33m','.':'\033[90m',':':'\033[37m',' ':'\033[0m'}
RESET='\033[0m'

class Playback:
    def __init__(self,result,meta,capture=''):
        if result['status']!='PASS' or not result['clock']['verified'] or not all(result['invariants'].values()):
            raise ValueError('playback requires validated clock/state/loss/occupancy')
        self.result=result;self.meta=meta;self.capture=str(capture)
        self.begin=result['bounds']['analysis_begin_ns'];self.end=result['bounds']['analysis_end_ns']
        self.workers=set(meta['worker_tids']);self.tenants=set(meta['competitor_tids'])
        if len(self.workers)!=4 or len(self.tenants)!=4:raise ValueError('observer expects four workers/four tenants')
        self.intervals={c:result['on_cpu_intervals'][c] for c in CPUS}
        self.starts={c:[x['start_ns'] for x in self.intervals[c]] for c in CPUS}
        self.events=sorted({self.begin,self.end}|{x['start_ns'] for v in self.intervals.values() for x in v})
        self.full=[(x['start_ns'],x['end_ns']) for x in result['occupancy_intervals'] if x['workers_running']==4]
        self.full_starts=[a for a,b in self.full];self.prefix=[0]
        for a,b in self.full:self.prefix.append(self.prefix[-1]+b-a)
        if self.prefix[-1]!=result['all_four_overlap_ns']:raise ValueError('checker overlap mismatch')
        self.names={tid:f'W{i+1}' for i,tid in enumerate(meta['worker_tids'])}
        self.names.update({tid:f'C{i+1}' for i,tid in enumerate(meta['competitor_tids'])})

    @classmethod
    def load(cls,path,checker):
        from view_trace import load_capture
        result,meta=load_capture(path,checker)
        return cls(result,meta,path)

    def state(self,at):
        # At the final bound show the last in-capture state, explicitly labelled END.
        at=min(max(at,self.begin),self.end-1)
        return {c:self.intervals[c][bisect.bisect_right(self.starts[c],at)-1]['tid'] for c in CPUS}

    def metrics(self,at):
        at=min(max(at,self.begin),self.end);i=bisect.bisect_right(self.full_starts,at)-1
        overlap=0 if i<0 else self.prefix[i]+max(0,min(at,self.full[i][1])-self.full[i][0])
        elapsed=at-self.begin;state=self.state(at)
        return {'trace_elapsed_ns':elapsed,'all_four_overlap_ns':overlap,
                'overlap_fraction':overlap/elapsed if elapsed else 0,
                'distinct_workers':len(set(state.values()) & self.workers),'current_tids':state}

    def next_event(self,at):
        i=bisect.bisect_right(self.events,at)
        return self.events[i] if i<len(self.events) else self.end

    def role(self,tid):
        return 'W' if tid in self.workers else 'C' if tid in self.tenants else '.' if tid==0 else 'o'

    def cell(self,cpu,lo,hi):
        lo=max(lo,self.begin);hi=min(hi,self.end)
        if hi<=lo:return ' '
        totals={};i=max(0,bisect.bisect_right(self.starts[cpu],lo)-1)
        for z in self.intervals[cpu][i:]:
            if z['start_ns']>=hi:break
            n=max(0,min(hi,z['end_ns'])-max(lo,z['start_ns']))
            role=self.role(z['tid']);totals[role]=totals.get(role,0)+n
        for role,n in totals.items():
            if n*100>=(hi-lo)*99:return role
        return ':'

    def frame(self,at,width=70,window_ns=80_000_000,color=False,paused=False,speed=.05):
        m=self.metrics(at);left=at-window_ns
        paint=lambda ch:COLORS[ch]+ch+RESET if color else ch
        out=['KERNEL TRACE PLAYBACK — not instantaneous live execution',
             f"Demo capture: {display_arm(self.meta['arm'])} | run={Path(self.capture).parents[3].name if len(Path(self.capture).parents)>3 else ''} | group={Path(self.capture).parent.name}",
             'Validated switches | common clock / loss / CPU state / occupancy PASS',
             f"{'END' if at==self.end else 'PAUSED' if paused else 'PLAYING'} | rate={speed:g} trace s / wall s | SPACE pause/resume | n step | q next capture",
             f"Original trace elapsed: {m['trace_elapsed_ns']/1e6:10.3f} ms / {(self.end-self.begin)/1e6:.3f} ms",
             f"Distinct workers currently scheduled: {m['distinct_workers']}/4",
             f"Accumulated full-worker overlap: {m['all_four_overlap_ns']/1e6:.3f} ms ({m['overlap_fraction']*100:.2f}% of elapsed trace)",
             f"Rolling history: {max(0,left-self.begin)/1e6:.3f} → {(at-self.begin)/1e6:.3f} ms original time"]
        for cpu in CPUS:
            cells=[self.cell(cpu,left+i*window_ns//width,left+(i+1)*window_ns//width) for i in range(width)]
            tid=m['current_tids'][cpu];role=self.role(tid);name=self.names.get(tid,'idle' if tid==0 else 'other')
            current=f'{name} tid={tid}'
            if color:current=COLORS[role]+current+RESET
            out.append(f'vCPU {cpu} |'+''.join(map(paint,cells))+'| '+current)
        out+=['W = gang worker (orange) | C = tenant (cyan) | o = other | . = idle | : = mixed cell',
              'Cells compress the picture; exact switch timestamps determine overlap, never cells/FPS/speed.',
              f"Entire-capture overlap: {self.result['all_four_overlap_ns']/1e6:.3f} ms / {self.result['duration_ns']/1e6:.3f} ms = {self.result['all_four_overlap_fraction']*100:.3f}%",
              'Scheduled residency includes IRQ/host pauses; not task CPU runtime. Window phase unavailable.']
        if at==self.end:out.append('END — current rows show the state just before the final capture bound.')
        return '\n'.join(out)


def positive(value):
    import argparse
    try:v=float(value)
    except ValueError:raise argparse.ArgumentTypeError('must be a positive finite number')
    if not math.isfinite(v) or v<=0:raise argparse.ArgumentTypeError('must be a positive finite number')
    return v


def play(model,color=False,speed=.05,wall_limit=None,paused=False):
    """Playback; restores termios/cursor/screen even on Ctrl-C or error."""
    started=time.monotonic();at=model.begin;anchor=started;base=at;steps=pauses=0;reason='complete'
    if not sys.stdout.isatty():
        print('No interactive terminal: static playback endpoint only; no animation or sleeps.')
        print(model.frame(model.end,color=color,speed=speed))
        return {'status':'noninteractive_endpoint','wall_s':time.monotonic()-started,'cursor_ns':model.end,'steps':0,'pauses':0,**model.metrics(model.end)}
    import termios,tty
    fd=sys.stdin.fileno() if sys.stdin.isatty() else None;old=None
    try:
        if fd is not None:old=termios.tcgetattr(fd);tty.setcbreak(fd)
        sys.stdout.write('\033[?1049h\033[?25l\033[2J');sys.stdout.flush()
        while True:
            now=time.monotonic()
            if not paused:at=min(model.end,base+int((now-anchor)*speed*1e9))
            width=max(20,min(84,shutil.get_terminal_size((110,30)).columns-30))
            frame=model.frame(at,width=width,color=color,paused=paused,speed=speed)
            sys.stdout.write('\033[H'+'\n'.join(line+'\033[K' for line in frame.splitlines())+'\033[J');sys.stdout.flush()
            if at==model.end:break
            if wall_limit is not None and now-started>=wall_limit:reason='wall_limit';break
            ready=select.select([fd] if fd is not None else [],[],[],(.05 if wall_limit is None else min(.05,wall_limit-(now-started))))[0]
            if ready:
                keys=os.read(fd,32).decode(errors='ignore')
                for key in keys:
                    if key=='q':reason='skipped';break
                    if key==' ':
                        paused=not paused;pauses+=1;base=at;anchor=time.monotonic()
                    if key=='n':
                        paused=True;at=model.next_event(at);steps+=1;base=at;anchor=time.monotonic()
                if reason=='skipped':break
    finally:
        if old is not None:termios.tcsetattr(fd,termios.TCSADRAIN,old)
        sys.stdout.write(RESET+'\033[?25h\033[?1049l');sys.stdout.flush()
    summary={'status':reason,'wall_s':time.monotonic()-started,'cursor_ns':at,'steps':steps,'pauses':pauses,**model.metrics(at)}
    print(f"Playback {display_arm(model.meta['arm'])}: {reason}, {summary['trace_elapsed_ns']/1e6:.3f}ms original trace, exact accumulated overlap {summary['all_four_overlap_ns']/1e6:.3f}ms, {summary['wall_s']:.2f}s wall.")
    return summary
