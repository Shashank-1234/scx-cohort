#!/usr/bin/env python3
"""CPU0 live adapter around existing p10.run_one; no scheduler/benchmark edits."""
import json,os,sys,time,threading,types,signal,struct
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'harness'))
import p10,p05,lib,final_support as final
from view_trace import display_arm

def metrics(a,b):
 dt=(b['t_ns']-a['t_ns'])/1e9;out={'elapsed_s':dt,'snapshot_width_ns':max(a['snapshot_width_ns'],b['snapshot_width_ns'])}
 valid=out['snapshot_width_ns']<=5_000_000
 for role in ['worker','comp']:
  tids=a[role+'_tids'];assert len(tids)==4 and sorted(tids)==sorted(b[role+'_tids'])
  ns=sum(b[role+'_tasks'][str(t)]['run_ns']-a[role+'_tasks'][str(t)]['run_ns'] for t in tids);assert ns>=0
  out[role+'_cpu_s']=ns/1e9;out[role+'_share']=ns/(dt*1e9*4)
 rounds=b['rounds']-a['rounds'];out['rounds_per_s']=rounds/dt;out['useful_iters_per_s']=rounds*4*10140/dt
 out['competitor_iters_per_s']=(sum(b['comp_iters'])-sum(a['comp_iters']))/dt
 out['useful_per_cpu_s']=rounds*4*10140/out['worker_cpu_s'] if out['worker_cpu_s'] else None
 out['service_valid']=valid
 return out

def show(arm,t,m):
 cpu=f"{m['worker_share']*100:5.1f}% {m['comp_share']*100:5.1f}%" if m['service_valid'] else '  N/A    N/A '
 print(f"{display_arm(arm):10} {t:4.1f}s  {cpu}   {m['rounds_per_s']:10.0f}   {m['competitor_iters_per_s']/1e9:9.4f}"+(' [wide CPU read]' if not m['service_valid'] else ''),flush=True)

def run(out):
 os.sched_setaffinity(0,{0});out=Path(out);out.mkdir()
 assert os.uname().release=='6.17.0-41-generic'
 a=types.SimpleNamespace(set='final',corrected_binary='/opt/gangsched/bin/scx_cohort',pre_fix_binary='/opt/gangsched/final-controls/pre-fix',bin='/opt/gangsched/bin/p05',sched_bin='/opt/gangsched/bin',cpus='1-4',threads=4,spin_us=50,warmup=2.,measure=6.)
 assert 'skew_tick=1' not in Path('/proc/cmdline').read_text().split(),'demo requires aligned ticks'
 digest=final.sha(a.corrected_binary)
 print('Linux',os.uname().release,' | scx_cohort SHA256',digest,'(binary of the reported results)' if digest==final.CORRECTED else '(new build, not the binary of the reported results)',flush=True)
 print('IDENTICAL arms: four spin-barrier workers + four CPU competitors; affinity1-4;10140 iters/round; 2s warmup+6s untraced. Controller/loader/monitor/main threads CPU0.',flush=True)
 print('Columns: W CPU / C CPU = share of the 4 CPUs used by workers / competitors.  rounds/s = barrier rounds completed by the workers per second.  C Giter/s = competitor loop iterations per second (billions).',flush=True)
 print('scheduler   time     W CPU  C CPU     rounds/s   C Giter/s',flush=True)
 # Benchmarks must first give their workers the pool affinity. As soon as
 # readiness is observed, rebind just the main/join TID before warmup begins.
 BaseShm=lib.Shm
 class MainOffPool(BaseShm):
  def ready(self):
   count=super().ready()
   if count==4:
    tid=struct.unpack_from('<i',self.m,144)[0]
    status=Path('/proc',str(tid),'status').read_text()
    tgid=int(next(x.split(':')[1] for x in status.splitlines() if x.startswith('Tgid:')))
    os.sched_setaffinity(tgid,{0})
   return count
 lib.Shm=MainOffPool
 original=final.snapshot;results=[]
 for i,arm in enumerate(['E','Ctick']):
  stop=threading.Event();monitor=None;first=None;failures=[];affinities=[]
  def snapshot(procs,shms,base):
   nonlocal monitor,first
   if first is None:
    for p in procs.values():os.sched_setaffinity(p.pid,{0}) # only main TID, workers retain1-4
    first=original(procs,shms,base)
    for role,p in procs.items():
     assert os.sched_getaffinity(p.pid)=={0}
     for tid in first[role+'_tids']:assert os.sched_getaffinity(tid)=={1,2,3,4}
    loaders=[]
    for p in Path('/proc').iterdir():
     if p.name.isdigit():
      try:
       if os.readlink(p/'exe')==a.corrected_binary:
        for td in (p/'task').iterdir():
         mask=sorted(os.sched_getaffinity(int(td.name)));assert mask==[0];loaders.append({'tid':int(td.name),'affinity':mask})
      except (FileNotFoundError,ProcessLookupError,PermissionError):pass
    affinities.append({'controller':os.getpid(),'controller_affinity':sorted(os.sched_getaffinity(0)),'benchmark_mains':{role:{'tid':p.pid,'affinity':sorted(os.sched_getaffinity(p.pid))} for role,p in procs.items()},'workers':{role:[{'tid':t,'affinity':sorted(os.sched_getaffinity(t))} for t in first[role+'_tids']] for role in procs},'loader_threads':loaders})
    st=lib.sched_ext_state()
    print(f"\n--- Now running under {display_arm(arm)} ---",flush=True)
    print(f"LIVE KERNEL CHECK  /sys/kernel/sched_ext/state = {st['state']}   root/ops = {st['ops'] or '(none: stock Linux EEVDF)'}",flush=True)
    print('ACTIVE',display_arm(arm),st,'; affinity verification PASS',flush=True)
    def live():
     os.sched_setaffinity(0,{0});previous=first
     try:
      while not stop.wait(1):
       current=original(procs,shms,base);m=metrics(previous,current);show(arm,(current['t_ns']-first['t_ns'])/1e9,m)
       with (out/'live.jsonl').open('a') as f:f.write(json.dumps({'arm':arm,'metrics':m,'snapshot':current,'monitor_tid':threading.get_native_id(),'monitor_affinity':sorted(os.sched_getaffinity(0))})+'\n')
       previous=current
     except Exception as exc:failures.append(repr(exc))
    monitor=threading.Thread(target=live);monitor.start();return first
   stop.set();monitor.join(timeout=3);assert not monitor.is_alive()
   return original(procs,shms,base)
  final.snapshot=snapshot
  try:rec=p10.run_one(a,{'iters':{'10':10140}},str(out),i,'spin',10,arm)
  finally:
   stop.set()
   if monitor:monitor.join(timeout=3)
   final.snapshot=original
  assert not rec['failed'] and not failures,(rec.get('notes'),failures)
  total=metrics(rec['s0'],rec['s1']);show(arm,rec['measure_s'],total)
  (out/(arm+'-record.json')).write_text(json.dumps(rec,indent=2)+'\n')
  (out/(arm+'-affinity.json')).write_text(json.dumps(affinities,indent=2)+'\n')
  results.append({'arm':arm,'metrics':total,'state_after':lib.sched_ext_state()})
  if arm=='Ctick':
   txt=(out/rec['tag']/'sched.out').read_text();assert 'EXIT: unregistered from user space' in txt
   for line in txt.splitlines():
    if line.startswith(('scx_cohort attached:','EXIT:')):print(line,flush=True)
   stats=[json.loads(line) for line in txt.splitlines() if line.startswith('{')]
   if stats:print('Callback counters: gang dispatches',stats[-1]['disp_gang'],'competitor dispatches',stats[-1]['disp_tenant'],'(execution evidence only)',flush=True)
  assert lib.sched_ext_state()['state']=='disabled'
 (out/'summary.json').write_text(json.dumps(results,indent=2)+'\n')
 print('PASS untraced comparison; kernel CPU excludes benchmark main/join and supervisors. Demo only: no solo normalization/speed-qualified causal claim.',flush=True)

if __name__=='__main__':
 signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(KeyboardInterrupt()))
 signal.signal(signal.SIGINT,lambda *_:(_ for _ in ()).throw(KeyboardInterrupt()))
 run(sys.argv[1])
