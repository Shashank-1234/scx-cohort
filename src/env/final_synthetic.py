#!/usr/bin/env python3
"""Host bridge for SET=final p10.sh; unique canonical destination, explicit controls."""
import datetime,json,os,pathlib,subprocess,sys
root=pathlib.Path(__file__).resolve().parents[2]
mode=sys.argv[1]; block=os.environ['FINAL_BLOCK']; run_id=os.environ.get('FINAL_RUN_ID',datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_synthetic_smoke')
if not all(c.isalnum() or c in '_-' for c in run_id): raise ValueError('bad run ID')
manifest_path=os.environ.get('FINAL_MANIFEST')
manifest=json.loads(pathlib.Path(manifest_path).read_text()) if manifest_path else None
if mode!='smoke' and not manifest: raise ValueError('final measured mode requires FINAL_MANIFEST')
local=root/'experiments/final/results'/run_id/('synthetic-'+block)
local.mkdir(parents=True,exist_ok=False)
remote='/opt/gangsched/results/final/'+run_id+'/synthetic-'+block
seed=manifest['seed'] if manifest else 20261210
reps=5 if mode=='run' else 1
base=['python3','/opt/gangsched/src/harness/p10.py']
common=['--out',remote,'--set','final','--final-block',block,'--seed',str(seed),
        '--corrected-binary','/opt/gangsched/final-controls/corrected','--pre-fix-binary','/opt/gangsched/final-controls/pre-fix']
def guest(args,**kw): return subprocess.run(['limactl','shell','ebpf-gang-sched','sudo',*args],check=True,**kw)
commands=[]
def hostlog(event):
    with (local/'host.jsonl').open('a') as f:
        f.write(json.dumps({'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'event':event,'loadavg':os.getloadavg(),
                            'power':subprocess.run(['pmset','-g','batt'],capture_output=True,text=True).stdout.strip()})+'\n')
def run(args,**kw):
    commands.append(args);(local/'commands.json').write_text(json.dumps(commands,indent=2)+'\n')
    return guest(args,**kw)
remote_manifest='/opt/gangsched/final-manifest.json'
if manifest:
    run(['tee',remote_manifest],input=json.dumps(manifest).encode(),stdout=subprocess.DEVNULL)
    common+=['--final-manifest',remote_manifest]
run(['mkdir','-p',remote])
original_events=run(['cat','/sys/kernel/tracing/set_event'],capture_output=True).stdout
try:
    run([*base,'meta',*common])
    run([*base,'k3s-stop',*common])
    cal=manifest['calibration'] if manifest else None
    if cal is None:
        code='import sys,json,types,statistics;sys.path.insert(0,"/opt/gangsched/src/harness");import final_support as f;s=f.speed(types.SimpleNamespace(bin="/opt/gangsched/bin/p05"),20000000,5);ipu=statistics.median(r["iters_per_us"] for r in s.values()); print(json.dumps({"method":"four concurrently busy vCPUs","raw":s,"iters_per_us":ipu,"iters":{"10":round(ipu*10)}}))'
        cal=json.loads(run(['python3','-c',code],capture_output=True,text=True).stdout)
    (local/'calibration.json').write_text(json.dumps(cal,indent=2)+'\n')
    run(['tee',remote+'/calibration.json'],input=json.dumps(cal).encode(),stdout=subprocess.DEVNULL)
    for rep in range(reps):
        hostlog('rep'+str(rep)+'-before')
        run([*base,'rep',*common,'--rep',str(rep),'--warmup',str(1 if mode=='smoke' else manifest['synthetic']['warmup_s']),
             '--measure',str(5 if mode=='smoke' else manifest['synthetic']['measure_s']),*(['--smoke'] if mode=='smoke' else [])])
        hostlog('rep'+str(rep)+'-after')
finally:
    try:
        run([*base,'k3s-restore',*common])
        if b'bpf_trace:bpf_trace_printk' not in original_events:
            run(['bash','-c','echo 0 > /sys/kernel/tracing/events/bpf_trace/bpf_trace_printk/enable'])
    finally:
        p=subprocess.run(['limactl','shell','ebpf-gang-sched','sudo','tar','-czf','-','-C',remote,'.'],capture_output=True,check=True)
        (local/'guest.tar.gz').write_bytes(p.stdout)
        subprocess.run(['tar','-xzf',str(local/'guest.tar.gz'),'-C',str(local)],check=True)
print('FINAL_SYNTHETIC_EVIDENCE='+str(local))
