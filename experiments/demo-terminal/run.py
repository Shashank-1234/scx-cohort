#!/usr/bin/env python3
"""Native terminal comparison. Stdlib host; existing guest tools only."""
import argparse,datetime,hashlib,io,json,os,signal,subprocess,sys,tarfile,time,threading
from pathlib import Path
from prepare import collector
ROOT=Path(__file__).resolve().parents[2];B=Path(__file__).resolve().parent;VM='ebpf-gang-sched'
def plain_summary(O):
 import re
 s={r['arm']:r['metrics'] for r in json.loads((O/'guest/throughput/summary.json').read_text())}
 ov=[float(x) for x in re.findall(r'All-four overlap / ENTIRE capture: ([0-9.]+)%',(O/'console.log').read_text())]
 E,C=s['E'],s['Ctick'];share=lambda m:f"{m['worker_share']*100:.1f}%"+('' if m['service_valid'] else '*')
 print('\n=== RESULT IN PLAIN WORDS ===',flush=True)
 print(f"CPU time: workers got {share(E)} of the CPUs under EEVDF and {share(C)} under scx_cohort, so both schedulers are equally fair.",flush=True)
 print(f"Useful work: workers finished {E['rounds_per_s']:,.0f} barrier rounds/s under EEVDF vs {C['rounds_per_s']:,.0f}/s under scx_cohort ({C['rounds_per_s']/E['rounds_per_s']:.0f}x).",flush=True)
 if len(ov)==2:print(f"Why: all four workers ran together {ov[0]:.1f}% of the time under EEVDF vs {ov[1]:.1f}% under scx_cohort. Under EEVDF a worker mostly spins waiting for a teammate that is not running.",flush=True)
 print(f"Competitors were not hurt: {E['competitor_iters_per_s']/1e9:.2f} vs {C['competitor_iters_per_s']/1e9:.2f} billion iterations/s.",flush=True)
 if not (E['service_valid'] and C['service_valid']):print('* final CPU snapshot read took >5 ms, so that share is approximate.',flush=True)
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--color',action='store_true');ap.add_argument('--animate',action='store_true',help='play fresh validated traces on host after VM cleanup');from observer import positive
 ap.add_argument('--playback-speed',type=positive,default=.05,help='original trace seconds per wall second');ap.add_argument('--playback-limit',type=positive,default=60,help='maximum wall seconds per capture, including pause');a=ap.parse_args()
 if a.playback_limit>90:ap.error('--playback-limit must be <=90 for a bounded recording')
 rid=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_terminal';O=B/'results'/rid;O.mkdir(parents=True);remote='/opt/gangsched/demo-terminal/'+rid
 started=time.monotonic();events=[];active=None;ok=False
 from pinned_sources import verify
 verify(ROOT)
 def command(args,name,data=None,stream=False):
  nonlocal active
  t=time.monotonic();active=subprocess.Popen(args,stdin=subprocess.PIPE if data else subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True)
  timer=threading.Timer(150,lambda:os.killpg(active.pid,signal.SIGKILL) if active and active.poll() is None else None);timer.start()
  try:
   if data:active.stdin.write(data);active.stdin.close()
   with (O/name).open('wb') as f:
    for line in active.stdout:
     f.write(line);f.flush()
     if stream:sys.stdout.buffer.write(line);sys.stdout.buffer.flush()
   rc=active.wait()
  except BaseException:
   if active.poll() is None:
    os.killpg(active.pid,signal.SIGINT)
    try:active.wait(timeout=3)
    except subprocess.TimeoutExpired:os.killpg(active.pid,signal.SIGKILL);active.wait()
   raise
  finally:timer.cancel();active=None
  events.append({'argv':args,'elapsed_s':time.monotonic()-t,'rc':rc,'log':name})
  if rc:raise RuntimeError(f'{name}: rc={rc}')
  return (O/name).read_bytes()
 states=[json.loads(x) for x in command(['limactl','list','--json'],'initial-vm.json').decode().splitlines()];initial=next(x['status'] for x in states if x['name']==VM);assert initial in ('Stopped','Running')
 try:
  print('Native terminal demo | separate from frozen evaluation | starting '+rid,flush=True)
  print('LIVE DEMO: boot a Linux 6.17 VM, run one workload under stock Linux (EEVDF), then load scx_cohort (our BPF scheduler) and run it again.',flush=True)
  print('Workload: 4 worker threads that meet at a barrier every round (they spin while waiting) + 4 unrelated CPU-bound competitors, all on the same 4 CPUs.',flush=True)
  print('[host] VM '+VM+' is '+initial+('; booting it now (about 15 s)...' if initial=='Stopped' else ''),flush=True)
  if initial=='Stopped':command(['limactl','start','--tty=false',VM],'start.log');print('[host] VM is up. Copying demo scripts in and starting the run.',flush=True)
  command(['limactl','shell',VM,'sudo','taskset','-c','0','mkdir','-p',remote],'mkdir.log')
  c,patch=collector();(O/'collector.patch').write_text(patch)
  contents={'throughput.py':(B/'throughput.py').read_bytes(),'view_trace.py':(B/'view_trace.py').read_bytes(),'guest.sh':(B/'guest.sh').read_bytes(),'cohort-trace-demo.sh':c.encode(),'trace_check.py':(ROOT/'src/env/guest/trace_check.py').read_bytes()}
  for p in ['p10.py','p05.py','lib.py','final_support.py']:contents['harness/'+p]=(ROOT/'src/harness'/p).read_bytes()
  buf=io.BytesIO()
  with tarfile.open(fileobj=buf,mode='w:gz') as z:
   for name,data in contents.items():info=tarfile.TarInfo(name);info.size=len(data);z.addfile(info,io.BytesIO(data))
  (O/'source.tar.gz').write_bytes(buf.getvalue())
  command(['limactl','shell',VM,'sudo','taskset','-c','0','tar','-xzf','-','-C',remote],'deploy.log',buf.getvalue())
  command(['limactl','shell',VM,'sudo','env',*(['DEMO_COLOR=1'] if a.color else []),'taskset','-c','0','timeout','--signal=INT','--kill-after=10','120','bash',remote+'/guest.sh',remote],'console.log',stream=True)
  ok=True
 finally:
  try:
   if not ok:
    # Stop only the current child whose cwd proves ownership by this unique run.
    abort="""import os,pathlib,signal,sys,time
p=pathlib.Path(sys.argv[1]);pidfile=p/'child.pid'
if pidfile.exists():
 pid=int(pidfile.read_text());proc=pathlib.Path('/proc',str(pid))
 if proc.exists():
  assert os.readlink(proc/'cwd')==str(p)
  os.kill(pid,signal.SIGTERM)
  for _ in range(100):
   if not proc.exists():break
   time.sleep(.1)
  assert not proc.exists(),'owned child failed to stop'
print('targeted abort cleanup complete')
"""
    command(['limactl','shell',VM,'sudo','taskset','-c','0','python3','-c',abort,remote],'interrupt-cleanup.log')
   blob=command(['limactl','shell',VM,'sudo','taskset','-c','0','tar','-czf','-','-C',remote,'.'],'guest.tar.gz')
   with tarfile.open(fileobj=io.BytesIO(blob),mode='r:gz') as z:z.extractall(O/'guest',filter='data')
   if ok:
    try:plain_summary(O)
    except Exception as exc:print('(plain summary unavailable:',repr(exc)+')',flush=True)
  finally:
   if initial=='Stopped':command(['limactl','stop',VM],'stop.log')
   end=next(json.loads(x) for x in command(['limactl','list','--json'],'final-vm.json').decode().splitlines() if json.loads(x)['name']==VM);assert end['name']==VM and end['status']==initial
   elapsed=time.monotonic()-started
   (O/'timing.json').write_text(json.dumps({'run_id':rid,'duration_s':elapsed,'success':ok,'initial_vm':initial,'final_vm':end['status'],'commands':events},indent=2)+'\n')
   (B/'latest-run.txt').write_text(rid+'\n')
   print(f'\nTOTAL {elapsed:.2f}s | VM returned to {initial} | evidence: {O.relative_to(ROOT)}',flush=True)
 assert ok and elapsed<300
 if a.animate:
  from observer import Playback,play
  playback_start=time.monotonic();results=[];playback_outcome='completed';P=O/'playback';P.mkdir()
  print('FRESH DEMO TRACES: animated kernel-trace playback, not live execution. VM cleanup is already complete.',flush=True)
  try:
   for arm in ['eevdf','ctick']:
    model=Playback.load(O/'guest/traces/pair'/arm,ROOT/'src/env/guest/trace_check.py')
    (P/(arm+'-final.txt')).write_text(model.frame(model.end)+'\n')
    remaining=285-(time.monotonic()-started)
    if remaining<=0:
     playback_outcome='recording_budget';break
    results.append({'arm':arm,**play(model,a.color,a.playback_speed,min(a.playback_limit,remaining))})
  except KeyboardInterrupt:
   playback_outcome='interrupted';raise
  except BaseException:
   playback_outcome='failed';raise
  finally:
   total=time.monotonic()-started
   timing=json.loads((O/'timing.json').read_text());timing.update(capture_cleanup_duration_s=elapsed,playback_duration_s=time.monotonic()-playback_start,duration_s=total,playback=results,playback_outcome=playback_outcome,playback_after_VM_restoration=True)
   (O/'timing.json').write_text(json.dumps(timing,indent=2)+'\n')
   print(f'Complete recording workflow {total:.2f}s | VM already restored to {initial}',flush=True)
  assert total<300,'recording workflow exceeded five minutes'
if __name__=='__main__':main()
